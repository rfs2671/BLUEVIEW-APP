"""IS THIS A COLUMN? THROUGH THE REAL APP (ruling 2026-12-22): who may see and answer, what is refused, what an answer does.

Real requests through server.app - every middleware, the route's own dependencies, a real JWT - with only the database
replaced (tests/async_fake_mongo.py) and the stored wall and structure rows replaced by synthetic ones (the shapes of
tests/test_column_proof.py: two floors, one outline the structural reader could not measure at the same place on both).

  admin, PM (assigned and full)   list the one question, answer it; the takeoff then counts the column (200)
  superintendent, CP, pending     refused on the list, the picture and the answer                     (403)
  an answer that is not yes / no / not_sure                                                           422, nothing stored
  a stale geometry hash or a question that is gone                                                    409, nothing stored
Run alone: python -m pytest tests/test_column_questions_routes.py
"""
from __future__ import annotations

import asyncio
import copy
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "smoke_test")
os.environ.setdefault("JWT_SECRET", "smoke_test_secret")
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

import httpx  # noqa: E402
from bson import ObjectId  # noqa: E402

import server  # noqa: E402
from async_fake_mongo import AsyncFakeDB  # noqa: E402
from lib import plan_column_questions as cq  # noqa: E402
from lib import plan_takeoff_trades as TT  # noqa: E402
from lib.plan_walls import COLLECTION as WALLS  # noqa: E402
import test_column_proof as F  # noqa: E402

CO = "co-cols"
PROJ = ObjectId()
ROLES = {"admin": {"role": "admin"}, "pm_assigned": {"role": "pm", "pm_access": "assigned"},
         "pm_full": {"role": "pm", "pm_access": "full"}, "superintendent": {"role": "superintendent"}, "cp": {"role": "cp"},
         "pending_pm": {"role": "pm", "pm_access": "full", "account_status": "pending"}}


def rows():
    walls = F.IsThisAColumn.rows
    tr = F.track_of((F.PAGE, [F.skip(700, 800, dx=30.0, dy=-20.0)], 30.0, -20.0, "S-201"),
                    (F.P3, [F.skip(702, 798, dx=12.0, dy=5.0)], 12.0, 5.0, "S-202"))
    return walls, F.IsThisAColumn.S + [tr]



def ver(h, who, qid):
    """The rev and evidence hash of question `qid` as a fresh screen gets them (one answer document per place: every answer
    names the revision it replaces)."""
    q = next(x for x in run(h.send(who, "GET", "column-questions")).json()["questions"] if x["id"] == qid)
    return {"rev": q["rev"], "evidence_hash": q["evidence_hash"]}

class Harness:
    def __init__(self):
        self.db = AsyncFakeDB()
        self.db.projects.docs.append({"_id": PROJ, "company_id": CO, "name": "Tower", "status": "active", "is_deleted": False})
        self.users = {}
        for key, extra in ROLES.items():
            doc = {"_id": ObjectId(), "email": f"{key}@c.test", "name": key, "full_name": key.title(), "company_id": CO,
                   "assigned_projects": [str(PROJ)], "account_status": "approved", "is_deleted": False, "password": "x", **extra}
            self.db.users.docs.append(doc)
            self.users[key] = doc
        self.walls, self.struct = rows()
        col = self.db[cq.COLLECTION]
        plain = col.update_one

        async def upserting(flt, update, upsert=False, **kw):
            r = await plain(flt, update, **kw)
            if r.matched_count == 0 and upsert:
                col.docs.append({**{k: v for k, v in flt.items() if not k.startswith("$")}, **update.get("$set", {})})
            return r
        col.update_one = upserting

    async def _rows(self, pid, collection, **_how):
        return copy.deepcopy(self.walls if collection == WALLS else self.struct)

    async def send(self, who, method, path, **kw):
        u = self.users[who]
        tok = server.create_token(str(u["_id"]), u["email"], u["role"], company_id=CO)
        with patch.object(server, "db", self.db), patch.object(server, "_takeoff_pass_rows", self._rows):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://t") as c:
                return await c.request(method, f"/api/projects/{PROJ}/{path}", headers={"Authorization": f"Bearer {tok}"}, **kw)

    def takeoff(self):
        """The column lines the export builds with the stored answers (server._takeoff_for passes them the same way)."""
        answers = {str(a["question_id"]): a for a in self.db[cq.COLLECTION].docs}
        return TT.build(wall_rows=self.walls, structure_rows=self.struct, column_answers=answers, project_id=str(PROJ))


def run(c):
    return asyncio.run(c)


