"""EVERY PIECE ON A COLUMN'S FACE IS ACCOUNTED FOR (ruling 2026-12-22, corrected: NO SILENT UNDERCOUNT).
lib.plan_walls_ink.face_pieces_of / framed_face_outcome, lib.plan_takeoff_trades.column_lines. Synthetic drawings and rows.

  Every painted piece lying along a column's face ends as EXACTLY ONE of: board wrap (1/2 in to 1-1/4 in), a short piece
  (thinner than 1/2 in: out of the quantities, its length printed beside its count), part of a counted wall, furring, or
  refused. A piece thicker than 1-1/4 in covers the face (not exposed, not wrap) and is measured:
    a) it continues a counted wall's line (in line with it, its end within the wall-end reach): its length goes with that
       wall, once (the wall's row carries it as lf_on_column_faces; the wall's measured length is not touched);
    b) otherwise it is FURRING: a framing line "Furring on columns, type not shown" (N pieces, X LF) per floor and in the
       totals; board drawn on its room side is the sheetrock trade's (LF, and SF once a height is picked);
    c) a piece whose thickness or length cannot be measured is refused by name, in the totals' `missing`.
  The accounting: the lengths of the outcomes add up to the painted length, every piece in exactly one place.
Run alone: python -m pytest tests/test_column_face_pieces.py
"""
from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_walls_from_paint as T  # noqa: E402
from test_column_proof import (FACES, PAGE, boarded, build, col_row, faces, finish, s_col)  # noqa: E402
from test_walls_paint_columns import ANGLES, at, body, columns_at, framed  # noqa: E402
from test_walls_paint_concrete_layers import more_columns  # noqa: E402

from lib import plan_takeoff_trades as TT  # noqa: E402
from lib import plan_walls_ink as ink  # noqa: E402

PPI = T.PPI
FURRING = "Furring on columns, type not shown"


def face_len(size, f):
    a, L = size
    return L if f.startswith("side") else a


def the_column(r, x0, y0, size, deg):
    a, L = size
    cx, cy = at(x0, y0, deg, L / 2.0, a / 2.0)
    cs = columns_at(r, cx, cy, reach=0.0)
    assert len(cs) == 1, [(c["rect"], c["size_in"]) for c in r["columns"]]
    return cs[0]


