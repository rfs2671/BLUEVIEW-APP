"""What a proof has to be shown by. Invented sheets only, each with one ordinary way of drawing that once let a proof pass that did not hold,
or cost an ordinary clean drawing its number for a reason that was not true.

A case returns what must be said: "exact" True or False for each floor, a "most" the number may be, words that must or must not be said."""

from __future__ import annotations

import math

import pytest

fitz = pytest.importorskip("fitz")

from tests import test_columns_by_mark_any as A  # noqa: E402
from tests import test_columns_certificate as C  # noqa: E402
from lib import plan_column_certificate as CERT  # noqa: E402
from lib import plan_column_ink as INK  # noqa: E402
from lib import plan_column_views as V  # noqa: E402
from lib import plan_columns_by_mark as CM  # noqa: E402

FLOOR = C.FLOOR
CASES = {}


def case(f):
    CASES[f.__name__] = f
    return f


def unique(s, n=24):
    """One mark for each place, as on a set that numbers its columns."""
    sizes = [(12, 24), (14, 28), (16, 16), (18, 30), (12, 36)]
    s.marks = [f"C{i}" for i in range(1, n + 1)]
    s.size = {m: sizes[i % 5] for i, m in enumerate(s.marks)}
    s.stories = {m: range(4) for m in s.marks}


def marked(s, where):
    """One clean plan of twelve columns with their marks beside them or on leaders."""
    s.schedule()
    C.grid(s, s.plan(title=FLOOR, slab=False), 250, 250, 4, 3, where=where)


def two(s, first, second, link=None, dx=720, h=14, same=True, real=False, title=FLOOR, under=True):
    """Two plans side by side, each a slab with its beams and its own title, and something ordinary that runs from one to the other."""
    s.schedule()
    sh = s.plan(title=title, slab=False)
    C.grid(s, sh, 250, 300, 4, 3)
    if same:
        C.grid(s, sh, 250 + dx, 300, 4, 3, real=real)
    else:
        for j in range(3):
            for i in range(4):
                s.col(sh, 250 + dx + 150 * i, 300 + 150 * j, s.marks[(i + 2 * j + 1) % len(s.marks)], real=real)
        s.slab(sh, [(250 + dx + 150 * i, 300 + 150 * j) for j in range(3) for i in range(4)], 60)
    x1, x2 = 760, 190 + dx
    if link == "dimension":
        sh.line((190, 230), (x2 + 570, 230), 0.3)
        for x in (250, 700, 250 + dx, 700 + dx):
            sh.line((x, 226), (x, 252), 0.3)
    elif link == "grid":
        for j in range(3):
            sh.line((x1 - 5, 300 + 150 * j), (x2 + 20, 300 + 150 * j), 0.25)
    elif link == "section":
        sh.pg.draw_line(sh.p(150, 390), sh.p(x2 + 620, 390), width=0.6, color=(0, 0, 0), dashes="[12 3 2 3] 0")
    elif link == "frame":
        mid = (x1 + x2) / 2
        sh.path([[(180, 225), (mid, 225), (mid, 760), (180, 760)]])
        sh.path([[(mid, 225), (x2 + 590, 225), (x2 + 590, 760), (mid, 760)]])
    for x, t in ((475, first), (475 + dx, second)):
        if t:
            b = sh.text(x, 700, t, h)
            if under:
                sh.line((b[0], b[3] + 2), (b[2], b[3] + 2), 0.6)
    return sh


# ── one drawing ───────────────────────────────────────────────────────────

for _link in ("dimension", "grid", "section", "frame"):
    def _twice(s, link=_link):
        two(s, "BOTTOM BARS", "TOP BARS", link)
        return {"most": 12, "exact": False}

    def _other(s, link=_link):
        two(s, FLOOR, s.rng.choice(["PODIUM SLAB", "LOW ROOF", "MEZZANINE FRAMING"]), link, same=False)
        return {"most": 12, "exact": False, "count": 12}
    CASES[f"the_same_floor_twice_joined_by_a_{_link}"] = _twice
    CASES[f"another_plan_joined_by_a_{_link}"] = _other


