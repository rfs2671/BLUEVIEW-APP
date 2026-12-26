"""ARE THESE WALLS? THROUGH THE REAL APP (2026-12-23): who may see and answer, what is refused, what an answer does.

Real requests through server.app - every middleware, the route's own dependencies, a real JWT - with only the database
replaced (tests/async_fake_mongo.py) and the stored wall rows replaced by generated ones (one floor whose wall layer is
tagged, and one layer outside the closed vocabulary drawing 20 LF of paired faces).

  admin, PM (assigned and full)   list the one question, answer it; No frees the floor in the takeoff (200)
  superintendent, CP, pending     refused on the list, the picture and the answer                   (403)
  a bad answer                    422, nothing stored
  a stale hash, rev or evidence   409, nothing stored
Run alone: python -m pytest tests/test_layer_questions_routes.py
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
from lib import plan_layer_questions as lq  # noqa: E402
from lib import plan_takeoff_trades as TT  # noqa: E402
from lib.plan_walls import COLLECTION as WALLS  # noqa: E402
import test_a_wall_layer_is_named_or_asked as G  # noqa: E402

CO = "co-layers"
PROJ = ObjectId()
ROLES = {"admin": {"role": "admin"}, "pm_assigned": {"role": "pm", "pm_access": "assigned"},
         "pm_full": {"role": "pm", "pm_access": "full"}, "superintendent": {"role": "superintendent"}, "cp": {"role": "cp"},
         "pending_pm": {"role": "pm", "pm_access": "full", "account_status": "pending"}}


def rows():
    dr, ws = G.tagged("A-WALL", 100, 120, 6)
    return G._rows(G.read(dr + [G.h_wall("INT-PTN", 600, 100, 240, 4)], ws))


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
        self.walls = rows()

    async def _rows(self, pid, collection, **_how):
        return copy.deepcopy(self.walls if collection == WALLS else [])

    async def send(self, who, method, path, **kw):
        u = self.users[who]
        tok = server.create_token(str(u["_id"]), u["email"], u["role"], company_id=CO)
        with patch.object(server, "db", self.db), patch.object(server, "_takeoff_pass_rows", self._rows):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://t") as c:
                return await c.request(method, f"/api/projects/{PROJ}/{path}", headers={"Authorization": f"Bearer {tok}"}, **kw)

    def answers(self):
        return {str(a["question_id"]): a for a in self.db[lq.COLLECTION].docs}

    def wall_figures(self):
        res = TT.build(wall_rows=self.walls, layer_answers=self.answers(), project_id=str(PROJ))
        return [(l.item, l.qty) for l in res.lines if l.qty is not None and l.basis.startswith("Gross LF (")]

    def at_least(self):
        """Whether a wall figure is "at least" (an open layer question on its floor, 2026-12-23)."""
        res = TT.build(wall_rows=self.walls, layer_answers=self.answers(), project_id=str(PROJ))
        return any(str(l.note or "").startswith("at least:") for l in res.lines if l.basis.startswith("Gross LF ("))


def run(c):
    return asyncio.run(c)


def body(q, value, **over):
    b = {"answer": value, "geometry_hash": q["geometry_hash"], "rev": q["rev"], "evidence_hash": q["evidence_hash"]}
    b.update(over)
    return b


class WhoMay(unittest.TestCase):
    def test_admin_and_pm_list_and_answer_and_a_no_frees_the_floor(self):
        for who in ("admin", "pm_assigned", "pm_full"):
            h = Harness()
            # AN OPEN QUESTION NEVER HIDES PROVEN WALLS (2026-12-23): before the answer, the tagged wall is "at least"
            self.assertEqual(h.wall_figures(), [("Wall type P2", 10.0)])
            self.assertTrue(h.at_least())
            r = run(h.send(who, "GET", "layer-questions"))
            self.assertEqual(r.status_code, 200, (who, r.text[:200]))
            qs = r.json()["questions"]
            self.assertEqual([(q["kind"], q["question"], q["layer"]) for q in qs], [("layer_confirm", "Are these walls?", "INT-PTN")])
            a = run(h.send(who, "POST", f"layer-questions/{qs[0]['id']}/answer", json=body(qs[0], "no")))
            self.assertEqual(a.status_code, 200, (who, a.text[:200]))
            doc = h.db[lq.COLLECTION].docs[0]
            self.assertEqual((doc["answered_by_name"], doc["answer"], doc["layer"], doc["track"], doc["rev"]),
                             (who.title(), "no", "INT-PTN", "filed", 1))
            self.assertEqual(h.wall_figures(), [("Wall type P2", 10.0)])
            self.assertFalse(h.at_least())
            again = run(h.send(who, "GET", "layer-questions")).json()["questions"][0]
            self.assertEqual((again["answer"], again["rev"]), ("no", 1))

    def test_super_cp_and_a_pending_account_are_refused_everywhere(self):
        for who in ("superintendent", "cp", "pending_pm"):
            h = Harness()
            qid = lq.units(h.walls)[0]["id"]
            for method, path, kw in (("GET", "layer-questions", {}), ("GET", f"layer-questions/{qid}/crop", {}),
                                     ("POST", f"layer-questions/{qid}/answer", {"json": {"answer": "yes", "geometry_hash": "x"}})):
                r = run(h.send(who, method, path, **kw))
                self.assertEqual(r.status_code, 403, (who, method, path, r.status_code))
            self.assertEqual(h.db[lq.COLLECTION].docs, [])


class Refusals(unittest.TestCase):
    def test_a_bad_answer_is_422_and_anything_stale_is_409_and_nothing_is_stored(self):
        h = Harness()
        q = run(h.send("admin", "GET", "layer-questions")).json()["questions"][0]
        for bad in ("maybe", "", "YES", None, 1):
            r = run(h.send("admin", "POST", f"layer-questions/{q['id']}/answer", json=body(q, bad)))
            self.assertEqual(r.status_code, 422, (bad, r.status_code))
        for over in ({"geometry_hash": "other"}, {"rev": 3}, {"evidence_hash": "other"}, {"rev": None}):
            r = run(h.send("admin", "POST", f"layer-questions/{q['id']}/answer", json=body(q, "yes", **over)))
            self.assertEqual(r.status_code, 409, (over, r.status_code, r.text[:200]))
        r = run(h.send("admin", "POST", "layer-questions/layer:nope/answer", json=body(q, "yes")))
        self.assertEqual(r.status_code, 409)
        self.assertEqual(h.db[lq.COLLECTION].docs, [])

    def test_a_second_screen_that_saw_the_old_rev_is_409_naming_who_answered(self):
        h = Harness()
        q = run(h.send("admin", "GET", "layer-questions")).json()["questions"][0]
        self.assertEqual(run(h.send("admin", "POST", f"layer-questions/{q['id']}/answer", json=body(q, "yes"))).status_code, 200)
        r = run(h.send("pm_full", "POST", f"layer-questions/{q['id']}/answer", json=body(q, "no")))
        self.assertEqual(r.status_code, 409)
        self.assertIn("Admin", r.text)
        self.assertEqual([d["answer"] for d in h.db[lq.COLLECTION].docs], ["yes"])


if __name__ == "__main__":
    unittest.main()
