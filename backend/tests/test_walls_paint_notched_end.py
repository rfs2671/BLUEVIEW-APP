"""A SKEWED WALL WHOSE END IS NOTCHED BY A SQUARE BODY IS STILL A WALL (plan_walls_ink), on synthetic drawings only.

A wall drawn off the axes that butts a column (or any body drawn square to the sheet) is often filled as one polygon cut
along that body's faces: its end has a short step along the sheet's axes. Those two short edges are not square to the
wall, so the whole body used to be refused as "not square in any frame" and absorbed as a corner of the column with NO
length. The rule now: when a shape is not square, its straight full-thickness CORE is still a wall - the longest stretch
along the longest edge's direction where the shape is one band of constant thickness with straight faces - provided that
core is most of the shape (CORE_SHARE) and long for its thickness (CORE_MIN_RATIO). What is outside the core (the notch)
stays an odd piece exactly as before (a corner piece when it touches a wall or column, else a listed leftover). A
triangle, an arc or a fan is no band and is still never guessed at.

The property test runs over the shape space: thickness, angle (both signs, small and large), how far the end straddles
the square body, one or both ends notched, length, a door gap between two such walls, doubled outline strokes and
furniture lines drawn beside the wall (strokes are never paint).
Run alone: python -m pytest tests/test_walls_paint_notched_end.py
"""
from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from shapely.geometry import Polygon, box  # noqa: E402

import test_walls_from_paint as T  # noqa: E402

PPI = T.PPI
YELLOW, GREY = T.YELLOW, T.GREY


def strip(x_top, y_top, length_pt, thick_pt, deg):
    """A painted strip whose axis starts at (x_top, y_top) and runs DOWN the sheet, turned `deg` degrees off vertical."""
    th = math.radians(deg)
    ux, uy = math.sin(th), math.cos(th)            # along the strip (down the sheet)
    nx, ny = uy, -ux                               # across
    h = thick_pt / 2
    a = (x_top - nx * h, y_top - ny * h)
    b = (x_top + nx * h, y_top + ny * h)
    return Polygon([a, b, (b[0] + ux * length_pt, b[1] + uy * length_pt), (a[0] + ux * length_pt, a[1] + uy * length_pt)])


def column(x0, y0, x1, y1):
    return [T.rect(GREY, x0, y0, x1, y1)] + T.stipple(x0, y0, x1, y1, 30)


def more_columns():
    """(the plan uses the grey: five more stippled columns away from the wall under test)"""
    d = []
    for k in range(1, 6):
        d += column(1300 + 40 * k, 800, 1313.5 + 40 * k, 827)
    return d


def notched(col, s):
    """The strip with the column cut out of it: one polygon whose end steps along the column's faces."""
    g = s.difference(box(*col))
    if g.geom_type != "Polygon":
        g = max(g.geoms, key=lambda q: q.area)
    return g


def as_drawing(g, colour=YELLOW):
    return T.poly(colour, [tuple(p) for p in list(g.exterior.coords)[:-1]])


def full_thickness_stretch(x_top, y_top, length_pt, thick_pt, deg, cols, step=0.02):
    """The longest stretch along the strip where its whole cross-section is clear of every column: sampled straight from the
    drawn geometry (an oracle independent of the reader's own cut)."""
    from shapely.geometry import LineString
    th = math.radians(deg)
    ux, uy = math.sin(th), math.cos(th)
    nx, ny = uy, -ux
    h = thick_pt / 2
    boxes = [box(*c) for c in cols]
    best = cur = 0.0
    n = int(length_pt / step)
    for i in range(n + 1):
        u = i * step
        cx, cy = x_top + ux * u, y_top + uy * u
        seg = LineString([(cx - nx * h, cy - ny * h), (cx + nx * h, cy + ny * h)])
        if any(b.intersects(seg) and b.intersection(seg).length > 1e-9 for b in boxes):
            cur = 0.0
        else:
            cur += step if i else 0.0
            best = max(best, cur)
    return best


