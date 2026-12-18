"""THE DECK-HEIGHT QUESTIONS, THROUGH THE REAL APP (Roy, 2026-12-18): who may see and answer them, what is refused,
and what a change of drawings does to an answer.

Real requests through server.app - every middleware, the route's own dependencies, a real JWT through
get_current_user - with only the database replaced (tests/async_fake_mongo.py) and the reading of the drawings
(`_deck_build`, which the unit tests of lib.plan_deck_height cover) replaced by a built set.

  admin, PM (assigned and full)   list the questions and answer one          (200)
  superintendent, CP              refused on the list and on the answer      (403: plan tools are admin + PM only)
  an answer that is not an offered option (a typed height, "o9")             422, nothing stored
  a change of the drawings        the stored answer is kept but not applied; the question is asked again, and the
                                  questions are rebuilt only when the drawings' fingerprint changed
Run alone: python -m pytest tests/test_deck_height_routes.py
"""
from __future__ import annotations

import asyncio
import os
import sys
import unittest
from fractions import Fraction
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
from lib import plan_deck_height as dh  # noqa: E402
from tests import test_deck_height as U  # noqa: E402

CO = "co-deck"
PROJ = ObjectId()
ROLES = {"admin": {"role": "admin"}, "pm_assigned": {"role": "pm", "pm_access": "assigned"},
         "pm_full": {"role": "pm", "pm_access": "full"}, "superintendent": {"role": "superintendent"},
         "cp": {"role": "cp"}}


def _db():
    db = AsyncFakeDB()
    db.projects.docs.append({"_id": PROJ, "company_id": CO, "name": "Tower", "status": "active", "is_deleted": False})
    users = {}
    for key, extra in ROLES.items():
        doc = {"_id": ObjectId(), "email": f"{key}@deck.test", "name": key, "full_name": key.title(), "company_id": CO,
               "assigned_projects": [str(PROJ)], "account_status": "approved", "is_deleted": False, "password": "x", **extra}
        db.users.docs.append(doc)
        users[key] = doc
    db["plan_records"].docs.append({"_id": ObjectId(), "project_id": str(PROJ), "quote": "x", "created_at": "2026-12-01"})
    return db, users


def _built(slabs):
    types = dh.full_height_types(U.LEGEND)
    return dh.build_questions(str(PROJ), U.LEVELS, dh.slab_facts(slabs), types), types


class Harness:
    def __init__(self):
        self.db, self.users = _db()
        self.slabs = U.SLABS
        self.builds = 0
        col = self.db[dh.COLLECTION]
        plain = col.update_one

        async def upserting(flt, update, upsert=False, **kw):
            # the shared fake ignores upsert=True: this is Mongo's behaviour for the one write the route makes
            r = await plain(flt, update, **kw)
            if r.matched_count == 0 and upsert:
                col.docs.append({**{k: v for k, v in flt.items() if not k.startswith("$")}, **update.get("$set", {})})
            return r
        col.update_one = upserting

    async def _build(self, pid):
        self.builds += 1
        built, types = _built(self.slabs)
        return built, types, []

    async def send(self, who, method, path, **kw):
        tok = server.create_token(str(self.users[who]["_id"]), self.users[who]["email"], self.users[who]["role"], company_id=CO)
        server._DECK_BUILT.clear()
        return await self._send_keep(tok, method, path, **kw)

    async def _send_keep(self, tok, method, path, **kw):
        with patch.object(server, "db", self.db), patch.object(server, "_deck_build", self._build):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://t") as c:
                return await c.request(method, f"/api/projects/{PROJ}/{path}", headers={"Authorization": f"Bearer {tok}"}, **kw)

    async def again(self, who, method, path, **kw):
        """Like send, but the built questions already cached are kept (the cache is what is under test)."""
        tok = server.create_token(str(self.users[who]["_id"]), self.users[who]["email"], self.users[who]["role"], company_id=CO)
        return await self._send_keep(tok, method, path, **kw)


def run(c):
    return asyncio.run(c)


