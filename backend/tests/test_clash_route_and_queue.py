"""CLASH, connected: GET /api/projects/{id}/plan-clash (+ .xlsx) reads the rows the glyph pass stored,
and each flag reaches the review queue once.

Same harness as the takeoff export's route test: the real app and middleware, a fake db."""
from __future__ import annotations

import asyncio
import io
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "smoke_test")
os.environ.setdefault("JWT_SECRET", "smoke_test_secret")
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

from fastapi.testclient import TestClient  # noqa: E402
from openpyxl import load_workbook  # noqa: E402
from pymongo.errors import DuplicateKeyError  # noqa: E402

import server  # noqa: E402
from lib import plan_clash as C  # noqa: E402
from tests import test_clash_pairs_runs_sensitivity as P  # noqa: E402
from tests import test_clash_is_a_list_for_an_engineer as T  # noqa: E402
from tests.async_fake_mongo import AsyncFakeCollection, AsyncFakeDB  # noqa: E402
from datetime import datetime, timezone  # noqa: E402
from zoneinfo import ZoneInfo  # noqa: E402

PROJECT = {"_id": "proj1", "company_id": "co_a", "name": "588 Boyland"}


def _stored():
    pw = P.plumbing()
    res = C.check_gated(P.srows(s_max=0.5), pw, P.pages())
    return res, C.pass_rows(res, project_id="proj1", company_id="co_a", now=datetime(2026, 12, 14, tzinfo=timezone.utc))


class _Col:
    def __init__(self, doc=None, rows=()):
        self.doc, self.rows = doc, list(rows)

    async def find_one(self, *a, **k):
        return self.doc

    def find(self, flt=None, proj=None, **k):
        rows = [dict(r) for r in self.rows if r.get("project_id") == (flt or {}).get("project_id")]

        class Cur:
            async def to_list(self_, n=None):
                return rows
        return Cur()


class _Db:
    def __init__(self, rows=()):
        self.projects = _Col(PROJECT)
        self._rows = rows

    def __getattr__(self, n):
        if n.startswith("_"):
            raise AttributeError(n)
        return _Col()

    def __getitem__(self, n):
        return _Col(rows=self._rows) if n == C.COLLECTION else _Col()


def _get(path, role="admin", company="co_a", rows=()):
    async def _user():
        return {"_id": "u1", "id": "u1", "role": role, "company_id": company,
                "account_status": "approved", "full_name": "Test", "assigned_projects": []}
    server.app.dependency_overrides[server.get_current_user] = _user
    try:
        with patch.object(server, "db", _Db(rows)):
            return TestClient(server.app).get(f"/api/projects/proj1/{path}")
    finally:
        server.app.dependency_overrides.clear()