def walls_near(r, x0, y0, x1, y1):
    out = []
    for w in r["walls"]:
        if w["kind"] != "partition":
            continue
        for q in w["pieces"]:
            if q[0] < x1 and q[2] > x0 and q[1] < y1 and q[3] > y0:
                out.append(w)
                break
    return out


class ASkewedWallNotchedByAColumnIsAWall(unittest.TestCase):
    def test_the_baily_shape_a_wall_five_degrees_off_butting_a_column_corner(self):
        # a 24 x 12 in column; a 3 in framed wall 5.3 degrees off vertical whose top end straddles the column's right face
        col = (1000.0, 300.0, 1027.0, 313.5)
        t = 3.0 * PPI
        s = strip(1026.0, 306.0, 30.0, t, -5.3)
        g = notched(col, s)
        r = T.read(T.plan_walls(column(*col) + [as_drawing(g)] + more_columns()))
        ws = walls_near(r, 1015, 312, 1035, 340)
        self.assertEqual(len(ws), 1, f"walls by the column: {[(w['pieces'], w['lf']) for w in ws]}")
        lf_in = ws[0]["lf"] * 12.0
        self.assertGreater(lf_in, (g.area / t) / PPI - 3.0 * 2)     # the full-thickness stretch, give or take the cap bevels
        self.assertLessEqual(lf_in, 30.0 / PPI + 0.5)               # never more than the strip itself
        # the column is still a column, and the notch is given to it as a corner piece: no length
        self.assertTrue(any(c["rect"][0] == 1000.0 for c in r["columns"]))
        self.assertFalse(r["leftovers"])

    def test_property_over_thickness_angle_straddle_ends_length_gaps_and_strokes(self):
        checked = 0
        for thick_in in (3.0, 4.5, 6.0, 8.0):
            for deg in (2.0, 5.3, 12.0, -7.0, -30.0, 40.0):
                for straddle in (0.3, 0.7):
                    for both in (False, True):
                        for length_in in (30.0, 96.0):
                            with self.subTest(t=thick_in, deg=deg, straddle=straddle, both=both, L=length_in):
                                self._one(thick_in, deg, straddle, both, length_in)
                                checked += 1
        self.assertEqual(checked, 4 * 6 * 2 * 2 * 2)

    def _one(self, thick_in, deg, straddle, both, length_in):
        t = thick_in * PPI
        L = length_in * PPI
        th = math.radians(deg)
        ux, uy = math.sin(th), math.cos(th)
        col = (1000.0, 300.0, 1027.0, 313.5)
        # the strip's top straddles the column's right face by `straddle` of its thickness, starting inside the column
        x_top = col[2] - (straddle - 0.5) * t / max(math.cos(th), 0.3)
        y_top = col[3] - 3.0
        s = strip(x_top, y_top, L, t, deg)
        cols = [col]
        if both:
            # a second column at the far end, the strip's far end straddling its left face
            ex, ey = x_top + ux * L, y_top + uy * L
            col2 = (ex - 3.0 - 27.0 + (straddle - 0.5) * t, ey - 1.0, ex + (straddle - 0.5) * t, ey + 12.5)
            col2 = (round(col2[0], 3), round(col2[1], 3), round(col2[2], 3), round(col2[3], 3))
            cols.append(col2)
        g = s
        for c in cols:
            g = g.difference(box(*c))
            if g.geom_type != "Polygon":
                g = max(g.geoms, key=lambda q: q.area)
        d = []
        for c in cols:
            d += column(*c)
        d.append(as_drawing(g))
        # strokes beside the wall: its outline drawn twice (doubled line) and a furniture line 6 in off its face
        ring = list(g.exterior.coords)
        for k in range(2):
            d += [T.line(ring[i][0], ring[i][1], ring[i + 1][0], ring[i + 1][1]) for i in range(len(ring) - 1)]
        mx, my = x_top + ux * L / 2, y_top + uy * L / 2
        nx, ny = uy, -ux
        off = t / 2 + 6 * PPI
        d.append(T.line(mx + nx * off - ux * 10, my + ny * off - uy * 10, mx + nx * off + ux * 10, my + ny * off + uy * 10))
        r = T.read(T.plan_walls(d + more_columns()))
        xs = [p[0] for p in ring]
        ys = [p[1] for p in ring]
        ws = walls_near(r, min(xs), min(ys), max(xs), max(ys))
        core = full_thickness_stretch(x_top, y_top, L, t, deg, cols)
        if core < 3.0 * t:
            # too little of it is full thickness to be a run (a block wedged between two columns): never read as length, as
            # before - it is the columns' corner paint
            self.assertEqual(ws, [], f"core {core:.1f} pt of a {t:.1f} pt band")
            return
        self.assertEqual(len(ws), 1, f"walls {[(w['pieces'], w['lf']) for w in ws]}")
        lf_pt = ws[0]["lf"] * 12.0 * PPI
        # the read length is the band's full-thickness stretch (an independent sampling of the drawn geometry), never more
        # than the strip and never the notch (lf is rounded to 0.01 ft)
        self.assertAlmostEqual(lf_pt, core, delta=0.6, msg=f"read {lf_pt:.2f} pt, full-thickness stretch {core:.2f} pt")
        self.assertLessEqual(lf_pt, L + 0.5)
        self.assertFalse(r["leftovers"], r["leftovers"])

    def test_a_door_gap_between_two_notched_walls_is_not_wall(self):
        col = (1000.0, 300.0, 1027.0, 313.5)
        t = 4.5 * PPI
        s1 = strip(1026.0, 306.0, 30.0 * PPI, t, -6.0)
        g1 = notched(col, s1)
        # a second strip on the same line after a 36 in door gap
        th = math.radians(-6.0)
        ux, uy = math.sin(th), math.cos(th)
        start = 30.0 * PPI + 36.0 * PPI
        s2 = strip(1026.0 + ux * start, 306.0 + uy * start, 40.0 * PPI, t, -6.0)
        r = T.read(T.plan_walls(column(*col) + [as_drawing(g1), as_drawing(Polygon(s2.exterior.coords))] + more_columns()))
        tot_in = sum(w["lf"] for w in walls_near(r, 990, 312, 1060, 420)) * 12.0
        core1 = (g1.area / t - (t * abs(math.tan(th)) + t + 1.0)) / PPI      # the notched wall's full-thickness stretch
        self.assertGreater(tot_in, core1 + 40.0 - 0.5)
        self.assertLess(tot_in, 30.0 + 40.0 + 0.5)          # the 36 in gap is never wall


class WhatIsNoBandIsStillNeverGuessed(unittest.TestCase):
    def test_a_triangle_an_arc_and_a_fan_give_no_wall(self):
        shapes = {
            "triangle": Polygon([(1400, 500), (1460, 500), (1400, 540)]),
            "arc": Polygon([(1400 + 60 * math.cos(math.radians(a)), 700 + 60 * math.sin(math.radians(a))) for a in range(200, 341, 4)]
                           + [(1400 + 55 * math.cos(math.radians(a)), 700 + 55 * math.sin(math.radians(a))) for a in range(340, 199, -4)]),
            "fan": Polygon([(1500, 500), (1560, 505), (1560, 520), (1500, 506)]),
        }
        for name, g in shapes.items():
            with self.subTest(shape=name):
                r = T.read(T.plan_walls([as_drawing(g)] + more_columns()))
                x0, y0, x1, y1 = g.bounds
                self.assertEqual(walls_near(r, x0, y0, x1, y1), [], name)
                self.assertTrue(r["leftovers"], name)


if __name__ == "__main__":
    unittest.main()
