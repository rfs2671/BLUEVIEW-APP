"""The reasons the plain "Takeoff" page gives for what it left out (lib/plan_takeoff_plain.py,
lib/plan_takeoff_export.py) are TRUE and plain, and every number in them is a count of what it names.

Synthetic fixtures only (the repo is public). Each test was written to fail on the tree before the change."""
import sys
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from lib import plan_glyph_pass as GP  # noqa: E402
from lib import plan_schedule_marks as PSM  # noqa: E402
from lib import plan_takeoff_export as X  # noqa: E402
from lib import plan_takeoff_plain as PL  # noqa: E402
import test_a_stack_is_the_pipe_its_tag_points_at as ST  # noqa: E402

SHORT = ("{t} on {s} (filed set): not counted - the text layer prints it {m} more time(s) than a tag symbol was read "
         "for ({r} tag symbol(s) read, {p} printed outside tables; a tag under a dimension)")


def _floor_line(tag, sheet, level, r, p, scope="Floor"):
    reason = SHORT.format(t=tag, s=sheet, m=p - r, r=r, p=p)
    if scope == "Building":
        reason = f"{tag} was not counted on every floor ({reason}); a building total would be short"
    return X.Line("Doors & windows", "DOOR SCHEDULE", tag, scope, level if scope == "Floor" else "", None, "ea",
                  "the filed set", sheet, "", "", "", reason)


def _plain(refused, lines=()):
    return PL.plain(SimpleNamespace(lines=list(lines), refused=list(refused), trades=None, height=None))


def test_each_refused_floor_is_one_entry_naming_the_tag_and_the_floor():
    refused = [_floor_line("D36", "A-102.00", "PROPOSED 2ND FLOOR PLAN", 9, 14),
               _floor_line("D36", "A-102.00", "", 9, 14, scope="Building"),
               _floor_line("D36", "A-103.00", "PROPOSED 3RD FLOOR PLAN", 8, 14)]
    p = _plain(refused)
    entries = [n for n in p.not_checked if n.trade == "Doors and windows"]
    assert sum(n.count for n in entries) == 2, [(n.what, n.count) for n in entries]
    assert not any(n.what.startswith("this floor") for n in entries)
    assert all(n.what.startswith("D36 on the ") for n in entries)


def test_a_typical_floor_refusal_names_every_floor_it_stands_for():
    refused = [_floor_line("D36", "A-105.00", "PROPOSED 5TH, 6TH, 7TH FLOOR PLAN", 9, 14)]
    (n,) = _plain(refused).not_checked
    assert "each of the 5th, 6th and 7th floors (drawn once)" in n.what
    assert "14 tags" in n.what and "9 of them" in n.what


def test_an_unlisted_door_tag_is_a_refused_line_with_a_plain_reason():
    ctx = SimpleNamespace(refused=[], out=[])
    ob = SimpleNamespace(tracks={"filed": SimpleNamespace(families={"DOOR SCHEDULE": SimpleNamespace(tags=["S24", "S36"])})},
                         labels={"filed": "the filed set"})
    recs = [{"record_type": "set_health", "kind": "plan_tag_not_in_schedule", "sheet": s, "subject": "S18", "track": "filed"}
            for s in ("A-101.00", "A-102.00", "A-105.00")]
    recs.append({"record_type": "set_health", "kind": "plan_tag_not_in_schedule", "sheet": "M-301.00", "subject": "X9",
                 "track": "filed"})
    X._unscheduled_tag_lines(ctx, recs, ob)
    (ln,) = ctx.refused
    assert (ln.trade, ln.tag, ln.scope, ln.qty) == ("Doors & windows", "S18", "Building", None)
    (n,) = _plain(ctx.refused).not_checked
    assert n.what == "S18: drawn on the plans but not in the door schedule, so it is not counted"


def test_equipment_not_found_because_its_sheets_were_refused_says_so():
    why = ("sheets that could carry these symbols could not be read: M-300.00 (M-300.00 has no architectural partner A-300), "
           "M-301.00 (M-301.00 has no architectural partner A-301), M-302.00 (M-302.00 has no architectural partner A-302), M-303.00 (x), "
           "M-304.00 (x), M-305.00 (x)")
    assert PL.short_reason("Equipment", why) == \
        "the mechanical floor plans (M-300 to M-305) could not be read, so these were not counted"
    assert "no symbol" not in PL.short_reason("Equipment", why)


def test_a_family_with_no_located_symbols_blames_the_refused_sheets_not_the_drawing():
    book = SimpleNamespace(refused=[{"sheet_number": "M-300.00", "payload": {"reason": "M-300.00 has no architectural partner A-300"}}])
    fam = SimpleNamespace(why="no located symbols")
    old = X.S._blocking_refusals
    try:
        X.S._blocking_refusals = lambda b: b.refused
        assert X._own_why(book, fam) is None
        X.S._blocking_refusals = lambda b: []
        assert X._own_why(book, fam) == "no located symbols"
    finally:
        X.S._blocking_refusals = old


