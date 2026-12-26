"""WHAT STANDS IN FRONT OF A WALL IS NOT THE WALL (2026-12-24; lib.plan_walls.bands).

Two lines are one wall only where no third face ends it: where the wall's own inner face runs on between them, the wall is
as thick as it is past there, and the empty strip in front is furring, named with its feet. A wrapped column's depth is the
wall's only over the wrap. A legend thickness never overrides a face drawn in between.
"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

import test_every_wall_line_ends_somewhere as E  # noqa: E402

G, Q, L = E.G, E.Q, E.L
#: legend: a 6" and a 10" wall, and a 14" one: the 10" wall with 4" in front reads as thick as it
KW = dict(legend_tags={"2": 6.0, "6": 10.0, "7": 14.0}, legend_thicknesses=[6.0, 10.0, 14.0], legend_thickest_in=14.0)


def ln(x0, y0, x1, y1):
    return G._draw(L, G._seg(x0, y0, x1, y1))


def reads(dr, words=()):
    import random
    rng = random.Random(3)
    for f in E.M.turns():
        d2, w2, _t = E.M.moved([d for d in dr if not d["layer"].startswith("S-")], words, [], f, rng)
        d2 += [G._draw(d["layer"], *[G._seg(*f(*it[1]), *f(*it[2])) for it in d["items"]]) for d in dr if d["layer"].startswith("S-")]
        from lib import plan_walls as pw
        yield pw.floor_walls(G.Page(d2, w2), scale_sheet=G.Sheet(G.VP((-3000, -3000, 3000, 3000))), widest_door_in=36.0, **KW)


def by_thick(res):
    out = {}
    for w in res["walls"]:
        out[round(w["thick_in"])] = round(out.get(round(w["thick_in"]), 0.0) + w["lf"], 1)
    return out


#: a 10" wall, y 500..515, x 400..900
FAR = ln(400, 515, 900, 515)


class FurringInFront(unittest.TestCase):

    def test_furring_and_then_a_wrapped_column(self):
        # the inner face stops at the wrap (x 640..680); the line in front starts at x 580, before it
        dr = [FAR, ln(400, 500, 640, 500), ln(680, 500, 900, 500), ln(580, 494, 680, 494), ln(640, 494, 640, 500), ln(680, 494, 680, 500)]
        for res in reads(dr):
            got = by_thick(res)
            self.assertAlmostEqual(got[14], 40 / 18, delta=0.2)
            self.assertAlmostEqual(got[10], 460 / 18, delta=0.2)
            self.assertEqual([(n["what"], n["lf"]) for n in E.named(res)], [("furring in front of a wall", 3.33)])

    def test_a_layer_line_that_ends_with_its_wall_stays_a_layer(self):
        # a 14" wall drawn with the line of its layer all the way
        for res in reads([FAR, ln(400, 500, 900, 500), ln(400, 494, 900, 494)]):
            self.assertEqual(by_thick(res), {14: 27.8})


class AWrappedColumnBesideAWall(unittest.TestCase):

    def test_the_wrap_and_the_wall_behind_it_are_one_wall_once(self):
        # the wall's own inner face is drawn on through the column; the wrap stands 4" in front of it, x 640..680
        dr = [FAR, ln(400, 500, 900, 500), ln(640, 494, 680, 494), ln(640, 494, 640, 500), ln(680, 494, 680, 500),
              G._draw("S-COLS", *[G._seg(*p) for p in ((642, 496, 678, 496), (678, 496, 678, 511), (678, 511, 642, 511), (642, 511, 642, 496))])]
        for res in reads(dr):
            got = by_thick(res)
            self.assertAlmostEqual(sum(got.values()), 500 / 18, delta=0.2)
            self.assertAlmostEqual(got.get(14, 0), 40 / 18, delta=0.2)


if __name__ == "__main__":
    unittest.main()
