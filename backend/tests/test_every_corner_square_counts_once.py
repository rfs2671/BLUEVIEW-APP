"""EVERY CORNER SQUARE COUNTS EXACTLY ONCE (ruled 2026-12-23, walls on any set).

The principle behind a wall's length at an L, a T and a cross: the sum over the walls of (length x thickness) is the
area of the walls' union - within 1%. A corner square in no wall makes the sum short; one in two walls makes it long.
On the reference set the old reading left the four corner squares of the building in no wall (70'-0" less 2 x 10"
for each long wall, 35'-8" less 2 x 11" for each side wall).

The plans here are generated: rectangles of wall, the faces drawn as the outline of their union (as CAD draws a wall
plan - a face stops where another wall meets it), random sizes, thicknesses and interior walls, then shifted, turned
and mirrored.
"""
from __future__ import annotations

import os
import random
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

import test_a_wall_layer_is_named_or_asked as G  # noqa: E402

Q = G.Q


def outline(rects, origin=(0, 0)):
    """The union of integer-point rectangles, drawn as its boundary: maximal horizontal and vertical segments."""
    x0 = min(r[0] for r in rects)
    y0 = min(r[1] for r in rects)
    x1 = max(r[2] for r in rects)
    y1 = max(r[3] for r in rects)
    g = np.zeros((int(y1 - y0) + 2, int(x1 - x0) + 2), bool)
    for a, b, c, d in rects:
        g[int(b - y0) + 1:int(d - y0) + 1, int(a - x0) + 1:int(c - x0) + 1] = True
    segs = []
    # horizontal edges: between row j-1 and j where the cell above differs from the cell below
    diff = g[1:, :] != g[:-1, :]
    for j in range(diff.shape[0]):
        row = diff[j]
        i = 0
        while i < len(row):
            if row[i]:
                k = i
                while k < len(row) and row[k] and g[j + 1, k] == g[j + 1, i]:
                    k += 1
                segs.append(G._seg(x0 + i - 1, y0 + j, x0 + k - 1, y0 + j))
                i = k
            else:
                i += 1
    diff = g[:, 1:] != g[:, :-1]
    for i in range(diff.shape[1]):
        col = diff[:, i]
        j = 0
        while j < len(col):
            if col[j]:
                k = j
                while k < len(col) and col[k] and g[k, i + 1] == g[j, i + 1]:
                    k += 1
                segs.append(G._seg(x0 + i, y0 + j - 1, x0 + i, y0 + k - 1))
                j = k
            else:
                j += 1
    return segs, int(g.sum())


def building(rng):
    """Outer ring of thickness t1 (12 to 18 pt), 1 to 3 interior walls of t2 (6 to 9 pt) across it, at whole points."""
    W, H = rng.randrange(300, 600), rng.randrange(200, 400)
    t1, t2 = rng.choice((12, 15, 16, 18)), rng.choice((6, 7, 9))
    X, Y = 200, 200
    rects = [(X, Y, X + W, Y + t1), (X, Y + H - t1, X + W, Y + H), (X, Y, X + t1, Y + H), (X + W - t1, Y, X + W, Y + H)]
    xs = []
    for _ in range(rng.randint(1, 3)):          # rooms at least 40 pt wide: walls a point apart are no drawing
        x = rng.randrange(X + t1 + 40, X + W - t1 - 40, 10)
        if all(abs(x - o) >= 40 + t2 for o in xs):
            xs.append(x)
    for x in xs:
        rects.append((x, Y + t1, x + t2, Y + H - t1))
    if rng.random() < 0.5:                       # a corridor wall across them: T and cross junctions
        y = rng.randrange(Y + t1 + 40, Y + H - t1 - 40, 10)
        rects.append((X + t1, y, X + W - t1, y + t2))
    return rects


