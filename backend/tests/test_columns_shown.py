"""What has to be SHOWN before a number of columns is said to be whole. Invented sheets only, each with one ordinary habit of a drafting
office that once let a proof pass that did not hold, or cost an ordinary clean drawing its number.

A case returns what must hold on the 2nd floor: "exact", "count", "most" the number may be, "open" a list of places where something must be
named and left open, "gone" words no reason may say, "says" words one of them must."""

from __future__ import annotations

import math
import re

import pytest

fitz = pytest.importorskip("fitz")

from tests import test_columns_by_mark_any as A  # noqa: E402
from tests import test_columns_certificate as C  # noqa: E402
from tests import test_columns_proofs as P  # noqa: E402
from lib import plan_column_certificate as CERT  # noqa: E402
from lib import plan_column_views as V  # noqa: E402
from lib import plan_columns_by_mark as CM  # noqa: E402
from lib import plan_takeoff_export as EX  # noqa: E402
from lib import plan_takeoff_plain as PL  # noqa: E402

FLOOR = C.FLOOR
CASES = {}


def case(f):
    CASES[f.__name__] = f
    return f


def under(sh, x, y, t, h=14):
    """The title of a drawing, with its line under it."""
    b = sh.text(x, y, t, h)
    sh.line((b[0], b[3] + 2), (b[2], b[3] + 2), 0.6)


def rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def plain(s, ppi=1.125):
    """A quiet set: one way of filling, one scale, a lettered mark."""
    s.ppi, s.style, s.rot = ppi, "dark", 0
    s.marks = [f"C{i}" for i in range(1, 8)]
    s.size = {m: z for m, z in zip(s.marks, [(12, 24), (14, 28), (16, 16), (18, 30), (12, 36), (12, 24), (14, 28)])}
    s.stories = {m: range(4) for m in s.marks}


def bubbles(s, sh, x0, y0, nx, ny, d=150, more=0, first="1"):
    """Labelled grid lines through a plan of nx by ny columns, `more` of them past its last column."""
    for i in range(nx + more):
        x = x0 + d * i
        sh.line((x, y0 - 110), (x, y0 + d * (ny - 1) + (40 if i < nx else -40)), 0.25)
        sh.circle(x, y0 - 122, 12)
        sh.text(x, y0 - 119, str(int(first) + i), 9)
    for j in range(ny):
        y = y0 + d * j
        sh.line((x0 - 110, y), (x0 + d * (nx - 1) + 40, y), 0.25)
        sh.circle(x0 - 122, y, 12)
        sh.text(x0 - 122, y + 3, "ABCDEFGH"[j], 9)


def bare(s, sh, x0, y0, nx, ny, d=150, real=True, shift=0):
    """Marked columns with no slab edge round them."""
    pts = [(x0 + d * i, y0 + d * j) for j in range(ny) for i in range(nx)]
    for k, p in enumerate(pts):
        s.col(sh, *p, s.marks[(k + shift) % len(s.marks)], real=real)
    return pts


# ── one drawing ───────────────────────────────────────────────────────────

@case
def a_solid_line_parts_the_sheet(s):
    """a line from the top of the border to its bottom, and in the strip beside it, under the notes, the plan of a stair"""
    plain(s, 0.75)
    s.schedule()
    sh = s.plan(slab=False)
    sh.path([rect(18, 18, 2574, 1782)])
    sh.line((1800, 18), (1800, 1782), 1.0)
    sh.line((2350, 18), (2350, 1782), 1.0)
    sh.text(1900, 60, "GENERAL NOTES", 10)
    pts = [(300 + 150 * i, 300 + 150 * j) for j in range(3) for i in range(6)]
    s.slab(sh, pts, 14)
    bubbles(s, sh, 300, 300, 6, 3)
    stair = [(1860, 210), (1950, 210)]
    s.slab(sh, stair, 14)
    for k, p in enumerate(pts + stair):
        s.col(sh, *p, s.marks[k % 7], real=k < len(pts))
    sh.text(1905, 250, s.rng.choice(["STAIR A", "TYPICAL BAY"]), 7)
    return {"count": 18, "exact": False}


