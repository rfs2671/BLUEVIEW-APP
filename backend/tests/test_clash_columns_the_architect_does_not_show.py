"""Where an architect's plan simply does not show some columns or walls of the structural plan, that is a difference between the two plans: one line for a
floor (or for floors on which the same ones are missing), in the list. It used to stand only among the things that were not compared, because no legend said
which of his fills is concrete. Invented sheets only."""
import os
import random
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import test_every_column_and_wall_ends_in_the_ledger as E  # noqa: E402
from lib import plan_clash_concrete as X  # noqa: E402
from lib import plan_member_ledger as ML  # noqa: E402
from lib import plan_structure_vs_arch as V  # noqa: E402

K = 1.5


def outline(x, y, w, h):
    """An empty shape in ink on the architect's plan (inches)."""
    p = [(a * K, b * K) for a, b in E.rect(x, y, w, h)]
    return {**E.fill(p), "filled": False, "colour": (0, 0, 0), "width": 0.7}


def line(x0, y0, x1, y1):
    a, b = (x0 * K, y0 * K), (x1 * K, y1 * K)
    return {"items": [("l", a, b)], "rect": (min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])), "layer": "", "filled": False, "colour": (0, 0, 0), "width": 0.5}


COLS = [(400 * i, 300 * j, 24, 12) for i in range(4) for j in range(3)]
WALLS = [(100, 1000, 10, 96), (700, 1000, 88, 10)]


def run(drawn, levels=("FLOOR_2",), missing_there=lambda lv: (), reg=0.4, more=(), sheets=True, shift=lambda lv: 0.0):
    """`drawn`: (member, off) pairs the architect draws an outline of; the structural plan draws all of COLS and WALLS. No legend, no fill."""
    rows, pages, pairs = [], {}, []
    for n, lv in enumerate(levels):
        off = shift(lv)
        for m in COLS + WALLS:
            x, y, w, h = m
            r = E.row("column" if m in COLS else "shear_wall", [((a + off) * K, b * K) for a, b in E.rect(x, y, w, h)], lv, size=(w, h), tag=f"C{COLS.index(m) + 1}" if m in COLS else None)
            r["a_sheet"].update(page_id=f"A{n}", sheet_number=f"A-10{n + 1}.00")
            r["s_sheet"].update(page_id=f"S{n}", sheet_number=f"S-10{n + 1}.00")
            rows.append(r)
        ds = [outline(x + off + d, y, w, h) for (x, y, w, h), d in drawn if (x, y, w, h) not in missing_there(lv)]
        ds += [line(-100, -100, 1400, -100), line(-100, 1200, 1400, 1200), line(1400, -100, 1400, 1200), line(-100, 250, 1400, 250)] + list(more)
        pages[f"A{n}"] = E.Page(ds, [('1/4" = 1\'-0"', 10.0, 10.0, 60.0, 20.0, "ltr")])
        pairs.append({"level": lv, "registration": {"max_in": reg}, "a_sheet": rows[-1]["a_sheet"], "s_sheet": rows[-1]["s_sheet"]})
    return V.check({"rows": rows, "summary": {"pairs": pairs}}, lambda ref: pages[ref["page_id"]])


def told(out):
    return [v for v in X.plan_difference_views(out, "filed") if v.get("element") == "not_shown"]


ALL = [(m, 0.0) for m in COLS + WALLS]


def test_missing_columns_and_walls_are_one_line_in_the_list():
    gone = {COLS[5], COLS[7], WALLS[0]}
    out = run([d for d in ALL if d[0] not in gone])
    (v,) = told(out)
    assert v["status"] == "flag" and v["title"] == "Columns and a concrete wall that the architect's plan does not show as the structural plan draws them"
    assert v["story"][0] == "S-101 draws 2 columns (C6 and C8) and a concrete wall where A-101 shows no column or wall of that shape."
    assert "ask the engineer and the architect" in v["story"][1]
    assert len(v["crop"]["members"]) == 3 and not v["crop"]["tint"]
    st = [e["state"] for e in out["ledger"]]
    assert st.count(ML.NONE) == 3 and st.count(ML.UNTOLD) == len(COLS + WALLS) - 3
    assert "the other 10 columns and 1 piece of wall of the floor were not compared" in v["note"]


def test_all_of_them_missing_is_one_line_too():
    (v,) = told(run([]))
    assert "S-101 draws 12 columns and 2 concrete walls where A-101 shows no column or wall of that shape." == v["story"][0] and "the other" not in v["note"]


