"""A NO WAS SAID OF THE PICTURE SHOWN THEN (2026-12-31), through the real app (tests/test_walls_confirmed_everywhere.App).

  a wall the drawings prove today counts, whatever a person said of an older picture; the floor is "counted so far, not settled" and says who said
  what, when (nobody knows whether that No meant a wall too few or one too many: tests/test_a_no_says_what_it_means.py)
  the places marked with that No are checked against the walls read now; one where still no wall is read is named and ringed
  the corridor, stairs and outer walls of a set are ONE card: every plan in it, one Yes for all, a No about the plan it was marked on
  each floor keeps its own answer; a floor whose walls change afterwards is asked again alone
  a wall that sees a common room only through a doorway is its apartment's, and answers given before that rule still hold
Run alone: python -m pytest tests/test_a_no_never_hides_a_proven_wall.py
"""
from __future__ import annotations

import copy
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib import plan_wall_confirm as wc  # noqa: E402
import wall_confirm_fixture as F  # noqa: E402
from test_walls_confirmed_everywhere import App, identity, model_wall_lf  # noqa: E402

FLOORS = {21: "2ND", 22: "3RD", 23: "4TH"}
THEN = datetime(2026, 12, 21, 15, 0, tzinfo=timezone.utc)


def wall(page, x0, y0, x1, y1, lf, **kw):
    F.wall.__globals__["_n"][0] += 1
    n = F.wall.__globals__["_n"][0]
    thick = kw.pop("thick", 6.0)
    axis = "h" if x1 - x0 >= y1 - y0 else "v"
    typ = kw.pop("wtype", "P1A")
    rect = [float(x0), float(y0), float(x1), float(y1)]
    return {"_id": f"k{page}-{x0}-{y0}-{n}", "project_id": "P", "file_id": "F", "file_hash": "H", "page_id": f"pg{page}", "page_number": page,
            "sheet_number": f"A-{page}", "sheet_title": f"PROPOSED {FLOORS[page]} FLOOR PLAN", "record_type": "wall",
            "status": kw.pop("status", "typed"), "ordinal": n,
            "payload": {"kind": "wall", "track": "filed", "floor": None, "source": "unlayered", "viewport": f"{FLOORS[page]} FLOOR",
                        "scale_text": '1/8" = 1\'-0"', "lf": lf, "thick_in": thick, "axis": axis, "rect": rect, "pieces": [rect],
                        "wall_type": typ, "measured_type": None, **kw}}


def floor(page, *, corridor="typed", more=()):
    """An outside ring 200..1200 by 200..900, a corridor wall at y=500, and one apartment under it."""
    o = F.oracle(page, [([f"{page - 19}A"], 400, 700)])
    o.update(sheet_title=f"PROPOSED {FLOORS[page]} FLOOR PLAN", _id=f"o{page}")
    o["payload"].update(viewport=f"{FLOORS[page]} FLOOR", pt_per_in=1.125,
                        room_marks=[{"name": "CORRIDOR", "x": 700, "y": 400, "value": 200.0}, {"name": "BEDROOM", "x": 500, "y": 650, "value": 100.0}])
    ring = [wall(page, 200, 200, 1200, 212, 74.0, thick=12.0, wtype="W1"), wall(page, 200, 888, 1200, 900, 74.0, thick=12.0, wtype="W1"),
            wall(page, 200, 212, 212, 888, 50.0, thick=12.0, wtype="W1"), wall(page, 1188, 212, 1200, 888, 50.0, thick=12.0, wtype="W1")]
    both = [[["CORRIDOR", 700, 400], ["BEDROOM", 500, 650]]]
    return [o] + ring + [wall(page, 300, 500, 1100, 506, 59.0, status=corridor, looks=both), *more]


def rows(**kw):
    return [r for page in FLOORS for r in floor(page, **kw)]


def core_id(page):
    return f"pg{page}:filed:{FLOORS[page]} FLOOR:core:core"


def at(x, y):
    """A tap at page point (x, y), as a fraction of the picture of 2026-12-21: the outside walls and 60 points round them."""
    return [(x - 140) / 1120.0, (y - 140) / 820.0]