@case
def extension_lines_join_bottom_and_top_bars(s):
    """the second print stands one bay to the right of the first, so the two read as one row of bays"""
    plain(s)
    s.schedule()
    sh = s.plan(slab=False)
    for k, x0 in enumerate((250, 855)):
        pts = [(x0 + 150 * i, 300 + 150 * j) for j in range(3) for i in range(4)]
        s.slab(sh, pts, 14)
        for n, p in enumerate(pts):
            s.col(sh, *p, s.marks[n % 7], real=not k)
        under(sh, x0 + 225, 700, ("BOTTOM REINFORCING PLAN", "TOP REINFORCING PLAN")[k], 10)
    for y in (286, 614):
        sh.line((714, y), (841, y), 0.25)
    sh.line((777, 280), (777, 620), 0.25)
    return {"count": 12, "exact": False}


for _t in ("2ND FLOOR FRAMING PLAN - EAST WING", "PARTIAL 2ND FLOOR FRAMING PLAN", "2ND FLOOR FRAMING PLAN - PART A", "2ND FLOOR FRAMING PLAN - NORTH HALF",
           "2ND FLOOR FRAMING PLAN - TOWER A", "2ND FLOOR FRAMING PLAN - PHASE 1"):
    def _part_title(s, t=_t):
        s.schedule()
        sh = s.plan(slab=False)
        C.grid(s, sh, 250, 250, 5, 3)
        under(sh, 550, 700, t)
        return {"most": 15, "exact": False, "judge": False, "says": t.replace("2ND FLOOR FRAMING PLAN", "").strip(" -").split()[-1]}
    CASES["a_plan_titled_" + _t.replace(" ", "_").replace("-", "")] = _part_title

for _t in ("SEE S-109 FOR REMAINDER OF FLOOR", "JOINS S-109", "MATCH LN. S-109", "REST OF FLOOR ON DWG. S-109", "PLAN CONTINUES, REF. S-109",
           "SEE S-102A FOR REMAINDER OF FLOOR", "JOINS S-102.1"):
    def _elsewhere(s, t=_t):
        sh, _pts = C.one_plan(s, 5, 3)
        sh.text(1050, 200, t, 9)
        return {"exact": False, "count": 15, "judge": False, "says": re.search(r"S-\S+", t).group(0)}
    CASES["the_words_" + _t.replace(" ", "_").replace(".", "").replace(",", "")] = _elsewhere


@case
def titles_printed_over_their_plans(s):
    """each floor's title stands over its plan and its grid labels, nearer to the plan above it than to its own"""
    plain(s)
    s.title = "2ND & 3RD FLOOR FRAMING PLANS"
    s.schedule()
    sh = s.plan(title=s.title, slab=False)
    for y0, t, n in ((300, FLOOR, 0), (713, "3RD FLOOR FRAMING PLAN", 2)):
        pts = [(250 + 150 * i, y0 + 130 * j) for j in range(3) for i in range(4)][n:]
        s.slab(sh, [(250, y0), (700, y0 + 260)], 14)
        for i in range(4):
            sh.line((250 + 150 * i, y0 - 14), (250 + 150 * i, y0 - 36), 0.25)
            sh.circle(250 + 150 * i, y0 - 46, 10)
            sh.text(250 + 150 * i, y0 - 43, str(i + 1), 8)
        for k, p in enumerate(pts):
            s.col(sh, *p, s.marks[k % 7], real=not n)
        sh.text(475, y0 - 76, t, 12)
    return {"count": 12, "judge": False}


@case
def a_second_plan_on_the_same_grid_lines(s):
    """no slab edge: the grid lines of the plan run on under another drawing with a small title"""
    plain(s)
    s.schedule()
    sh = s.plan(slab=False)
    bare(s, sh, 300, 300, 4, 3)
    bubbles(s, sh, 300, 300, 4, 3)
    bare(s, sh, 300, 830, 4, 2, real=False, shift=3)
    for i in range(4):
        sh.line((300 + 150 * i, 600), (300 + 150 * i, 1000), 0.25)
    for j in range(2):
        sh.line((280, 830 + 150 * j), (770, 830 + 150 * j), 0.25)
    sh.text(525, 1060, s.rng.choice(["STAIR A", "MEZZANINE", "LOW ROOF"]), 8)
    return {"most": 12, "exact": False}


def court(s):
    """a slab round an open court, with columns on the rim of both"""
    plain(s)
    s.marks = s.marks[:5]
    s.schedule()
    sh = s.plan(slab=False)
    sh.path([rect(230, 230, 1190, 1070)])
    sh.path([rect(440, 440, 980, 860)])
    pts = [(x, y) for x in range(250, 1171, 184) for y in range(250, 1051, 200) if not (440 < x < 980 and 440 < y < 860)]
    for k, p in enumerate(pts):
        s.col(sh, *p, s.marks[k % 5])
    return sh, len(pts)


