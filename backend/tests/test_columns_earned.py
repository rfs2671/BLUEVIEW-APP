"""A number of columns is exact only where every proof was EARNED: a thing is no evidence about itself, a difference is no identity, a space
between the sheet's own lines is no slab, and what is seen on the print has an answer. Invented sheets only.

The cases return what must hold on the 2nd floor, as in test_columns_shown."""

from __future__ import annotations

import io
import itertools
import re

import numpy as np
import pytest

fitz = pytest.importorskip("fitz")

from tests import test_columns_by_mark_any as A  # noqa: E402
from tests import test_columns_certificate as C  # noqa: E402
from tests import test_columns_shown as S  # noqa: E402
from lib import plan_column_certificate as CERT  # noqa: E402
from lib import plan_column_ink as INK  # noqa: E402
from lib import plan_column_views as V  # noqa: E402
from lib import plan_columns_by_mark as CM  # noqa: E402
from lib import plan_takeoff_export as EX  # noqa: E402
from lib import plan_takeoff_plain as PL  # noqa: E402

CASES = {}
DARK = (0.15,) * 3


def case(f):
    CASES[f.__name__] = f
    return f


def rows(s, sh, x0, y0, nx, ny, real=True, d=150):
    """Marked columns with one mark for each row, no lines."""
    pts = [(x0 + d * i, y0 + d * j) for j in range(ny) for i in range(nx)]
    for p in pts:
        s.col(sh, *p, s.marks[int((p[1] - y0) // d)], real=real)
    return pts


def frame(sh, *at):
    """The border of the sheet, and solid lines from side to side of it at these heights or places."""
    sh.path([S.rect(18, 18, A.W - 18, A.H - 18)], w=1.0)
    for i, v in at:
        sh.line((v, 18), (v, A.H - 18), 1.0) if i == "x" else sh.line((18, v), (A.W - 18, v), 1.0)


def big(s, sh, nx=5, ny=3):
    return C.grid(s, sh, 300, 300, nx, ny)


def base(s, nx=5, ny=3):
    S.plain(s)
    s.schedule()
    sh = s.plan(slab=False)
    return sh, big(s, sh, nx, ny)


# ── 1. a space between the sheet's own lines is no slab ───────────────────

@case
def two_prints_in_a_panel_of_the_sheets_own_lines(s):
    """no slab edge is drawn: only the border and a line over the notes close a space round both prints"""
    S.plain(s)
    s.schedule()
    sh = s.plan(slab=False)
    frame(sh, ("x", 2200), ("y", 1300))
    for k, t in enumerate(("2ND FLOOR FORMWORK PLAN", "2ND FLOOR REINFORCING PLAN")):
        rows(s, sh, 250 + 900 * k, 300, 3, 3, real=not k)
        sh.text(400 + 900 * k, 760, t, 14)
    return {"most": 9, "exact": False}


@case
def two_full_titles_are_two_drawings(s):
    S.plain(s)
    s.schedule()
    sh = s.plan(slab=False)
    C.grid(s, sh, 300, 300, 3, 3)
    C.grid(s, sh, 1200, 300, 3, 3, real=False)
    S.under(sh, 450, 760, "2ND FLOOR FORMWORK PLAN")
    S.under(sh, 1350, 760, "2ND FLOOR REINFORCING PLAN")
    return {"most": 9, "exact": False}


@case
def a_detail_in_the_panel_of_the_plan(s):
    S.plain(s)
    s.schedule()
    sh = s.plan(slab=False)
    frame(sh, ("x", 2200), ("y", 1300))
    big(s, sh)
    s.col(sh, 1700, 1000, "C2", real=False)
    sh.text(1700, 1060, "TIES PER SCHEDULE", 7)
    return {"most": 15, "exact": False}


# ── 2. the open corner of a plan with a step in its edge ──────────────────

@case
def a_marked_sample_in_the_open_corner(s):
    S.plain(s)
    s.schedule()
    sh = s.plan(slab=False)
    sh.path([[(240, 240), (660, 240), (660, 540), (960, 540), (960, 960), (240, 960)]])
    frame(sh)
    for p in [(300 + 150 * i, 300 + 150 * j) for j in range(5) for i in range(5) if i < 3 or j > 1]:
        s.col(sh, *p, s.marks[(int(p[0]) + int(p[1])) // 150 % 7])
    s.col(sh, 830, 380, "C2", real=False)
    return {"count": 21, "exact": False}


def corner(s, closed, x=850, y=370, ties=928):
    """an L of eleven columns, and a marked detail in its open corner that `closed` shuts off: beams that run on over it, or a lot line"""
    S.plain(s)
    s.schedule()
    sh = s.plan(slab=False)
    xs, ys = (300, 500, 720, 940), (300, 480, 690)
    sh.path([[(270, 270), (760, 270), (760, 450), (970, 450), (970, 720), (270, 720)]])
    for q in (-4, 4) if closed == "beams" else ():
        for v in xs:
            sh.line((v + q, 270), (v + q, 720), 0.5)
        for v in ys:
            sh.line((270, v + q), (970, v + q), 0.5)
    if closed == "lot":
        sh.path([S.rect(270, 270, 970, 720)], w=0.5)
    for k, p in enumerate((a, b) for b in ys for a in xs if (a, b) != (940, 300)):
        s.col(sh, *p, s.marks[(0, 3, 1, 2, 5, 0, 4, 6, 2, 1, 3)[k]])
    s.col(sh, x, y, "C2", real=False)
    for q in (-12, 12):
        sh.line((x - 48, y + q), (x - 8, y + q), 0.8)
        sh.line((x + 8, y + q), (ties, y + q), 0.8)
    return {"count": 11, "exact": False}


for _n, _a in (("beams_over_it", ("beams",)), ("beams_its_ties_touch", ("beams", 880, 350, 936)), ("a_lot_line_round_it", ("lot",))):
    CASES["a_detail_in_the_open_corner_with_" + _n] = lambda s, a=_a: corner(s, *a)


# ── 3. what lies past a line as high as the sheet ─────────────────────────

@case
def a_column_past_a_broken_line_as_high_as_the_sheet(s):
    sh, _p = base(s)
    sh.line((2150, 18), (2150, A.H - 18), 1.0, dashes="[24 8] 0")
    s.col(sh, 2250, 500, size=(17, 17))
    sh.text(2400, 1500, "S-102", 30)
    sh.text(2400, 1400, "2ND FLOOR FRAMING PLAN", 9)
    return {"count": 15, "exact": False, "open": [(2250, 500)]}


@case
def an_odd_column_in_the_strip_of_the_title(s):
    sh, _p = base(s)
    frame(sh, ("x", 2150))
    s.col(sh, 2250, 500, size=(17, 17))
    sh.text(2400, 1500, "S-102", 30)
    sh.text(2400, 1400, "2ND FLOOR FRAMING PLAN", 9)
    return {"count": 15, "exact": False, "open": [(2250, 500)]}


# ── 4. words and a line that say the plan is a part ───────────────────────

for _t in ("EAST HALF", "AREA A", "BUILDING A", "PHASE 1", "TOWER ONLY"):
    def _bold(s, t=_t):
        sh, _p = base(s)
        sh.text(600, 700, t, 16)
        return {"most": 15, "exact": False, "says": t}
    CASES["bold_words_" + _t.replace(" ", "_")] = _bold

for _t in ("MATCH-LINE", "M.L.", "MATCH LN.", "CONTINUED ON NEXT SHEET", "SEE DWG. 103", "FOR REST OF FLOOR SEE SHEET 103", "CONT. NEXT SHT",
           "SYMMETRICAL ABOUT CENTER LINE", "REMAINDER OPPOSITE HAND"):
    def _note(s, t=_t):
        sh, _p = base(s)
        sh.text(1060, 420, t, 8)
        return {"most": 15, "exact": False, "says": t}
    CASES["the_note_" + re.sub(r"\W+", "_", _t)] = _note


@case
def a_heavy_broken_line_beside_the_plan(s):
    sh, _p = base(s)
    sh.line((965, 200), (965, 700), 2.0, dashes="[24 8] 0")
    return {"most": 15, "exact": False}


# ── 5. a detail never takes the floor from its plan ───────────────────────

@case
def a_marked_detail_with_its_own_edge(s):
    sh, _p = base(s, 3, 3)
    s.slab(sh, [(1500, 420)], 60)
    s.col(sh, 1500, 420, "C2", real=False)
    S.under(sh, 1500, 520, "TYPICAL COLUMN", 10)
    return {"count": 9, "exact": False}


# ── 6, 7, 10. a column and its wall ───────────────────────────────────────

def wall(sh, *boxes):
    for b in boxes:
        sh.path([S.rect(*b)], stroke=DARK, fill=DARK)


@case
def a_column_thicker_than_its_wall(s):
    sh, _p = base(s)
    wall(sh, (320, 364, 480, 376), (480, 359, 502, 381), (502, 364, 640, 376))
    return {"count": 15, "exact": False, "open": [(491, 370)]}


@case
def a_column_as_thick_as_its_wall(s):
    sh, _p = base(s)
    wall(sh, (320, 364, 480, 376), (480, 364, 516, 376), (516, 364, 700, 376))
    return {"count": 15, "exact": False, "open": [(498, 370)]}


@case
def a_pilaster_in_one_piece_with_its_wall(s):
    sh, _p = base(s)
    sh.path([[(320, 366), (470, 366), (470, 356), (492, 356), (492, 366), (700, 366), (700, 376), (320, 376)]], stroke=DARK, fill=DARK)
    return {"count": 15, "exact": False, "open": [(481, 366)]}


@case
def a_wall_with_a_thickened_end(s):
    sh, _p = base(s)
    sh.path([[(320, 366), (660, 366), (660, 358), (684, 358), (684, 386), (660, 386), (660, 376), (320, 376)]], stroke=DARK, fill=DARK)
    return {"count": 15, "exact": False, "open": [(672, 372)]}


@case
def straight_walls_of_even_thickness(s):
    sh, _p = base(s)
    wall(sh, (320, 366, 580, 376))
    sh.path([[(620, 366), (880, 366), (880, 430), (870, 430), (870, 376), (620, 376)]], stroke=DARK, fill=DARK)
    return {"count": 15}


# ── 8. what is written in a column ────────────────────────────────────────

for _t in ("8-#8", "#4@12", "EL. +12'-0\"", "2'-0\"", "C77"):
    def _written(s, t=_t):
        sh, _p = base(s)
        sh.path([S.rect(1200, 380, 1242, 432)])
        sh.text(1221, 406, t, 8)
        return {"count": 15, "exact": False, "judge": False, "open": [(1221, 406)]}
    CASES["an_outline_that_says_" + re.sub(r"\W+", "_", _t)] = _written


# ── 9, 12. what is seen on the print ──────────────────────────────────────

@case
def a_column_painted_as_one_wide_stroke(s):
    sh, _p = base(s)
    sh.line((375, 350), (375, 390), 18, c=(0.1,) * 3)
    return {"count": 15, "exact": False, "open": [(375, 370)]}


@case
def a_column_of_three_sides(s):
    sh, _p = base(s)
    sh.path([[(360, 390), (390, 390), (375, 362)]], fill=DARK, stroke=DARK)
    return {"count": 15, "exact": False, "open": [(375, 378)]}


@case
def a_solid_square_of_a_symbol_font(s):
    sh, _p = base(s)
    sh.pg.insert_text(sh.p(365, 385), "n", fontsize=30, fontname="zadb", rotate=sh.rot)
    return {"count": 15, "exact": False, "open": [(376, 375)]}


# ── 11. a dot is no larger than a dot ─────────────────────────────────────

for _t in ("PC-1, TYP.", "9\" SQ.", "SEE DETAIL"):
    def _led(s, t=_t):
        sh, _p = base(s)
        sh.path([S.rect(370, 370, 380, 380)], fill=DARK, stroke=DARK)
        sh.line((375, 375), (420, 340), 0.4)
        C.beside(sh, 422, 340, t)
        return {"count": 15, "exact": False, "judge": False, "open": [(375, 375)]}
    CASES["a_small_post_led_to_" + re.sub(r"\W+", "_", _t)] = _led


@case
def a_small_post_on_a_bar(s):
    sh, _p = base(s)
    sh.line((330, 375), (430, 375), 1.0)
    sh.text(400, 367, "#5@12 T", 8)
    sh.path([S.rect(355, 370, 365, 380)], fill=DARK, stroke=DARK)
    return {"count": 15, "exact": False, "open": [(360, 375)]}


# ── 14. ordinary clean drawings ───────────────────────────────────────────

def _boxed(s, led):
    S.plain(s)
    s.schedule()
    sh = s.plan(slab=False)
    pts = [(300 + 150 * i, 300 + 150 * j) for j in range(3) for i in range(5)]
    s.slab(sh, pts, 60)
    for k, (x, y) in enumerate(pts):
        m = s.marks[k % 7]
        s.col(sh, x, y, None, s.size[m])
        u, v = (x + 46, y + 34) if led else (x + 32, y + 30)
        sh.path([S.rect(u - 13, v - 7, u + 13, v + 7)], w=0.5)
        sh.text(u, v, m, 9)
        if led:
            sh.line((x + 4, y), (u - 13, v - 7), 0.3)
    return {"count": 15, "exact": True, "judge": False}


@case
def the_only_mark_is_in_a_box_beside_the_column(s):
    return _boxed(s, False)


@case
def the_only_mark_is_in_a_box_on_a_leader(s):
    return _boxed(s, True)


# ── 16. two columns in one place ──────────────────────────────────────────

@case
def the_column_below_shifted_under_a_counted_one(s):
    sh, pts = base(s)
    x, y = pts[7]
    sh.path([S.rect(x + 3, y + 4, x + 33, y + 34)], fill=DARK, stroke=DARK)
    return {"count": 15, "exact": False, "judge": False}


# ── 17. a small slab inside its property line ─────────────────────────────

def test_a_property_line_round_a_plan_is_no_second_drawing(tmp_path):
    s = A.Set(5)
    S.plain(s)
    s.stories = {m: range(1) for m in s.marks}
    s.schedule()
    sh = s.plan(slab=False)
    sh.path([S.rect(300, 300, 1500, 1200)], w=0.6)
    s.slab(sh, [(700 + 150 * i, 600 + 150 * j) for j in range(2) for i in range(3)], 60)
    s.col(sh, 760, 680, None, (12, 24), "plain")                             # an outline with no answer in the plan: it opens its own proof
    res, _got, _j = C.run(s, tmp_path)
    proof = {p["proof"]: p for p in res["floors"]["FLOOR_2"]["certificate"]}
    assert proof[CERT.ONE_DRAWING]["held"], proof[CERT.ONE_DRAWING]["said"]
    assert not proof[CERT.NOTHING_LEFT_OUT]["held"]


def test_two_slabs_side_by_side_with_no_column_are_not_one_drawing(tmp_path):
    s = A.Set(6)
    S.plain(s)
    s.stories = {m: range(1) for m in s.marks}
    s.schedule()
    sh = s.plan(slab=False)
    for x in (400, 1300):
        s.slab(sh, [(x + 150 * i, 600 + 150 * j) for j in range(2) for i in range(3)], 60)
        s.col(sh, x + 60, 680, None, (12, 24), "plain")
    res, _got, _j = C.run(s, tmp_path)
    assert not CERT.floor_exact(res["floors"]["FLOOR_2"])
    assert not {p["proof"]: p for p in res["floors"]["FLOOR_2"]["certificate"]}[CERT.ONE_DRAWING]["held"]


@case
def a_column_below_under_a_speckled_one(s):
    """the ink in its outline is the counted column's own: it is named, and settled by what shows beside it"""
    s.ppi, s.style, s.size = 1.125, "speck", {m: (12, 24) for m in s.marks}
    s.schedule()
    sh = s.plan(slab=False)
    for x, y in big(s, sh, 4, 3)[:3]:
        sh.path([A.poly("rect", x, y, 13.5, 27, 30)], w=0.42)
    return {"count": 12, "exact": True, "judge": False}


@pytest.mark.parametrize("seed", range(2))
@pytest.mark.parametrize("name", list(CASES))
def test_exact_is_earned(tmp_path, name, seed, monkeypatch):
    monkeypatch.setitem(S.CASES, name, CASES[name])
    S.test_what_is_not_shown_is_not_said(tmp_path, name, seed)


# ── the certificate alone ─────────────────────────────────────────────────

LOOKS = [k for k in CERT.FACTS if k not in CERT.IS_ELSE]


def test_a_word_a_sign_a_wall_in_line_and_a_place_need_a_second_fact_that_says_what_it_is():
    for f in ("opening_words", "sheet_ref", "note_number", "opening", "wall_run", "leader", "bar", "title_block", "bar_words", "size"):
        assert not CERT.excluded([f, "size"]), f
        assert not CERT.excluded([f, "unfilled", "size", "other_fill", "outside", "apart", "against"]), f


def test_a_pair_settles_only_where_it_is_on_the_closed_list():
    for f, g in itertools.product(CERT.IS_ELSE, LOOKS):
        assert CERT.excluded([f, g]) == (g in CERT.PAIRS.get(f, ())), (f, g)


def test_what_is_written_in_a_column_never_settles_it():
    """adding the words of a bar, a level or a size turns nothing open into settled"""
    for n in (0, 1, 2):
        for facts in itertools.combinations([k for k in CERT.FACTS if k != "long"], n):
            if not CERT.excluded(facts):
                assert not CERT.excluded([*facts, "bar_words"]), facts


def test_every_place_and_word_on_the_page_says_whole_floor_or_not():
    for t in ("MATCH-LINE", "M.L.", "MATCH LN. S-103", "CONT. NEXT SHT", "FOR REST OF FLOOR SEE SHEET 103", "SYMMETRICAL ABOUT CENTER LINE", "SYM. ABT. C.L.",
              "REMAINDER OPPOSITE HAND", "PLAN CONTINUES ON S-103"):
        assert V.continues([{"text": t}]), t
    for t in ("CONT. #5@12", "CONTINUOUS EDGE ANGLE", "SLAB 8\" THK.", "TYP. SEE NOTES", "ML-1", "REST ON WALL", "MATCH EXISTING SLOPE", "C.J. CONT."):
        assert not V.continues([{"text": t}]), t


# ── what a person is shown ────────────────────────────────────────────────

def _page(named=(), left=(), count=5, held=True):
    cert = [CERT.proof(p, held or p != CERT.NOTHING_LEFT_OUT, "shown") for p in CERT.PROOFS]
    floor = {"level": "FLOOR_2", "count": count, "by_mark": {"C1": count}, "by_size": {"12X24": count}, "columns": [], "named": list(named), "left_out": list(left),
             "certificate": cert, "sheet": "S-102"}
    col = {"schedule_sheets": ["S-301"], "floors": {"FLOOR_2": floor}, "schedule_levels": {"FLOOR_2": ["C1"]}, "building_levels": ["FLOOR_2"], "skipped_sheets": [],
           "unread_schedules": []}
    got = EX.build([], structure_rows=[{"record_type": "structure_track", "track": "filed", "columns_by_mark": col}])
    p = PL.plain(got)
    text = re.sub(r"<[^>]+>", " ", re.sub(r"</(tr|li|p|h\d|div)>", "\n", re.sub(r"<style.*?</style>", "", PL.html(p), flags=re.S)))
    openpyxl = pytest.importorskip("openpyxl")
    book = "\n".join(" ".join(str(v) for v in r if v is not None) for ws in openpyxl.load_workbook(io.BytesIO(EX.write(got))) for r in ws.iter_rows(values_only=True))
    return p, text, book


KINDS = ("ends_here", "dashed", "bubble", "apart", "not_placed", "contradiction", "plain_marked", "plain_outline", "outline_without_mark", "wall_outline", "two_marks",
         "a_kind_nobody_wrote_words_for")


@pytest.mark.parametrize("open_", (True, False))
@pytest.mark.parametrize("kind", KINDS)
def test_everything_named_is_printed_with_its_place(kind, open_):
    n = {"kind": kind, "mark": "C7", "at": [720.0, 360.0], "size": "14x28 in", "why": "a reason of its own", "facts": [], "open": open_, "solid": True}
    _p, page, book = _page([n], held=not open_)
    for text in (page, book):
        assert re.search(r"C7.*10\.0 in from the left, 5\.0 in from the top", text), (kind, text[-600:])


def test_a_floor_whose_number_is_in_the_total_is_not_called_left_out_of_it():
    n = {"kind": "outline_without_mark", "mark": None, "at": [720.0, 360.0], "size": "14x28 in", "why": "carries no mark", "facts": [], "open": True, "solid": True}
    p, page, book = _page([n], held=False)
    for text in (page, book):
        assert "in the numbers, but there may be more" in text.lower()
        for head in ("Not in these totals", "NOT in the numbers"):
            for part in text.split(head)[1:]:
                assert "14x28 in" not in part.split("Appendix")[0].split("In the numbers")[0], part[:300]
    assert "No items are counted" not in page and "at least" in page.split("Not checked")[1]
    assert not p.left_out() and p.may_be_more()


def test_a_mark_the_schedule_ends_below_is_not_said_to_be_scheduled_here(tmp_path):
    s = A.Set(11)
    S.plain(s)
    s.stories = {m: range(4) for m in s.marks}
    s.stories["C7"] = range(1)                                               # it stops under the 2nd floor
    s.schedule()
    sh = s.plan(slab=False)
    pts = [(300 + 150 * i, 300 + 150 * j) for j in range(3) for i in range(4)]
    s.slab(sh, pts, 60)
    for k, p in enumerate(pts):
        s.col(sh, *p, s.marks[k % 6])
    sh.path([S.rect(1200, 380, 1242, 432)])                                  # an outline with no answer
    res, got, _j = C.run(s, tmp_path)
    f = res["floors"]["FLOOR_2"]
    held = {p["proof"]: p["held"] for p in f["certificate"]}
    said = " | ".join(r.reason for r in got.refused)
    assert held[CERT.SCHEDULE_AGREES] and not held[CERT.NOTHING_LEFT_OUT]
    assert "has it at this floor" not in said and "ends C7 below" in said, said


# ── what a clean drawing earns by a second fact of its own ────────────────

def _cells(n, x=100.0, d=14.25, w=49.5):
    out = []
    for i in range(n):
        b = (x, 50 + d * i, x + w, 50 + d * (i + 1))
        out.append({"box": b, "polygon": [(b[0], b[1]), (b[2], b[1]), (b[2], b[3]), (b[0], b[3])], "sides": (d, w)})
    return out


@pytest.mark.parametrize("x", (100.0, 100.75, 103.5, 1005.25))
def test_a_row_of_like_spaces_is_counted_whole(x):
    cs = _cells(5, x)
    INK._rows(cs)
    assert [c["row"] for c in cs] == [5] * 5


def test_a_flight_of_treads_is_told_by_its_lines_where_a_break_parts_the_spaces():
    lines = [(100.0, 50 + 14.25 * i, 149.5, 50 + 14.25 * i) for i in range(8)]
    lines[3] = (120.0, lines[3][1], 149.5, lines[3][1])                      # broken off at the break line
    box = _cells(8)[5]["box"]
    assert CM._in_a_run(box, np.array(lines))
    assert not CM._in_a_run(box, np.array(lines[4:]))                        # four lines are no flight
    assert not CM._in_a_run(box, np.array([(20.0, y, 900.0, y) for _x, y, _u, _v in lines]))      # lines of other things run on past
    assert not CM._in_a_run(box, np.array([(100.0, y, 149.5, y) for y in (50, 80, 121.25, 135.5, 160)]))


def test_the_needle_of_a_north_arrow_may_be_an_arrow_head_as_large_as_its_circle():
    sh = {"box": (100.0, 100.0, 160.0, 160.0), "sides": (60.0, 60.0)}
    tip, a, b = (130.0, 100.0), (109.0, 151.0), (151.0, 151.0)
    assert CM._needle(sh, np.array([(*tip, *a), (*b, *tip)]), [])
    assert not CM._needle(sh, np.array([(*tip, *a)]), [])
    assert not CM._needle(sh, np.array([(100.0, 130.0, 133.0, 157.0), (100.0, 130.0, 140.0, 152.0)]), [])      # two strokes to one side


def test_a_title_block_is_told_by_the_sheets_that_hold_no_plan(tmp_path):
    """large boxes of the printed form stand in no scale's column sizes on a sheet of notes: it still shows them"""
    s = A.Set(9)
    S.plain(s)
    s.ppi = 1.5
    s.schedule()
    form = [S.rect(1600, 900 + 60 * i, 1744, 918 + 60 * i) for i in range(3)]
    sh = s.plan(slab=False)
    big(s, sh)
    sh.path(form)
    notes = s.plan("S-001", "GENERAL NOTES", scale=False, slab=False)
    notes.path(form)
    for i in range(8):
        notes.text(200, 300 + 20 * i, f"NOTE {i} ALL WORK AS THE CODE SAYS")
    res, _got, _j = C.run(s, tmp_path)
    f = res["floors"]["FLOOR_2"]
    near = [n for n in f["named"] if n["open"] and n.get("at") and n["at"][0] > 1590]
    assert not near and f["count"] == 15, near


def test_a_section_mark_is_told_by_its_sheet_and_by_its_halves():
    sh = {"box": (100.0, 100.0, 140.0, 140.0), "sides": (40.0, 40.0)}
    texts, across = [("4", (120.0, 110.0)), ("S-301", (120.0, 130.0))], np.array([(100.0, 120.0, 140.0, 120.0)])
    assert CM._halved(sh, texts, across)
    assert not CM._halved(sh, texts, np.array([(100.0, 120.0, 115.0, 120.0)])) and not CM._halved(sh, [("4", (120.0, 110.0)), ("2", (128.0, 111.0))], across)
    assert CERT.excluded(["sheet_ref", "halved"]) and not CERT.excluded(["sheet_ref", "size", "shape"])


def test_the_number_of_a_drawing_stands_before_its_title_and_its_scale():
    sh, title, scale = {"box": (100.0, 100.0, 128.0, 128.0), "sides": (28.0, 28.0)}, {"box": (133.0, 95.0, 340.0, 113.0)}, (133.0, 117.0, 230.0, 129.0)
    assert CM._title_sign(sh, [title], [scale])
    assert not CM._title_sign(sh, [title], []) and not CM._title_sign(sh, [], [scale])
    assert not CM._title_sign(sh, [{"box": (180.0, 95.0, 340.0, 113.0)}], [(180.0, 117.0, 230.0, 129.0)])
    assert not CERT.excluded(["title_sign", "shape", "size", "unfilled"]) and CERT.excluded(["title_sign", "note_number"])


def test_a_length_of_a_wall_has_no_end_where_only_another_line_crosses_it():
    b, wall = (100.0, 100.0, 113.5, 140.0), (100.0, 99.0, 113.5, 240.0)
    crossing, own = (20.0, 140.0, 300.0, 140.0), (100.0, 140.0, 113.5, 140.0)
    assert CM._no_end(b, [wall], np.array([crossing]))
    assert not CM._no_end(b, [wall], np.array([crossing, own]))              # an outline ends there: it may be a column flush in the wall
    assert not CM._no_end(b, [b], np.array([crossing]))                      # and where the wall stops, it is the end of something
    assert not CM._no_end(b, [wall], np.array([(20.0, 170.0, 300.0, 170.0)]))
    assert not CERT.excluded(["no_end", "size", "other_fill"]) and not CERT.excluded(["wall_run", "size"])


def test_a_column_that_shares_no_space_of_the_slab_is_not_shown_to_be_in_it():
    slabs = V.Slabs.__new__(V.Slabs)
    slabs.touch, slabs.lone = [{0, 1, 2, 3}, {3, 4}, {5}], []
    assert slabs.by_themselves([1] * 6) == [5]
    slabs.lone = [{5}]                                                        # one closed space: a bay, or the open corner of the plan
    assert slabs.by_themselves([1] * 6) == [5]
    slabs.lone = [{5}, {0, 1}, {3}]                                           # the slab is cut into bays
    assert slabs.by_themselves([1] * 6) == []
    slabs.lone = []
    slabs.touch = [{0, 1, 2, 3}, {3, 4}, {4, 5}]
    assert slabs.by_themselves([1] * 6) == []
    slabs.touch = [{0}, {1}, {2}]
    assert slabs.by_themselves([1] * 3) == []                                 # three alone: which one is the plan is asked elsewhere