@case
def three_prints_of_one_floor(s):
    two(s, None, None)
    sh = s.last
    C.grid(s, sh, 1690, 300, 4, 3, real=False)
    return {"most": 12, "exact": False}


@case
def a_detail_called_out(s):
    unique(s)
    sh, pts = C.one_plan(s, 5, 3)
    s.col(sh, 1300, 400, s.marks[2], real=False)
    sh.path([[(1260, 360), (1340, 360), (1340, 440), (1260, 440)]])
    sh.circle(550, 250, 26)
    sh.line((576, 250), (1260, 400), 0.6)
    sh.text(1300, 470, "DETAIL 3", 12)
    return {"most": 15, "exact": False}


@case
def a_bay_called_out(s):
    sh, pts = C.one_plan(s, 5, 3)
    C.grid(s, sh, 1300, 300, 2, 2, 110, real=False)
    sh.circle(550, 250, 26)
    sh.line((576, 250), (1240, 300), 0.6)
    b = sh.text(1355, 500, s.rng.choice(["STAIR A", "TYPICAL BAY", "ELEVATOR PIT"]), 12)
    sh.line((b[0], b[3] + 2), (b[2], b[3] + 2), 0.6)
    return {"most": 15, "exact": False}


@case
def a_mark_twice_where_marks_are_places(s):
    unique(s)
    sh, _pts = C.one_plan(s, 5, 3)
    s.col(sh, 325, 325, s.marks[7], real=False)
    return {"most": 15, "exact": False}


@case
def a_sample_in_a_ruled_list(s):
    sh, _pts = C.one_plan(s, 5, 3)
    x, y = 930, 240
    for i in range(8):
        sh.path([[(x, y + 26 * i), (x + 240, y + 26 * i), (x + 240, y + 26 * i + 26), (x, y + 26 * i + 26)]], w=0.4)
        if i == 6:
            s.col(sh, x + 40, y + 26 * i + 13, s.marks[0], (12, 12), real=False)
        C.beside(sh, x + 80, y + 26 * i + 13, "CONCRETE COLUMN, SEE SCHEDULE" if i == 6 else "SLAB STEP", 7)
    return {"most": 15, "exact": False}


@case
def half_the_floor_with_a_match_line(s):
    sh, _pts = C.one_plan(s, 5, 3)
    sh.line((930, 150), (930, 700), 1.2, dashes="[20 4 4 4] 0")
    sh.text(1050, 200, s.rng.choice(["MATCH LINE - SEE S-109", "MATCHLINE SEE DWG S-109 FOR CONTINUATION", "FOR CONTINUATION SEE S-109"]), 9)
    return {"exact": False}


@case
def the_other_half_on_a_sheet_that_names_no_floor(s):
    s.schedule()
    C.grid(s, s.plan(slab=False), 250, 250, 5, 3)
    s.truth["S-102"], keep = [], s.truth["S-102"]
    sh = s.plan("S-103", s.rng.choice(["EAST WING FRAMING PLAN", "FRAMING PLAN - PART 2"]), slab=False)
    C.grid(s, sh, 250, 250, 5, 3)
    b = sh.text(550, 700, FLOOR, 14)
    sh.line((b[0], b[3] + 2), (b[2], b[3] + 2), 0.6)
    s.truth["S-102"] = keep + s.truth.pop("S-103")
    return {"exact": False, "judge": False}


@case
def two_floors_named_in_short(s):
    s.title = "2ND & 3RD FLOOR FRAMING PLAN"
    C.two_views(s, "2ND FL.", "3RD FL.")
    return {"most": 8, "exact": False}


@case
def a_larger_plan_that_is_not_the_floor(s):
    s.schedule()
    sh = s.plan(slab=False)
    C.grid(s, sh, 250, 300, 3, 2)
    C.grid(s, sh, 1000, 300, 4, 3, real=False)
    b = sh.text(1225, 700, s.rng.choice(["PODIUM SLAB", "LOW ROOF", "TERRACE FRAMING"]), 14)
    sh.line((b[0], b[3] + 2), (b[2], b[3] + 2), 0.6)
    return {"most": 6, "exact": False, "count": 6}


