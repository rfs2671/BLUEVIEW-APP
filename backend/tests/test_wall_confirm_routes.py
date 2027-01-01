"""THE WALL-CONFIRMATION QUESTIONS, THROUGH THE REAL APP (Roy, 2026-12-18): who may see and answer them, what is refused.

Real requests through server.app - every middleware, the route's own dependencies, a real JWT - with only the database
replaced (tests/async_fake_mongo.py) and the stored wall rows replaced by synthetic ones (tests/wall_confirm_fixture.py).

  admin, PM (assigned and full)   list the questions, answer one, read the takeoff        (200)
  superintendent, CP              refused on the list, the picture, the answer, the takeoff (403)
  an answer that is not yes / no / not_sure                                                 422, nothing stored
  a stale geometry hash (the walls changed since the picture)                               409, nothing stored
  a pending account                                                                         refused: Depends(require_approved)
Run alone: python -m pytest tests/test_wall_confirm_routes.py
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
from lib import plan_wall_confirm as wc  # noqa: E402
import wall_confirm_fixture as F  # noqa: E402

CO = "co-walls"
PROJ = ObjectId()
ROLES = {"admin": {"role": "admin"}, "pm_assigned": {"role": "pm", "pm_access": "assigned"},
         "pm_full": {"role": "pm", "pm_access": "full"}, "superintendent": {"role": "superintendent"}, "cp": {"role": "cp"},
         "pending_pm": {"role": "pm", "pm_access": "full", "account_status": "pending"}}



def ver(h, who, qid):
    """The rev and evidence hash of question `qid` as a fresh screen gets them (one answer document per place: every answer
    names the revision it replaces)."""
    q = next(x for x in run(h.send(who, "GET", "wall-questions")).json()["questions"] if x["id"] == qid)
    return {"rev": q["rev"], "evidence_hash": q["evidence_hash"]}

class Harness:
    def __init__(self):
        self.db = AsyncFakeDB()
        self.db.projects.docs.append({"_id": PROJ, "company_id": CO, "name": "Tower", "status": "active", "is_deleted": False})
        self.users = {}
        for key, extra in ROLES.items():
            doc = {"_id": ObjectId(), "email": f"{key}@w.test", "name": key, "full_name": key.title(), "company_id": CO,
                   "assigned_projects": [str(PROJ)], "account_status": "approved", "is_deleted": False, "password": "x", **extra}
            self.db.users.docs.append(doc)
            self.users[key] = doc
        self.rows = F.rows()
        col = self.db[wc.COLLECTION]
        plain = col.update_one

        async def upserting(flt, update, upsert=False, **kw):
            r = await plain(flt, update, **kw)
            if r.matched_count == 0 and upsert:
                col.docs.append({**{k: v for k, v in flt.items() if not k.startswith("$")}, **update.get("$set", {})})
            return r
        col.update_one = upserting

    async def _rows(self, pid, collection, **_how):
        return copy.deepcopy(self.rows)

    async def send(self, who, method, path, **kw):
        u = self.users[who]
        tok = server.create_token(str(u["_id"]), u["email"], u["role"], company_id=CO)
        with patch.object(server, "db", self.db), patch.object(server, "_takeoff_pass_rows", self._rows):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://t") as c:
                return await c.request(method, f"/api/projects/{PROJ}/{path}", headers={"Authorization": f"Bearer {tok}"}, **kw)


def run(c):
    return asyncio.run(c)


class WhoMay(unittest.TestCase):
    def test_admin_and_pm_list_answer_and_read_the_takeoff(self):
        for who in ("admin", "pm_assigned", "pm_full"):
            h = Harness()
            r = run(h.send(who, "GET", "wall-questions"))
            self.assertEqual(r.status_code, 200, (who, r.text[:200]))
            qs = r.json()["questions"]
            self.assertEqual([q["name"] for q in qs], ["core", "5A", "2A"])            # biggest first
            self.assertEqual(r.json()["summary"]["apartments"], 3)
            q = qs[2]
            a = run(h.send(who, "POST", f"wall-questions/{q['id']}/answer", json={"answer": "yes", "geometry_hash": q["geometry_hash"], **ver(h, who, q["id"])}))
            self.assertEqual(a.status_code, 200, (who, a.text[:200]))
            self.assertIn("answered by", a.json()["provenance"])
            doc = h.db[wc.COLLECTION].docs[0]
            self.assertEqual((doc["answered_by_name"], doc["answer"], doc["geometry_hash"]), (who.title(), "yes", q["geometry_hash"]))
            after = run(h.send(who, "GET", "wall-questions")).json()
            self.assertEqual(after["summary"]["by_person"], 1)
            self.assertEqual(next(x for x in after["questions"] if x["name"] == "2A")["answer"], "yes")
            tk = run(h.send(who, "GET", "wall-takeoff"))
            self.assertEqual(tk.status_code, 200)
            self.assertTrue(any("no wall length yet" in ln for ln in tk.json()["lines"]))

    def test_super_cp_and_a_pending_account_are_refused_everywhere(self):
        for who in ("superintendent", "cp", "pending_pm"):
            h = Harness()
            qid = wc.questions(h.rows, {})["questions"][0]["id"]
            for method, path, kw in (("GET", "wall-questions", {}), ("GET", f"wall-questions/{qid}/crop", {}), ("GET", "wall-takeoff", {}),
                                     ("POST", f"wall-questions/{qid}/answer", {"json": {"answer": "yes", "geometry_hash": "x"}})):
                r = run(h.send(who, method, path, **kw))
                self.assertEqual(r.status_code, 403, (who, method, path, r.status_code))
            self.assertEqual(h.db[wc.COLLECTION].docs, [])


class Refusals(unittest.TestCase):
    def test_a_bad_answer_is_422_and_a_stale_hash_is_409_and_nothing_is_stored(self):
        h = Harness()
        q = run(h.send("admin", "GET", "wall-questions")).json()["questions"][2]
        for bad in ("maybe", "", "YES", None, 1):
            r = run(h.send("admin", "POST", f"wall-questions/{q['id']}/answer", json={"answer": bad, "geometry_hash": q["geometry_hash"]}))
            self.assertEqual(r.status_code, 422, (bad, r.text[:120]))
        self.assertEqual(run(h.send("admin", "POST", f"wall-questions/{q['id']}/answer", json={"answer": "yes"})).status_code, 422)
        stale = run(h.send("admin", "POST", f"wall-questions/{q['id']}/answer", json={"answer": "yes", "geometry_hash": "0" * 32}))
        self.assertEqual(stale.status_code, 409)
        gone = run(h.send("admin", "POST", "wall-questions/nope/answer", json={"answer": "yes", "geometry_hash": q["geometry_hash"]}))
        self.assertEqual(gone.status_code, 409)
        self.assertEqual(h.db[wc.COLLECTION].docs, [])

    def test_a_reread_that_moves_a_wall_makes_the_old_answer_stale_and_a_late_submit_409(self):
        h = Harness()
        q = run(h.send("admin", "GET", "wall-questions")).json()["questions"][2]
        run(h.send("admin", "POST", f"wall-questions/{q['id']}/answer", json={"answer": "yes", "geometry_hash": q["geometry_hash"], **ver(h, "admin", q["id"])}))
        w = next(r for r in h.rows if r["page_number"] == 15 and r["payload"].get("lf") == 30.0)
        w["payload"]["pieces"] = [[90, 90, 92, 94]]
        again = run(h.send("admin", "GET", "wall-questions")).json()["questions"]
        two_a = next(x for x in again if x["name"] == "2A")
        self.assertIsNone(two_a["answer"])                                           # asked again
        self.assertTrue(two_a["stale"])
        self.assertEqual(len(h.db[wc.COLLECTION].docs), 1)                           # the old answer is kept
        late = run(h.send("admin", "POST", f"wall-questions/{q['id']}/answer", json={"answer": "yes", "geometry_hash": q["geometry_hash"]}))
        self.assertEqual(late.status_code, 409)

    def test_no_and_not_sure_are_stored_and_say_why_they_do_not_count(self):
        h = Harness()
        q = run(h.send("admin", "GET", "wall-questions")).json()["questions"][2]
        r = run(h.send("admin", "POST", f"wall-questions/{q['id']}/answer", json={"answer": "no", "geometry_hash": q["geometry_hash"], **ver(h, "admin", q["id"])}))
        self.assertEqual(r.status_code, 200)
        self.assertRegex(r.json()["reason"], r"^a person said on \w{3} \d+ that walls are missing or wrong$")
        r = run(h.send("pm_full", "POST", f"wall-questions/{q['id']}/answer", json={"answer": "not_sure", "geometry_hash": q["geometry_hash"], **ver(h, "pm_full", q["id"])}))
        self.assertEqual(r.json()["reason"], "not confirmed")
        self.assertEqual(len(h.db[wc.COLLECTION].docs), 1)                           # one answer per question: the last one

    def test_taps_after_a_no_are_stored_count_nothing_and_are_validated(self):
        server._WALL_PAGES.clear()       # (no drawing here: another test file's page of the same made-up file is not this one's)
        h = Harness()
        q = run(h.send("admin", "GET", "wall-questions")).json()["questions"][2]
        base = {"geometry_hash": q["geometry_hash"]}
        url = f"wall-questions/{q['id']}/answer"
        run(h.send("admin", "POST", url, json={**base, **ver(h, "admin", q["id"]), "answer": "no"}))
        def qs_():          # (the answer's revision moves with every answer: what it counts is what is compared)
            out = run(h.send("admin", "GET", "wall-questions")).json()
            for x in out["questions"]:
                x.pop("rev", None)
                x.pop("evidence_hash", None)
                for c in x.get("covers") or []:
                    c.pop("rev", None)
            return out
        before = (run(h.send("admin", "GET", "wall-takeoff")).json(), qs_())
        r = run(h.send("admin", "POST", url, json={**base, **ver(h, "admin", q["id"]), "answer": "no", "missing_taps": [{"x": 0.25, "y": 0.5}, {"x": 1, "y": 0}]}))
        self.assertEqual(r.status_code, 200, r.text[:200])
        self.assertEqual(h.db[wc.COLLECTION].docs[0]["missing_taps"], [[0.25, 0.5], [1.0, 0.0]])
        # counts nothing: the state, the reason and the takeoff are what a bare No gives
        self.assertRegex(r.json()["reason"], "that walls are missing or wrong$")
        self.assertEqual((run(h.send("admin", "GET", "wall-takeoff")).json(), qs_()), before)
        # skippable: a No without taps stores an empty list (the new answer replaces the old taps)
        run(h.send("admin", "POST", url, json={**base, **ver(h, "admin", q["id"]), "answer": "no"}))
        self.assertEqual(h.db[wc.COLLECTION].docs[0]["missing_taps"], [])
        # taps ride only on a No: a Yes with taps stores none
        run(h.send("admin", "POST", url, json={**base, **ver(h, "admin", q["id"]), "answer": "yes", "missing_taps": [{"x": 0.5, "y": 0.5}]}))
        self.assertEqual(h.db[wc.COLLECTION].docs[0]["missing_taps"], [])
        # validated: out of the picture, wrong shape, too many
        for bad in ([{"x": 1.5, "y": 0.5}], [{"x": -0.1, "y": 0.5}], [{"x": 0.5}], "here", [{"x": 0.1, "y": 0.1}] * 25):
            r = run(h.send("admin", "POST", url, json={**base, **ver(h, "admin", q["id"]), "answer": "no", "missing_taps": bad}))
            self.assertEqual(r.status_code, 422, (bad, r.status_code))
        self.assertEqual(len(h.db[wc.COLLECTION].docs), 1)

    def test_the_route_that_writes_carries_require_approved(self):
        deps = [r for r in server.app.routes if getattr(r, "path", "") == "/api/projects/{project_id}/wall-questions/{question_id:printed}/answer"][0]
        names = [getattr(d.call, "__name__", "") for d in deps.dependant.dependencies]
        self.assertIn("require_approved", names)


if __name__ == "__main__":
    unittest.main()
