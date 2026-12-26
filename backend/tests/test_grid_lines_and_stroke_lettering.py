"""GRID LINES, THE X/Y ZERO AND STROKE LETTERING of a sleeve shop drawing, on made-up sheets (no customer drawing).

A grid line counts only when a printed dimension between two lines agrees with the drawing; a coordinate zero only when most columns give one and the
same; a letter only when one letter fits and no other does."""
from __future__ import annotations

import math
import random
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib import plan_grid_lines as G  # noqa: E402
from lib import plan_sleeve_sizes as Z  # noqa: E402
from lib import plan_stacks as S  # noqa: E402
from lib import plan_stroke_text as T  # noqa: E402

PPI = 1.5


# ── a made-up framing sheet ─────────────────────────────────────────────────

def _turn(p, deg, about=(700.0, 700.0)):
    a = math.radians(deg)
    x, y = p[0] - about[0], p[1] - about[1]
    return about[0] + x * math.cos(a) - y * math.sin(a), about[1] + x * math.sin(a) + y * math.cos(a)


def _circle(c, r):
    pts = [(c[0] + r, c[1]), (c[0], c[1] + r), (c[0] - r, c[1]), (c[0], c[1] - r)]
    k = 0.5523 * r
    off = [(0, k), (-k, 0), (0, -k), (k, 0)]
    it = []
    for i in range(4):
        a, b = pts[i], pts[(i + 1) % 4]
        it.append(("c", a, (a[0] + off[i][0], a[1] + off[i][1]), (b[0] - off[(i + 1) % 4][0], b[1] - off[(i + 1) % 4][1]), b))
    return {"items": it, "rect": (c[0] - r, c[1] - r, c[0] + r, c[1] + r), "filled": False, "layer": "GRID", "width": 0.5}


def _word(t, x, y, w=20.0, h=8.0):
    return (t, x - w / 2, y - h / 2, x + w / 2, y + h / 2, "ltr")


def _feet(v):
    ft, rest = divmod(v, 12)
    whole = int(rest)
    f = {0: "", 0.25: " 1/4", 0.5: " 1/2", 0.75: " 3/4"}[round(rest - whole, 2)]
    return f"{int(ft)}'-{whole}{f}\""


def sheet(xs=(0.0, 186.5, 400.0), ys=(0.0, 240.25), deg=0.0, wrong=None, figures=True, bent=False):
    """Lines 1 2 3 (up the page) and A B (across), inches; a figure between each two neighbours."""
    drawings, boxes = [], []
    x0, y0 = 300.0, 300.0
    X, Y = [x0 + v * PPI for v in xs], [y0 + v * PPI for v in ys]

    def line(a, b, name):
        a, b = _turn(a, deg), _turn(b, deg)
        L = math.dist(a, b)
        u = ((b[0] - a[0]) / L, (b[1] - a[1]) / L)
        c = (a[0] - u[0] * 12, a[1] - u[1] * 12)
        drawings.append(_circle(c, 12.0))
        drawings.append({"items": [("l", a, b)], "rect": (min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])), "filled": False, "layer": "GRID", "width": 0.5})
        boxes.append(_word(name, c[0], c[1], 8.0))
    for i, x in enumerate(X):
        line((x, y0 - 100), (x, Y[-1] + 60), str(i + 1))
    for i, y in enumerate(Y):
        line((x0 - 100, y), (X[-1] + 60, y), "ABCDEF"[i])
    if figures:
        for i in range(len(xs) - 1):
            v = xs[i + 1] - xs[i] + (wrong or {}).get(i, 0.0)
            boxes.append(_word(_feet(v), *_turn(((X[i] + X[i + 1]) / 2, y0 - 80), deg), 44.0))
        for i in range(len(ys) - 1):
            boxes.append(_word(_feet(ys[i + 1] - ys[i]), *_turn((x0 - 80, (Y[i] + Y[i + 1]) / 2), deg), 44.0))
    if bent:
        c = (X[-1] + 200, y0 - 100)
        drawings.append(_circle(c, 12.0))
        boxes.append(_word("9", *c, 8.0))
        a, b = (c[0], c[1] + 12), (c[0] - 120, c[1] + 300)
        drawings.append({"items": [("c", a, (a[0], a[1] + 120), (b[0] + 60, b[1] - 60), b)], "rect": (b[0], a[1], a[0], b[1]), "filled": False, "layer": "GRID", "width": 0.5})
    return SimpleNamespace(drawings=drawings, directed_word_boxes=boxes), X, Y


