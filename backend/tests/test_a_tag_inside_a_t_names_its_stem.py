"""A TAG INSIDE A T TYPES ONLY THE WALL ITS LEADER ENDS IN (walls on any set; lib.plan_walls CORNER_TAG_IN).

A tag types only the wall its leader ends in or crosses (ruled 2026-12-23). Where a stem meets a wall that runs on
past it, the stem's tag inside the T never types the through wall, and the through wall's own tag along it types it
whole. The reference set's stair end walls (P1, 3'-0") read 2.0 ft P1 + 1.0 ft P2 under the withdrawn corner rule.
THE MIRRORED CLOSETS: four short closet walls of one design meet a long wall; the long wall's diamonds sit on the
closet side at one closet and on the far side at the other, every leader ending in the long wall. All four short walls
stay untyped, in every move of the drawing. The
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

import test_a_tag_types_only_the_wall_its_leader_ends_in as C  # noqa: E402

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


def closets():
    """Two long 6" walls (x 240 and x 640, y 100..500), each with two 6" closet walls running east from it at y 200 and
    y 400. Each long wall carries a "3" diamond near each closet wall, its leader ending in the long wall: at x 240 the
    diamonds sit on the closet side (in the inside of the T), at x 640 on the far side."""
    dr, words = [], []
    for x, side in ((240.0, +1), (640.0, -1)):
        # the closet side's face is broken where each closet wall meets it, as drawn
        dr.append(G._draw("A-WALL", G._seg(x, 100, x, 500), G._seg(x + T, 100, x + T, 200),
                          G._seg(x + T, 200 + T, x + T, 400), G._seg(x + T, 400 + T, x + T, 500)))
        for y in (200.0, 400.0):
            dr.append(G._draw("A-WALL", G._seg(x + T, y, x + T + 60, y), G._seg(x + T, y + T, x + T + 60, y + T)))
            dx = x + T + 22 if side > 0 else x - 22
            d, w = G.tag("3", dx, y - 12, leader_to=(x + T / 2, y - 12))
            d["items"][-1] = G._seg(dx - 10 if side > 0 else dx + 10, y - 12, x + T / 2, y - 12)
            dr.append(d)
            words.append(w)
    return dr, words


class TheMirroredClosets(unittest.TestCase):

    def _read(self, dr, words, swap=False):
        _t, res = C.types(dr, words)
        long_ax = "h" if swap else "v"
        return (sorted(w.get("type") or "-" for w in res["walls"] if w["axis"] == long_ax),
                sorted(w.get("type") or "-" for w in res["walls"] if w["axis"] != long_ax))

    def test_all_four_closet_walls_stay_untyped(self):
        longs, shorts = self._read(*closets())
        self.assertEqual(longs, ["3", "3"])
        self.assertEqual(shorts, ["-", "-", "-", "-"])

    def test_in_every_move(self):
        base = self._read(*closets())
        for f in (lambda x, y: (x + 333.0, y + 77.0), lambda x, y: (-x + 900.0, y), lambda x, y: (x, -y + 900.0)):
            self.assertEqual(self._read(*C.transform(*closets(), f)), base)
        self.assertEqual(self._read(*C.transform(*closets(), lambda x, y: (y, x)), swap=True), base)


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
