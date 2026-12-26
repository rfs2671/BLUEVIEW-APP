"""The wording of the list: floors as ranges, a drawing named once, the sizes in the line, a place joined of many said shortly, and only true reasons."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from lib import plan_clash_list as PL  # noqa: E402
from lib import plan_clash_pages as P  # noqa: E402
from lib import plan_clash_rooms as R  # noqa: E402
from lib import plan_floor_order as FO  # noqa: E402
from lib import plan_sleeves as SL  # noqa: E402
from lib import plan_structure_vs_arch as V  # noqa: E402


@pytest.mark.parametrize("floors, said", [
    (["1", "4", "5", "6", "7", "8", "9", "10"], "floors 1 and 4 to 10"), (["1", "2", "4", "5", "6", "roof"], "floors 1, 2 and 4 to 6 and the roof"), (["2", "3"], "floors 2 and 3"),
    (["2", "3", "4"], "floors 2 to 4"), (["3"], "floor 3"), (["1", "3", "5"], "floors 1, 3 and 5"), (["1", "2", "3", "5", "6", "7"], "floors 1 to 3 and 5 to 7"), (["roof"], "the roof")])
def test_floors_are_said_as_ranges(floors, said):
    assert FO.words(floors) == said


def test_one_drawing_is_named_once():
    assert PL.sheets_once(["S-101.00", "A-101.00", "P-201.01", "A-101", "S-101"]) == ["S-101.00", "A-101.00", "P-201.01"]


SQ = [[0, 0], [240, 0], [240, 10], [0, 10]]


def _core(walls):
    line = lambda n, el, title, story: {"id": f"i{n}", "kind": "structure_vs_architect", "element": el, "title": title, "status": "plan_difference", "track": "t", "floors": ["1"],     # noqa: E731
                                        "place": "Core wall. Floor 1.", "story": story, "sheets": ["A-101.00"], "crop": {"page_id": "a", "members": [SQ]}}
    return PL.one_line_a_member([line(0, "shear_wall_core", "Doors drawn through solid concrete walls", ["The structural plan draws solid walls where the architect draws openings.", "Ask."])]
                                + [line(n + 1, "wall", t, [s, "The two plans differ: ask the engineer and the architect."]) for n, (t, s) in enumerate(walls)])


def test_a_core_with_many_differences_is_told_shortly_and_its_sizes_stay_in_the_details():
    long_ = "A concrete wall (6 ft 7 in long) is drawn 12 in thick on the structural plan and about 10 in on the architect's, and has no concrete on the architect's plan along about 3 ft 6 in."
    (i,) = _core([("Concrete wall drawn another thickness", long_), ("Concrete wall drawn another thickness", long_), ("Concrete wall drawn differently from floor to floor", long_)])
    assert i["story"][-1] == ("Also here: concrete wall drawn another thickness (2 walls) and concrete wall drawn differently from floor to floor. The sizes are in the details.")
    assert len(i["story"]) == 3 and sum(long_ in d["value"] for d in i["detail"]) == 3
    short = "It is drawn 12 in thick on the structural plan and about 10 in on the architect's."
    (i,) = _core([("Concrete wall drawn another thickness", short)])
    assert i["story"][-1] == f"Also here: Concrete wall drawn another thickness. {short}"


def test_columns_of_one_line_say_their_sizes():
    m = lambda s, a: {"struct_in": s, "arch_in": a, "floors": ["FLOOR_1"], "hits": []}      # noqa: E731
    say = lambda ms: V._group_first({"members": ms, "place": "", "kind_text": "larger", "floors": ["FLOOR_1"]})     # noqa: E731
    assert "4 more columns are bigger on the structural plan (4 on the 1st floor): 14x24 in against the architect's 12x24 in." in say([m([14, 24], [12, 24])] * 4)
    assert "3 of them 14x24 in against the architect's 12x24 in, 1 of them 20x20 in against the architect's 12x20 in" in say([m([14, 24], [12, 24])] * 3 + [m([20, 20], [12, 20])])


@pytest.mark.parametrize("name", ["MASTER BEDROOM", "POWDER RM", "POWDER ROOM", "MECH. RM", "ELEC. RM", "PUMP RM", "COMPACTOR RM", "JANITOR CLOSET", "RETAIL", "COMMUNITY FACILITY", "AMENITY ROOM", "TELECOM RM"])
def test_usual_room_names_are_names(name):
    assert R.is_room_name(R.clean_name(name))


@pytest.mark.parametrize("name", ["PUMP", "FIRE PUMP", "ELECTRICAL", "POWDER", "MASTER", "FACILITY", "FIRE RATED", "SEE MECH", "COMPACTOR", "POWDER COATED ROOM"])
def test_a_machine_or_a_trade_is_no_room(name):
    assert not R.is_room_name(R.clean_name(name))


def _labels(words):
    import types
    page = types.SimpleNamespace(words=words, directed_word_boxes=[], close=lambda: None)
    return [l["text"] for l in SL.sheet_labels([("t", [{"page_id": "p"}])], lambda _p: page, ["p"]).get("p", [])]


def test_short_and_two_word_room_names_are_read_off_the_plan():
    assert _labels([("MECH.", 100, 100), ("RM", 130, 100)]) == ["MECH ROOM"]
    assert _labels([("POWDER", 100, 100), ("RM.", 140, 100)]) == ["POWDER ROOM"]
    assert _labels([("JANITOR", 100, 100), ("CLOSET", 101, 110)])[0] == "JANITOR CLOSET"
    assert not _labels([("SEE", 70, 100), ("MECH.", 100, 100), ("DWGS", 130, 100)])
    assert not _labels([("FIRE", 70, 100), ("PUMP", 100, 100)])


def test_a_structural_plan_that_was_lined_up_is_not_said_to_be_alone():
    pages = [{"page_id": "s", "sheet_number": "S-103.00", "sheet_title": "ROOF FRAMING PLAN"}, {"page_id": "a", "sheet_number": "A-103.00", "sheet_title": "ROOF PLAN"}]
    row = {"track": "t", "placement": "placed", "polygon_a": SQ, "a_sheet": {"page_id": "a", "sheet_number": "A-103.00"}, "s_sheet": {"page_id": "s", "sheet_number": "S-103.00"}}
    why = "no legend shows which fill is concrete"
    got = {r["sheet"]: r.get("why") for r in P.page_rows(pages=pages, page_tracks={"s": "t", "a": "t"}, used=[], structure=[row], gaps=[{"track": "t", "sheet": "A-103", "why": why}])}
    assert got["S-103"] == f"it was lined up with the architect's plan A-103, but the two could not be compared: {why}"
    alone = {r["sheet"]: r.get("why") for r in P.page_rows(pages=pages, page_tracks={"s": "t", "a": "t"}, used=[])}
    assert alone["S-103"].startswith("no other drawing was lined up")