# ── nothing left out ──────────────────────────────────────────────────────

@case
def an_unmarked_column_of_crossing_strokes(s):
    """its four sides are four lines whose ends run a hair past each corner, in one path with others"""
    s.style = "dark"
    sh, _pts = C.one_plan(s)
    a, b = (v * s.ppi / 2 for v in (14, 28))
    x, y, e = 325, 325, 0.9
    for p, q in (((x - a - e, y - b), (x + a + e, y - b)), ((x - a - e, y + b), (x + a + e, y + b)), ((x - a, y - b - e), (x - a, y + b + e)),
                 ((x + a, y - b - e), (x + a, y + b + e))):
        sh.line(p, q, 0.8)
    s.truth["S-102"].append(dict(at=[(x, y)], m=None, evident=True, marked=False, style="open", kind="four crossing strokes", size=(14, 28), shape="rect", half=20))
    return {"exact": False}


def _strokes_in(s, sh, x, y, w, h, ang, gap=3.0, edge=True):
    a, b = w * s.ppi, h * s.ppi
    if edge:
        sh.path([[(x - a / 2, y - b / 2), (x + a / 2, y - b / 2), (x + a / 2, y + b / 2), (x - a / 2, y + b / 2)]])
    n = int((a if ang == 90 else b) / gap)
    for k in range(1, n):
        if ang == 90:
            sh.line((x - a / 2 + k * gap, y - b / 2), (x - a / 2 + k * gap, y + b / 2), 0.3)
        else:
            sh.line((x - a / 2, y - b / 2 + k * gap), (x + a / 2, y - b / 2 + k * gap), 0.3)
    s.truth[sh.sn].append(dict(at=[(x, y)], m=None, evident=True, marked=False, style="hatched", kind=f"hatched at {ang}", size=(w, h), shape="rect", half=20))


@case
def a_blade_hatched_square_to_its_sides(s):
    s.ppi = 1.125
    sh, _pts = C.one_plan(s)
    _strokes_in(s, sh, 325, 325, 14, 74, 0)
    return {"exact": False}


@case
def a_hatched_column_with_no_outline(s):
    s.ppi = 1.5
    sh, _pts = C.one_plan(s)
    _strokes_in(s, sh, 325, 325, 16, 28, 0, edge=False)
    return {"exact": False}


@case
def a_solid_blade_of_nine_feet(s):
    s.ppi = 0.75
    sh, _pts = C.one_plan(s)
    s.col(sh, 325, 325, None, (12, 108), kind="solid, nine feet", style="dark", ang=0)
    return {"exact": False}


@case
def a_light_grey_column(s):
    s.style = "dark"
    sh, _pts = C.one_plan(s)
    a, b = (v * s.ppi / 2 for v in (14, 28))
    sh.path([[(325 - a, 325 - b), (325 + a, 325 - b), (325 + a, 325 + b), (325 - a, 325 + b)]], stroke=None, fill=(0.86,) * 3)
    s.truth["S-102"].append(dict(at=[(325, 325)], m=None, evident=True, marked=False, style="light", kind="light grey", size=(14, 28), shape="rect", half=20))
    return {"exact": False}


@case
def an_empty_column_to_stay(s):
    """not filled and of no scheduled size: one weak fact said twice"""
    s.style = "dark"
    sh, _pts = C.one_plan(s)
    a, b = 20 * s.ppi / 2, 20 * s.ppi / 2
    sh.path([[(325 - a, 325 - b), (325 + a, 325 - b), (325 + a, 325 + b), (325 - a, 325 + b)]])
    C.beside(sh, 325 + a + 4, 325, "EXIST. COL.", 8)
    s.truth["S-102"].append(dict(at=[(325, 325)], m=None, evident=True, marked=False, style="empty", kind="an existing column", size=(20, 20), shape="rect", half=20))
    return {"exact": False}


