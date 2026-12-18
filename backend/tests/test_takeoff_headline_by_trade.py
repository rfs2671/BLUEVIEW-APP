"""The Quantities headline compares like with like, trade by trade (Baily: it said "12 counted, 609 left out", which
divided 12 item TYPES by 609 individual rooms and tags).

  * a room area the drawing PRINTS is a quantity the drawing itself states: counted, once, labelled "as printed on the
    drawings (not measured)", per floor and per kind of room; one the label and the apartment table disagree on, or
    whose name could not be read whole, stays left out;
  * a plan titled for several floors is counted once per named floor, labelled typical; a room that names no floor
    on a sheet that draws several is NOT spread over them;
  * each trade's line counts its own unit: types of types, printed areas of printed areas, riser tags in their own
    sentence, never one ratio across different things;
  * riser tags are one plain line per SHEET, not one per tag;
  * no number that was counted before changes.
"""
from __future__ import annotations

import os
import sys
from types import SimpleNamespace as NS

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lib import plan_takeoff_plain as PL  # noqa: E402


def _room(unit, name, kind, figure, sheets="A-102.00", level="", set_key="filed"):
    return PL.PrintedRoom(set_key, unit, name, kind, "sentence", sheets, "", figure, level)


def _areas(rooms, sheet_floors):
    rows, left = PL.area_rows(rooms, sheet_floors)
    return PL.Plain([], [], None, tuple(rooms), tuple(rows), tuple(left))


def test_printed_areas_are_added_per_floor_and_per_kind_of_room_and_counted_once():
    rooms = [
        _room("2A", "BEDROOM #1", "twice", 100.0),
        _room("2A", "LIVING RM / KITCHEN", "twice", 200.0),
        _room("", "BATHROOM", "plan", 40.0),
        _room("", "CORRIDOR", "plan", 300.0),
        _room("", "STAIRS", "plan", 70.0),
        _room("", "MAIN LOBBY", "plan", 500.0, sheets="A-101.00"),
    ]
    p = _areas(rooms, {"A-102.00": ["2"], "A-101.00": ["1"]})
    by = {(r.floor, r.group): (r.rooms, r.sf) for r in p.areas}
    assert by[("2", "Apartment rooms")] == (3, 340.0)
    assert by[("2", "Corridors")] == (1, 300.0) and by[("2", "Stairs")] == (1, 70.0)
    assert by[("1", "Lobbies and shared rooms")] == (1, 500.0)
    t = PL.area_totals(p, "filed")
    assert t["rooms"] == len(rooms) and t["sf"] == sum(r.figure for r in rooms)      # every printed room once


def test_a_figure_the_plan_and_the_table_disagree_on_or_a_name_not_read_whole_is_never_added():
    rooms = [_room("2A", "BEDROOM #1", "twice", 100.0),
             _room("", "BEDROOM #1", "refused", None),
             _room("", "(label not read whole)", "unread", None)]
    p = _areas(rooms, {"A-102.00": ["2"]})
    t = PL.area_totals(p, "filed")
    assert (t["rooms"], t["sf"], t["unread"], t["disagree"]) == (1, 100.0, 1, 1)
    assert "1 of 3 printed areas counted, 100 sq ft" in PL.area_words(t)
    assert "1 whose room name could not be read whole" in PL.area_words(t)
    assert "1 where the plan and the apartment table print different areas" in PL.area_words(t)


def test_a_plan_titled_for_three_floors_counts_once_per_named_floor_and_says_typical():
    # each floor's own line already carries its floor ("fifth floor" ...): the three copies are three floors
    rooms = [_room("", "BATHROOM", "plan", 39.0, sheets="A-105.00", level=lv) for lv in ("fifth floor", "sixth floor", "seventh floor")]
    p = _areas(rooms, {"A-105.00": ["5", "6", "7"]})
    assert sorted((r.floor, r.rooms, r.typical_rooms) for r in p.areas) == [("5", 1, 1), ("6", 1, 1), ("7", 1, 1)]
    cols, rows, tot, notes = PL.area_table(p, "filed")
    assert [r[0] for r in rows] == ["Floor 5 (typical)", "Floor 6 (typical)", "Floor 7 (typical)"] and tot[-2] == 3
    assert any("share one plan" in n and "floors 5, 6, 7" in n for n in notes)
    # one line that names several floors in its own title counts once for each
    one = _areas([_room("", "CORRIDOR", "plan", 700.0, sheets="A-105.00", level="PROPOSED 5TH, 6TH, 7TH FLOOR PLAN")], {"A-105.00": ["5", "6", "7"]})
    assert [(r.floor, r.sf) for r in one.areas] == [("5", 700.0), ("6", 700.0), ("7", 700.0)]


def test_a_room_that_names_no_floor_on_a_sheet_of_several_floors_is_not_spread_over_them():
    p = _areas([_room("", "BATHROOM", "plan", 39.0, sheets="A-300.00")], {"A-300.00": ["1", "2", "3", "4"]})
    assert [(r.floor, r.rooms) for r in p.areas] == [("Other", 1)]
    assert PL.area_totals(p, "filed")["rooms"] == 1


