"""WHICH ROOM IS THIS, WHICH AREA IS RIGHT (lib.plan_room_questions), through the reading and the real app.

Every sheet here is made up in code: labels, "APT #" tags and an apartment table are placed as words, read by lib.plan_areas, and
the rows are asked about. Then real requests through server.app over a fake database.
Run alone: python -m pytest tests/test_room_area_questions.py"""
from __future__ import annotations

import asyncio
import copy
import os
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(Path(__file__).resolve().parent))
for k, v in {"MONGO_URL": "mongodb://localhost:27017", "DB_NAME": "smoke_test", "JWT_SECRET": "smoke_test_secret",
             "APP_BASE_URL": "https://app.levelog.com"}.items():
    os.environ.setdefault(k, v)

import httpx  # noqa: E402
from bson import ObjectId  # noqa: E402

import server  # noqa: E402
from async_fake_mongo import AsyncFakeDB  # noqa: E402
from lib import plan_areas as A  # noqa: E402
from lib import plan_room_questions as rq  # noqa: E402
from test_plan_areas_printed_room_labels import _label, _table, _words  # noqa: E402

NOW = datetime(2026, 12, 28, 15, tzinfo=timezone.utc)


def tag(units, x, y):
    return _words("APT #", x, y) + _words(units, x - 4, y + 11)


#: three apartments: 2A agrees; 2B is 95 on the plan and 86 in the table; 2C is on the plan only (81)
PLAN = (_label("BEDROOM", "117SF", 200, 200) + tag("2A", 200, 260) + _label("BEDROOM", "95SF", 600, 200) + tag("2B", 600, 260)
        + _label("BEDROOM", "81SF", 1000, 200) + tag("2C", 1000, 260) + _label("LOBBY", "310SF", 200, 700) + _label("KITCHEN", "80SF", 600, 700))
TABLE = ["APT 2A", ("BEDROOM", "117"), "APT 2B", ("BEDROOM", "86")]


def table():
    return _table(TABLE)


class Page:
    def __init__(self, ws):
        self.directed_word_boxes = ws


def read(ws, sheet="A-102", n=2, track="filed", levels=(), fh=None, title="2ND FLOOR PLAN"):
    rows = A.area_rows(A.stated_only(Page(ws), "the rooms on this plan were not outlined"),
                       {"file_id": f"f-{track}", "file_hash": fh or f"h-{track}", "page_number": n, "page_id": f"{track}-{n}", "sheet_number": sheet,
                        "sheet_title": title, "drawing_track": track}, track=track)
    for r in rows:
        if levels:
            r["payload"]["typical_levels"] = list(levels)
    return rows


def answer(u, value, choice=None, name="Ann Lee", uid="1", prior=None):
    return dict(rq.make_answer("p", "c", u, value, choice=choice, user_id=uid, name=name, role="pm", now=NOW, prior=prior), rev=1)


def counted(rows):
    return sorted((r["payload"]["name"], r["payload"]["printed_sf"]) for r in rows if A.stated_kind(r) in ("twice", "plan", "table"))