@case
def an_opening_with_its_cross(s):
    s.style = "dark"
    sh, pts = C.one_plan(s)
    sh.path([[(300, 300), (340, 300), (340, 340), (300, 340)]])
    sh.line((300, 300), (340, 340), 0.3)
    sh.line((340, 300), (300, 340), 0.3)
    return {"exact": False, "count": 20}                                     # a cross alone may be a column of another floor: it is named


@case
def an_opening_with_its_cross_and_its_word(s):
    s.style = "dark"
    sh, pts = C.one_plan(s)
    sh.path([[(300, 300), (340, 300), (340, 340), (300, 340)]])
    sh.line((300, 300), (340, 340), 0.3)
    sh.line((340, 300), (300, 340), 0.3)
    sh.text(320, 311, "OPNG", 5)
    return {"exact": True, "count": 20}


@case
def a_solid_column_in_a_marked_footing(s):
    s.ppi, s.style = 1.125, "dark"
    sh, _pts = C.one_plan(s)
    sh.path([[(300, 296), (350, 296), (350, 354), (300, 354)]])
    sh.text(307, 303, "F1", 6)
    s.col(sh, 326, 328, None, (12, 24), kind="in a footing", style="dark")
    return {"exact": False}


# ── never too high ────────────────────────────────────────────────────────

@case
def a_hatched_pad_with_a_mark(s):
    """a filled pad of no scheduled size with a mark in it is no column by its mark alone"""
    s.ppi, s.style = 1.125, "dark"
    s.size = {m: (12, 24) for m in s.marks}
    sh, _pts = C.one_plan(s)
    s.col(sh, 325, 325, s.marks[1], (56, 60), real=False, style="dark")
    return {"most": 20, "exact": False}


@case
def the_column_below_hatched_beside_the_one_above(s):
    """a column that steps sideways: solid above, hatched below, one mark on both"""
    s.ppi, s.style = 1.125, "dark"
    s.size = {m: (14, 28) for m in s.marks}
    sh, pts = C.one_plan(s)
    x, y = pts[6]
    s.col(sh, x + 45, y + 40, s.marks[6 % len(s.marks)], real=False, style="speck")
    return {"most": 20, "exact": False}


@case
def a_mark_with_the_word_below(s):
    s.ppi = 1.125
    sh, _pts = C.one_plan(s)
    s.col(sh, 325, 325, None, s.size[s.marks[1]], real=False)
    h = max(s.size[s.marks[1]]) * s.ppi / 2
    C.beside(sh, 325 + h + 4, 325, f"{s.marks[1]} (BELOW)", 8)
    return {"most": 20, "exact": False}


# ── clean drawings earn it, and a reason is true ──────────────────────────

@case
def marks_beside_filled_columns(s):
    s.style, s.ppi = "dark", 0.75
    unique(s, 12)
    marked(s, "beside")
    return {"exact": True, "count": 12}


@case
def a_typical_plan_whose_title_wraps(s):
    s.schedule()
    title = "2ND THRU 3RD FLOOR FRAMING PLAN"
    sh = s.plan(title=title, slab=False)
    C.grid(s, sh, 250, 250, 5, 3)
    b = sh.text(550, 700, title, 14)
    sh.line((b[0], b[3] + 2), (b[2], b[3] + 2), 0.6)
    for i, t in enumerate(("2ND THRU 3RD", "FLOOR FRAMING", "PLAN")):
        sh.text(2450, 1500 + 22 * i, t, 18)
    return {"exact": True, "count": 15, "judge": False}


@case
def a_column_that_ends_below_and_is_not_drawn(s):
    s.stories[s.marks[-1]] = range(1)
    s.schedule()
    sh = s.plan(slab=False)
    pts = [(250 + 150 * i, 250 + 150 * j) for j in range(3) for i in range(5)]
    s.slab(sh, pts, 60)
    for k, p in enumerate(pts):
        s.col(sh, *p, s.marks[k % (len(s.marks) - 1)])
    return {"exact": True, "count": 15}


@case
def columns_marked_on_leaders(s):
    s.style, s.ppi = "plain", 1.125
    unique(s, 12)
    marked(s, "leader")
    return {"count": 12}


