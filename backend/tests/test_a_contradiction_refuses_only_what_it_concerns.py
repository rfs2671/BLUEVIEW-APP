"""Rows that do not number what their sheet's look found keep back the counts they concern, and no others; and nothing that is
really in doubt gets a number."""
import pytest

from lib import plan_search as S
from lib import plan_takeoff_export as X

FAMS = {"PTAC SCHEDULE": ["PTAC-1", "PTAC-2"], "EXHAUST FAN SCHEDULE": ["EF-1"], "WATER HEATER SCHEDULE": ["WH-1"]}
FAM = {t: n for n, ts in FAMS.items() for t in ts}


def glyph(label, i, count, page="m1", family=None):
    return {"project_id": "p", "page_id": page, "record_type": "glyph", "tier": S._GLYPH_TIER, "label": label, "glyph_status": "resolved", "ordinal": i,
            "sheet_number": f"M-10{page[1]}.00", "sheet_title": f"{['', 'FIRST', 'SECOND'][int(page[1])]} FLOOR HVAC PLAN", "unit": None, "file_id": "f",
            "page_number": int(page[1]), "bbox": [i, 0, i + 1, 1],
            "payload": {"family": family or FAM[label], "mech_count": count, "label_at": [i, 5], "track": "filed", "placement": "sheet"}}


def sheets(ptac=2, ef=1):
    """floor 1: PTAC-1 twice, EF-1; floor 2: PTAC-2, WH-1. `ptac`, `ef`: how many the look at floor 1 found"""
    return [glyph("PTAC-1", 0, ptac), glyph("PTAC-1", 1, ptac), glyph("EF-1", 2, ef), glyph("PTAC-2", 0, 1, "m2"), glyph("WH-1", 1, 1, "m2")]


def books(rows, fams=FAMS, double=False):
    got, cs = [], []
    for n, tags in fams.items():
        c = S.glyph_census("family", "p", ["m1", "m2"], 0, family=n, tags=tags, track="filed")
        mine = [r for r in rows if S.glyph_in_census(r, c)]
        got += mine * (2 if double else 1)
        cs.append(dict(c, count=len(mine)))
    return S.glyph_books(got + cs + [S.glyph_census("refusals", "p", ["m1", "m2"], 0, track="filed")]).totals


def totals(book):
    return {t: S._building_count(book, f, [t]) for f in book.families.values() for t in f.tags}


ALL = {"PTAC-1": 2, "PTAC-2": 1, "EF-1": 1, "WH-1": 1}


def test_nothing_wrong_nothing_refused():
    assert totals(books(sheets())) == ALL


def test_a_row_brought_by_two_questions_is_one_row():
    assert totals(books(sheets(), double=True)) == ALL


def test_more_rows_than_were_found_concerns_that_schedule_alone():
    book = books(sheets(ptac=1))
    assert totals(book) == {"PTAC-1": None, "PTAC-2": None, "EF-1": 1, "WH-1": 1}
    fam = book.families["PTAC SCHEDULE"]
    assert "2 located" in X._building_why(book, fam, ["PTAC-1"], 2)
    assert S._floor_count(book, fam, ["PTAC-1"], S._row_floor(sheets()[0])) is None
    assert S._floor_count(book, book.families["EXHAUST FAN SCHEDULE"], ["EF-1"], S._row_floor(sheets()[0])) == 1


def test_lost_rows_concern_every_schedule_the_sheet_does_not_prove():
    """floor 1 lost a PTAC-1. EF-1's own rows there are all in hand; WH-1 has none there and may have lost them too."""
    assert totals(books(sheets(ptac=3))) == {"PTAC-1": None, "PTAC-2": None, "EF-1": 1, "WH-1": None}


def test_a_schedule_short_on_two_sheets_says_so_of_both():
    rows = sheets(ptac=3)
    rows[3]["payload"]["mech_count"] = 4
    book = books(rows)
    assert totals(book)["PTAC-2"] is None and len(book.invariant) == 2
    why = X._building_why(book, book.families["PTAC SCHEDULE"], ["PTAC-2"], 1)
    assert "against 3" in why and "against 4" in why


def test_rows_that_contradict_one_another_are_a_contradiction():
    rows = sheets()
    rows[0]["payload"]["mech_count"] = 3
    assert totals(books(rows)) == {"PTAC-1": None, "PTAC-2": None, "EF-1": 1, "WH-1": None}


def test_a_mark_of_two_schedules_has_no_number_and_the_other_marks_keep_theirs():
    fams = {**FAMS, "UNIT SCHEDULE": ["PTAC-1", "AC-9"]}
    rows = sheets() + [glyph("PTAC-1", 10 + i, 3, family="UNIT SCHEDULE") for i in range(2)] + [glyph("AC-9", 12, 3, family="UNIT SCHEDULE")]
    book = books(rows, fams)
    got = {(n, t): S._building_count(book, f, [t]) for n, f in book.families.items() for t in f.tags}
    assert got == {("PTAC SCHEDULE", "PTAC-1"): None, ("PTAC SCHEDULE", "PTAC-2"): 1, ("UNIT SCHEDULE", "PTAC-1"): None, ("UNIT SCHEDULE", "AC-9"): 1,
                   ("EXHAUST FAN SCHEDULE", "EF-1"): 1, ("WATER HEATER SCHEDULE", "WH-1"): 1}
    fam = book.families["PTAC SCHEDULE"]
    assert X._building_why(book, fam, ["PTAC-1"], 2) == "PTAC-1 is a mark of 2 schedules (PTAC SCHEDULE and UNIT SCHEDULE), so their numbers are not added"
    assert S._building_count(book, fam, fam.tags) is None and S._floor_count(book, fam, ["PTAC-1"], S._row_floor(rows[0])) is None
    assert not S.glyph_values("There are 2 PTAC-1.", book) & {"2"}


def test_rows_under_a_schedule_the_set_no_longer_has_refuse_the_whole_schedule():
    """the pass counted against another list than today's: no mark of it is proven"""
    rows = sheets() + [glyph("PTAC-1", 10, 1, family="OLD SCHEDULE")]
    got = totals(books(rows))
    assert got["PTAC-1"] is None and got["PTAC-2"] is None and got["EF-1"] == 1 and got["WH-1"] == 1


@pytest.mark.parametrize("lost", range(5))
def test_no_wrong_number_gets_out_when_any_one_row_is_lost(lost):
    rows = sheets()
    gone = rows.pop(lost)
    got = totals(books(rows))
    for tag, n in got.items():
        assert n in (None, ALL[tag]), (gone["label"], tag, n)
