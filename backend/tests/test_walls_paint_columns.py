"""COLUMNS, RETURNS, WRAPS AND STACKED STUBS ON A PAINTED PLAN (plan_walls_ink), on synthetic drawings only.

Five rules, each over its shape space:

  * ONE STACKING RULE FOR EVERY KIND: two bodies of one family (concrete with concrete, framed with framed) whose faces
    touch and whose ends agree are ONE wall of the summed thickness - a jamb stub drawn as two 3 in strips too. No
    legend thickness is asked and no 10 in total is required. A drawn gap, or ends that do not agree, keep two.
  * A TAGGED SHORT CONCRETE BODY IS A WALL: a short concrete body (column-sized) that the leader of a tag of a CONCRETE
    wall type of the legend ENDS INSIDE is a wall the architect tagged, not a column. A leader that stops short of it, a
    tag the legend does not list, or a FRAMED type's tag (a leader to the framed wall that runs into the column, landing on
    the column - Baily's W1 and P2 tags do) leaves it a column.
  * A RETURN TAKES ITS BODY'S KIND: a concrete-coloured piece too small to show the hatch that touches a hatched concrete
    body of its colour is concrete (it is that body's paint); and a short concrete piece on a concrete wall's face, flush
    with the wall's end and as wide as the wall is thick, is that wall's RETURN (a wall, not a column).
  * BOARD ON A COLUMN THAT DOES NOT RUN PAST IT IS THE COLUMN'S WRAP, not a furring wall; board that runs on past the
    column is furring.
  * A COLUMN SAYS ITS SIZE, ITS PERIMETER, ITS EXPOSED FACES (a wall running into it buries only the width it meets) and
    how much of them board covers.
Run alone: python -m pytest tests/test_walls_paint_columns.py
"""
from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_walls_from_paint as T  # noqa: E402
from test_walls_paint_concrete_layers import band, concrete, more_columns  # noqa: E402

PPI = T.PPI
GREY, YELLOW, BAND = T.GREY, T.YELLOW, T.BAND
ANGLES = (0.0, 90.0, 30.0, -12.0)


def body(x0, y0, L_in, n0_in, n1_in, deg, marks=40):
    return concrete(band(x0, y0, L_in * PPI, n0_in * PPI, n1_in * PPI, deg), n=marks)


def framed(x0, y0, L_in, n0_in, n1_in, deg):
    g = band(x0, y0, L_in * PPI, n0_in * PPI, n1_in * PPI, deg)
    return [T.poly(YELLOW, [tuple(p) for p in list(g.exterior.coords)[:-1]])]


def at(x0, y0, deg, u_in, n_in):
    th = math.radians(deg)
    return (x0 + math.cos(th) * u_in * PPI - math.sin(th) * n_in * PPI, y0 + math.sin(th) * u_in * PPI + math.cos(th) * n_in * PPI)


def walls_at(r, x, y, reach=6.0):
    from shapely.geometry import Point, Polygon, box
    out = []
    for w in r["walls"]:
        for k, q in enumerate(w["pieces"]):
            g = Polygon(w["quads"][k]) if w.get("quads") else box(*q)
            if g.distance(Point(x, y)) <= reach:
                out.append(w)
                break
    return out


def columns_at(r, x, y, reach=6.0):
    return [c for c in r["columns"] if c["rect"][0] - reach <= x <= c["rect"][2] + reach and c["rect"][1] - reach <= y <= c["rect"][3] + reach]


