"""The structural plan against the architect's plan, whatever way the architect paints concrete: a fill proven by the members when no legend says it, a
legend on a sheet of its own, a fill cut into triangles, a core round a named room, and a column only the architect draws."""
import math
import os
import random
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from lib import plan_clash_concrete as X            # noqa: E402
from lib import plan_structure_vs_arch as V         # noqa: E402
from tests.test_structure_vs_architect import CONC, PPI, Page, body, col_row, four, legend, on, poly_shape, shape, wall_row      # noqa: E402

DARK = (90, 90, 90)
WALLS = (214, 200, 160)


def check(rows, pages, index=()):
    summary = {"pairs": [{"level": lv, "registration": {"rms_in": 0.4, "max_in": 1.0}} for lv in sorted({x["level"] for x in rows})]}
    return V.check({"rows": rows, "summary": summary}, lambda ref: pages[ref["page_id"]], index_rows=index)


def columns(n, level="FLOOR_1", y=600, w=12, h=24):
    return [col_row(level, 400 + 60 * i, y + 90 * (i % 3), w, h) for i in range(n)]


def painted(rows, fill=CONC, skip=()):
    return [shape(r["polygon_a"][0][0], r["polygon_a"][0][1], r["polygon_a"][2][0], r["polygon_a"][2][1], fill) for k, r in enumerate(rows) if k not in skip]


def of_kind(out, el):
    return [i for i in out["items"] if i["element"] == el]


# ── which fill is concrete, without a legend ────────────────────────────────────────────────────────────────

def test_the_one_fill_under_nearly_all_the_members_is_the_concrete():
    rows = columns(10)
    out = check(rows, {"A14": Page(painted(rows, DARK, skip=(4,)) + [shape(100, 100, 900, 106, WALLS)])})
    assert out["not_checked"] == [] and len(out["members"]) == 10
    lone, = of_kind(out, "column")
    assert lone["differences"] == ["not_drawn"]


@pytest.mark.parametrize("why, rows, drawings", [
    ("too few members", columns(5), painted(columns(5), DARK)),
    ("covers too few", columns(10), painted(columns(10), DARK, skip=(1, 4, 7))),
    ("a fill over the whole floor", columns(10), [shape(300, 500, 1100, 900, DARK)]),
    ("the fill of every partition too", columns(10), painted(columns(10), DARK) + [shape(380, 560 + 12 * k, 1000, 566 + 12 * k, DARK) for k in range(20)]),
])
def test_a_fill_that_does_not_match_the_members_is_not_taken_and_the_reason_is_true(why, rows, drawings):
    out = check(rows, {"A14": Page(drawings)})
    # the columns he draws nothing of are told as one line of their own (3 of the second case); no size or place is told of any
    assert [(i["element"], i["count"]) for i in out["items"]] == ([("not_shown", [3, 0])] if why == "covers too few" else []), why
    gap, = X.plan_difference_gaps(out, "t")
    assert "no one fill matches the structural columns and walls" in gap["line"]


def test_a_legend_on_a_sheet_of_its_own_is_read_and_must_cover_the_members():
    rows = columns(4)
    d, w = legend(concrete_fill=DARK)
    index = [{"page_id": "A0", "sheet_number": "A-002", "sheet_title": "SYMBOLS AND WALL TYPES"}]
    assert check(rows, {"A14": Page(painted(rows, DARK)), "A0": Page(d, w)}, index)["not_checked"] == []
    assert check(rows, {"A14": Page(painted(rows, WALLS)), "A0": Page(d, w)}, index)["not_checked"]


# ── a fill cut into pieces ──────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("seed", range(8))
def test_a_column_painted_as_triangles_is_one_body_of_its_own_size(seed):
    rng = random.Random(seed)
    rows = columns(8, w=rng.choice([10, 12, 16]), h=rng.choice([20, 24, 30]))
    d, w = legend()
    for r in rows:
        a, b, c, e = [tuple(q) for q in r["polygon_a"]]
        if rng.random() < 0.5:
            d += [poly_shape([a, b, c], CONC), poly_shape([a, c, e], CONC)]
        else:
            m = ((a[0] + c[0]) / 2, (a[1] + c[1]) / 2)
            d += [poly_shape([p, q, m], CONC) for p, q in ((a, b), (b, c), (c, e), (e, a))]
    out = check(rows, {"A14": Page(d, w)})
    assert [m["differences"] for m in out["members"]] == [["same"]] * 8 and out["items"] == []