@case
def an_unmarked_plain_column_where_two_lines_cross_it(s):
    """the lines part it in four, and it is still one outline with no answer"""
    s.style = "plain"
    s.schedule()
    sh = s.plan(title=FLOOR, slab=False)
    pts = C.grid(s, sh, 250, 250, 5, 3)
    x, y = pts[-1][0] + 150, pts[-1][1]
    s.slab(sh, [(x, y - 150), (x, y)], 60)
    s.col(sh, x, y, None, (18, 30))
    return {"exact": False, "most": 16}


@case
def a_plain_outline_with_its_own_size_written_in_it(s):
    """a size is what a column carries: it does not speak against one"""
    s.style = "dark"
    s.schedule()
    sh = s.plan(slab=False)
    pts = C.grid(s, sh, 250, 250, 5, 3)
    x, y = pts[-1][0] + 150, pts[-1][1]
    s.slab(sh, [*pts, (x, y)], 60)
    s.col(sh, x, y, None, (17, 28), style="plain", txt="17x28", kind="its size in it")
    return {"exact": False, "most": 15}


@case
def three_slanted_strokes_cut_to_one_box(s):
    """a small column drawn by its hatch alone, with no line round it"""
    s.schedule()
    sh = s.plan(slab=False)
    pts = C.grid(s, sh, 250, 250, 5, 3)
    x, y = pts[-1][0] + 150, pts[-1][1]
    s.slab(sh, [*pts, (x, y)], 60)
    for k in (-1, 0, 1):                                                  # the box is 10 by 18, the strokes 6 apart
        at = [(a, a + 6 * k) for a in (-5, 5) if abs(a + 6 * k) <= 9] + [(b - 6 * k, b) for b in (-9, 9) if abs(b - 6 * k) < 5]
        sh.line(*[(x + a, y + b) for a, b in at], 0.2)
    s.truth["S-102"].append(dict(at=[(x, y)], m=None, evident=True, marked=False, style="hatched", kind="three strokes", size=(10, 18), shape="rect", half=12))
    return {"exact": False, "most": 15}


@pytest.mark.parametrize("seed", range(2))
@pytest.mark.parametrize("name", list(CASES))
def test_a_proof_holds_only_where_it_is_shown(tmp_path, name, seed):
    s = A.Set(A.name_number(name) * 100 + seed)
    plan = s.plan

    def keep(*a, **k):
        s.last = plan(*a, **k)
        return s.last
    s.plan = keep
    want = CASES[name](s)
    res, _got, (shown, drawn, _exact, fails, said) = C.run(s, tmp_path)
    if want.get("judge", True):
        assert not fails, (shown, drawn, said)
    f = res["floors"]["FLOOR_2"]
    assert (f["count"] or 0) <= want.get("most", 10 ** 6), (f["count"], said)
    if "exact" in want:
        assert CERT.floor_exact(f) == want["exact"], (f["count"], [p for p in f["certificate"] if not p["held"]], [n for n in f["named"] if n["open"]])
    if "count" in want:
        assert f["count"] == want["count"], (f["count"], said)


# ── the parts, each alone ─────────────────────────────────────────────────

def test_a_plain_outline_of_an_odd_size_is_one_weak_fact():
    assert not CERT.excluded(["unfilled", "size"]) and not CERT.excluded(["unfilled", "shape"]) and not CERT.excluded(["size", "shape"])
    # a cross and a place say it may be no column; none says what else it is
    assert not CERT.excluded(["unfilled", "crossed"]) and not CERT.excluded(["size", "outside"])
    # nor is a sign or a place proven by a difference: it takes a second fact that says the same
    assert not CERT.excluded(["unfilled", "opening"]) and not CERT.excluded(["size", "title_block"])
    assert CERT.excluded(["opening", "opening_words"]) and CERT.excluded(["elsewhere", "title_block"])
    assert "rising_only" not in CERT.FACTS


@pytest.mark.parametrize("title, levels", [("2ND FL.", ("FLOOR_2",)), ("3RD FLR FRAMING PLAN", ("FLOOR_3",)), ("2ND & 3RD FL. PLAN", ("FLOOR_2", "FLOOR_3")),
                                           ("2ND FLOOR FRAMING PLAN", ("FLOOR_2",)), ("SLAB AT FL. LINE", ()), ("ROOF FRAMING PLAN", ("ROOF",))])
