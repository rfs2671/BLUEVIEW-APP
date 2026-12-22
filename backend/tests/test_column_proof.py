"""A COLUMN IS ON THE COUNT ONLY WHEN IT IS PROVEN (ruling 2026-12-22; lib.plan_column_proof, plan_walls_ink.stands,
plan_takeoff_trades.column_lines). Synthetic drawings and rows only.

  A  a painted concrete body is a column only if it stands free, or stands out past the faces of every wall it touches,
     AND (i) it registers to a column of the structural plan of the same floor (each outline holds the other's centre, grown
     by the registration's residual), or (ii) its size is printed on the drawing as a column size. Anything else is a
     "concrete piece, check on site" and never on the count.
  B  the census, per floor: the columns on the count against the structural plan's columns inside the drawing. Different,
     or no structural plan: "N columns read, the structural plan shows M, check", not confirmed.
  A column filled as two bodies is one column.
Run alone: python -m pytest tests/test_column_proof.py
"""
from __future__ import annotations

import itertools
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_walls_from_paint as T  # noqa: E402
from test_walls_paint_columns import ANGLES, at, body, columns_at, framed  # noqa: E402
from test_walls_paint_concrete_layers import more_columns  # noqa: E402

from lib import plan_takeoff_trades as TT  # noqa: E402
from lib import plan_walls as W  # noqa: E402
from lib import plan_walls_ink as ink  # noqa: E402

PPI = T.PPI
SCALE = '3/16" = 1\'-0"'
PAGE = {"page_id": "pg2", "file_id": "f1", "file_name": "AR.pdf", "page_number": 2, "sheet_number": "A-102",
        "sheet_title": "SECOND FLOOR PLAN"}
BOX = [400.0, 0.0, 1600.0, 1000.0]
PIECE = "concrete piece, check on site"


# ── where a body stands (the drawing) ───────────────────────────────────────

def finish(x0, y0, L_in, n0_in, n1_in, deg):
    from test_walls_paint_concrete_layers import band
    g = band(x0, y0, L_in * PPI, n0_in * PPI, n1_in * PPI, deg)
    return [T.poly(T.BAND, [tuple(p) for p in list(g.exterior.coords)[:-1]])]


def stands_at(r, x, y):
    cs = columns_at(r, x, y, reach=0.0)
    return [c.get("stands") for c in cs]