@case
def a_stair_plan_in_an_open_court(s):
    sh, n = court(s)
    for k, p in enumerate(((570, 540), (660, 540), (570, 620), (660, 620))):
        s.col(sh, *p, s.marks[k], real=False)
    sh.path([rect(550, 520, 680, 640)])
    sh.text(600, 680, "STAIR A", 9)
    return {"count": n, "exact": False}


@case
def a_sample_of_a_column_in_an_open_court(s):
    sh, n = court(s)
    sh.text(520, 500, "SYMBOLS LIST", 10)
    s.col(sh, 530, 550, "C1", real=False)
    C.beside(sh, 580, 550, "COLUMN RISING FROM THIS LEVEL", 7)
    return {"count": n, "exact": False}


@case
def grid_labels_past_the_last_column(s):
    """columns 1 to 4 on a grid of 1 to 6: labels 5 and 6 are no marks that the schedule lacks"""
    plain(s)
    s.marks = ["1", "2", "3", "4"]
    s.size = dict(zip(s.marks, [(12, 24), (14, 28), (16, 16), (18, 30)]))
    s.stories = {m: range(4) for m in s.marks}
    s.schedule()
    sh = s.plan(slab=False)
    C.grid(s, sh, 300, 300, 4, 3)
    bubbles(s, sh, 300, 300, 4, 3, more=2)
    return {"exact": True, "count": 12}


@case
def a_building_of_like_rows(s):
    """each row of columns has the marks of the last, and the slab ends at the middle of the outer ones: all of them are counted"""
    plain(s)
    s.marks = s.marks[:5]
    s.schedule()
    sh = s.plan(slab=False)
    sh.path([rect(300, 300, 900, 750)])
    for j in range(4):
        for i in range(5):
            s.col(sh, 300 + 150 * i, 300 + 150 * j, s.marks[i])
    return {"count": 20, "exact": True}


@case
def a_slab_with_an_empty_bay(s):
    """beams part the slab into bays, and one between two others has no column: the slab's edge runs along all of them as one line"""
    plain(s)
    s.schedule()
    sh = s.plan(slab=False)
    sh.path([rect(200, 200, 1000, 1000)])
    for y in (400, 600, 800):
        sh.line((200, y), (1000, y), 0.8)
    for k, (x, y) in enumerate((x, y) for y in (300, 900, 700) for x in (300, 500, 700, 900)):
        s.col(sh, x, y, s.marks[k % 7])
    return {"count": 12, "exact": True}


@case
def grid_lines_with_one_column_or_none(s):
    """six grid lines each way and eight columns on them, no two rows alike"""
    plain(s)
    s.schedule()
    sh = s.plan(slab=False)
    sh.path([rect(200, 200, 1300, 1300)])
    for i in range(6):
        sh.line((250 + 200 * i, 200), (250 + 200 * i, 1300), 0.3)
        sh.line((200, 250 + 200 * i), (1300, 250 + 200 * i), 0.3)
    for k, (i, j) in enumerate(((0, 0), (1, 1), (0, 5), (1, 4), (5, 0), (4, 4), (5, 5), (0, 1))):
        s.col(sh, 250 + 200 * i, 250 + 200 * j, s.marks[k % 7])
    return {"count": 8, "exact": True}


@case
def a_slab_of_a_columns_proportions(s):
    """the slab is twice as long as wide, like every column of the set: it is no witness of the scale"""
    plain(s, 0.75)
    s.size = {m: (12, 24) for m in s.marks}
    s.schedule()
    sh = s.plan(slab=False)
    sh.path([rect(220, 220, 880, 550)])
    for k, (i, j) in enumerate((i, j) for j in range(3) for i in range(5)):
        s.col(sh, 250 + 150 * i, 250 + 135 * j, s.marks[k % 7], where="beside")
    return {"count": 15, "exact": True}


@case
def an_outline_of_a_scheduled_size_beyond_the_slab(s):
    plain(s)
    sh, _pts = C.one_plan(s, 4, 3)
    sh.path([rect(1100, 300, 1100 + 12 * s.ppi, 300 + 24 * s.ppi)])
    return {"count": 12, "exact": False, "open": [(1107, 313)], "judge": False}


# ── nothing left out ──────────────────────────────────────────────────────