class TheRoute(unittest.TestCase):

    def test_nothing_stored_is_not_ready_and_says_why_and_lists_the_limits(self):
        r = _get("plan-clash")
        self.assertEqual(r.status_code, 200, r.text[:300])
        j = r.json()
        self.assertEqual(j["status"], "not_ready")
        self.assertIn("glyph pass", j["reason"])
        self.assertEqual(j["items"], [])
        self.assertEqual(j["summary"], {"flags": 0, "within_tolerance": 0})
        self.assertEqual([n["line"] for n in j["not_checked"]], ["Nothing was compared: the check has not run yet."])

    def test_stored_rows_come_back_in_the_contract_shape(self):
        res, rows = _stored()
        j = _get("plan-clash", rows=rows).json()
        self.assertEqual(j["status"], "ready")
        self.assertIsNone(j["reason"])
        self.assertEqual(j["summary"]["flags"], len(res["flags"]))
        self.assertEqual(j["summary"]["within_tolerance"], len(res["within_tolerance"]))
        self.assertTrue(j["items"])
        for it in j["items"]:
            for k in ("id", "level", "track", "a", "b", "where", "status", "note"):
                self.assertIn(k, it)
            self.assertIn(it["status"], ("flag", "within_tolerance"))
            self.assertNotRegex(it["note"].lower(), r"\b(pass|fail|clear)\b")
        flags = [i for i in j["items"] if i["status"] == "flag"]
        self.assertTrue(all(i["label"] == "flag for engineer review" for i in flags))
        whats = " | ".join(n["what"] for n in j["not_checked"])
        for limit in ("roof", "sleeves through concrete", "ducts through shear walls", "unproven height"):
            self.assertIn(limit, whats)

    def test_a_stored_list_of_an_older_version_is_not_ready(self):
        _res, rows = _stored()
        for r in rows:
            if r["record_type"] == "clash_summary":
                r["emit_version"] = 0
        self.assertEqual(_get("plan-clash", rows=rows).json()["status"], "not_ready")

    def test_the_workbook_is_the_same_list(self):
        res, rows = _stored()
        r = _get("plan-clash.xlsx", rows=rows)
        self.assertEqual(r.status_code, 200, r.text[:300])
        self.assertIn("spreadsheetml", r.headers["content-type"])
        wb = load_workbook(io.BytesIO(r.content))
        self.assertEqual(wb.sheetnames, ["Problems to check", "Details - Items", "Details - Inconsistencies", "Details - Not checked"])
        body = [row for row in wb["Details - Items"].iter_rows(min_row=6, values_only=True) if row[0]]
        self.assertEqual(len(body), len(res["flags"]) + len(res["within_tolerance"]))
        self.assertGreaterEqual(wb["Details - Not checked"].max_row, 5)

    def test_a_worker_is_refused(self):
        self.assertEqual(_get("plan-clash", role="worker").status_code, 403)
        self.assertEqual(_get("plan-clash.xlsx", role="worker").status_code, 403)

    def test_another_companys_admin_is_refused(self):
        self.assertIn(_get("plan-clash", company="co_b").status_code, (403, 404))


class _UniqueCol(AsyncFakeCollection):
    async def insert_one(self, doc, **kw):
        if "_id" in doc and any(d.get("_id") == doc["_id"] for d in self.docs):
            raise DuplicateKeyError("dup")
        return await super().insert_one(doc, **kw)


class _UniqueDb(AsyncFakeDB):
    def __getitem__(self, name):
        if name not in self._c:
            self._c[name] = _UniqueCol(name)
        return self._c[name]


class TheQueue(unittest.TestCase):

    def test_each_flag_is_queued_once_and_a_rerun_adds_none(self):
        res, _rows = _stored()
        self.assertTrue(res["flags"])
        db = _UniqueDb()

        async def run():
            with patch.object(server, "db", db):
                a = await server._queue_clash_flags("co_a", "proj1", res["flags"])
                n1 = len(db[server.review_queue.COLLECTION].docs)
                b = await server._queue_clash_flags("co_a", "proj1", C.check_gated(
                    P.srows(s_max=0.5), P.plumbing(), P.pages())["flags"])
                return a, b, n1, len(db[server.review_queue.COLLECTION].docs)
        a, b, n1, n2 = asyncio.run(run())
        self.assertEqual(n1, len(res["flags"]))
        self.assertEqual(n2, n1, "a re-run queued duplicates")
        self.assertEqual(a["flags"], b["flags"])

    def test_tolerance_items_are_never_queued(self):
        res, _ = _stored()
        db = _UniqueDb()

        async def run():
            with patch.object(server, "db", db):
                await server._queue_clash_flags("co_a", "proj1", res["within_tolerance"])
        asyncio.run(run())
        # a within-tolerance item is passed as if it were a flag only by mistake; the pass sends flags only
        self.assertTrue(all(i["kind"] == "clash" for i in db[server.review_queue.COLLECTION].docs))

    def test_the_pass_stores_the_list_whole_and_replaces_the_last(self):
        _res, rows = _stored()
        db = _UniqueDb()

        async def run():
            with patch.object(server, "db", db):
                n1 = await server._write_clash_rows("proj1", rows)
                n2 = await server._write_clash_rows("proj1", rows)
                kept = await server._write_clash_rows("proj1", [])
                return n1, n2, kept, len(db[C.COLLECTION].docs)
        n1, n2, kept, total = asyncio.run(run())
        self.assertEqual((n1, n2, kept, total), (len(rows), len(rows), 0, len(rows)))


