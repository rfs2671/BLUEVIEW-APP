"""A WALL NO TAG REACHES IS ASKED BY ITS THICKNESS (ruled 2026-12-23, walls on any set; lib.plan_wall_legend.apply,
lib.plan_layer_questions, lib.plan_takeoff_trades.wall_lines).

The same rules as the layerless walls' type question (lib.plan_wall_confirm.type_questions):

  1. ONE PICTURE QUESTION PER THICKNESS PER SET: the layered walls no tag reaches, grouped by the legend thickness they
     are drawn at (within 3/4", the nearest) and the legend's types of that thickness. It is tied to the thickness, the
     types offered (and so their materials) and the walls it shows (their place): an answer covers exactly those walls.
  2. IT HAS A PICTURE OF EVERY PLAN IT COVERS and says the feet that will move.
  3. ONE TYPE OF THAT THICKNESS: offered and pre-filled. TWO TYPES SHARE THE THICKNESS: both offered, neither pre-filled.
     No type within 3/4": the types the set's own tags put on walls of that thickness, and a corner tag's suggestion,
     are offered; with none, no question - the walls stay "type not shown".
  4. A NO ("none of these, or not all one type") TYPES NOTHING. Two people's different answers are a DISPUTE: nothing is typed until
     somebody answers from the screen that shows both.
  5. AN ANSWERED WALL IS COUNTED AS THE TYPE, said to be a person's answer, never as a tag; the "type not shown" line
     loses exactly those feet. A wall read later is not covered: it is asked again.
  6. A WALL CARRYING A STRUCTURAL WALL MARK (SW2) IS NOT ASKED: the structural rule settles it; it stays named untyped.

INVARIANT, over random sets: the feet a standing answer types plus the feet left "type not shown" are the untagged feet.
"""
from __future__ import annotations

import os
import random
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

import test_a_wall_layer_is_named_or_asked as G  # noqa: E402
import test_a_wall_legend_is_read_across_the_set as LG  # noqa: E402

Q = G.Q
LEG = ("A-102", 37, LG.entry("9", "INTERIOR PARTITION", 100, 100, ["(2 HOUR RATED)"], side_dims=['6"'])
       + LG.entry("2", "EXTERIOR METAL STUD NON-BEARING WALL", 100, 400, ["(1 HOUR RATED)"], side_dims=['11 1/4"'])
       + LG.entry("3", "EXTERIOR METAL STUD NON-BEARING WALL", 100, 700, ["(2 HOUR RATED)"], side_dims=['11 1/4"'])
       + LG.entry("14", "INTERIOR CONCRETE BEARING WALL", 100, 1000, ["(4 HOUR RATED)"], side_dims=['8"']))
T0 = datetime(2026, 12, 23, 9, 0, tzinfo=timezone.utc)


def lq():
    from lib import plan_layer_questions as m
    return m


def floor(walls, page_id="p2", sheet="A-102", title="SECOND FLOOR PLAN", words=()):
    """One floor's rows: `walls` [(y, x0, length_in, t_in)] untagged, on the wall layer."""
    res = G.read([G.h_wall("A-WALL", y, x0, n, t) for y, x0, n, t in walls], words)
    return G._rows(res, sheet=sheet, title=title, page_id=page_id)


def legend(rows):
    from lib import plan_wall_legend as wl
    return wl.apply(LG._found(LEG), rows, track="filed")


def walls_of(rows):
    return [r for r in rows if (r.get("payload") or {}).get("kind") == "wall"]


def thick_units(rows):
    return [u for u in lq().units(rows) if u["kind"] == "wall_thickness"]


def answer(u, value, who="u1", name="Ann", choice=None, prior=None, at=T0):
    return lq().make_answer("proj", "co", u, value, user_id=who, name=name, role="pm", now=at, choice=choice, prior=prior)


def takeoff(rows, answers):
    from lib import plan_takeoff_trades as tt
    return tt.wall_lines(rows, [], {}, layer_answers=answers)


def figures(res):
    """[(item, its feet summed over the floors)]."""
    out = {}
    for l in res.lines:
        if l.qty is not None and l.basis.startswith("Gross LF ("):
            out[l.item] = round(out.get(l.item, 0.0) + l.qty, 2)
    return sorted(out.items())