for _m in ("TC1", "P1", "SC1", "PC-1"):
    def _tagged(s, m=_m):
        plain(s)
        sh, _pts = C.one_plan(s)
        s.col(sh, 325, 325, None, (20, 20), style="plain", txt=m, kind="a tag of its own", real=False, tsize=6)
        return {"count": 20, "exact": False, "open": [(325, 325)], "gone": "other words", "judge": False}
    CASES["a_column_tagged_" + _m.replace("-", "")] = _tagged


@case
def a_column_under_a_white_patch(s):
    plain(s)
    sh, pts = C.one_plan(s)
    x, y = pts[7]
    s.col(sh, 325, 325, s.marks[1], real=False)
    sh.path([rect(295, 295, 355, 355)], stroke=(1, 1, 1), fill=(1, 1, 1))
    return {"count": 20, "judge": False}


@case
def a_mark_of_the_family_that_is_not_in_the_schedule(s):
    plain(s)
    sh, _pts = C.one_plan(s)
    sh.text(325, 325, "C19", 9)
    return {"count": 20, "exact": False, "says": "C19", "judge": False}


def level_lines(sh, v, gap):
    """Level lines cut to a figure, with no line round it."""
    y = min(p[1] for p in v) + gap / 2
    while y < max(p[1] for p in v):
        xs = [p[0] + (y - p[1]) * (q[0] - p[0]) / (q[1] - p[1]) for p, q in zip(v, v[1:] + v[:1]) if (p[1] <= y) != (q[1] <= y)]
        if len(xs) == 2:
            sh.line((min(xs), y), (max(xs), y), 0.25)
        y += gap


@case
def a_turned_column_of_level_lines_with_no_edge(s):
    plain(s, 0.75)
    sh, _pts = C.one_plan(s)
    level_lines(sh, A.poly("rect", 325, 325, 18 * s.ppi, 30 * s.ppi, 40), 3.0)
    return {"count": 20, "exact": False, "open": [(325, 325)], "judge": False}


@case
def a_round_column_of_another_family_with_a_beam(s):
    """a tag of letters and a number in a circle with a line out of it: a transfer column and its beam, no label of the grid"""
    plain(s)
    s.style = "plain"
    sh, _pts = C.one_plan(s)
    sh.circle(325, 325, 10 * s.ppi)
    sh.text(325, 325, "TC1", 7)
    sh.line((325 + 10 * s.ppi, 325), (840, 325), 0.5)
    return {"count": 20, "exact": False, "open": [(325, 325)], "judge": False}


@case
def an_outline_with_open_corners(s):
    plain(s)
    sh, _pts = C.one_plan(s)
    a, b, g = 7 * s.ppi, 14 * s.ppi, 2.0
    for p, q in (((-a + g, -b), (a - g, -b)), ((-a + g, b), (a - g, b)), ((-a, -b + g), (-a, b - g)), ((a, -b + g), (a, b - g))):
        sh.line((325 + p[0], 325 + p[1]), (325 + q[0], 325 + q[1]), 0.8)
    return {"count": 20, "exact": False, "open": [(325, 325)], "judge": False}


@case
def an_outline_that_says_up(s):
    """a column that starts at this floor is tagged UP: the word is no proof of a stair or an opening"""
    plain(s)
    sh, _pts = C.one_plan(s)
    a, b = 10 * s.ppi, 12 * s.ppi
    sh.path([rect(325 - a, 325 - b, 325 + a, 325 + b)], stroke=(0, 0, 0))
    sh.text(325, 327, "UP", 6)
    return {"count": 20, "exact": False, "open": [(325, 325)], "judge": False}


@case
def a_filled_outline_that_says_open(s):
    """filled as concrete is and called open: the two do not agree, and the word settles nothing"""
    plain(s)
    s.style = "speck"
    sh, _pts = C.one_plan(s)
    a, b = 10 * s.ppi, 12 * s.ppi
    sh.path([rect(325 - a, 325 - b, 325 + a, 325 + b)], stroke=(0, 0, 0), fill=(0.2, 0.2, 0.2))
    sh.text(325, 327, "OPEN", 6)
    return {"count": 20, "exact": False, "open": [(325, 325)], "judge": False}


@case
def two_weak_facts(s):
    """a round column that is not filled, with a beam's line running out of it"""
    plain(s)
    sh, _pts = C.one_plan(s)
    sh.circle(325, 325, 11)
    sh.line((336, 325), (420, 325), 0.8)
    return {"count": 20, "exact": False, "open": [(325, 325)], "judge": False}


