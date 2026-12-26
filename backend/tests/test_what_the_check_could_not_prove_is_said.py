"""WHAT IS NOT PROVEN IS SAID: a sheet's floor, its line-up, the pipes of a group, a two-level plan's second sheet."""
from datetime import datetime, timezone

from lib import plan_clash as C
from lib import plan_clash_floors as F
from lib import plan_sleeves as SL
from lib import plan_structural_concrete as SC
from tests.test_a_concrete_frame_is_read_from_its_own_geometry import PPI, FakePage, _d, rect_path
from tests.test_clash_concrete_rules import A3, PAGES, REG, stack
from tests.test_plan_sleeves import sheet

I = PPI


def _speckle(x0, y0, x1, y1, step=7.0):
    out, y, r = [], y0 + step / 2, 0
    while y < y1:
        x = x0 + step / 2 + (r % 2) * step / 3
        while x < x1:
            out += [_d([("l", (x, y), (x + 1.6, y))], width=0.12), _d([("l", (x + 1.6, y), (x + 0.8, y + 1.6))], width=0.12)]
            x += step
        y += step
        r += 1
    return out


def _column(x, y):
    return [rect_path(x, y, x + 24 * I, y + 24 * I)] + _speckle(x, y, x + 24 * I, y + 24 * I)


BASE = _column(100, 100) + _column(300, 100)


def _run(drawings, risers):
    got = SC.read_concrete(FakePage(drawings))
    ppi = got["evidence"]["ppi"]
    ref = {"page_id": "s3", "sheet_number": "S-202"}
    rows = [{"record_type": "structure", "track": "t", "element": e["element"], "tag": None, "level": "FLOOR_3",
             "polygon_a": e["polygon"], "attrs": e["attrs"], "a_sheet": dict(A3), "s_sheet": ref,
             "registration": dict(REG, dx=0.0, dy=0.0)} for e in got["elements"]]
    res = C.check_gated(rows, risers, PAGES, scales={"a3": I, "a5": I})
    pay = C.route_payload(C.pass_rows(res, project_id="p", company_id=None, now=datetime.now(timezone.utc)))
    return got, res, pay

# the live title block: the floor over the word, and the file list holding only "SLEEVES"
BLOCK = [("5TH", 2322, 1387, 2365, 1412, "ltr"), ("FLOOR", 2372, 1387, 2450, 1412, "ltr"),
         ("SLEEVES", 2335, 1421, 2441, 1446, "ltr")]


def _sleeve_pass(held):
    def open_page(p):
        pg = sheet()
        pg.directed_word_boxes = BLOCK
        return pg
    pages = [{"page_id": "s4", "sheet_number": None, "sheet_title": "SLEEVES", "floor": held},
             {"page_id": "a5", "sheet_number": "A-105", "sheet_title": "FIFTH FLOOR PLAN"}]
    (row,) = SL.read_sleeve_sheets([("t", pages)], open_page)["sheets"]
    return row


def test_a_title_naming_no_floor_takes_the_floor_the_sheet_prints_when_it_agrees():
    assert SL.printed_floor_title(BLOCK) == "5TH FLOOR SLEEVES"
    row = _sleeve_pass("5th")
    assert row["floor"] == "5"                                     # past the title: refused later for this stub's plan scale
    assert "does not name exactly one floor" not in str(row.get("reason"))


def test_a_printed_floor_that_disagrees_with_the_file_list_is_refused_with_the_reason():
    for held in ("4th", None):
        row = _sleeve_pass(held)
        assert row["status"] == "refused" and "does not name exactly one floor" in row["reason"]
        assert "do not agree" in row["reason"]


def test_a_floor_whose_pipe_drawing_has_no_second_proof_is_never_called_checked():
    pipe = stack(100 + 12 * PPI, 100 + 12 * PPI, 3.0)
    pipe["registration"] = {k: v for k, v in pipe["registration"].items() if k not in ("wall_check", "independently_confirmed")}
    _got, _res, pay = _run(BASE, [pipe])
    (floor,) = [f for f in pay["floors"] if f["level"] == "FLOOR_3"]
    # (since every line-up is read a second time, a sheet whose position is not proven is not used at all: the older "compared, line-up
    # not independently confirmed" is the word only for a row that slips past that gate)
    assert floor["status"] == "not_checked" and "could not be lined up" in floor["text"]
    assert not pay["items"]
    assert not pay["floor_summary"][0]["line"].startswith("Checked")


