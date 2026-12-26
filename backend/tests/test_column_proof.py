"""THE STRUCTURAL PLAN DECIDES THE COLUMNS; THE ARCHITECT'S DRAWING CORROBORATES THEM (rulings 2026-12-22;
lib.plan_column_proof, plan_walls_ink.stands, plan_takeoff_trades.column_lines). Synthetic drawings and rows only.

  The count and size per floor are the registered structural plan's columns inside the architect's drawing: each one
  column at its own size, formwork = its perimeter x the height. The floor is confirmed when every structural column is
  matched to a body the architect draws (the size may differ) or named as a contradiction ("S-201 draws a 12 x 30 column
  here; the architect draws 12 x 24 turned 90°. Engineer to confirm."). A free-standing body the structural plan does not
  show is a contradiction too; two of them, a structural plan with no column where the architect draws bodies, or two
  structural columns the architect draws nothing at, refuse the floor. Faces and wrap are the architect's geometry: matched
  columns only, "for N of M columns". A match is tight: each outline holds the other's centre AND the centres lie within the
  larger of the residual plus half the structural pen and a quarter of the column's short side.
  Where a body stands against the walls, and a column filled as two bodies is one column.
Run alone: python -m pytest tests/test_column_proof.py
"""
from __future__ import annotations

import io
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

from lib import plan_column_proof  # noqa: E402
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


def board(x0, y0, L_pt, n0_pt, n1_pt, deg):
    """Sheetrock board (the framed colour) as a strip: from (x0, y0) along `deg` for L_pt, across n0..n1 (points)."""
    from test_walls_paint_concrete_layers import band
    g = band(x0, y0, L_pt, n0_pt, n1_pt, deg)
    return [T.poly(T.YELLOW, [tuple(p) for p in list(g.exterior.coords)[:-1]])]


FACES = ("side n0", "side n1", "end u0", "end u1")


def boarded(x0, y0, size, t, faces, deg):
    """A column `size` = (a across, L along `deg`) with board `t` in thick on each of `faces`."""
    a, L = size
    d = body(x0, y0, L, 0.0, a, deg)
    for f in faces:
        if f == "side n0":
            d += board(x0, y0, L * PPI, -t * PPI, 0.0, deg)
        elif f == "side n1":
            d += board(x0, y0, L * PPI, a * PPI, (a + t) * PPI, deg)
        elif f == "end u0":
            d += board(x0, y0, a * PPI, 0.0, t * PPI, deg + 90.0)
        else:
            d += board(*at(x0, y0, deg, L, 0.0), a * PPI, -t * PPI, 0.0, deg + 90.0)
    return d


class BoardOnAnyFaceOfAColumnIsItsWrap(unittest.TestCase):
    """Board the drawing lays on ANY face of a concrete column, at whatever angle that face runs, is the column's wrap -
    never two framed partitions on its ends (which halved its exposed faces and made it stand out of 'walls')."""

    def check(self, size, t, faces, deg):
        a, L = size
        x0, y0 = 1000.0, 300.0
        r = T.read(T.plan_walls(boarded(x0, y0, size, t, faces, deg) + more_columns()))
        cx, cy = at(x0, y0, deg, L / 2.0, a / 2.0)
        cs = columns_at(r, cx, cy, reach=0.0)
        self.assertEqual(len(cs), 1, [(c["rect"], c["size_in"]) for c in r["columns"]])
        c = cs[0]
        per = 2 * (a + L)
        thin, framed = t < ink.BOARD_MIN_IN, t > ink.BOARD_MAX_IN
        board = not thin and not framed
        on = sum(L if f.startswith("side") else a for f in faces)
        self.assertAlmostEqual(c["perimeter_in"], per, delta=0.3)
        # framing or fill on a face (thicker than two layers of 5/8 in board) covers it: that length is not exposed
        self.assertAlmostEqual(c["exposed_in"], per - on if framed else per, delta=0.3 * max(1, len(faces)))
        self.assertAlmostEqual(c["wrapped_in"], on if board else 0.0, delta=0.3 * max(1, len(faces)))
        # a strip thinner than any board (a window or railing frame's edge) is neither wrap nor wall: it is counted on the
        # column as a short piece on a face not read as board
        self.assertEqual(c.get("face_strips", 0), len(faces) if thin else 0)
        self.assertEqual(c.get("face_framed", 0), len(faces) if framed else 0)
        self.assertEqual(c.get("stands"), ink.STANDS_FREE)
        near = [w for w in r["walls"] if Polygon_near(w, cx, cy, (L / 2 + 4) * PPI)]
        self.assertEqual(near, [], [(w["kind"], w["thick_in"], round(w["lf"] * 12, 1)) for w in near])

    def test_property_board_on_one_to_four_faces_of_any_size_and_thickness_is_the_wrap(self):
        subsets = [(f,) for f in FACES] + [("side n0", "side n1"), ("end u0", "end u1"), ("side n0", "end u1"),
                                           ("side n0", "side n1", "end u0"), FACES]
        n = 0
        for size in ((12.0, 24.0), (12.0, 12.0), (16.0, 16.0)):
            for t in (0.25, 0.4, 0.5, 0.625, 0.75, 1.0, 1.25, 1.5, 2.5, 3.0):
                for faces in subsets:
                    with self.subTest(size=size, t=t, faces=faces):
                        self.check(size, t, faces, 0.0)
                        n += 1
        self.assertEqual(n, 3 * 10 * 9)

    def test_board_all_round_at_every_angle(self):
        for size in ((12.0, 24.0), (16.0, 16.0)):
            for deg in ANGLES:
                for t in (0.75, 2.5):
                    with self.subTest(size=size, deg=deg, t=t):
                        self.check(size, t, FACES, deg)


def Polygon_near(w, cx, cy, reach):
    from shapely.geometry import Point, box
    return any(box(*p[:4]).distance(Point(cx, cy)) <= reach for p in w["pieces"]) if not w.get("quads") else \
        any(__import__("shapely.geometry", fromlist=["Polygon"]).Polygon(q).distance(Point(cx, cy)) <= reach for q in w["quads"])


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


# ── the takeoff: the structural plan decides the count; the architect corroborates it ──

def quad_at(cx, cy, size, deg=0.0):
    a, b = size[1] * PPI / 2.0, size[0] * PPI / 2.0
    co, si = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return [[round(cx + u * co - v * si, 2), round(cy + u * si + v * co, 2)] for u, v in ((-a, -b), (a, -b), (a, b), (-a, b))]


def col_row(cx, cy, size=(12.0, 24.0), stands="free", printed=None, cid=0, page=PAGE, box=BOX, deg=0.0, exposed=None,
            wrapped=0.0):
    per = 2 * (size[0] + size[1])
    q = quad_at(cx, cy, size, deg)
    return {**page, "_id": f"c{cid}", "record_type": "wall", "status": W.MEASURED, "ordinal": cid,
            "payload": {"kind": W.COLUMN, "track": "filed", "drawing_track": "filed", "material": "concrete",
                        "size_in": sorted(size), "perimeter_in": per, "exposed_in": per if exposed is None else exposed,
                        "wrapped_in": wrapped, "faces": [],
                        "rect": [min(p[0] for p in q), min(p[1] for p in q), max(p[0] for p in q), max(p[1] for p in q)],
                        "quad": q, "viewport": "PLAN", "scale_text": SCALE, "viewport_box": box,
                        "stands": stands, "stands_why": "", "printed_size": printed, "unlayered_version": 6}}