class WhoMay(unittest.TestCase):
    def test_admin_and_pm_list_and_answer_and_the_takeoff_counts_the_column(self):
        for who in ("admin", "pm_assigned", "pm_full"):
            h = Harness()
            self.assertEqual(F.whole_counts(h.takeoff()), [])                          # unanswered: no floor's count is whole
            r = run(h.send(who, "GET", "column-questions"))
            self.assertEqual(r.status_code, 200, (who, r.text[:200]))
            qs = r.json()["questions"]
            self.assertEqual(len(qs), 1)                                                 # one place, two floors
            q = qs[0]
            self.assertEqual((q["kind"], q["question"], q["floors"]), ("column_confirm", "Is this a column?", ["A-102", "A-103"]))
            a = run(h.send(who, "POST", f"column-questions/{q['id']}/answer", json={"answer": "yes", "geometry_hash": q["geometry_hash"], **ver(h, who, q["id"])}))
            self.assertEqual(a.status_code, 200, (who, a.text[:200]))
            self.assertIn("answered by", a.json()["provenance"])
            doc = h.db[cq.COLLECTION].docs[0]
            self.assertEqual((doc["answered_by_name"], doc["answer"], doc["geometry_hash"]), (who.title(), "yes", q["geometry_hash"]))
            self.assertEqual(run(h.send(who, "GET", "column-questions")).json()["questions"][0]["answer"], "yes")
            got = sorted((l.sheet, l.item, l.qty) for l in F.count_lines(h.takeoff()))
            self.assertIn(("A-102", "Columns, size not measured", 1.0), got)
            self.assertIn(("A-103", "Columns, size not measured", 1.0), got)
            self.assertEqual(F.at_least_counts(h.takeoff()), [])                       # answered: nothing is missing any more

    def test_super_cp_and_a_pending_account_are_refused_everywhere(self):
        for who in ("superintendent", "cp", "pending_pm"):
            h = Harness()
            qid = cq.questions(h.walls, h.struct, {}, str(PROJ))[0]["id"]
            for method, path, kw in (("GET", "column-questions", {}), ("GET", f"column-questions/{qid}/crop", {}),
                                     ("POST", f"column-questions/{qid}/answer", {"json": {"answer": "yes", "geometry_hash": "x"}})):
                r = run(h.send(who, method, path, **kw))
                self.assertEqual(r.status_code, 403, (who, method, path, r.status_code))
            self.assertEqual(h.db[cq.COLLECTION].docs, [])


class Refusals(unittest.TestCase):
    def test_a_bad_answer_is_422_and_a_stale_hash_or_gone_question_is_409_and_nothing_is_stored(self):
        h = Harness()
        q = run(h.send("admin", "GET", "column-questions")).json()["questions"][0]
        for bad in ("maybe", "", "YES", None, 1):
            r = run(h.send("admin", "POST", f"column-questions/{q['id']}/answer", json={"answer": bad, "geometry_hash": q["geometry_hash"]}))
            self.assertEqual(r.status_code, 422, (bad, r.text[:120]))
        self.assertEqual(run(h.send("admin", "POST", f"column-questions/{q['id']}/answer", json={"answer": "yes"})).status_code, 422)
        stale = run(h.send("admin", "POST", f"column-questions/{q['id']}/answer", json={"answer": "yes", "geometry_hash": "0" * 16}))
        self.assertEqual(stale.status_code, 409)
        gone = run(h.send("admin", "POST", "column-questions/nope/answer", json={"answer": "yes", "geometry_hash": q["geometry_hash"]}))
        self.assertEqual(gone.status_code, 409)
        self.assertEqual(h.db[cq.COLLECTION].docs, [])

    def test_a_reread_that_changes_the_outline_asks_again_and_a_late_submit_is_409(self):
        h = Harness()
        q = run(h.send("admin", "GET", "column-questions")).json()["questions"][0]
        run(h.send("admin", "POST", f"column-questions/{q['id']}/answer", json={"answer": "yes", "geometry_hash": q["geometry_hash"], **ver(h, "admin", q["id"])}))
        tr = next(r for r in h.struct if r.get("record_type") == "structure_track")
        tr["pairs"][0]["skipped"][0]["size_in"] = [15.0, 14.0]                          # read again: the outline changed
        again = run(h.send("admin", "GET", "column-questions")).json()["questions"][0]
        self.assertEqual((again["answer"], again["stale"]), (None, True))
        self.assertEqual(F.whole_counts(h.takeoff()), [])                             # the old yes no longer applies
        late = run(h.send("admin", "POST", f"column-questions/{q['id']}/answer", json={"answer": "yes", "geometry_hash": q["geometry_hash"]}))
        self.assertEqual(late.status_code, 409)

    def test_every_route_carries_require_approved(self):
        for path in ("/api/projects/{project_id}/column-questions", "/api/projects/{project_id}/column-questions/{question_id:printed}/crop",
                     "/api/projects/{project_id}/column-questions/{question_id:printed}/answer"):
            deps = [r for r in server.app.routes if getattr(r, "path", "") == path][0]
            names = [getattr(d.call, "__name__", "") for d in deps.dependant.dependencies]
            self.assertIn("require_approved", names, path)


if __name__ == "__main__":
    unittest.main()
