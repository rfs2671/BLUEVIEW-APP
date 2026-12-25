"""A CONCRETE WALL DRAWN AS TWO TOUCHING FILLS IS ONE WALL (plan_walls_ink), on synthetic drawings only.

A drawing program often fills one concrete wall as two layers lying face to face (a 6.9 in and a 3.1 in fill for a 10 in
wall). Each layer used to be read as a concrete wall of its own, so the wall's length was counted twice (and each layer's
thickness matched no legend thickness). The rule: two concrete bodies of the same direction whose faces TOUCH (within
LAYER_GAP_PT) and whose two ends each agree within the pair's total thickness are the LAYERS OF ONE BODY: one wall of the
summed thickness from the first end to the last. Concrete is poured as one piece, so unlike framed strips (a double stud
wall is two walls) no legend thickness is asked for. Bodies with a drawn gap between them, or a short column standing
beside a long wall (its ends are far from the wall's), are never joined.

The property test runs over the shape space: how the thickness is split, total thickness, angle (axes and skewed), the
step between the layers' ends, a gap between the layers, a column beside the wall, and strokes drawn over it.
Run alone: python -m pytest tests/test_walls_paint_concrete_layers.py
"""
from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from shapely.geometry import Polygon  # noqa: E402

import test_walls_from_paint as T  # noqa: E402

PPI = T.PPI
GREY = T.GREY


def band(x0, y0, length_pt, n0, n1, deg):
    """A band along direction `deg` (degrees from +x) from (x0, y0): across offsets n0..n1 (points)."""
    th = math.radians(deg)
    ux, uy = math.cos(th), math.sin(th)
    nx, ny = -uy, ux
    pts = [(x0 + nx * n0, y0 + ny * n0), (x0 + ux * length_pt + nx * n0, y0 + uy * length_pt + ny * n0),
           (x0 + ux * length_pt + nx * n1, y0 + uy * length_pt + ny * n1), (x0 + nx * n1, y0 + ny * n1)]
    return Polygon(pts)


def concrete(g, n=40):
    """The fill and its stipple: `n` marks spread along the band's middle, inside its own area (as concrete is drawn)."""
    c = g.centroid
    dots = []
    ring = list(g.exterior.coords)
    # the band's long direction: its longest edge
    (ax, ay), (bx, by) = max(zip(ring[:-1], ring[1:]), key=lambda e: math.dist(e[0], e[1]))
    L = math.dist((ax, ay), (bx, by))
    ux, uy = (bx - ax) / L, (by - ay) / L
    for i in range(n):
        f = (i + 0.5) / n - 0.5
        mx, my = c.x + ux * f * L * 0.9, c.y + uy * f * L * 0.9
        dots.append({"colour": (0, 0, 0), "filled": False, "rect": (mx - 0.3, my - 0.3, mx + 0.3, my + 0.3),
                     "items": [("l", (mx - 0.3, my - 0.3), (mx + 0.3, my + 0.3))]})
    return [T.poly(GREY, [tuple(p) for p in ring[:-1]])] + dots


def more_columns():
    d = []
    for k in range(1, 6):
        d += [T.rect(GREY, 1300 + 40 * k, 800, 1313.5 + 40 * k, 827)] + T.stipple(1300 + 40 * k, 800, 1313.5 + 40 * k, 827, 30)
    return d


def concrete_walls(r):
    return [w for w in r["walls"] if w["kind"] == "concrete"]