# ── a word in a room is not a word on the concrete ──────────────────────────────────────────────────────────

def core(kind, x=300.0, y=200.0, w=140.0, h=110.0, t=12 * PPI):
    """The outline of a core round a room, as one filled body, and the middle of the room."""
    if kind == "C":
        p = [(x, y), (x + w, y), (x + w, y + t), (x + t, y + t), (x + t, y + h - t), (x + w, y + h - t), (x + w, y + h), (x, y + h)]
    elif kind == "L":
        p = [(x, y), (x + w, y), (x + w, y + t), (x + t, y + t), (x + t, y + h), (x, y + h)]
    elif kind == "E":
        m = y + h / 2
        p = [(x, y), (x + w, y), (x + w, y + t), (x + t, y + t), (x + t, m - t / 2), (x + w, m - t / 2), (x + w, m + t / 2), (x + t, m + t / 2), (x + t, y + h - t),
             (x + w, y + h - t), (x + w, y + h), (x, y + h)]
    else:                                                     # a ring with a door gap in its right side
        g = y + h / 2
        p = [(x, y), (x + w, y), (x + w, g - 20), (x + w - t, g - 20), (x + w - t, y + t), (x + t, y + t), (x + t, y + h - t), (x + w - t, y + h - t), (x + w - t, g + 20),
             (x + w, g + 20), (x + w, y + h), (x, y + h)]
    return p, (x + w / 2, y + h * (0.27 if kind == "E" else 0.6))


@pytest.mark.parametrize("kind", ["C", "L", "E", "ring"])
def test_a_core_round_a_named_room_is_drawn(kind):
    p, mid = core(kind)
    wall = wall_row("FLOOR_1", 300.0, 200.0, 12, 110.0 / PPI)
    rows = columns(6) + [wall]
    d, w = legend()
    word = ("ELEVATOR", mid[0] - 12, mid[1] - 4, mid[0] + 12, mid[1] + 4, "ltr")
    out = check(rows, {"A14": Page(d + painted(columns(6)) + [poly_shape(p, CONC)], w + [word])})
    assert of_kind(out, "shear_wall_core") == []


def test_the_filled_cells_of_a_table_are_no_concrete():
    d, w = legend()
    rows = columns(6)
    cells = [shape(420 + 30 * i, 640, 449 + 30 * i, 652, CONC) for i in range(4)]
    words = [("NOTE", 425 + 30 * i, 642, 445 + 30 * i, 650, "ltr") for i in range(4)]
    out = check(rows, {"A14": Page(d + painted(rows) + cells, w + words)})
    assert of_kind(out, "architect_column") == [] and out["not_on_framing"] == []


# ── a column only the architect draws ───────────────────────────────────────────────────────────────────────

def test_a_column_only_the_architect_draws_is_one_line_over_the_floors_in_plain_words():
    rows, pages = [], {}
    for n, lv in ((1, "FLOOR_1"), (2, "FLOOR_2"), (3, "FLOOR_3")):
        mine = columns(9)
        rows += [on(r, f"A{n}", f"A-10{n}", lv) for r in mine]
        d, w = legend()
        pages[f"A{n}"] = Page(d + painted(mine) + [body(500, 660, 16, 24)], w)
    out = check(rows, pages)
    it, = of_kind(out, "architect_column")
    assert it["floors"] == ["FLOOR_1", "FLOOR_2", "FLOOR_3"] and it["arch_in"] == [16, 24]
    v, = X.plan_difference_views(out, "t")
    said = " ".join([v["title"], *v["story"]])
    assert v["status"] == "plan_difference" and v["title"] == "Column the structural plan does not draw"
    assert "The architect draws a 16x24 in column here" in said and "ask the engineer and the architect" in said and "all clear" not in said
    assert v["crop"]["page_id"] == "A1" and v["crop"]["tint"]


