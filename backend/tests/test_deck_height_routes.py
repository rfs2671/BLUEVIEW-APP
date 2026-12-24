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
import inspect
import os
import sys
import unittest
from fractions import Fraction
from pathlib import Path
from datetime import datetime, timezone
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
    from lib import plan_disagree
    types = dh.full_height_types(U.LEGEND)
    facts = dh.slab_facts(slabs)
    built = dh.build_questions(str(PROJ), U.LEVELS, facts, types, texts=dh.slab_texts(slabs))
    built["levels"], built["facts"] = U.LEVELS, facts
    return built, types


def _ask_id(slabs=U.SLABS):
    """The id of the one question the drawings leave open (floors that offer the same heights are ONE question)."""
    built, _types = _built(slabs)
    return dh.plan_asks(str(PROJ), built["questions"], {})["asks"][0]["id"]


class Harness:
    def __init__(self):
        self.db, self.users = _db()
        self.slabs = U.SLABS
        self.builds = 0
        self.seen = {}                  # question id -> (evidence, floor revisions), as the app holds them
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
        body = kw.get("json")
        with patch.object(server, "db", self.db), patch.object(server, "_deck_build", self._build):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://t") as c:
                head = {"Authorization": f"Bearer {tok}"}
                if method == "POST" and path.endswith("/answer") and isinstance(body, dict) and "evidence" not in body:
                    # what the app sends: what its screen showed (read now, unless the test listed the questions earlier)
                    qid = path.split("/")[1]
                    if qid not in self.seen:
                        await self._see(await c.get(f"/api/projects/{PROJ}/deck-height-questions", headers=head))
                    ev, revs = self.seen.get(qid, ("gone", {"gone": 0}))
                    kw["json"] = dict(body, evidence=ev, floor_revs=revs)
                r = await c.request(method, f"/api/projects/{PROJ}/{path}", headers=head, **kw)
                if method == "GET" and path == "deck-height-questions":
                    await self._see(r)
                if method == "POST" and r.status_code == 200 and path.split("/")[1] in self.seen:
                    qid = path.split("/")[1]
                    self.seen[qid] = (self.seen[qid][0], r.json()["floor_revs"])
                return r

    async def _see(self, r):
        if r.status_code == 200:
            for q in r.json().get("questions") or []:
                self.seen[q["id"]] = (q["evidence"], q["floor_revs"])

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
            body = r.json()
            qs = body["questions"]
            # the 2nd floor is PROPOSED by the structural plan (a person confirms it); the 1st and 7th offer the same heights: ONE question
            self.assertEqual([q["floor"] for q in qs], ["the 1st floor", "the 7th floor", "the 2nd floor"])
            self.assertEqual(body["settled"], [])
            self.assertTrue(qs[2]["proposal"] and set(qs[2]["floor_revs"].values()) == {0} and "Correct?" in qs[2]["question"])
            self.assertTrue(all(q["answer"] is None for q in qs))                        # nothing picked by default
            a = run(h.send(who, "POST", f"deck-height-questions/{qs[0]['id']}/answer", json={"choice": "o1"}))
            self.assertEqual(a.status_code, 200, (who, a.text[:200]))
            self.assertEqual(a.json()["picked"], "9'-7 1/2\"")
            self.assertIn("height picked by", a.json()["provenance"])
            doc = h.db[dh.COLLECTION].docs[0]
            self.assertEqual([(e["answered_by_name"], e["picked_slab_in"], e["key"]) for e in doc["floors"]],
                             [(who.title(), 8.5, "1ST FLOOR#1")])
        for who in ("superintendent", "cp"):
            h = Harness()
            self.assertEqual(run(h.send(who, "GET", "deck-height-questions")).status_code, 403, who)
            qid = _ask_id()
            r = run(h.send(who, "POST", f"deck-height-questions/{qid}/answer", json={"choice": "o1"}))
            self.assertEqual(r.status_code, 403, who)
            self.assertEqual(h.db[dh.COLLECTION].docs, [])                               # nothing stored
            self.assertEqual(run(h.send(who, "GET", f"deck-height-questions/{qid}/crop")).status_code, 403, who)

    def test_an_answer_outside_the_offered_options_is_422_and_stores_nothing(self):
        h = Harness()
        qid = run(h.send("admin", "GET", "deck-height-questions")).json()["questions"][0]["id"]
        for bad in ("9'-9\"", "o9", "116", ""):
            r = run(h.send("admin", "POST", f"deck-height-questions/{qid}/answer", json={"choice": bad}))
            self.assertEqual(r.status_code, 422, (bad, r.text[:150]))
        self.assertEqual(h.db[dh.COLLECTION].docs, [])
        self.assertEqual(run(h.send("admin", "POST", f"deck-height-questions/nope/answer", json={"choice": "o1"})).status_code, 409)

    def test_another_thickness_is_stored_as_the_persons_own(self):
        h = Harness()
        qs = run(h.send("admin", "GET", "deck-height-questions")).json()["questions"]
        self.assertTrue(all(q["other"]["label"] == "Another thickness" for q in qs))
        r = run(h.send("admin", "POST", f"deck-height-questions/{qs[0]['id']}/answer", json={"choice": "slab:10.25"}))
        self.assertEqual(r.status_code, 200, r.text[:200])
        self.assertIn('Admin entered 10.25"', r.json()["provenance"])
        rows = h.db[dh.COLLECTION].docs[0]["floors"]
        self.assertTrue(all(e["entered"] and e["entered_by"] == "Admin" for e in rows), rows)
        before = len(rows)
        for bad in ("slab:3", "slab:37", "slab:10.3"):
            r = run(h.send("admin", "POST", f"deck-height-questions/{qs[0]['id']}/answer", json={"choice": bad}))
            self.assertEqual(r.status_code, 422, (bad, r.text[:150]))
        self.assertEqual(len(h.db[dh.COLLECTION].docs[0]["floors"]), before)

    def test_a_floor_question_id_of_a_proposed_floor_is_not_the_confirm_question(self):
        """The single floor's own build-time id is not a listed question (the confirm question's id is): 409, nothing stored."""
        h = Harness()
        built, _t = _built(U.SLABS)
        settled_id = next(q["id"] for q in built["questions"] if q["state"] == "settled")
        self.assertNotIn(settled_id, [q["id"] for q in run(h.send("admin", "GET", "deck-height-questions")).json()["questions"]])
        r = run(h.send("admin", "POST", f"deck-height-questions/{settled_id}/answer", json={"choice": "o1"}))
        self.assertEqual(r.status_code, 409)
        self.assertEqual(h.db[dh.COLLECTION].docs, [])