def test_title_block_tables_are_not_schedules():
    for name in ("ADDRESS", "DRAWN BY", "DRAWING NO", "DRAWING TITLE", "DOB JOB NO", "DOE JOB NO", "D.O.B. BSCAN",
                 "SCALE", "REV", "REVISION", "DESCRIPTION", "DRAWING LIST", "TABLE", "GENERAL ABBREVIATIONS"):
        assert PSM.is_title_block_table(name), name
    assert PSM.is_title_block_table("EQUIPMENT", ["DESCRIPTION", "DATE"])
    for name in ("FAN SCHEDULE", "DIFFUSER & REGISTER SCHEDULE", "PTAC: PACKAGED TERMINAL AIR CONDITIONER", "DOOR SCHEDULE"):
        assert not PSM.is_title_block_table(name), name
    assert not PSM.is_title_block_table("FAN SCHEDULE", ["MARK", "CFM"])


def test_the_pass_reads_no_family_from_a_title_block():
    sched = [{"name": "ADDRESS", "columns": [], "rows": [], "tier": "ocr_grid_cell", "sheet_number": "M-304.00"},
             {"name": "DRAWN BY", "columns": [{"header": "DRAWN BY"}, {"header": "DESIGN BY"}], "rows": [],
              "sheet_number": "M-304.00"},
             {"name": "FAN SCHEDULE", "columns": [], "rows": [], "tier": "ocr_grid_cell", "sheet_number": "M-300.00"}]
    assert list(GP.families(sched)) == ["FAN SCHEDULE"]


def test_a_title_block_never_becomes_an_equipment_line():
    ctx = SimpleNamespace(refused=[])
    recs = [{"record_type": "set_health", "kind": "family_not_reconciled", "subject": s, "sheet": "M-304.00", "detail": "d"}
            for s in ("ADDRESS", "REV", "FAN SCHEDULE")]
    X._unreconciled_lines(ctx, recs)
    assert [ln.item for ln in ctx.refused] == ["FAN SCHEDULE"]


def test_walls_without_wall_layers_say_why_and_count_sheets():
    from lib import plan_takeoff_trades as TT
    r = [TT.Line if False else None]
    assert PL.short_reason("Walls", "no wall layer on this sheet") == \
        "these drawings have no wall layers, so walls are not measured"
    assert PL.left_out_words("Walls", 6, ("sheet", "sheets")) == "6 sheets"


def test_stack_tags_that_could_not_be_followed_say_the_tags_were_found():
    got = PL.short_reason("Plumbing stacks", "not located: the leader line runs into too many other lines to follow (x)")
    assert got == "pipe riser tags were found but the line to the pipe could not be followed, so no riser is placed"
    assert "could not be found" not in got


def test_the_by_floor_header_says_count_sure():
    p = _plain([_floor_line("D36", "A-102.00", "PROPOSED 2ND FLOOR PLAN", 9, 14)],
               [X.Line("Doors & windows", "DOOR SCHEDULE", "F2", "Floor", "PROPOSED 2ND FLOOR PLAN", 3, "ea",
                       "the filed set", "A-102.00", "", "", "s", "")])
    html = PL.html(p, project_name="t", generated="2026-12-17")
    assert "How we know" in html and "Each one checked?" not in html
    assert "counted above." in html


def test_one_circle_drawn_twice_is_one_stack_tag():
    PS = ST._ps("locate", "split_circle_tags")
    once = ST._tag(400.0, 400.0)
    page = ST._Page(once + ST._tag(400.0, 400.0)[:1] + once[1:])    # the circle path again, same place and size
    got = PS.locate(page, tags_only=True)
    assert len(got["tags"]) == 1, len(got["tags"])


def test_two_different_circles_are_two_tags():
    PS = ST._ps("locate")
    page = ST._Page(ST._tag(400.0, 400.0) + ST._tag(400.0, 460.0))
    assert len(PS.locate(page, tags_only=True)["tags"]) == 2


def test_stack_rows_an_old_pass_stored_twice_are_one_line():
    from lib import plan_takeoff_trades as TT
    row = {"record_type": "stack", "track": "filed", "plumbing_page_id": "p1", "plumbing_sheet": "P-305.00",
           "tag_at": [350.33, 247.91], "status": "no_leader", "reason": "the leader line runs into too many other lines",
           "tag_letter": "P", "tag_number": None, "arch_sheet": None}
    res = TT.stack_lines([dict(row, _id=1), dict(row, _id=2), dict(row, tag_at=[350.33, 401.33], _id=3)], {})
    assert len(res.refused) == 2, len(res.refused)


