"""A TAG AT A CORNER NAMES BOTH ITS WALLS (ruled 2026-12-23, walls on any set; lib.plan_walls.corner_mate).

Layered set B draws the same floor on two sheets. Its corner diamonds sit in the inside of an L, the leader into one
leg on one sheet and into the other leg on the next: one wall was typed on p6 and the other on p7 (274 against 125 ft
untyped on one plan). A diamond in the inside of a corner, its leader into either leg within CORNER_TAG_IN of the
corner, names both legs when they are as thick - the leg no tag of its own names takes it; a leg with its own tag
keeps its own; a leg of another thickness is another type and is never named by it.

INVARIANT: the same drawing shifted, turned or mirrored gives the same types.
"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

import test_a_wall_layer_is_named_or_asked as G  # noqa: E402

Q = G.Q
T = 6.0 * Q


def plan(into="h", own=None, far=False):
    """An L: a 6" wall along y 300 from x 100 to 400, a 6" wall up from its east end to y 100; a "2" diamond in the
    inside of the corner, its leader into the leg `into`. own: a tag of its own on the other leg. far: the leader lands
    30" from the corner."""
    dr = [G._draw("A-WALL", G._seg(100, 300, 400, 300), G._seg(100 + 0, 300 + T, 400, 300 + T)),
          G._draw("A-WALL", G._seg(400 - T, 100, 400 - T, 300), G._seg(400, 100, 400, 300))]
    words = []
    off = 45.0 if far else 0.0
    if into == "h":
        d, w = G.tag("2", 370 - off, 270, leader_to=(370 - off, 300 + T / 2))
    else:
        d, w = G.tag("2", 365, 280 - off, leader_to=(400 - T / 2, 280 - off))
        d["items"][-1] = G._seg(375, 280 - off, 400 - T / 2, 280 - off)
    dr.append(d)
    words.append(w)
    if own:
        d2, w2 = (G.tag(own, 360, 150, leader_to=(400 - T / 2, 150)) if into == "h"
                  else G.tag(own, 200, 340, leader_to=(200, 300 + T / 2)))
        if into == "h":
            d2["items"][-1] = G._seg(370, 150, 400 - T / 2, 150)
        dr.append(d2)
        words.append(w2)
    return dr, words


def transform(dr, words, f):
    out = []
    for d in dr:
        items = [(it[0], f(*it[1]), f(*it[2])) for it in d["items"]]
        xs = [v for it in items for v in (it[1][0], it[2][0])]
        ys = [v for it in items for v in (it[1][1], it[2][1])]
        out.append(dict(d, items=items, rect=(min(xs), min(ys), max(xs), max(ys))))
    return out, [(t, *f(x, y)) for t, x, y in words]


def types(dr, words):
    res = G.read(dr, words, widest_door_in=36.0, legend_tags={"2": 6.0, "3": 6.0})
    return sorted((w["axis"] if w["axis"] else "", w["status"], w.get("type")) for w in res["walls"]), res


def by_leg(res, turned=False):
    """{long leg / short leg: type} - legs told apart by length, so a turned plan compares with the original."""
    ws = sorted(res["walls"], key=lambda w: -w["lf"])
    return [(round(w["lf"], 1), w.get("type")) for w in ws]


class ATagAtACornerNamesBothWalls(unittest.TestCase):

    def test_leader_into_either_leg_types_both(self):
        for into in ("h", "v"):
            _t, res = types(*plan(into))
            self.assertEqual([t for _l, t in by_leg(res)], ["2", "2"], (into, by_leg(res)))

    def test_a_leg_with_its_own_tag_keeps_it(self):
        _t, res = types(*plan("h", own="3"))
        self.assertEqual(sorted(t for _l, t in by_leg(res)), ["2", "3"])

    def test_a_leg_of_another_thickness_is_not_named(self):
        dr, words = plan("h")
        dr[1] = G._draw("A-WALL", G._seg(400 - 10 * Q, 100, 400 - 10 * Q, 300), G._seg(400, 100, 400, 300))
        _t, res = types(dr, words)
        self.assertEqual(sorted(str(t) for _l, t in by_leg(res)), ["2", "None"])

    def test_a_leader_far_from_the_corner_names_one_wall(self):
        _t, res = types(*plan("h", far=True))
        self.assertEqual(sorted(str(t) for _l, t in by_leg(res)), ["2", "None"])


class ALeaderEndingInAWallAlongItNamesIt(unittest.TestCase):
    """Layered set B's party wall between two apartments: its "2A" diamond sits above the wall's end, the leader runs
    down ALONG the wall and ends inside it. A leader that crosses no wall and ends inside exactly one wall names it."""

    def plan(self, end_in=4.0):
        dr = [G._draw("A-WALL", G._seg(300, 300, 300, 600), G._seg(300 + T, 300, 300 + T, 600))]
        d, w = G.tag("2", 300 + T / 2, 270, leader_to=(300 + T / 2, 300 + end_in))
        dr.append(d)
        return G.read(dr, [w], widest_door_in=36.0, legend_tags={"2": 6.0})

    def test_it_names_the_wall(self):
        ws = self.plan()["walls"]
        self.assertEqual([(x["status"], x.get("type")) for x in ws], [("typed", "2")])

    def test_a_leader_short_of_the_wall_names_nothing(self):
        ws = self.plan(end_in=-6.0)["walls"]
        self.assertEqual([x["status"] for x in ws], ["untyped"])


class TheSameDrawingMovedGivesTheSameTypes(unittest.TestCase):

    MOVES = {
        "shifted": lambda x, y: (x + 137.0, y + 59.0),
        "turned": lambda x, y: (1200.0 - y, x),
        "mirrored": lambda x, y: (1500.0 - x, y),
        "flipped": lambda x, y: (x, 1200.0 - y),
    }

    def test_every_move(self):
        for into in ("h", "v"):
            base = by_leg(types(*plan(into))[1])
            for name, f in self.MOVES.items():
                got = by_leg(types(*transform(*plan(into), f))[1])
                self.assertEqual(got, base, (into, name))


if __name__ == "__main__":
    unittest.main()