# two floors: a 6" partition (type 9 only), an 11 1/4" exterior wall (types 2 and 3), an 8" wall (type 14, concrete)
# and a 9 1/2" wall no type is within 3/4" of
SET = [(100, 100, 120, 6), (300, 100, 240, 11.25), (500, 100, 96, 8), (700, 100, 60, 9.5)]


def two_floors():
    return legend(floor(SET, "p2", "A-102", "SECOND FLOOR PLAN") + floor(SET, "p3", "A-103", "THIRD FLOOR PLAN"))


class TheQuestion(unittest.TestCase):

    def test_each_untagged_wall_carries_the_legend_types_of_its_thickness(self):
        got = sorted((round(r["payload"]["thick_in"], 2), tuple(o["tag"] for o in r["payload"]["thickness_options"]))
                     for r in walls_of(two_floors()) if r["page_id"] == "p2")
        self.assertEqual(got, [(6.0, ("9",)), (8.0, ("14",)), (9.5, ()), (11.25, ("2", "3"))])

    def test_one_question_per_thickness_for_the_whole_set_with_every_plan_and_its_feet(self):
        us = thick_units(two_floors())
        self.assertEqual(sorted((u["thickness_in"], tuple(u["options"])) for u in us),
                         [(6.0, ("9",)), (8.0, ("14",)), (11.25, ("2", "3"))])
        u6 = next(u for u in us if u["thickness_in"] == 6.0)
        self.assertEqual(sorted(pg["sheet"] for pg in u6["pages"]), ["A-102", "A-103"])
        self.assertAlmostEqual(u6["lf"], 20.0, places=1)              # 10 ft on each floor
        self.assertEqual(len(lq().crop_targets(u6)), 2)              # a picture of every plan it covers
        q = lq().person_question(u6, {}, 1, 3)
        self.assertIn("20 ft on 2 floor plans", q["question"])
        self.assertIn("20 ft", q["finishes"])
        self.assertEqual(q["prefill"], "9")
        self.assertEqual(q["buttons"]["no"], "None of these, or not all one type")

    def test_two_types_of_one_thickness_are_both_offered_and_neither_is_prefilled(self):
        u = next(u for u in thick_units(two_floors()) if u["thickness_in"] == 11.25)
        q = lq().person_question(u, {}, 1, 3)
        self.assertEqual([c["value"] for c in q["choices"]], ["2", "3"])
        self.assertIsNone(q["prefill"])
        self.assertIn("CONCRETE", next(x for x in thick_units(two_floors()) if x["thickness_in"] == 8.0)["options"]["14"])

    def test_a_wall_with_a_structural_wall_mark_is_not_asked(self):
        words = [("SW2", 130.0, 104.5)]
        rows = legend(floor([(100, 100, 120, 6)], words=words))
        w = walls_of(rows)[0]
        self.assertEqual(w["payload"].get("struct_mark"), "SW2")
        self.assertEqual(w["payload"]["thickness_options"], [])
        self.assertEqual(thick_units(rows), [])
        self.assertEqual(figures(takeoff(rows, {})), [("Walls, type not shown", 10.0)])