def test_the_same_ones_missing_on_two_floors_are_one_line_and_others_another():
    gone = [d for d in ALL if d[0] not in (COLS[5], WALLS[0])]
    (v,) = told(run(gone, ("FLOOR_2", "FLOOR_3"), shift=lambda lv: 8.0 if lv == "FLOOR_3" else 0.0))
    assert v["floors_text"] in ("floors 2 and 3", "Floors 2 and 3") and "S-101 and S-102 draw a column (C6) and a concrete wall where A-101 and A-102 show" in v["story"][0]
    assert len(told(run(gone, ("FLOOR_2", "FLOOR_3"), missing_there=lambda lv: (COLS[1],) if lv == "FLOOR_3" else ()))) == 2


@pytest.mark.parametrize("seed", range(6))
def test_what_the_drawings_could_be_off_is_never_called_missing(seed):
    """Outlines drawn up to the line-up error away, or a little bigger or smaller, are there."""
    rng = random.Random(seed)
    assert not told(run([(m, rng.uniform(-1.3, 1.3)) for m in COLS + WALLS], reg=1.0))


def test_a_roof_seen_from_above_misses_no_wall_under_it():
    out = run([d for d in ALL if d[0] not in WALLS], ("ROOF",))
    assert not told(out) and all(e["state"] == ML.UNTOLD for e in out["ledger"])


def test_a_member_that_may_be_hidden_in_a_wall_or_a_mass_is_not_called_missing():
    x, y, w, h = COLS[5]
    rest = [d for d in ALL if d[0] != COLS[5]]
    in_a_wall = [line(x - 100, y, x + 150, y), line(x - 100, y + h, x + 150, y + h)]                     # a wall as thick as the column runs through
    mass = [E.fill([(a * K, b * K) for a, b in E.rect(x - 60, y - 40, 200, 100)], (90, 90, 90))]
    assert told(run(rest)) and not told(run(rest, more=in_a_wall)) and not told(run(rest, more=mass))
    frame = E.fill([(-900, -900), (3000, -900), (3000, 3000), (-900, 3000)])                              # a thick frame round the sheet covers nothing in it
    q = [(-880, -880), (-880, 2980), (2980, 2980), (2980, -880)]
    frame["items"] = frame["items"] + [("l", q[k], q[(k + 1) % 4]) for k in range(4)]
    assert told(run(rest, more=[frame]))


def test_a_page_with_no_lines_or_none_near_says_nothing():
    rows = run([])["ledger"]
    assert rows
    r = E.row("column", [(9000 * K, 0), (9024 * K, 0), (9024 * K, 12 * K), (9000 * K, 12 * K)], "FLOOR_2", size=(24, 12))
    assert V._no_outline_there([], [r], K, 1.5, True) == [] and V._no_outline_there([line(0, 0, 100, 0)], [r], K, 1.5, True) == []


def test_a_place_with_a_pipe_says_what_the_architect_shows():
    e = ML.entry(E.row("column", E.rect(0, 0, 24, 12), size=(24, 12)), ML.NONE, reason=ML.NOT_SHOWN)
    assert "A-004 shows no column or wall of that shape there" in X.differ_words(e)


@pytest.mark.parametrize("dx, dy, dw, dh", [(3, 0, 0, 0), (-3, 2.5, 0, 0), (0, 20, 0, 0), (24, 0, 0, 0), (0, 0, 6, 6), (3, 0, -6, 0), (6, -6, -12, 12)])
def test_a_column_he_draws_moved_turned_or_of_another_size_is_not_called_missing(dx, dy, dw, dh):
    """His plan does show it, only not there. Nothing says it is concrete, so it is not measured; the line says no more than what both plans draw."""
    x, y, w, h = COLS[5]
    rest = [d for d in ALL if d[0] != COLS[5]]
    out = run(rest, more=[outline(x + dx, y + dy, w + dw, h + dh)])
    if dy == dh == 0 and abs(dx) < 12:
        assert not told(out)                                         # both its long faces are drawn: it may stand in that wall, and is only named as not compared
    else:
        assert told(out)[0]["story"][0] == "S-101 draws a column (C6) where A-101 draws a shape of that kind only a little aside, turned or of another size, and no legend says what it is."
    assert "shows no column or wall" in told(run(rest))[0]["story"][0]
    (e,) = [e for e in out["ledger"] if e["tag"] == "C6"]
    assert e["state"] == ML.UNTOLD and e["reason"] == V.DRAWN_NEAR
    assert "draws a shape of that kind only in another place, turned or of another size where 1 column of the structural plan stands" in out["not_checked"][0]["why"]


def test_a_moved_column_that_grows_out_of_a_wall_has_three_sides_and_is_seen():
    x, y, w, h = COLS[5]
    rest = [d for d in ALL if d[0] != COLS[5]]
    grown = [line(x + 4, y + 3, x + 4, y + 3 + h), line(x + 4 + w, y + 3, x + 4 + w, y + 3 + h), line(x + 4, y + 3, x + 4 + w, y + 3), line(x - 200, y + 3 + h, x + 200, y + 3 + h)]
    assert "draws a shape of that kind only a little aside" in told(run(rest, more=grown))[0]["story"][0]


