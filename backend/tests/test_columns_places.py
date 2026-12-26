"""Where a column stands, and what ties a mark to it: a closed space is no slab because it lies at one, and a mark that says its column is
over or under the floor says so however it is tied. And what an ordinary sheet has beside its columns, each told by two facts. Invented sheets only; the cases return what must hold on the 2nd floor, as in
test_columns_shown."""

from __future__ import annotations

import re

import numpy as np
import pytest

pytest.importorskip("fitz")

from tests import test_columns_by_mark_any as A  # noqa: E402
from tests import test_columns_shown as S  # noqa: E402
from lib import plan_column_views as V  # noqa: E402
from lib import plan_columns_by_mark as CM  # noqa: E402
from lib import plan_structural_concrete as SC  # noqa: E402

CASES = {}
XS, YS = (300, 500, 700, 900, 1080), (300, 480, 690, 860)


def case(f):
    CASES[f.__name__] = f
    return f


def flush(s, sh, corner=False, beams=False, style=None, edge=True):
    """A plan with its outer columns against the slab's edge, as they are framed, and the marks beside them; `corner`: an L."""
    x0, y0, x1, y1, xc, yc = XS[0], YS[0], XS[-1], YS[-1], XS[3], YS[1]
    if edge:
        sh.path([[(x0, y0), (xc, y0), (xc, yc), (x1, yc), (x1, y1), (x0, y1)] if corner else S.rect(x0, y0, x1, y1)], w=1.0)
    boxes = []
    for j, y in enumerate(YS):
        for i, x in enumerate(XS):
            if corner and (i, j) == (4, 0):
                continue
            m = s.marks[(i + j * 5) % 7]
            z = s.size[m]
            a, b = (v * s.ppi / 2 for v in (z * 2 if len(z) == 1 else z))
            top, right = j == 0 or corner and i == 4 and j == 1, i == 4 or corner and i == 3 and j == 0
            p, q = x + (a if i == 0 else -a if right else 0), y + (b if top else -b if j == 3 else 0)
            if len(z) == 1:
                sh.circle(p, q, a, fill=A_FILL[style or s.style])
            else:
                sh.path([S.rect(p - a, q - b, p + a, q + b)], fill=A_FILL[style or s.style])
            boxes.append((p - a, q - b, p + a, q + b, m))
            sh.text(p + (-a - 10 if right else a + 10), q - b - 5, m, 8)
    if beams:
        for j in (1, 2):
            row = sorted(b for b in boxes if b[1] < YS[j] < b[3])
            for b, c in zip(row, row[1:]):
                for g in (-6, 6):
                    sh.line((b[2], YS[j] + g), (c[0], YS[j] + g), 0.4)
        for i in (1, 2, 3):
            up = sorted((b for b in boxes if b[0] < XS[i] < b[2]), key=lambda b: b[1])
            for b, c in zip(up, up[1:]):
                for g in (-6, 6):
                    sh.line((XS[i] + g, b[3]), (XS[i] + g, c[1]), 0.4)
    return boxes


A_FILL = {"dark": (0.15,) * 3, "plain": None, "grey": (0.7,) * 3}


def base(s, **kw):
    S.plain(s)
    s.size = dict(s.size, C5=(12, 24), C3=(14, 20))
    s.schedule()
    sh = s.plan(slab=False)
    return sh, flush(s, sh, **kw)


def thing(s, sh, x, y, m="C2", fill="dark", words=None, at="beside"):
    """One more outline of the size of `m`, with `words` at it."""
    a, b = (v * s.ppi / 2 for v in s.size[m])
    sh.path([S.rect(x - a, y - b, x + a, y + b)], fill=A_FILL[fill])
    if at == "over":
        sh.text(x, y - b - 7, words, 8)
    elif at == "leader":
        sh.line((x + a, y - b), (x + a + 22, y - b - 22), 0.3)
        sh.text(x + a + 24 + len(words) * 2.3, y - b - 22, words, 8)
    else:
        sh.text(x + a + 5 + len(words or m) * 2.4, y, words or m, 8)
    return x, y


# ── a space is a slab on its own evidence ─────────────────────────────────

@case
def a_detail_in_the_closed_corner_of_a_flat_plate(s):
    sh, got = base(s, corner=True)
    sh.path([S.rect(XS[0] - 14, YS[0] - 14, XS[-1] + 14, YS[-1] + 14)], w=0.5)
    thing(s, sh, 1000, 385)
    return {"count": 19, "exact": False, "says": "nothing shows to be a part of this floor's slab"}


@case
def a_detail_in_the_closed_corner_of_a_plan_with_beams(s):
    sh, got = base(s, corner=True, beams=True)
    sh.path([S.rect(XS[0], YS[0], XS[-1], YS[-1])], w=0.5)
    thing(s, sh, 985, 405)
    return {"count": 19, "exact": False}


@case
def two_details_in_one_corner_do_not_prove_each_other(s):
    sh, got = base(s, corner=True)
    sh.path([S.rect(XS[0], YS[0], XS[-1], YS[-1])], w=0.5)
    thing(s, sh, 965, 385)
    thing(s, sh, 1030, 385, "C4")
    return {"count": 19, "exact": False}