class NoLegendTypeAtTheThickness(unittest.TestCase):
    """Where the legend draws no type within 3/4" of a wall, the set's own tags on walls drawn at that thickness are
    offered (and a corner tag's suggestion), in the same one question per thickness per set; never chosen. Layered set B
    tags its 10" exterior wall 3, a type its legend does not draw: withdrawing "a tag at a corner names both its walls"
    left 126-177 ft of it per floor "type not shown" and asked nowhere."""

    def rows(self, tag_tall=True, suggest=None):
        rs = floor([(100, 100, 120, 10.0), (300, 100, 240, 10.0), (700, 100, 60, 13.0)], "p2", "A-102", "SECOND FLOOR PLAN")
        ws = sorted(walls_of(rs), key=lambda r: r["payload"]["rect"][1])
        if tag_tall:
            ws[0]["status"] = "typed"
            ws[0]["payload"].update(wall_type="5", tags=["5"])
        if suggest:
            ws[1]["payload"]["suggested_type"] = suggest
        return legend(rs), ws

    def test_the_types_tagged_at_that_thickness_are_offered_and_the_suggestion_prefills(self):
        rs, ws = self.rows(suggest="5")
        self.assertEqual([o["tag"] for o in ws[1]["payload"]["thickness_options"]], ["5"])
        u = next(u for u in thick_units(rs) if u["thickness_in"] == 10.0)
        self.assertEqual((list(u["options"]), lq()._thick_prefill(u)), (["5"], "5"))
        self.assertEqual(ws[2]["payload"]["thickness_options"], [])            # 13": nothing tagged there, not asked
        q = lq().person_question(u, {}, 1, 1)
        self.assertIn('THE LEGEND DRAWS NO WALL TYPE 10" THICK', q["help"])
        self.assertIn("not the legend's", q["help"])
        self.assertEqual(q["answer"], None)                                   # pre-filled, never chosen by the app

    def test_a_legend_type_is_said_as_the_legends(self):
        q = lq().person_question(next(u for u in thick_units(two_floors()) if u["thickness_in"] == 6.0), {}, 1, 1)
        self.assertIn("The legend's type of that thickness is", q["help"])
        self.assertNotIn("DRAWS NO WALL TYPE", q["help"])

    def test_a_suggestion_alone_is_offered(self):
        rs, ws = self.rows(tag_tall=False, suggest="7")
        self.assertEqual([o["tag"] for o in ws[1]["payload"]["thickness_options"]], ["7"])
        self.assertEqual(ws[0]["payload"]["thickness_options"], [])

    def test_with_nothing_tagged_and_nothing_suggested_it_stays_type_not_shown(self):
        rs, ws = self.rows(tag_tall=False)
        self.assertEqual([w["payload"]["thickness_options"] for w in ws], [[], [], []])


class TheAnswer(unittest.TestCase):

    def setUp(self):
        self.rows = two_floors()
        self.u6 = next(u for u in thick_units(self.rows) if u["thickness_in"] == 6.0)
        self.u11 = next(u for u in thick_units(self.rows) if u["thickness_in"] == 11.25)
        self.before = dict(figures(takeoff(self.rows, {})))

    def test_before_any_answer_every_untagged_wall_is_type_not_shown(self):
        self.assertAlmostEqual(self.before["Walls, type not shown"], 2 * (10 + 20 + 8 + 5), places=1)

    def test_a_pick_counts_those_walls_as_the_type_and_moves_exactly_their_feet(self):
        a = answer(self.u6, "yes", choice="9")
        res = takeoff(self.rows, {self.u6["id"]: a})
        got = dict(figures(res))
        self.assertAlmostEqual(got["Wall type 9"], 20.0, places=1)
        self.assertAlmostEqual(got["Walls, type not shown"], self.before["Walls, type not shown"] - 20.0, places=1)
        line = next(l for l in res.lines if l.item == "Wall type 9" and l.basis.startswith("Gross LF ("))
        self.assertIn("Ann", line.note)
        self.assertIn("not tagged", line.note)
        q = lq().person_question(self.u6, {self.u6["id"]: a}, 1, 1)
        self.assertEqual((q["answer"], q["choice"], q["disputed"]), ("yes", "9", False))

    def test_a_pick_that_is_not_offered_types_nothing(self):
        with self.assertRaises(ValueError):
            answer(self.u6, "yes", choice="2")
        with self.assertRaises(ValueError):
            answer(self.u11, "yes", choice=None)

    def test_a_no_types_nothing(self):
        res = takeoff(self.rows, {self.u6["id"]: answer(self.u6, "no")})
        self.assertEqual(dict(figures(res)), self.before)

    def test_two_peoples_different_picks_are_a_dispute_until_the_screen_that_shows_both_is_answered(self):
        a1 = answer(self.u11, "yes", choice="2", who="u1", name="Ann")
        a2 = answer(self.u11, "yes", choice="3", who="u2", name="Bob", prior=a1, at=T0.replace(hour=10))
        res = takeoff(self.rows, {self.u11["id"]: a2})
        self.assertEqual(dict(figures(res)), self.before)
        q = lq().person_question(self.u11, {self.u11["id"]: a2}, 1, 1)
        self.assertTrue(q["disputed"])
        self.assertIn("Ann", q["callout"])
        self.assertIn("Bob", q["callout"])
        a3 = answer(self.u11, "yes", choice="3", who="u3", name="Cy", prior=a2, at=T0.replace(hour=11))
        got = dict(figures(takeoff(self.rows, {self.u11["id"]: a3})))
        self.assertAlmostEqual(got["Wall type 3"], 40.0, places=1)

    def test_a_no_against_a_pick_is_a_dispute(self):
        a1 = answer(self.u6, "yes", choice="9", who="u1", name="Ann")
        a2 = answer(self.u6, "no", who="u2", name="Bob", prior=a1, at=T0.replace(hour=10))
        self.assertEqual(dict(figures(takeoff(self.rows, {self.u6["id"]: a2}))), self.before)
        self.assertTrue(lq().person_question(self.u6, {self.u6["id"]: a2}, 1, 1)["disputed"])

    def test_a_wall_read_later_is_not_covered_and_is_asked_again(self):
        a = answer(self.u6, "yes", choice="9")
        more = legend(floor(SET, "p2", "A-102", "SECOND FLOOR PLAN") + floor(SET + [(900, 100, 48, 6)], "p3", "A-103",
                                                                              "THIRD FLOOR PLAN"))
        got = dict(figures(takeoff(more, {self.u6["id"]: a})))
        self.assertAlmostEqual(got["Wall type 9"], 20.0, places=1)       # the walls the answer covered, only
        u = next(x for x in thick_units(more) if x["thickness_in"] == 6.0)
        q = lq().person_question(u, {u["id"]: a}, 1, 1)
        self.assertIsNone(q["answer"])
        self.assertTrue(q["stale"])


