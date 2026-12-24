"""PAINTED PLANS (2026-12-24; lib.plan_walls_ink, lib.plan_walls_unlayered), invented and printed without layers.

  * a concrete piece too small to show its dots is known by its colour, its thickness and its line, never by a count of dots;
  * paint like a wall's that is not read is named with its feet and is in the paint account;
  * a tag whose leader reaches a wall drawn in another thickness stays on it: "tagged X, drawn N", held out and asked, and
    nothing guesses that wall's type nor the type of the wall its line goes on to;
  * a leader is followed at any angle.
"""
from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
from test_wall_paint_is_known_by_its_form import INSIDE, R, read, rows_of  # noqa: E402
from lib import plan_layer_questions as lq  # noqa: E402
from lib import plan_takeoff_trades as TT  # noqa: E402
from lib import plan_wall_type as wt  # noqa: E402


def concrete_feet(res):
    return sum(w["lf"] for w in res["walls"] if w.get("kind") == "concrete")


def named(res, what):
    return round(sum(x["lf"] for x in res.get("not_measured") or [] if x["what"] == what), 2)


class ASmallConcretePieceIsKept(unittest.TestCase):

    def test_a_pier_between_two_openings_is_in_a_figure_or_named_whatever_its_length(self):
        for inches in (12, 16, 20, 30, 40):
            x1 = 760 + inches * 1.5
            res = read(INSIDE, [[R(420, 150, 700, 165)], [R(760, 150, x1, 165)], [R(x1 + 60, 150, 1200, 165)]])
            got = concrete_feet(res) + named(res, "box in line with a wall")
            self.assertAlmostEqual(got, (280 + (x1 - 760) + (1200 - x1 - 60)) / 18, delta=0.15, msg=inches)

    def test_a_grey_cell_in_no_walls_line_is_no_wall(self):
        res = read(INSIDE, [[R(420, 150, 700, 165)]])
        base = concrete_feet(res)
        res = read(INSIDE, [[R(420, 150, 700, 165)]], plain=[[R(900, 780, 930, 800)]])
        self.assertAlmostEqual(concrete_feet(res), base, delta=0.05)

    def test_a_long_wall_painted_without_its_dots_is_named_and_in_the_account(self):
        res = read(INSIDE, [[R(420, 150, 700, 165)]], plain=[[R(500, 780, 860, 795)]])
        self.assertAlmostEqual(named(res, "painted, not read"), 20.0, delta=0.2)
        self.assertLess(res["paint"][0]["account"]["share"], 0.95)


class ATagStaysOnTheWallItReaches(unittest.TestCase):

    def setUp(self):
        # P-2 is a 6 inch partition; its leader ends in a wall drawn 4 inches, whose line goes on past a door
        self.res = read(INSIDE + [[R(500, 250, 700, 256)], [R(754, 250, 900, 256)]], [], [("P-2", 600, 200, (600, 253))])
        self.rows = rows_of(self.res)
        self.mine = [r for r in self.rows if r["payload"]["kind"] == "wall" and abs(r["payload"]["rect"][1] - 250) < 2]

    def test_nothing_guesses_its_type_nor_the_type_of_the_wall_its_line_goes_on_to(self):
        self.assertEqual(len(self.mine), 2)
        self.assertEqual([(r["status"], r["payload"].get("wall_type")) for r in self.mine], [("untyped", None)] * 2)

    def test_it_is_said_with_its_feet_and_asked(self):
        qs = [q for q in lq.units(self.rows) if q["kind"] == lq.MISMATCH_Q]
        self.assertEqual([(q["tag"], round(q["drawn_in"])) for q in qs], [("P2", 4)])
        self.assertAlmostEqual(qs[0]["lf"], 200 / 18, delta=0.1)
        said = [wt.Read(self.rows, {}).of(r) for r in self.mine]
        held = [s for s in said if s.held]
        self.assertEqual(len(held), 1)
        self.assertIn("tagged P2, drawn 4", held[0].why)

    def test_the_takeoff_never_calls_it_not_shown_nor_another_type(self):
        t = TT.build(wall_rows=self.rows)
        lines = [l for l in t.lines if l.qty and "4 inch" in l.item]
        self.assertAlmostEqual(sum(l.qty for l in lines), 146 / 18, delta=0.1)          # only the wall past the door
        self.assertTrue(all("P1 or P2" in l.item for l in lines), [l.item for l in lines])
        self.assertFalse([l for l in t.lines if l.item == "Wall type P1" and l.qty])
        self.assertAlmostEqual(sum(l.held_lf or 0 for l in t.refused if l.held_tag == "P2"), 200 / 18, delta=0.1)


class ALeaderIsReadAtAnyAngle(unittest.TestCase):

    def test_a_slanted_leader_types_the_wall_it_ends_in(self):
        for dx in (0, 14, 40, -60):
            res = read(INSIDE + [[R(500, 250, 700, 259)]], [], [("P-2", 600, 190, (600 + dx, 254.5))])
            got = [(w["type"], w.get("type_by")) for w in res["walls"] if abs(w["pieces"][0][1] - 250) < 2]
            self.assertEqual(got, [("P2", "tag")], dx)


if __name__ == "__main__":
    unittest.main()
