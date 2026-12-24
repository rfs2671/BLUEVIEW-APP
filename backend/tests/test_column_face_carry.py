"""A WALL'S LENGTH ALONG A COLUMN IS AN INTERVAL UNION, NOT A SUM (ruling 2026-12-22, review of 370d3691: P1-1, P1-2).
lib.plan_walls_ink.face_pieces_of, lib.plan_takeoff_trades.wall_lines. Synthetic drawings only.

  The framed pieces on a column's faces that continue a counted wall's line are projected onto the wall's axis: the length
  they add is the UNION of those intervals less what the wall already covers. Pieces in front of and behind one column add
  the stretch once. They are carried only onto a FRAMED wall of the same fill, never onto concrete. When walls of
  different types meet the pieces, neither gets them: they are a named line, "Wall beside a column, type not proven".
  Nothing depends on the order of the lists, on the drawing's angle or on its mirror image.
Run alone: python -m pytest tests/test_column_face_carry.py
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_walls_from_paint as T  # noqa: E402
from test_column_proof import PAGE, SCALE  # noqa: E402
from test_walls_paint_columns import ANGLES, at, body, framed  # noqa: E402
from test_walls_paint_concrete_layers import more_columns  # noqa: E402

from lib import plan_takeoff_trades as TT  # noqa: E402
from lib import plan_walls as W  # noqa: E402
from lib import plan_walls_ink as ink  # noqa: E402

PPI = T.PPI
X0, Y0 = 1000.0, 300.0


def wall(u0, L, n0, n1, deg=0.0):
    return framed(*at(X0, Y0, deg, u0, 0.0), L, n0, n1, deg)


def read(d):
    return T.read(T.plan_walls(d + more_columns()))


def carried_ft(r):
    return round(sum(w.get("lf_on_column_faces") or 0.0 for w in r["walls"]), 2)


def outcomes(r):
    return sorted(p["outcome"] for c in r["columns"] for p in c["face_pieces"])


LAYOUTS = {
    # a column 8 deep, 24 along, in the line of a 12 in stud wall: 2 in framing on BOTH its faces, the wall on both sides
    "both faces, wall both sides": lambda deg: (body(X0, Y0, 24.0, 0.0, 8.0, deg) + wall(-96, 96, -2, 10, deg) +
                                                wall(24, 96, -2, 10, deg) + wall(0, 24, -2, 0, deg) + wall(0, 24, 8, 10, deg)),
    "both faces, wall one side": lambda deg: (body(X0, Y0, 24.0, 0.0, 8.0, deg) + wall(-96, 96, -2, 10, deg) +
                                              wall(0, 24, -2, 0, deg) + wall(0, 24, 8, 10, deg)),
    "one face, wall one side": lambda deg: (body(X0, Y0, 24.0, 0.0, 12.0, deg) + wall(-96, 96, 10.5, 14.5, deg) +
                                            wall(0, 24, 12, 14.5, deg)),
}


class PiecesFrontAndBackAddTheStretchOnce(unittest.TestCase):
    def test_the_carried_length_is_the_union_of_the_pieces_on_the_walls_axis(self):
        for name, make in LAYOUTS.items():
            for deg in ANGLES:
                with self.subTest(layout=name, deg=deg):
                    r = read(make(deg))
                    self.assertEqual(outcomes(r).count(ink.FACE_WALL), 2 if name.startswith("both") else 1, outcomes(r))
                    self.assertAlmostEqual(carried_ft(r), 2.0, delta=0.03)
                    self.assertEqual(len([w for w in r["walls"] if w.get("lf_on_column_faces")]), 1)


class NeverOntoConcrete(unittest.TestCase):
    def test_framing_on_a_column_face_in_line_with_a_concrete_wall_is_furring(self):
        for deg in ANGLES:
            with self.subTest(deg=deg):
                d = body(X0, Y0, 24.0, 0.0, 12.0, deg) + body(*at(X0, Y0, deg, -120.0, 8.0), 120.0, 0.0, 8.0, deg) + \
                    wall(0, 24, 12, 15.5, deg)
                r = read(d)
                self.assertEqual(carried_ft(r), 0.0)
                self.assertEqual(outcomes(r), [ink.FACE_FURRING])


class TwoWallTypesMeetingThePieceProveNeither(unittest.TestCase):
    def layout(self, left, right, deg=0.0):
        return (body(X0, Y0, 24.0, 0.0, 12.0, deg) + wall(-96, 96, 11, 11 + left, deg) + wall(24, 96, 11, 11 + right, deg) +
                wall(0, 24, 12, 15, deg))

    def test_neither_wall_gets_it_it_is_named_and_the_order_does_not_matter(self):
        for left, right in ((4.0, 6.0), (6.0, 4.0)):
            for deg in ANGLES:
                with self.subTest(left=left, right=right, deg=deg):
                    r = read(self.layout(left, right, deg))
                    self.assertEqual(carried_ft(r), 0.0)
                    self.assertEqual(outcomes(r), [ink.FACE_UNPROVEN])
                    p = [p for c in r["columns"] for p in c["face_pieces"]][0]
                    self.assertAlmostEqual(p["length_in"], 24.0, delta=0.3)


def takeoff(d):
    r = read(d)
    res = {"walls": r["walls"], "columns": r["columns"], "source": "unlayered",
           "viewports": [{"title": "PLAN", "scale": SCALE, "box": [0, 0, 3000, 2000]}], "unattached": []}
    for w in res["walls"]:
        w.setdefault("scale", SCALE)
        w.setdefault("scale_text", SCALE)
    rows = W.wall_rows(res, PAGE, track="filed")
    for x in rows:
        x["payload"]["scale_text"] = SCALE
    out = TT.build(wall_rows=rows)
    return sorted((l.status, l.item, l.basis, round(l.qty or 0.0, 1)) for l in list(out.lines) + list(out.refused)
                  if l.trade == TT.WALLS and "5 inch" not in l.item and "Openings" not in l.basis)


class TheTakeoffDoesNotDependOnOrderAngleOrMirror(unittest.TestCase):
    def test_mirrored_and_rotated_floors_give_the_same_wall_quantities(self):
        t = TwoWallTypesMeetingThePieceProveNeither()
        for name, make in list(LAYOUTS.items()) + [("4|6", lambda deg: t.layout(4.0, 6.0, deg)),
                                                    ("6|4 (mirror)", lambda deg: t.layout(6.0, 4.0, deg))]:
            with self.subTest(layout=name):
                base = takeoff(make(0.0))
                for deg in (90.0, 180.0, 270.0):
                    self.assertEqual(takeoff(make(deg)), base, deg)
        a, b = takeoff(t.layout(4.0, 6.0)), takeoff(t.layout(6.0, 4.0))
        self.assertEqual(a, b)
        self.assertIn((TT.VERIFIED, TT.UNPROVEN_BESIDE_ITEM, "Gross LF (type not proven)", 2.0), a)

    def test_the_stretch_front_and_back_is_counted_once_in_the_takeoff(self):
        q = {(i, b): v for _s, i, b, v in takeoff(LAYOUTS["both faces, wall both sides"](0.0)) if b.startswith("Gross")}
        self.assertEqual(q, {("12 inch partitions, type not shown", "Gross LF (type not shown)"): 18.0}, q)


if __name__ == "__main__":
    unittest.main()