class WhenTheDrawingsChange(unittest.TestCase):

    def test_a_changed_drawing_keeps_the_answer_but_no_longer_applies_it_and_asks_again(self):
        h = Harness()
        qs = run(h.send("admin", "GET", "deck-height-questions")).json()["questions"]
        for q in qs[:2]:                                                                   # floors 1 and 7: one question each
            run(h.send("admin", "POST", f"deck-height-questions/{q['id']}/answer", json={"choice": "o1"}))
        again = run(h.again("admin", "GET", "deck-height-questions")).json()["questions"]
        self.assertEqual([q["answer"] for q in again], ["yes", "yes", None])             # what is saved, then the proposal that waits
        # the drawings change: the architect's slab now prints 9" - and the plan_records of the project change with it
        h.slabs = [dict(r, quote=r["quote"].replace('8.5"', '9"')) if r["record_type"] == "schedule" else r for r in U.SLABS]
        h.db["plan_records"].docs.append({"_id": ObjectId(), "project_id": str(PROJ), "quote": "y", "created_at": "2026-12-18"})
        after = run(h.again("admin", "GET", "deck-height-questions")).json()["questions"]
        self.assertEqual([q["answer"] for q in after], [None, None, None])                # asked again, one question per floor
        self.assertNotEqual(after[0]["id"], qs[0]["id"])
        self.assertEqual(len(h.db[dh.COLLECTION].docs), 1)                                # the old answer is kept
        self.assertEqual(h.db[dh.COLLECTION].docs[0]["floors"][0]["picked_slab_in"], 8.5)
        self.assertEqual(run(h.again("admin", "POST", f"deck-height-questions/{qs[0]['id']}/answer", json={"choice": "o1"})).status_code, 409)

    def test_the_questions_are_read_once_per_drawings_fingerprint(self):
        h = Harness()
        server._DECK_BUILT.clear()
        for _ in range(3):
            run(h.again("admin", "GET", "deck-height-questions"))
        self.assertEqual(h.builds, 1)
        builds = h.builds
        h.db["plan_records"].docs.append({"_id": ObjectId(), "project_id": str(PROJ), "quote": "z", "created_at": "2026-12-19"})
        run(h.again("admin", "GET", "deck-height-questions"))
        self.assertEqual(h.builds, builds + 1)


