"""NO OPENING IS IN NO FIGURE AND NO NOTE (ruled 2026-12-23; lib.plan_takeoff_trades.wall_lines).

A typed wall's doorways are in its gross and its net says "still includes N doorways (X LF), not deducted". A wall
with no type was counted by its solid length only, under "type not shown", and its doorways were in no figure and no
note: on layered set A a closet wall's 2 ft doorway beside the (2)18" doors. Every wall whose figure holds only its
solid length - no tag, asked, between two types, refused - now says its openings as "left out of this figure".

Over every status a wall can have (typed, untyped, asked, between two types, answered): the doorway is named.
"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

import test_a_wall_with_no_tag_is_asked_by_thickness as M  # noqa: E402

Q = M.Q


def rows(status="untyped", wall_type=None):
    """One floor: a 6" wall 20 ft solid with a 3 ft doorway in its run (two drawn pieces, the gap between them)."""
    rs = M.legend(M.floor([(100, 100, 240, 6)], "p2"))
    w = M.walls_of(rs)[0]
    p = w["payload"]
    x0, y0, _x1, y1 = p["rect"]
    a = x0 + 120 * Q
    p.update(pieces=[[x0, y0, a, y1], [a + 36 * Q, y0, a + 36 * Q + 120 * Q, y1]], opening_lf=3.0,
             rect=[x0, y0, a + 36 * Q + 120 * Q, y1])
    w["status"] = status
    if wall_type:
        p.update(wall_type=wall_type, tags=[wall_type])
    if status == "ambiguous":
        p.update(why="between two tags of different types, with no single joint to cut at", between_types=["9", "14"])
    return rs


def said(res):
    return " | ".join(str(x) for x in list(res.lines) + list(res.refused))


class AnOpeningIsInAFigureOrANote(unittest.TestCase):

    def test_typed_its_net_still_includes_the_doorway(self):
        s = said(M.takeoff(rows("typed", "9"), {}))
        self.assertIn("still includes 1 doorway (3 LF), not deducted", s)

    def test_untyped_its_line_says_the_doorway_is_left_out(self):
        res = M.takeoff(rows(), {})
        ln = next(l for l in res.lines if l.basis == "Gross LF (type not shown)")
        self.assertEqual(ln.qty, 20.0)                          # the figure is the solid wall, as before
        self.assertIn("left out of this figure: 1 doorway (3 LF)", ln.note)

    def test_asked_the_same_as_untyped_until_it_is_answered(self):
        rs = rows()
        u = next(u for u in M.thick_units(rs) if u["thickness_in"] == 6.0)
        self.assertIn("left out of this figure: 1 doorway (3 LF)", said(M.takeoff(rs, {})))
        s = said(M.takeoff(rs, {u["id"]: M.answer(u, "yes", choice="9")}))
        self.assertIn("still includes 1 doorway (3 LF), not deducted", s)      # answered: typed, in its gross
        self.assertNotIn("left out of this figure", s)

    def test_between_two_types_its_refusal_says_the_doorway(self):
        s = said(M.takeoff(rows("ambiguous"), {}))
        self.assertIn("left out of this figure: 1 doorway (3 LF)", s)

    def test_a_wall_with_no_opening_says_nothing_of_one(self):
        rs = M.legend(M.floor([(100, 100, 240, 6)], "p2"))
        self.assertNotIn("left out of this figure", said(M.takeoff(rs, {})))


if __name__ == "__main__":
    unittest.main()
