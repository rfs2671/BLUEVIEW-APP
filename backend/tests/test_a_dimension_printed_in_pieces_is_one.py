"""A dimension printed with spaces (5' - 6") is ONE dimension, and a dimension line that runs on past its ticks ends at them.

A set printed no scale and nineteen of its dimensions agreed where twenty are needed. The dimensions were there: they are
printed 5' - 6", which a PDF hands over as three words, so each was read as two halves, both wrong; and with every line on
one layer the dimension line, which overruns its ticks, was measured to the wall line it met beyond them. The proof asked of
a scale is unchanged (lib.plan_scale.dims_only_scale); what is read is. Every sheet here is generated, with its truth.

WRITTEN TO FAIL ON A TREE WITHOUT THE CHANGE by assertion."""
from __future__ import annotations

import importlib
import os
import random
import re
import sys
from fractions import Fraction
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

from lib import plan_door_leaves as dl  # noqa: E402
from lib import plan_scale as ps  # noqa: E402
from tests import _generated_plan_set as gen  # noqa: E402

DIM = re.compile(r"\d+'-\d+(?: \d+/\d+)?\"$")


def _pieces(text, box, direction, rng, gap=None, shift=0.0):
    """The words `text` (12'-4 1/2") falls into when it is printed 12' - 4 1/2", in the reading direction."""
    ft, rest = text.split("-", 1)
    parts = [ft, "-", *rest.split(" ")]
    if rng.random() < 0.3:
        parts = [ft + " -".replace(" ", ""), *rest.split(" ")]       # the dash on the feet: 12'- 4"
    x0, y0, x1, y1 = box
    along0, along1, a, b = (x0, x1, y0, y1) if direction == "ltr" else (y0, y1, x0, x1)
    h = b - a
    gap = h * rng.uniform(0.15, 0.45) if gap is None else gap
    wide = [3.0 * len(p) for p in parts]
    at = (along0 + along1) / 2 - (sum(wide) + gap * (len(parts) - 1)) / 2
    out = []
    for i, (p, w) in enumerate(zip(parts, wide)):
        lo, hi = at, at + w
        at = hi + gap
        s = shift if i else 0.0
        if direction == "ltr":
            out.append((p, lo, a + s, hi, b + s, direction))
        else:                                                     # "btt" reads up the sheet
            m = along0 + along1
            out.append((p, a + s, m - hi, b + s, m - lo, direction))
    return out


def in_pieces(page, rng, **how):
    words = []
    for w in page.directed_word_boxes:
        words += _pieces(w[0], w[1:5], w[5], rng, **how) if DIM.match(w[0]) else [w]
    page.directed_word_boxes = words
    return page


def _join():
    assert hasattr(ps, "join_dimensions"), "lib.plan_scale reads a dimension printed in pieces as its halves"
    return ps.join_dimensions


@pytest.mark.parametrize("text,inches", [("5'-6\"", 66), ("12'-4 1/2\"", 148.5), ("0'-9\"", 9), ("101'-11 7/8\"", 1223.875), ("7'-0\"", 84)])
@pytest.mark.parametrize("direction", ["ltr", "btt"])
def test_the_pieces_are_one_dimension_with_the_box_of_all(text, inches, direction):
    box = (100.0, 200.0, 160.0, 209.0) if direction == "ltr" else (100.0, 200.0, 109.0, 260.0)
    for seed in range(12):
        words = _pieces(text, box, direction, random.Random(seed))
        random.Random(seed).shuffle(words)                        # the order the PDF holds them in is not the reading order
        got = ps.dimension_words(_join()(words))
        assert [g[2] for g in got] == [inches], (seed, got)
        joined = _join()(words)
        assert len(joined) == len(words)
        b = joined[got[0][0]]
        assert (b[1], b[2], b[3], b[4]) == (min(w[1] for w in words), min(w[2] for w in words), max(w[3] for w in words), max(w[4] for w in words))


def test_a_dimension_in_one_word_is_left_as_it_is():
    words = [("5'-6\"", 10.0, 10.0, 40.0, 19.0, "ltr"), ("KITCHEN", 60.0, 10.0, 99.0, 19.0, "ltr"), ("36\"", 10.0, 50.0, 20.0, 59.0, "ltr"),
             ("5'", 200.0, 50.0, 210.0, 59.0, "ltr")]
    assert _join()(words) == words


@pytest.mark.parametrize("how", [dict(gap=9.0 * 1.2), dict(shift=5.0)])
def test_pieces_that_do_not_stand_together_are_never_joined(how):
    words = _pieces("8'-6\"", (100.0, 200.0, 160.0, 209.0), "ltr", random.Random(3), **how)
    assert 102 not in [g[2] for g in ps.dimension_words(_join()(words))]


def _row(*parts, x=100.0, h=9.0, gap=2.0):
    out = []
    for p in parts:
        w = 4.0 * len(p)
        out.append((p, x, 200.0, x + w, 200.0 + h, "ltr"))
        x += w + gap
    return out


@pytest.mark.parametrize("parts", [("5'", "-", "14\""), ("5'", "-", "6", "3/2\""), ("-", "7'", "-", "4\""), ("+", "7'", "-", "4\""), ("5'", "-", "KITCHEN"),
                                   ("5'-",), ("-", "6\""), ("5'", "-", "6")])
def test_what_is_no_length_is_none_and_neither_is_its_half(parts):
    assert ps.dimension_words(_join()(_row(*parts))) == []


def test_two_dimensions_side_by_side_stay_two():
    words = _row("5'", "-", "6\"") + _row("7'", "-", "8\"", x=130.0)
    assert sorted(g[2] for g in ps.dimension_words(_join()(words))) == [66, 92]


# ── whole sheets ────────────────────────────────────────────────────────────