class AStoredPickThatTheStructuralPlanContradicts(unittest.TestCase):

    def _stored(self, h, inches):
        # given while the drawings showed what they show now (a stored answer with no evidence is asked again: test_deck_review_1133g)
        built = run(h._build(str(PROJ)))[0]["questions"]
        evidence = {dh.floor_key(q): q["evidence"] for q in built if q["level_token"] == "FLOOR_2"}
        h.db[dh.COLLECTION].docs.append({"_id": "old-1", "evidence": evidence, "project_id": str(PROJ), "answer": dh.PICK, "picked_inches": inches,
                                         "picked_text": "9'-7 1/2\"", "level_token": "FLOOR_2", "level": "2ND FLOOR", "floor": "2nd floor",
                                         "input_hash": "older", "answered_by_name": "Roy", "answered_by_role": "Admin",
                                         "answered_at": datetime(2026, 12, 20, 12, tzinfo=timezone.utc)})

    def test_both_are_shown_nothing_is_applied_and_the_stored_pick_is_untouched(self):
        h = Harness()
        self._stored(h, 115.5)
        body = run(h.send("admin", "GET", "deck-height-questions")).json()
        conflict = next(q for q in body["questions"] if q["conflict"])
        self.assertEqual([o["label"] for o in conflict["options"]], ['Yes, 8" slab', 'No, keep 8.5"'])
        self.assertEqual(conflict["question"], 'The 2nd floor: S-202.00 prints an 8" slab. Use 8"?')
        self.assertEqual(conflict["where"], 'Roy answered 8.5" on Dec 20. With 8", full-height walls would be 9\'-8" (with 8.5", 9\'-7 1/2").')
        self.assertEqual(body["settled"], [])                                               # the 2nd floor is NOT shown as settled
        self.assertEqual(h.db[dh.COLLECTION].docs[0]["picked_inches"], 115.5)
        r = run(h.again("admin", "POST", f"deck-height-questions/{conflict['id']}/answer", json={"choice": "o1"}))
        self.assertEqual(r.status_code, 200, r.text[:200])
        self.assertEqual(len(h.db[dh.COLLECTION].docs), 2)                                  # the old pick is kept beside the new answer
        after = run(h.again("admin", "GET", "deck-height-questions")).json()
        self.assertEqual(after["settled"], [])
        self.assertEqual(next(q for q in after["questions"] if q["floor"] == "2nd floor")["answer"], "yes")     # the choice after seeing both is the confirmation, listed as answered
        self.assertFalse(any(q["conflict"] for q in after["questions"]))

    def test_a_pick_equal_to_the_structural_plan_is_kept_and_nothing_is_asked(self):
        h = Harness()
        self._stored(h, 116.0)
        body = run(h.send("admin", "GET", "deck-height-questions")).json()
        self.assertEqual(body["settled"], [])
        self.assertEqual(next(q for q in body["questions"] if q["floor"] == "2nd floor")["answer"], "yes")   # a person's stored pick equal to the proposal IS the yes
        self.assertFalse(any(q.get("proposal") for q in body["questions"]))
        self.assertFalse(any(q["conflict"] for q in body["questions"]))
        self.assertEqual(h.db[dh.COLLECTION].docs[0]["picked_inches"], 116.0)


