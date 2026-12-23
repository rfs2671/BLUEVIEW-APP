"""A schedule is proven only when it was read from the page's own text. One read from a picture of it (OCR or the vision
model), or at a tier nobody knows, gives marks to LOOK FOR: its QTY and sizes are shown as what the picture reads and
are never used, and nothing is said to be absent or complete. One helper decides it, for doors, windows, equipment."""
import pytest

from lib import plan_glyph_pass as gp
from lib import plan_openings as popen
from lib import plan_records as records
from lib import plan_set_health as health
from lib import plan_takeoff_export as export
from lib import plan_takeoff_plain as plain
from lib.plan_records import column_role

PICTURE = ["vision_read", "ocr_grid_cell", "ocr_freeform"]
SAYS = "list was read from a picture of the schedule. Check it against the drawing."
READS = "The picture of the schedule reads "


@pytest.mark.parametrize("tier,proven", [("schedule_cell", True), ("text_layer", True)] + [
    (t, False) for t in PICTURE + ["tag_legend", "registered_glyph", "something_new", "", None]])
def test_only_the_pages_own_text_proves_a_schedule(tier, proven):
    assert records.schedule_proven(tier) is proven


def _sched(name, marks, tier, qty="2", size="3'-0\" x 7'-0\""):
    cols = [{"header": h, "role": column_role(h)} for h in ("TAG", "SIZE", "QTY")]
    return {"name": name, "columns": cols, "rows": [[m, size, qty] for m in marks], "tier": tier,
            "sheet_number": "A-9"}


FAMILIES = [("DOOR SCHEDULE", ["D1", "D2"], popen.families), ("WINDOW SCHEDULE", ["W1", "W2"], popen.families),
            ("EXHAUST FAN SCHEDULE", ["EF-1", "EF-2"], gp.families)]


@pytest.mark.parametrize("name,marks,families", FAMILIES)
@pytest.mark.parametrize("tier", PICTURE)
def test_a_picture_schedule_gives_marks_to_look_for_and_no_figure(name, marks, families, tier):
    f = families([_sched(name, marks, tier)])[name]
    assert f["tags"] == marks and f["picture"]
    assert not f.get("qty") and not f.get("widths") and not f.get("sizes") and not f.get("no_size")
    assert f["reads"] == {m: "3'-0\" x 7'-0\", QTY 2" for m in marks}          # shown, never used
    f = families([_sched(name, marks, "schedule_cell")])[name]
    assert f["tags"] == marks and not f.get("picture") and not f.get("reads")


@pytest.mark.parametrize("name,marks,families", FAMILIES)
@pytest.mark.parametrize("good", ["schedule_cell", "text_layer"])
def test_the_proven_copy_wins_and_a_differing_picture_copy_is_said(name, marks, families, good):
    picture = _sched(name, marks + [marks[0][:-1] + "9"], "ocr_grid_cell", qty="7")
    proven = _sched(name, marks, good)
    for order in ([picture, proven], [proven, picture]):
        f = families(order)[name]
        assert f["tags"] == marks and not f.get("picture") and f["tier"] == good
        assert f["differs"][marks[0]][0] == "3'-0\" x 7'-0\", QTY 7"
        assert f["also_listed"] == [marks[0][:-1] + "9"]
    same = families([_sched(name, marks, "vision_read"), proven])[name]
    assert not same.get("differs") and not same.get("also_listed")


def test_a_family_read_partly_from_a_picture_marks_each_of_those_rows_only():
    rec = {"name": "DOOR SCHEDULE", "columns": [], "rows": [], "tier": "text_layer", "form": "panels_text",
           "marks": ["D1", "D2"], "picture_marks": ["D2"], "qty": {}, "sheet_number": "A-9",
           "units": {m: {"text": "3'-0\" x 7'-0\""} for m in ("D1", "D2")}}
    f = popen.families([rec])["DOOR SCHEDULE"]
    assert f["tags"] == ["D1", "D2"] and not f.get("picture") and f["picture_marks"] == ["D2"]
    assert list(f["units"]) == ["D1"]
    got = health.picture_check([], {"DOOR SCHEDULE": f})
    assert [(h["kind"], h["subject"], h["detail"]) for h in got] == [
        ("schedule_picture_reads", "D2", "D2 was read from a picture of the schedule. Check it against the drawing.")]


def test_the_figures_are_said_as_what_the_picture_reads():
    got = health.picture_check([], popen.families([_sched("DOOR SCHEDULE", ["D1"], "vision_read", size="12x12")]))
    assert ("schedule_picture_reads", "D1", READS + "12x12, QTY 2. Check it against the drawing.") in [
        (h["kind"], h["subject"], h["detail"]) for h in got]
    f = popen.families([_sched("DOOR SCHEDULE", ["D1"], "schedule_cell"),
                        _sched("DOOR SCHEDULE", ["D1", "D3"], "vision_read", size="12x12")])
    said = [h["detail"] for h in health.picture_check([], f)]
    assert READS + "12x12, QTY 2. The schedule's own text reads 3'-0\" x 7'-0\", QTY 2. Check it against the drawing." in said
    assert "The picture of the schedule also lists D3, which its own text does not. Check it against the drawing." in said
    hr = [dict(h, record_type="set_health") for h in health.picture_check([], f)]
    lines = [export.Line("Doors & windows", "DOOR SCHEDULE", export.S._type_name("D1"), "Floor", "2ND FLOOR PLAN", 2,
                         "ea", "", "A-1", "A-1", "", "")]
    ctx = export._Ctx([], None, {}, list(lines), [])
    export._size_notes(ctx, hr)
    (row,) = plain.plain(export.build([])._replace(lines=ctx.out, refused=[])).rows
    for said_ in said:
        assert said_ in ctx.out[0].check and said_ in row.caveat