class WhereABodyStands(unittest.TestCase):
    def test_a_free_standing_column_stands_free(self):
        r = T.read(T.plan_walls(body(1000, 300, 24.0, 0.0, 12.0, 0.0) + more_columns()))
        self.assertEqual(stands_at(r, 1000 + 12 * PPI, 300 + 6 * PPI), [ink.STANDS_FREE])

    def test_a_column_a_wall_runs_into_or_lies_along_on_its_long_face_stands_out(self):
        into = body(1000, 300, 24.0, 0.0, 12.0, 0.0) + framed(1000 + 9 * PPI, 300 + 12 * PPI, 60.0, -3.0, 3.0, 90.0)
        r = T.read(T.plan_walls(into + more_columns()))
        self.assertEqual(stands_at(r, 1000 + 12 * PPI, 300 + 6 * PPI), [ink.STANDS_OUT])
        along = body(1000, 300, 24.0, 0.0, 12.0, 0.0) + body(1000 - 30 * PPI, 300 + 12 * PPI, 84.0, 0.0, 8.0, 0.0)
        r = T.read(T.plan_walls(along + more_columns()))
        self.assertEqual(stands_at(r, 1000 + 12 * PPI, 300 + 6 * PPI), [ink.STANDS_OUT])

    def test_an_offcut_within_a_walls_thickness_at_its_end_is_in_the_wall_not_a_column(self):
        # an 8.5 in concrete wall, and a 7 in x 20 in concrete piece at its end lying inside the wall's two faces (0.75 in in
        # from each: not flush, so not a continuation; on 9f35a373 it is a 7 x 20 column)
        d = body(1000, 300, 60.0, 0.0, 8.5, 0.0) + body(1000 + 60 * PPI, 300, 20.0, 0.75, 7.75, 0.0)
        r = T.read(T.plan_walls(d + more_columns()))
        self.assertEqual(stands_at(r, 1000 + 70 * PPI, 300 + 4.25 * PPI), [ink.STANDS_IN_WALL])

    def test_property_where_a_body_stands_over_its_size_angle_and_what_touches_it(self):
        n = 0
        for (t, L) in ((12.0, 24.0), (10.0, 26.0), (12.0, 12.0), (8.0, 20.0)):
            for deg in ANGLES:
                for how in ("free", "wall into it", "wall along it", "within the wall", "in the line of a thinner wall"):
                    with self.subTest(t=t, L=L, deg=deg, how=how):
                        x0, y0 = 1000.0, 300.0
                        d = body(x0, y0, L, 0.0, t, deg)
                        want = ink.STANDS_FREE
                        if how == "wall into it":
                            # a 6 in framed wall running into the long face, end on, from the n = t side
                            d += framed(*at(x0, y0, deg, L / 2.0, t), 60.0, -3.0, 3.0, deg + 90.0)
                            want = ink.STANDS_OUT
                        elif how == "wall along it":
                            d += body(*at(x0, y0, deg, -30.0, t), L + 60.0, 0.0, 8.0, deg)
                            want = ink.STANDS_OUT
                        elif how == "within the wall":
                            d = body(*at(x0, y0, deg, -60.0, -0.75), 60.0, 0.0, t + 1.5, deg) + d
                            want = ink.STANDS_IN_WALL
                        else:
                            # a stud wall 2 in thinner than the body, centred on it, running into its end face, sheathed with
                            # board to 2 in thicker than the body: the column stands out of the wall's body (Baily p17)
                            d += framed(*at(x0, y0, deg, -60.0, 1.0), 60.0, 0.0, t - 2.0, deg)
                            d += finish(*at(x0, y0, deg, -60.0, -1.0), 60.0, 0.0, 2.0, deg)
                            d += finish(*at(x0, y0, deg, -60.0, t - 1.0), 60.0, 0.0, 2.0, deg)
                            want = ink.STANDS_OUT
                        r = T.read(T.plan_walls(d + more_columns()))
                        cx, cy = at(x0, y0, deg, L / 2.0, t / 2.0)
                        self.assertEqual(stands_at(r, cx, cy), [want], [(c["rect"], c.get("stands")) for c in r["columns"]
                                                                       if c["rect"][0] < 1200])
                        n += 1
        self.assertEqual(n, 80)


class AColumnFilledAsTwoBodiesIsOneColumn(unittest.TestCase):
    def test_a_column_filled_as_two_bodies_end_to_end_is_one_column_at_every_angle(self):
        # Baily p16 (1123, 294): a 12 x 24 column filled as a 12 x 14.5 and a 9.5 x 10 below it
        for deg in ANGLES:
            with self.subTest(deg=deg):
                d = body(1000, 300, 14.5, 0.0, 12.0, deg) + body(*at(1000, 300, deg, 14.5, 1.25), 10.0, 0.0, 9.5, deg)
                r = T.read(T.plan_walls(d + more_columns()))
                cs = [c for c in r["columns"] if c["rect"][0] < 1200]
                self.assertEqual(len(cs), 1, [(c["rect"], c["size_in"]) for c in cs])
                self.assertAlmostEqual(cs[0]["size_in"][0], 12.0, delta=0.1)
                self.assertAlmostEqual(cs[0]["size_in"][1], 24.5, delta=0.1)

    def test_a_fill_inside_a_columns_corner_is_that_columns_paint(self):
        # Baily p16-18 (1428, 773): a 3.8 x 7.4 fill over the corner of a 12 x 24 column
        d = body(1000, 300, 24.0, 0.0, 12.0, 0.0) + body(1000, 300, 7.4, 0.0, 3.8, 0.0, marks=0)
        r = T.read(T.plan_walls(d + more_columns()))
        cs = [c for c in r["columns"] if c["rect"][0] < 1200]
        self.assertEqual([c["size_in"] for c in cs], [[12.0, 24.0]])

    def test_two_bodies_that_leave_much_of_their_rectangle_empty_stay_two(self):
        # Baily p14 (2329, 977): an 8 x 26 and a 6.2 x 8 on its end face, an L: 70 % of the rectangle
        d = body(1000, 300, 26.0, 0.0, 8.0, 0.0) + body(1000, 300 - 6.2 * PPI, 8.0, 0.0, 6.2, 0.0)
        r = T.read(T.plan_walls(d + more_columns()))
        cs = [c for c in r["columns"] if c["rect"][0] < 1200]
        self.assertEqual(len(cs), 2, [(c["rect"], c["size_in"]) for c in cs])