@case
def a_column_drawn_as_an_annotation(s):
    plain(s)
    sh, _pts = C.one_plan(s)
    a = sh.pg.add_rect_annot(fitz.Rect(311, 311, 339, 339))
    a.set_colors(stroke=(0, 0, 0), fill=(0.2, 0.2, 0.2))
    a.update()
    return {"count": 20, "exact": False, "judge": False}


@case
def a_picture_in_the_plan(s):
    plain(s)
    sh, _pts = C.one_plan(s)
    pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 30, 30))
    pix.clear_with(40)
    sh.pg.insert_image(fitz.Rect(311, 311, 339, 339), pixmap=pix)
    return {"count": 20, "exact": False, "judge": False}


@case
def a_link_and_a_note_that_is_not_printed(s):
    """a link, and a remark that does not print: neither is drawn on the sheet"""
    plain(s)
    sh, _pts = C.one_plan(s)
    sh.pg.insert_link({"kind": fitz.LINK_URI, "from": fitz.Rect(311, 311, 339, 339), "uri": "https://example.com"})
    a = sh.pg.add_rect_annot(fitz.Rect(461, 311, 489, 339))
    a.set_flags(fitz.PDF_ANNOT_IS_HIDDEN)
    return {"count": 20, "exact": True}


@case
def drop_panels_round_the_columns(s):
    """a broken square round every column, with the mark in the square and not in the column: the mark is the column's"""
    plain(s)
    s.schedule()
    sh = s.plan(slab=False)
    for x, y in C.grid(s, sh, 250, 250, 5, 3, where="beside"):
        sh.pg.draw_rect(fitz.Rect(x - 40, y - 40, x + 40, y + 40), color=(0, 0, 0), width=0.5, dashes="[4 2] 0")
    return {"count": 15, "exact": True}


@case
def note_numbers_beside_filled_things(s):
    """the set writes C4 on its plans; a bare 4 beside something filled is a note's number"""
    plain(s)
    sh, _pts = C.one_plan(s, 5, 3)
    w, h = 9 * s.ppi, 15 * s.ppi
    sh.path([rect(325 - w, 325 - h, 325 + w, 325 + h)], fill=(0, 0, 0))
    C.beside(sh, 325 + w + 4, 325, "4", 8)
    return {"count": 15, "exact": False, "open": [(325, 325)], "judge": False}


@case
def plain_columns_with_the_mark_on_a_leader(s):
    plain(s)
    s.style = "plain"
    P.marked(s, "leader")
    return {"count": 12, "exact": True}


@case
def filled_columns_with_the_mark_on_a_leader(s):
    plain(s)
    P.marked(s, "leader")
    return {"count": 12, "exact": True}


@case
def a_plan_titled_for_its_columns(s):
    s.schedule()
    sh = s.plan(title="2ND FLOOR COLUMN PLAN", slab=False)
    C.grid(s, sh, 250, 250, 5, 3)
    return {"count": 15, "exact": True}


@case
def a_column_drawn_as_three_sides_against_the_slab_edge(s):
    """its fourth side is the slab's own edge, and a line runs through it"""
    plain(s)
    s.schedule()
    sh = s.plan(slab=False)
    C.grid(s, sh, 250, 250, 5, 3)
    w, h = 20 * s.ppi, 28 * s.ppi                                     # the slab's lower edge lies at 610
    sh.line((325 - w / 2, 610), (325 - w / 2, 610 - h), 0.8)
    sh.line((325 - w / 2, 610 - h), (325 + w / 2, 610 - h), 0.8)
    sh.line((325 + w / 2, 610 - h), (325 + w / 2, 610), 0.8)
    sh.line((325, 500), (325, 640), 0.3)
    return {"count": 15, "exact": False, "open": [(325, 610 - h / 2)], "judge": False}


@case
def an_outline_that_a_slanted_line_cuts_in_two(s):
    """no outline of its own closes: three sides and the slab's edge, and the two parts left are no rectangles"""
    plain(s)
    s.schedule()
    sh = s.plan(slab=False)
    C.grid(s, sh, 250, 250, 5, 3)
    w, h = 10 * s.ppi, 13 * s.ppi
    for p, q in (((-w, 0), (-w, -h)), ((-w, -h), (w, -h)), ((w, -h), (w, 0))):
        sh.line((325 + p[0] / 2, 610 + p[1]), (325 + q[0] / 2, 610 + q[1]), 1.4)
    sh.line((324, 500), (328, 640), 0.3)
    return {"count": 15, "exact": False, "open": [(325, 610 - h / 2)], "judge": False}