def test_a_grid_is_proven_by_the_dimensions_printed_between_its_lines():
    pg, X, Y = sheet()
    g = G.read_grids(pg, PPI)
    assert g["status"] == "proven", g["why"]
    assert {ln["name"] for ln in g["lines"]} == {"1", "2", "3", "A", "B"}
    at = (X[1] + 30.25 * PPI, Y[0] + 12.5 * PPI)
    d = G.to_grid(at, g, PPI)
    assert (d["x"]["grid"], d["x"]["side"]) == ("2", "right") and d["x"]["distance_in"] == pytest.approx(30.25, abs=0.05)
    assert (d["y"]["grid"], d["y"]["side"]) == ("A", "below") and d["y"]["distance_in"] == pytest.approx(12.5, abs=0.05)
    assert d["x"]["foot_pt"] == [pytest.approx(X[1], abs=0.1), pytest.approx(at[1], abs=0.1)]


@pytest.mark.parametrize("deg", [7.0, 23.5, -31.0])
def test_a_turned_grid_is_measured_square_to_its_lines(deg):
    pg, X, Y = sheet(deg=deg)
    g = G.read_grids(pg, PPI)
    assert g["status"] == "proven", g["why"]
    at = _turn((X[1] + 30.25 * PPI, Y[0] + 12.5 * PPI), deg)
    d = G.to_grid(at, g, PPI)
    assert sorted([(d[k]["grid"], round(d[k]["distance_in"] * 4) / 4) for k in ("x", "y")]) == [("2", 30.25), ("A", 12.5)]


def test_lines_without_a_printed_dimension_are_not_a_proven_grid():
    pg, _X, _Y = sheet(figures=False)
    g = G.read_grids(pg, PPI)
    assert g["status"] == "not_proven" and not g["lines"] and g["why"]
    assert G.to_grid((400.0, 400.0), g, PPI) is None


def test_a_figure_that_contradicts_the_drawing_refuses_its_line():
    pg, X, Y = sheet(wrong={1: 9.0})
    g = G.read_grids(pg, PPI)
    assert "3" not in {ln["name"] for ln in g["lines"]}
    assert "3" in {q["name"] for q in g["left_out"]}


def test_the_wrong_scale_proves_nothing_and_no_scale_says_so():
    pg, _X, _Y = sheet()
    assert G.read_grids(pg, PPI * 2)["status"] == "not_proven"
    assert "scale" in G.read_grids(pg, None)["why"]
    assert G.read_grids(pg, [PPI, PPI * 2])["status"] == "proven"


def test_a_curved_line_is_named_and_never_straightened():
    pg, _X, _Y = sheet(bent=True)
    g = G.read_grids(pg, PPI)
    assert "9" not in {ln["name"] for ln in g["lines"]}
    assert {"name": "9", "why": "its line is curved"} in g["left_out"]


def test_a_sheet_without_bubbles_prints_no_grid():
    assert G.read_grids(SimpleNamespace(drawings=[], directed_word_boxes=[]), PPI)["status"] == "none_printed"


# ── X and Y at the columns ──────────────────────────────────────────────────