class AQuestionTheScreenListsAsAnsweredCanBeOpenedAndChanged(unittest.TestCase):
    """Codex 2: a person who resolves a structural conflict by KEEPING their earlier height leaves the floor `decided`;
    the list shows its floor question among the answered ones, and that question's crop and answer routes must work."""

    def _decided(self):
        h = Harness()
        AStoredPickThatTheStructuralPlanContradicts._stored(None, h, 115.5)
        conflict = next(q for q in run(h.send("admin", "GET", "deck-height-questions")).json()["questions"] if q["conflict"])
        keep = next(o["id"] for o in conflict["options"] if o["keep"])
        r = run(h.again("admin", "POST", f"deck-height-questions/{conflict['id']}/answer", json={"choice": keep}))
        self.assertEqual(r.status_code, 200, r.text[:200])
        listed = run(h.again("admin", "GET", "deck-height-questions")).json()
        floor2 = next(q for q in listed["questions"] if q["floor"] == "2nd floor")      # listed as an answered question
        self.assertEqual(floor2["answer"], "yes")
        return h, floor2

    def _crop(self, h, qid):
        from io import BytesIO
        from PIL import Image
        b = BytesIO()
        Image.new("RGB", (30, 20), (250, 204, 21)).save(b, "PNG")

        async def items(_pid):
            return [], {}, {}

        async def pdf(*a, **k):
            return "unused.pdf"

        class Pg:
            def close(self):
                pass
        with patch.object(server, "_spot_current_items", items), patch.object(server, "_spot_pdf", pdf), \
                patch("lib.plan_page.open_page", lambda *a, **k: Pg()), \
                patch.object(dh, "render_crop_info", lambda *a, **k: (b.getvalue(), True)):
            return run(h.again("admin", "GET", f"deck-height-questions/{qid}/crop"))

    def test_the_listed_question_opens_its_picture(self):
        h, q = self._decided()
        r = self._crop(h, q["id"])
        self.assertEqual(r.status_code, 200, r.text[:200])
        self.assertTrue(r.json()["image"].startswith("data:image/png;base64,"))

    def test_the_listed_question_takes_a_changed_answer_and_the_latest_wins(self):
        h, q = self._decided()
        r = run(h.again("admin", "POST", f"deck-height-questions/{q['id']}/answer", json={"choice": "o1"}))
        self.assertEqual(r.status_code, 200, r.text[:200])

    def test_a_proposed_floor_is_openable_through_its_confirm_question(self):
        h = Harness()
        qs = run(h.send("admin", "GET", "deck-height-questions")).json()["questions"]
        conf = next(q for q in qs if q["proposal"])
        self.assertEqual(self._crop(h, conf["id"]).status_code, 200)


class TheContradictionIsListedWithItsPlaces(unittest.TestCase):

    def test_the_slab_difference_is_one_finding_with_places(self):
        h = Harness()
        with patch.object(server, "_spot_health_docs", lambda pid, **_how: _async([])):
            r = run(h.send("admin", "GET", "drawing-disagreements"))
        self.assertEqual(r.status_code, 200, r.text[:300])
        body = r.json()
        self.assertEqual(body["state"], "found")
        self.assertEqual(body["count"], 1)
        f = body["findings"][0]
        self.assertEqual(f["kind"], "drawings_disagree_slab")
        self.assertIn('Not used yet: the structural plans say 8" on floor 3', f["sentence"])
        self.assertIn("8.5", f["sentence"])
        self.assertEqual([p["sheet"] for p in f["places"]][0], "S-202.00")


class AGroupAlreadyAnsweredStaysOpenable(unittest.TestCase):
    """Codex 4: the screen keeps a group question it has presented; going Back to change its saved answer, or opening its
    slab drawing, must work while the drawings are unchanged (and be refused once they change)."""

    def test_the_group_answer_can_be_changed_and_its_drawing_opened(self):
        h = Harness()
        gid = run(h.send("admin", "GET", "deck-height-questions")).json()["questions"][0]["id"]
        self.assertEqual(run(h.again("admin", "POST", f"deck-height-questions/{gid}/answer", json={"choice": "o1"})).status_code, 200)
        r = run(h.again("admin", "POST", f"deck-height-questions/{gid}/answer", json={"choice": "not_sure"}))
        self.assertEqual(r.status_code, 200, r.text[:200])
        c = AQuestionTheScreenListsAsAnsweredCanBeOpenedAndChanged._crop(self, h, gid)
        self.assertEqual(c.status_code, 200, c.text[:200])
        # the drawings change: the group is not the one the drawings pose any more
        h.slabs = [dict(r_, quote=r_["quote"].replace('8.5"', '9"')) if r_["record_type"] == "schedule" else r_ for r_ in U.SLABS]
        h.db["plan_records"].docs.append({"_id": ObjectId(), "project_id": str(PROJ), "quote": "y", "created_at": "2026-12-18"})
        self.assertEqual(run(h.send("admin", "POST", f"deck-height-questions/{gid}/answer", json={"choice": "o1"})).status_code, 409)