def stored_reg(page=PAGE, max_in=1.0, usable=True, verdict=None):
    """A structure row's registration as the clash lane stores it (lib.plan_structural.run_track, #1137 e8e0b3f2): the
    pass's fields plus rms_in / max_in (None, never 0, when not registered), the A page and the verdict."""
    ok = usable and max_in is not None
    return {"dx": 1.2 if ok else None, "dy": -0.4 if ok else None, "anchors": 3000, "best_peak_anchors": 3000,
            "second_peak_anchors": 300, "margin": 5.0, "wall_share_best": 0.8, "wall_share_second": 0.1, "usable": usable,
            "corners_arch": 3000, "corners_other": 3100, "anchor_fraction": 0.9,
            "rms_in": (max_in / 2.0 if max_in is not None else None), "max_in": max_in,
            "a_sheet": {k: page[k] for k in ("page_id", "file_id", "file_name", "page_number", "sheet_number")},
            "verdict": verdict or ("usable" if usable else "too few corners")}


def s_col(cx, cy, size=(12.0, 24.0), max_in=1.0, usable=True, drawn_as="at_level", page=PAGE, sheet="S-201", deg=0.0,
          element="column", reg="stored"):
    if reg == "stored":
        reg = stored_reg(page, max_in, usable)
    return {"record_type": "structure", "element": element, "placement": "placed", "polygon_a": quad_at(cx, cy, size, deg),
            "a_sheet": {k: page[k] for k in ("page_id", "file_id", "file_name", "page_number", "sheet_number")},
            "s_sheet": {"sheet_number": sheet, "page_number": 5}, "label": f"{sheet} {element}", "level": "FLOOR_2",
            "attrs": {"material": "concrete", "drawn_as": drawn_as, "size_in": "%gx%g" % tuple(size)}, "track": "filed",
            **({"registration": reg} if reg is not None else {})}


def track_rows(structure_rows, skipped=()):
    """The structure pass's track row (lib.plan_structural.track_row, #1137 e8e0b3f2): one pair per structural sheet and
    architectural page the structure rows pair, each with the outlines its reader SKIPPED (`skipped`, here none unless
    given)."""
    pairs = {}
    for r in structure_rows:
        a = r.get("a_sheet") or {}
        k = (a.get("page_id"), (r.get("s_sheet") or {}).get("sheet_number"))
        if r.get("record_type") == "structure" and a.get("page_id") and k not in pairs:
            pairs[k] = {"s": (r.get("s_sheet") or {}).get("sheet_number"), "a": a.get("sheet_number"),
                                   "level": r.get("level"), "a_sheet": a, "s_sheet": r.get("s_sheet") or {},
                                   "skipped": list(skipped), "registration": {"dx": 0.0, "dy": 0.0, "usable": True}}
    return [{"record_type": "structure_track", "track": "filed", "pairs": list(pairs.values())}]


def build(wall_rows=(), structure_rows=(), **kw):
    """TT.build with the structure pass as #1137 stores it: its track row (what the reader skipped) beside its rows,
    unless the test gives its own."""
    sr = list(structure_rows)
    if sr and not any(r.get("record_type") == "structure_track" for r in sr):
        sr += track_rows(sr)
    return TT.build(wall_rows=wall_rows, structure_rows=sr, **kw)


def wall_row(x0, y0, x1, y1, kind="concrete", cid=900, page=PAGE, box=BOX):
    """A painted wall's row (plan_walls WALL): one axis-aligned piece, the body of the wall."""
    return {**page, "_id": f"w{cid}", "record_type": "wall", "status": W.MEASURED, "ordinal": cid,
            "payload": {"kind": W.WALL, "track": "filed", "drawing_track": "filed", "wall_kind": kind,
                        "pieces": [[x0, y0, x1, y1]], "rect": [x0, y0, x1, y1], "viewport": "PLAN", "scale_text": SCALE,
                        "viewport_box": box, "unlayered_version": 6, "source": "paint"}}


def into_a_wall(cx, cy, size, side, depth, kind="concrete", cid=0):
    """A column `size` (short across x, long along y when side is n/s; turned when e/w) centred at (cx, cy) whose `side`
    (n, s, e, w) is painted `depth` (0..1 of the column's depth that way) as one with a wall running across it: the rows the
    architect's paint gives - the part that sticks out as a column body, and the wall (60 in each way past the column)."""
    a, b = size
    if side in ("n", "s"):
        w_, h_ = a * PPI, b * PPI
    else:
        w_, h_ = b * PPI, a * PPI
    x0, y0, x1, y1 = cx - w_ / 2, cy - h_ / 2, cx + w_ / 2, cy + h_ / 2
    d = depth * (h_ if side in ("n", "s") else w_)
    reach = 60 * PPI
    if side == "n":
        wall, body = (x0 - reach, y0, x1 + reach, y0 + d), (x0, y0 + d, x1, y1)
    elif side == "s":
        wall, body = (x0 - reach, y1 - d, x1 + reach, y1), (x0, y0, x1, y1 - d)
    elif side == "w":
        wall, body = (x0, y0 - reach, x0 + d, y1 + reach), (x0 + d, y0, x1, y1)
    else:
        wall, body = (x1 - d, y0 - reach, x1, y1 + reach), (x0, y0, x1 - d, y1)
    rows = []
    if d > 0:
        rows.append(wall_row(*wall, kind=kind, cid=900 + cid))
    bw, bh = body[2] - body[0], body[3] - body[1]
    if bw > 1e-6 and bh > 1e-6:
        bcx, bcy = (body[0] + body[2]) / 2, (body[1] + body[3]) / 2
        exposed = ((bw if side in ("n", "s") else bh) + 2 * (bh if side in ("n", "s") else bw)) if d > 0 else 2 * (bw + bh)
        r = col_row(bcx, bcy, size=(min(bw, bh) / PPI, max(bw, bh) / PPI), stands=ink.STANDS_OUT if d > 0 else "free",
                    cid=cid, exposed=exposed / PPI)
        q = [[body[0], body[1]], [body[2], body[1]], [body[2], body[3]], [body[0], body[3]]]
        r["payload"].update(quad=q, rect=list(body))
        rows.append(r)
    return rows


def count_lines(r):
    return [l for l in r.lines if l.trade == TT.CONCRETE and l.basis == "Count"]


def whole_counts(r):
    """The counts of floors whose columns are all known. A floor with an outline nobody could measure, not answered yet, shows
    the columns that were read as "at least" (2026-12-26; it showed nothing before)."""
    return [l for l in count_lines(r) if not l.note.startswith("at least")]


def at_least_counts(r):
    return [l for l in count_lines(r) if l.note.startswith("at least")]


def pieces(r):
    return [l for l in r.refused if l.item.startswith("Concrete piece")]


def contradictions(r):
    return [l for l in r.refused if l.basis == TT.COLUMN_CONTRADICTION]


def refused_counts(r):
    return [l for l in r.refused if l.trade == TT.CONCRETE and l.basis == "Count" and not l.item.startswith("Concrete piece")]