# ── a column size printed on the drawing ────────────────────────────────────

def words(*lines):
    out = []
    for k, ln in enumerate(lines):
        x = 100.0
        for w in ln.split(" "):
            out.append((w, x, 100.0 + 20 * k, x + 5.0 * len(w), 108.0 + 20 * k, "ltr"))
            x += 5.0 * len(w) + 4.0
    return out


class AColumnSizePrintedOnTheDrawing(unittest.TestCase):
    def test_a_size_beside_a_column_word_is_a_column_size_and_a_door_size_never_is(self):
        got = ink.printed_column_sizes(words('12" x 24" CONC. COLUMN', 'COLUMN SIZE: 1\'-0" X 2\'-6"', '36" x 84"',
                                             'DOOR 12"x24" COL', '14" X 14" COLS. TYP.'))
        self.assertEqual([g["size_in"] for g in got], [[12.0, 24.0], [12.0, 30.0], [14.0, 14.0]])

    def test_property_a_printed_size_proves_only_the_size_it_prints(self):
        printed = ink.printed_column_sizes(words('12" x 24" CONCRETE COLUMN'))
        for a, b in itertools.product((11.0, 11.5, 12.0, 12.5, 13.0), (23.0, 23.5, 24.0, 24.5, 25.0)):
            with self.subTest(a=a, b=b):
                hit = ink.printed_size_of([a, b], printed)
                self.assertEqual(hit is not None, abs(a - 12.0) <= 0.75 and abs(b - 24.0) <= 0.75)
                self.assertEqual(ink.printed_size_of([b, a], printed) is not None, hit is not None)


# ── the takeoff: on the count only when proven; the census ─────────────────

def quad_at(cx, cy, size, deg=0.0):
    a, b = size[1] * PPI / 2.0, size[0] * PPI / 2.0
    co, si = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return [[round(cx + u * co - v * si, 2), round(cy + u * si + v * co, 2)] for u, v in ((-a, -b), (a, -b), (a, b), (-a, b))]


def col_row(cx, cy, size=(12.0, 24.0), stands="free", printed=None, cid=0, page=PAGE, box=BOX):
    per = 2 * (size[0] + size[1])
    q = quad_at(cx, cy, size)
    return {**page, "_id": f"c{cid}", "record_type": "wall", "status": W.MEASURED, "ordinal": cid,
            "payload": {"kind": W.COLUMN, "track": "filed", "drawing_track": "filed", "material": "concrete",
                        "size_in": sorted(size), "perimeter_in": per, "exposed_in": per, "wrapped_in": 0.0, "faces": [],
                        "rect": [min(p[0] for p in q), min(p[1] for p in q), max(p[0] for p in q), max(p[1] for p in q)],
                        "quad": q, "viewport": "PLAN", "scale_text": SCALE, "viewport_box": box,
                        "stands": stands, "stands_why": "", "printed_size": printed, "unlayered_version": 6}}


def s_col(cx, cy, size=(12.0, 24.0), max_in=1.0, usable=True, drawn_as="at_level", page=PAGE, sheet="S-201"):
    reg = {"usable": usable, "anchors": 3000, "best_peak_anchors": 3000, "margin": 5.0, "anchor_fraction": 0.9}
    if max_in is not None:
        reg["max_in"] = max_in
    return {"record_type": "structure", "element": "column", "placement": "placed", "polygon_a": quad_at(cx, cy, size),
            "a_sheet": {k: page[k] for k in ("page_id", "file_id", "file_name", "page_number", "sheet_number")},
            "s_sheet": {"sheet_number": sheet, "page_number": 5}, "label": f"{sheet} column", "level": "FLOOR_2",
            "attrs": {"material": "concrete", "drawn_as": drawn_as}, "registration": reg, "track": "filed"}


def count_lines(r):
    return [l for l in r.lines if l.trade == TT.CONCRETE and l.basis == "Count"]


def pieces(r):
    return [l for l in r.refused if l.item.startswith("Concrete piece")]


def checks(r):
    return [l for l in r.refused if l.trade == TT.CONCRETE and l.basis == "Count" and not l.item.startswith("Concrete piece")]