def test_short_words_for_a_floor_are_read(title, levels):
    assert CM.levels_of(title) == levels


def test_a_load_row_is_no_storey():
    words = []
    marks = ["C1", "C2", "C3", "C4"]
    for i, m in enumerate(marks):
        words.append((m, 200 + 80 * i, 100))
    for j, (lab, row) in enumerate((("3RD FLOOR", ["12X24"] * 4), ("2ND FLOOR", ["12X24"] * 4), ("1ST FLOOR", ["14X28"] * 4),
                                    ("FOUNDATION", ["410", "385", "512", "498"]))):
        words.append((lab, 100, 140 + 40 * j))
        words += [(t, 200 + 80 * i, 140 + 40 * j) for i, t in enumerate(row)]
    boxes = [(t, (x - 3.0 * len(t), y - 4.0, x + 3.0 * len(t), y + 4.0)) for t, x, y in words]
    got = CM._read_oriented(boxes, [], False)
    assert got["levels"] == ["FLOOR_1", "FLOOR_2", "FLOOR_3"] and not got["gaps"]
    assert all("FOUNDATION" not in row for row in got["cells"].values())


def test_no_mark_is_both_placed_and_absent(tmp_path):
    """a plain outline carries the mark, on a set that fills its columns: one statement, at its place"""
    s = A.Set(31)
    s.style, s.ppi = "dark", 1.125
    unique(s, 13)
    s.schedule()
    for sn, title in (("S-102", FLOOR), ("S-103", "3RD FLOOR FRAMING PLAN")):
        sh = s.plan(sn, title, slab=False)
        C.grid(s, sh, 250, 250, 4, 3)
        s.col(sh, 325, 325, s.marks[12], (14, 28), style="plain", real=False)
    res, _got, _j = C.run(s, tmp_path)
    for f in res["floors"].values():
        said = [n for n in f["named"] if n.get("mark") == "C13"]
        assert len(said) == 1 and said[0]["at"], said


def test_a_single_gap_in_a_side_is_a_joint_and_not_a_broken_line():
    def box(top):
        h = [(10.0, a, b) for a, b in top] + [(50.0, 10.0, 40.0)]
        v = [(10.0, 10.0, 50.0), (40.0, 10.0, 50.0)]
        return CM._segment_box(h, v, 25.0, 30.0, 1.5)
    assert box([(10.0, 22.0), (25.0, 40.0)])["dashed"] is False
    # one gap in each of two sides: a line passes through, or, right in the middle of both, a long dash falls so
    for a, b, broken in ((36.0, 41.0, False), (27.5, 32.5, True)):
        got = CM._segment_box([(10.0, 10.0, 40.0), (50.0, 10.0, 40.0)], [(x, *p) for x in (10.0, 40.0) for p in ((10.0, a), (b, 50.0))], 25.0, 30.0, 1.5)
        assert got["dashed"] is broken
    dash = [(10.0 + 6 * k, 14.0 + 6 * k) for k in range(5)]
    h = [(y, a, b) for y in (10.0, 50.0) for a, b in dash]
    v = [(x, a, a + 4.0) for x in (10.0, 40.0) for a in (10.0, 16.0, 22.0, 28.0, 34.0, 40.0, 46.0)]
    assert CM._segment_box(h, v, 25.0, 30.0, 1.5)["dashed"] is True


def test_four_lines_that_cross_have_no_size():
    h = [(10.0, -40.0, 90.0), (50.0, -40.0, 90.0)]
    v = [(10.0, -40.0, 90.0), (40.0, -40.0, 90.0)]
    assert CM._segment_box(h, v, 25.0, 30.0, 1.5) is None


