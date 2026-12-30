"""A PLAN THAT IS ONE LARGE PICTURE with its door tags in it says so, before any other reason the doors were not counted.

Before: "this sheet has plans at two different scales" (a section beside the plan has its own) or "this drawing's lines did not let us
tell a door with no tag from other lines"; and a type whose tags are in the picture was simply on no plan."""
import os
import sys

import pytest

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")]

import test_a_door_with_a_number_for_a_mark_has_its_line as B  # noqa: E402
from door_sheet import Read, Sheet, schedule  # noqa: E402
from lib import plan_plan_tags as ppt, plan_takeoff_export as X, plan_takeoff_plain as PL  # noqa: E402

SCALES = "this sheet has plans at two different scales"
IN = "are part of a picture"


def _sheet(tmp_path, reads=("D30", "W3"), picture=True, two=True, tag=None):
    s = Sheet("")
    s.cell(300, 500).door(36, None, tag)
    if two:
        s.text(1200, 60, 'SCALE: 1/8" = 1\'-0"')
    page = s.read(tmp_path)
    page.is_picture = picture
    if reads is not None:
        page._tag_ocr_cache = [{"text": t, "x": 900.0 + 60 * k, "y": 400.0, "box": (890.0 + 60 * k, 395.0, 910.0 + 60 * k, 405.0),
                                "shape": "rect", "conf": 0.9, "reads": [], "why": None} for k, t in enumerate(reads)]
    return page


def _why(page, marks=("D30", "S34"), **more):
    got = ppt.page_read(page, [], {"door"}, list(marks), **more)[0]
    said = [it["detail"] for it in got if it["class"] == "untagged" and it["subject"] == "(all)"]
    return said[0] if said else ""


def test_the_picture_is_the_reason_not_the_two_scales(tmp_path):
    said = _why(_sheet(tmp_path))
    assert said == ("doors with no tag were not counted here: the door tags on this sheet are part of a picture, and the app could not read "
                    "them. Count this sheet's doors on the plan")
    assert PL.short_reason("Doors & windows", said) == said                                 # the plain page says it whole


def test_the_tags_that_were_read_are_not_said_to_be_unread(tmp_path):
    said = _why(_sheet(tmp_path), counted_tags=[{"tag": "D30", "label_at": (900.0, 400.0), "label_box": (890.0, 395.0, 910.0, 405.0)}])
    assert IN in said and "The tags the app could read are counted" in said and "could not read them" not in said and SCALES not in said


def test_with_no_door_mark_known_no_door_tag_is_said_to_be_there(tmp_path):
    said = _why(_sheet(tmp_path, reads=("W3",)), marks=())
    assert IN in said and "the app read no door tag in it" in said


def test_where_nobody_looked_in_the_picture_both_reasons_are_said_the_picture_first(tmp_path):
    said = _why(_sheet(tmp_path, reads=None))
    assert said.index("most of this sheet is a picture") < said.index(SCALES) and IN not in said


@pytest.mark.parametrize("page", [dict(picture=False), dict(picture=True, tag="D30")], ids=["drawn in lines", "a door tag that is text"])
def test_a_sheet_that_is_not_such_a_picture_keeps_its_reason(tmp_path, page):
    said = _why(_sheet(tmp_path, **page))
    assert SCALES in said and "picture" not in said


def test_a_type_with_no_tag_read_says_where_its_tags_are():
    from lib import plan_openings as O

    class Plan:
        def __init__(self, reads):
            self._tag_ocr_cache = [{"text": t} for t in reads]
    from lib import plan_picture_tags as P
    some, every = P.unread_mark([Plan(["D30"]), Plan([])], "S34"), P.unread_mark([Plan(["D30"])], "S34")
    assert "the tags on 1 of the 2 plans are part of a picture, and no S34 could be read there" in some
    assert P.unread_mark([Plan([]), Plan(["28"])], "S34") == "" and O.plan_picture_tags is P
    raw = "S34 (DOOR SCHEDULE): in the schedule, but not counted - " + every
    assert PL.short_reason("Doors & windows", raw) == ("In the door schedule, but no door tag for it could be read on any floor plan, so nothing "
                                                       "is counted for it. The tags on the plans are part of a picture.")


@pytest.mark.parametrize("sheets, end", [((), "."), (("A-102.00",), " (the tags on floor 2 are part of a picture)."),
                                         (("A-102.00", "A-103.00"), ", where the tags are part of a picture.")])
def test_a_mark_not_found_on_a_floor_says_when_that_plan_is_a_picture(monkeypatch, sheets, end):
    monkeypatch.setattr(B, "FLOOR", {"p1": ("A-101.00", "1ST FLOOR PLAN"), "p2": ("A-102.00", "2ND FLOOR PLAN"), "p3": ("A-103.00", "3RD FLOOR PLAN")})
    monkeypatch.setattr(B, "PAGES", ["p1", "p2", "p3"])
    recs = B.records([(p, "WINDOW SCHEDULE", "W1", 1) for p in B.PAGES] + [("p1", "WINDOW SCHEDULE", "W5", 2)])
    recs += [{"record_type": "set_health", "kind": ppt.KIND, "sheet": s, "subject": "(all)", "class": "untagged", "kind_of": "door", "count": 0,
              "counted": False, "mark": None, "levels": [], "detail": "doors with no tag were not counted here: the door tags on this sheet are "
              "part of a picture, and the app could not read them. Count this sheet's doors on the plan"} for s in sheets]
    t = X.build(recs)
    assert any("no W5 window tag was found on floors 2, 3" + end in ln.check for ln in t.lines if ln.tag == "W5"), [ln.check for ln in t.lines]
    assert all("  " not in r.what for r in PL.plain(t).rows)