class AConflictAnsweredStaysOpenableAndKeepsItsAcknowledgement(unittest.TestCase):
    """Codex 6 and 7: a conflict question the screen has already shown can be changed and its drawing opened while the
    drawings are unchanged (409 once they change); re-saving a decided floor's height keeps that the person chose
    after being shown the structural figure, so its wall SF does not vanish."""

    def _conflict(self, h):
        AStoredPickThatTheStructuralPlanContradicts._stored(None, h, 115.5)
        return next(q for q in run(h.send("admin", "GET", "deck-height-questions")).json()["questions"] if q["conflict"])

    def _answer(self, h, qid, choice):
        return run(h.again("admin", "POST", f"deck-height-questions/{qid}/answer", json={"choice": choice}))

    def test_a_conflict_answered_either_way_can_be_changed_and_its_drawing_opened(self):
        for first in ("Your earlier pick", "Structural plan"):
            h = Harness()
            c = self._conflict(h)
            pick = lambda lead: next(o["id"] for o in c["options"] if o["keep"] == (lead == "Your earlier pick"))
            self.assertEqual(self._answer(h, c["id"], pick(first)).status_code, 200)
            r = self._answer(h, c["id"], pick("Your earlier pick" if first == "Structural plan" else "Structural plan"))
            self.assertEqual(r.status_code, 200, (first, r.text[:200]))
            cr = AQuestionTheScreenListsAsAnsweredCanBeOpenedAndChanged._crop(self, h, c["id"])
            self.assertEqual(cr.status_code, 200, (first, cr.text[:200]))

    def test_a_changed_drawing_refuses_the_old_conflict(self):
        h = Harness()
        c = self._conflict(h)
        self.assertEqual(self._answer(h, c["id"], c["options"][1]["id"]).status_code, 200)
        h.slabs = [dict(r, quote=r["quote"].replace('SLAB THICKNESS AT FLOOR, U.O.N.: 8"', 'SLAB THICKNESS AT FLOOR, U.O.N.: 7"')) for r in U.SLABS]
        h.db["plan_records"].docs.append({"_id": ObjectId(), "project_id": str(PROJ), "quote": "y", "created_at": "2026-12-18"})
        self.assertEqual(run(h.send("admin", "POST", f"deck-height-questions/{c['id']}/answer", json={"choice": "o1"})).status_code, 409)

    def test_saving_a_decided_floors_same_height_again_keeps_the_floor_decided(self):
        h = Harness()
        c = self._conflict(h)
        keep = next(o["id"] for o in c["options"] if o["keep"])
        self.assertEqual(self._answer(h, c["id"], keep).status_code, 200)
        floor2 = next(q for q in run(h.again("admin", "GET", "deck-height-questions")).json()["questions"] if q["floor"] == "2nd floor")
        same = next((o["id"] for o in floor2["options"] if o["label"] == "9'-7 1/2\"" or "Walls would be 9'-7 1/2\"." in o["detail"]), None)
        self.assertIsNotNone(same, floor2["options"])
        self.assertEqual(self._answer(h, floor2["id"], same).status_code, 200)
        after = run(h.again("admin", "GET", "deck-height-questions")).json()
        self.assertFalse(any(q["conflict"] for q in after["questions"]), "the conflict came back")
        self.assertEqual(next(q for q in after["questions"] if q["floor"] == "2nd floor")["answer"], "yes")


class ARebuildNeverRaises(unittest.TestCase):
    """Codex 10: revised drawings that drop the structural note must give 409/404 for a conflict (or group) question the
    screen still holds, never a 500."""

    def test_a_conflict_whose_structural_figure_is_gone_is_refused_not_a_crash(self):
        h = Harness()
        c = AConflictAnsweredStaysOpenableAndKeepsItsAcknowledgement._conflict(None, h)
        keep = next(o["id"] for o in c["options"] if o["keep"])
        self.assertEqual(run(h.again("admin", "POST", f"deck-height-questions/{c['id']}/answer", json={"choice": keep})).status_code, 200)
        h.slabs = [r for r in U.SLABS if r["sheet_number"] != "S-202.00"]           # revised drawings: no structural slab note
        h.db["plan_records"].docs.append({"_id": ObjectId(), "project_id": str(PROJ), "quote": "y", "created_at": "2026-12-19"})
        r = run(h.send("admin", "POST", f"deck-height-questions/{c['id']}/answer", json={"choice": keep}))
        self.assertEqual(r.status_code, 409, r.text[:200])
        cr = AQuestionTheScreenListsAsAnsweredCanBeOpenedAndChanged._crop(self, h, c["id"])
        self.assertEqual(cr.status_code, 404, cr.text[:200])


