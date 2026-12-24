"""A whole-building number on "What to order" is shown as checked ONLY when nothing was refused for it.

The live defect (Baily, 3846 Bailey): the page said "for the whole building" and printed "F1 door 32 each | Yes"
while floors 5-7 were refused whole, F1 on the 3rd floor was refused (short count) and every building total was
refused. 32 was the sum of the floor lines that survived. The fixture here is SYNTHETIC and Baily-shaped:

    tag T1 confirmed on floors 1 and 2, refused on floor 3 (short count), refused at building scope, and a
    sheet that holds floors 5, 6 and 7 together refused for every tag of its schedule ("(all)").
    tag T2 (a window) confirmed on floors 1 and 2 with nothing refused for it: it stays a checked number.

Run alone, as CI does:  cd backend && python -m pytest tests/test_a_partial_total_is_never_checked.py -q
"""
import io
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from openpyxl import load_workbook  # noqa: E402

from lib import plan_takeoff_export as X  # noqa: E402
from lib import plan_takeoff_plain as PL  # noqa: E402

FILED = "the filed set"
NOTE = "count confirmed from tag symbols; placement not proven (this PDF draws no door/window layers)"
CAVEAT = "count confirmed from tag symbols; placement not proven"
SHEET_105 = ("doors and windows not read: A-105.00 (PROPOSED 5TH, 6TH, 7TH FLOOR PLAN) names 3 levels (5, 6, 7) "
             "and its drawings are not separated with proof: the sheet names 3 levels but 1 titled drawing(s) were found")


def _line(item, tag, level, qty, scope="Floor", reason="", check=NOTE, trade="Doors & windows"):
    return X.Line(trade, item, tag, scope, level, qty, "ea", FILED, "A-102.00", "A-102.00: AR.pdf p15",
                  check if qty is not None else "", f"{qty} {tag}" if qty is not None else "", reason)


def _takeoff():
    ok = [
        _line("DOOR SCHEDULE", "T1", "PROPOSED 1ST FLOOR PLAN", 4),
        _line("DOOR SCHEDULE", "T1", "PROPOSED 2ND FLOOR PLAN", 16),
        _line("WINDOW SCHEDULE", "T2", "PROPOSED 1ST FLOOR PLAN", 3),
        _line("WINDOW SCHEDULE", "T2", "PROPOSED 2ND FLOOR PLAN", 5),
    ]
    refused = [
        _line("DOOR SCHEDULE", "T1", "PROPOSED 3RD FLOOR PLAN", None,
              reason="T1 on A-103.00 (filed set): not counted - the text layer prints it 1 more time(s) than a tag "
                     "symbol was read for (15 tag symbol(s) read, 16 printed outside tables; a tag under a dimension, "
                     "under another symbol, or in a shape not read)"),
        _line("DOOR SCHEDULE", "T1", "", None, scope="Building",
              reason="sheets that could carry these symbols could not be read: " + SHEET_105),
        _line("DOOR SCHEDULE", "(all)", "PROPOSED 5TH, 6TH, 7TH FLOOR PLAN", None,
              reason="a sheet on this floor could not be read: " + SHEET_105),
    ]
    return X.Takeoff(ok, refused, None, None)


def _rows():
    return {r.what: r for r in PL.plain(_takeoff(), None).rows}


# ── 1. the total ───────────────────────────────────────────────────────────

def test_a_tag_refused_anywhere_has_no_checked_total():
    r = _rows()["T1 door"]
    assert r.checked is False
    assert r.qty is None, "the sum of the surviving floors (20) must never be shown as the building"
    assert not r.minimum and "at least" not in (r.what + r.checked_text).lower()
    assert "Yes" not in r.checked_text
    assert r.checked_text.startswith(("Not counted for the whole building", "No - Not counted"))


def test_the_words_name_the_floors_from_the_refused_lines():
    t = _rows()["T1 door"].checked_text
    assert "floors 5, 6, 7 not read" in t, t
    assert "floor 3 could not be confirmed" in t, t


def test_a_tag_nothing_was_refused_for_stays_a_checked_number():
    r = _rows()["T2 window"]
    assert (r.checked, r.qty) == (True, 8), "the all-tags refusal is for the DOOR schedule only"
    assert r.checked_text.startswith("Yes")


def test_every_yes_row_has_zero_refused_lines_for_its_tag():
    t = _takeoff()
    for r in PL.plain(t, None).rows:
        if r.checked:
            tag = r.what.split()[0]
            assert not [l for l in t.refused if l.tag == tag], r


def test_the_summary_counts_only_rows_that_are_still_checked():
    assert PL.summary(PL.plain(_takeoff(), None))["checked"] == 1


# ── 2. by floor ────────────────────────────────────────────────────────────

def test_a_refused_floor_says_not_counted_and_a_blank_means_none():
    p = PL.plain(_takeoff(), None)
    r = _rows()["T1 door"]
    assert dict(r.floors) == {"1": 4, "2": 16}
    assert set(r.not_counted) == {"3", "5", "6", "7"}
    assert p.floors_used() == ["1", "2", "3", "5", "6", "7"], "levels come from the takeoff, 5-7 included"


def _by_floor_cells(ws):
    rows = [r for r in ws.iter_rows(values_only=True)]
    head = next(r for r in rows if r[0] == "Item")
    return head, {r[0]: r for r in rows if r[0] and r[0] != "Item"}