# ── THE SAME PLACE ON THE NEXT FLOOR (2026-12-23): evidence in the question, never a second question, never copied ──

# a dozen walls both floors share, placed so no two pairs of them repeat one offset (only the true shift wins the vote)
COMMON = [(520 + dy, 100 + dx, n, 6) for dy, dx, n in
          [(0, 0, 70), (37, 61, 55), (81, 17, 90), (140, 133, 64), (211, 7, 77), (263, 191, 58),
           (342, 44, 83), (401, 251, 61), (470, 89, 72), (552, 317, 66), (618, 23, 95), (707, 163, 59)]]


def shifted(walls, dx, dy):
    return [G.h_wall("A-WALL", y + dy, x0 + dx, n, t) for y, x0, n, t in walls]


def next_floor_tagged(text="3", dx=7.0, dy=-5.0, common=True):
    """p2: the 11 1/4" wall untagged. p3 (drawn shifted on its sheet): the same wall tagged `text`."""
    p2 = floor([(300, 100, 240, 11.25)] + (COMMON if common else []), "p2", "A-102", "SECOND FLOOR PLAN")
    d, w = G.tag(text, 150 + dx, 300 + dy + 60, leader_to=(150 + dx, 300 + dy + 11.25 * Q))
    res = G.read(shifted([(300, 100, 240, 11.25)] + (COMMON if common else []), dx, dy) + [d], [w])
    p3 = G._rows(res, sheet="A-103", title="THIRD FLOOR PLAN", page_id="p3")
    return legend(p2 + p3)