class EveryPieceOnAColumnFaceIsAccounted(unittest.TestCase):
    def check(self, size, t, faces_, deg):
        x0, y0 = 1000.0, 300.0
        r = T.read(T.plan_walls(boarded(x0, y0, size, t, faces_, deg) + more_columns()))
        c = the_column(r, x0, y0, size, deg)
        drawn = sum(face_len(size, f) for f in faces_)
        want = ink.FACE_SHORT if t < ink.BOARD_MIN_IN else ink.FACE_FURRING if t > ink.BOARD_MAX_IN else ink.FACE_WRAP
        acc = c["face_account"]
        tol = 0.3 * max(1, len(faces_))
        # the painted length of the pieces on the faces, and the parts it ends as: the same total, every piece once
        self.assertAlmostEqual(acc["painted_in"], drawn, delta=tol)
        self.assertAlmostEqual(sum(acc["by"].values()), acc["painted_in"], delta=1e-6)
        self.assertEqual(set(acc["by"]) - set(ink.FACE_OUTCOMES), set())
        self.assertAlmostEqual(acc["by"].get(want, 0.0), drawn, delta=tol)
        self.assertEqual(acc["unaccounted"], 0)
        self.assertEqual(acc["pieces"], len(faces_))
        own = c["face_pieces"]
        self.assertEqual(sorted(p["outcome"] for p in own), [want] * len(faces_))
        self.assertAlmostEqual(sum(p["length_in"] for p in own), drawn, delta=tol)
        for p in own:
            self.assertAlmostEqual(p["thick_in"], t, delta=0.05)
            self.assertEqual(p["board_in"], 0.0)
        # furring is framing the takeoff states; it is never wall length
        near = [w for w in r["walls"] if w.get("lf_on_column_faces")]
        self.assertEqual(near, [])

    def test_property_every_piece_on_one_to_four_faces_ends_in_exactly_one_place(self):
        subsets = [(f,) for f in FACES] + [("side n0", "side n1"), ("end u0", "end u1"), ("side n0", "end u1"),
                                           ("side n0", "side n1", "end u0"), FACES]
        n = 0
        for size in ((12.0, 24.0), (12.0, 12.0), (16.0, 16.0)):
            for t in (0.25, 0.4, 0.5, 1.25, 1.5, 2.5, 3.0, 4.0):
                for fs in subsets:
                    with self.subTest(size=size, t=t, faces=fs):
                        self.check(size, t, fs, 0.0)
                        n += 1
        self.assertEqual(n, 3 * 8 * 9)

    def test_every_angle(self):
        for size in ((12.0, 24.0), (16.0, 16.0)):
            for deg in ANGLES:
                for t in (0.4, 0.75, 2.5):
                    with self.subTest(size=size, deg=deg, t=t):
                        self.check(size, t, FACES, deg)

    def test_board_on_the_room_side_of_furring_is_the_sheetrock_trades(self):
        # Baily p14 (1695, 699): about 21 in of studs on a column face with board on the room side
        for deg in ANGLES:
            with self.subTest(deg=deg):
                x0, y0, size = 1000.0, 300.0, (12.0, 24.0)
                d = body(x0, y0, 24.0, 0.0, 12.0, deg) + framed(x0, y0, 24.0, 12.0, 15.5, deg) + \
                    finish(x0, y0, 24.0, 15.5, 16.125, deg)
                r = T.read(T.plan_walls(d + more_columns()))
                c = the_column(r, x0, y0, size, deg)
                own = c["face_pieces"]
                self.assertEqual([p["outcome"] for p in own], [ink.FACE_FURRING], own)
                self.assertAlmostEqual(own[0]["length_in"], 24.0, delta=0.3)
                self.assertAlmostEqual(own[0]["board_in"], 24.0, delta=0.3)
                self.assertAlmostEqual(c["exposed_in"], 72.0 - 24.0, delta=0.3)
                self.assertEqual(c["wrapped_in"], 0.0)

    def test_a_piece_that_continues_a_walls_line_goes_with_that_wall_once(self):
        # Baily p16 (2346, 291): a 2-3/4 in partition stops at the column's corner and its line runs on along the column's
        # face as a thinner piece, flush with the partition's room face, to the exterior wall
        for deg in ANGLES:
            with self.subTest(deg=deg):
                x0, y0, size = 1000.0, 300.0, (12.0, 24.0)
                base = body(x0, y0, 24.0, 0.0, 12.0, deg) + framed(*at(x0, y0, deg, -96.0, 0.0), 96.0, 10.5, 14.5, deg)
                r0 = T.read(T.plan_walls(base + more_columns()))
                r = T.read(T.plan_walls(base + framed(x0, y0, 24.0, 12.0, 14.5, deg) + more_columns()))
                c = the_column(r, x0, y0, size, deg)
                own = c["face_pieces"]
                self.assertEqual([p["outcome"] for p in own], [ink.FACE_WALL], own)
                carried = [w for w in r["walls"] if w.get("lf_on_column_faces")]
                self.assertEqual(len(carried), 1, [(w["kind"], w["lf"]) for w in r["walls"]])
                self.assertAlmostEqual(carried[0]["lf_on_column_faces"], 2.0, delta=0.03)
                # the wall's own measured length does not change: the piece is carried beside it, counted once
                self.assertEqual(sorted(round(w["lf"], 2) for w in r["walls"]),
                                 sorted(round(w["lf"], 2) for w in r0["walls"]))
                self.assertEqual(c["face_account"]["by"].get(ink.FACE_FURRING, 0.0), 0.0)

    def test_a_piece_whose_end_meets_the_face_of_a_crossing_wall_is_furring_not_that_wall(self):
        # Baily p14 (1695, 699): the furring's end stops against a wall running square to it - not that wall's line
        x0, y0, size, deg = 1000.0, 300.0, (12.0, 24.0), 0.0
        d = body(x0, y0, 24.0, 0.0, 12.0, deg) + framed(x0, y0, 24.0, 12.0, 15.5, deg) + \
            framed(*at(x0, y0, deg, -8.0, -40.0), 96.0, 0.0, 8.0, deg + 90.0)
        r = T.read(T.plan_walls(d + more_columns()))
        c = the_column(r, x0, y0, size, deg)
        self.assertEqual([p["outcome"] for p in c["face_pieces"]], [ink.FACE_FURRING])
        self.assertEqual([w for w in r["walls"] if w.get("lf_on_column_faces")], [])


