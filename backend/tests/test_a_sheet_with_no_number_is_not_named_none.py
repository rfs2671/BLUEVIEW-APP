"""A sheet whose number was not read is no sheet of the floor line: "None is not paired with the architect's plan" was on a real list (2026-12-27)."""
from lib import plan_clash_floors as FL

PIPES = {"page_id": "p1", "sheet_number": "P-1.00", "sheet_title": "CELLAR PLUMBING PLAN", "track": "filed"}
COVER = {"page_id": "s0", "sheet_number": None, "sheet_title": "PROPOSED 10 STORY & CELLAR BUILDING", "track": "filed"}
FRAMING = {"page_id": "s1", "sheet_number": "S-1.00", "sheet_title": "CELLAR FRAMING PLAN", "track": "filed"}


def _cellar(pages, refused):
    got = FL.floor_statuses(structure=[], plumbing=[], sleeves=[], sleeve_sheets=[], coverage=[], not_checked=[], reads=[], pages=pages,
                            pair_refusals=[{"sheet": refused, "reason": "x", "track": "filed"}])
    return next(f for f in got if f["floor"] == "cellar")


def test_a_sheet_with_no_number_is_not_named():
    row = _cellar([PIPES, COVER], None)
    assert row["status"] == FL.NOT_CHECKED and "None" not in row["text"] and FL.NO_PLAN in row["text"].lower(), row["text"]


def test_a_numbered_sheet_is_named_still():
    assert "S-1 is not paired with the architect's plan" in _cellar([PIPES, FRAMING], "S-1.00")["text"]
