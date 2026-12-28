"""Mirrors, wall tile and other finishes: the takeoff says which drawings they are on and whether the set has them (lib.plan_design_sheets). Made-up sheets."""
import io
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from openpyxl import load_workbook  # noqa: E402

from lib import plan_design_sheets as D  # noqa: E402
from lib import plan_takeoff_export as X  # noqa: E402
from lib import plan_takeoff_pick as K  # noqa: E402
from lib import plan_takeoff_plain as P  # noqa: E402
import test_takeoff_plain_list as TP  # noqa: E402


@pytest.mark.parametrize("number,title", [
    ("ID-301.00", "2ND FLOOR"), ("ID201", ""), ("AI-101", "PLAN"), ("INT-2.01", "LOBBY"), ("I-101", "LOBBY PLAN"),
    ("A-601", "INTERIOR ELEVATIONS"), ("A-602", "ROOM FINISH SCHEDULE"), ("A-603", "FINISHES PLAN"), ("A-604", "BATHROOM ELEVATIONS"),
    ("A-605", "KITCHEN WALL ELEVATIONS"), (None, "TILE LAYOUT")])
def test_a_design_sheet_is_known_by_its_number_or_its_title(number, title):
    assert D.is_design_sheet(number, title)


@pytest.mark.parametrize("number,title", [
    ("A-201", "NORTH ELEVATION"), ("A-401", "WALLS AND FLOOR SCHEDULE"), ("A-100", "WINDOW / DOOR SCHEDULES"), ("A-505", "ADA BATHROOM DETAILS"),
    ("A-506", "ACCESSIBLE BATHROOM ELEVATIONS"), ("A-101", "1ST FLOOR PLAN"), ("A-102", "FINISHED FLOOR PLAN"), ("P-301", "PLUMBING UNIT PLANS"),
    ("I", ""), ("1-101", "FIRST FLOOR"), (None, None), ("A-700", "INTERIOR PARTITION TYPES"), ("M-501", "ELEVATOR INTERIOR")])
def test_no_other_sheet_is_taken_for_one(number, title):
    assert not D.is_design_sheet(number, title)


def test_the_sheets_are_named_once_in_order_and_a_long_list_is_cut():
    pages = [{"sheet_number": f"ID-10{i}", "sheet_title": "X"} for i in (3, 1, 2, 1, 5, 4, 6)] + [{"sheet_number": "A-101", "sheet_title": "PLAN"}]
    got = D.sheets(pages)
    assert got == ("ID-101", "ID-102", "ID-103", "ID-104", "ID-105", "ID-106")
    assert "(ID-101, ID-102, ID-103, ID-104 and 2 more)" in D.said(got) and "No interior design" not in D.said(got)


def words(blob):
    return "\n".join(str(c) for ws in load_workbook(io.BytesIO(blob)) for r in ws.iter_rows(values_only=True) for c in r if c is not None)


@pytest.mark.parametrize("found", [(), ("ID-101",)])
def test_the_screen_the_excel_and_the_pdf_all_say_it(found):
    t = TP._takeoff()._replace(design=found)
    p = P.plain(t, t.height)
    line = D.said(found)
    assert P.summary(p)["finishes"] == line
    assert line in words(X.write(t, project_name="Made Up", generated="2026-12-28")) and line in P.html(p, project_name="Made Up")
    s = K.source(t)
    assert K.pick(s, (), ["1"]).notes[0] == line
    for job, what in (("mirrors", "Mirrors"), ("tile", "Wall tile and tile in other rooms")):
        got = K.pick(s, [job])
        assert any(n.startswith(D.said(found, what)) for n in got.notes)
        assert D.said(found, what) in words(X.write(t, project_name="Made Up", generated="2026-12-28", picked=got))


def test_tile_with_no_bathroom_area_says_that_too():
    assert K.NO_TILE in K.pick(K.source(TP._takeoff()._replace(design=())), ["tile"], ["1"]).notes


def test_a_takeoff_nobody_looked_up_the_sheets_for_says_nothing():
    t = TP._takeoff()
    assert t.design is None and P.summary(P.plain(t, t.height))["finishes"] == "" and D.said(None) == ""


def test_the_server_hands_the_sets_own_sheets_over():
    src = (HERE.parent / "server.py").read_text(encoding="utf-8")
    body = src[src.index("async def _takeoff_for("):]
    assert "design=_pds.sheets(set_pages)" in body[:body.index("\n@api_router")]