def _fams(tier):
    return {**popen.families([_sched("DOOR SCHEDULE", ["D1", "D2"], tier)]),
            **gp.families([_sched("EXHAUST FAN SCHEDULE", ["EF-1"], tier)])}


def test_the_pass_says_it_and_states_no_absence():
    items = [{"kind": "schedule_tag_not_located", "subject": "D2", "family": "DOOR SCHEDULE", "track": "filed",
              "sheet": "A-9", "detail": "D2 (DOOR SCHEDULE): the schedule lists it; no filed plan prints its tag"},
             {"kind": "plan_tag_not_in_schedule", "subject": "D7", "sheet": "A-101", "track": "filed",
              "detail": "D7 is printed in a door/window tag on A-101 but no door or window schedule lists it"},
             {"kind": "schedule_qty_disagrees", "subject": "D1", "family": "DOOR SCHEDULE", "sheet": "A-9",
              "detail": "D1: the schedule's QTY says 2; the plans' tags count 3"}]
    got = health.picture_check(items, _fams("vision_read"))
    said = {(h["kind"], h["subject"]): h["detail"] for h in got}
    assert said[("schedule_read_from_picture", "DOOR SCHEDULE")] == "The door " + SAYS
    assert said[("schedule_read_from_picture", "EXHAUST FAN SCHEDULE")] == "The equipment " + SAYS
    for key in (("schedule_tag_not_located", "D2"), ("plan_tag_not_in_schedule", "D7")):
        assert "check" in said[key].lower() and "schedule lists" not in said[key] and "not in" not in said[key]
    assert ("schedule_qty_disagrees", "D1") not in said
    assert health.picture_check(items, _fams("schedule_cell")) == items          # a proven schedule: nothing changes


def test_every_line_says_so_and_an_unlisted_tag_is_only_to_check():
    hr = [dict(h, record_type="set_health") for h in health.picture_check([], _fams("ocr_grid_cell"))]
    lines = [export.Line("Doors & windows", "DOOR SCHEDULE", export.S._type_name("D1"), "Floor", "2ND FLOOR PLAN", 2,
                         "ea", "", "A-1", "A-1", "", "")]
    ctx = export._Ctx([], None, {}, list(lines), [])
    export._size_notes(ctx, hr)
    assert "The door " + SAYS in ctx.out[0].check
    (row,) = plain.plain(export.build([])._replace(lines=ctx.out, refused=[])).rows
    assert "The door " + SAYS in row.caveat
    assert export._unlisted_words("D7", "A-101", "door", hr).startswith("D7 is drawn")
    assert "check" in export._unlisted_words("D7", "A-101", "door", hr)
    assert "not in the" not in export._unlisted_words("D7", "A-101", "door", hr)
    assert "not in the door schedule" in export._unlisted_words("D7", "A-101", "door", [])
    assert "schedule, but" not in export._not_found_words("D2", "door", "floor 2", True)
    assert "is in the door schedule, but" in export._not_found_words("D2", "door", "floor 2", False)


def test_the_agent_is_told_it_once_and_cleanly():
    from lib import plan_search
    hr = [dict(h, record_type="set_health") for h in health.picture_check([], _fams("ocr_grid_cell"))]
    text = plan_search.render_set_health(hr)
    assert "- The door " + SAYS + "\n" in text + "\n" and ".." not in text


def test_a_contested_cell_is_not_printed_as_a_reading():
    f = gp.families([_sched("EXHAUST FAN SCHEDULE", ["EF-1"], "ocr_grid_cell", qty=records.CONTESTED_CELL)])
    assert f["EXHAUST FAN SCHEDULE"]["reads"] == {"EF-1": "3'-0\" x 7'-0\""}


def test_a_line_that_shows_the_pictures_qty_does_not_say_there_is_none():
    hr = [dict(h, record_type="set_health") for h in health.picture_check([], _fams("ocr_grid_cell"))]
    line = export.Line("Mechanical", "EXHAUST FAN SCHEDULE", "EF-1", "Floor", "2ND FLOOR PLAN", 2, "ea", "", "M-1", "M-1",
                       "", "")._replace(check="placed outside apartments; no schedule QTY")
    ctx = export._Ctx([], None, {}, [line], [])
    export._size_notes(ctx, hr)
    assert "no schedule QTY" not in ctx.out[0].check and ctx.out[0].check.startswith("placed outside apartments; ")
    assert READS in ctx.out[0].check