class ThePictureNoteKeepsItsNotesBoxThroughTheRealRetrieval(unittest.TestCase):
    """Codex 9: _deck_build's own queries must fetch the REINFORCEMENT LEGEND schedule of the note's page, or the slab crop
    shows the whole sheet instead of the zoom (region None)."""

    def test_the_note_has_its_zoom_region_after_the_production_queries(self):
        db = AsyncFakeDB()
        for r in (U.ROOF_NOTE, U.GRID):
            db["plan_records"].docs.append(dict(r, _id=ObjectId(), project_id=str(PROJ)))

        async def pages(pid, retrieval=False, **_how):
            return ["s205"]

        async def no_levels(*a, **k):
            return None
        with patch.object(server, "db", db), patch.object(server, "_current_record_page_ids", pages), \
                patch.object(server, "_level_evidence", no_levels):
            built, _types, facts = run(server._deck_build(str(PROJ)))
        note = next(f for f in facts if f["sheet"] == "S-205.00")
        self.assertIsNotNone(note["region"], "the note's notes-box zoom was lost: the legend schedule was not retrieved")


class RetrievalFetchesEverySpellingTheParsersAccept(unittest.TestCase):
    """Codex 16: the records _deck_build fetches must include every phrase the slab parsers read, or a parser's answer
    silently depends on which spelling the retrieval happened to list. Phrases are sent through the PRODUCTION retrieval."""

    def _build(self, extra):
        db = AsyncFakeDB()
        for r in [U.rec('SLAB THICKNESS AT FLOOR, U.O.N.: 8"', "S-202.00", "3RD FLOOR FRAMING PLAN", page="s202"), *extra]:
            db["plan_records"].docs.append(dict(r, _id=ObjectId(), project_id=str(PROJ)))

        async def pages(pid, retrieval=False, **_how):
            return ["s202"]

        async def no_levels(*a, **k):
            return None
        with patch.object(server, "db", db), patch.object(server, "_current_record_page_ids", pages), \
                patch.object(server, "_level_evidence", no_levels):
            return run(server._deck_build(str(PROJ)))

    def test_a_local_exception_in_every_spelling_reaches_the_general_figure(self):
        for phrase in ('10" THK. SLAB AT TRANSFER BEAMS', '10" THK SLAB AT TRANSFER BEAMS', '10" THICK CONCRETE SLAB AT TRANSFER BEAMS',
                       '10\u201d THICK SLAB AT TRANSFER BEAMS', '10" thick slab at transfer beams'):
            _b, _t, facts = self._build([U.rec(phrase, "S-202.00", "3RD FLOOR FRAMING PLAN", page="s202")])
            note = next(f for f in facts if f["sheet"] == "S-202.00")
            self.assertEqual([o["inches"] for o in note["others"]], [10.0], phrase)

    def test_every_phrase_a_slab_parser_accepts_passes_the_production_predicate(self):
        import re as _re
        from lib import plan_deck_height as D
        rx = D.retrieval_regex()
        self.assertIn("retrieval_regex", inspect.getsource(server._deck_build))      # the build uses this predicate, not its own
        db = AsyncFakeDB()
        samples = {
            D._NOTE: ['SLAB THICKNESS AT FLOOR, U.O.N.: 8"', 'SLAB THICKNESS AT FLOOR: 8"', 'SLAB THICKNESS: 8.5"', 'SLAB THICKNESS AT FLOOR U.O.N. 8\u201d'],
            D._LOCAL: ['10" THK. SLAB', '10" THK SLAB', '10" THICK CONCRETE SLAB', '10\u201d THICK SLAB'],
            D._FLOOR_TYPE: ['FLOOR TYPE: REGULAR FLOOR | DESCRIPTION: 8.5" IN-CAST MONOLITHIC SLAB'],
            D._SLAB_IN: ['8.5" IN-CAST MONOLITHIC SLAB', '8" CONCRETE SLAB', '8\u201d SLAB'],
            D._DETAIL_SLAB: ['10" IN-CAST MONOLITHIC SLAB', '10" THICK ON SITE-POURED CONCRETE SLAB'],
            D._SL_TAG: ['SLAB: SL-3', 'SL2'],
            # the wall-type legend's own words (review of #1133): every phrasing FULL_HEIGHT accepts is fetched, and a thickness
            # printed as a mixed number or a vulgar fraction is fetched by the pattern that reads it
            D._ELEV: ['T.O. BULKHEAD EL. 82\'-4"', 'T.O. SLAB ELEVATOR BULKHEAD 97\'-4"'],
            D.FULL_HEIGHT: ['SLAB TO UNDERSIDE OF DECK', 'SLAB TO DECK ABOVE', 'FLOOR TO THE STRUCTURE ABOVE'],
        }
        samples[D._NOTE] += ['SLAB THICKNESS AT FLOOR, U.O.N.: 8 1/2"', 'SLAB THICKNESS: 8-1/2"', 'SLAB THICKNESS: 8\u00bd"']
        samples[D._LOCAL] += ['9-1/2" THK. SLAB', '9\u00bd" THICK SLAB']
        n = 0
        for parser, phrases in samples.items():
            for ph in phrases:
                self.assertTrue(parser.search(ph), ("the parser does not accept its own sample", ph))
                db["plan_records"].docs.append({"_id": ObjectId(), "project_id": str(PROJ), "page_id": "p", "quote": ph})
                n += 1
        got = run(db["plan_records"].find({"project_id": str(PROJ), "quote": {"$regex": rx, "$options": "i"}}).to_list(1000))
        self.assertEqual(len(got), n, sorted({d["quote"] for d in db["plan_records"].docs} - {d["quote"] for d in got}))
        # the REINFORCEMENT LEGEND notes box (a schedule record): its position is what zooms the note
        legend = 'Schedule 1 | | | REINFORCEMENT LEGEND: AB AT | (readings disagree)'
        self.assertTrue(_re.search(rx, legend, _re.I))