@case
def a_detail_in_the_yard(s):
    sh, got = base(s)
    sh.path([S.rect(XS[0] - 14, YS[0] - 14, XS[-1] + 240, YS[-1] + 14)], w=0.6)
    thing(s, sh, 1200, 560)
    sh.text(1200, 600, "DETAIL OF COLUMN C2", 7)
    return {"count": 20, "exact": False}


@case
def columns_flush_with_the_edge_of_a_flat_plate(s):
    base(s)
    return {"count": 20, "exact": True}


@case
def columns_flush_with_the_edge_of_a_plan_with_beams(s):
    base(s, corner=True, beams=True)
    return {"count": 19, "exact": True}


@case
def drop_panels_clipped_at_the_edge(s):
    sh, got = base(s)
    for x0, y0, x1, y1, _m in got:
        x, y = (x0 + x1) / 2, (y0 + y1) / 2
        sh.path([S.rect(max(x - 40, XS[0]), max(y - 40, YS[0]), min(x + 40, XS[-1]), min(y + 40, YS[-1]))], w=0.4)
    return {"count": 20, "exact": True}


@case
def capitals_round_filled_columns(s):
    """the mark stands on the line of the capital, and the capital has the column's ink in it"""
    sh, got = base(s)
    for b in got:
        sh.path([S.rect(max(b[0] - 9, XS[0]), max(b[1] - 9, YS[0]), min(b[2] + 9, XS[-1]), min(b[3] + 9, YS[-1]))], w=0.3)
    return {"count": 20, "exact": True}


@case
def lines_that_part_the_slab_into_pours(s):
    sh, got = base(s)
    for x in (400, 800, 1000):
        sh.line((x, YS[0]), (x, YS[-1]), 0.5)
    return {"count": 20, "exact": True}


def _box_of_it_takes_in_a_column(kind, fill):
    def f(s, kind=kind, fill=fill):
        """an outline that lies clear of a counted column: only the box round it goes round that column"""
        sh, got = base(s)
        m = min(s.marks, key=lambda q: max(s.size[q]))
        x, y, t = 600, 585, 14 * s.ppi                                   # in a bay, clear of the grid of columns
        a, b = (v * s.ppi / 2 for v in (s.size[m] * 2)[:2])
        k = 2 * max(a, b) + 3
        v = A.poly("rect", x, y, t, 2 ** 0.5 * 2 * k, 45) if kind == "turned" else A.poly("L", x, y, t, t + k)
        half = max(abs(p[0] - x) for p in v)
        free = [(cx, cy) for cx in (x - half + a + 1, x + half - a - 1) for cy in (y - half + b + 1, y + half - b - 1) if not SC.inside(
            v, np.array([[cx + i * a / 5, cy + j * b / 5] for i in range(-5, 6) for j in range(-5, 6)])).any()]
        cx, cy = free[0]
        sh.path([v], fill=A_FILL[fill], w=0.6)
        sh.path([S.rect(cx - a, cy - b, cx + a, cy + b)], fill=A_FILL["dark"])
        sh.text(cx, cy - b - 7, m, 8)
        return {"count": 21, "exact": False}
    return f


@case
def a_post_in_the_box_of_a_turned_column(s):
    """the post stands clear of the turned column, and inside the box round it"""
    s.size["C2"] = (12, 36)
    sh, got = base(s)
    x, y, t, n = 600, 585, 12 * s.ppi, 36 * s.ppi
    v = A.poly("rect", x, y, t, n, 45)
    half, a = max(abs(p[0] - x) for p in v), 4 * s.ppi
    (cx, cy), *_ = [(x + i * (half - a - 0.5), y + j * (half - a - 0.5)) for i in (-1, 1) for j in (-1, 1) if not SC.inside(v, np.array([[x + i * half * 0.8, y + j * half * 0.8]]))[0]]
    sh.path([v], fill=A_FILL["dark"])
    sh.text(x, y - half - 8, "C2", 8)
    sh.path([S.rect(cx - a, cy - a, cx + a, cy + a)], fill=A_FILL["grey"], w=0.5)
    return {"count": 21, "exact": False}


for _k in ("turned", "bent"):
    for _f in ("grey", "plain"):
        CASES[f"the_box_of_a_{_k}_{_f}_outline_takes_in_a_column"] = _box_of_it_takes_in_a_column(_k, _f)


# ── what a mark says of its column ────────────────────────────────────────

def _noted(words, at, fill="plain", style="dark"):
    def f(s, words=words, at=at, fill=fill, style=style):
        s_style = style
        sh, got = base(s, style=s_style)
        x, y = thing(s, sh, 800, 580, "C3", fill, words, at)
        return {"count": 20, "exact": False, "open": [(x, y)]}
    f.__name__ = "_".join(("a", "mark", words.lower().replace("#", "").replace("(", "").replace(")", "").replace(" ", "_").replace(".", ""), at, fill, "among", style))
    return case(f)


_noted("C3 ABOVE", "beside")
_noted("C3 BELOW", "over", style="plain")
_noted("C3 (BELOW)", "leader")
_noted("C3 STOPS", "leader", "dark")
_noted("C3 HUNG", "over", "plain", "plain")
_noted("C3 ABV.", "beside", "plain", "plain")
_noted("C3", "beside")                                                         # empty where the others are filled


@case
def the_word_above_in_a_line_of_its_own(s):
    sh, got = base(s, style="plain")
    x, y = thing(s, sh, 800, 580, "C3", "plain", "C3", "beside")
    sh.text(x + 24, y + 10, "ABOVE", 7)
    return {"count": 20, "exact": False, "open": [(x, y)]}