def test_a_pipe_drawing_proven_by_a_second_reading_is_not_said_to_be_unproven():
    """The new line-up reads both drawings a second time: where that agrees, the list never says the opposite."""
    _got, _res, pay = _run(BASE, [stack(100 + 12 * PPI, 100 + 12 * PPI, 3.0)])
    (floor,) = [f for f in pay["floors"] if f["level"] == "FLOOR_3"]
    assert "not independently confirmed" not in floor["text"] + pay["floor_summary"][0]["line"]


def test_pipes_landing_in_their_sleeves_prove_both_line_ups():
    # the proof is plan_clash_match.line_up's, never the count of pipes that have some hole within a foot
    summary = lambda proven: [{"difference": "summary", "track": "t", "floor": "3", "counts": {"risers": 10, "matched": 9}, "line_up": {"proven": proven}}]
    assert F._lands_in_sleeves(summary(True), "t", "3")
    assert not F._lands_in_sleeves(summary(False), "t", "3") and not F._lands_in_sleeves(summary(True), "t", "4")
    assert not F._lands_in_sleeves([], "t", "3")


def test_one_circle_of_a_five_kind_tag_is_not_called_all_five():
    row = stack(100 + 12 * PPI, 100 + 12 * PPI, 3.0)
    row.update(system=None, pipe_systems=[], group_systems=["cold water", "sanitary", "vent", "hot water", "storm"])
    row.pop("tag_system", None)
    _got, _res, pay = _run(BASE, [row])
    (item,) = pay["items"]
    assert item["title"] == "A pipe drawn inside a concrete column"
    which = [d["value"] for d in item["detail"] if d["label"] == "Which pipes"]
    assert which and "does not say which of these this one is" in which[0]


def test_each_level_of_a_two_level_plan_takes_its_own_sheet_and_no_other():
    """The number no longer allows or forbids "one step on" (the printed title names the floor; a number only contradicts one): the plan of the
    roof and the bulkhead takes the sheet of each, and a sheet of another floor never."""
    from lib import plan_stacks as PS
    page = lambda n, t: {"page_id": n, "sheet_number": n, "sheet_title": t}
    arch = [page("A-103", "THIRD FLOOR PLAN"), page("A-104", "FOURTH FLOOR PLAN"), page("A-105", "ROOF AND BULKHEAD PLAN")]
    got = PS.pair_by_title_level([page("P-103", "THIRD FLOOR PLUMBING PLAN"), page("P-105", "ROOF PLUMBING PLAN"), page("P-106", "BULKHEAD PLUMBING PLAN"),
                                  page("P-107", "SEVENTH FLOOR PLUMBING PLAN")], arch)
    assert {p["sheet_number"]: a["sheet_number"] for p, a, _o in got["pairs"]} == {"P-103": "A-103", "P-105": "A-105", "P-106": "A-105"}
    assert [p["sheet_number"] for p, _w in got["refused"]] == ["P-107"]


def test_a_caption_that_is_only_floor_names_is_that_floors_drawing(monkeypatch):
    from types import SimpleNamespace as N

    from lib import plan_scale
    from lib import plan_sheet_kind as K

    def drawings(*titles):
        vps = [N(title=t, drawing_bbox=(0, 0, 2000, 1500)) for t in titles]
        monkeypatch.setattr(plan_scale, "read_sheet", lambda page: N(viewports=vps))
        return K.plan_drawings(None)

    assert drawings("5TH, 6TH, 7TH FLOOR") == [("FLOOR_5", "FLOOR_6", "FLOOR_7")]
    page = {"sheet_number": "A-105", "sheet_title": "PROPOSED 5TH, 6TH, 7TH FLOOR PLAN"}
    assert K.compound_refusal("FLOOR_6", page, lambda p: drawings("5TH, 6TH, 7TH FLOOR")) is None
    for other in ("5TH FLOOR CEILING", "5TH FLOOR DETAIL", "DOOR SCHEDULE", "WALL SECTION AT 5TH FLOOR", "NOTES"):
        assert drawings(other) == [], other