def old_no(h, page, taps=(), when=THEN, **kw):
    """A No as the app stored it on 2026-12-21, about walls that have been read anew since."""
    from test_wall_confirm_routes import CO, PROJ
    h.db[wc.COLLECTION].docs.append({
        "_id": f"old{page}", "project_id": str(PROJ), "company_id": CO, "question_id": core_id(page), "answer": "no",
        "geometry_hash": "of another reading", "unit": "core", "name": "core", "floors": [page - 19], "missing_taps": [list(t) for t in taps],
        "answered_by": "u9", "answered_by_name": "Dana", "answered_by_role": "admin", "answered_at": when, **kw})


def reply(h, q, value, who="admin", **extra):
    from test_wall_confirm_routes import run
    body = {"answer": value, "geometry_hash": q["geometry_hash"], "rev": q["rev"], "evidence_hash": q["evidence_hash"], **extra}
    return run(h.send(who, "POST", f"wall-questions/{q['id']}/answer", json=body))


def yes_to_all(h, q):
    return reply(h, q, "yes", plans=[{"plan": p["key"], "picture": p["picture"]} for p in q["plans"]])


def cores(h):
    return [q for q in h.questions() if q["unit"] == "core"]


class AProvenWallCounts(unittest.TestCase):
    def test_every_screen_counts_it_so_far_with_the_dated_reason(self):
        h = App(rows())
        whole = {f["name"]: f["counted_lf"] for f in h.screen()}
        old_no(h, 22)
        third = next(f for f in h.screen() if f["name"] == "3rd floor")
        self.assertEqual({f["name"]: f["counted_lf"] for f in h.screen()}, whole)
        self.assertEqual((third["open_lf"], third["status"], third["lf_total"]), (0, "not_finished", None))
        self.assertEqual(third["why_not"], "a person said on Dec 21 that walls are missing or wrong; the app has read these walls anew since")
        line = next(f["line"] for f in h.summary() if f["name"] == "3rd floor")
        self.assertIn("307.0 LF of wall counted so far, not settled", line)
        self.assertIn("a person said on Dec 21 that walls are missing or wrong", line)
        self.assertNotIn("no wall length yet", "".join(line))
        identity(self, h)                                    # order pages, workbook, PDF, 3D: one figure
        self.assertAlmostEqual(model_wall_lf(h), 3 * 307.0, delta=0.05)
        self.assertIn("921 so far, not settled", h.pdf())

    def test_what_the_drawings_do_not_prove_stays_out(self):
        h = App(rows(corridor="unproven"))
        old_no(h, 22)
        third = next(f for f in h.screen() if f["name"] == "3rd floor")
        self.assertEqual((third["counted_lf"], third["open_lf"]), (248.0, 59.0))

    def test_a_no_about_todays_picture_is_an_answer_and_is_not_asked_again_at_once(self):
        h = App(rows())
        old_no(h, 22)
        q = cores(h)[0]
        self.assertEqual(reply(h, q, "no", missing_taps=[{"x": 0.5, "y": 0.5}]).status_code, 200)
        q = cores(h)[0]
        self.assertEqual((q["answer"], q["state"]), ("no", wc.MISSING))
        third = next(f for f in h.screen() if f["name"] == "3rd floor")
        self.assertEqual((third["counted_lf"], third["status"]), (307.0, "not_finished"))
        self.assertIn("that walls are missing", third["why_not"])
        self.assertNotIn("the app has read these walls anew since", "".join(third["why_not"]))


