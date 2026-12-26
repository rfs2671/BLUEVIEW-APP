"""Two readings of a sheet's title are compared by what they mean: building, part, kind of plan, floor. Invented titles."""
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "test")

from lib import plan_title_block as tb  # noqa: E402


@pytest.mark.parametrize("a,b", [
    ("2ND FLOOR DEMOLITION PLAN", "2ND FLOOR PLAN"), ("2ND FLOOR REFLECTED CEILING PLAN", "2ND FLOOR PLAN"),
    ("1ST FLOOR EGRESS PLAN", "1ST FLOOR PLAN"), ("BUILDING A 2ND FLOOR PLAN", "BUILDING B 2ND FLOOR PLAN"),
    ("2ND FLOOR PARTIAL PLAN - EAST", "2ND FLOOR PARTIAL PLAN - WEST"), ("ROOF PLAN", "BULKHEAD ROOF PLAN"),
    ("2ND FLOOR PLAN", "2ND-4TH FLOOR PLAN"), ("CELLAR PLAN", "FLOOR PLAN"),
])
def test_another_building_part_kind_or_floor_is_a_conflict(a, b):
    for got in (tb.settle({"title_block": a, "drawing_list": b}), tb.settle({"title_block": b, "drawing_list": a})):
        assert (got["status"], got["title"]) == (tb.CONFLICT, None)


@pytest.mark.parametrize("caption", ["KEY PLAN", "ENLARGED 2ND FLOOR PLAN", "SEE A-101 FOR 2ND FLOOR PLAN"])
def test_a_key_plan_an_enlarged_piece_or_a_reference_is_never_the_title(caption):
    assert tb.settle({"caption": [caption]})["status"] == tb.MISSING
    assert tb.settle({"title_block": "2ND FLOOR PLAN", "caption": [caption]})["status"] == tb.SINGLE


@pytest.mark.parametrize("sources", [
    {"title_block": "FLOOR PLAN", "caption": ["3RD FLOOR PLAN"]}, {"title_block": "FLOOR PLANS", "drawing_list": "3RD FLOOR PLAN"},
    {"title_block": "3RD FLOOR PLAN", "drawing_list": "FLOOR PLANS"},
])
def test_a_name_with_no_floor_confirms_no_floor(sources):
    assert tb.settle(sources)["status"] == tb.SINGLE


def test_the_same_floor_twice_is_settled():
    got = tb.settle({"title_block": "SECOND FLOOR PLAN", "drawing_list": "2ND FLOOR PLAN"})
    assert (got["status"], got["title"]) == (tb.SETTLED, "SECOND FLOOR PLAN")


def test_a_title_block_field_is_no_drawing_list_row():
    def line(t, x, y):
        return (t, x, y, x + 6 * len(t), y + 10, "ltr")
    rows = []
    for k, t in enumerate(["DRAWN: ED", "CHK BY: AB", "DATE: 1/2/26", "SCALE: AS NOTED", "JOB NO: 12", "DWG #:"]):
        rows += [line(f"A-10{k}", 100, 100 + 30 * k), line(t, 200, 100 + 30 * k)]
    assert tb.drawing_list({"w": 2592.0, "h": 1728.0, "lines": tb.lines_from_words(rows)}) == {}


@pytest.mark.parametrize("title,caps", [("ROOF FRAMING PLAN", ["ROOF FRAMING PLAN", "BULKHEAD ROOF FRAMING PLAN"]),
                                        ("ROOF AND BULKEAD PLAN", ["BULKHEAD PLAN", "ROOF PLAN"])])
def test_another_drawing_on_the_sheet_does_not_contradict_its_title(title, caps):
    assert tb.settle({"title_block": title, "caption": caps})["title"] == title
