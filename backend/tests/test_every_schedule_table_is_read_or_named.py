"""Every table under a door or window heading ends up read with its sizes, named as a disagreement, or named as not
read with the true reason; every size and quantity cell is in the result or named. Driven over headings, splits,
column styles, units and two buildings."""
import random
import re

import pytest

from lib import plan_openings as popen
from lib import plan_plan_tags as ppt
from lib import plan_schedule_any as psa
from lib import plan_search
from lib import plan_set_health as health
from lib import plan_takeoff_export as export
from lib.plan_records import column_role

FT = {36: "3'-0\"", 32: "2'-8\"", 30: "2'-6\"", 48: "4'-0\""}
HIGH = "7'-0\""


def _sch(rows, cols=("MARK", "WIDTH", "HEIGHT", "TYPE", "QTY"), name="DOOR SCHEDULE", sheet="A-600",
         tier="schedule_cell"):
    return {"name": name, "columns": [{"header": c, "role": column_role(c)} for c in cols], "rows": rows,
            "sheet_number": sheet, "tier": tier}


def _fam(fams, mark):
    got = [(n, f) for n, f in fams.items()
           if mark in (f.get("tags") or []) + (f.get("numeric") or []) + list(f.get("two_rows") or {})]
    return got[0] if got else (None, {})


def _said(fams):
    return " | ".join(h["detail"] for h in popen.unit_health(fams) + health.unreconciled(fams))


# one table: (the size cells, the column style) -> what is read
STYLES = {
    "wh": (("WIDTH", "HEIGHT"), lambda w: [FT[w], HIGH], True),
    "size": (("SIZE",), lambda w: [f"{FT[w]} x {HIGH}"], True),
    "bare_mm_head": (("WIDTH (MM)", "HEIGHT (MM)"), lambda w: [f"{w * 25.4:g}", "2133.6"], True),
    "bare_in_head": (("WIDTH (IN)", "HEIGHT (IN)"), lambda w: [f"{w}", "84"], True),
    "bare": (("WIDTH", "HEIGHT"), lambda w: [f"{w}", "84"], False),
    "metric": (("WIDTH", "HEIGHT"), lambda w: ["900", "2100"], False),
    "blank": (("WIDTH", "HEIGHT"), lambda w: ["", ""], False),
}


def _case(seed):
    r = random.Random(seed)
    heading = r.choice(["DOOR SCHEDULE", "WINDOW SCHEDULE", "DOOR AND WINDOW SCHEDULE", "Door Schedule"])
    style = r.choice(sorted(STYLES))
    cols, cells, readable = STYLES[style]
    split = r.choice(["one", "two sheets", "two buildings"])
    kinds = {"DOOR": ["D"], "WINDOW": ["W"]}.get(heading.split()[0].upper(), ["D"])
    if "AND" in heading:
        kinds = ["D", "W"]
    marks = [f"{k}{i}" for k in kinds for i in range(1, 4)]

    def row(m, width, qty, ditto=False):
        size = ['"'] * len(cols) if ditto else cells(width)
        return [m, *size, "SWING DOOR" if m[0] == "D" else "CASEMENT WINDOW", qty]
    ditto = r.random() < 0.3
    rows, truth = [], {}
    widths = {m: r.choice(sorted(FT)) for m in marks}
    for i, m in enumerate(marks):
        same = ditto and i and marks[i - 1][0] == m[0] and m[1] == "2"      # not the first row of a table
        widths[m] = widths[marks[i - 1]] if same else widths[m]
        qty = str(r.randint(1, 9))
        rows.append(row(m, widths[m], qty, same))
        truth[m] = (widths[m], qty)
    head = ("MARK",) + cols + ("TYPE", "QTY")
    if split == "one":
        tables = [_sch(rows, head, heading)]
    else:
        half = [x for x in rows if x[0][1] in "12"], [x for x in rows if x[0][1] == "3"]
        if split == "two sheets":
            tables = [_sch(half[0], head, heading), _sch(half[1], head, heading, "A-601")]
        else:                                   # the same marks, other sizes
            other = [row(m, r.choice([w for w in sorted(FT) if w != widths[m]]), truth[m][1]) for m in marks]
            tables = [_sch(rows, head, heading), _sch(other, head, heading, "A-700")]
    return tables, truth, readable, split