class OnTheCountOnlyWhenProven(unittest.TestCase):
    def test_a_free_standing_column_registered_to_the_structural_plan_is_counted_and_confirmed(self):
        r = TT.build(wall_rows=[col_row(1000, 500)], structure_rows=[s_col(1000.6, 500.4)])
        n = count_lines(r)
        self.assertEqual([(l.qty, l.status) for l in n], [(1.0, TT.VERIFIED)])
        self.assertIn("registered to a column of S-201", n[0].evidence)
        self.assertIn("the structural plan (S-201) shows 1", n[0].evidence)
        self.assertEqual(pieces(r), [])

    def test_a_wall_corner_offcut_with_no_structural_column_at_its_place_is_a_concrete_piece(self):
        # Baily p14's east corner: an 8 x 26 at the top of an 8 in concrete wall, standing out of it; the structural plan
        # draws its columns elsewhere
        rows = [col_row(1000, 500), col_row(1200, 700, size=(8.0, 26.0), stands=ink.STANDS_OUT, cid=1)]
        r = TT.build(wall_rows=rows, structure_rows=[s_col(1000, 500)])
        self.assertEqual([(l.item, l.qty, l.status) for l in count_lines(r)], [('Columns 12" x 24" concrete', 1.0, TT.VERIFIED)])
        p = pieces(r)
        self.assertEqual(len(p), 1)
        self.assertEqual(p[0].item, 'Concrete piece 8" x 26"')
        self.assertTrue(p[0].reason.startswith(PIECE) and "no column of the structural plan" in p[0].reason, p[0].reason)

    def test_a_body_within_a_walls_thickness_is_never_counted_even_where_the_structural_plan_draws_a_column(self):
        r = TT.build(wall_rows=[col_row(1000, 500, size=(7.0, 20.0), stands=ink.STANDS_IN_WALL)],
                     structure_rows=[s_col(1000, 500, size=(7.0, 20.0))])
        self.assertEqual(count_lines(r), [])
        self.assertEqual(len(pieces(r)), 1)
        self.assertIn("within the thickness of a wall", pieces(r)[0].reason)
        self.assertEqual([l.reason for l in checks(r)], ["0 columns read, the structural plan shows 1, check"])

    def test_a_return_leg_read_from_the_paint_is_a_piece_and_the_floor_says_check(self):
        # an 8 in concrete wall turning a 26 in leg at its end (deeper than the wall is thick: on 9f35a373 a column)
        d = body(1000, 300, 60.0, 0.0, 8.0, 0.0) + body(1000 + 68 * PPI, 300, 26.0, 0.0, 8.0, 90.0)
        read = T.read(T.plan_walls(d + more_columns()))
        result = {"walls": [], "columns": read["columns"], "viewports": [{"title": "PLAN", "scale": SCALE, "bbox": BOX}]}
        rows = [r for r in W.wall_rows(result, PAGE, track="filed") if r["payload"]["kind"] == W.COLUMN]
        leg = [r for r in rows if r["payload"]["rect"][0] < 1200]
        self.assertEqual(len(leg), 1)
        s_elsewhere = [s_col(1300 + 40 * k + 6.75, 813.5) for k in range(1, 6)] + [s_col(700, 700)]
        r = TT.build(wall_rows=rows, structure_rows=s_elsewhere)
        self.assertEqual([p.item for p in pieces(r)], ['Concrete piece 8" x 26"'])
        self.assertTrue(all(l.status != TT.VERIFIED for l in r.lines if l.trade == TT.CONCRETE and l.basis == "Count"))
        self.assertEqual({l.reason for l in r.refused if l.item.startswith("Columns")},
                         {"5 columns read, the structural plan shows 6, check"})

    def test_a_registration_miss_is_a_piece_and_the_floor_says_check(self):
        # the structural column stands 30 in away: beyond the residual, so the body is not proven
        r = TT.build(wall_rows=[col_row(1000, 500)], structure_rows=[s_col(1000 + 30 * PPI, 500)])
        self.assertEqual(count_lines(r), [])
        self.assertEqual(len(pieces(r)), 1)
        self.assertEqual([l.reason for l in checks(r)], ["0 columns read, the structural plan shows 1, check"])

    def test_a_printed_column_size_proves_the_column_but_with_no_structural_plan_the_count_is_not_confirmed(self):
        pr = {"text": '12" X 24" CONC. COLUMN', "size_in": [12.0, 24.0]}
        r = TT.build(wall_rows=[col_row(1000, 500, printed=pr), col_row(1100, 500, cid=1, printed=pr)])
        self.assertEqual(count_lines(r), [])
        self.assertEqual(pieces(r), [])
        c = [l for l in r.refused if l.item == 'Columns 12" x 24" concrete' and l.basis == "Count"]
        self.assertEqual(len(c), 1)
        self.assertIn("2 columns read; no structural plan is registered to this floor", c[0].reason)

    def test_a_registered_column_the_structural_plan_draws_another_size_keeps_its_count_and_refuses_its_lengths(self):
        r = TT.build(wall_rows=[col_row(1000, 500)], structure_rows=[s_col(1000, 500 + 2.0, size=(16.0, 24.0))])
        self.assertEqual([(l.qty, l.status) for l in count_lines(r)], [(1.0, TT.VERIFIED)])
        lf = [l for l in r.refused if l.basis == "Around (LF, formwork length)"]
        self.assertEqual(len(lf), 1)
        self.assertIn('the structural plan draws 1 of these columns 16" x 24"', lf[0].reason)
        self.assertFalse([l for l in r.lines if l.basis != "Count" and l.trade == TT.CONCRETE])

    def test_a_registration_with_no_residual_or_not_confident_proves_nothing(self):
        for s in (s_col(1000, 500, max_in=None), s_col(1000, 500, usable=False)):
            r = TT.build(wall_rows=[col_row(1000, 500)], structure_rows=[s])
            self.assertEqual(count_lines(r), [])
            self.assertEqual(len(pieces(r)), 1)
            self.assertIn("registration", pieces(r)[0].reason)

    def test_property_on_the_count_exactly_when_proven_and_confirmed_exactly_when_the_census_agrees(self):
        tol_pt = 1.0 * 1.5 + (1.02 + 0.24) / 2.0
        n = 0
        stands = (ink.STANDS_FREE, ink.STANDS_OUT, ink.STANDS_IN_WALL, None)
        offsets = ("no structural plan", 0.0, 0.8 * tol_pt, 1.2 * (24 * PPI / 2.0 + tol_pt))
        regs = ("confident", "no residual", "not confident")
        printed = (None, {"text": '12" x 24" COLUMN', "size_in": [12.0, 24.0]})
        extra_s = (False, True)
        for st, off, rg, pr, ex in itertools.product(stands, offsets, regs, printed, extra_s):
            if off == "no structural plan" and (rg != "confident" or ex):
                continue
            with self.subTest(stands=st, off=off, reg=rg, printed=bool(pr), extra=ex):
                row = col_row(1000, 500, stands=st, printed=pr)
                S = []
                if off != "no structural plan":
                    S.append(s_col(1000 + off, 500, max_in=None if rg == "no residual" else 1.0, usable=rg != "not confident"))
                    if ex:
                        S.append(s_col(700, 300, max_in=None if rg == "no residual" else 1.0, usable=rg != "not confident"))
                r = TT.build(wall_rows=[row], structure_rows=S)
                registered = (off != "no structural plan" and rg == "confident" and off <= tol_pt)
                proven = st in (ink.STANDS_FREE, ink.STANDS_OUT) and (registered or pr is not None)
                confirmed = proven and off != "no structural plan" and registered and not ex
                n_on = 1 if proven else 0
                cl = count_lines(r)
                self.assertEqual([l.qty for l in cl], [1.0] if confirmed else [])
                self.assertEqual(len(pieces(r)), 0 if proven else 1)
                if not proven:
                    self.assertTrue(pieces(r)[0].reason.startswith(PIECE))
                if proven and not confirmed:
                    c = [l for l in r.refused if l.item == 'Columns 12" x 24" concrete' and l.basis == "Count"]
                    self.assertEqual(len(c), 1)
                    self.assertTrue(c[0].reason.endswith("check"), c[0].reason)
                if off != "no structural plan" and not confirmed:
                    M = 1 + (1 if ex else 0)
                    reasons = {l.reason for l in r.refused if l.trade == TT.CONCRETE and l.basis == "Count"
                               and not l.item.startswith("Concrete piece")}
                    read = f"{n_on} column{'s' if n_on != 1 else ''} read"
                    if rg == "not confident":
                        want = f"{read}; the structural plan's registration on this floor is not confident"
                    elif n_on != M:
                        want = f"{read}, the structural plan shows {M}, check"
                    else:
                        want = f"{read}, the structural plan shows {M}, but"
                    self.assertTrue(any(x.startswith(want) for x in reasons), (want, reasons))
                n += 1
        self.assertEqual(n, 4 * (1 + 3 * 3 * 2) * 2)


if __name__ == "__main__":
    unittest.main()