class AReachedRetrievalCapRefusesInsteadOfBuildingOnPartOfTheData(unittest.TestCase):
    """Reaching the cap must never leave a build made from whichever records the query happened to return first."""

    def _build(self, cap, n_extra):
        db = AsyncFakeDB()
        rows = [U.rec('SLAB THICKNESS AT FLOOR, U.O.N.: 8"', "S-202.00", "3RD FLOOR FRAMING PLAN", page="s202")]
        rows += [U.rec(f'{8 + i}" CONCRETE SLAB', "S-202.00", "3RD FLOOR FRAMING PLAN", rt="text", page="s202") for i in range(n_extra)]
        for r in rows:
            db["plan_records"].docs.append(dict(r, _id=ObjectId(), project_id=str(PROJ)))

        async def pages(pid, retrieval=False, **_how):
            return ["s202"]

        async def no_levels(*a, **k):
            return None
        with patch.object(server, "db", db), patch.object(server, "_current_record_page_ids", pages), \
                patch.object(server, "_level_evidence", no_levels), patch.object(server, "LEVEL_EVIDENCE_MAX", cap):
            return run(server._deck_build(str(PROJ)))

    def test_at_the_cap_it_builds_and_over_it_it_refuses_honestly(self):
        built, _t, facts = self._build(cap=10, n_extra=4)                      # 5 records, cap 10: all read
        self.assertTrue(any(f["sheet"] == "S-202.00" for f in facts))
        built, _t, facts = self._build(cap=5, n_extra=4)                       # exactly the cap: all read
        self.assertTrue(any(f["sheet"] == "S-202.00" for f in facts))
        built, _t, facts = self._build(cap=3, n_extra=4)                       # more than the cap: no partial build
        self.assertEqual(built["questions"], [])
        self.assertEqual(facts, [])
        self.assertIn("too many", built["why_none"])


class TheListCarriesTheFindingsExtraDetail(unittest.TestCase):
    """Codex 3: slab_findings() puts the printed fire rating and a local-thickness exception in `more`; the list route
    must pass it on, or the screen's "tap to expand" shows nothing."""

    def test_a_slab_finding_in_the_list_carries_its_more(self):
        h = Harness()
        h.slabs = U.SLABS + [U.rec('FLOOR TYPE: REGULAR FLOOR | DESCRIPTION: 8.5" IN-CAST MONOLITHIC SLAB | UL DESIGN: UL DESIGN #D502 | FIRE RATING: 4 HR RATED',
                                   "A-401.00", rt="schedule", tier="schedule_cell", page="a401")]
        with patch.object(server, "_spot_health_docs", lambda pid, **_how: _async([])):
            r = run(h.send("admin", "GET", "drawing-disagreements"))
        self.assertEqual(r.status_code, 200, r.text[:300])
        f = r.json()["findings"][0]
        self.assertEqual(f["kind"], "drawings_disagree_slab")
        self.assertIn("A fact to check: the architect's 4 hour fire-rated floor assembly (UL design D502)", f.get("more") or "")