def test_a_line_or_a_dimension_joins_no_two_slabs():
    def slab(x):
        q = [(x, 100), (x + 300, 100), (x + 300, 400), (x, 400)]
        return [(q[k], q[(k + 1) % 4]) for k in range(4)]
    cols = [(x + dx - 6, y - 6, x + dx + 6, y + 6) for x in (100, 500) for dx in (80, 220) for y in (180, 320)]
    lines = [((90, 90), (810, 90)), ((120, 85), (120, 110)), ((780, 85), (780, 110)), ((40, 250), (860, 250))]
    lines += [((60, y), (840, y)) for y in (180, 320)]
    got = V.Slabs(slab(100) + slab(500) + lines, 900, 600, cols)
    at = [got.of(b) for b in cols]
    assert len(set(at[:4])) == 1 and len(set(at[4:])) == 1 and at[0] != at[4] and 0 not in at


def test_strokes_side_by_side_are_a_fill_whatever_their_direction():
    class Page:
        width, height, drawings, directed_word_boxes, word_boxes = 300.0, 300.0, [], [], []
    page = Page()

    def line(a, b):
        return {"items": [("l", a, b)], "rect": (min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])), "width": 0.3, "colour": (0, 0, 0),
                "filled": False}
    box = [(100, 100), (120, 100), (120, 140), (100, 140)]
    page.drawings = [line(box[k], box[(k + 1) % 4]) for k in range(4)] + [line((100, 100 + 4 * k), (120, 100 + 4 * k)) for k in range(1, 10)]
    ink = INK.Ink(page)
    got = [s for s in INK.raw_shapes(ink) if all(abs(a - b) <= 1.0 for a, b in zip(s["box"], (100, 100, 120, 140)))]
    assert got and got[0]["hatched"] and not math.isnan(got[0]["sides"][0])


@pytest.mark.parametrize("what", ["an L with a hatch ending at its corners", "a ring of short lines"])
def test_strokes_of_one_pen_close_their_own_outline(what):
    class Page:
        width, height, drawings, directed_word_boxes, word_boxes = 300.0, 300.0, [], [], []

    def line(a, b, w):
        return {"items": [("l", a, b)], "rect": (min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])), "width": w, "colour": (0, 0, 0),
                "filled": False}
    page = Page()
    if what.startswith("an L"):
        pts = [(100, 100), (115, 100), (115, 125), (140, 125), (140, 140), (100, 140)]
        want = (100, 100, 140, 140)
        page.drawings = [line((x, 100), (100, 100 + x - 100), 0.2) for x in (105, 110, 115)] + [line((100, 140 - k), (100 + k, 140), 0.2) for k in (5, 10, 15)]
        page.drawings += [line((115, 125), (100, 140), 0.2), line((140, 125), (125, 140), 0.2)]
    else:
        pts = [(120 + 11 * math.cos(math.pi * k / 12), 120 + 11 * math.sin(math.pi * k / 12)) for k in range(24)]
        want = (109, 109, 131, 131)
    page.drawings += [line(pts[k - 1], pts[k], 0.7) for k in range(len(pts))]
    got = [s for s in INK.raw_shapes(INK.Ink(page)) if all(abs(a - b) <= 0.6 for a, b in zip(s["box"], want))]
    assert len(got) == 1


def test_what_the_outline_reader_leaves_out_is_said_with_size_place_and_the_reason_measured():
    """an outline drawn whole is never said to be drawn broken"""
    from tests import test_columns_by_mark_takeoff as T

    def row(size, cover, x):
        (r,) = T.member("ROOF", sheet="S-205", drawn_as="below", n=1, size_in=size, outline_cover=cover)
        return dict(r, polygon_s=[[x, 72], [x + 20, 72], [x + 20, 92], [x, 92]], evidence={"hatch_strokes": 9})
    rows = [row("12x24", 0.7, 100), row("12x24", 0.7, 300), row("14x28", 0.7, 500), row("16x16", 1.0, 700)]
    _p, _rows, page = T.read(T.track(schedule_sheets=[]), *T.member("ROOF", sheet="S-205", n=2), *rows)
    assert "3 outlines on S-205 drawn broken and hatched" in page and "2 at 12x24 in" in page and "1 at 14x28 in" in page
    assert "1 outline on S-205 hatched inside a whole outline" in page and "1 at 16x16 in (on the sheet 9.9 in from the left" in page