@pytest.mark.parametrize("why, extra, words, rows", [
    ("outside the framing", [body(1200, 1200, 16, 24)], [], columns(9)),
    ("a wall, not a column", [body(420, 660, 90, 10)], [], columns(9)),
    ("part of a wall", [body(500, 660, 16, 24), body(500 + 16 * PPI, 660, 60, 8)], [], columns(9)),
    ("a filled label", [body(500, 660, 30, 16)], [("TYPICAL", 502, 664, 530, 674, "ltr")], columns(9)),
    ("the framing plan draws no columns", [body(500, 660, 16, 24)], [], columns(3)),
])
def test_what_is_not_clearly_a_column_of_the_framing_is_counted_not_listed(why, extra, words, rows):
    d, w = legend()
    rows = rows + ([col_row("FLOOR_1", 900, 600, 12, 24)] if len(rows) == 3 else [])[:0]
    out = check(rows, {"A14": Page(d + painted(rows) + extra, w + words)})
    assert of_kind(out, "architect_column") == [], why


def test_a_member_of_any_material_or_level_there_means_the_structure_draws_it():
    rows = columns(9)
    d, w = legend()
    for change in ({"drawn_as": "below"}, {"material": None}, {"shape": "round"}):
        r = col_row("FLOOR_1", 500, 660, 16, 24)
        r["attrs"].update(change)
        out = check(rows + [r], {"A14": Page(d + painted(rows) + [body(500, 660, 16, 24)], w)})
        assert of_kind(out, "architect_column") == [], change


def test_a_filled_heading_beside_the_plan_is_no_concrete():
    rows = columns(9)
    d, w = legend()
    heading = [shape(100, 900, 380, 925, CONC)]
    out = check(rows, {"A14": Page(d + painted(rows) + heading, w + [("DESCRIPTION", 110, 905, 160, 918, "ltr")])})
    assert out["not_checked"] == [] and out["items"] == []


def test_the_other_concrete_is_counted_in_one_plain_line():
    rows = columns(9)
    d, w = legend()
    out = check(rows, {"A14": Page(d + painted(rows) + [body(1200, 1200, 90, 10), body(1200, 1300, 90, 10)], w)})
    line, = [g["line"] for g in X.plan_difference_gaps(out, "t")]
    assert line.startswith("Concrete that only the architect's plan A-101 (1st floor) draws: 2 pieces not compared, because"), line


# ── a symbol drawn over a column ────────────────────────────────────────────────────────────

def _covered(share, way="ends", w=12, h=24, n=8):
    """n columns; of the first the architect's plan shows only `share` of it, the middle (or one end) lies under another symbol."""
    rows = columns(n, w=w, h=h)
    d, words = legend()
    d += painted(rows, skip=(0,))
    (x0, y0), _b, (x1, y1), _d = rows[0]["polygon_a"]
    t = (y1 - y0) * share
    d += [shape(x0, y0, x1, y0 + t / 2, CONC), shape(x0, y1 - t / 2, x1, y1, CONC)] if way == "ends" else [shape(x0, y0, x1, y0 + t, CONC)] if way == "one end" else []
    return rows, Page(d, words)


@pytest.mark.parametrize("w, h", [(12, 24), (14, 30), (10, 20), (16, 48)])
@pytest.mark.parametrize("share", [0.15, 0.25, 0.36, 0.5])
def test_a_column_with_a_picture_over_its_middle_is_drawn_by_the_architect(share, w, h):
    rows, page = _covered(share, w=w, h=h)
    out = check(rows, {"A14": page})
    assert out["items"] == [] and "not_drawn" not in str([m["differences"] for m in out["members"]])


@pytest.mark.parametrize("share", [0.12, 0.2, 0.3])
def test_a_column_of_which_only_one_end_shows_is_not_compared_and_said_so(share):
    rows, page = _covered(share, "one end")
    out = check(rows, {"A14": page})
    said = str(out["items"]) + str(out["minor"])
    assert "draws no concrete there" not in said and "only pieces of concrete" in said and "Check on site" in said


def test_a_column_of_which_nothing_shows_is_still_not_drawn():
    rows, page = _covered(0.0, "none")
    lone, = of_kind(check(rows, {"A14": page}), "column")
    assert lone["differences"] == ["not_drawn"]