class APieceThatCannotBeMeasuredIsRefusedByName(unittest.TestCase):
    def run_of(self, u0, u1, n0, n1):
        return {"ang": 0.0, "concrete": False, "u0": u0, "u1": u1, "n0": n0, "n1": n1,
                "pieces": [{"u0": u0, "u1": u1, "n0": n0, "n1": n1, "l0": 0.0, "l1": 0.0, "layers": [], "area": 1.0}]}

    def test_no_thickness_or_no_length_is_refused_and_a_measured_one_is_furring(self):
        col = {"ang": 0.0, "u0": 0.0, "u1": 24 * PPI, "n0": 0.0, "n1": 12 * PPI, "concrete": True,
               "pieces": [{"u0": 0.0, "u1": 24 * PPI, "n0": 0.0, "n1": 12 * PPI, "l0": 0.0, "l1": 0.0, "layers": []}]}
        ok = ink.framed_face_outcome(self.run_of(0.0, 24 * PPI, 12 * PPI, 15 * PPI), col, [], PPI)
        self.assertEqual(ok["outcome"], ink.FACE_FURRING)
        for bad in (self.run_of(0.0, 24 * PPI, 12 * PPI, float("nan")), self.run_of(5.0, 5.0, 12 * PPI, 15 * PPI),
                    self.run_of(0.0, float("inf"), 12 * PPI, 15 * PPI)):
            with self.subTest(bad=bad["pieces"][0]):
                o = ink.framed_face_outcome(bad, col, [], PPI)
                self.assertEqual(o["outcome"], ink.FACE_REFUSED)
                self.assertIn("could not be measured", o["why"])


# ── the takeoff ───────────────────────────────────────────────────────────────

TYPICAL = {**PAGE, "page_id": "pg5", "page_number": 5, "sheet_number": "A-105",
           "sheet_title": "PROPOSED 5TH, 6TH, 7TH FLOOR PLAN"}


def piece(outcome, length_in, thick_in=2.5, board_in=0.0, at_=(1000.0, 500.0), why=""):
    return {"outcome": outcome, "length_in": length_in, "thick_in": thick_in, "board_in": board_in, "at": list(at_),
            "why": why}


def with_pieces(row, ps):
    row["payload"]["face_pieces"] = ps
    row["payload"]["face_framed"] = sum(1 for p in ps if p["outcome"] in (ink.FACE_FURRING, ink.FACE_WALL,
                                                                          ink.FACE_REFUSED))
    row["payload"]["face_strips"] = sum(1 for p in ps if p["outcome"] == ink.FACE_SHORT)
    return row


def lines_of(r, item=FURRING):
    return [l for l in r.lines if l.item == item]


def refused_of(r, item=FURRING):
    return [l for l in r.refused if l.item == item]


def total_of(r, trade, basis, item=FURRING):
    return [t for t in r.totals if t.trade == trade and t.item == item and t.basis == basis]


