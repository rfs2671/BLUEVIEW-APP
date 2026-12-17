"""A legend that prints a wall as `12" 2HR F.R. MTL FRAME ... EXT. WALL` is a wall legend.

Found by an audit of Baily: all 249 printed-area rows said "no room map could be built (ValueError: no
wall types found in the sheet legend)" while A-101's legend prints nine wall types. The reader wanted a
wall MATERIAL word right after the thickness (6" STUD); this legend prints a fire RATING there. A number is
read only from a line that is a wall: never a door size, a rated door, a sleeve, a rating with no thickness.
All words below are synthetic: (text, x centre, y centre) as lib.plan_page.PlanPage.words gives them."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pytest  # noqa: E402

from lib import plan_glyph_pass as G  # noqa: E402
from lib.plan_sheet import legend_wall_thicknesses, thickest_legend_wall_in  # noqa: E402


def _line(text, x, y, step=24.0):
    return [(t, x + i * step, y) for i, t in enumerate(text.split())]


def _legend():
    w = []
    w += _line('12" 2HR F.R. MTL FRAME', 162, 99)
    w += _line("W/ STUCCO EXT. WALL", 162, 110)
    w += _line('10" 3HRS FIRE RATED -', 162, 135)
    w += _line("CONCRETE W/ STUCCO", 182, 146)
    w += _line("EXT. WALL (W-3 CMU)", 162, 157)
    w += _line('PROPOSED 6" 2HRS', 182, 227)
    w += _line("FIRE RATED", 166, 238)
    w += _line("INTERIOR WALL", 166, 243)
    # the next legend column, 145pt right, is another list
    w += _line("MECHANICAL VENT", 350, 104)
    w += _line("HARDWIRED SMOKE", 350, 135)
    return w


def test_fire_rated_wall_types_are_read_from_the_legend():
    got = sorted(legend_wall_thicknesses(_legend()))
    assert got == [(6.0, "2HRS"), (10.0, "3HRS"), (12.0, "2HR")]
    assert thickest_legend_wall_in(_legend()) == 12.0


def test_the_existing_material_form_is_unchanged():
    w = _line('6" STUD', 100, 50) + _line('8" CONCRETE', 100, 70)
    assert legend_wall_thicknesses(w) == [(6.0, "STUD"), (8.0, "CONCRETE")]


@pytest.mark.parametrize("text,more", [
    ('3\'-0" FIRE DEPARTMENT CONNECTION', []),               # a door size is no thickness
    ('2" 2HR PIPE SLEEVE', ["THROUGH WALL"]),                # a sleeve through a wall is no wall type
    ('6" 3HR FIRE RATED DOOR', ["IN WALL"]),                  # a rated door
    ('4" 1HR FIRESTOP', ["AT WALL PENETRATION"]),
    ('12" 2HR', []),                                         # a rating and a number, no wall named
    ('8" 1HR DAMPER', []),
    ("2HR FIRE RATED WALL", []),                             # a rating alone: no thickness
    ('4" DRAIN WALL HYDRANT', []),                           # a thickness with no rating
])
def test_a_number_is_never_taken_from_a_line_that_is_not_a_wall(text, more):
    w = _line(text, 162, 99)
    for i, m in enumerate(more):
        w += _line(m, 162, 110 + 11 * i)
    assert legend_wall_thicknesses(w) == []
    with pytest.raises(ValueError):
        thickest_legend_wall_in(w)


def test_a_wall_word_in_the_next_column_or_next_entry_is_not_this_lines():
    w = _line('6" 2HR FIRE RATED', 162, 99)                  # no wall word in ITS entry
    w += _line("EXT. WALL", 350, 104)                         # the other column
    w += _line('8" 1HR', 162, 130) + _line("INTERIOR WALL", 162, 141)
    assert legend_wall_thicknesses(w) == [(8.0, "1HR")]


def test_the_stored_reason_is_plain_never_a_python_error():
    for e in (ValueError("no wall types found in the sheet legend"), KeyError("x"), RuntimeError("boom")):
        why = G.room_map_why(e)
        assert "Error" not in why and "ValueError" not in why and "(" not in why
        assert why.startswith("the rooms on this plan")
    assert "legend" in G.room_map_why(ValueError("no wall types found in the sheet legend"))


# ── a room map that closes no room measures nothing ────────────────────────
from lib import plan_areas as A  # noqa: E402
import test_plan_areas_printed_room_labels as L  # noqa: E402


def _sits(name, v):
    return {"scope": A.ROOM, "name": name, "printed": v, "computed": None,
            "why": A.SITS_ON_NO_CLOSED_ROOM}


def test_a_floor_whose_figures_sit_on_no_closed_room_is_read_as_stated_not_as_measured():
    assert A.no_room_closed([_sits("BEDROOM #1", 126), _sits("97 SF", 134)])
    assert not A.no_room_closed([])
    # one figure inside a closed room, or an apartment row, keeps the measured result
    assert not A.no_room_closed([_sits("A", 1), {**_sits("B", 2), "why": "its viewport is not verified"}])
    assert not A.no_room_closed([_sits("A", 1), {"scope": A.APARTMENT, "computed": None, "why": ""}])
    assert not A.no_room_closed([{**_sits("A", 1), "computed": 120.0}])


def test_the_stated_rows_of_such_a_floor_carry_the_true_reason_in_plain_words():
    class P:
        directed_word_boxes = (L._label("BEDROOM #1", "126SF", 300, 300)
                               + L._table(["APT 2B", ("BEDROOM #1", "126")]))
    rows = A.stated_only(P(), A.NO_ROOM_CLOSES_WHY)
    assert rows and all(r["status"] == A.REFUSED and r["computed"] is None for r in rows)
    for r in rows:
        assert "closed room" not in r["why"] or "do not close" in r["why"]
        assert "ValueError" not in r["why"] and "Error" not in r["why"]
    assert any("walls on this plan do not close into rooms" in r["why"] for r in rows)