def test_a_sheet_whose_dimensions_are_in_pieces_proves_its_scale():
    for n, paper in enumerate((Fraction(1, 8), Fraction(3, 16), Fraction(1, 4), Fraction(3, 8))):
        rng = random.Random(100 + n)
        case = gen.scale_sheet(rng, paper=paper, plot_error=0.0, where="none", n_dims=40, style="slash", extension=True)
        view = next(v for v in ps.read_sheet(in_pieces(case.page, rng)).viewports if v.dimensions)
        assert view.verified, (paper, view.refusal)
        assert view.scale_from == "dimensions" and abs(view.pt_per_in / case.drawn_pt_per_in - 1) < 1e-9


def test_never_a_wrong_scale_over_generated_sheets_in_pieces():
    rng, verified = random.Random(20261227), 0
    for i in range(140):
        case = gen.scale_sheet(rng, where=rng.choice((None, "none", "none")))
        how = rng.choice(({}, {}, dict(gap=rng.uniform(0.5, 14.0)), dict(shift=rng.uniform(0.0, 6.0))))
        for v in ps.read_sheet(in_pieces(case.page, rng, **how)).viewports:
            if v.verified or v.borrowed:
                verified += 1
                assert abs(v.pt_per_in / case.drawn_pt_per_in - 1) <= 0.005, (i, case.where, case.drawn_pt_per_in, v.pt_per_in, v.scale_from)
    assert verified > 15


# ── the line that runs on past its ticks ────────────────────────────────────

def _overrun(style, before, after, horizontal=True, halves=False, second=None):
    """A 222 pt dimension whose line overruns its ends by `before` and `after`, where it meets a line of the drawing."""
    pg = gen.FakePage()
    a, b = 400.0, 622.0
    P = (lambda s, t: (s, 600.0 + t)) if horizontal else (lambda s, t: (600.0 + t, s))
    pg.line("0", P(a - before, 0), P(b + after, 0))
    for s in (a, b):
        r = 3.2
        if style == "slash" and halves:
            pg.line("0", P(s - r, r), P(s, 0))
            pg.line("0", P(s, 0), P(s + r, -r))
        elif style == "slash":
            k = second if (second and s == b) else r
            pg.line("0", P(s - k, k), P(s + k, -k))
        pg.line("0", P(s, -4.0), P(s, 14.0))                      # the extension line
    for s in ([a - before] if before else []) + ([b + after] if after else []):
        pg.line("0", P(s, -60.0), P(s, 60.0))                     # a wall, on the same layer
    w = "12'-4\""
    c = (a + b) / 2
    pg.word(w, (c - 16, 590.0, c + 16, 599.0) if horizontal else (590.0, c - 16, 599.0, c + 16), "ltr" if horizontal else "btt")
    S, lay = ps._segments(pg)
    return ps.measure_dimension(pg.directed_word_boxes[0], S, lay, {True: ps._axis_pieces(S, True), False: ps._axis_pieces(S, False)})


@pytest.mark.parametrize("horizontal", [True, False])
@pytest.mark.parametrize("halves", [True, False])
@pytest.mark.parametrize("before,after", [(6.0, 6.0), (0.0, 6.0), (6.75, 0.0), (0.0, 0.0), (12.0, 12.0)])
def test_the_dimension_ends_at_its_ticks(before, after, halves, horizontal):
    got, why = _overrun("slash", before, after, horizontal, halves)
    assert got is not None, why
    assert abs(got - 222.0) <= 0.1, got


def test_ticks_that_are_not_alike_change_nothing():
    """One slash is twice the other: which is the tick is not known, and the line is read as it always was."""
    got, _ = _overrun("slash", 0.0, 8.0, second=6.4)
    assert got is None or abs(got - 230.0) <= 0.1


# ── the doors use the same proven scale ─────────────────────────────────────

def _door_scale(page):
    assert hasattr(dl, "page_scale"), "the doors take only a printed scale"
    return dl.page_scale(page, page.directed_word_boxes)


def test_a_sheet_that_prints_no_scale_gives_its_doors_the_proven_one():
    rng = random.Random(7)
    case = gen.scale_sheet(rng, paper=Fraction(1, 4), plot_error=0.0, where="none", n_dims=40, style="slash", extension=True)
    assert _door_scale(in_pieces(case.page, rng)) == 1.5


def test_a_printed_scale_is_taken_as_it_was():
    case = gen.scale_sheet(random.Random(8), paper=Fraction(1, 4), plot_error=0.0, where="title block", n_dims=2, style="slash")
    assert _door_scale(case.page) == dl.sheet_scale(case.page.directed_word_boxes) == 1.5


def test_too_few_dimensions_give_the_doors_no_scale():
    case = gen.scale_sheet(random.Random(9), paper=Fraction(1, 4), plot_error=0.0, where="none", n_dims=12, style="slash", extension=True)
    assert _door_scale(case.page) is None


def test_a_second_drawing_of_unknown_scale_leaves_the_doors_without_one():
    case = gen.scale_sheet(random.Random(7), paper=Fraction(1, 8), plot_error=0.0, where="none", n_dims=40, style="slash", extension=True)
    assert _door_scale(case.page) == 0.75
    pg = gen.scale_sheet(random.Random(7), paper=Fraction(1, 8), plot_error=0.0, where="none", n_dims=40, style="slash", extension=True).page
    x0, y0 = 1200.0, 900.0
    for k in range(3):
        pg.poly("A-WALL", [(x0 + 9 * k, y0 + 9 * k), (2250.0 - 9 * k, y0 + 9 * k), (2250.0 - 9 * k, 1650.0 - 9 * k), (x0 + 9 * k, 1650.0 - 9 * k)])
    assert _door_scale(pg) is None
    assert _door_scale(gen.FakePage()) is None