class WhoMayAsk(unittest.TestCase):

    def test_admin_and_pm_list_and_answer_but_super_and_cp_are_refused(self):
        for who in ("admin", "pm_assigned", "pm_full"):
            h = Harness()
            r = run(h.send(who, "GET", "deck-height-questions"))
            self.assertEqual(r.status_code, 200, (who, r.text[:200]))
            qs = r.json()["questions"]
            self.assertEqual([q["floor"] for q in qs], ["1st floor", "2nd floor", "7th floor"])
            self.assertTrue(all(q["answer"] is None for q in qs))                        # nothing picked by default
            a = run(h.send(who, "POST", f"deck-height-questions/{qs[1]['id']}/answer", json={"choice": "o1"}))
            self.assertEqual(a.status_code, 200, (who, a.text[:200]))
            self.assertEqual(a.json()["picked"], "9'-8\"")
            self.assertIn("height picked by", a.json()["provenance"])
            doc = h.db[dh.COLLECTION].docs[0]
            self.assertEqual((doc["answered_by_name"], doc["picked_inches"]), (who.title(), 116.0))
        for who in ("superintendent", "cp"):
            h = Harness()
            self.assertEqual(run(h.send(who, "GET", "deck-height-questions")).status_code, 403, who)
            qid = _built(U.SLABS)[0]["questions"][1]["id"]
            r = run(h.send(who, "POST", f"deck-height-questions/{qid}/answer", json={"choice": "o1"}))
            self.assertEqual(r.status_code, 403, who)
            self.assertEqual(h.db[dh.COLLECTION].docs, [])                               # nothing stored
            self.assertEqual(run(h.send(who, "GET", f"deck-height-questions/{qid}/crop")).status_code, 403, who)

    def test_an_answer_outside_the_offered_options_is_422_and_stores_nothing(self):
        h = Harness()
        qid = run(h.send("admin", "GET", "deck-height-questions")).json()["questions"][1]["id"]
        for bad in ("9'-9\"", "o9", "116", ""):
            r = run(h.send("admin", "POST", f"deck-height-questions/{qid}/answer", json={"choice": bad}))
            self.assertEqual(r.status_code, 422, (bad, r.text[:150]))
        self.assertEqual(h.db[dh.COLLECTION].docs, [])
        self.assertEqual(run(h.send("admin", "POST", f"deck-height-questions/nope/answer", json={"choice": "o1"})).status_code, 409)


class WhenTheDrawingsChange(unittest.TestCase):

    def test_a_changed_drawing_keeps_the_answer_but_no_longer_applies_it_and_asks_again(self):
        h = Harness()
        qs = run(h.send("admin", "GET", "deck-height-questions")).json()["questions"]
        run(h.send("admin", "POST", f"deck-height-questions/{qs[1]['id']}/answer", json={"choice": "o1"}))
        again = run(h.again("admin", "GET", "deck-height-questions")).json()["questions"]
        self.assertEqual(again[1]["answer"], "yes")
        self.assertEqual(again[1]["picked_option"], "o1")
        # the drawings change: the 3rd floor plan now prints 9" - and the plan_records of the project change with it
        h.slabs = [dict(r, quote=r["quote"].replace('8"', '9"')) if r["sheet_number"] == "S-202.00" else r for r in U.SLABS]
        h.db["plan_records"].docs.append({"_id": ObjectId(), "project_id": str(PROJ), "quote": "y", "created_at": "2026-12-18"})
        after = run(h.again("admin", "GET", "deck-height-questions")).json()["questions"]
        self.assertEqual(after[1]["answer"], None)                                       # asked again
        self.assertNotEqual(after[1]["id"], again[1]["id"])
        self.assertEqual(len(h.db[dh.COLLECTION].docs), 1)                                # the old answer is kept
        self.assertEqual(h.db[dh.COLLECTION].docs[0]["picked_inches"], 116.0)
        self.assertEqual(run(h.again("admin", "POST", f"deck-height-questions/{again[1]['id']}/answer", json={"choice": "o1"})).status_code, 409)

    def test_the_questions_are_read_once_per_drawings_fingerprint(self):
        h = Harness()
        for _ in range(3):
            run(h.again("admin", "GET", "deck-height-questions"))
        self.assertEqual(h.builds, 1)
        h.db["plan_records"].docs.append({"_id": ObjectId(), "project_id": str(PROJ), "quote": "z", "created_at": "2026-12-19"})
        run(h.again("admin", "GET", "deck-height-questions"))
        self.assertEqual(h.builds, 2)

    def test_the_same_as_button_appears_for_identical_options_and_is_stored_as_this_floors_answer(self):
        h = Harness()
        h.slabs = [r for r in U.SLABS if r["sheet_number"] != "S-202.00"]               # every floor offers the same heights
        qs = run(h.send("admin", "GET", "deck-height-questions")).json()["questions"]
        self.assertTrue(all(q["same_as"] is None for q in qs))                           # nothing answered yet
        run(h.again("admin", "POST", f"deck-height-questions/{qs[0]['id']}/answer", json={"choice": "o1"}))
        qs = run(h.again("admin", "GET", "deck-height-questions")).json()["questions"]
        sa = qs[1]["same_as"]
        self.assertIsNotNone(sa)
        self.assertEqual(sa["label"], "Same as the 1st floor (9'-7 1/2\")")
        r = run(h.again("pm_full", "POST", f"deck-height-questions/{qs[1]['id']}/answer",
                        json={"choice": sa["option_id"], "same_as": sa["floor"]}))
        self.assertEqual(r.status_code, 200)
        mine = [d for d in h.db[dh.COLLECTION].docs if d["_id"] == qs[1]["id"]][0]
        self.assertEqual((mine["answered_by_name"], mine["same_as_floor"], mine["floor"]), ("Pm_Full", "1st floor", "2nd floor"))


if __name__ == "__main__":
    unittest.main()
