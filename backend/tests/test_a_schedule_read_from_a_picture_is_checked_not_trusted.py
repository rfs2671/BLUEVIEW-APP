"""A schedule on a scanned page that the vision model or OCR read gives marks to LOOK FOR, and nothing else: its QTY,
its sizes and its completeness are never stated. One helper decides it, for doors, windows and equipment."""
import asyncio

import pytest

from lib import plan_glyph_pass as gp
from lib import plan_openings as popen
from lib import plan_records as records
from lib import plan_set_health as health
from lib import plan_takeoff_export as export
from lib import plan_takeoff_plain as plain
from lib.plan_records import column_role

PICTURE = ["vision_read", "ocr_grid_cell", "ocr_freeform"]
SCANNED = ["none", "sparse", "ocr"]
SAYS = "list was read from a picture of the schedule. Check it against the drawing."


@pytest.mark.parametrize("source,tier,proven", [(s, t, False) for s in SCANNED for t in PICTURE] + [
    ("vector", t, True) for t in PICTURE + ["schedule_cell"]] + [(None, "vision_read", True)] + [
    (s, t, True) for s in SCANNED for t in ("schedule_cell", "text_layer")])
def test_one_helper_says_whether_a_schedule_is_proven(source, tier, proven):
    assert records.schedule_proven(source, tier) is proven


def _sched(name, marks, tier, source=None, qty="2"):
    cols = [{"header": h, "role": column_role(h)} for h in ("TAG NO", "SIZE", "QTY")]
    out = {"name": name, "columns": cols, "rows": [[m, "3'-0\" x 7'-0\"", qty] for m in marks], "tier": tier,
           "sheet_number": "A-9"}
    if source:
        out["text_source"] = source
    return out


FAMILIES = [("DOOR SCHEDULE", ["D-1", "D-2"], popen.families), ("WINDOW SCHEDULE", ["W-1", "W-2"], popen.families),
            ("EXHAUST FAN SCHEDULE", ["EF-1", "EF-2"], gp.families)]


@pytest.mark.parametrize("name,marks,families", FAMILIES)
def test_a_picture_schedule_gives_marks_to_look_for_and_no_figure(name, marks, families):
    f = families([_sched(name, marks, "vision_read", "none")])[name]
    assert f["tags"] == marks and f["picture"]
    assert not f.get("qty") and not f.get("widths") and not f.get("sizes") and not f.get("no_size")
    f = families([_sched(name, marks, "schedule_cell")])[name]
    assert f["tags"] == marks and not f.get("picture")


@pytest.mark.parametrize("name,marks,families", FAMILIES)
@pytest.mark.parametrize("good", ["schedule_cell", "text_layer", "vision_read"])
def test_the_vector_copy_wins_over_the_picture_copy(name, marks, families, good):
    scanned = _sched(name, marks + ["X-9"], "ocr_grid_cell", "sparse", qty="7")
    vector = _sched(name, marks, good, "vector")
    for order in ([scanned, vector], [vector, scanned]):
        f = families(order)[name]
        assert f["tags"] == marks and not f.get("picture") and f["tier"] == good


def _fams(source):
    tier = "vision_read" if source else "schedule_cell"
    return {**popen.families([_sched("DOOR SCHEDULE", ["D-1", "D-2"], tier, source)]),
            **gp.families([_sched("EXHAUST FAN SCHEDULE", ["EF-1"], tier, source)])}


def test_the_pass_says_it_and_states_no_absence():
    items = [{"kind": "schedule_tag_not_located", "subject": "D-2", "family": "DOOR SCHEDULE", "track": "filed",
              "sheet": "A-9", "detail": "D-2 (DOOR SCHEDULE): the schedule lists it; no filed plan prints its tag"},
             {"kind": "plan_tag_not_in_schedule", "subject": "D-7", "sheet": "A-101", "track": "filed",
              "detail": "D-7 is printed in a door/window tag on A-101 but no door or window schedule lists it"},
             {"kind": "schedule_qty_disagrees", "subject": "D-1", "family": "DOOR SCHEDULE", "sheet": "A-9",
              "detail": "D-1: the schedule's QTY says 2; the plans' tags count 3"}]
    got = health.picture_check(items, _fams("none"))
    said = {(h["kind"], h["subject"]): h["detail"] for h in got}
    assert said[("schedule_read_from_picture", "DOOR SCHEDULE")] == "The door " + SAYS
    assert said[("schedule_read_from_picture", "EXHAUST FAN SCHEDULE")] == "The equipment " + SAYS
    for key in (("schedule_tag_not_located", "D-2"), ("plan_tag_not_in_schedule", "D-7")):
        assert "check" in said[key].lower() and "schedule lists" not in said[key] and "not in" not in said[key]
    assert ("schedule_qty_disagrees", "D-1") not in said
    assert health.picture_check(items, _fams(None)) == items          # a proven schedule: nothing changes


def test_every_line_says_so_and_an_unlisted_tag_is_only_to_check():
    hr = [dict(h, record_type="set_health") for h in health.picture_check([], _fams("ocr"))]
    lines = [export.Line("Doors & windows", "DOOR SCHEDULE", export.S._type_name("D-1"), "Floor", "2ND FLOOR PLAN", 2,
                         "ea", "", "A-1", "A-1", "", "")]
    ctx = export._Ctx([], None, {}, list(lines), [])
    export._size_notes(ctx, hr)
    assert "The door " + SAYS in ctx.out[0].check
    (row,) = plain.plain(export.build([])._replace(lines=ctx.out, refused=[])).rows
    assert "The door " + SAYS in row.caveat
    assert export._unlisted_words("D-7", "A-101", "door", hr).startswith("D-7 is drawn")
    assert "check" in export._unlisted_words("D-7", "A-101", "door", hr)
    assert "not in the" not in export._unlisted_words("D-7", "A-101", "door", hr)
    assert "not in the door schedule" in export._unlisted_words("D-7", "A-101", "door", [])
    assert "schedule, but" not in export._not_found_words("D-2", "door", "floor 2", True)
    assert "is in the door schedule, but" in export._not_found_words("D-2", "door", "floor 2", False)


class _Cursor:
    def __init__(self, rows):
        self.rows = rows

    async def to_list(self, _n):
        return list(self.rows)


class _Db:
    def __init__(self, records_, pages):
        self.records, self.pages, self.document_page_index = records_, pages, self

    def __getitem__(self, _name):
        return _Coll(self.records)

    def find(self, query, *_a, **_k):
        return _Cursor([p for p in self.pages if p["text_source"] in query["text_source"]["$in"]])


class _Coll:
    def __init__(self, rows):
        self.rows = rows

    def find(self, *_a, **_k):
        return _Cursor(self.rows)


def test_the_stored_schedules_carry_how_their_page_was_read(monkeypatch):
    import server
    rec = [{"page_id": pid, "tier": "vision_read", "sheet_number": "A-9",
            "payload": {"name": "DOOR SCHEDULE", "columns": [], "rows": []}} for pid in ("p1", "p2")]
    monkeypatch.setattr(server, "db", _Db(rec, [{"_id": "p1", "text_source": "sparse"},
                                               {"_id": "p2", "text_source": "vector"}]))
    got = asyncio.run(server._opening_schedules("x", ["p1", "p2"]))
    assert [s.get("text_source") for s in got] == ["sparse", None]


def test_the_agent_is_told_it_once_and_cleanly():
    from lib import plan_search
    hr = [dict(h, record_type="set_health") for h in health.picture_check([], _fams("ocr"))]
    text = plan_search.render_set_health(hr)
    assert "- The door " + SAYS + "\n" in text + "\n" and ".." not in text