@case
def empty_columns_with_beams_to_their_faces(s):
    """the ends of a beam's lines stand by the mark too: they are no leader to the next column"""
    base(s, beams=True, style="plain")
    return {"count": 20, "exact": True}


@case
def a_leader_that_ends_by_the_corner_of_a_wall(s):
    sh, got = base(s)
    a, b = (v * s.ppi / 2 for v in s.size["C2"])
    x, y = 800, 580
    sh.path([S.rect(x - a, y - b, x + a, y + b)], fill=A_FILL["dark"])
    sh.path([S.rect(x + a + 1.5, y - b - 91, x + a + 10.5, y - b - 1)], fill=(0.6,) * 3)
    sh.line((x + a, y - b), (x + a + 40, y - b + 18), 0.3)
    sh.text(x + a + 50, y - b + 18, "C2", 8)
    return {"count": 21}


# ── what an ordinary sheet has beside its columns ─────────────────────────

BLACK = (0.0,) * 3


def core(s, sh, x=726, y=506, form="pieces", w=9.0, up="UP", elev="ELEV."):
    """A stair and an elevator between walls 8 in thick, in a bay of the plan. `form`: four pieces, the middle one between them; one filled
    path with two rooms; the side walls in full with the short ones between them."""
    x0, y0, x1, y1, xm = x, y, x + 148, y + 148, x + 84
    r1, r2 = S.rect(x0 + w, y0 + w, xm, y1 - w), S.rect(xm + w, y0 + w, x1 - w, y1 - w)
    grey = (0.6,) * 3
    if form == "one path":
        sh.path([S.rect(x0, y0, x1, y1), r1[::-1], r2[::-1]], fill=BLACK)
    elif form == "face to face":
        for b in ((x0, y1 - w, x1, y1), (x0, y0, x1, y0 + w), (x0, y0 + w, x0 + w, y1 - w), (xm, y0 + w, xm + w, y1 - w), (x1 - w, y0 + w, x1, y1 - w)):
            sh.path([S.rect(*b)], fill=grey)
    else:
        for b in ((x0, y0, x0 + w, y1), (x1 - w, y0, x1, y1), (xm, y0 + w, xm + w, y1 - w), (x0 + w, y0, x1 - w, y0 + w), (x0 + w, y1 - w, x1 - w, y1)):
            sh.path([S.rect(*b)], fill=grey)
    a, b, c = x0 + w, xm, (x0 + w + xm) / 2
    for g in (-5, 5):
        sh.line((c + g, y0 + 45), (c + g, y0 + 117), 0.3)
    for k in range(7):
        v = y0 + 45 + 12 * k
        sh.line((a, v), (c - 5, v), 0.3)
        sh.line((c + 5, v), (b, v), 0.3)
    sh.line((a + 16, y0 + 40), (a + 16, y1 - w - 4), 0.3)
    sh.text(a + 28, y1 - w - 6, up, 6)
    sh.text(c, y0 + 24, "STAIR A", 7)
    p, q, u, v = xm + w, y0 + w, x1 - w, y1 - w
    sh.line((p, q), (u, v), 0.3)
    sh.line((p, v), (u, q), 0.3)
    if elev:
        sh.text((p + u) / 2, y0 + 24, elev, 6)


def _cores(form):
    def f(s):
        base(s)
        core(s, s_plan(s), form=form)
        return {"count": 20, "exact": True}
    f.__name__ = "a_core_of_a_stair_and_an_elevator_" + form.replace(" ", "_")
    return case(f)


def s_plan(s):
    """the sheet of the plan, to draw on once more"""
    sh = A.Sh.__new__(A.Sh)
    sh.rot, sh.pg = 0, s.doc[len(s.doc) - 1]
    sh.m = sh.pg.derotation_matrix
    return sh


for _f in ("pieces", "one path", "face to face"):
    _cores(_f)


@case
def a_core_with_the_mark_of_its_wall_in_it(s):
    sh, got = base(s)
    core(s, sh, form="face to face")
    sh.text(800, 649.5, "SW-1", 7)
    return {"count": 20, "exact": True}


def shaft(sh, x=560, y=560):
    a, b = 54 * 1.125 / 2, 36 * 1.125 / 2
    sh.path([S.rect(x - a, y - b, x + a, y + b)], w=0.8)
    sh.line((x - a, y - b), (x + a, y + b), 0.4)
    sh.line((x - a, y + b), (x + a, y - b), 0.4)
    return x - a, y - b, x + a, y + b


@case
def a_crossed_shaft_with_its_name_under_it(s):
    sh, got = base(s)
    b = shaft(sh)
    sh.text((b[0] + b[2]) / 2, b[3] + 7, "MECH. SHAFT", 6.5)
    return {"count": 20, "exact": True}


@case
def a_crossed_shaft_with_its_name_on_a_leader(s):
    sh, got = base(s)
    b = shaft(sh)
    sh.line((b[2], b[1] + 6), (b[2] + 14, b[1] - 12), 0.4)
    sh.line((b[2] + 14, b[1] - 12), (b[2] + 22, b[1] - 12), 0.4)
    sh.text(b[2] + 24 + 24, b[1] - 12, "DUCT OPENING", 6.5)
    return {"count": 20, "exact": True}