def test_each_trade_line_counts_its_own_unit_and_never_one_ratio_across_units():
    rows = ([PL.Item("filed", "Doors and windows", f"D{i} door", 4, "each", True, "") for i in range(11)]
            + [PL.Item("filed", "Doors and windows", f"X{i} door", None, "each", False, "Not counted for the whole building - 2nd floor not read") for i in range(4)])
    nc = [PL.NotChecked("filed", "Plumbing pipes (stacks)", "sheet P-301 (floor 1): riser tags could not be followed", 25, "gap", ("riser tag", "riser tags")),
          PL.NotChecked("filed", "Plumbing pipes (stacks)", "sheet P-302 (floor 2): riser tags could not be followed", 23, "gap", ("riser tag", "riser tags")),
          PL.NotChecked("filed", "Doors and windows", "X1 on the 2nd floor: the plan shows 14 tags but we could only read 9", 1, "gap")]
    areas = _areas([_room("2A", "BEDROOM #1", "twice", 100.0), _room("", "(label not read whole)", "unread", None)], {"A-102.00": ["2"]})
    p = PL.Plain(rows, nc, None, areas.printed, areas.areas, areas.area_left)
    lines = {t["trade"]: t for t in PL.tallies(p)}
    assert lines["Doors and windows"]["text"].startswith("Doors and windows: 11 of 15 types counted. Not counted: X0 door, X1 door")
    assert (lines["Doors and windows"]["counted"], lines["Doors and windows"]["of"], lines["Doors and windows"]["unit"]) == (11, 15, "types")
    assert lines["Plumbing pipes (stacks)"]["text"] == ("Plumbing pipes (stacks): nothing could be counted. "
                                                         "Left out: 48 riser tags on 2 sheets (the list below says which).")
    assert lines["Room areas"]["text"].startswith("Room areas: 1 of 2 printed areas counted, 100 sq ft in all, as printed on the drawings (not measured)")
    for t in lines.values():          # no line puts a type count over a room or tag count
        assert not any(x in t["text"] for x in ("609", " of 48", "of 63"))


def test_the_summary_keeps_the_old_numbers_and_adds_the_per_trade_lines():
    rows = [PL.Item("filed", "Doors and windows", "D1 door", 4, "each", True, "")]
    p = PL.Plain(rows, [PL.NotChecked("filed", "Walls", "no wall layers", 6, "gap", ("sheet", "sheets"))], None)
    s = PL.summary(p)
    assert s["checked"] == 1 and s["not_checked"] == 6
    assert [t["trade"] for t in s["by_trade"]] == ["Doors and windows", "Walls"]
    assert s["by_trade"][1]["text"].startswith("Walls: nothing could be counted. Left out: 6 sheets")


def _stack_takeoff(sheets):
    tl = [NS(trade="Plumbing stacks", item="Stack (tag unread)", detail="", basis="Located", level=lv, sheet=sh, track="the filed set",
             qty=None, unit="ea", status="Refused", note="",
             reason="not located: the leader line runs into too many other lines to follow (the strokes carry no layer names)")
          for sh, lv, n in sheets for _ in range(n)]
    return NS(lines=[], refused=[], trades=NS(lines=[], refused=tl, totals=[], openings=[]))


def test_riser_tags_are_one_plain_line_per_sheet_not_one_per_tag():
    p = PL.plain(_stack_takeoff([("P-301.00", "PROPOSED 1ST FLOOR PLAN", 25), ("P-305.00", "", 23), ("P-306.00", "PROPOSED ROOF PLAN", 1)]), None)
    ns = [n for n in p.not_checked if n.trade == "Plumbing pipes (stacks)"]
    assert len(ns) == 3 and sorted(n.count for n in ns) == [1, 23, 25] and sum(n.count for n in ns) == 49
    assert all(n.noun == ("riser tag", "riser tags") for n in ns)
    one = [n for n in ns if n.count == 25][0]
    assert one.what.startswith("sheet P-301 (floor 1): ") and "no riser is placed" in one.what and "by hand" in one.what
    assert any(n.what.startswith("sheet P-305: ") for n in ns)          # a sheet that names no floor says none
    page = PL.html(p, project_name="x", generated="2026-12-18")
    assert "25 riser tags" in page and "sheet P-301" in page


def test_the_page_and_the_workbook_print_the_headline_and_the_area_table():
    from lib import plan_takeoff_export as X
    from openpyxl import load_workbook
    import io
    rooms = [_room("2A", "BEDROOM #1", "twice", 100.0), _room("", "CORRIDOR", "plan", 300.0)]
    a = _areas(rooms, {"A-102.00": ["2"]})
    p = PL.Plain([PL.Item("filed", "Doors and windows", "D1 door", 4, "each", True, "")], [], None, a.printed, a.areas, a.area_left)
    page = PL.html(p, project_name="x", generated="2026-12-18")
    assert "What was counted, trade by trade" in page and PL.AREA_TITLE in page and "Whole building" in page
    assert "Floor 2" in page and "400" in page
    cols, arows, tot, _n = PL.area_table(p, "filed")
    assert tot[-2:] == [2, 400]
    # the workbook's first sheet carries the same two things (a real takeoff of printed areas)
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import test_a_printed_room_area_reads_plainly as T
    wb = load_workbook(io.BytesIO(X.write(T._takeoff(), project_name="x", generated="2026-12-18")))
    cells = [str(c) for row in wb[X.PLAIN_SHEET].iter_rows(values_only=True) for c in row if c]
    assert any(c.startswith("Room areas: 3 of 5 printed areas counted") for c in cells)
    assert PL.AREA_TITLE in " ".join(cells) and "Whole building" in cells
