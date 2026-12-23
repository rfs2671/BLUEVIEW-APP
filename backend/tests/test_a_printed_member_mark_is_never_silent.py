"""A structural mark printed on the plan with no member of its own is an unread member (lib.plan_member_marks)."""
from __future__ import annotations

from lib import plan_member_marks as M

PPI = 1.125


def box(x, y, w=20, h=20):
    return {"element": "column", "polygon": [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]}


def mark(text, x, y):
    return {"text": text, "x": x, "y": y}


def test_a_leading_zero_and_a_missing_hyphen_are_the_same_mark():
    assert M.parse_mark("CB-08") == M.parse_mark("cb 8") == ("CB", "CB-8")
    assert M.parse_mark("S-203.00") is None and M.parse_mark("12") is None and M.parse_mark("NOTE") is None


def test_a_mark_with_no_member_is_named_when_its_family_is_shown_to_be_members():
    got = M.census([mark("CB-7", 110, 95), mark("CB-08", 600, 600), mark("PH-1", 900, 900)], [box(100, 100)], PPI)
    assert [f["mark"] for f in got["tied"]] == ["CB-7"] and [f["mark"] for f in got["untied"]] == ["CB-8"]
    assert got["printed"] == 2          # no member and no schedule has a PH: it is not a member family


def test_a_scheduled_family_counts_with_nothing_tied():
    got = M.census([mark("B-3", 600, 600)], [], PPI, scheduled=["B-1", "B-2"])
    assert [f["mark"] for f in got["untied"]] == ["B-3"]


def test_one_member_answers_one_mark():
    got = M.census([mark("C-1", 95, 100), mark("C-2", 135, 100)], [box(100, 100)], PPI)
    assert len(got["tied"]) == 1 and len(got["untied"]) == 1


def test_the_read_names_an_untied_mark_from_the_plan_s_own_text():
    from lib import plan_structural_concrete as SC
    els = [dict(box(100, 100), element="beam")]
    page = type("P", (), {"words": [("CB-7", 110, 95), ("CB-08", 600, 600)]})()
    assert SC._untied_marks(page, els, PPI) == [{"mark": "CB-8", "kind": "beam", "at": [600.0, 600.0]}]
    assert SC._untied_marks(type("Q", (), {"words": []})(), els, PPI) == []