@case
def a_crossed_outline_with_nothing_that_names_it(s):
    sh, got = base(s)
    b = shaft(sh)
    sh.text((b[0] + b[2]) / 2, b[3] + 7, "SEE NOTE FOUR", 6.5)
    return {"count": 20, "exact": False, "open": [(560, 560)]}


@case
def a_north_arrow_with_a_filled_needle(s):
    sh, got = base(s)
    x, y, r = 1500, 1300, 17
    sh.circle(x, y, r)
    sh.path([[(x, y - r), (x + 7, y + 11), (x, y + 6), (x - 7, y + 11)]], fill=BLACK)
    sh.text(x, y - r - 9, "N", 13)
    return {"count": 20, "exact": True}


@case
def a_north_arrow_with_a_filled_point_on_its_circle(s):
    sh, got = base(s)
    x, y, r = 1500, 1300, 14
    sh.circle(x, y, r)
    sh.text(x, y, "N", 14)
    sh.path([[(x - 7, y - r), (x + 7, y - r), (x, y - r - 14)]], fill=BLACK)
    return {"count": 20, "exact": True}


@case
def a_filled_point_with_no_letter_at_its_circle(s):
    sh, got = base(s)
    x, y, r = 800, 580, 14
    sh.circle(x, y, r)
    sh.path([[(x - 7, y - r), (x + 7, y - r), (x, y - r - 14)]], fill=BLACK)
    return {"count": 20, "exact": False}


@case
def a_number_before_the_title_with_the_scale_in_the_middle_under_it(s):
    s.scale = False
    sh, got = base(s)
    b = sh.text(700, 1100, "2ND FLOOR FRAMING PLAN", 16)
    sh.line((b[0], b[3] + 3), (b[2], b[3] + 3), 1.0)
    sh.text(700, 1121, f"SCALE: {A.SC[s.ppi]} = 1'-0\"", 9)
    sh.circle(b[0] - 24, 1100, 13)
    sh.text(b[0] - 24, 1100, "1", 12)
    return {"count": 20, "exact": True}


def swatches(sh, x, y, head="LEGEND:"):
    sh.text(x + 18, y - 24, head, 9)
    for k, (w, h, t) in enumerate(((26, 14, "CONCRETE COLUMN - SEE SCHEDULE"), (70, 8, "CONCRETE SHEAR WALL"))):
        v = y + 24 * k
        sh.path([S.rect(x, v - h / 2, x + w, v + h / 2)], fill=A_FILL["dark"])
        sh.text(x + w + 10 + len(t) * 2.05, v, t, 6.5)


@case
def a_legends_samples_of_a_column_and_a_wall(s):
    sh, got = base(s)
    swatches(sh, 1500, 1200)
    return {"count": 20, "exact": True}


@case
def two_filled_outlines_under_a_heading_that_is_no_legend(s):
    sh, got = base(s)
    swatches(sh, 1500, 1200, "NEW WORK:")
    return {"count": 20, "exact": False}


@case
def a_tag_between_a_wall_and_its_column(s):
    """C2 stands nearer to a wall of the core, whose size is nowhere near the schedule's for it"""
    sh, got = base(s)
    core(s, sh, form="face to face")
    a, b = (v * s.ppi / 2 for v in s.size["C2"])
    x, y = 846, 696
    sh.path([S.rect(x - a, y - b, x + a, y + b)], fill=A_FILL["dark"])
    sh.path([A.ngon(826, 665.5, 10.5, 6)], w=0.6)
    sh.text(826, 665.5, "C2", 7)
    return {"count": 21}


def numbered(s, sh, first=1, step=1):
    for i, x in enumerate(XS):
        sh.circle(x, YS[0] - 70, 12)
        sh.text(x, YS[0] - 70, str(first + step * i), 9)
        sh.line((x, YS[0] - 58), (x, YS[-1] + 30), 0.25)


def one_round(s):
    S.plain(s)
    s.size = dict(s.size, C5=(12, 24), C3=(14, 20), C7=(20,))
    s.schedule()


@case
def numbered_grid_lines_where_a_column_is_round(s):
    one_round(s)
    sh = s.plan(slab=False)
    flush(s, sh)
    numbered(s, sh)
    return {"count": 20, "exact": True}


@case
def numbers_in_circles_that_do_not_count(s):
    one_round(s)
    sh = s.plan(slab=False)
    flush(s, sh)
    numbered(s, sh, 3, 7)
    return {"exact": False}


@case
def the_halves_of_a_section_sign(s):
    sh, got = base(s)
    x, y, r = 210, 600, 11
    sh.circle(x, y, r)
    sh.line((x - r, y), (XS[0] + 30, y), 1.0)
    sh.text(x, y - 5, "3", 6)
    sh.text(x, y + 5, "S-301", 5)
    return {"count": 20, "exact": True}


# ── drawn like the plan, and not shown to stand in it ─────────────────────

def lot(sh, x0=XS[0], y0=YS[0], x1=XS[-1], y1=YS[-1], w=0.6):
    sh.path([S.rect(x0, y0, x1, y1)], w=w)


def in_the_corner(s, sh):
    """The detail of C2 in the closed corner of an L, in line with the plan's columns both ways, as if it were the one more."""
    a, b = (v * s.ppi / 2 for v in s.size["C2"])
    return thing(s, sh, XS[-1] - a, YS[0] + b)


