"""A WALL MEETING A WALL BETWEEN TWO DOORS IS A JUNCTION, NOT A STROKE (walls on any set; lib.plan_walls.inside_perpendicular).

A piece lying inside a perpendicular wall's band is a stroke across that wall - hatch, a detail line - and is not wall
(edfc8771). The reference set's corridor wall meets each bedroom wall where that wall has a door on both sides of the
corridor: all that is left of the bedroom wall at the corridor is two stubs a few points long, closed by their jamb
lines. The jamb lines read across the stubs make a box shorter than it is thick - and the stubs, inside that box, were
dropped as strokes. With them went the evidence that a wall crosses the corridor wall there, so the corridor wall was
cut in two at every bedroom wall (28'-4" printed, read 12'-0" + 16'-0").

  * A box shorter than it is thick holds no stroke across it: a stub inside it that ends on the face of a wall crossing
    it is that wall's stem - the junction stands, the crossing wall is one run.
  * A stroke inside a real wall's band (longer than it is thick) is still a stroke.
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
Y = 300.0
T = 6.0 * Q            # the corridor wall, 6"
S = 4.0 * Q            # the bedroom wall, 4"


def corridor(x0, x1):
    return [G._seg(x0, Y, x1, Y), G._seg(x0, Y + T, x1, Y + T)]


def drawing(xc=300.0, up=4.5, down=7.5):
    """The corridor wall broken at x = xc by a 4" bedroom wall whose two doors leave `up` pt of it on one side of the
    corridor and `down` on the other (the reference set's: 3" and 5")."""
    a, b = xc - S / 2, xc + S / 2
    segs = corridor(100.0, a) + corridor(b, 700.0)
    for y0, y1 in ((Y - up, Y), (Y + T, Y + T + down)):
        segs += [G._seg(a, y0, a, y1), G._seg(b, y0, b, y1)]                 # the stub's faces
    segs += [G._seg(a, Y - up, b, Y - up), G._seg(a, Y + T + down, b, Y + T + down)]   # its jamb lines
    for y0, y1 in ((Y - 150.0, Y - up - 40.0), (Y + T + down + 40.0, Y + T + 150.0)):
        segs += [G._seg(a, y0, a, y1), G._seg(b, y0, b, y1)]                 # the bedroom wall past its doors
        segs += [G._seg(a, y1 if y1 < Y else y0, b, y1 if y1 < Y else y0)]   # closed at the door
    # the two doors: a leaf box in each opening, from the stub's jamb to the wall past it
    door = lambda y0, y1: G._draw("A-DOOR", G._seg(a, y0, b, y0), G._seg(b, y0, b, y1), G._seg(b, y1, a, y1),
                                  G._seg(a, y1, a, y0))
    return [G._draw("A-WALL", *segs), door(Y - up - 40.0, Y - up), door(Y + T + down, Y + T + down + 40.0)]


def h_walls(res):
    return sorted((round(w["lf"], 2), round(w["thick_in"], 2)) for w in res["walls"]
                  if w["axis"] == "h" and w["status"] != "not_counted" and w["thick_in"] > 5)


class AStemBetweenTwoDoorsIsAJunction(unittest.TestCase):

    def test_the_corridor_wall_is_one_run_through_the_junction(self):
        got = h_walls(G.read(drawing(), [], widest_door_in=36.0))
        self.assertEqual(len(got), 1, got)
        self.assertAlmostEqual(got[0][0], 600.0 / Q / 12, delta=0.05)

    def test_moved_along_the_wall_it_reads_the_same(self):
        for xc in (250.0, 420.0, 555.0):
            got = h_walls(G.read(drawing(xc), [], widest_door_in=36.0))
            self.assertEqual(len(got), 1, (xc, got))

    def test_a_stroke_across_a_real_wall_is_still_a_stroke(self):
        # a 3 pt pair of lines across the corridor wall, face to face: inside a band longer than it is thick
        segs = corridor(100.0, 700.0) + [G._seg(400.0, Y, 400.0, Y + T), G._seg(403.0, Y, 403.0, Y + T)]
        res = G.read([G._draw("A-WALL", *segs)], [], widest_door_in=36.0)
        self.assertEqual([w["axis"] for w in res["walls"] if w["status"] != "not_counted"], ["h"])


if __name__ == "__main__":
    unittest.main()