def unread(n=1, sf="15SF", x=300, y=1000):
    """`n` places with an area and no name, far from each other."""
    return [w for i in range(n) for w in _words(sf if n == 1 else f"{15 + i}SF", x + 220 * (i % 6), y + 200 * (i // 6))]


class TheTwoAreas(unittest.TestCase):
    def setUp(self):
        self.rows = read(PLAN + table())
        self.u = rq.asked(self.rows, {})["units"][0]

    def test_the_one_disagreement_is_asked_with_both_places(self):
        got = rq.asked(self.rows, {})
        self.assertEqual([(u["kind"], u["printed"], u["table"], u["places"][0]["units"]) for u in got["units"]], [(rq.AREA_Q, 95.0, 86.0, ["2B"])])
        q = rq.person_question(got["units"][0], {}, 1, 1)
        self.assertEqual((q["question"], [c["text"] for c in q["choices"]], q["buttons"]),
                         ("Which one is right?", ["95 sq ft, as on the plan", "86 sq ft, as in the apartment table"],
                          {"no": "They are two different rooms", "not_sure": "Not sure"}))
        self.assertIsNone(q["prefill"])
        self.assertEqual(len(rq.crop_targets(got["units"][0])), 2)
        self.assertEqual([(x["says"], x["why"]) for x in got["not_asked"]], [("81 sq ft printed for BEDROOM", rq.NOT_ASKED_NO_ROW)])

    def test_the_pick_is_the_rooms_area_and_the_room_is_counted_once(self):
        for choice, sf in (("plan", 95.0), ("table", 86.0)):
            new = rq.apply(self.rows, {self.u["id"]: answer(self.u, "yes", choice)})
            self.assertEqual([v for n, v in counted(new) if n == "BEDROOM"], sorted([81.0, sf, 117.0]))
            said = [A.stated_text(r)["sentence"] for r in new if r["payload"].get("person_says")]
            self.assertTrue(any("picked by Ann Lee" in s for s in said), said)

    def test_two_different_rooms_count_the_plans_and_leave_the_others_as_they_were(self):
        new = rq.apply(self.rows, {self.u["id"]: answer(self.u, "no")})
        self.assertIn(("BEDROOM", 95.0), counted(new))
        self.assertNotIn(("BEDROOM", 81.0), counted(new))

    def test_not_sure_and_no_answer_change_nothing(self):
        self.assertEqual(rq.apply(self.rows, {}), self.rows)
        self.assertEqual(rq.apply(self.rows, {self.u["id"]: answer(self.u, "not_sure")}), self.rows)

    def test_the_rows_given_are_never_changed(self):
        keep = copy.deepcopy(self.rows)
        rq.apply(self.rows, {self.u["id"]: answer(self.u, "yes", "plan")})
        self.assertEqual(self.rows, keep)

    def test_the_difference_stays_on_the_architects_list(self):
        for a in ({}, {self.u["id"]: answer(self.u, "yes", "plan")}, {self.u["id"]: answer(self.u, "yes", "table")}, {self.u["id"]: answer(self.u, "no")}):
            said = [f["sentence"] for f in rq.findings(self.rows, a)]
            self.assertEqual(len(said), 2)
            self.assertTrue(any("95 SF" in s and "86 SF" in s for s in said))
            self.assertTrue(any("81 SF" in s for s in said))

    def test_a_changed_drawing_is_asked_again_and_the_old_answer_is_not_used(self):
        a = {self.u["id"]: answer(self.u, "yes", "plan")}
        for rows in (read(PLAN + table(), fh="h-new"), read([(w[0].replace("95SF", "96SF"),) + w[1:] for w in PLAN] + table())):
            self.assertEqual(rq.apply(rows, a), rows)
            u = rq.asked(rows, a)["units"][0]
            self.assertIsNone(rq.person_question(u, a, 1, 1)["answer"])
        q = rq.person_question(rq.asked(read(PLAN + table(), fh="h-new"), a)["units"][0], a, 1, 1)
        self.assertIn("asked again", q["help"])

    def test_two_people_who_disagree_settle_nothing_until_it_is_looked_at(self):
        one = answer(self.u, "yes", "plan")
        two = answer(self.u, "yes", "table", name="Bo Day", uid="2", prior=one)
        two["answered_at"] = NOW.replace(hour=16)
        self.assertEqual(rq.apply(self.rows, {self.u["id"]: two}), self.rows)
        self.assertIn("disagree", rq.person_question(self.u, {self.u["id"]: two}, 1, 1)["help"])
        three = answer(self.u, "yes", "table", name="Bo Day", uid="2", prior=two)
        three["answered_at"] = NOW.replace(hour=17)
        self.assertIn(("BEDROOM", 86.0), counted(rq.apply(self.rows, {self.u["id"]: three})))

    def test_a_label_by_an_apartment_whose_row_has_its_label_is_not_paired_with_it(self):
        rows = read(_label("BEDROOM", "117SF", 200, 200) + _label("BEDROOM", "95SF", 200, 320) + tag("2A", 200, 260) + table())
        self.assertEqual(rq.asked(rows, {})["units"], [])

    def test_a_reading_from_before_says_it_has_to_be_read_again(self):
        old = copy.deepcopy(self.rows)
        for r in old:
            r["payload"].pop("near_apt", None)
        got = rq.asked(old, {})
        self.assertEqual((got["units"], {x["why"] for x in got["not_asked"]}), ([], {rq.NOT_ASKED_OLD}))


class TheSameRoomOnMoreFloors(unittest.TestCase):
    def test_a_sheet_for_three_floors_is_asked_once_and_counts_three_times(self):
        rows = read(PLAN + table(), levels=("2", "3", "4"))
        us = rq.asked(rows, {})["units"]
        self.assertEqual([u["rooms"] for u in us], [3])
        self.assertIn("floors 2, 3 and 4", rq.person_question(us[0], {}, 1, 1)["help"])

    def test_the_same_place_on_another_sheet_is_the_same_question(self):
        up = [(w[0].replace("2", "3") if w[0] in ("2A", "2B", "2C") else w[0],) + w[1:] for w in PLAN + table()]
        rows = read(PLAN + table()) + read(up, "A-103", 3, title="3RD FLOOR PLAN")
        us = rq.asked(rows, {})["units"]
        self.assertEqual([[p["sheet"] for p in u["places"]] for u in us], [["A-102", "A-103"]])
        new = rq.apply(rows, {us[0]["id"]: answer(us[0], "yes", "plan")})
        self.assertEqual([v for n, v in counted(new) if n == "BEDROOM"], [81.0, 81.0, 95.0, 95.0, 117.0, 117.0])

    def test_another_place_on_another_sheet_is_another_question(self):
        moved = [(w[0], w[1] + 90, w[2] + 90, w[3] + 90, w[4] + 90, w[5]) for w in PLAN]
        us = rq.asked(read(PLAN + table()) + read(moved + table(), "A-103", 3), {})["units"]
        self.assertEqual(len(us), 2)

    def test_an_answer_for_one_set_of_drawings_says_nothing_of_the_other(self):
        rows = read(PLAN + table()) + read(PLAN + table(), track="owner")
        us = rq.asked(rows, {})["units"]
        self.assertEqual([u["track"] for u in us], ["filed", "owner"])
        self.assertNotEqual(us[0]["id"], us[1]["id"])
        new = rq.apply(rows, {us[0]["id"]: answer(us[0], "yes", "plan")})
        self.assertEqual([r for r in new if r["payload"]["track"] == "owner"], [r for r in rows if r["payload"]["track"] == "owner"])
        self.assertNotEqual(new, rows)


class OneFileInTwoSets(unittest.TestCase):
    """The same file and page may stand in two sets of drawings (the current one and the approved one): the places are the same to the
    point, and an answer is still for the set it was given for."""

    def setUp(self):
        self.sheet = PLAN + table() + unread(sf="22SF")
        self.rows = read(self.sheet, fh="same") + read(self.sheet, fh="same", track="post_co")
        self.units = rq.asked(self.rows, {})["units"]

    def of(self, rows, track):
        return [r for r in rows if r["payload"]["track"] == track]

    def one(self, kind, track):
        return next(u for u in self.units if (u["kind"], u["track"]) == (kind, track))

    def test_each_set_has_its_own_questions(self):
        self.assertEqual(len({u["id"] for u in self.units}), 4)
        self.assertEqual(len({u["geometry_hash"] for u in self.units}), 4)
        left = rq.asked(self.rows, {})["not_asked"]
        self.assertEqual((len(left), len({x["id"] for x in left})), (2, 2))

    def test_every_kind_of_answer_changes_only_its_own_set(self):
        for kind, value, choice in ((rq.AREA_Q, "yes", "plan"), (rq.AREA_Q, "yes", "table"), (rq.AREA_Q, "no", None),
                                    (rq.NAME_Q, "yes", "LOBBY"), (rq.NAME_Q, "no", None)):
            for track, other in (("filed", "post_co"), ("post_co", "filed")):
                u = self.one(kind, track)
                a = {u["id"]: answer(u, value, choice)}
                new = rq.apply(self.rows, a)
                self.assertNotEqual(self.of(new, track), self.of(self.rows, track), (kind, value, choice, track))
                self.assertEqual(self.of(new, other), self.of(self.rows, other), (kind, value, choice, track))
                # ... exactly as if the other set were not there, and in the reasons and the architect's list too
                self.assertEqual(self.of(new, track), rq.apply(self.of(self.rows, track), a))
                told = {f["sentence"] for f in rq.findings(self.rows, a) if f["track"] == other}
                self.assertEqual(told, {f["sentence"] for f in rq.findings(self.of(self.rows, other), {})})

    def test_two_sets_answered_two_ways_keep_each_its_own_figure(self):
        a, b = self.one(rq.AREA_Q, "filed"), self.one(rq.AREA_Q, "post_co")
        for x, y in (((a, "plan"), (b, "table")), ((b, "table"), (a, "plan"))):
            new = rq.apply(self.rows, {u["id"]: answer(u, "yes", c) for u, c in (x, y)})
            self.assertIn(("BEDROOM", 95.0), counted(self.of(new, "filed")))
            self.assertIn(("BEDROOM", 86.0), counted(self.of(new, "post_co")))
            self.assertNotIn(("BEDROOM", 95.0), counted(self.of(new, "post_co")))

    def test_what_is_left_unasked_in_the_other_set_is_still_said(self):
        u = self.one(rq.AREA_Q, "filed")
        left = rq.asked(self.rows, {u["id"]: answer(u, "yes", "plan")})["not_asked"]
        self.assertEqual([x["track"] for x in left], ["post_co"])

    def test_a_label_asked_in_one_set_is_still_listed_in_the_other_when_it_has_no_question_there(self):
        rows = copy.deepcopy(self.rows)
        for r in self.of(rows, "post_co"):
            r["payload"].pop("near_apt", None)          # that set was read before the app kept the apartment
        said = [(f["track"], "95 SF" in f["sentence"]) for f in rq.findings(rows, {})]
        self.assertIn(("post_co", True), said)

    def test_an_answer_does_not_follow_the_file_into_another_set(self):
        u = self.one(rq.AREA_Q, "filed")
        moved = self.of(self.rows, "post_co")
        self.assertEqual(rq.apply(moved, {u["id"]: answer(u, "yes", "plan")}), moved)

    def test_two_pages_of_one_set_with_one_sheet_number_are_two_questions(self):
        other = [(w[0].replace("86", "88"),) + w[1:] for w in PLAN + table()]
        us = rq.asked(read(PLAN + table(), fh="a") + read(other, fh="b"), {})["units"]
        self.assertEqual((len(us), len({u["id"] for u in us})), (2, 2))

    def test_through_the_app_the_other_set_stays_open(self):
        h = Harness(self.rows)
        q = next(q for q in h.send("admin", "GET", "layer-questions").json()["questions"] if (q["kind"], q["track"]) == (rq.AREA_Q, "filed"))
        self.assertEqual(h.answer("admin", q, "yes", choice="plan").status_code, 200)
        self.assertEqual([v for _n, v in h.areas()].count(95.0), 1)
        qs = h.send("admin", "GET", "layer-questions").json()["questions"]
        self.assertEqual({q["track"]: q["answer"] for q in qs if q["kind"] == rq.AREA_Q}, {"filed": "yes", "post_co": None})
        # the drawing of the first set is replaced: its answer is not used, and nothing of it moves to the other set
        for d in h.db[A.COLLECTION].docs:
            if d["payload"]["track"] == "filed":
                d["file_hash"] = "new"
        self.assertEqual([v for _n, v in h.areas()].count(95.0), 0)


class TheNameNobodyRead(unittest.TestCase):
    def test_the_choices_are_the_sets_own_rooms_and_the_pick_names_it(self):
        rows = read(PLAN + table() + unread())
        u = next(u for u in rq.asked(rows, {})["units"] if u["kind"] == rq.NAME_Q)
        q = rq.person_question(u, {}, 1, 1)
        self.assertEqual((q["question"], q["buttons"]["no"]), ("Which room is this?", "It is not a room"))
        self.assertEqual({c["value"] for c in q["choices"]}, {"KITCHEN", "BEDROOM", "LOBBY"})
        self.assertIn(("LOBBY", 15.0), counted(rq.apply(rows, {u["id"]: answer(u, "yes", "LOBBY")})))
        no = rq.apply(rows, {u["id"]: answer(u, "no")})
        self.assertEqual(counted(no), counted(rows))
        self.assertIn("said Ann Lee", next(A.stated_text(r)["sentence"] for r in no if r["payload"].get("left_out") == "answered"))

    def test_a_name_that_was_not_offered_is_refused(self):
        u = next(u for u in rq.asked(read(PLAN + unread()), {})["units"])
        for bad in (None, "", "POOL"):
            with self.assertRaises(ValueError):
                rq.make_answer("p", "c", u, "yes", choice=bad, user_id="1", name="A", role="pm", now=NOW)

    def test_figures_alike_side_by_side_are_one_look(self):
        side = [w for i in range(3) for w in _words("15SF", 300 + 60 * i, 1000)]
        us = rq.asked(read(PLAN + side), {})["units"]
        self.assertEqual([(u["kind"], u["rooms"], len(u["places"][0]["boxes"])) for u in us], [(rq.NAME_Q, 3, 3)])

    def test_at_most_six_a_set_and_the_rest_say_so(self):
        rows = read(PLAN + unread(11)) + read(PLAN + unread(11), track="owner")
        got = rq.asked(rows, {})
        for tr in ("filed", "owner"):
            mine = [u for u in got["units"] if u["track"] == tr]
            self.assertEqual(len(mine), rq.MAX_PER_SET)
            self.assertEqual([u["printed"] for u in mine], [25.0, 24.0, 23.0, 22.0, 21.0, 20.0])
            self.assertEqual([x["why"] for x in got["not_asked"] if x["track"] == tr], [rq.NOT_ASKED_CAP] * 5)
        done = {u["id"]: answer(u, "no") for u in got["units"]}
        self.assertEqual({u["id"] for u in rq.asked(rows, done)["units"]}, set(done))       # an answer brings no seventh

    def test_a_floors_or_lots_area_is_not_asked_about(self):
        got = rq.asked(read(PLAN + unread(sf="4200SF")), {})
        self.assertEqual((got["units"], [x["why"] for x in got["not_asked"]]), ([], [rq.NOT_ASKED_BIG]))

    def test_a_set_with_no_room_name_asks_nothing_and_says_why(self):
        got = rq.asked(read(unread()), {})
        self.assertEqual((got["units"], [x["why"] for x in got["not_asked"]]), ([], [rq.NOT_ASKED_NO_NAMES]))


CO, PROJ = "co-rooms", ObjectId()
ROLES = {"admin": {"role": "admin"}, "pm_assigned": {"role": "pm", "pm_access": "assigned"}, "pm_full": {"role": "pm", "pm_access": "full"},
         "superintendent": {"role": "superintendent"}, "cp": {"role": "cp"}, "pending_pm": {"role": "pm", "pm_access": "full", "account_status": "pending"},
         "stranger": {"role": "admin", "company_id": "co-other", "assigned_projects": []}}


class Harness:
    def __init__(self, rows=None):
        self.db, self.users = AsyncFakeDB(), {}
        self.db.projects.docs.append({"_id": PROJ, "company_id": CO, "name": "Tower", "status": "active", "is_deleted": False})
        for key, extra in ROLES.items():
            doc = {"_id": ObjectId(), "email": f"{key}@c.test", "name": key, "full_name": key.title(), "company_id": CO, "assigned_projects": [str(PROJ)],
                   "account_status": "approved", "is_deleted": False, "password": "x", **extra}
            self.db.users.docs.append(doc)
            self.users[key] = doc
        for r in rows if rows is not None else read(PLAN + table() + unread()):
            self.db[A.COLLECTION].docs.append({**r, "_id": ObjectId(), "project_id": str(PROJ), "company_id": CO})

    def send(self, who, method, path, **kw):
        u = self.users[who]
        tok = server.create_token(str(u["_id"]), u["email"], u["role"], company_id=u["company_id"])

        async def go():
            with patch.object(server, "db", self.db):
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://t") as c:
                    return await c.request(method, f"/api/projects/{PROJ}/{path}", headers={"Authorization": f"Bearer {tok}"}, **kw)
        return asyncio.run(go())

    def ask(self, who="admin"):
        r = self.send(who, "GET", "layer-questions")
        assert r.status_code == 200, r.text[:300]
        return {q["kind"]: q for q in r.json()["questions"]}

    def answer(self, who, q, value, **over):
        return self.send(who, "POST", f"layer-questions/{q['id']}/answer", json={
            "answer": value, "geometry_hash": q["geometry_hash"], "rev": q["rev"], "evidence_hash": q["evidence_hash"], **over})

    def areas(self):
        async def go():
            with patch.object(server, "db", self.db):
                return await server._area_evidence(str(PROJ))
        return counted(asyncio.run(go()))

    def stored(self):
        return self.db[rq.COLLECTION].docs


class ThroughTheApp(unittest.TestCase):
    def test_admin_and_pm_are_asked_and_the_answer_reaches_the_takeoffs_areas(self):
        for who in ("admin", "pm_assigned", "pm_full"):
            h = Harness()
            q = h.ask(who)[rq.AREA_Q]
            r = h.answer(who, q, "yes", choice="plan")
            self.assertEqual(r.status_code, 200, (who, r.text[:200]))
            self.assertIn(("BEDROOM", 95.0), h.areas())
            again = h.ask(who)[rq.AREA_Q]
            self.assertEqual((again["answer"], again["choice"], again["rev"]), ("yes", "plan", 1))
            self.assertEqual(h.stored()[0]["company_id"], CO)

    def test_everybody_else_is_refused_and_nothing_is_stored(self):
        for who in ("superintendent", "cp", "pending_pm", "stranger"):
            h = Harness()
            q = h.ask()[rq.AREA_Q]
            for r in (h.send(who, "GET", "layer-questions"), h.send(who, "GET", f"layer-questions/{q['id']}/crop"), h.answer(who, q, "yes", choice="plan")):
                self.assertIn(r.status_code, (403, 404), (who, r.text[:200]))
            self.assertEqual(h.stored(), [])

    def test_a_stale_or_bad_answer_stores_nothing(self):
        h = Harness()
        q = h.ask()[rq.AREA_Q]
        for code, value, over in ((409, "yes", {"choice": "plan", "geometry_hash": "x"}), (409, "yes", {"choice": "plan", "rev": 4}),
                                  (409, "yes", {"choice": "plan", "evidence_hash": "x"}), (409, "yes", {"choice": "plan", "rev": None}),
                                  (422, "yes", {"choice": "88"}), (422, "yes", {}), (422, "maybe", {})):
            self.assertEqual(h.answer("admin", q, value, **over).status_code, code, (value, over))
        self.assertEqual(h.stored(), [])

    def test_the_drawing_changes_between_the_picture_and_the_answer(self):
        h = Harness()
        q = h.ask()[rq.AREA_Q]
        for d in h.db[A.COLLECTION].docs:
            d["file_hash"] = "h-new"
        self.assertEqual(h.answer("admin", q, "yes", choice="plan").status_code, 409)

    def test_the_second_person_with_the_old_screen_is_told(self):
        h = Harness()
        q = h.ask()[rq.AREA_Q]
        self.assertEqual(h.answer("admin", q, "yes", choice="plan").status_code, 200)
        self.assertEqual(h.answer("pm_full", q, "yes", choice="table").status_code, 409)
        self.assertEqual(h.answer("admin", q, "yes", choice="plan").status_code, 200)            # the same save sent twice
        self.assertEqual(len(h.stored()), 1)
        self.assertIn(("BEDROOM", 95.0), h.areas())

    def test_not_sure_takes_the_answer_back(self):
        h = Harness()
        before = h.areas()
        h.answer("admin", h.ask()[rq.AREA_Q], "yes", choice="plan")
        self.assertNotEqual(h.areas(), before)
        self.assertEqual(h.answer("admin", h.ask()[rq.AREA_Q], "not_sure").status_code, 200)
        self.assertEqual(h.areas(), before)
        self.assertEqual(len(h.stored()[0]["history"]), 1)

    def test_two_sets_of_drawings_are_answered_each_on_its_own(self):
        h = Harness(read(PLAN + table()) + read(PLAN + table(), track="owner"))
        qs = [q for q in h.send("admin", "GET", "layer-questions").json()["questions"]]
        self.assertEqual([(q["track"], q["number"], q["of"]) for q in qs], [("filed", 1, 2), ("owner", 2, 2)])
        h.answer("admin", qs[0], "yes", choice="plan")
        qs = [q for q in h.send("admin", "GET", "layer-questions").json()["questions"]]
        self.assertEqual({q["track"]: q["answer"] for q in qs}, {"filed": "yes", "owner": None})
        self.assertEqual([v for _n, v in h.areas()].count(95.0), 1)

    def test_the_name_is_picked_through_the_same_routes(self):
        h = Harness()
        self.assertEqual(h.answer("pm_full", h.ask()[rq.NAME_Q], "yes", choice="LOBBY").status_code, 200)
        self.assertIn(("LOBBY", 15.0), h.areas())

    def test_answers_that_cannot_be_read_leave_the_areas_out(self):
        h = Harness()
        before = h.areas()
        h.answer("admin", h.ask()[rq.AREA_Q], "yes", choice="plan")
        with patch.object(server, "_one_answer_per_place", side_effect=RuntimeError("down")):
            self.assertEqual(h.areas(), before)

    def test_rows_that_cannot_be_read_hide_no_other_question_and_it_is_said(self):
        import test_layer_questions_routes as L
        h, walls = Harness(), L.Harness()
        real = server._area_rows_as_read

        async def down(_pid):
            raise RuntimeError("down")
        with patch.object(server, "_takeoff_pass_rows", walls._rows):
            q = h.ask()[rq.AREA_Q]
            with patch.object(server, "_area_rows_as_read", down):
                r = h.send("admin", "GET", "layer-questions")
                self.assertEqual(r.status_code, 200, r.text[:200])
                self.assertEqual([x["kind"] for x in r.json()["questions"]], ["layer_confirm"])
                self.assertIn("could not", r.json()["part_unread"])
                self.assertEqual(h.answer("admin", q, "yes", choice="plan").status_code, 503)       # never "no longer open"
                self.assertEqual(h.send("admin", "GET", f"layer-questions/{q['id']}/crop").status_code, 503)
            self.assertNotIn("part_unread", h.send("admin", "GET", "layer-questions").json())
        self.assertEqual((h.stored(), server._area_rows_as_read), ([], real))

    def test_the_rooms_are_worked_out_off_the_event_loop(self):
        h, seen = Harness(), []
        for name in ("asked", "apply", "findings"):
            was = getattr(rq, name)

            def spy(*a, _was=was, _name=name, **k):
                try:
                    asyncio.get_running_loop()
                    seen.append((_name, "loop"))
                except RuntimeError:
                    seen.append((_name, "thread"))
                return _was(*a, **k)
            p = patch.object(rq, name, spy)
            p.start()
            self.addCleanup(p.stop)
        h.ask()
        h.areas()
        h.send("admin", "GET", "drawing-disagreements")
        self.assertEqual(set(seen), {("asked", "thread"), ("apply", "thread"), ("findings", "thread")})

    def test_the_difference_is_listed_for_the_architect_after_the_answer(self):
        h = Harness()
        h.answer("admin", h.ask()[rq.AREA_Q], "yes", choice="table")
        r = h.send("admin", "GET", "drawing-disagreements")
        self.assertEqual(r.status_code, 200, r.text[:200])
        said = [f["sentence"] for f in r.json()["findings"] if f["kind"] == rq.KIND_FINDING]
        self.assertTrue(any("95 SF" in s and "86 SF" in s and "Admin" in s for s in said), said)


if __name__ == "__main__":
    unittest.main()