@pytest.mark.parametrize("seed", range(150))
def test_every_size_and_quantity_is_in_the_result_or_named(seed):
    tables, truth, readable, split = _case(seed)
    fams = popen.families(tables)
    said = _said(fams)
    for mark, (width, qty) in truth.items():
        name, f = _fam(fams, mark)
        assert name, (mark, fams)
        got = (f.get("widths") or {}).get(mark)
        differ = split == "two buildings" and (readable or mark in (f.get("two_rows") or {}))
        if differ:
            assert f"QTY {qty}" in f["two_rows"][mark], (mark, f["two_rows"])
            assert got is None and re.search(rf"\b{mark}: two rows under this heading disagree", said), (mark, got, said)
        elif readable:
            assert got == pytest.approx(width), (mark, width, got, said)
        else:
            assert got is None and (mark in (f.get("no_size") or {}) or mark in (f.get("two_rows") or {})), (mark, said)
        if not differ:
            assert str((f.get("qty") or {}).get(mark) or (f.get("printed_qty") or {}).get(mark)) == qty, (mark, f)


def test_two_buildings_with_the_same_marks_are_both_read():
    a = _sch([["D1", "3'-0\"", HIGH, "A", "1"], ["D2", "2'-6\"", HIGH, "A", "1"], ["D3", "2'-6\"", HIGH, "A", "1"]])
    b = _sch([["D1", "2'-8\"", HIGH, "B", "1"], ["D2", "3'-6\"", HIGH, "B", "1"]], sheet="A-700")
    f = popen.families([a, b])["DOOR SCHEDULE"]
    assert f["tags"] == ["D1", "D2", "D3"] and f["widths"] == {"D3": 30.0} and sorted(f["two_rows"]) == ["D1", "D2"]
    same = popen.families([a, dict(a, sheet_number="A-700")])["DOOR SCHEDULE"]
    assert not same.get("two_rows") and len(same["widths"]) == 3


def test_a_bare_number_with_no_unit_is_shown_as_written():
    f = popen.families([_sch([["D1", "900", "2100", "A", "1"], ["D2", "3'-0\"", HIGH, "A", "1"]])])["DOOR SCHEDULE"]
    assert f["widths"] == {"D2": 36.0}
    assert 'its schedule cell reads "900 x 2100" (unit not stated)' in _said({"DOOR SCHEDULE": f})


@pytest.mark.parametrize("name", ["DOOR AND WINDOW SCHEDULE", "DOOR SCHEDULE:", "Door Schedule"])
def test_the_disagreement_reaches_the_line_under_any_heading(name):
    s = _sch([["D1", "3'-0\"", HIGH, "SWING DOOR", "1"], ["W1", "4'-0\"", "5'-0\"", "CASEMENT WINDOW", "1"]], name=name)
    fams = popen.families([s])
    row = ppt.door_rows([s])[0]
    assert row["family"] in fams
    items = ppt.disagreements([{"subject": "D1", "family": row["family"], "schedule_sheet": "A-600",
                                "schedule_width": 36.0, "leaves": 1, "leaf_width": 34.0, "sheet": "A-101"}], "filed")
    ctx = export._Ctx([], None, {}, [export.Line(export.DOORS_WINDOWS, row["family"], export.S._type_name("D1"),
                                                 "Building", "", 3, "ea", "set", "A-101", "src", "", "")], [])
    export._size_notes(ctx, [dict(h, record_type="set_health") for h in items])
    assert "Schedule and plan disagree" in ctx.out[0].check


def test_a_louver_row_of_a_window_table_is_a_grille():
    f = popen.families([_sch([["W1", "3'-0\"", "5'-0\"", "CASEMENT", "1"], ["L1", "2'-0\"", "2'-0\"", "ALUMINUM LOUVER", "1"]],
                             name="WINDOW SCHEDULE")])
    assert f["WINDOW SCHEDULE"]["types"] == {"L1": "ALUMINUM LOUVER"}
    assert [h["subject"] for h in popen.unit_health(f) if h["detail"].startswith("grille")] == ["L1"]
    door = popen.families([_sch([["D1", "3'-0\"", HIGH, "LOUVERED", "1"]])])
    assert not door["DOOR SCHEDULE"].get("types")


def test_the_chat_says_whose_size_it_is():
    fams = {"WINDOW SCHEDULE": {"kind": "window", "sheet": "A-600", "tags": ["W1"],
                                "units": {"W1": {"text": "3'-0\" x 5'-0\""}}, "types": {"W3": "TRIPLE SPECIAL"}}}
    text = plan_search.render_set_health([dict(x, record_type="set_health") for x in popen.unit_health(fams)])
    assert "- W1: Size as scheduled: 3'-0\" x 5'-0\"." in text and "- W3: Schedule type: TRIPLE SPECIAL." in text


def test_a_hardware_schedule_is_named_and_is_no_door_family():
    s = _sch([["1", "HINGES", "3", "A"], ["2", "LOCKSET", "1", "B"]], cols=("SET", "ITEM", "QTY", "TYPE"),
             name="DOOR HARDWARE SCHEDULE")
    fams = popen.families([s])
    assert fams["DOOR HARDWARE SCHEDULE"]["tags"] == [] and fams["DOOR HARDWARE SCHEDULE"]["kind"] == "hardware"
    assert "it lists hardware, not doors" in _said(fams)
    assert ppt.door_rows([s]) == []