@case
def a_detail_in_line_with_the_plan_in_the_corner_of_the_lot(s):
    sh, got = base(s, corner=True)
    lot(sh)
    p = in_the_corner(s, sh)
    return {"count": 19, "exact": False, "open": [p]}


@case
def a_detail_with_the_centre_lines_of_the_plan_through_it(s):
    sh, got = base(s, corner=True)
    lot(sh)
    x, y = in_the_corner(s, sh)
    sh.line((x, YS[0] - 90), (x, YS[-1] + 40), 0.25)
    sh.line((XS[0] - 90, y), (XS[-1] + 40, y), 0.25)
    return {"count": 19, "exact": False, "open": [(x, y)]}


@case
def a_detail_in_line_in_a_yard_that_runs_the_length_of_the_plan(s):
    sh, got = base(s, beams=True)
    lot(sh, y1=YS[-1] + 170)
    a, b = (v * s.ppi / 2 for v in s.size["C2"])
    p = [thing(s, sh, x, YS[-1] + 170 - b) for x in (XS[1], XS[2])]
    return {"count": 20, "exact": False, "open": p}


@case
def a_detail_that_its_words_name(s):
    sh, got = base(s, corner=True, beams=True)
    lot(sh)
    x, y = in_the_corner(s, sh)
    sh.text(x - 40, y + 60, "DETAIL AT C2 N.T.S.", 7)
    return {"count": 19, "exact": False, "open": [(x, y)]}


@case
def columns_of_the_house_next_door_in_line_with_the_plan(s):
    sh, got = base(s)
    lot(sh, x0=XS[-1], x1=XS[-1] + 250)
    p = [thing(s, sh, XS[-1] + 120, y) for y in YS[1:3]]
    return {"count": 20, "exact": False, "open": p}


@case
def two_lines_from_a_column_to_its_detail_in_the_yard(s):
    sh, got = base(s)
    lot(sh, y1=YS[-1] + 170)
    b = next(q for q in got if q[0] < XS[1] < q[2] and q[3] > YS[-1] - 2)
    x, y = (b[0] + b[2]) / 2, YS[-1] + 100
    m = b[4]
    thing(s, sh, x, y, m)
    for g in (-5, 5):
        sh.line((x + g, b[3]), (x + g, y - 20), 0.25)
    return {"count": 20, "exact": False, "open": [(x, y)]}


@case
def a_mark_that_the_plan_has_once_where_others_repeat(s):
    """one mark that is there once is no set that numbers its columns one by one"""
    S.plain(s)
    s.size = dict(s.size, C5=(12, 24), C3=(14, 20), C9=(12, 24))
    s.stories["C9"] = s.stories["C2"]
    s.schedule(marks=[*s.marks, "C9"])
    sh = s.plan(slab=False)
    flush(s, sh, corner=True)
    lot(sh)
    p = thing(s, sh, 1000, 385, "C9")
    return {"count": 19, "exact": False, "open": [p]}


@case
def a_yard_that_one_line_cuts_from_the_plan(s):
    """the line that ends the slab has columns flush against it: no joint, and what stands beyond it is not shown to stand in the slab"""
    S.plain(s)
    s.size = dict(s.size, C5=(12, 24), C3=(14, 20))
    s.schedule()
    sh = s.plan(slab=False)
    flush(s, sh, edge=False)
    lot(sh, y1=YS[-1] + 170, w=1.0)
    sh.line((XS[0], YS[-1]), (XS[-1], YS[-1]), 1.0)
    a, b = (v * s.ppi / 2 for v in s.size["C2"])
    p = [thing(s, sh, x, YS[-1] + 170 - b) for x in (XS[0] + a, XS[-1] - a)]
    return {"exact": False, "most": 20, "open": p}


def open_corner(s, beams=False, closed=True):
    """A plan with no column in one corner of its slab, where no edge of the slab is proven, and a yard under it."""
    S.plain(s)
    s.size = dict(s.size, C5=(12, 24), C3=(14, 20))
    s.schedule()
    sh = s.plan(slab=False)
    flush(s, sh, corner=True, edge=False, beams=beams)
    if closed:
        sh.path([S.rect(XS[0], YS[0], XS[-1], YS[-1])], w=1.0)
    else:
        for a, b in (((XS[0], YS[0]), (XS[-1], YS[0])), ((XS[0], YS[-1]), (XS[-1], YS[-1]))):
            sh.line(a, b, 1.0)
    lot(sh, y1=YS[-1] + 170)
    return sh


@case
def beams_on_the_inner_lines_and_no_edge_found(s):
    """each outer column hangs on one beam, and stands inside the closest line round the plan; the three at the corners have none and are asked"""
    open_corner(s, beams=True)
    return {"count": 16, "exact": False, "says": "no beam runs from it to a counted column"}


@case
def two_lines_to_a_detail_through_the_edge_of_a_slab_in_a_lot(s):
    """the slab's edge is no closed line of its own: the lot's is the closest, and holds the detail"""
    sh = open_corner(s, beams=True, closed=False)
    x, y = thing(s, sh, XS[2], YS[-1] + 90)
    for g in (-6, 6):
        sh.line((x + g, YS[-1]), (x + g, y - s.size["C2"][1] * s.ppi / 2), 0.3)
    return {"exact": False, "most": 19, "open": [(x, y)]}