class TheListGoesStaleWhenAPassCannotRefreshIt(unittest.TestCase):
    """A pass whose clash step fails must not leave "ready" over older drawings' list."""

    def _run(self, steps):
        _res, good = _stored()
        db = _UniqueDb()

        async def run():
            out = []
            with patch.object(server, "db", db):
                for st in steps:
                    if st == "good":
                        await server._write_clash_rows("proj1", good, company_id="co_a")
                    else:
                        await server._write_clash_rows("proj1", [], failure=st, company_id="co_a")
                    rows = [dict(d) for d in db[C.COLLECTION].docs]
                    out.append(C.route_payload(rows))
            return out
        return asyncio.run(run()), db

    def test_good_then_failed_is_not_ready_and_keeps_the_old_rows(self):
        out, db = self._run(["good", "RuntimeError: the structure step produced no rows"])
        self.assertEqual(out[0]["status"], "ready")
        self.assertEqual(out[1]["status"], "not_ready")
        self.assertEqual(out[1]["items"], [])
        self.assertIn("could not compare plumbing with structure", out[1]["reason"])
        self.assertIn("the earlier list is out of date", out[1]["reason"])
        self.assertTrue(any(d["record_type"] == "clash_summary" for d in db[C.COLLECTION].docs))

    def test_good_failed_good_is_ready_again_and_the_marker_is_gone(self):
        out, db = self._run(["good", "boom", "good"])
        self.assertEqual([o["status"] for o in out], ["ready", "not_ready", "ready"])
        self.assertFalse(any(d["record_type"] == "clash_failed" for d in db[C.COLLECTION].docs))

    def test_two_failures_leave_one_marker(self):
        out, db = self._run(["good", "a", "b"])
        self.assertEqual(sum(d["record_type"] == "clash_failed" for d in db[C.COLLECTION].docs), 1)
        self.assertIn("b", out[2]["reason"])

    def test_a_failure_with_no_earlier_list_is_not_ready_with_the_reason(self):
        out, _ = self._run(["boom"])
        self.assertEqual(out[0]["status"], "not_ready")
        self.assertIn("boom", out[0]["reason"])

    def test_the_workbook_says_so_and_lists_no_items(self):
        out, _ = self._run(["good", "boom"])
        wb = load_workbook(io.BytesIO(C.xlsx_bytes(out[1], project_name="p", generated="2026-12-14")))
        text = " ".join(str(c) for row in wb["Details - Items"].iter_rows(values_only=True) for c in row if c)
        self.assertIn("out of date", text)
        self.assertEqual([r for r in wb["Details - Items"].iter_rows(min_row=6, values_only=True) if r[0]], [])

    def test_the_workbook_carries_the_lists_own_date(self):
        out, _ = self._run(["good"])
        # the day where the job is (New York), as the screens say it: a list made at 02:00 UTC was made the evening before
        ca = datetime.fromisoformat(str(out[0]["computed_at"]).replace("Z", "+00:00"))
        ca = (ca if ca.tzinfo else ca.replace(tzinfo=timezone.utc)).astimezone(ZoneInfo("America/New_York")).date().isoformat()
        wb = load_workbook(io.BytesIO(C.xlsx_bytes(out[0], project_name="p", generated="2030-01-01 00:00 UTC")))
        text = " ".join(str(c) for row in wb["Details - Items"].iter_rows(values_only=True) for c in row if c)
        self.assertIn(f"List made on {ca}", text)


if __name__ == "__main__":
    unittest.main()