def faces(r, status=None):
    out = [l for l in list(r.lines) + list(r.refused) if l.basis == "Faces left exposed (LF)"]
    return [l for l in out if status is None or l.status == status]


#: the match tolerance of a column: the larger of the residual plus half the structural pen, and a quarter of its short side
def match_tol_pt(short_in, max_in=1.0):
    return max(max_in * 1.5 + 1.02 / 2.0, 0.25 * short_in * PPI)


P3 = {**PAGE, "page_id": "pg3", "page_number": 3, "sheet_number": "A-103", "sheet_title": "THIRD FLOOR PLAN"}


def track_of(*pairs):
    """The structure pass's track row with these pairs: (page, skipped, dx, dy, s sheet)."""
    return {"record_type": "structure_track", "track": "filed",
            "pairs": [{"s": sh, "a": page["sheet_number"], "level": "FLOOR_2",
                       "a_sheet": {k: page[k] for k in ("page_id", "file_id", "file_name", "page_number", "sheet_number")},
                       "s_sheet": {"sheet_number": sh, "page_id": "s" + page["page_id"], "file_id": "fS",
                                   "page_number": 5}, "skipped": sk,
                       "registration": {"dx": dx, "dy": dy, "usable": True}} for page, sk, dx, dy, sh in pairs]}


def skip(x, y, size=(14.0, 14.0), why="not rectilinear in any one rotation", dx=0.0, dy=0.0):
    """A skipped outline as #1137 stores it, at (x, y) on the ARCHITECT's sheet (its `at` and `box` in the S frame)."""
    w, h = (size[0] * PPI, size[1] * PPI) if size else (8.0, 8.0)
    sx, sy = x + dx, y + dy
    return {"what": "concrete outline", "why": why, "at": [sx, sy], "box": [sx - w / 2, sy - h / 2, sx + w / 2, sy + h / 2],
            "size_in": list(size) if size else None}


def answer(u, value, h=None):
    # (the document as the answer route stores it: with the places it was given about, and their set of drawings)
    from lib import plan_column_questions as cq_
    doc = cq_.make_answer("P", "c", u, value, user_id="u", name="A Person", role="pm", now=None)
    if h:                                              # given about another picture: the outlines read otherwise then
        doc = {**doc, "geometry_hash": h, "places": [{**pl, "why": "read otherwise"} for pl in doc["places"]]}
    return {u["id"]: doc}


class IsThisAColumn(unittest.TestCase):
    """Rulings 2026-12-22: an outline the structural reader skipped is left out when it is bigger than any column could be;
    every other one is ONE picture question per place ("Is this a column?"), the same place across floors asked once.
    Yes counts it with its size not measured; no leaves it out; the floor stays refused until every one is answered."""

    rows = [col_row(1000, 500), col_row(1300, 500, cid=1), col_row(1000, 500, cid=2, page=P3),
            col_row(1300, 500, cid=3, page=P3)]
    # (each floor's structural plan is its own sheet: the track's pairs name S-201 on A-102 and S-202 on A-103, and every
    # structural sheet of a floor must have its skipped list - ruling 2026-12-22)
    S = [s_col(1000, 500), s_col(1300, 500), s_col(1000, 500, page=P3, sheet="S-202"),
         s_col(1300, 500, page=P3, sheet="S-202")]

    def test_an_outline_bigger_than_any_column_could_be_is_left_out(self):
        # (ruling 2026-12-22, corrected) the only size limit is a side over 60 in - no "twice the largest column": an
        # outline within it is asked, one over it is left out and named (tests/test_column_entities.py)
        for size, out in (((70.0, 20.0), True), ((61.0, 20.0), True), ((50.0, 20.0), False), ((47.0, 47.0), False),
                          ((14.0, 14.0), False), (None, False)):
            with self.subTest(size=size):
                tr = track_of((PAGE, [skip(700, 800, size)], 0.0, 0.0, "S-201"))
                r = build(wall_rows=self.rows[:2], structure_rows=self.S[:2] + [tr])
                self.assertEqual(bool(whole_counts(r)), out, [l.reason for l in refused_counts(r)])
                self.assertEqual([l.qty for l in at_least_counts(r)], [] if out else [2.0])
        self.assertTrue(plan_column_proof.too_big_for_a_column([61.0, 10.0]))
        self.assertFalse(plan_column_proof.too_big_for_a_column([59.0, 59.0]))
        self.assertFalse(plan_column_proof.too_big_for_a_column(None))

    def test_the_same_place_on_several_floors_is_one_question_and_its_answer_settles_every_floor(self):
        from lib import plan_column_questions as CQ
        tr = track_of((PAGE, [skip(700, 800, dx=30.0, dy=-20.0)], 30.0, -20.0, "S-201"),
                      (P3, [skip(702, 798, dx=12.0, dy=5.0)], 12.0, 5.0, "S-202"))
        sr = self.S + [tr]
        qs = CQ.questions(self.rows, sr, {})
        self.assertEqual(len(qs), 1)
        u = qs[0]
        self.assertEqual(len(u["members"]), 2)
        self.assertEqual([e["sheet"] for e in u["members"]], ["S-201", "S-202"])
        r = build(wall_rows=self.rows, structure_rows=sr)
        self.assertEqual(whole_counts(r), [])
        self.assertEqual([l.qty for l in at_least_counts(r)], [2.0, 2.0])
        self.assertTrue(all("1 outline the app could not measure is not in it (1 question to answer)" in l.note for l in at_least_counts(r)))
        pq = CQ.person_question(u, {}, 1, 1)
        self.assertEqual((pq["kind"], pq["question"], pq["answer"]), ("column_confirm", "Is this a column?", None))
        self.assertIn("2 floors", pq["help"])
        # YES: it counts on both floors, its size not measured: around, formwork and faces refused with the reason
        r = build(wall_rows=self.rows, structure_rows=sr, column_answers=answer(u, CQ.YES))
        got = sorted((l.sheet, l.item, l.qty) for l in count_lines(r))
        self.assertEqual(got, [("A-102", 'Columns 12" x 24" concrete', 2.0), ("A-102", "Columns, size not measured", 1.0),
                               ("A-103", 'Columns 12" x 24" concrete', 2.0), ("A-103", "Columns, size not measured", 1.0)])
        nm = [l for l in r.refused if l.item == "Columns, size not measured"]
        self.assertEqual(sorted({l.basis for l in nm}), ["Around (LF, formwork length)", "Faces left exposed (LF)",
                                                          "Formwork SF (around x height)"])
        self.assertTrue(all(CQ.SIZE_NOT_MEASURED in l.reason for l in nm))
        tot = [t for t in r.totals if t.item == "Columns, size not measured" and t.basis == "Count"]
        self.assertEqual(tot[0].qty, 2.0)
        # NO: left out, the floors count their structural columns
        r = build(wall_rows=self.rows, structure_rows=sr, column_answers=answer(u, CQ.NO))
        self.assertEqual(sorted((l.sheet, l.qty) for l in count_lines(r)), [("A-102", 2.0), ("A-103", 2.0)])
        # NOT SURE, or an answer given about another picture (the outlines were read again): still refused, asked again
        for a in (answer(u, CQ.NOT_SURE), answer(u, CQ.YES, h="0" * 16)):
            r = build(wall_rows=self.rows, structure_rows=sr, column_answers=a)
            self.assertEqual(whole_counts(r), [])
        self.assertEqual(CQ.state(u, answer(u, CQ.YES, h="0" * 16)), (None, True))

    def test_different_places_or_looks_are_different_questions_and_overlapping_outlines_on_one_page_are_one(self):
        from lib import plan_column_questions as CQ
        for p3, n in ((skip(760, 800), 2), (skip(700, 800, size=(30.0, 30.0)), 2),
                      (skip(700, 800, why="could not be split into rectangles"), 2), (skip(703, 801), 1)):
            with self.subTest(p3=p3["at"], size=p3["size_in"], why=p3["why"]):
                tr = track_of((PAGE, [skip(700, 800)], 0.0, 0.0, "S-201"), (P3, [p3], 0.0, 0.0, "S-202"))
                self.assertEqual(len(CQ.questions(self.rows, self.S + [tr], {})), n)
        # (ruling 2026-12-22) outlines on one page that OVERLAP are one entity, one question; apart, two
        tr = track_of((PAGE, [skip(700, 800), skip(703, 801)], 0.0, 0.0, "S-201"))
        self.assertEqual(len(CQ.questions(self.rows[:2], self.S[:2] + [tr], {})), 1)
        tr = track_of((PAGE, [skip(700, 800), skip(740, 801, size=(30.0, 30.0))], 0.0, 0.0, "S-201"))
        self.assertEqual(len(CQ.questions(self.rows[:2], self.S[:2] + [tr], {})), 2)
        # (apart but the same look: one question with both pictures - tests/test_column_entities.py)
        tr = track_of((PAGE, [skip(700, 800), skip(740, 801)], 0.0, 0.0, "S-201"))
        self.assertEqual(len(CQ.questions(self.rows[:2], self.S[:2] + [tr], {})), 1)

    def test_the_picture_is_the_structural_crop_beside_the_architects_with_the_outline_boxed_on_both(self):
        from PIL import Image
        from lib import plan_column_questions as CQ

        class Page:
            width, height = 2400.0, 1700.0

            def __init__(self, shade):
                self.shade, self.clips = shade, []

            def render(self, clip, dpi):
                self.clips.append(clip)
                k = dpi / 72.0
                return Image.new("RGB", (max(1, int((clip[2] - clip[0]) * k)), max(1, int((clip[3] - clip[1]) * k))),
                                 (self.shade,) * 3)
        tr = track_of((PAGE, [skip(700, 800, dx=30.0, dy=-20.0)], 30.0, -20.0, "S-201"))
        u = CQ.questions(self.rows[:2], self.S[:2] + [tr], {})[0]
        s_pg, a_pg = Page(250), Page(230)
        png, w, h = CQ.render_crop(s_pg, a_pg, u)
        img = Image.open(io.BytesIO(png))
        self.assertEqual(img.size, (w, h))
        # the structural crop is round the outline in the S frame, the architect's round the same place in the A frame
        sc, ac = s_pg.clips[0], a_pg.clips[0]
        self.assertAlmostEqual((sc[0] + sc[2]) / 2, 730.0, delta=1)
        self.assertAlmostEqual((ac[0] + ac[2]) / 2, 700.0, delta=1)
        self.assertAlmostEqual((ac[1] + ac[3]) / 2, 800.0, delta=1)
        reds = sum(1 for px in img.getdata() if px == CQ.RED)
        self.assertGreater(reds, 100)                                  # the outline is boxed in red

    def test_a_body_at_an_outline_a_person_said_is_a_column_is_that_column(self):
        from lib import plan_column_questions as CQ
        rows = self.rows[:2] + [col_row(700, 800, cid=7, stands=ink.STANDS_OUT)]
        tr = track_of((PAGE, [skip(700, 800)], 0.0, 0.0, "S-201"))
        u = CQ.questions(rows, self.S[:2] + [tr], {})[0]
        r = build(wall_rows=rows, structure_rows=self.S[:2] + [tr])
        self.assertEqual(len(contradictions(r)), 1)                   # unanswered: the engineer's line
        r = build(wall_rows=rows, structure_rows=self.S[:2] + [tr], column_answers=answer(u, CQ.YES))
        self.assertEqual((contradictions(r), pieces(r)), ([], []))
        self.assertIn(("Columns, size not measured", 1.0), [(l.item, l.qty) for l in count_lines(r)])
        r = build(wall_rows=rows, structure_rows=self.S[:2] + [tr], column_answers=answer(u, CQ.NO))
        self.assertEqual(contradictions(r), [])
        self.assertEqual(len(pieces(r)), 1)                            # no: a concrete piece, check on site