class OneStackingRuleForEveryKind(unittest.TestCase):
    def test_a_jamb_stub_drawn_as_two_three_inch_strips_is_one_six_inch_stub(self):
        r = T.read(T.plan_walls(framed(1000, 200, 8.9, 0.0, 3.0, 0.0) + framed(1000, 200, 8.9, 3.0, 6.0, 0.0)))
        ws = walls_at(r, 1005, 203.4)
        self.assertEqual(len(ws), 1, [(w["pieces"], w["thick_in"]) for w in ws])
        self.assertAlmostEqual(ws[0]["thick_in"], 6.0, delta=0.15)
        self.assertAlmostEqual(ws[0]["lf"] * 12.0, 8.9, delta=0.3)

    def test_property_touching_faces_and_agreeing_ends_make_one_body_for_every_kind_length_and_angle(self):
        n = 0
        for kind in ("framed", "concrete"):
            for L in (6.0, 9.0, 20.0, 120.0):
                for (ta, tb) in ((3.0, 3.0), (2.5, 4.0), (4.0, 2.75)):
                    for deg in ANGLES:
                        for step in (0.0, 0.4):
                            with self.subTest(kind=kind, L=L, ta=ta, tb=tb, deg=deg, step=step):
                                mk = body if kind == "concrete" else framed
                                d = mk(1000, 300, L, 0.0, ta, deg) + mk(1000, 300, L - step * min(L, ta + tb) / 2.0, ta, ta + tb, deg)
                                r = T.read(T.plan_walls(d + more_columns()))
                                x, y = at(1000, 300, deg, L / 2.0, (ta + tb) / 2.0)
                                ws = walls_at(r, x, y, reach=2.0)
                                cs = columns_at(r, x, y, reach=0.5)
                                got = ws + cs
                                self.assertEqual(len(got), 1, [(w.get("pieces") or w.get("rect"), w.get("thick_in")) for w in got])
                                if ws:
                                    self.assertAlmostEqual(ws[0]["thick_in"], ta + tb, delta=0.2)
                                n += 1
        self.assertEqual(n, 192)

    def test_a_column_filled_as_two_rectangles_stepped_at_one_end_is_one_column(self):
        # a 12 x 24 in column filled as a 9 in body the whole length and a 3 in strip along its last 14 in (Baily's p14 NE
        # column): the ends agree within the pair's 12 in, so ONE column, not a 9 x 24 and a 3 x 14
        for deg in ANGLES:
            d = body(1000, 300, 24.0, 3.0, 12.0, deg) + body(*at(1000, 300, deg, 10.0, 0.0), 14.0, 0.0, 3.0, deg)
            r = T.read(T.plan_walls(d + more_columns()))
            cs = columns_at(r, *at(1000, 300, deg, 12.0, 6.0), reach=0.0)
            self.assertEqual(len(cs), 1, (deg, [c["rect"] for c in r["columns"] if c["rect"][0] < 1100]))
            self.assertAlmostEqual(cs[0]["size_in"][0], 12.0, delta=0.1)
            self.assertAlmostEqual(cs[0]["size_in"][1], 24.0, delta=0.1)

    def test_a_drawn_gap_or_ends_that_do_not_agree_keep_two(self):
        for kind in ("framed", "concrete"):
            mk = body if kind == "concrete" else framed
            gap = mk(1000, 300, 60.0, 0.0, 4.0, 0.0) + mk(1000, 300, 60.0, 5.0, 9.0, 0.0)       # 1 in gap (skins over a chase skin's 3.5 in)
            r = T.read(T.plan_walls(gap + more_columns()))
            self.assertEqual(len(walls_at(r, 1030, 300 + 4.5 * PPI, reach=3.0)), 2, kind)
            stagger = mk(1000, 300, 60.0, 0.0, 3.0, 0.0) + mk(1000 + 40 * PPI, 300, 60.0, 3.0, 6.0, 0.0)   # ends 40 in apart
            r = T.read(T.plan_walls(stagger + more_columns()))
            got = [w for w in r["walls"] if 299 < w["pieces"][0][1] < 308] + columns_at(r, 1050, 303, reach=0)
            self.assertGreaterEqual(len(got), 2, kind)


def s1_tag(x_end, y_end, text="S1"):
    return {"text": text, "x": x_end - 40.0, "y": y_end, "leader": [x_end - 30.0, y_end, x_end, y_end],
            "box": [x_end - 50.0, y_end - 10.0, x_end - 30.0, y_end + 10.0]}