class ThePlacesMarkedThen(unittest.TestCase):
    def say(self, taps, **kw):
        h = App(rows())
        old_no(h, 22, taps, **kw)
        old_no(h, 23)
        q = cores(h)[0]
        return h, q, next(p for p in q["plans"] if p["sheet"] == "A-22")

    def test_all_of_them_have_a_wall_near_them_now(self):
        _h, _q, plan = self.say([at(700, 503), at(900, 520), at(206, 600), at(1000, 215)])
        self.assertIn("There is a wall in the list within about 1.5 ft of each of the 4 places marked then", plan["say"])
        self.assertEqual(plan["open_places"], 0)

    def test_one_that_is_still_no_wall_is_named_and_its_plan_comes_first(self):
        h, q, plan = self.say([at(700, 503), at(700, 750)])
        self.assertIn("There is a wall in the list within about 1.5 ft of 1 of the 2 places marked then", plan["say"])
        self.assertIn("No wall is read within about 1.5 ft of", plan["say"])
        self.assertEqual((plan["open_places"], q["plans"][0]["sheet"]), (1, "A-22"))
        got = wc.questions(h.rows, {a["question_id"]: a for a in h.db[wc.COLLECTION].docs})
        unit = next(u for u in got["units"] if u["id"] == core_id(22))
        self.assertEqual([[round(v) for v in p] for p in unit["open_places"]], [[700, 750]])

    def test_a_place_on_a_picture_that_cannot_be_put_back_is_not_guessed(self):
        # a wall of the corridor's question stands outside the outside walls: the old picture was cut otherwise
        h = App([r for page in FLOORS for r in floor(page, more=[wall(page, 60, 300, 66, 700, 30.0)])])
        old_no(h, 22, [at(700, 503)])
        old_no(h, 23)
        plan = next(p for p in cores(h)[0]["plans"] if p["sheet"] == "A-22")
        self.assertIn("marked 1 place on an older picture", plan["say"])
        self.assertNotIn("marked then are walls in the list now", "".join(plan["say"]))

    def test_a_place_marked_from_now_on_is_kept_where_it_is_on_the_drawing(self):
        u = next(u for u in wc.questions(rows(), {})["units"] if u["id"] == core_id(22))
        frame = wc.picture_frame(u, 1400.0, 1000.0)
        spot = wc.page_point([0.5, 0.5], frame)
        x, y = spot
        self.assertAlmostEqual(x, 700, delta=2)
        docs = wc.make_group_answers("P", "C", {**u, "covers": [wc._cover(u)]}, "no", user_id="u", name="Dana", role="pm", now=THEN,
                                     missing_taps=[(0.5, 0.5)], missing_at=[spot], reach=20.0)
        again = wc.questions(rows(), {core_id(22): {**docs[0], "geometry_hash": "of another reading"}})
        u = next(u for u in again["units"] if u["id"] == core_id(22))
        self.assertEqual(u["open_places"], [[round(x, 1), round(y, 1)]])
        # ... and it is answered by a wall read there since, not by one that stood beside it then
        extra = [wall(22, x - 60, y - 3, x + 60, y + 3, 9.0)]
        u = next(u for u in wc.questions(rows() + extra, {core_id(22): docs[0]})["units"] if u["id"] == core_id(22))
        self.assertEqual((u["open_places"], u["places_marked"]), ([], 1))
        near = [spot[0], 512.0]
        docs[0].update(missing_at=[near], near_then=[wc.walls_near(near, [pc for v in again["units"] for pc in v["pieces"]], 20.0)])
        u = next(u for u in wc.questions(rows() + extra, {core_id(22): docs[0]})["units"] if u["id"] == core_id(22))
        self.assertEqual(len(u["open_places"]), 1)