@case
def two_lines_to_a_detail_where_no_edge_is_found(s):
    """lines drawn over from a column of the plan look like a beam: where nothing shows the slab's edge they alone tie nothing to it"""
    sh = open_corner(s)
    x, y = thing(s, sh, XS[2], YS[-1] + 90)
    for g in (-6, 6):
        sh.line((x + g, YS[-1]), (x + g, y - s.size["C2"][1] * s.ppi / 2), 0.3)
    return {"exact": False, "most": 19, "open": [(x, y)]}


@case
def a_detail_between_a_slab_and_the_lot_line_round_it(s):
    """the slab has a corner without a column, the lot line runs all round it close by and has columns along every side: it is not the slab's edge"""
    S.plain(s)
    s.size = dict(s.size, C5=(12, 24), C3=(14, 20))
    s.schedule()
    sh = s.plan(slab=False)
    x1, y1, xa, xb, yb = XS[-1], YS[-1], XS[2], XS[3], YS[2]
    sh.path([[(XS[0], YS[0]), (x1, YS[0]), (x1, y1), (xb, y1), (xb, yb), (xa, yb), (xa, y1), (XS[0], y1)]], w=1.0)
    lot(sh, XS[0] - 40, YS[0] - 40, x1 + 40, y1 + 40)
    n = 0
    for j, y in enumerate(YS):
        for i, x in enumerate(XS):
            if (i, j) == (2, 3):
                continue
            s.col(sh, x, y, s.marks[n % 7])
            n += 1
    p = thing(s, sh, (xa + xb) / 2, (yb + y1) / 2 + 20)
    return {"exact": False, "most": n, "open": [p]}


@case
def a_titled_detail_in_the_open_part_of_the_slab(s):
    """in the slab's own space, and its title a little way under it"""
    sh = open_corner(s)
    x, y = thing(s, sh, 1000, 385)
    sh.text(1000, 430, "DETAIL C2", 8)
    return {"exact": False, "most": 19, "open": [(x, y)]}


@case
def a_column_struck_through_with_a_cross(s):
    sh, got = base(s)
    x, y = thing(s, sh, 800, 580)
    for g in (-1, 1):
        sh.line((x - 24, y - 24 * g), (x + 24, y + 24 * g), 1.0)
    return {"count": 20, "exact": False, "open": [(x, y)], "says": "struck through"}


# ── and shown to stand in it ──────────────────────────────────────────────

def _between(words, inset):
    def f(s, words=words, inset=inset):
        """an outline of its own between four columns, with none in it"""
        sh, got = base(s)
        sh.path([S.rect(XS[1] + inset, YS[1] + inset, XS[2] - inset, YS[2] - inset)], w=0.8)
        sh.text((XS[1] + XS[2]) / 2, (YS[1] + YS[2]) / 2, words, 8)
        return {"count": 20, "exact": True, "gone": "more than one place"}
    f.__name__ = f"{words.lower().replace(' ', '_')}_between_four_columns_at_{inset}"
    return case(f)


for _w, _i in (("STAIR A", 0), ("OPEN TO BELOW", 0), ("OPEN TO BELOW", 20), ("ELEV. CORE", 12)):
    _between(_w, _i)


@case
def a_column_off_the_grid_in_a_bay_between_beams(s):
    sh, got = base(s, beams=True)
    thing(s, sh, 800, 580)
    return {"count": 21, "exact": True}


@case
def a_column_in_a_court_is_asked_for_a_true_reason(s):
    sh, got = base(s, beams=True)
    sh.path([S.rect(XS[1] + 20, YS[1] + 20, XS[2] - 20, YS[2] - 20)], w=0.8)
    p = thing(s, sh, 590, 580)
    return {"count": 20, "exact": False, "open": [p], "says": "stands in a closed space", "gone": "more than one place"}


@case
def a_joint_of_two_lines_across_the_slab(s):
    sh, got = base(s)
    for x in (597, 603):
        sh.line((x, YS[0]), (x, YS[-1]), 0.6)
    return {"count": 20, "exact": True}


def crossings(s, yard=False, hole=()):
    """A flat plate whose columns stand where dashed lines cross, in from the slab's edge: no space holds any of them."""
    S.plain(s)
    s.schedule()
    sh = s.plan(slab=False)
    sh.path([S.rect(XS[0] - 45, YS[0] - 45, XS[-1] + 45, YS[-1] + 45)], w=1.0)
    ys = YS + ((YS[-1] + 170,) if yard else ())
    if yard:
        lot(sh, XS[0] - 45, YS[0] - 45, XS[-1] + 45, YS[-1] + 260)
    for x in XS:
        sh.line((x, ys[0]), (x, ys[-1]), 0.4, dashes="[8 4] 0")
    for y in ys:
        sh.line((XS[0], y), (XS[-1], y), 0.4, dashes="[8 4] 0")
    n = 0
    for y in YS:
        for x in XS:
            if (x, y) not in hole:
                s.col(sh, x, y, s.marks[n % 7])
                n += 1
    return sh, n


@case
def columns_at_the_crossings_of_dashed_lines(s):
    """one corner without a column: no edge is proven, and the columns are still one plan's"""
    _sh, n = crossings(s, hole=((XS[-1], YS[0]),))
    return {"count": n}