class ATaggedShortConcreteBodyIsAWall(unittest.TestCase):
    def test_a_legend_tag_whose_leader_ends_inside_a_short_concrete_body_makes_it_a_wall(self):
        d = body(1000, 300, 30.0, 0.0, 10.0, 90.0) + more_columns()     # 30 in long, 10 in thick: column-sized
        r0 = T.read(T.plan_walls(d))
        self.assertEqual(len(columns_at(r0, 1000 - 5 * PPI, 300 + 15 * PPI)), 1)
        r = T.read(T.plan_walls(d), tags=[s1_tag(1000 - 5 * PPI, 300 + 15 * PPI)])
        ws = [w for w in walls_at(r, 1000 - 5 * PPI, 300 + 15 * PPI) if w["kind"] == "concrete"]
        self.assertEqual(len(ws), 1)
        self.assertEqual(ws[0]["type"], "S1")
        self.assertAlmostEqual(ws[0]["lf"] * 12.0, 30.0, delta=0.3)
        self.assertEqual(columns_at(r, 1000 - 5 * PPI, 300 + 15 * PPI), [])

    def test_property_only_a_concrete_type_tag_whose_leader_end_is_inside_the_body_makes_it_a_wall(self):
        n = 0
        for deg in ANGLES:
            for L in (12.0, 24.0, 34.0):
                for t_in in (8.0, 10.0, 12.0):
                    for case, (end_n, text, wall) in {"inside": (0.5, "S1", True), "edge_in": (0.02, "S1", True),
                                                      "short": (-0.25, "S1", False), "not_in_legend": (0.5, "S9", False),
                                                      "framed_tag": (0.5, "P1A", False)}.items():
                        with self.subTest(deg=deg, L=L, t=t_in, case=case):
                            d = body(1000, 300, L, 0.0, t_in, deg) + more_columns()
                            # the leader ends at the middle of the body's length, `end_n` of its thickness in from its low face
                            ex, ey = at(1000, 300, deg, L / 2.0, end_n * t_in if end_n > 0 else end_n * 8.0)
                            if case == "edge_in":
                                ex, ey = at(1000, 300, deg, L / 2.0, 0.05)
                            tag = {"text": text, "x": ex, "y": ey - 40.0, "leader": [ex, ey - 30.0, ex, ey],
                                   "box": [ex - 10.0, ey - 50.0, ex + 10.0, ey - 30.0]}
                            r = T.read(T.plan_walls(d), tags=[tag])
                            cx, cy = at(1000, 300, deg, L / 2.0, t_in / 2.0)
                            cw = [w for w in walls_at(r, cx, cy, reach=1.0) if w["kind"] == "concrete"]
                            cs = columns_at(r, cx, cy, reach=0.0)
                            if wall:
                                self.assertEqual((len(cw), len(cs)), (1, 0))
                            else:
                                self.assertEqual((len(cw), len(cs)), (0, 1))
                            n += 1
        self.assertEqual(n, 180)