class OneCardForTheSet(unittest.TestCase):
    def setUp(self):
        self.h = App(rows(corridor="unproven"))
        for page in FLOORS:
            old_no(self.h, page)

    def docs(self):
        return {d["question_id"]: d for d in self.h.db[wc.COLLECTION].docs if d["unit"] == "core"}

    def apartments(self):
        for q in self.h.questions():
            if q["unit"] == "apartment":
                self.h.answer("admin", q, "yes")

    def test_one_yes_is_stored_for_every_plan_in_the_card(self):
        self.apartments()
        qs = cores(self.h)
        self.assertEqual(len(qs), 1)
        q = qs[0]
        self.assertEqual([p["sheet"] for p in q["plans"]], ["A-21", "A-22", "A-23"])
        self.assertIn("3 plans", q["question"])
        self.assertEqual(yes_to_all(self.h, q).status_code, 200)
        docs = self.docs()
        self.assertEqual({d["answer"] for d in docs.values()}, {"yes"})
        self.assertEqual(len({d["geometry_hash"] for d in docs.values()}), 3)       # each bound to its own floor's walls
        self.assertTrue(all([e["answer"] for e in d["history"]] == ["no"] for d in docs.values()))
        self.assertTrue(all(f["open_lf"] == 0 for f in self.h.screen()))
        q = cores(self.h)
        self.assertEqual((len(q), q[0]["answer"]), (1, "yes"))
        identity(self, self.h)

    def test_a_yes_counts_only_with_every_picture_of_the_card(self):
        q = cores(self.h)[0]
        seen = [{"plan": p["key"], "picture": p["picture"]} for p in q["plans"]]
        for plans in (None, seen[:1], [*seen, {"plan": "pg99:filed:X", "picture": "0"}]):
            r = reply(self.h, q, "yes", **({} if plans is None else {"plans": plans}))
            self.assertEqual(r.status_code, 409, plans)
        self.assertEqual({d["answer"] for d in self.docs().values()}, {"no"})

    def test_a_no_is_about_the_plan_it_was_marked_on(self):
        q = cores(self.h)[0]
        self.assertEqual(reply(self.h, q, "no").status_code, 409)                    # which plan?
        self.assertEqual(reply(self.h, q, "no", marks=[{"plan": "nope", "taps": []}]).status_code, 409)
        r = reply(self.h, q, "no", marks=[{"plan": next(p["key"] for p in q["plans"] if p["sheet"] == "A-22"), "taps": [{"x": 0.4, "y": 0.6}]}])
        self.assertEqual(r.status_code, 200, r.text[:300])
        docs = self.docs()
        self.assertEqual(docs[core_id(22)]["missing_taps"], [[0.4, 0.6]])
        self.assertEqual(docs[core_id(22)]["answered_by_name"], "Admin")
        self.assertEqual({docs[core_id(p)]["answered_by_name"] for p in (21, 23)}, {"Dana"})      # nothing was written for the others
        qs = cores(self.h)
        self.assertEqual(sorted((q["answer"] or "", len(q["plans"]) if q.get("plans") else 1) for q in qs), [("", 2), ("no", 1)])

    def test_not_sure_is_for_all_of_them(self):
        q = cores(self.h)[0]
        self.assertEqual(reply(self.h, q, "not_sure").status_code, 200)
        self.assertEqual({d["answer"] for d in self.docs().values()}, {"not_sure"})
        self.assertEqual(cores(self.h)[0]["answer"], "not_sure")

    def test_a_floor_that_changes_afterwards_is_asked_again_alone_with_the_reason(self):
        self.apartments()
        yes_to_all(self.h, cores(self.h)[0])
        changed = copy.deepcopy(self.h.rows)
        w = next(r for r in changed if r["page_number"] == 22 and r["status"] == "unproven")
        w["payload"].update(pieces=[[300.0, 500.0, 1000.0, 506.0]], rect=[300.0, 500.0, 1000.0, 506.0], lf=51.0)
        self.h.read(changed)
        qs = cores(self.h)
        open_ = [q for q in qs if q["answer"] is None]
        self.assertEqual([(q["sheet"], q.get("plans")) for q in open_], [("A-22", None)])
        self.assertIn("changed since", open_[0]["callout"])
        self.assertEqual([q["answer"] for q in qs if q["answer"]], ["yes"])
        self.assertEqual([f["open_lf"] for f in sorted(self.h.screen(), key=lambda f: f["sheet"])], [0, 51.0, 0])

    def test_the_picture_of_each_plan_draws_that_plan(self):
        q = cores(self.h)[0]
        for n, p in enumerate(q["plans"]):
            want = {pc["id"] for u in wc.questions(self.h.rows, {})["units"] if u["kind"] == "core" and u["sheet"] == p["sheet"] for pc in u["pieces"]}
            self.assertEqual(self.h.blue(q, plan=n), want)

    def test_the_card_is_one_question_and_the_wall_it_shares_counts_once(self):
        t = self.h.get("wall-takeoff").json()
        self.assertEqual(t["questions_left"], 1 + 3)                                 # the card, and the apartment of each floor
        yes_to_all(self.h, cores(self.h)[0])
        for q in self.h.questions():
            if q["answer"] is None:
                self.h.answer("admin", q, "yes")
        for f in self.h.screen():                                                    # the corridor wall is in two questions
            self.assertEqual((f["lf_total"], len({e["id"] for e in f["counted"]})), (307.0, len(f["counted"])))


