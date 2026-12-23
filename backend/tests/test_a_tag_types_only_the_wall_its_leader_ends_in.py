"""A TAG TYPES ONLY THE WALL ITS LEADER ENDS IN OR CROSSES (ruled 2026-12-23; lib.plan_walls CORNER_TAG_IN).

This replaces "a tag at a corner names both its walls" of the same day. On the reference set's second floor the four
short closet walls are one design drawn four times; that rule typed two of them P3 only because the drafter set the
diamond on the closet side of the long wall there, and it cut a stair end wall in two by the tag of the wall meeting it.
A diamond in the inside of a corner, its leader into one leg, types that leg and nothing else. The other leg, when it
is as thick, stays untyped and carries the tag as its SUGGESTED type: the pre-filled answer of the one question per
thickness per set (lib.plan_layer_questions), never its type.

INVARIANT: the same drawing shifted, turned, mirrored or flipped gives the same types.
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


class ATagTypesOnlyItsLeadersWall(unittest.TestCase):

    def test_the_suggestion_survives_a_leg_drawn_as_overlapping_bands(self):
        # the other leg drawn twice over half its length (bands 2 pt apart): one wall, still suggested "2" (set B's
        # facade lost its suggestion in the merge and so had no question)
        dr, words = plan(into="v")
        dr.append(G._draw("A-WALL", G._seg(150, 302, 300, 302), G._seg(150, 302 + T, 300, 302 + T)))
        res = G.read(dr, words, widest_door_in=36.0, legend_tags={"2": 6.0, "3": 6.0})
        self.assertEqual(sorted((w["axis"], w["status"], w.get("type"), w.get("suggested_type"), len(w["pieces"]))
                                for w in res["walls"]), [("h", "untyped", None, "2", 3), ("v", "typed", "2", None, 1)])

    def _legs(self, res):
        """{axis: (type, suggested type)}"""
        return {w["axis"]: (w.get("type"), w.get("suggested_type")) for w in res["walls"]}

    def test_the_leader_types_its_leg_and_only_suggests_the_other(self):
        for into, other in (("h", "v"), ("v", "h")):
            _t, res = types(*plan(into))
            legs = self._legs(res)
            self.assertEqual(legs[into], ("2", None), (into, legs))
            self.assertEqual(legs[other], (None, "2"), (into, legs))
            self.assertEqual([w["status"] for w in res["walls"] if w["axis"] == other], ["untyped"])

    def test_a_leg_with_its_own_tag_keeps_it(self):
        _t, res = types(*plan("h", own="3"))
        self.assertEqual(sorted(t for _l, t in by_leg(res)), ["2", "3"])

    def test_a_leg_of_another_thickness_is_not_suggested(self):
        dr, words = plan("h")
        dr[1] = G._draw("A-WALL", G._seg(400 - 10 * Q, 100, 400 - 10 * Q, 300), G._seg(400, 100, 400, 300))
        _t, res = types(dr, words)
        self.assertEqual(self._legs(res)["v"], (None, None))

    def test_a_leader_far_from_the_corner_suggests_nothing(self):
        _t, res = types(*plan("h", far=True))
        self.assertEqual(self._legs(res)["v"], (None, None))

    def test_the_suggestion_is_the_thickness_questions_prefill_never_a_type(self):
        from lib import plan_layer_questions as lq
        u = {"options": {"2": "a", "3": "b"}, "suggested": {"2": 12.0}}
        self.assertEqual(lq._thick_prefill(u), "2")
        self.assertIsNone(lq._thick_prefill(dict(u, suggested={"2": 5.0, "3": 7.0})))   # they disagree: none
        self.assertIsNone(lq._thick_prefill(dict(u, suggested={"9": 5.0})))             # not offered: none
        self.assertEqual(lq._thick_prefill({"options": {"4": "a"}, "suggested": {}}), "4")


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