def test_an_equipment_count_that_disagrees_with_its_schedule_says_both_numbers():
    assert PL.short_reason(
        "Equipment", "118 located against the schedule's QTY 134: they disagree, so neither is stated") == \
        "we found 118 on the plans but the schedule says 134, so no number is given"
    assert PL.short_reason("Equipment", "nothing located; the schedule prints QTY SEE PLAN") == \
        "the schedule only says the quantity is on the plans, and none was found there, so no number is given"


def test_equipment_on_a_sheet_that_shows_several_floors_says_so_not_that_it_could_not_be_read():
    raw = ("sheets that could carry these symbols could not be read: "
           "M-300.00 (names 3 floors (1, 2, 3) and is not counted for each with proof), "
           "M-301.00 (names 2 floors (4, penthouse) and is not counted for each with proof)")
    out = PL.short_reason("Equipment", raw)
    assert out == ("the mechanical plans (M-300 and M-301) each show several floors on one sheet, and the floors "
                   "cannot be told apart with proof, so these were not counted")
    assert "could not be read" not in out


def test_the_refusal_text_of_a_several_floor_sheet_reaches_the_plain_reason():
    rows = [{"sheet_number": "M-300.00", "payload": {"refusal": "M-300.00 (MECHANICAL 1ST TO 3RD FLOOR PLAN) names 3 floors "
             "(1, 2, 3) and is not counted for each with proof: the sheet names 3 levels but 2 titled drawing(s) were found"}}]
    assert X._refusal_text(rows) == "M-300.00 (names 3 floors (1, 2, 3) and is not counted for each with proof)"


def _equip(tag, reason, item="FAN SCHEDULE"):
    return X.Line("Equipment", item, tag, "Building", "", None, "ea", "the filed set", "", "", "", "", reason)


def test_every_left_out_equipment_line_names_the_equipment_by_its_printed_mark():
    refused = [_equip("PTAC-7", "118 located against the schedule's QTY 134: they disagree, so neither is stated"),
               _equip("ERV-1", "no located symbols"), _equip("ERV-2", "no located symbols"),
               _equip("GX-1", "nothing located; the schedule prints QTY SEE PLAN"),
               _equip("(all)", "the schedule has no identifier column: its items cannot be counted",
                      item="MAKE-UP AIR UNIT SCHEDULE BASIS OF DESIGN: ACME")]
    got = {n.what: n.count for n in _plain(refused).not_checked if n.trade == "Equipment"}
    assert got == {
        "PTAC-7: we found 118 on the plans but the schedule says 134, so no number is given": 1,
        "ERV-1, ERV-2: no symbol was found on the drawing": 2,
        "GX-1: the schedule only says the quantity is on the plans, and none was found there, so no number is given": 1,
        "MAKE-UP AIR UNIT SCHEDULE: the app could not read item numbers in the schedule, so its items cannot be counted": 1}


def _count_line(tag, check, minimum=True, qty=1):
    return X.Line("Equipment", "FAN SCHEDULE", tag, "Building", "", qty, "ea", "the filed set", "M-305.00", "",
                  check, "", "", minimum)


def _row(lines, tag):
    p = PL.plain(SimpleNamespace(lines=list(lines), refused=[], trades=None, height=None))
    (r,) = [r for r in p.rows if tag in r.what]
    return r


def test_an_at_least_row_says_tags_could_not_be_read_only_when_a_tag_could_not_be_read():
    ocr = _row([_count_line("CD-1", "count confirmed from tag symbols; " + X.MINIMUM_CHECK)], "CD-1")
    assert ocr.checked_text == "Not finished. At least this many - some tags on the drawing could not be read"
    for chk, said in ((X.MECH_MINIMUM_CHECK, "the schedule gives no number to check this count against"),
                      (X.MECH_MINIMUM_SEE_PLAN, "the schedule only says to see the plans, so it gives no number to "
                                                "check this count against"),
                      (X.MECH_MINIMUM_UNREADABLE, "the schedule prints no readable number for it, so this count "
                                                  "cannot be checked")):
        r = _row([_count_line("KX-1", "no schedule QTY; count confirmed from tag symbols; " + chk)], "KX-1")
        assert r.checked_text == "Not finished. At least this many - " + said, r.checked_text
        assert "tags on the drawing could not be read" not in r.checked_text


def test_the_reason_a_mechanical_count_is_a_minimum_follows_what_its_schedule_prints():
    fam = lambda q: SimpleNamespace(qty=q)  # noqa: E731
    assert X._mech_minimum_check(fam({}), "KX-1") == X.MECH_MINIMUM_CHECK
    assert X._mech_minimum_check(fam({"GX-1": "SEE PLAN"}), "GX-1") == X.MECH_MINIMUM_SEE_PLAN
    assert X._mech_minimum_check(fam({"GX-2": "?"}), "GX-2") == X.MECH_MINIMUM_UNREADABLE