class TheStructuralPlanDecides(unittest.TestCase):
    def test_the_count_and_the_size_come_from_the_structural_plan(self):
        # two columns: one drawn the same on both plans, one the structural plan draws 16 x 24 where the architect draws
        # 12 x 24 (orange: the same column, S's size)
        rows = [col_row(1000, 500, exposed=40.0), col_row(1200, 500, cid=1, exposed=30.0)]
        S = [s_col(1000.6, 500.4), s_col(1200, 500, size=(16.0, 24.0))]
        r = build(wall_rows=rows, structure_rows=S)
        self.assertEqual(sorted((l.item, l.qty, l.status) for l in count_lines(r)),
                         [('Columns 12" x 24" concrete', 1.0, TT.VERIFIED), ('Columns 16" x 24" concrete', 1.0, TT.VERIFIED)])
        around = {l.item: l.qty for l in r.lines if l.basis == "Around (LF, formwork length)"}
        self.assertEqual(around, {'Columns 12" x 24" concrete': 6.0, 'Columns 16" x 24" concrete': round(80 / 12, 2)})
        f = {l.item: l.qty for l in faces(r, TT.VERIFIED)}
        self.assertEqual(f, {'Columns 12" x 24" concrete': round(40 / 12, 2), 'Columns 16" x 24" concrete': 2.5})
        for l in count_lines(r):
            self.assertIn("2 columns (structural, S-201)", l.evidence)
        self.assertEqual(contradictions(r), [])
        self.assertEqual(pieces(r), [])
        self.assertEqual(refused_counts(r), [])

    def test_formwork_is_the_structural_perimeter_times_the_picked_height(self):
        import test_deck_height as DH
        # a person's pick as the drawings' slab options store it: the slab; the height is worked out from it
        types = DH.dh.full_height_types(DH.LEGEND)
        qs = list(DH._qs().values())
        q2 = DH._qs()["2nd floor"]
        a = DH.dh.make_answer("p", "c", q2, "o1", user_id="u", name="Ann", role="pm",
                              now=DH.datetime(2026, 12, 18, tzinfo=DH.timezone.utc))
        answers = {a["_id"]: a}
        r = build(wall_rows=[col_row(1000, 500)], structure_rows=[s_col(1000, 500, size=(16.0, 24.0))],
                     deck_height={"questions": qs, "answers": answers, "types": types})
        fw = [l for l in r.lines if l.basis == "Formwork SF (around x height)"]
        self.assertEqual([l.qty for l in fw], [round(80 / 12 * (9 + 8 / 12), 2)])

    def test_a_turned_column_is_counted_at_the_structural_size_and_named_a_contradiction(self):
        # Baily, every floor (1407, 1064): the structural plan draws a 12 x 30 standing north-south, the architect a 12 x 24
        # lying east-west, centres 13 in apart
        rows = [col_row(1000 - 13 * PPI, 500, exposed=50.0), col_row(1300, 500, cid=1)]
        S = [s_col(1000, 500, size=(12.0, 30.0), deg=90.0), s_col(1300, 500)]
        r = build(wall_rows=rows, structure_rows=S)
        self.assertEqual(sorted((l.item, l.qty, l.status) for l in count_lines(r)),
                         [('Columns 12" x 24" concrete', 1.0, TT.VERIFIED), ('Columns 12" x 30" concrete', 1.0, TT.VERIFIED)])
        for l in count_lines(r):
            self.assertIn("2 columns (structural, S-201), 1 drawn differently by the architect", l.evidence)
        c = contradictions(r)
        self.assertEqual(len(c), 1)
        self.assertIn('S-201 draws a 12" x 30" column here; the architect draws 12" x 24" turned 90°, shifted 13 in', c[0].reason)
        self.assertTrue(c[0].reason.endswith("Engineer to confirm."), c[0].reason)
        # faces and wrap need the architect's geometry: the matched column only; the turned one is refused with its reason
        self.assertEqual([l.item for l in faces(r, TT.VERIFIED)], ['Columns 12" x 24" concrete'])
        fr = faces(r, TT.REFUSED)
        self.assertEqual([l.item for l in fr], ['Columns 12" x 30" concrete'])
        self.assertIn("turned 90°", fr[0].reason)
        self.assertEqual(pieces(r), [])

    def test_a_shifted_column_is_named_with_its_shift(self):
        # Baily A-101 (849.8, 1140.5): the structural plan draws the column 12 in north of the architect's
        r = build(wall_rows=[col_row(1000, 500 + 12 * PPI)], structure_rows=[s_col(1000, 500)])
        self.assertEqual([(l.qty, l.status) for l in count_lines(r)], [(1.0, TT.VERIFIED)])
        c = contradictions(r)
        self.assertEqual(len(c), 1)
        self.assertIn('S-201 draws a 12" x 24" column here; the architect draws 12" x 24", shifted 12 in', c[0].reason)
        self.assertEqual(faces(r, TT.VERIFIED), [])
        self.assertIn("for 0 of 1 columns", faces(r, TT.REFUSED)[0].detail)

    def test_the_faces_total_says_for_how_many_of_the_columns_it_is(self):
        rows = [col_row(1000 + 100 * k, 500, cid=k, exposed=24.0) for k in range(3)]
        S = [s_col(1000 + 100 * k, 500) for k in range(3)] + [s_col(1400, 500)]
        r = build(wall_rows=rows, structure_rows=S)
        self.assertEqual([l.qty for l in count_lines(r)], [4.0])
        f = faces(r, TT.VERIFIED)
        self.assertEqual([l.qty for l in f], [6.0])
        self.assertIn("for 3 of 4 columns", f[0].detail)
        self.assertIn("for 3 of 4 columns", f[0].note)
        fr = faces(r, TT.REFUSED)
        self.assertEqual(len(fr), 1)
        self.assertIn("the architect draws no column here", fr[0].reason)

    def test_one_free_standing_body_the_structural_plan_does_not_show_is_a_contradiction_and_two_refuse_the_floor(self):
        S = [s_col(1000, 500)]
        one = [col_row(1000, 500), col_row(1300, 700, cid=1)]
        r = build(wall_rows=one, structure_rows=S)
        self.assertEqual([(l.qty, l.status) for l in count_lines(r)], [(1.0, TT.VERIFIED)])
        c = contradictions(r)
        self.assertEqual(len(c), 1)
        self.assertIn('the architect draws a 12" x 24" column', c[0].reason)
        self.assertIn("that S-201 does not show", c[0].reason)
        self.assertIn("1 drawn by the architect only", count_lines(r)[0].evidence)
        two = one + [col_row(1400, 800, cid=2, size=(14.0, 14.0))]
        r = build(wall_rows=two, structure_rows=S)
        self.assertEqual(count_lines(r), [])
        self.assertEqual(len(contradictions(r)), 2)
        rc = refused_counts(r)
        self.assertEqual(len(rc), 1)
        self.assertIn("structural columns may be missing from the read", rc[0].reason)

    def test_a_body_touching_another_concrete_body_is_not_free_standing_and_is_a_piece(self):
        # Baily p14's east corner: a 6.2 x 8 on the end face of an 8 x 26 (an L, two rows); it touches no wall, but it is
        # part of a concrete mass, not a column the structural plan forgot
        top = 700 - 13 * PPI - 3.1 * PPI
        rows = [col_row(1000, 500), col_row(1300, 700, size=(8.0, 26.0), stands=ink.STANDS_OUT, cid=1, deg=90.0),
                col_row(1300, top, size=(6.2, 8.0), cid=2)]
        r = build(wall_rows=rows, structure_rows=[s_col(1000, 500)])
        self.assertEqual(contradictions(r), [])
        self.assertEqual(sorted(p.item for p in pieces(r)), ['Concrete piece 6" x 8"', 'Concrete piece 8" x 26"'])
        # the same 6.2 x 8 standing alone is a contradiction
        r = build(wall_rows=[rows[0], col_row(1300, top - 40, size=(6.2, 8.0), cid=2)], structure_rows=[s_col(1000, 500)])
        self.assertEqual(len(contradictions(r)), 1)

    def test_a_structural_plan_with_no_column_where_the_architect_draws_bodies_refuses_the_floor(self):
        # the structural plan is registered to this floor (a beam of it is placed here) and reads no column inside the drawing
        rows = [col_row(1000, 500), col_row(1300, 700, cid=1, stands=ink.STANDS_OUT)]
        r = build(wall_rows=rows, structure_rows=[s_col(900, 900, element="beam")])
        self.assertEqual(count_lines(r), [])
        rc = refused_counts(r)
        self.assertEqual(len(rc), 1)
        self.assertIn("structural columns may be missing from the read", rc[0].reason)
        self.assertIn("the structural plan (S-201) shows no column inside this drawing", rc[0].reason)

    def test_two_structural_columns_the_architect_does_not_draw_at_all_refuse_the_floor(self):
        r = build(wall_rows=[col_row(1000, 500)], structure_rows=[s_col(1000, 500), s_col(1300, 700), s_col(1300, 300)])
        self.assertEqual(count_lines(r), [])
        self.assertIn("the architect draws nothing at 2 of its columns", refused_counts(r)[0].reason)

    def test_a_column_whose_top_is_painted_into_the_wall_above_is_matched_through_the_concrete_mass(self):
        # Baily A-101 (1437, 66) and (1727, 66): S draws a 12 x 24; the architect paints the top 10 in of it as one with the
        # 10 in concrete wall above, so the body read is a 12 x 14 sticking out of the wall. It is the column, not a 12 x 14
        # shifted 4 in; its faces are the ones the body leaves exposed (the two sides and the end, 40 in)
        rows = into_a_wall(1000, 500, (12.0, 24.0), "n", 10.0 / 24.0)
        r = build(wall_rows=rows, structure_rows=[s_col(1000, 500, deg=90.0)])
        self.assertEqual([(l.item, l.qty, l.status) for l in count_lines(r)], [('Columns 12" x 24" concrete', 1.0, TT.VERIFIED)])
        self.assertEqual(contradictions(r), [])
        self.assertEqual([round(l.qty, 2) for l in faces(r, TT.VERIFIED)], [round(40 / 12, 2)])
        self.assertIn("1 matched through the concrete mass", count_lines(r)[0].evidence)
        # the same body against a FRAMED wall above is not a column's mass: drawn differently
        rows = into_a_wall(1000, 500, (12.0, 24.0), "n", 10.0 / 24.0, kind="partition")
        r = build(wall_rows=rows, structure_rows=[s_col(1000, 500, deg=90.0)])
        self.assertEqual(len(contradictions(r)), 1)

    def test_property_a_column_painted_partly_into_a_concrete_wall_on_any_side_at_any_depth(self):
        """Depth 0..100 % of the column painted as one with a concrete wall across it, on each side, both ways round: below
        100 % the part that sticks out is the column (matched, S's size, its exposed faces); at 100 % the architect draws only
        the wall there (named: no column). A framed wall never makes the mass: past the tight match it is drawn differently."""
        n = 0
        for side in ("n", "s", "e", "w"):
            for depth in (0.0, 0.1, 0.2, 0.42, 0.5, 0.75, 0.9, 1.0):
                for kind in ("concrete", "partition"):
                    with self.subTest(side=side, depth=depth, kind=kind):
                        rows = into_a_wall(1000, 500, (12.0, 24.0), side, depth, kind=kind)
                        r = build(wall_rows=rows, structure_rows=[s_col(1000, 500, deg=90.0 if side in ("n", "s") else 0.0)])
                        self.assertEqual([(l.item, l.qty) for l in count_lines(r)], [('Columns 12" x 24" concrete', 1.0)])
                        tight = depth * 24.0 / 2.0 <= 3.0          # the body's centre within a quarter of the short side
                        matched = depth < 1.0 and (kind == "concrete" or tight)
                        self.assertEqual(len(contradictions(r)), 0 if matched else 1)
                        f = faces(r, TT.VERIFIED)
                        if matched:
                            want = 12.0 + 2 * 24.0 * (1 - depth) if depth > 0 else 72.0
                            self.assertAlmostEqual(f[0].qty, round(want / 12, 2), delta=0.02)
                        else:
                            self.assertEqual(f, [])
                            if depth == 1.0:
                                self.assertIn("the architect draws no column here", contradictions(r)[0].reason)
                        n += 1
        self.assertEqual(n, 64)

    def test_each_structural_column_is_sized_by_the_scale_of_the_drawing_it_stands_in(self):
        # an ENLARGED plan at 1/2" on the same sheet as the 3/16" floor plan: whichever row comes first, the floor plan's
        # column is 12 x 24 (on d61aeaff the page's first scale sized it: 4.5 x 9 when the enlarged plan's row came first)
        enl_box = [1700.0, 0.0, 2300.0, 600.0]
        enl = wall_row(1800, 100, 1800 + 96 * 3.0, 100 + 8 * 3.0, cid=901, box=enl_box)
        enl["payload"].update(viewport="ENLARGED CORE PLAN", scale_text='1/2" = 1\'-0"')
        main = [col_row(1000, 500, exposed=40.0)]
        for order, rows in (("main first", main + [enl]), ("enlarged first", [enl] + main)):
            with self.subTest(order):
                r = build(wall_rows=rows, structure_rows=[s_col(1000, 500)])
                self.assertEqual([(l.item, l.qty) for l in count_lines(r)], [('Columns 12" x 24" concrete', 1.0)])
        # a structural column in a drawing whose scale is not proven, or in two drawings of different scales: refused
        bad = wall_row(1800, 100, 1900, 120, cid=902, box=enl_box)
        bad["payload"].update(viewport="DETAIL", scale_text="")
        r = build(wall_rows=main + [bad], structure_rows=[s_col(1000, 500), s_col(2000, 300)])
        self.assertEqual(count_lines(r), [])
        self.assertTrue(any("scale of this drawing not proven" in l.reason for l in refused_counts(r)), refused_counts(r))
        over = wall_row(900, 450, 1100, 470, cid=903, box=[900.0, 400.0, 1100.0, 600.0])
        over["payload"].update(viewport="ENLARGED", scale_text='1/2" = 1\'-0"')
        r = build(wall_rows=main + [over], structure_rows=[s_col(1000, 500)])
        self.assertEqual(count_lines(r), [])
        self.assertTrue(any("scale of this drawing not proven" in l.reason for l in refused_counts(r)))

    def test_the_column_totals_name_every_floor_left_out_and_say_for_how_many_the_faces_are(self):
        P3 = {**PAGE, "page_id": "pg3", "page_number": 3, "sheet_number": "A-103", "sheet_title": "THIRD FLOOR PLAN"}
        rows = [col_row(1000, 500, exposed=40.0), col_row(1300, 500, cid=1, exposed=40.0),
                col_row(1000, 500, exposed=40.0, page=P3, cid=2), col_row(1300, 500, cid=3, exposed=40.0, page=P3)]
        S = [s_col(1000, 500), s_col(1300, 500)] + [s_col(x, 500, page=P3) for x in (1000, 1300, 700, 1500)]
        r = build(wall_rows=rows, structure_rows=S)                # A-103: nothing drawn at 2 of 4: refused
        tot = {(t.basis): t for t in r.totals if t.item == 'Columns 12" x 24" concrete'}
        self.assertEqual(tot["Count"].qty, 2.0)
        for basis in ("Count", "Around (LF, formwork length)", "Faces left exposed (LF)"):
            self.assertIn("A-103", tot[basis].missing, (basis, tot[basis].missing))
        # faces across floors: A-102 2 of 2, A-103 1 of 2 (one drawn differently)
        rows = [col_row(1000, 500, exposed=40.0), col_row(1300, 500, cid=1, exposed=40.0),
                col_row(1000, 500, exposed=40.0, page=P3, cid=2), col_row(1300, 500 + 12 * PPI, cid=3, exposed=40.0, page=P3)]
        S = [s_col(1000, 500), s_col(1300, 500), s_col(1000, 500, page=P3), s_col(1300, 500, page=P3)]
        r = build(wall_rows=rows, structure_rows=S)
        tot = {(t.basis): t for t in r.totals if t.item == 'Columns 12" x 24" concrete'}
        self.assertEqual(tot["Count"].qty, 4.0)
        self.assertIn("for 3 of 4 columns", tot["Faces left exposed (LF)"].missing)
        self.assertNotIn("for", tot["Count"].missing)

    def test_structural_columns_outside_the_drawing_are_listed_never_dropped(self):
        rows = [col_row(1000, 500), col_row(1300, 500, cid=1)]
        S = [s_col(1000, 500), s_col(1300, 500), s_col(1650, 500), s_col(1700, 800)]     # BOX = [400, 0, 1600, 1000]
        r = build(wall_rows=rows, structure_rows=S)
        self.assertEqual([l.qty for l in count_lines(r)], [2.0])
        out = [l for l in r.refused if l.item == "Columns outside the drawing"]
        self.assertEqual(len(out), 1)
        self.assertIn("S-201 shows 2 columns outside the drawing's box: not counted", out[0].reason)
        self.assertIn("2 columns outside the drawing's box", count_lines(r)[0].note)
        tot = [t for t in r.totals if t.basis == "Count" and t.item == 'Columns 12" x 24" concrete'][0]
        self.assertIn("outside the drawing's box", tot.missing)

    def test_outlines_the_structural_reader_skipped_refuse_the_floor_and_a_body_there_is_a_contradiction(self):
        def track(skipped, page=PAGE, dx=0.0, dy=0.0):
            return {"record_type": "structure_track", "track": "filed",
                    "pairs": [{"s": "S-201", "a": page["sheet_number"], "level": "FLOOR_2",
                               "a_sheet": {k: page[k] for k in ("page_id", "file_id", "file_name", "page_number",
                                                                "sheet_number")},
                               "s_sheet": {"sheet_number": "S-201"}, "skipped": skipped,
                               "registration": {"dx": dx, "dy": dy, "usable": True}}]}
        # S reads 1 column; its reader skipped 3 outlines it could not measure (not rectilinear, unsplittable, curved); the
        # architect paints a column against a wall at each. (An outline skipped because the sheet prints no single scale
        # refuses the floor outright, asking nothing: tests/test_column_entities.py)
        rows = [col_row(1000, 500)] + [col_row(600 + 200 * k, 800, cid=1 + k, stands=ink.STANDS_OUT) for k in range(3)]
        sk = [{"what": "concrete outline", "why": w, "at": [600 + 200 * k + 30.0, 800 - 20.0]}
              for k, w in enumerate(("not rectilinear in any one rotation", "could not be split into rectangles",
                                     "a curved outline: its size is not measured"))]
        sk.append(dict(sk[0]))                                  # the reader can list one outline twice: counted once
        r = build(wall_rows=rows, structure_rows=[s_col(1000, 500), track(sk, dx=30.0, dy=-20.0)])
        self.assertEqual(whole_counts(r), [])
        self.assertIn("3 outlines the app could not measure are not in it", at_least_counts(r)[0].note)
        c = contradictions(r)
        self.assertEqual(len(c), 3)
        self.assertTrue(all("could not measure" in l.reason for l in c), [l.reason for l in c])
        self.assertEqual(pieces(r), [])
        # what the reader skipped that is no column (a band, a member stopping under the slab, a too-thin part, a shape
        # that is neither a column nor a wall) does not refuse the floor; nor does an outline outside the drawing
        not_cols = [{"what": "concrete outline", "why": "it encloses 1 other concrete member(s): a band or an envelope",
                     "at": [700.0, 300.0]},
                    {"what": "shear_wall drawn as stopping under this slab", "why": "there is no floor beneath",
                     "at": [700.0, 300.0]},
                    {"what": "concrete outline part", "why": "thinner than 3 in", "at": [700.0, 300.0]},
                    {"what": "concrete outline", "why": "40x90 in is neither a column (sides <= 36 in) nor a wall",
                     "at": [700.0, 300.0], "size_in": [40.0, 90.0]},
                    {"what": "concrete outline", "why": "not rectilinear in any one rotation", "at": [3000.0, 300.0]}]
        r = build(wall_rows=[col_row(1000, 500)], structure_rows=[s_col(1000, 500), track(not_cols)])
        self.assertEqual([l.qty for l in count_lines(r)], [1.0])

    def test_short_pieces_on_column_faces_not_read_as_board_are_said_on_the_faces_line(self):
        rows = [col_row(1000, 500, exposed=72.0), col_row(1300, 500, cid=1, exposed=72.0)]
        rows[0]["payload"]["face_strips"] = 2
        rows[1]["payload"]["face_strips"] = 1
        r = build(wall_rows=rows, structure_rows=[s_col(1000, 500), s_col(1300, 500)])
        f = faces(r, TT.VERIFIED)
        self.assertEqual(len(f), 1)
        # (rows read before the pieces were measured carry a count only: their length is said to be not measured)
        self.assertIn("3 short pieces (length not measured on 2 columns) on faces not read as board", f[0].note)
        self.assertEqual((ink.BOARD_MIN_IN, plan_column_proof.BOARD_MIN_WORDS), (0.5, '1/2"'))
        self.assertEqual((ink.BOARD_MAX_IN, plan_column_proof.BOARD_MAX_WORDS), (1.25, '1-1/4"'))
        rows[0]["payload"]["face_strips"] = rows[1]["payload"]["face_strips"] = 0
        r = build(wall_rows=rows, structure_rows=[s_col(1000, 500), s_col(1300, 500)])
        self.assertNotIn("not read as board", faces(r, TT.VERIFIED)[0].note)
        rows[1]["payload"]["face_framed"] = 1
        r = build(wall_rows=rows, structure_rows=[s_col(1000, 500), s_col(1300, 500)])
        self.assertIn("1 framed piece on faces (not board", faces(r, TT.VERIFIED)[0].note)

    def test_with_no_stored_list_of_what_the_structural_reader_skipped_the_floor_is_refused(self):
        rows = [col_row(1000, 500), col_row(1300, 500, cid=1)]
        r = TT.build(wall_rows=rows, structure_rows=[s_col(1000, 500), s_col(1300, 500)])      # no track row
        self.assertEqual(count_lines(r), [])
        self.assertIn(plan_column_proof.SKIPS_NOT_STORED, refused_counts(r)[0].reason)
        r = build(wall_rows=rows, structure_rows=[s_col(1000, 500), s_col(1300, 500)])
        self.assertEqual([l.qty for l in count_lines(r)], [2.0])

    def test_a_wall_corner_offcut_is_a_piece_and_a_body_within_a_wall_is_named_where_the_structural_plan_draws_a_column(self):
        # Baily p14's east corner: an 8 x 26 at the top of an 8 in concrete wall, standing out of it, no structural column
        rows = [col_row(1000, 500), col_row(1300, 700, size=(8.0, 26.0), stands=ink.STANDS_OUT, cid=1)]
        r = build(wall_rows=rows, structure_rows=[s_col(1000, 500)])
        self.assertEqual([(l.item, l.qty) for l in count_lines(r)], [('Columns 12" x 24" concrete', 1.0)])
        self.assertEqual([p.item for p in pieces(r)], ['Concrete piece 8" x 26"'])
        self.assertTrue(pieces(r)[0].reason.startswith(PIECE))
        self.assertEqual(contradictions(r), [])
        # a body within a wall's thickness where the structural plan draws a column: the wall's end, never a match
        r = build(wall_rows=[col_row(1000, 500, size=(7.0, 20.0), stands=ink.STANDS_IN_WALL)],
                     structure_rows=[s_col(1000, 500, size=(12.0, 20.0))])
        self.assertEqual([(l.item, l.qty) for l in count_lines(r)], [('Columns 12" x 20" concrete', 1.0)])
        c = contradictions(r)
        self.assertEqual(len(c), 1)
        self.assertIn("within a wall's thickness", c[0].reason)
        self.assertEqual(pieces(r), [])

    def test_a_registration_not_stored_yet_or_not_usable_keeps_check(self):
        old = {k: v for k, v in stored_reg().items() if k not in ("rms_in", "max_in", "a_sheet", "verdict")}
        for why, s in (("a row stored before the fields: no registration key", s_col(1000, 500, reg=None)),
                       ("a row stored before the fields: a registration with no verdict", s_col(1000, 500, reg=old)),
                       ("usable, but no residual recorded", s_col(1000, 500, max_in=None))):
            with self.subTest(why):
                r = build(wall_rows=[col_row(1000, 500)], structure_rows=[s])
                self.assertEqual(count_lines(r), [])
                self.assertIn("check", refused_counts(r)[0].reason)
                self.assertIn("registration not stored yet", refused_counts(r)[0].reason)
        for why, s in (("a refusal verdict", s_col(1000, 500, usable=False)),
                       ("not registered", s_col(1000, 500, reg=stored_reg(max_in=None, usable=False, verdict="not registered")))):
            with self.subTest(why):
                r = build(wall_rows=[col_row(1000, 500)], structure_rows=[s])
                self.assertEqual(count_lines(r), [])
                self.assertIn("registration on this floor is not confident (registration verdict:", refused_counts(r)[0].reason)

    def test_no_structural_plan_refuses_the_floor_and_lists_the_bodies(self):
        pr = {"text": '12" X 24" CONC. COLUMN', "size_in": [12.0, 24.0]}
        r = build(wall_rows=[col_row(1000, 500, printed=pr), col_row(1100, 500, cid=1)])
        self.assertEqual(count_lines(r), [])
        self.assertEqual([l.item for l in refused_counts(r)], ["Columns"])
        self.assertIn("no structural plan is registered to this floor", refused_counts(r)[0].reason)
        self.assertEqual(sum(int(p.evidence.split()[0]) for p in pieces(r)), 2)

    def test_a_row_read_before_this_rule_says_read_the_plan_again(self):
        row = col_row(1000, 500, stands=None)
        r = build(wall_rows=[row], structure_rows=[s_col(1000, 500)])
        self.assertEqual(count_lines(r), [])
        self.assertIn("read the plan again", refused_counts(r)[0].reason)

    def test_two_structural_columns_closer_than_the_match_tolerance_refuse_both(self):
        r = build(wall_rows=[col_row(1000, 500)], structure_rows=[s_col(1000, 500), s_col(1002, 500)])
        self.assertEqual(count_lines(r), [])
        self.assertIn("stand closer together than they can be told apart", refused_counts(r)[0].reason)

    def test_property_the_match_is_tight_a_centre_within_the_larger_of_the_residual_and_a_quarter_of_the_short_side(self):
        n = 0
        for short, long_ in ((8.0, 20.0), (12.0, 24.0), (16.0, 24.0), (24.0, 24.0)):
            for max_in in (0.5, 1.0, 3.0):
                tol = match_tol_pt(short, max_in)
                for frac in (0.0, 0.5, 0.95, 1.05, 1.6, 3.0):
                    for deg in (0.0, 90.0, 30.0):
                        with self.subTest(size=(short, long_), max_in=max_in, frac=frac, deg=deg):
                            d = frac * tol
                            dx, dy = d * math.cos(math.radians(deg)), d * math.sin(math.radians(deg))
                            r = build(wall_rows=[col_row(1000 + dx, 500 + dy, size=(short, long_))],
                                         structure_rows=[s_col(1000, 500, size=(short, long_), max_in=max_in)])
                            self.assertEqual([l.qty for l in count_lines(r)], [1.0])
                            matched = frac <= 1.0
                            self.assertEqual(len(faces(r, TT.VERIFIED)), 1 if matched else 0)
                            self.assertEqual(len(contradictions(r)), 0 if matched else 1)
                            n += 1
        self.assertEqual(n, 4 * 3 * 6 * 3)

    def test_property_the_structural_plan_decides_and_the_architect_corroborates_over_the_shape_space(self):
        """Every structural column is one column at its own size; each is matched or named; the faces are for the matched
        ones only; the floor is refused exactly when a trigger holds."""
        kinds = ("same", "other size", "turned", "shifted", "in wall", "nothing")
        n = 0
        for combo in itertools.product(kinds, repeat=2):
            for a_only in (0, 1, 2):
                for stored in (True, False):
                    with self.subTest(combo=combo, a_only=a_only, stored=stored):
                        rows, S, cid = [], [], 0
                        sizes = []
                        for k, kind in enumerate(combo):
                            x, y = 700 + 300 * k, 400
                            s_size = (16.0, 24.0) if kind == "other size" else (12.0, 30.0) if kind == "turned" else (12.0, 24.0)
                            S.append(s_col(x, y, size=s_size, deg=90.0 if kind == "turned" else 0.0,
                                           max_in=1.0 if stored else None))
                            sizes.append(s_size)
                            if kind == "same":
                                rows.append(col_row(x, y, cid=cid, exposed=36.0))
                            elif kind == "other size":
                                rows.append(col_row(x, y, cid=cid, exposed=36.0))
                            elif kind == "turned":
                                rows.append(col_row(x - 13 * PPI, y, cid=cid, exposed=36.0))
                            elif kind == "shifted":
                                rows.append(col_row(x, y + 12 * PPI, cid=cid, exposed=36.0))
                            elif kind == "in wall":
                                rows.append(col_row(x, y, size=(7.0, 20.0), cid=cid, stands=ink.STANDS_IN_WALL))
                            cid += 1
                        for j in range(a_only):
                            rows.append(col_row(800 + 300 * j, 800, size=(14.0, 14.0), cid=cid))
                            cid += 1
                        if not rows:
                            rows.append(col_row(1400, 900, size=(7.0, 20.0), cid=cid, stands=ink.STANDS_IN_WALL))
                        r = build(wall_rows=rows, structure_rows=S)
                        matched = sum(1 for k in combo if k in ("same", "other size"))
                        named_s = len(combo) - matched
                        nothing = sum(1 for k in combo if k == "nothing")
                        refused = (not stored) or a_only >= 2 or nothing >= 2
                        cl = count_lines(r)
                        if refused:
                            self.assertEqual(cl, [])
                            self.assertEqual(len(refused_counts(r)), len({f'{a:g}x{b:g}' for a, b in sizes}) if stored else
                                             len({f'{a:g}x{b:g}' for a, b in sizes}))
                            continue
                        self.assertEqual(sum(l.qty for l in cl), float(len(combo)))
                        want = {}
                        for a, b in sizes:
                            key = f'Columns {a:g}" x {b:g}" concrete'
                            want[key] = want.get(key, 0) + 1
                        self.assertEqual({l.item: l.qty for l in cl}, want)
                        around = sum(l.qty for l in r.lines if l.basis == "Around (LF, formwork length)")
                        self.assertAlmostEqual(around, sum(2 * (a + b) for a, b in sizes) / 12, delta=0.05)
                        self.assertEqual(len(contradictions(r)), named_s + a_only)
                        fv = faces(r, TT.VERIFIED)
                        self.assertAlmostEqual(sum(l.qty for l in fv), matched * 3.0, delta=0.01)
                        fr = faces(r, TT.REFUSED)
                        self.assertEqual(sum(int(l.evidence.split()[0]) for l in fr), named_s)
                        n += 1
        self.assertGreater(n, 30)


if __name__ == "__main__":
    unittest.main()
