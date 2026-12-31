"""WHICH SHEETS OF A SET WERE NOT READ (lib.plan_unread_sheets, ruling 2026-12-31): every page of the current set that was not read as a
plan and is not known to be something else. Asked of the list of its pages, not of what the pairing happened to refuse."""
import pytest

from tests.test_a_count_that_stands_on_the_plans import FIRST, SECOND, SETTLED, line, read, reason, stands
from lib import plan_unread_sheets as U


def page(number, title, n=3, **more):
    return dict({"sheet_number": number, "sheet_title": title, "file_name": "AR.pdf", "file_id": "f", "page_number": n, "discipline": "AR"}, **more)


@pytest.mark.parametrize("extra, said, floors", [
    (page("A-103.00", None), "sheet A-103.00 may show this floor too and was not read", ("1ST", "2ND", "")),                          # no title
    (page("A-103.00", "12 SAMPLE STREET", title_read={"status": "conflict"}), "sheet A-103.00 may show this floor too and was not read", ("1ST", "2ND", "")),
    (page(None, "1ST FLOOR PLAN", discipline=None), "page 3 of AR.pdf may show this floor too and was not read", ("1ST", "")),         # no number, no trade
    (page("103", "1ST FLOOR PLAN - REAR", discipline=None), "sheet 103 may show this floor too and was not read", ("1ST", "")),
    (page("103", None, discipline=None), "sheet 103 may show this floor too and was not read", ("1ST", "2ND", "")),
    (page("A-103.00", "PROPOSED 1ST AND OTHER FLOOR PLANS"), "sheet A-103.00 may show this floor too and was not read", ("1ST", "2ND", "")),
])
def test_a_page_nothing_is_known_of_counts_as_unread(extra, said, floors):
    """on the floor its title names and in the building; one that names none on every floor. The pairing refused none of them."""
    mech = page("MH-200.00", "1ST FLOOR MECHANICAL PLAN", 1, file_id="m", file_name="MH.pdf", discipline="MH", title_read=SETTLED)
    w = read(more=[extra, mech])
    assert reason(line(w)) == said
    for level in ("1ST", "2ND", ""):
        assert line(w, level).minimum is (level in floors), level
        assert stands(line(w, level)) is (level not in floors), level


KNOWN = [page("M-200", "1ST FLOOR PLAN"), page("P-101.00", None), page("SP-1", "FLOOR PLAN"), page("FO-100", "CELLAR PLAN"), page("A-150", "1ST FLOOR PLUMBING PLAN"),
         page(None, "SECOND FLOOR FIRE SPRINKLER/STANDPIPE PLAN"), page("A-200", "NORTH & SOUTH ELEVATIONS"), page("A-300", "SECTION A-A"), page("A-201", "SOUTH ELEVATION (MAIN STREET)"),
         page("A-400", "WINDOW / DOOR SCHEDULES"), page("A-500", "CONSTRUCTION DETAILS"), page("A-501", "FLOOR PLAN DETAILS"), page("A-600", "REFLECTED CEILING PLANS"),
         page("RCP-1", None), page("A-700", "WALL PARTITION"), page("A-701", "FINISHES SCHEDULE AND PLUMBING SPECS"), page("T-001", "COVER SHEET"), page("G-100", None),
         page("Z-101", "PLOT PLAN, ZONING ANALYSIS, MAPS & NOTES"), page("G-101", None, is_spec_page=True), page("A-702", "BATHROOM TILE LAYOUT"), page("A-703", "ENLARGED KITCHEN PLANS")]
MAYBE = [page("A-103", "1ST FLOOR PLAN AND DOOR SCHEDULE"), page("A-103", "ROOF & MECHANICAL BULKHEAD PLAN"), page("G-103", "2ND FLOOR PLAN"), page("A-103", "FLOOR"), page("A-103", "LEVEL 3"),
         page("A-103", "CELLAR / FOUNDATION PLAN"), page("A-103", "1ST FLOOR PLAN & NOTES"), page("X-9", "GENERAL"), page("", ""),
         page("M-200", "1ST FLOOR PLAN", sheet_number_doubt="two numbers stand on it")]


@pytest.mark.parametrize("p", KNOWN, ids=lambda p: f"{p['sheet_number']} {p['sheet_title']}")
def test_what_a_sheet_says_it_is_counts(p):
    assert U.unread([p], []) == []


@pytest.mark.parametrize("p", MAYBE, ids=lambda p: f"{p['sheet_number']} {p['sheet_title']}")
def test_a_sheet_that_does_not_say_it_is_something_else_is_unread(p):
    assert len(U.unread([p], [])) == 1


def test_one_that_was_read_is_not_unread_and_a_part_of_it_that_was_not_is():
    p = page("A-101", FIRST)
    assert U.unread([dict(p)], [p]) == []                                                                  # (the reading works on copies)
    assert U.unread([p], [p], [dict(p, sheet_title=SECOND)]) == [("A-101", ["2"])]


CONTENTS = "MECHANICAL PLANS\nTABLE OF CONTENTS\nM-100\nGENERAL NOTES\nM-200\n1ST FLOOR\nM-201\n2ND FLOOR\nM-300\nDETAILS"


def test_the_list_of_drawings_of_its_own_file_names_a_sheet_that_names_nothing():
    file = [page(None, None, n, file_id="m", file_name="MH.pdf", discipline="ME", raw_text=CONTENTS if n == 1 else "BEDROOM") for n in range(1, 5)]
    assert U.unread(file, []) == []
    longer = file + [page(None, None, 5, file_id="m", file_name="MH.pdf", raw_text="BEDROOM")]
    assert len(U.unread(longer, [])) == 5                                                                  # (a page more than the list names)
    mixed = [dict(file[0], raw_text=CONTENTS + "\nA-100\n1ST FLOOR PLAN"), *file[1:]]
    assert len(U.unread(mixed, [])) == 4                                                                   # (it names an architect's sheet too)


def test_the_floor_a_title_names():
    assert U.floors(page("A-1", "PROPOSED 4TH-6TH FLOOR PLAN")) == ["4", "5", "6"] and U.floors(page("A-1", "FLOOR PLAN")) == []
    assert U.floors(page("A-1", "ROOF PLAN")) == ["roof"]