class AReturnTakesItsBodysKind(unittest.TestCase):
    def test_an_unhatched_square_at_a_concrete_walls_end_continues_the_wall(self):
        # the wall's last 8 in are filled as a square of their own with too few stipple marks to show the hatch
        wall = body(1000, 300, 120.0, 0.0, 8.0, 0.0, marks=60)
        sq = [T.rect(GREY, 1000 - 8 * PPI, 300, 1000, 300 + 8 * PPI)] + T.stipple(1000 - 8 * PPI, 300, 1000, 300 + 8 * PPI, 3)
        r = T.read(T.plan_walls(wall + sq + more_columns()))
        cw = [w for w in walls_at(r, 1000 + 60 * PPI, 300 + 4 * PPI) if w["kind"] == "concrete"]
        self.assertEqual(len(cw), 1)
        self.assertAlmostEqual(cw[0]["lf"] * 12.0, 128.0, delta=0.4)

    def test_property_a_piece_showing_the_bodys_hatch_below_the_mark_count_takes_its_kind(self):
        # a square at the wall's end holding 11 marks (one short of STIPPLE_MARKS: not stippled on its own) at about the
        # wall's own density of marks is that wall's concrete; with no marks at all, a square too big to hide the hatch is not
        n = 0
        for side_in in (8.0, 10.0, 12.0):
            for marks_in_square, kept in ((11, True), (0, False)):
                with self.subTest(side=side_in, marks=marks_in_square):
                    s_ = side_in * PPI
                    # the wall's marks per area are such that the square would hold 17 at that density (Baily's p14 return
                    # holds 11 where 17 are expected): enough to show the hatch, so the mark count alone does not decide
                    wall = body(1000, 300, 120.0, 0.0, side_in, 0.0,
                                marks=round(17.0 * (120.0 * PPI - 1.6) * (s_ - 1.6) / (s_ - 1.6) ** 2))
                    sq = [T.rect(GREY, 1000 - s_, 300, 1000, 300 + s_)]
                    sq += [{"colour": (0, 0, 0), "filled": False, "rect": (1000 - s_ + 1.5 + i * (s_ - 3) / 11, 300 + s_ / 2 - 0.3,
                                                                          1000 - s_ + 2.1 + i * (s_ - 3) / 11, 300 + s_ / 2 + 0.3),
                            "items": [("l", (0, 0), (1, 1))]} for i in range(marks_in_square)]
                    r = T.read(T.plan_walls(wall + sq + more_columns()))
                    cw = [w for w in walls_at(r, 1000 + 60 * PPI, 300 + s_ / 2) if w["kind"] == "concrete"]
                    self.assertEqual(len(cw), 1)
                    self.assertAlmostEqual(cw[0]["lf"] * 12.0, 120.0 + (side_in if kept else 0.0), delta=0.4)
                    n += 1
        self.assertEqual(n, 6)

    def test_a_thin_unhatched_nub_at_a_concrete_walls_end_is_its_paint_edge_not_a_column(self):
        for t_in in (0.5, 1.0, 2.5):
            wall = body(1000, 300, 120.0, 0.0, 8.0, 0.0, marks=60)
            nub = [T.rect(GREY, 1000 + 120 * PPI, 300 + 2 * PPI, 1000 + 124 * PPI, 300 + (2 + t_in) * PPI)]   # 4 in long, t_in thick
            r = T.read(T.plan_walls(wall + nub + more_columns()))
            self.assertEqual(columns_at(r, 1000 + 122 * PPI, 300 + (2 + t_in / 2) * PPI, reach=0.0), [], t_in)
            self.assertEqual([w for w in walls_at(r, 1000 + 122 * PPI, 300 + (2 + t_in / 2) * PPI, reach=0.0)
                              if w["kind"] == "concrete" and w["lf"] * 12 < 5], [], t_in)

    def test_property_a_short_concrete_piece_thinner_than_any_concrete_wall_is_never_a_column(self):
        # Baily's sheets drew 1 x 1.5, 1 x 2.5 and 1.5 x 8 in pieces of stippled paint at wall ends: never a column
        n = 0
        for deg in ANGLES:
            for t_in in (1.0, 1.5, 2.5, 2.9):
                for L in (1.5, 8.0, 30.0):
                    with self.subTest(deg=deg, t=t_in, L=L):
                        for along, across in ((max(L, t_in), min(L, t_in)), (min(L, t_in), max(L, t_in))):
                            d = body(1000, 300, along, 0.0, across, deg, marks=20) + more_columns()
                            r = T.read(T.plan_walls(d))
                            cx, cy = at(1000, 300, deg, along / 2.0, across / 2.0)
                            self.assertEqual(columns_at(r, cx, cy, reach=0.0), [])
                            # the run itself, either way round, is never a column whatever its cut
                            tr = {"runs": [{"ang": deg % 180.0, "colour": GREY, "concrete": True, "n0": 0.0, "n1": across * PPI,
                                            "u0": 0.0, "u1": along * PPI, "area": along * across * PPI * PPI,
                                            "pieces": [{"u0": 0.0, "u1": along * PPI, "n0": 0.0, "n1": across * PPI, "l0": 0.0,
                                                        "l1": 0.0, "layers": [], "area": along * across * PPI * PPI}]}]}
                            cl = T.ink.classify(tr, {"chases": [], "samples": []}, PPI)
                            self.assertEqual(cl["columns"], [])
                        n += 1
        self.assertEqual(n, 48)

    def test_property_a_short_body_flush_with_both_faces_at_a_walls_end_continues_the_wall(self):
        # a square (or a short body either way round) filled on its own at a concrete wall's end, flush with both faces:
        # the wall runs on through it, whichever way its cut turned it
        n = 0
        for deg in ANGLES:
            for t_in in (6.0, 8.0, 12.0):
                for ext in (t_in, 0.6 * t_in, 1.5 * t_in):
                    for end in ("start", "end"):
                        with self.subTest(deg=deg, t=t_in, ext=ext, end=end):
                            wall = body(1000, 300, 120.0, 0.0, t_in, deg, marks=60)
                            u0 = -ext if end == "start" else 120.0
                            piece = concrete(band(*at(1000, 300, deg, u0, 0.0), ext * PPI, 0.0, t_in * PPI, deg), n=30)
                            r = T.read(T.plan_walls(wall + piece + more_columns()))
                            cx, cy = at(1000, 300, deg, u0 + ext / 2.0, t_in / 2.0)
                            self.assertEqual(columns_at(r, cx, cy, reach=0.0), [])
                            cw = [w for w in walls_at(r, *at(1000, 300, deg, 60.0, t_in / 2.0), reach=0.5) if w["kind"] == "concrete"]
                            self.assertEqual(len(cw), 1)
                            self.assertAlmostEqual(cw[0]["lf"] * 12.0, 120.0 + ext, delta=0.4)
                            n += 1
        self.assertEqual(n, 72)

    def test_a_big_unhatched_grey_block_beside_concrete_is_not_concrete(self):
        wall = body(1000, 300, 120.0, 0.0, 8.0, 0.0, marks=60)
        blk = [T.rect(GREY, 1000 - 60 * PPI, 300, 1000, 300 + 8 * PPI)]      # 60 in of grey with no marks at all: not the hatch
        r = T.read(T.plan_walls(wall + blk + more_columns()))
        cw = [w for w in walls_at(r, 1000 + 60 * PPI, 300 + 4 * PPI) if w["kind"] == "concrete"]
        self.assertAlmostEqual(cw[0]["lf"] * 12.0, 120.0, delta=0.4)

    def test_property_a_flush_leg_as_wide_as_the_wall_is_its_return_not_a_column(self):
        n = 0
        for deg in ANGLES:
            for t_in in (6.0, 8.0, 10.0):
                for leg in (4.0, 8.0, 20.0):
                    for end in ("start", "end"):
                        for side in (-1, 1):
                            for hatched in (True, False):
                                with self.subTest(deg=deg, t=t_in, leg=leg, end=end, side=side, hatched=hatched):
                                    L = 120.0
                                    wall = body(1000, 300, L, 0.0, t_in, deg, marks=60)
                                    u0 = 0.0 if end == "start" else L - t_in
                                    n0, n1 = (-leg, 0.0) if side < 0 else (t_in, t_in + leg)
                                    g = band(*at(1000, 300, deg, u0, 0.0), t_in * PPI, n0 * PPI, n1 * PPI, deg)
                                    if hatched:
                                        lg = concrete(g, n=40)
                                    else:
                                        lg = [T.poly(GREY, [tuple(p) for p in list(g.exterior.coords)[:-1]])]
                                    r = T.read(T.plan_walls(wall + lg + more_columns()))
                                    cx, cy = at(1000, 300, deg, u0 + t_in / 2.0, (n0 + n1) / 2.0)
                                    cs = columns_at(r, cx, cy, reach=0.0)
                                    cw = [w for w in walls_at(r, cx, cy, reach=0.5) if w["kind"] == "concrete"]
                                    if leg > t_in + 0.75:
                                        # it stands off farther than the wall is thick: it may be a column at the wall's end
                                        self.assertEqual(len(cs), 1)
                                        n += 1
                                        continue
                                    self.assertEqual(cs, [])
                                    legs = [w for w in cw if abs(w["lf"] * 12.0 - leg) <= 0.3]
                                    self.assertEqual(len(legs), 1, [(w["lf"] * 12, w["thick_in"]) for w in cw])
                                    self.assertAlmostEqual(legs[0]["thick_in"], t_in, delta=0.2)
                                    n += 1
        self.assertEqual(n, 288)

    def test_a_pier_wider_than_the_wall_or_off_the_end_stays_a_column(self):
        for deg in ANGLES:
            wall = body(1000, 300, 120.0, 0.0, 8.0, deg, marks=60)
            wide = body(*at(1000, 300, deg, 0.0, 0.0), 16.0, 8.0, 20.0, deg)          # 16 in along an 8 in wall: a pier
            mid = body(*at(1000, 300, deg, 50.0, 0.0), 8.0, 8.0, 20.0, deg)           # mid-wall: not at its end
            r = T.read(T.plan_walls(wall + wide + mid + more_columns()))
            self.assertEqual(len(columns_at(r, *at(1000, 300, deg, 8.0, 14.0), reach=0.0)), 1, deg)
            self.assertEqual(len(columns_at(r, *at(1000, 300, deg, 54.0, 14.0), reach=0.0)), 1, deg)