class TheSamePlaceOnTheNextFloor(unittest.TestCase):

    def test_the_tag_at_the_same_place_on_the_next_floor_is_said_in_the_question(self):
        rows = next_floor_tagged("3")
        self.assertEqual([r["payload"]["wall_type"] for r in walls_of(rows) if r["page_id"] == "p3"
                          and r["status"] == "typed"], ["3"])
        u = next(u for u in thick_units(rows) if u["thickness_in"] == 11.25)
        self.assertEqual([pg["sheet"] for pg in u["pages"]], ["A-102"])
        q = lq().person_question(u, {}, 1, 2)
        self.assertEqual(q["evidence"], ["The same wall on A-103 is tagged 3."])
        self.assertIsNone(q["prefill"])                                # evidence, never a pre-filled answer

    def test_it_is_never_copied_and_never_a_second_question(self):
        rows = next_floor_tagged("3")
        self.assertEqual(len([u for u in lq().units(rows) if u["kind"] == "wall_thickness"]), 2)   # 6" and 11 1/4"
        got = dict(figures(takeoff(rows, {})))
        self.assertEqual(got.get("Wall type 3"), 20.0)                 # only the wall the drawing tags
        self.assertAlmostEqual(got["Walls, type not shown"], 20.0 + 2 * sum(n for _y, _x, n, _t in COMMON) / 12.0, places=1)

    def test_a_tag_that_is_not_offered_is_said_as_not_one_of_the_types(self):
        u = next(u for u in thick_units(next_floor_tagged("9")) if u["thickness_in"] == 11.25)
        ev = lq().person_question(u, {}, 1, 2)["evidence"]
        self.assertEqual(len(ev), 1)
        self.assertIn("tagged 9", ev[0])
        self.assertIn("not one of the types offered", ev[0])

    def test_floors_that_do_not_line_up_give_no_evidence(self):
        u = next(u for u in thick_units(next_floor_tagged("3", common=False)) if u["thickness_in"] == 11.25)
        self.assertEqual(lq().person_question(u, {}, 1, 1)["evidence"], [])

    def test_the_shift_is_found_by_a_decisive_vote_or_not_at_all(self):
        rows = next_floor_tagged("3", dx=-23.0, dy=41.0)
        by = {}
        for r in walls_of(rows):
            by.setdefault(r["page_id"], []).append(r["payload"])
        off = lq().floor_offset(by["p2"], by["p3"])
        self.assertIsNotNone(off)
        self.assertAlmostEqual(off[0], -23.0, delta=1.0)
        self.assertAlmostEqual(off[1], 41.0, delta=1.0)
        self.assertIsNone(lq().floor_offset(by["p2"][:3], by["p3"][:3]))


class TheWords(unittest.TestCase):
    def test_a_thickness_is_written_in_inches_as_a_legend_prints_it(self):
        self.assertEqual([lq()._inches(v) for v in (4.75, 6, 12.125, 17.5, 0.5)], ['4 3/4"', '6"', '12 1/8"', '17 1/2"', '1/2"'])


class ThroughTheApp(unittest.TestCase):
    """Real requests through server.app (tests/test_layer_questions_routes.Harness: real middleware and JWT, fake db)."""

    def test_a_pm_picks_the_type_and_a_pick_not_offered_is_422(self):
        import test_layer_questions_routes as R
        h = R.Harness()
        h.walls = two_floors()
        qs = R.run(h.send("pm_full", "GET", "layer-questions")).json()["questions"]
        q = next(x for x in qs if x["kind"] == "wall_thickness" and x["thickness_in"] == 11.25)
        self.assertIsNone(q["prefill"])
        bad = R.run(h.send("pm_full", "POST", f"layer-questions/{q['id']}/answer", json=R.body(q, "yes", choice="9")))
        self.assertEqual(bad.status_code, 422, bad.text[:200])
        self.assertEqual(h.db[lq().COLLECTION].docs, [])
        ok = R.run(h.send("pm_full", "POST", f"layer-questions/{q['id']}/answer", json=R.body(q, "yes", choice="3")))
        self.assertEqual(ok.status_code, 200, ok.text[:200])
        self.assertEqual([(d["answer"], d["choice"]) for d in h.db[lq().COLLECTION].docs], [("yes", "3")])
        self.assertAlmostEqual(dict(h.wall_figures()).get("Wall type 3", 0.0) * 1.0, 20.0, places=1)


class TheRuleOverRandomSets(unittest.TestCase):

    def test_typed_by_answers_plus_left_untyped_is_the_untagged_feet(self):
        rnd = random.Random(1223)
        for trial in range(12):
            spec = [(100 + 160 * i, 100, rnd.choice([48, 96, 120]), rnd.choice([6, 11.25, 8, 9.5])) for i in range(5)]
            rows = legend(floor(spec, "p2") + floor(spec, "p3", "A-103", "THIRD FLOOR PLAN"))
            untagged = dict(figures(takeoff(rows, {}))).get("Walls, type not shown", 0.0)
            answers = {}
            for u in thick_units(rows):
                if rnd.random() < 0.6:
                    answers[u["id"]] = answer(u, "yes", choice=sorted(u["options"])[0])
            got = dict(figures(takeoff(rows, answers)))
            typed = sum(v for k, v in got.items() if k.startswith("Wall type"))
            self.assertAlmostEqual(typed + got.get("Walls, type not shown", 0.0), untagged, places=1, msg=trial)


if __name__ == "__main__":
    unittest.main()