def moved(rects, how):
    if how == "turned":
        return [(1400 - d, a, 1400 - b, c) for a, b, c, d in rects]
    if how == "mirrored":
        return [(1600 - c, b, 1600 - a, d) for a, b, c, d in rects]
    if how == "shifted":
        return [(a + 37, b + 53, c + 37, d + 53) for a, b, c, d in rects]
    return list(rects)


def identity(rects):
    rects = [(min(a, c), min(b, d), max(a, c), max(b, d)) for a, b, c, d in rects]
    segs, area_pt2 = outline(rects)
    res = G.read([G._draw("A-WALL", *segs)], widest_door_in=36.0)
    walls = [w for w in res["walls"] if w["status"] != "not_counted"]
    summed = sum(w["lf"] * 12 * w["thick_in"] for w in walls)
    return summed, area_pt2 / (Q * Q), res


class EveryCornerSquareCountsOnce(unittest.TestCase):

    def test_an_L_ring_counts_its_four_corners_once(self):
        rects = [(200, 200, 700, 215), (200, 485, 700, 500), (200, 200, 215, 500), (685, 200, 700, 500)]
        s, a, res = identity(rects)
        self.assertAlmostEqual(s / a, 1.0, delta=0.01, msg=[(w["axis"], w["lf"], w["thick_in"]) for w in res["walls"]])

    def test_generated_plans_moved_every_way(self):
        rng = random.Random(20261223)
        bad = []
        for n in range(40):
            base = building(rng)
            for how in ("as drawn", "shifted", "turned", "mirrored"):
                s, a, _res = identity(moved(base, how))
                if abs(s / a - 1.0) > 0.01:
                    bad.append((n, how, round(s / a, 4)))
        self.assertEqual(bad, [])


class TheInstrumentSeesTheSameOnARead(unittest.TestCase):
    """lib.plan_walls_area.identity, over the walls alone (no drawing to compare with): the corner squares where two
    walls meet are in the union; on every generated plan the sum is that union within 1% and no square is missing."""

    def test_identity_over_the_read_walls(self):
        from lib import plan_walls_area as A
        rng = random.Random(77)
        bad = []
        for n in range(20):
            base = building(rng)
            for how in ("as drawn", "turned", "mirrored"):
                _s, _a, res = identity(moved(base, how))
                got = A.identity(res["walls"], Q)
                if abs(got["ratio"] - 1.0) > 0.01 or got["missing_sf"] > 0.05:
                    bad.append((n, how, got))
        self.assertEqual(bad, [])

    def test_a_square_in_no_wall_is_missing_and_one_in_two_is_double(self):
        from lib import plan_walls_area as A
        h = {"axis": "h", "center_pt": 100.0, "from_pt": 100.0, "to_pt": 400.0, "lf": 300 / Q / 12, "thick_in": 8.0,
             "pieces": [[100.0, 96.0, 400.0, 104.0]]}
        v = {"axis": "v", "center_pt": 96.0, "from_pt": 104.0, "to_pt": 300.0, "lf": 196 / Q / 12, "thick_in": 8.0,
             "pieces": [[92.0, 104.0, 100.0, 300.0]]}
        got = A.identity([h, v], Q)                       # the square at x 92-100, y 96-104 is in neither wall
        self.assertAlmostEqual(got["missing_sf"], 64 / (144 * Q * Q), places=2)
        self.assertLess(got["ratio"], 1.0)
        v2 = dict(v, from_pt=96.0, lf=204 / Q / 12)        # the v wall takes the square: counted once
        self.assertAlmostEqual(A.identity([h, v2], Q)["ratio"], 1.0, places=3)
        h2 = dict(h, from_pt=92.0, lf=308 / Q / 12, pieces=[[92.0, 96.0, 400.0, 104.0]])
        got = A.identity([h2, v2], Q)                      # both take it: counted twice
        self.assertAlmostEqual(got["double_sf"], 64 / (144 * Q * Q), places=2)
        self.assertGreater(got["ratio"], 1.0)


if __name__ == "__main__":
    unittest.main()
