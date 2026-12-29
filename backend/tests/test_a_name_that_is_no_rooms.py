"""ROOF over a figure, a section of the code, and a label that says only ROOM (lib.plan_room_names): none of them is a room's own area.
Made-up sheets."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import plan_areas as A  # noqa: E402
from lib import plan_room_names as N  # noqa: E402
from test_a_name_in_the_same_place_is_not_asked import Page, WHY, text  # noqa: E402


def sheet(*labels):
    words = []
    for i, (name, fig) in enumerate(labels):
        x = 300 + 400 * i
        words += text(name, x, 300, 9) + text(fig, x, 312, 9)
    return A.stated_only(Page(words), WHY)


def stored(rows):
    return [{**r, "payload": r["payload"]} for r in A.area_rows(rows, {"sheet_number": "A-9", "page_id": "p"}, track="filed")]


def kinds(rows):
    return [(r["payload"]["name"], A.stated_kind(r)) for r in stored(rows)]


@pytest.mark.parametrize("name", ["ROOF", "MAIN ROOF", "UPPER ROOF", "EXISTING ROOF"])
def test_a_roof_is_no_room(name):
    r, = stored(sheet((name, "715.25 SF")))
    assert A.stated_kind(r) == "not_room"
    assert A.stated_text(r)["sentence"] == f"Not counted as a room: 715.25 SF is printed under \"{r['payload']['name']}\": the roof, which is no room."


def test_a_reading_made_before_says_so_too():
    """The rows as they are stored today: ROOF as a plan label."""
    r = {"status": A.REFUSED, "payload": {"scope": A.ROOM, "name": "ROOF", "printed_sf": 715.25, "computed_sf": None,
                                          "why": "the walls on this plan do not close into rooms the program can measure"}}
    assert A.stated_kind(r) == "not_room" and "the roof, which is no room" in A.stated_text(r)["sentence"]
    assert A.stated_kind({**r, "payload": {**r["payload"], "name": "MECH ROOM"}}) == "plan"


@pytest.mark.parametrize("name", ["ROOF DECK", "ROOF TERRACE", "ROOFTOP LOUNGE", "ROOM 101", "BEDROOM #1", "STAIR A", "ROOF STAIR", "OFFICE 2",
                                  "STORAGE 12", "ELEC. ROOM", "LIVING RM / KITCHEN", "TABLE TENNIS ROOM", "BC ROOM"])
def test_every_other_name_stays(name):
    assert N.no_room(name) is None


@pytest.mark.parametrize("name", ["SECTION 1208.3 ROOM", "BC 1208.1 ROOMS", "ROOM (27-2074)", "BC1004.1.2 ROOM", "\u00a71208.3 ROOMS", "CODE SEC. 1208.3 ROOM",
                                  "TABLE 1004.1.2 - OCCUPANCY LOAD"])
def test_a_section_of_the_code_is_no_room(name):
    assert N.no_room(name) == "a section of the code"
    assert "a section of the code, which is no room" in N.why(name, 70.0)


@pytest.mark.parametrize("name", ["BEDROOM 301.2", "OFFICE 101.1", "101.1 OFFICE", "OFFICE 12.10", "KITCHEN (1207.3)", "STUDIO 27-201", "ROOM 101.1"])
def test_a_room_with_a_dot_in_its_number_is_a_room(name):
    assert N.no_room(name) is None and N.why(name, 150.0) == ""
    row, = stored(sheet((name, "150 SF")))
    assert (A.stated_kind(row), row["payload"]["printed_sf"]) == ("plan", 150.0)


@pytest.mark.parametrize("name", ["1207.3 ROOM AREA", "1208.3 ROOMS", "SECTION 1208.3 BEDROOM"])
def test_what_may_be_either_is_asked_not_counted_and_not_called_a_section(name):
    assert N.no_room(name) is None
    row, = stored(sheet((name, "150 SF")))
    assert A.stated_kind(row) == "unread" and "a section of the code" in row["payload"]["why"]


def test_a_label_that_says_only_room_is_asked():
    r, = stored(sheet(("ROOM", "120 SF")))
    assert (r["payload"]["name"], A.stated_kind(r), r["payload"]["printed_sf"]) == (A.NO_NAME, "unread", 120.0)
    assert "says only \"ROOM\"" in r["payload"]["why"]


def test_the_rooms_beside_them_are_the_same():
    got = kinds(sheet(("BEDROOM", "120 SF"), ("ROOF", "700 SF"), ("KITCHEN", "80 SF")))
    assert sorted(got) == [("BEDROOM", "plan"), ("KITCHEN", "plan"), ("ROOF", "not_room")]


def test_the_3d_shows_no_room_called_roof():
    from lib import plan_model3d as M
    assert M._no_rooms_label({"name": "ROOF", "printed_sf": 700.0}) and not M._no_rooms_label({"name": "BEDROOM", "printed_sf": 700.0})


def test_a_roof_is_listed_with_what_is_something_else_not_with_what_is_left_out():
    from lib import plan_takeoff_plain as P
    for name, value, yes in (("ROOF", 715.25, True), ("BC 1208.1 ROOMS", 70.0, True)):
        n = P.NotChecked("filed", P.TRADE_NAME["Areas"], f"sheet A-9: {N.why(name, value)}", 1)
        assert P.something_else(n) is yes
    for said, yes in (("NO AREAS EXCEEDING 50000 SF IN FLOOR AREA", True), ("MINIMUM OF 80 SF", True), ("NOT MORE THAN 1,000 SF", True),
                      ("LOUNGE WITH BAR 80 SF", False), ("SEE NOTE 4 80 SF", False), ("80 SF MAXIMUM", False)):
        n = P.NotChecked("filed", P.TRADE_NAME["Areas"], f"sheet A-9: 80 SF stands in a line of text (\"{said}\"), not over or under a room's name", 1)
        assert P.something_else(n) is yes, said
