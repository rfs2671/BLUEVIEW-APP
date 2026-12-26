"""EACH STRETCH OF A LINE BELONGS TO THE THICKNESS DRAWN AT THAT STRETCH, UP TO THE DRAWN JOG (walls on any set;
lib.plan_walls.absorb_short).

Layered set A's exterior wall (type 2, 11 1/4") jogs out to a column wrap (type 5, 17 1/2"). A closet wall abuts the
wrap a few inches below the jog, so the wrap's inner face is broken there: the wrap's band was read from below the
closet wall only, and the stretch from the jog to it - drawn 17 1/2" thick - was counted in the type-2 wall's length
(5.55 ft where its drawn box is 4.95 ft; the wrap 1.64 ft where it is drawn 2.25 ft). A piece shorter than it is thick at
the end of a run, separated from it only by the end of a wall abutting the band's face, is that run's end, the abutting
wall's width included: whatever wall abuts there, the stretch is the thickness drawn at it.

INVARIANT: the same drawing shifted, turned or mirrored reads the same lengths.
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
import test_a_tag_types_only_the_wall_its_leader_ends_in as C  # noqa: E402

Q = G.Q
X = 600.0                       # the outer face
JOG, ABUT = 250.0, 256.0        # the jog to the wrap; the closet wall's upper face
THIN, THICK, CLOSET = 11.25 * Q, 17.5 * Q, 4.75 * Q


def plan():
    dr = [G._draw("A-WALL",
                  G._seg(X, 100, X, 400),                                   # the outer face, unbroken
                  G._seg(X - THIN, 100, X - THIN, JOG),                     # the type-2 wall's inner face
                  G._seg(X - THICK, JOG, X - THIN, JOG),                    # the drawn jog
                  G._seg(X - THICK, JOG, X - THICK, ABUT),                  # the wrap's inner face above the closet wall
                  G._seg(X - THICK, ABUT + CLOSET, X - THICK, 400),         # ... and below it
                  G._seg(X - THICK, 400, X, 400)),
          G._draw("A-WALL", G._seg(300, ABUT, X - THICK, ABUT), G._seg(300, ABUT + CLOSET, X - THICK, ABUT + CLOSET))]
    d2, w2 = G.tag("2", X + 40, 150, leader_to=(X - THIN / 2, 150))
    d2["items"][-1] = G._seg(X + 30, 150, X - THIN / 2, 150)
    d5, w5 = G.tag("5", X + 40, 350, leader_to=(X - THICK / 2, 350))
    d5["items"][-1] = G._seg(X + 30, 350, X - THICK / 2, 350)
    return dr + [d2, d5], [w2, w5]


def lengths(dr, words, ax="v"):
    from lib import plan_walls as pw
    res = pw.floor_walls(G.Page(dr, words), scale_sheet=G.Sheet(G.VP((0, 0, 2000, 1500))), legend_thickest_in=18.0,
                         widest_door_in=36.0, legend_tags={"2": 11.25, "5": 17.5, "8": 4.75})
    return {w.get("type"): round(w["lf"] + w.get("opening_lf", 0.0), 2) for w in res["walls"] if w["axis"] == ax}


class ALineBelongsToTheThicknessDrawnThere(unittest.TestCase):

    def test_the_wrap_runs_from_the_jog(self):
        got = lengths(*plan())
        self.assertAlmostEqual(got["5"], (400 - JOG) / Q / 12, delta=0.02, msg=got)
        self.assertAlmostEqual(got["2"], (JOG - 100) / Q / 12, delta=0.02, msg=got)

    def test_wherever_the_closet_wall_abuts_below_the_jog(self):
        global ABUT
        was = ABUT
        try:
            for ABUT in (253.0, 256.0, 262.0, 270.0, 280.0, 300.0):
                got = lengths(*plan())
                self.assertAlmostEqual(got["5"], (400 - JOG) / Q / 12, delta=0.02, msg=(ABUT, got))
                self.assertAlmostEqual(got["2"], (JOG - 100) / Q / 12, delta=0.02, msg=(ABUT, got))
        finally:
            ABUT = was

    def test_moved_every_way_it_reads_the_same(self):
        base = lengths(*plan())
        for f in (lambda x, y: (x + 333.0, y + 77.0), lambda x, y: (-x + 1500.0, y), lambda x, y: (x, -y + 900.0)):
            self.assertEqual(lengths(*C.transform(*plan(), f)), base)
        self.assertEqual(lengths(*C.transform(*plan(), lambda x, y: (y, x)), ax="h"), base)


if __name__ == "__main__":
    unittest.main()