@pytest.mark.parametrize("seed", range(2))
@pytest.mark.parametrize("name", list(CASES))
def test_what_is_not_shown_is_not_said(tmp_path, name, seed):
    s = A.Set(A.name_number(name) * 100 + seed)
    holds(s, CASES[name](s), tmp_path)


def holds(s, want, tmp_path):
    """What a case says of its 2nd floor."""
    res, got, (shown, drawn, _exact, fails, said) = C.run(s, tmp_path)
    if want.get("judge", True):
        assert not fails, (shown, drawn, said)
    f = res["floors"]["FLOOR_2"]
    words = " | ".join([p["said"] for p in f["certificate"] if not p["held"]] + [str(n["why"]) for n in f["named"] if n.get("open")])
    assert (f["count"] or 0) <= want.get("most", 10 ** 6), (f["count"], words)
    if "count" in want:
        assert f["count"] == want["count"], words
    if "in" in want:
        assert f["count"] in want["in"], words
    if "exact" in want:
        assert CERT.floor_exact(f) == want["exact"], (f["count"], words)
    for x, y in want.get("open", ()):
        assert any(n.get("open") and n.get("at") and n.get("size") and math.dist(n["at"], (x, y)) <= 25 for n in f["named"]), words
    if "says" in want:
        assert want["says"] in words, words
    if "gone" in want:
        assert want["gone"] not in words, words


# ── the parts, each alone ─────────────────────────────────────────────────

def test_facts_that_only_differ_never_settle_anything():
    weak = [k for k in CERT.FACTS if k not in CERT.IS_ELSE and k not in CERT.PAIRS]
    assert {k for k in CERT.PAIRS if k not in CERT.IS_ELSE} == {"overlaps", "bar_words"}      # the two on the list: on a counted column, and as long as a wall
    assert not CERT.excluded(weak) and CERT.is_open({"kind": "plain_outline", "facts": weak})
    assert CERT.excluded(["size", "runs_on"]) and not CERT.excluded(["runs_on"])
    assert not CERT.excluded(["size", "opening_words"])                       # OPEN is written in a column drawn empty too


@pytest.mark.parametrize("title, levels, more", [
    ("2ND FLOOR FRAMING PLAN", (), []), ("4TH-6TH FLOOR FRAMING PLAN", (), []), ("2ND FLOOR PLAN - TOP BARS", (), []), ("LEVEL 3 CONCRETE PLAN", (), []),
    ("ELEVATOR BULKHEAD FRAMING PLAN", ("ELEVATOR_BULKHEAD",), []), ("2ND FLOOR FRAMING PLAN - EAST WING", ("FLOOR_2",), ["EAST", "WING"]),
    ("2ND FLOOR FRAMING PLAN - PART A", (), ["PART", "A"]), ("2ND FLOOR FRAMING PLAN PHASE 1", (), ["PHASE", "1"])])
def test_every_word_of_a_title_that_is_not_the_floors_name_is_told(title, levels, more):
    assert V.other_words(title, levels) == more


def test_a_number_of_bars_is_no_mark():
    """the words "3 #6" in a table of beams are a count of bars and their size"""
    words = [("3", 100.0, 100.0, 105.0, 109.0, "ltr"), ("#6", 107.0, 100.0, 118.0, 109.0, "ltr"), ("2", 100.0, 200.0, 105.0, 209.0, "ltr")]
    page = type("Page", (), {"directed_word_boxes": words, "word_boxes": [w[:5] for w in words], "width": 600.0, "height": 600.0, "drawings": []})()
    got = {w["printed"]: bool(w.get("count")) for w in CM.plan_word_marks(page, ["1", "2", "3"])[0]}
    assert got == {"3": True, "2": False}


# ── what a person is shown ────────────────────────────────────────────────