class FurringOnColumnsInTheTakeoff(unittest.TestCase):
    def test_furring_is_a_framing_line_per_floor_and_in_the_totals(self):
        rows = [with_pieces(col_row(1000, 500, exposed=48.0), [piece(ink.FACE_FURRING, 21.0, board_in=21.0),
                                                               piece(ink.FACE_FURRING, 7.88)]),
                with_pieces(col_row(1300, 500, cid=1), [piece(ink.FACE_WALL, 15.64, thick_in=1.38)])]
        r = build(wall_rows=rows, structure_rows=[s_col(1000, 500), s_col(1300, 500)])
        ls = {l.basis: l for l in lines_of(r)}
        self.assertEqual(ls["Count"].trade, TT.WALLS)
        self.assertEqual(ls["Count"].qty, 2.0)
        self.assertEqual(ls["Gross LF (framing)"].trade, TT.WALLS)
        self.assertAlmostEqual(ls["Gross LF (framing)"].qty, round((21.0 + 7.88) / 12, 2))
        self.assertIn("2 pieces", ls["Gross LF (framing)"].detail)
        self.assertEqual(ls["Board on the room side (LF)"].trade, TT.SHEETROCK)
        self.assertAlmostEqual(ls["Board on the room side (LF)"].qty, 1.75)
        # no height picked: the board's square feet are refused and say why
        sf = [l for l in refused_of(r) if l.basis == "Board SF (room side x height)"]
        self.assertEqual(len(sf), 1)
        # the piece that continues a wall is that wall's, not furring
        self.assertNotIn(15.64, [l.qty for l in lines_of(r)])
        t = total_of(r, TT.WALLS, "Gross LF (framing)")
        self.assertEqual(len(t), 1)
        self.assertAlmostEqual(t[0].qty, round((21.0 + 7.88) / 12, 2))
        self.assertEqual(t[0].missing, "")

    def test_board_square_feet_once_a_height_is_picked(self):
        import test_deck_height as DH
        # a person's pick as the drawings' slab options store it: the slab; the height is worked out from it
        types = DH.dh.full_height_types(DH.LEGEND)
        qs = list(DH._qs().values())
        q2 = DH._qs()["2nd floor"]
        a = DH.dh.make_answer("p", "c", q2, "o1", user_id="u", name="Ann", role="pm",
                              now=DH.datetime(2026, 12, 18, tzinfo=DH.timezone.utc))
        answers = {a["_id"]: a}
        rows = [with_pieces(col_row(1000, 500), [piece(ink.FACE_FURRING, 24.0, board_in=24.0)])]
        r = build(wall_rows=rows, structure_rows=[s_col(1000, 500)],
                  deck_height={"questions": qs, "answers": answers, "types": types})
        sf = [l for l in lines_of(r) if l.basis == "Board SF (room side x height)"]
        self.assertEqual([l.qty for l in sf], [round(2.0 * (9 + 8 / 12), 2)])

    def test_a_typical_floor_counts_once_per_floor_it_names(self):
        rows = [with_pieces(col_row(1000, 500, page=TYPICAL), [piece(ink.FACE_FURRING, 24.0)])]
        rows[0]["payload"]["typical_levels"] = ["5TH", "6TH", "7TH"]          # (plan_glyph_pass.mark_typical)
        r = build(wall_rows=rows, structure_rows=[s_col(1000, 500, page=TYPICAL)])
        self.assertEqual([l.qty for l in lines_of(r) if l.basis == "Gross LF (framing)"], [2.0])
        self.assertEqual(total_of(r, TT.WALLS, "Gross LF (framing)")[0].qty, 6.0)
        self.assertEqual(total_of(r, TT.WALLS, "Count")[0].qty, 3.0)

    def test_furring_is_counted_on_a_floor_whose_columns_are_refused(self):
        # the furring is the architect's framing, measured from the paint: a floor the structural plan does not corroborate
        # refuses its COLUMNS, never the framing beside them
        rows = [with_pieces(col_row(1000, 500), [piece(ink.FACE_FURRING, 24.0)])]
        r = TT.build(wall_rows=rows, structure_rows=[s_col(1000, 500)])        # no track row: the floor is refused
        self.assertEqual([l.qty for l in lines_of(r) if l.basis == "Gross LF (framing)"], [2.0])

    def test_a_piece_that_cannot_be_measured_is_refused_by_name_and_said_in_the_totals(self):
        rows = [with_pieces(col_row(1000, 500), [piece(ink.FACE_FURRING, 24.0),
                                                 piece(ink.FACE_REFUSED, 0.0, thick_in=0.0, at_=(1011.0, 507.0),
                                                       why="its thickness could not be measured")])]
        r = build(wall_rows=rows, structure_rows=[s_col(1000, 500)])
        rf = [l for l in refused_of(r) if l.basis == "Gross LF (framing)"]
        self.assertEqual(len(rf), 1)
        self.assertIn("(1011, 507)", rf[0].detail)
        self.assertIn("its thickness could not be measured", rf[0].reason)
        t = total_of(r, TT.WALLS, "Gross LF (framing)")
        self.assertAlmostEqual(t[0].qty, 2.0)
        self.assertIn("1 piece on a column face", t[0].missing)

    def test_a_row_read_before_pieces_were_measured_refuses_its_framed_pieces(self):
        row = col_row(1000, 500)
        row["payload"]["face_framed"] = 2                      # an older reading: a count, no measured pieces
        r = build(wall_rows=[row], structure_rows=[s_col(1000, 500)])
        rf = [l for l in refused_of(r) if l.basis == "Gross LF (framing)"]
        self.assertEqual(len(rf), 1)
        self.assertIn("2 framed pieces", rf[0].detail)
        self.assertEqual(lines_of(r), [])

    def test_short_pieces_print_their_length_beside_their_count(self):
        rows = [with_pieces(col_row(1000, 500, exposed=72.0), [piece(ink.FACE_SHORT, 3.5, thick_in=0.4),
                                                               piece(ink.FACE_SHORT, 4.0, thick_in=0.3)])]
        r = build(wall_rows=rows, structure_rows=[s_col(1000, 500)])
        f = faces(r, TT.VERIFIED)
        self.assertIn("2 short pieces (7.5 in in all) on faces not read as board", f[0].note)
        self.assertEqual(lines_of(r), [])


class AWallCarriesThePiecesThatContinueItsLine(unittest.TestCase):
    def test_a_walls_carried_length_is_in_its_type_figure(self):
        from test_takeoff_trade_sheets import wall as wall_row_tt  # noqa
        a = wall_row_tt("w1", "P1A", 10.0)
        b = wall_row_tt("w1", "P1A", 10.0)
        b["payload"]["lf_on_column_faces"] = 1.3
        r0 = TT.build(wall_rows=[a])
        r1 = TT.build(wall_rows=[b])
        for basis in ("Gross", "Net"):
            g0 = [l for l in r0.lines if l.basis.startswith(basis) and l.item == "Wall type P1A"]
            g1 = [l for l in r1.lines if l.basis.startswith(basis) and l.item == "Wall type P1A"]
            self.assertEqual((len(g0), len(g1)), (1, 1))
            self.assertAlmostEqual(g1[0].qty - g0[0].qty, 1.3, delta=0.01)
            self.assertIn("1.3 LF of it continues along column faces", g1[0].note)


if __name__ == "__main__":
    unittest.main()