class AConcreteWallDrawnAsTwoLayersIsOneWall(unittest.TestCase):
    def test_a_ten_inch_wall_drawn_as_a_6_9_and_a_3_1_inch_fill_counts_its_length_once(self):
        L = 200.0 * PPI
        a = band(1000, 300, L, 0.0, 6.88 * PPI, 0.0)
        b = band(1000 + 9.0, 300, L - 9.0, 6.88 * PPI, 10.0 * PPI, 0.0)      # its end steps back 8 in, as Baily's does
        r = T.read(T.plan_walls(concrete(a) + concrete(b) + more_columns()))
        cw = concrete_walls(r)
        self.assertEqual(len(cw), 1, [(w["pieces"], w["lf"], w["thick_in"]) for w in cw])
        self.assertAlmostEqual(cw[0]["lf"] * 12.0, 200.0, delta=0.6)
        self.assertAlmostEqual(cw[0]["thick_in"], 10.0, delta=0.3)

    def test_property_over_split_thickness_angle_end_step_and_strokes(self):
        n = 0
        for total_in in (8.0, 10.0, 12.0):
            for share in (0.2, 0.5, 0.69):
                for deg in (0.0, 90.0, 30.0, -12.0):
                    for step_frac in (0.0, 0.5, 0.95):
                        with self.subTest(total=total_in, share=share, deg=deg, step=step_frac):
                            self._one(total_in, share, deg, step_frac)
                            n += 1
        self.assertEqual(n, 3 * 3 * 4 * 3)

    def _one(self, total_in, share, deg, step_frac):
        L_in = 160.0
        L = L_in * PPI
        T_pt = total_in * PPI
        cut = share * T_pt
        step = step_frac * T_pt                    # the second layer's end steps back by up to the total thickness
        th = math.radians(deg)
        ux, uy = math.cos(th), math.sin(th)
        x0, y0 = 1000.0, 300.0
        a = band(x0, y0, L, 0.0, cut, deg)
        b = band(x0 + ux * step, y0 + uy * step, L - step, cut, T_pt, deg)
        d = concrete(a) + concrete(b)
        ring = list(a.exterior.coords)
        d += [T.line(ring[i][0], ring[i][1], ring[i + 1][0], ring[i + 1][1]) for i in range(len(ring) - 1)]   # its outline stroked
        r = T.read(T.plan_walls(d + more_columns()))
        cw = concrete_walls(r)
        self.assertEqual(len(cw), 1, [(w["pieces"], w["lf"], w["thick_in"]) for w in cw])
        self.assertAlmostEqual(cw[0]["lf"] * 12.0, L_in, delta=0.6)       # the length once, from the first end to the last
        self.assertAlmostEqual(cw[0]["thick_in"], total_in, delta=0.3)

    def test_a_drawn_gap_between_two_concrete_bodies_keeps_two_walls(self):
        L = 160.0 * PPI
        a = band(1000, 300, L, 0.0, 6.0 * PPI, 0.0)
        b = band(1000, 300, L, 6.0 * PPI + 2.0, 12.0 * PPI + 2.0, 0.0)       # 2 pt apart: a cavity, two walls
        r = T.read(T.plan_walls(concrete(a) + concrete(b) + more_columns()))
        cw = concrete_walls(r)
        self.assertEqual(len(cw), 2)
        self.assertAlmostEqual(sum(w["lf"] for w in cw) * 12.0, 320.0, delta=1.0)

    def test_a_column_beside_a_wall_stays_a_column_and_the_wall_keeps_its_length(self):
        L = 160.0 * PPI
        wall = band(1000, 300, L, 0.0, 10.0 * PPI, 0.0)
        col = band(1000 + 60 * PPI, 300, 24.0 * PPI, 10.0 * PPI, 22.0 * PPI, 0.0)      # a 24 x 12 in column on its face
        r = T.read(T.plan_walls(concrete(wall) + concrete(col) + more_columns()))
        cw = concrete_walls(r)
        self.assertEqual(len(cw), 1)
        self.assertAlmostEqual(cw[0]["lf"] * 12.0, 160.0, delta=0.6)
        self.assertAlmostEqual(cw[0]["thick_in"], 10.0, delta=0.3)
        self.assertTrue(any(abs(c["rect"][0] - (1000 + 60 * PPI)) < 0.5 for c in r["columns"]))


if __name__ == "__main__":
    unittest.main()