class TheListIsWordedFromTheAnswersAsTheyAre(unittest.TestCase):
    def test_a_stored_height_that_differs_is_not_listed_as_used(self):
        h = Harness()
        AStoredPickThatTheStructuralPlanContradicts._stored(None, h, 115.5)
        with patch.object(server, "_spot_health_docs", lambda pid, **_how: _async([])):
            f = run(h.send("admin", "GET", "drawing-disagreements")).json()["findings"][0]
        self.assertTrue(f["sentence"].startswith("Not used yet:"), f["sentence"][:120])
        self.assertIn("neither is used until a person chooses", f["sentence"])


class AKeptHeightTheDrawingsNoLongerOfferIsShownAndConfirmable(unittest.TestCase):
    def test_the_kept_height_is_an_option_picked_and_can_be_saved_again(self):
        h = Harness()
        AStoredPickThatTheStructuralPlanContradicts._stored(None, h, 117.0)
        h.db[dh.COLLECTION].docs[0]["against_structural_in"] = 116.0           # kept 9'-9" after being shown the 9'-8"
        h.db[dh.COLLECTION].docs[0]["height_text"] = "9'-9\""
        q = next(q for q in run(h.send("admin", "GET", "deck-height-questions")).json()["questions"] if q["floor"] == "2nd floor")
        self.assertEqual(q["answer"], "yes")
        picked = next(o for o in q["options"] if o["id"] == q["picked_option"])
        self.assertEqual(picked["label"], '7" slab')
        self.assertTrue(picked["detail"].startswith("An earlier answer. Walls would be "), picked["detail"])
        r = run(h.again("admin", "POST", f"deck-height-questions/{q['id']}/answer", json={"choice": picked["id"]}))
        self.assertEqual(r.status_code, 200, r.text[:200])
        self.assertEqual(r.json()["picked"], "9'-9\"")


class TheCachedSummaryRebuildsWhenAnswerOrderChanges(unittest.TestCase):
    """Codex 14: which answer wins is decided by answered_at (and the fields resolve() reads); the takeoff summary cache's
    fingerprint must move when any of them does, or the cached summary keeps a height the questions no longer apply."""

    def _fp(self, doc_changes):
        db = AsyncFakeDB()
        base = {"_id": "g1", "project_id": str(PROJ), "answer": dh.PICK, "input_hash": "h", "picked_inches": 115.5,
                "picked_text": "9'-7 1/2\"", "floor_keys": ["FLOOR_1"], "level_token": "FLOOR_1", "against_structural_in": None,
                "answered_at": datetime(2026, 12, 20, 12, tzinfo=timezone.utc)}
        db[dh.COLLECTION].docs.append(dict(base, **doc_changes))
        col = db[dh.COLLECTION]
        plain = col.find

        def projecting(flt=None, proj=None, *a, **k):          # the fake ignores a projection; Mongo does not
            cur = plain(flt, *a, **k)
            if proj:
                keep = [k_ for k_, v in proj.items() if v] + ([] if proj.get("_id") == 0 else ["_id"])
                cur._docs = [{k_: d[k_] for k_ in keep if k_ in d} for d in cur._docs]
            return cur
        col.find = projecting
        with patch.object(server, "db", db):
            return run(server._takeoff_summary_fingerprint(str(PROJ)))

    def test_every_field_resolve_reads_moves_the_fingerprint(self):
        base = self._fp({})
        self.assertEqual(base, self._fp({}))
        for change in ({"answered_at": datetime(2026, 12, 21, 12, tzinfo=timezone.utc)}, {"against_structural_in": 116.0},
                       {"floor_keys": ["FLOOR_1", "FLOOR_7"]}, {"level_token": "FLOOR_7"}, {"picked_text": "9'-9\""},
                       {"answer": dh.NOT_SURE}, {"picked_inches": 117.0}):
            self.assertNotEqual(base, self._fp(change), change)


async def _async(v):
    return v


if __name__ == "__main__":
    unittest.main()