def datum_sheet(corner=(0.0, 0.0), n=12, stray=0, seed=3):
    """Columns 24 x 12 and 12 x 24 by turns, with X and Y printed for the point `corner` of each."""
    rng = random.Random(seed)
    zero, cols, boxes = (200.0, 1200.0), [], []
    for i in range(n):
        w, h = (24.0, 12.0) if i % 2 else (12.0, 24.0)
        vx, vy = 60.0 + (i % 4) * 190.0 + rng.randrange(40), 70.0 + (i // 4) * 210.0 + rng.randrange(40)
        x, y = zero[0] + vx * PPI, zero[1] - vy * PPI
        x0, y0 = x - corner[0] * w * PPI, y - corner[1] * h * PPI
        cols.append([(x0, y0), (x0 + w * PPI, y0), (x0 + w * PPI, y0 + h * PPI), (x0, y0 + h * PPI)])
        off = 31.0 if i < stray else 0.0
        boxes += [_word(f"X:{_feet(vx + off)}", x + 50, y - 30, 50), _word(f"Y:{_feet(vy + off)}", x + 50, y - 21, 50)]
    return boxes, cols, zero


@pytest.mark.parametrize("corner,name", [((0.5, 0.5), "centre"), ((0.0, 0.0), "upper left corner"), ((1.0, 1.0), "lower right corner")])
def test_the_zero_is_found_and_so_is_the_point_of_the_column_it_names(corner, name):
    boxes, cols, zero = datum_sheet(corner)
    z = G.read_datum(boxes, cols, PPI)
    assert z and z["names"] == name and z["columns"] == 12 and z["y_up"] is True
    assert z["at_pt"] == [pytest.approx(zero[0], abs=0.6), pytest.approx(zero[1], abs=0.6)]
    d = G.to_datum((zero[0] + 100 * PPI, zero[1] - 40 * PPI), z["at_pt"], z["y_up"], PPI)
    assert d["x"]["distance_in"] == pytest.approx(100, abs=0.5) and d["y"]["distance_in"] == pytest.approx(40, abs=0.5)


def test_columns_all_of_one_size_do_not_say_which_point_is_meant():
    boxes, cols, _z = datum_sheet((0.5, 0.5))
    same = []
    for p in cols:
        cx, cy = (p[0][0] + p[2][0]) / 2, (p[0][1] + p[2][1]) / 2
        same.append([(cx - 9, cy - 9), (cx + 9, cy - 9), (cx + 9, cy + 9), (cx - 9, cy + 9)])
    assert G.read_datum(boxes, same, PPI) is None


def test_figures_that_do_not_agree_on_one_zero_give_none():
    boxes, cols, _z = datum_sheet((0.0, 0.0), stray=6)
    assert G.read_datum(boxes, cols, PPI) is None
    assert G.read_datum(boxes, cols, None) is None


# ── lettering drawn as strokes ──────────────────────────────────────────────

def write(text, x=100.0, y=100.0, h=9.0, wide=0.9, seed=None, gap=5.0):
    """The strokes of a line of text, `h` high, its top at y; `seed` shakes every point a little, as another cut of the font would."""
    rng = random.Random(seed)
    k, out = h / 21.0, []
    marks = {'"': "2,21 2,14|6,21 6,14", "-": "2,9 12,9", "/": "14,24 0,-4"}
    for ch in text:
        if ch == " ":
            x += 12 * k * wide
            continue
        polys = [[tuple(float(v) for v in q.split(",")) for q in st.split()] for st in (marks.get(ch) or T._FONT[ch]).split("|")]
        x0, x1 = min(p[0] for q in polys for p in q), max(p[0] for q in polys for p in q)
        for q in polys:
            out.append([(x + ((a - x0) * wide + rng.uniform(-.35, .35) * (seed is not None)) * k, y + (21.0 - b + rng.uniform(-.35, .35) * (seed is not None)) * k) for a, b in q])
        x += ((x1 - x0) * wide + gap) * k
    return out


@pytest.mark.parametrize("text", ['4" UP&DN', '1-1/2" DHW DN', '3/4" DHW UP', '2" DN', '6" UP'])
@pytest.mark.parametrize("seed", [None, 1, 2])
def test_a_riser_note_is_read_from_its_strokes(text, seed):
    assert T.read_block(write(text, seed=seed)) == [text]


def test_two_lines_are_two_lines():
    assert T.read_block(write('1" UP') + write('3/4" DN', y=114.0)) == ['1" UP', '3/4" DN']


@pytest.mark.parametrize("seed", range(12))
def test_a_shaken_letter_is_read_right_or_not_at_all(seed):
    text = '1-1/4" DCW UP&DN'
    got = T.read_block(write(text, seed=seed))
    assert len(got) == 1 and len(got[0]) == len(text)
    assert all(g in (t, "?") for g, t in zip(got[0], text)), got


@pytest.mark.parametrize("seed", range(20))
def test_scribble_is_never_a_pipe_size(seed):
    rng = random.Random(seed)
    polys = [[(100 + 11 * k + rng.uniform(0, 8), 100 + rng.uniform(0, 9)) for _ in range(7)] for k in range(6)]
    assert not any(Z.parse_line(t) for t in T.read_block(polys))


def test_the_note_nearest_the_tag_is_its_own():
    own, other = write('4" UP&DN', x=120.0), write('3" DN', x=230.0)
    assert [t for _b, t in T.blocks(own + other)] == [['4" UP&DN'], ['3" DN']]
    assert S._note_by_strokes({"left": [], "right": own + other}, 100.0, 17.0) == {"right": ['4" UP&DN']}
    # a note on the other side that stands far off is a neighbour's
    far = write('6" UP', x=-60.0)
    assert S._note_by_strokes({"left": far, "right": own}, 100.0, 17.0) == {"right": ['4" UP&DN']}
    assert S._note_by_strokes({"left": [], "right": []}, 100.0, 17.0) is None


def test_the_nearest_note_wins_on_the_left_too():
    own, other = write('3" UP', x=50.0), write('8" DN', x=-60.0)
    got = S._note_by_strokes({"left": own + other, "right": []}, 100.0, 17.0)
    assert got == {"left": ['3" UP']}