def column_with(board=None, walls=()):
    """A 12 x 24 in column at (1000, 300) along x, a wall of 6 in framing running into it from below at 4..10 in along it."""
    d = body(1000, 300, 24.0, 0.0, 12.0, 0.0)
    for (u0, u1, n0, n1) in walls:
        d += [T.rect(YELLOW, 1000 + u0 * PPI, 300 + n0 * PPI, 1000 + u1 * PPI, 300 + n1 * PPI)]
    if board:
        u0, u1, n0, n1 = board
        d += [T.rect(YELLOW, 1000 + u0 * PPI, 300 + n0 * PPI, 1000 + u1 * PPI, 300 + n1 * PPI)]
    return d + more_columns()


class BoardOnAColumnAndItsFaces(unittest.TestCase):
    def test_board_that_stays_on_the_column_is_its_wrap_and_board_that_runs_past_is_furring(self):
        # board is 1/2 in to 1-1/4 in (two layers of 5/8 in; ruling 2026-12-22)
        r = T.read(T.plan_walls(column_with(board=(0.0, 24.0, -1.25, 0.0))))
        self.assertEqual([w for w in r["walls"] if w["kind"] == "furring"], [])
        c = columns_at(r, 1012 * 1.0, 300 + 6 * PPI)[0]
        self.assertAlmostEqual(c["wrapped_in"], 24.0, delta=0.3)
        # a 1-1/2 in piece on the face is framing or fill, not board: not wrap, not wall, and it covers the face
        r = T.read(T.plan_walls(column_with(board=(0.0, 24.0, -1.5, 0.0))))
        self.assertEqual([w for w in r["walls"] if w["kind"] == "furring"], [])
        c = columns_at(r, 1012 * 1.0, 300 + 6 * PPI)[0]
        self.assertAlmostEqual(c["wrapped_in"], 0.0, delta=0.05)
        self.assertAlmostEqual(c["exposed_in"], 72.0 - 24.0, delta=0.3)
        self.assertEqual(c["face_framed"], 1)
        r = T.read(T.plan_walls(column_with(board=(0.0, 60.0, -1.5, 0.0))))
        fur = [w for w in r["walls"] if w["kind"] == "furring"]
        self.assertEqual(len(fur), 1)
        c = columns_at(r, 1012, 300 + 6 * PPI)[0]
        self.assertAlmostEqual(c["wrapped_in"], 0.0, delta=0.05)
        self.assertAlmostEqual(c["exposed_in"], 72.0 - 24.0, delta=0.3)

    def test_a_column_says_its_size_perimeter_and_the_faces_a_wall_leaves_showing(self):
        r = T.read(T.plan_walls(column_with(walls=[(4.0, 10.0, 12.0, 80.0)])))
        c = columns_at(r, 1012, 300 + 6 * PPI)[0]
        self.assertEqual(c["material"], "concrete")
        self.assertAlmostEqual(c["size_in"][0], 12.0, delta=0.05)
        self.assertAlmostEqual(c["size_in"][1], 24.0, delta=0.05)
        self.assertAlmostEqual(c["perimeter_in"], 72.0, delta=0.1)
        self.assertAlmostEqual(c["exposed_in"], 72.0 - 6.0, delta=0.3)       # the wall buries the 6 in it meets, no more
        self.assertAlmostEqual(c["wrapped_in"], 0.0, delta=0.05)

    def test_property_exposed_is_the_perimeter_less_what_each_wall_meets(self):
        n = 0
        for w_in in (3.5, 6.0, 10.0):
            for at_in in (0.0, 4.0, 24.0 - w_in):
                for side in ("low", "high"):
                    for two in (False, True):
                        with self.subTest(w=w_in, at=at_in, side=side, two=two):
                            n0, n1 = (12.0, 60.0) if side == "high" else (-48.0, 0.0)
                            walls = [(at_in, at_in + w_in, n0, n1)]
                            if two:
                                walls.append((24.0, 80.0, 3.0, 3.0 + w_in if w_in < 9 else 9.0))   # a wall running into the end face
                            r = T.read(T.plan_walls(column_with(walls=walls)))
                            c = columns_at(r, 1012, 300 + 6 * PPI)[0]
                            meets = w_in + ((min(w_in, 6.0) if w_in < 9 else 6.0) if two else 0.0)
                            self.assertAlmostEqual(c["perimeter_in"], 72.0, delta=0.1)
                            self.assertAlmostEqual(c["exposed_in"], 72.0 - meets, delta=0.3)
                            n += 1
        self.assertEqual(n, 36)


if __name__ == "__main__":
    unittest.main()