def test_what_is_missing_and_what_is_only_moved_are_two_sentences_of_one_line():
    (x, y, w, h), gone = COLS[5], {COLS[5], COLS[7], WALLS[0]}
    (v,) = told(run([d for d in ALL if d[0] not in gone], more=[outline(x, y + 9, w, h)]))
    assert v["story"][0] == ("S-101 draws a column (C8) and a concrete wall where A-101 shows no column or wall of that shape. S-101 draws a column (C6) where A-101 draws a shape of that kind "
                             "only a little aside, turned or of another size, and no legend says what it is.")
    assert len(v["crop"]["members"]) == 3


def test_a_dimension_line_and_the_face_of_a_closet_make_no_column():
    x, y, w, h = COLS[5]
    rest = [d for d in ALL if d[0] != COLS[5]]
    thin = [dict(line(x - 200, y - 3, x + 200, y - 3), width=0.2), dict(line(x, y - 20, x, y - 3), width=0.2)]
    more = [line(x, y - 12, x + 24, y - 12), line(x, y - 60, x, y - 12)]
    assert "shows no column or wall" in told(run(rest, more=thin + more))[0]["story"][0]

def test_the_outline_of_the_next_column_a_light_wall_or_a_large_room_is_not_the_missing_one():
    x, y, w, h = COLS[5]
    rest = [d for d in ALL if d[0] != COLS[5]]
    none = lambda out: "shows no column or wall" in told(out)[0]["story"][0]     # noqa: E731
    assert none(run(rest, more=[line(x - 90, y + 20, x + 90, y + 20), line(x - 90, y + 25, x + 90, y + 25)]))          # a stud wall runs past
    assert none(run(rest, more=[outline(x - 30, y - 30, 120, 90)]))
    near = (x + 26, y, w, h)                                                                                                # the next column stands close beside it
    COLS.append(near)
    try:
        assert none(run(rest + [(near, 0.0)]))
    finally:
        COLS.pop()


def test_a_wall_he_draws_a_little_aside_is_not_called_missing_and_a_light_wall_there_does_not_hide_it():
    x, y, w, h = WALLS[0]
    rest = [d for d in ALL if d[0] != WALLS[0]]
    said = lambda *q: told(run(rest, more=[outline(*q)]))[0]["story"][0]     # noqa: E731
    assert "only a little aside" in said(x + 6, y, w, h) and "only a little aside" in said(x + 4, y + 20, w + 2, h - 20)
    assert "shows no column or wall" in said(x + 2, y, 5, h)


def test_two_different_columns_of_two_floors_are_two_lines():
    """One is missing on each floor: another one. "A column" for both would hide one of them, and the picture shows one place."""
    out = told(run([d for d in ALL if d[0] not in (COLS[5], COLS[7])] + [(COLS[5], 0.0), (COLS[7], 0.0)], ("FLOOR_2", "FLOOR_3"),
                   missing_there=lambda lv: (COLS[5],) if lv == "FLOOR_2" else (COLS[7],)))
    assert sorted(v["story"][0] for v in out) == ["S-101 draws a column (C6) where A-101 shows no column or wall of that shape.", "S-102 draws a column (C8) where A-102 shows no column or wall of that shape."]


def test_one_column_missing_on_two_sheets_that_lie_differently_is_one_line():
    (v,) = told(run([d for d in ALL if d[0] != COLS[5]], ("FLOOR_2", "FLOOR_3"), shift=lambda lv: 8.0 if lv == "FLOOR_3" else 0.0))
    assert "S-101 and S-102 draw a column (C6)" in v["story"][0]


@pytest.mark.parametrize("angle", [10, 30, 45, 60, 80])
def test_a_column_he_draws_in_its_place_at_an_angle_is_not_called_missing(angle):
    import math
    x, y, w, h = COLS[5]
    t = math.radians(angle)
    p = [(x + w / 2 + a * math.cos(t) - b * math.sin(t), y + h / 2 + a * math.sin(t) + b * math.cos(t)) for a, b in ((-12, -6), (12, -6), (12, 6), (-12, 6))]
    out = run([d for d in ALL if d[0] != COLS[5]], more=[line(*p[k], *p[(k + 1) % 4]) for k in range(4)])
    assert [e["reason"] for e in out["ledger"] if e["tag"] == "C6"] in ([V.DRAWN_NEAR], [out["ledger"][0]["reason"]])
    assert all("shows no column" not in v["story"][0] for v in told(out))


def test_lines_that_only_cross_at_an_angle_make_no_column():
    x, y, w, h = COLS[5]
    out = run([d for d in ALL if d[0] != COLS[5]], more=[line(x - 40, y - 40, x + 60, y + 60), line(x - 20, y - 40, x + 80, y + 60)])
    assert "shows no column or wall" in told(out)[0]["story"][0]