@case
def columns_at_all_the_crossings(s):
    _sh, n = crossings(s)
    return {"count": n, "exact": True}


@case
def a_row_of_details_on_the_same_dashed_lines_in_the_yard(s):
    """drawn on beyond the slab's edge to a row of details: they are none of the plan's"""
    sh, n = crossings(s, yard=True, hole=((XS[-1], YS[0]),))
    p = [thing(s, sh, x, YS[-1] + 170) for x in XS]
    return {"exact": False, "most": n, "open": p}


@case
def beams_along_every_edge_in_long_lines(s):
    """the sides of a beam drawn as one line through several columns look like lines of the grid, but end at a column"""
    sh, got = base(s, beams=True)
    half = {m: [v * s.ppi / 2 for v in (z * 2 if len(z) == 1 else z)] for m, z in s.size.items()}
    for y, way in ((YS[0], 1), (YS[-1], -1)):
        for g in (5, 15):
            sh.line((XS[0] + 2 * half["C1"][0], y + way * g), (XS[-1] - 10, y + way * g), 0.4)
    for x, way in ((XS[0], 1), (XS[-1], -1)):
        for g in (5, 15):
            sh.line((x + way * g, YS[0] + 20), (x + way * g, YS[-1] - 20), 0.4)
    return {"count": 20, "exact": True}


@case
def a_footing_round_every_column(s):
    sh, got = base(s)
    for b in got:
        sh.path([S.rect(b[0] - 14, b[1] - 14, b[2] + 14, b[3] + 14)], w=0.4)
    return {"count": 20, "exact": True}


@case
def drop_panels_that_the_edge_and_the_columns_cut(s):
    """at the slab's edge a panel goes round the part of its column that is in the slab, and a column across it cuts it in two"""
    sh, got = base(s)
    x0, y0, x1, y1 = XS[0], YS[0], XS[-1], YS[-1]
    for b in got:
        side, over = b[0] <= x0 + 2 or b[2] >= x1 - 2, b[1] <= y0 + 2 or b[3] >= y1 - 2
        p, q = (0 if side and not over else 20), (0 if over and not side else 20)      # along the edge only, as deep as the column
        sh.path([S.rect(max(b[0] - p, x0), max(b[1] - q, y0), min(b[2] + p, x1), min(b[3] + q, y1))], w=0.4)
    return {"count": 20, "exact": True}


@case
def the_title_of_the_plan_right_under_a_column(s):
    sh, got = base(s)
    b = got[17]
    sh.text((b[0] + b[2]) / 2, b[3] + 14, "2ND FLOOR FRAMING PLAN", 16)
    return {"count": 20, "exact": True}


@case
def a_detail_with_its_own_outline_round_it_in_the_corner(s):
    """a frame that few of the columns have is no drop panel"""
    sh, got = base(s, corner=True)
    lot(sh)
    x, y = thing(s, sh, 1000, 385)
    sh.path([S.rect(x - 40, y - 40, x + 40, y + 40)], w=0.5)
    return {"count": 19, "exact": False}


@case
def every_bay_ruled_by_one_line(s):
    """beams drawn as one line each, from column to column: at an inner column four bays meet, and no space holds the most of the columns"""
    sh, got = base(s)
    for x in XS:
        sh.line((x, YS[0] + 1), (x, YS[-1] - 1), 0.6, dashes="[14 4] 0")
    for y in YS:
        sh.line((XS[0] + 1, y), (XS[-1] - 1, y), 0.6, dashes="[14 4] 0")
    return {"count": 20, "exact": True}


# ── words at a mark: whatever is not known to be harmless ─────────────────

def _worded(words, where):
    def f(s, words=words, where=where):
        sh, got = base(s)
        x, y = thing(s, sh, 800, 580, "C3", "dark", f"C3 {words}" if where == "in line" else "C3")
        a, b = (v * s.ppi / 2 for v in s.size["C3"])
        if where == "under":
            sh.text(x + a + 8 + len(words) * 2.0, y + 10, words, 7)
        elif where == "leader":
            sh.line((x - a, y + b), (x - a - 24, y + b + 24), 0.3)
            sh.text(x - a - 28 - len(words) * 2.0, y + b + 24, words, 7)
        elif where == "beside":
            sh.text(x + a + 36 + len(words) * 2.0, y, words, 7)
        return {"count": 20, "exact": False, "open": [(x, y)]}
    f.__name__ = "_".join(("the", "words", re.sub(r"[^a-z0-9]+", "_", words.lower()).strip("_"), where.replace(" ", "_")))
    return case(f)


for _w, _at in (("FUTURE", "in line"), ("N.I.C.", "under"), ("TEMP. SHORE", "leader"), ("BY OTHERS", "beside"), ("(E)", "in line"), ("DN", "under"), ("GRIFFIN", "under"),
                ("STARTS THIS LEVEL", "leader"), ("PHASE 2", "beside")):
    _worded(_w, _at)


@case
def harmless_words_at_the_marks(s):
    """sizes, bars, elevations, tags of beams and walls: none says anything against the column it stands at"""
    sh, got = base(s)
    for (x0, y0, x1, y1, m), words in zip([b for b in got if b[0] < XS[3]], ("12x24", "8-#8 VERT.", "EL. +10'-4\"", "B-12", "SW1", "#3@12 TIES", "TYP.", "(12x24)", "CONC. COL.",
                                                                              "T.O.S. +10.33'", "W12x26", "2'-0\"")):
        sh.text(x1 + 10 + len(words) * 2.0, y0 + 5, words, 7)
    return {"count": 20, "exact": True}


