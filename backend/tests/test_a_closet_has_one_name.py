"""One closet that a sheet prints as "CL." in one place and "CLOSET" in another is one closet (lib.plan_closets.one_name).
Made-up sheets."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import plan_areas as A  # noqa: E402
from lib import plan_closets as K  # noqa: E402
from test_a_calculation_is_no_room import _titled, label as box, read  # noqa: E402
from test_plan_areas_printed_room_labels import _label, _rows, _table  # noqa: E402


def counted(rows):
    st = [{"status": r["status"], "payload": {**r, "printed_sf": r["printed"], "computed_sf": r["computed"]}} for r in rows]
    return sorted((s["payload"]["name"], s["payload"]["printed_sf"]) for s in st if A.stated_kind(s) in ("plan", "twice", "table"))


@pytest.mark.parametrize("name,one", [("CL.", "CLOSET"), ("CL", "CLOSET"), ("CLO.", "CLOSET"), ("CLOS.", "CLOSET"), ("CLOSET", "CLOSET"), ("CLOSET #2", "CLOSET #2"),
                                      ("CL. 2", "CLOSET 2"), ("W.I.C.", "WIC"), ("WALK-IN CLOSET", "WIC"), ("WIC", "WIC"), ("BEDROOM CLOSET", "BEDROOM CLOSET"),
                                      ("BEDROOM", "BEDROOM"), ("", "")])
def test_the_name(name, one):
    assert K.one_name(name) == one


@pytest.mark.parametrize("label,again", [("CL.", "CLOSET"), ("CLOSET", "CL."), ("CLO.", "CLOSET"), ("W.I.C.", "WIC")])
def test_a_closet_of_a_floor_that_is_drawn_twice_is_one_closet(label, again):
    first = box(label, "12 SF", 200, 200) + box("LOBBY", "90 SF", 300, 200) + _titled("1ST FLOOR PLAN", 200, 600)
    rows, left = read(first + box(again, "12 SF", 1200, 200) + _titled("1ST FLOOR PARKING PLAN", 1200, 600))
    assert sorted((r["name"], r["printed"]) for r in rows) == sorted([(K.one_name(label), 12.0), ("LOBBY", 90.0)])
    assert [r["left_out"] for r in left] == ["twice"]
    rows, left = read(first + box(again, "12 SF", 1200, 200) + _titled("2ND FLOOR PLAN", 1200, 600))
    assert len(rows) == 3 and left == []


@pytest.mark.parametrize("label,row", [("CL.", "CLOSET"), ("CLOSET", "CL."), ("CLOSET", "CLOSET")])
def test_a_row_of_the_apartment_table_and_the_plans_label_are_the_same_closet(label, row):
    got = counted(_rows(_label(label, "12SF", 300, 300) + _table(["APT 2B", ("BEDROOM #1", "126"), (row, "12")])))
    assert got == [("BEDROOM #1", 126.0), ("CLOSET", 12.0)]


def test_two_closets_are_two():
    assert len(read(box("CL.", "12 SF", 100, 100) + box("CLOSET", "12 SF", 500, 100))[0]) == 2