def test_the_workbook_by_floor_sheet_says_not_counted_never_a_blank_for_a_refused_floor():
    wb = load_workbook(io.BytesIO(X.write(_takeoff(), project_name="Synthetic", generated="2026-12-17")))
    head, rows = _by_floor_cells(wb[X.FLOOR_SHEET])
    cols = {h: i for i, h in enumerate(head) if h}
    t1 = rows["T1 door"]
    assert t1[cols["Floor 1"]] == 4 and t1[cols["Floor 2"]] == 16
    for f in ("Floor 3", "Floor 5", "Floor 6", "Floor 7"):
        assert t1[cols[f]] == "not counted", (f, t1)
    assert t1[cols["Whole building"]] == "not counted"
    t2 = rows["T2 window"]
    assert t2[cols["Floor 5"]] is None, "T2 has no refused floor: a blank means none"
    assert t2[cols["Whole building"]] == 8


def test_the_page_by_floor_table_says_not_counted():
    page = PL.html(PL.plain(_takeoff(), None), project_name="Synthetic", generated="2026-12-17")
    by_floor = page[page.index("By floor"):]
    assert by_floor.count("not counted") >= 5          # floors 3, 5, 6, 7 and the whole building
    assert "Floor 7" in by_floor


def test_the_first_sheet_has_no_number_for_a_refused_total():
    wb = load_workbook(io.BytesIO(X.write(_takeoff(), project_name="Synthetic", generated="2026-12-17")))
    row = next(r for r in wb[X.PLAIN_SHEET].iter_rows(values_only=True) if r[0] == "T1 door")
    assert row[1] is None and "Yes" not in str(row[3]) and "not read" in str(row[3])


# ── 3. the placement caveat ────────────────────────────────────────────────

def test_a_symbol_count_carries_its_caveat_into_the_item_the_page_and_the_workbook():
    t = _takeoff()
    rows = _rows()
    assert CAVEAT in rows["T2 window"].caveat
    page = PL.html(PL.plain(t, None), project_name="Synthetic", generated="2026-12-17")
    assert PL.CAVEAT_TITLE in page and CAVEAT in page
    wb = load_workbook(io.BytesIO(X.write(t, project_name="Synthetic", generated="2026-12-17")))
    first = " ".join(str(c) for r in wb[X.PLAIN_SHEET].iter_rows(values_only=True) for c in r if c)
    assert PL.CAVEAT_TITLE in first and CAVEAT in first
    by_floor = " ".join(str(c) for r in wb[X.FLOOR_SHEET].iter_rows(values_only=True) for c in r if c)
    assert CAVEAT in by_floor
    assert CAVEAT in page[page.index("By floor"):], "the by-floor table carries it too"


def test_a_count_with_no_symbol_note_carries_no_caveat():
    t = X.Takeoff([_line("DOOR SCHEDULE", "T9", "PROPOSED 1ST FLOOR PLAN", 2, check="")], [], None, None)
    r = PL.plain(t, None).rows[0]
    assert r.checked and r.caveat == ""


# ── 4. the reasons ─────────────────────────────────────────────────────────

def test_a_sheet_that_holds_three_floors_is_not_called_an_unreadable_tag():
    s = PL.short_reason("Doors & windows", "a sheet on this floor could not be read: " + SHEET_105)
    assert s.startswith("Sheet A-105 is one plan drawn for floors 5, 6 and 7 together")
    assert "tag" not in s.lower()


def test_a_building_line_says_it_was_not_totalled_because_floors_were_not_counted():
    s = PL.short_reason("Doors & windows", "sheets that could carry these symbols could not be read: " + SHEET_105)
    assert s == "not totalled for the building because floors 5-7 could not be counted", s


def test_a_door_no_plan_prints_says_so():
    s = PL.short_reason("Doors & windows",
                        "D30 (DOOR SCHEDULE): in the schedule, but not counted - the schedule draws it as a rect but "
                        "no plan prints it in one; also: sheets that could carry these symbols could not be read: "
                        + SHEET_105)
    assert s.startswith("In the door schedule, but the app found no door tag it can read for it on the floor plans")
    assert "could not be read" not in s


def test_a_short_count_says_how_many_tags_the_plan_shows_and_how_many_were_read():
    r = ("D36 on A-102.00 (filed set): not counted - the text layer prints it 5 more time(s) than a tag symbol was "
         "read for (9 tag symbol(s) read, 14 printed outside tables; a tag under a dimension, under another symbol, "
         "or in a shape not read)")
    s = PL.short_reason("Doors & windows", r, "PROPOSED 2ND FLOOR PLAN")
    assert "the plan shows 14 tags but we could only read 9" in s
    assert s.startswith("D36 on the 2nd floor")
    assert "text layer" not in s


def test_a_real_unread_tag_is_still_called_one():
    assert PL.short_reason("Doors & windows", "a tag or symbol on this floor could not be read") == \
        "a tag on the drawing could not be read"


def test_the_red_box_counts_lines_not_doors():
    p = PL.plain(_takeoff(), None)
    n, text = PL.not_in_totals(p, "filed", "Doors and windows")
    assert n == 3
    assert "3 lines" not in text or "doors" not in text.split("–")[0]
    assert "doors or windows" not in text and "door or window" not in text
    assert ".;" not in text and "..;" not in text, "a sentence that ends in a full stop is not followed by a semicolon"
    assert PL.left_out_words("Doors and windows", 19) == "19 lines"
    assert PL.left_out_words("Doors and windows", 1) == "1 line"