@case
def a_post_right_under_the_heading_of_a_legend(s):
    """with nothing but its mark beside it, it is a column until somebody says it is a sample"""
    sh, got = base(s)
    sh.line((XS[-1], 560), (1200, 560), 0.5)
    sh.text(1212, 505, "LEGEND", 9)
    p = thing(s, sh, 1200, 570)
    return {"exact": False, "most": 21, "open": [p]}


@case
def a_post_with_words_beside_it_under_the_heading_of_a_legend(s):
    """clear of the slab, of no scheduled size, and its words are no line of a key"""
    sh, got = base(s)
    sh.text(1212, 505, "LEGEND", 9)
    a = 14 * s.ppi / 2
    sh.path([S.rect(1200 - a, 565 - a, 1200 + a, 565 + a)], fill=A_FILL["dark"])
    words = "CANOPY POST ABOVE ENTRANCE"
    sh.text(1200 + a + 8 + len(words) * 2.2, 565, words, 7)
    return {"count": 20, "exact": False, "open": [(1200, 565)]}


@pytest.mark.parametrize("name", list(CASES))
def test_a_column_is_shown_to_stand_in_the_plan(tmp_path, name):
    s = A.Set(A.name_number(name) * 100)
    S.holds(s, dict(CASES[name](s), judge=False), tmp_path)


def _slabs(boxes, near, lines=()):
    """The spaces round these columns, as shares of the outline of each, on a sheet with no more on it than `lines`."""
    slabs = V.Slabs.__new__(V.Slabs)
    slabs.boxes, slabs.near, slabs.paper, slabs.round, slabs.own, slabs.edges, slabs.grid, slabs.one = boxes, near, set(), set(), {}, list(lines), [], set()
    slabs.faces, slabs.slices = np.zeros((500, 600), dtype=np.int32), []
    return slabs


def test_a_column_that_shares_no_space_of_the_slab_is_not_shown_to_be_in_it():
    box = lambda x, y: (x - 5.0, y - 9.0, x + 5.0, y + 9.0)                                            # noqa: E731
    five = [box(100, 100), box(220, 110), box(330, 190), box(140, 290), box(290, 330)]
    slab = [{1: 1.0}] * 5
    out = lambda boxes, near, marks=(), lines=(): sorted(_slabs(boxes, near, lines).by_themselves([1] * len(boxes), marks or ["C1"] * len(boxes)))      # noqa: E731
    assert out(five + [box(400, 60)], slab + [{2: 1.0}]) == [5]                                        # a closed space of its own
    assert out(five + [box(400, 60)], slab + [{2: 0.7, 1: 0.3}]) == [5]                                # and leaning on the rim of the slab
    assert out(five + [box(400, 60), box(450, 75)], slab + [{2: 1.0}] * 2) == [5, 6]                   # two in one space
    assert out(five + [box(330, 110)], slab + [{2: 1.0}]) == [5]                                       # in line with others, both ways
    assert out(five + [box(330, 110)], slab + [{2: 0.5, 3: 0.5}], lines=[(330, 0, 330, 400)]) == [5]   # and with a line through it
    beam = [(225, y, 325, y) for y in (106, 114)]
    down = [(x, 119, x, 181) for x in (326, 334)]
    assert out(five + [box(330, 110)], slab + [{2: 0.5, 3: 0.5}], lines=beam + down) == []             # beams run from it to two columns of the slab
    assert out(five + [box(330, 110)], slab + [{2: 0.5, 3: 0.5}], lines=beam) == [5]                   # one may be drawn over from that column, with no edge found
    assert out(five + [box(330, 110)], slab + [{2: 0.5, 3: 0.5}], lines=beam[:1]) == [5]               # one line is no beam
    marks = ["C1", "C2", "C3", "C4", "C5", "C6"]
    assert out(five + [box(400, 60)], slab + [{2: 1.0}], marks) == []                                  # each mark names one column
    assert out(five + [box(400, 60)], slab + [{2: 1.0}], marks[:5] + ["C2"]) == [5]
    assert out(five + [box(400, 60)], slab + [{2: 1.0}], ["C1", "C1", "C2", "C2", "C1", "C3"]) == [5]  # a mark that is there once among some that repeat


@pytest.mark.parametrize("text, ok", [
    ("12X24", True), ("8-#8 VERT", True), ("#3@12\" TIES", True), ("EL. +10'-4\"", True), ("C2", True), ("SW-3", True), ("W12X26", True), ("TYP.", True), ("(12X24)", True),
    ("SEE DETAIL 4/S-501", True), ("CONC. COLUMN", True), ("SEE COLUMN SCHEDULE", True),
    ("ABOVE", False), ("FUTURE", False), ("N.I.C.", False), ("(E)", False), ("DN", False), ("VERT", False), ("DETAIL", False), ("PHASE 2", False), ("GRIFFIN", False), ("SIM. OPP. HAND", False),
    ("C2 UP", False), ("EXISTING", False), ("8-#8 BELOW", False)])
def test_every_word_at_a_mark_is_known_to_be_harmless_or_is_asked(text, ok):
    assert CM._harmless(text, {"C2"}) == ok