def _stored(opened, settled, ink=0):
    """A stored floor of one plan: `opened` outlines with no answer, `settled` ones shown to be something else."""
    named = [{"kind": "outline_without_mark", "mark": None, "at": [100.0 + i % 400, 100.0 + i // 400], "size": f"{12 + i % 3}x24 in", "why": "carries no mark",
              "facts": [], "open": True, "solid": True} for i in range(opened)]
    left = [{"why": f"with the number of another sheet of this set in it, reason {i}", "size": f"{i % 40}x9 in", "n": 90, "solid": False,
             "at": [[200.0 + k, 300.0 + i % 700] for k in range(60)]} for i in range(settled)]
    left += [{"why": "longer than 7 ft over all", "size": "92x206 in over all", "n": 1, "at": [[500.0, 500.0]], "solid": True, "walls": False, "ink": True}] * ink
    cert = [CERT.proof(p, not opened or p != CERT.NOTHING_LEFT_OUT, f"{opened} outlines not counted" if opened and p == CERT.NOTHING_LEFT_OUT else "shown")
            for p in CERT.PROOFS]
    floor = {"level": "FLOOR_2", "count": 5, "by_mark": {"C1": 5}, "by_size": {"12X24": 5}, "columns": [], "named": named, "left_out": left,
             "certificate": cert, "sheet": "S-102"}
    col = {"schedule_sheets": ["S-301"], "floors": {"FLOOR_2": floor}, "schedule_levels": {"FLOOR_2": ["C1"]}, "building_levels": ["FLOOR_2"], "skipped_sheets": [],
           "unread_schedules": []}
    return EX.build([], structure_rows=[{"record_type": "structure_track", "track": "filed", "columns_by_mark": col}])


@pytest.mark.parametrize("opened, settled", [(3, 0), (3, 2000), (950, 400)])
def test_every_open_thing_is_on_the_page_and_in_the_workbook_whatever_was_settled(opened, settled):
    import html as H
    import io
    import re
    openpyxl = pytest.importorskip("openpyxl")
    got = _stored(opened, settled)
    page = PL.html(PL.plain(got))
    book = openpyxl.load_workbook(io.BytesIO(EX.write(got)))
    spots = {f"{(100.0 + i % 400) / 72:.1f}, {(100.0 + i // 400) / 72:.1f}" for i in range(opened)}

    def places(text):
        text = re.sub(r"(\d+\.\d) in from the left, (\d+\.\d) in from the top", r"\1, \2", text)
        return {x for x in spots if x in text}
    head = page.split("Appendix")[0]
    assert places(head) == spots
    paragraphs = [H.unescape(re.sub(r"<[^>]+>", "", p)) for p in re.split(r"</(?:p|li|td|h\d|div)>", page)]
    assert max(map(len, paragraphs)) <= 6000
    cells = {ws.title: [str(v) for row in ws.iter_rows(values_only=True) for v in row if v is not None] for ws in book}
    assert max(len(v) for vs in cells.values() for v in vs) < 32767
    for name in ("What to order", "Not checked"):
        assert places(" ".join(cells[name])) == spots, name
        assert "reason 1" not in " ".join(cells[name])
    done = [v for vs in cells.values() for v in vs if "another sheet of this set" in v]
    assert len(done) == settled                                        # one short row each, in a sheet of their own
    assert "reason" not in head


def test_ink_is_called_concrete_only_where_it_is_shown():
    page = PL.html(PL.plain(_stored(0, 0, ink=1)))
    assert "92x206 in over all" in page and "piece of concrete" not in page and "patch of ink" in page


def test_a_typical_plan_is_no_reason_for_at_least():
    col = {"schedule_sheets": ["S-301"], "floors": {}, "schedule_levels": {}, "building_levels": [], "skipped_sheets": [], "unread_schedules": []}
    floor = {"count": 5, "by_mark": {"C1": 5}, "by_size": {"12X24": 5}, "columns": [], "named": [], "left_out": [], "sheet": "S-104",
             "certificate": [CERT.proof(p, p != CERT.SCALE, "its scale is not shown" if p == CERT.SCALE else "shown") for p in CERT.PROOFS],
             "typical": ["FLOOR_4", "FLOOR_5"]}
    col["floors"] = {lv: dict(floor, level=lv) for lv in ("FLOOR_4", "FLOOR_5")}
    p = PL.plain(EX.build([], structure_rows=[{"record_type": "structure_track", "track": "filed", "columns_by_mark": col}]))
    why = next(r for r in p.rows if r.what.startswith("Concrete columns")).minimum_why
    assert "one plan drawn for" in why and "one plan drawn for" not in why.split(". Also: ")[0]


class _Drawn:
    """A page as the reader sees one: strokes, each with its layer."""

    def __init__(self, *strokes):
        self.drawings = [{"rect": (min(p[0], q[0]), min(p[1], q[1]), max(p[0], q[0]), max(p[1], q[1])), "items": [("l", p, q)], "width": 0.8,
                          "colour": c[0] if c else (0, 0, 0), "fill_colour": None, "filled": False, "layer": name} for p, q, name, *c in strokes]
        self.directed_word_boxes = []


def _box(x, y, names, w=20, h=40):
    a, b, c, d = (x, y), (x + w, y), (x + w, y + h), (x, y + h)
    return [(p, q, n) for (p, q), n in zip(((a, b), (b, c), (c, d), (d, a)), names) if n]


def _else(strokes, counted, at=(200, 100), **more):
    x, y = at
    return CM._Layers(_Drawn(*strokes)).names_else({"box": (x, y, x + 20, y + 40), "texture": 0, "dark": False, "cell": True, **more}, counted)


COUNTED = [(0, 0, 20, 40), (50, 0, 70, 40), (100, 0, 120, 40)]


def _counted(name):
    return [s for x in (0, 50, 100) for s in _box(x, 0, [name] * 4)]


def test_a_layers_name_speaks_only_where_the_columns_have_a_layer_of_their_own():
    cols = _counted("S-COLS")
    assert _else(cols + _box(200, 100, ["S-DIM", "S-GRID", "S-SLAB-EDGE", "S-GRID"]), COUNTED)
    assert not _else(cols + _box(200, 100, ["S-COLS"] * 3 + ["S-SLAB-EDGE"]), COUNTED)          # three sides of its own against the edge
    assert not _else(cols + _box(200, 100, ["S-DIM", "S-GRID", "S-MISC", "S-GRID"]), COUNTED)   # a side on a layer that says nothing
    assert not _else(_counted("0") + _box(200, 100, ["0"] * 4), COUNTED)
    assert not _else(_counted("S-SLAB-EDGE") + _box(200, 100, ["S-SLAB-EDGE"] * 4), COUNTED)    # the columns are drawn there too
    # with no counted column: one outline is drawn on one layer, so sides on two are lines of different things
    assert _else(_box(200, 100, ["S-DIM", "S-GRID", "S-DIM", "S-GRID"]), [])
    assert not _else(_box(200, 100, ["S-GRID"] * 4), [])


def test_the_column_below_is_told_by_its_layer_also_where_it_lies_right_under_a_counted_one():
    cols = _counted("S-COLUMN") + _counted("S-COLUMN-BELOW")
    assert _else(cols + _box(200, 100, ["S-COLUMN-BELOW"] * 4), COUNTED)
    assert not _else(cols + _box(200, 100, ["S-COLUMN"] * 4), COUNTED)


def test_a_leaders_arrow_on_a_side_and_an_arrow_that_points_at_a_column():
    import numpy as np
    b, line = (100.0, 100.0, 120.0, 140.0), np.array([(20.0, 140.0, 114.0, 140.0)])
    assert CM._leader_side(b, [(113.0, 139.0, 120.0, 141.0)], line)
    assert not CM._leader_side(b, [(92.0, 139.0, 99.0, 141.0)], np.array([(20.0, 140.0, 93.0, 140.0)]))      # its head stops at the corner
    assert not CM._leader_side(b, [(106.0, 119.0, 113.0, 121.0)], np.array([(20.0, 120.0, 107.0, 120.0)]))   # it points into it


def test_a_pen_is_the_bars_only_where_most_of_it_has_bars_sizes():
    page = _Drawn(*[((0, 30 * k), (200, 30 * k), "") for k in range(30)])
    for k, d in enumerate(page.drawings):
        d["width"] = 2.0 if k < 10 else 0.5
    said = [{"text": "4-#5", "box": (80, 30 * k - 9, 110, 30 * k - 1)} for k in range(6)]
    assert len(CM.bar_strokes(page, said)) == 10
    assert not CM.bar_strokes(page, said[:2])


def test_an_outline_that_holds_a_counted_column_is_no_column_of_the_mark_the_schedule_ends():
    assert CERT.excluded(["schedule_ends", "holds"]) and not CERT.excluded(["schedule_ends"])


@pytest.mark.parametrize("own, text, want", [
    ("S-102.00", "SEE S-102.00", ["S-102"]), ("S-102", "SEE S-102A FOR THE REST", ["S-102A"]), ("S-102", "JOINS S-102.1.", ["S-102.1"]),
    ("S2.01", "SEE S2.02 AND C12", ["S-2.2"]), ("S-2", "SEE S-3 (S3 SLAB)", ["S-3"]), ("S-102", "12'-6\" S-103'", [])])
def test_a_sheets_number_is_read_whole(own, text, want):
    assert [CM._whole_ref(m.group(0)) for m in CM._sheet_like(own).finditer(text)] == want