class AMarkIsKeptAsAPlaceOnThePage(unittest.TestCase):
    """A place tapped on today's picture is kept with the walls that stood near it then: only a wall read there afterwards answers it."""

    def test_the_taps_of_a_no_are_stored_as_places_and_the_words_round_the_picture_are_none(self):
        import server
        h = App(rows(corridor="unproven"))
        q = cores(h)[0]
        key = q["plans"][1]["key"]
        u = next(x for x in wc.questions(h.rows, {})["units"] if x["drawing"] == key and x["kind"] == "core")
        server._WALL_PAGES.clear()
        server._WALL_PAGES[("H", u["page_number"])] = (1400.0, 1100.0)
        fr = wc.picture_frame({**u, "covers": []}, 1400.0, 1100.0)
        tap = lambda x, y: {"x": (x - fr["clip"][0]) * fr["scale"] / fr["width"], "y": ((y - fr["clip"][1]) * fr["scale"] + fr["top"]) / fr["height"]}  # noqa: E731
        missing = {"says": "missing"}
        r = reply(h, q, "no", marks=[{"plan": key, "taps": [{**tap(700, 700), **missing}, {**tap(700, 510), **missing}, {"x": 0.5, "y": 0.001, **missing}]}])
        self.assertEqual(r.status_code, 200, r.text[:300])
        doc = next(d for d in h.db[wc.COLLECTION].docs if d.get("missing_taps"))
        self.assertEqual(([p and [round(v) for v in p] for p in doc["missing_at"]], len(doc["missing_taps"])), ([[700, 700], [700, 510], None], 3))
        self.assertEqual([len(x) for x in doc["near_then"]], [0, 1, 0])
        # the walls are read anew: the first place has a wall now, the second only the one it had
        page = u["page_number"]
        h.read([r for p in FLOORS for r in (floor(p, corridor="unproven", more=[wall(p, 600, 696, 800, 702, 15.0)] if p == page else ()))])
        now = next(x for x in wc.questions(h.rows, {d["question_id"]: d for d in h.db[wc.COLLECTION].docs})["units"] if x["drawing"] == key and x["kind"] == "core")
        self.assertEqual((now["places_marked"], [[round(v) for v in p] for p in now["open_places"]]), (2, [[700, 510]]))


class SeenThroughADoorway(unittest.TestCase):
    """A wall inside the apartment whose face sees the corridor's label only through the apartment's door."""

    def drawing(self):
        inside = [[["BEDROOM", 500, 650], ["CORRIDOR", 700, 400]]]
        both = [[["CORRIDOR", 700, 400], ["BEDROOM", 500, 650]]]
        o, *ring = floor(22)[:-1]
        return [o, *ring, wall(22, 300, 500, 680, 506, 28.0, looks=both), wall(22, 722, 500, 1100, 506, 28.0, looks=both),
                wall(22, 690, 560, 730, 566, 3.0, looks=inside)]

    def units(self, answers=None):
        return {u["kind"]: u for u in wc.questions(self.drawing_, answers or {})["units"]}

    def setUp(self):
        self.drawing_ = self.drawing()

    def test_it_is_the_apartments_and_the_corridors_own_walls_are_still_asked_with_the_corridor(self):
        us = self.units()
        self.assertEqual(sorted(pc["lf"] for pc in us["core"]["pieces"]), [28.0, 28.0, 50.0, 50.0, 74.0, 74.0])
        self.assertEqual(sorted(pc["lf"] for pc in us["apartment"]["pieces"]), [3.0, 28.0, 28.0])

    def test_a_wall_seen_through_the_mouth_of_a_corridor_is_still_the_corridors(self):
        # a corridor 42 points wide between two side walls, seen from its wall further on; the walls across it end at its sides
        sees = [[["CORRIDOR", 701, 400], ["BEDROOM", 500, 650]]]
        o, *ring = floor(22)[:-1]
        self.drawing_ = [o, *ring, wall(22, 300, 500, 680, 506, 28.0, looks=sees), wall(22, 722, 500, 1100, 506, 28.0, looks=sees),
                         wall(22, 674, 506, 680, 800, 22.0, looks=[[["BEDROOM", 500, 650], ["CORRIDOR", 701, 400]]]),
                         wall(22, 722, 506, 728, 800, 22.0, looks=[[["CORRIDOR", 701, 400], []]])]
        self.assertEqual(sorted(pc["lf"] for pc in self.units()["core"]["pieces"]), [22.0, 22.0, 28.0, 28.0, 50.0, 50.0, 74.0, 74.0])

    def test_an_answer_given_with_that_wall_in_the_picture_still_holds(self):
        for r in self.drawing_:
            if r["payload"].get("lf") == 28.0:
                r["status"] = "unproven"
        core = self.units()["core"]
        before = core["pieces"] + [pc for pc in self.units()["apartment"]["pieces"] if pc["lf"] == 3.0]
        given = wc.make_answer("P", "C", core, "yes", user_id="u", name="Dana", role="pm", now=THEN)
        self.assertEqual(self.units({core["id"]: {**given, "geometry_hash": wc.geometry_hash(before)}})["core"]["state"], wc.CONFIRMED)
        less = [pc for pc in before if pc["lf"] != 74.0]
        self.assertNotEqual(self.units({core["id"]: {**given, "geometry_hash": wc.geometry_hash(less)}})["core"]["state"], wc.CONFIRMED)


if __name__ == "__main__":
    unittest.main()
