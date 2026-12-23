"""A TAG INSIDE A T NAMES ITS STEM, NOT THE WALL IT MEETS (walls on any set; lib.plan_walls.corner_mate).

A tag at a corner names both its walls (421495e3): a diamond in the inside of an L, its leader into one leg, names the
other leg too - when no tag of its own names it. "Its own" is its WALL's: where a stem meets a wall that runs on past
it, the piece of that wall beside the stem is a piece of a wall tagged elsewhere along it, and keeps that wall's type. The
reference set's stair end walls (P1, 3'-0") were each cut at the P2 wall meeting them, and the foot beyond it typed P2
by the P2 diamond beside the stem: 2.0 ft P1 + 1.0 ft P2 where the plan draws one P1 wall.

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

import test_a_tag_at_a_corner_names_both_walls as C  # noqa: E402

G, Q, T = C.G, C.Q, C.T
SX = 240.0                                     # the stem's west face


def plan(stem_tag="2", through_tag="3"):
    """A 6" through wall along y 300 from x 100 to 400, its north face broken where a 6" stem comes down from y 100; the
    stem's tag in the inside of the T on its east side, its leader into the stem; the through wall's own tag far west."""
    dr = [G._draw("A-WALL", G._seg(100, 300, SX, 300), G._seg(SX + T, 300, 400, 300), G._seg(100, 300 + T, 400, 300 + T)),
          G._draw("A-WALL", G._seg(SX, 100, SX, 300), G._seg(SX + T, 100, SX + T, 300))]
    d, w = G.tag(stem_tag, SX + T + 25, 280, leader_to=(SX + T / 2, 280))       # its leader 13" from the corner
    d["items"][-1] = G._seg(SX + T + 15, 280, SX + T / 2, 280)
    d2, w2 = G.tag(through_tag, 140, 340, leader_to=(140, 300 + T / 2))
    return dr + [d, d2], [w, w2]


def legs(res):
    """[(axis, lf, type)] longest first."""
    return sorted(((w["axis"], round(w["lf"], 1), w.get("type")) for w in res["walls"]), key=lambda x: -x[1])


class ATagInsideATNamesItsStem(unittest.TestCase):

    def test_the_through_wall_keeps_its_own_type_whole(self):
        _t, res = C.types(*plan())
        got = legs(res)
        h = [x for x in got if x[0] == "h"]
        self.assertEqual([t for _a, _l, t in h], ["3"], got)                 # one through wall, its own type
        self.assertAlmostEqual(h[0][1], round(300 / Q / 12, 1), delta=0.05)
        self.assertEqual([t for a, _l, t in got if a == "v"], ["2"], got)     # the stem is named by its tag

    def test_moved_every_way_it_reads_the_same(self):
        base = sorted((a, t) for a, _l, t in legs(C.types(*plan())[1]))
        for f in (lambda x, y: (x + 333.0, y + 77.0), lambda x, y: (-x + 900.0, y), lambda x, y: (x, -y + 900.0)):
            got = sorted((a, t) for a, _l, t in legs(C.types(*C.transform(*plan(), f))[1]))
            self.assertEqual(got, base)
        swap = lambda x, y: (y, x)                                            # turned: the axes swap
        got = sorted(({"h": "v", "v": "h"}[a], t) for a, _l, t in legs(C.types(*C.transform(*plan(), swap))[1]))
        self.assertEqual(got, base)


if __name__ == "__main__":
    unittest.main()