def test_numeric_marks_are_not_said_to_have_no_sizes():
    s = _sch([["101", "3'-0\"", HIGH, "A", "1"], ["102", "2'-8\"", HIGH, "A", "1"]])
    fams = popen.families([s])
    why = ppt.not_looked_reason(fams, set(), [])
    assert "states no door sizes" not in why and "101" in why
    unread = popen.families([_sch([["D1", "900", "2100", "A", "1"]])])
    assert "unit not stated" in ppt.not_looked_reason(unread, set(), [])
    bare = popen.families([_sch([["D1", "A"]], cols=("MARK", "TYPE"))])
    assert "states no door sizes" in ppt.not_looked_reason(bare, set(), [])


def test_a_picture_table_whose_other_table_lists_more_says_so():
    a = _sch([["D1", "3'-0\"", HIGH, "A", "1"]], tier="ocr_grid_cell")
    b = _sch([["D2", "3'-0\"", HIGH, "A", "1"]], tier="ocr_grid_cell", sheet="A-601")
    fams = popen.families([a, b])
    said = " | ".join(h["detail"] for h in health.picture_check([], fams))
    assert all(m in fams["DOOR SCHEDULE"]["tags"] or re.search(rf"\b{m}\b", said) for m in ("D1", "D2"))


@pytest.mark.parametrize("tail", [" (CONT.)", " - CONTINUED", " CONT'D", " (CONTINUATION)"])
def test_a_continued_heading_is_the_same_schedule(tail):
    a = _sch([["D1", "3'-0\"", HIGH, "A", "1"]])
    b = _sch([["D2", "2'-6\"", HIGH, "A", "1"]], name="DOOR SCHEDULE" + tail, sheet="A-601")
    fams = popen.families([a, b])
    assert list(fams) == ["DOOR SCHEDULE"] and fams["DOOR SCHEDULE"]["widths"] == {"D1": 36.0, "D2": 30.0}


def test_an_equipment_heading_names_no_other_tables_marks():
    from lib import plan_glyph_pass as gp
    rows = lambda *m: {"name": "FAN SCHEDULE", "columns": [{"header": "TAG", "role": "identifier"}],
                       "rows": [[x] for x in m], "sheet_number": "M-200", "tier": "schedule_cell"}
    fams = gp.families([rows("EF-1", "EF-2"), rows("SF-9")])
    assert fams and all("other_table_lists" not in f for f in fams.values())


NONE_SAID = "states no door sizes"
FIGURES = ["3'-0\"", "4'-8\" 1'-4\" 3'-4\"", "\"0-'8", "8'-0\"", "36\"", "APPLY SEALANT AT 3'-4\" HEAD"]


def _jumbled(seed):
    r = random.Random(seed)
    cell = lambda: r.choice(FIGURES + ["GAMCO D350", "HINGED", "INSWING", "", "U = 0.65"])
    if r.random() < 0.5:                                  # marks run across, headings over every other column
        cols = ("D1 NUMBER", "", "D2 NUMBER", "")
        rows = [[cell() + " " + r.choice(FIGURES), "", cell(), ""], ["TYPE", "INSWING", "TYPE", "INSWING"],
                [cell(), "", cell(), ""]]
    else:
        cols = ("MARK", "TYPE", r.choice(["", "DETAIL ZONE", "OPENING", "DOOR SIZE", "REMARKS"]))
        rows = [["D1", "SWING DOOR", r.choice(FIGURES)], ["D2", "SWING DOOR", cell()]]
    return _sch(rows, cols, "EXTERIOR DOOR SCHEDULE", "A-400.00")


@pytest.mark.parametrize("seed", range(80))
def test_a_table_with_a_cell_not_read_never_states_no_sizes(seed):
    s = _jumbled(seed)
    fams = popen.families([s])
    marks = [m for f in fams.values() for m in f.get("tags") or []]
    why = ppt.not_looked_reason(fams, {m for f in fams.values() for m in f.get("widths") or {}}, [])
    assert NONE_SAID not in why
    if not any(f.get("widths") or f.get("no_size") for f in fams.values()):
        want = "the exterior door table's sizes could not be read. See sheet A-400.00"
        assert why == want, (why, fams)
        if marks:
            assert want[1:] in _said(fams), (_said(fams), fams)


def test_a_table_read_in_full_with_no_size_column_states_none():
    s = _sch([["D1", "SWING DOOR", "1", "VERIFY IN FIELD"]], ("MARK", "TYPE", "QTY", "REMARKS"))
    fams = popen.families([s])
    assert NONE_SAID in ppt.not_looked_reason(fams, set(), []) and "could not be read" not in _said(fams)
