"""One floor, one architectural plan, whichever way the set is numbered. A second sheet that names the floor is either not the
floor's own plan (partition, partial, existing, power, amended, demolition) and is refused by name, or it claims the floor too
(a second floor plan, a construction plan) and both are named and asked about. A partition, existing or amended plan that is
the only plan of its floor stands for it, as main reads it (ruled 2026-12-23). Invented sheets."""
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "test")

from lib import plan_derive as D  # noqa: E402
from lib import plan_structural as T  # noqa: E402


def P(n, num, title, f="set.pdf"):
    return {"page_id": f"{f}{n}", "file_id": f, "file_name": f, "page_number": n, "sheet_number": num, "sheet_title": title}


def taken(r):
    """Every architectural sheet the pairing would read as a floor's plan."""
    return sorted([a["sheet_number"] for a, _m in r["pairs"]] + [a["sheet_number"] for a in r.get("arch_only", [])]
                  + [a["sheet_number"] for a in r.get("multi_level", [])])


NUMBERED = [P(1, "A-101.00", "1ST FLOOR PLAN"), P(2, "M-101.00", "1ST FLOOR HVAC PLAN")]
#: never the floor's plan, alone or not
NEVER = ["PARTIAL 1ST FLOOR PLAN", "1ST FLOOR POWER PLAN", "1ST FLOOR DEMOLITION PLAN"]
#: the floor's plan only when nothing plainer claims the floor
ALONE_ONLY = ["1ST FLOOR PARTITION PLAN", "EXISTING 1ST FLOOR PLAN", "1ST FLOOR AMENDED PLAN"]
OTHERS = NEVER + ALONE_ONLY


@pytest.mark.parametrize("title", OTHERS)
@pytest.mark.parametrize("numbered", [True, False])
def test_another_kind_of_sheet_is_not_a_second_floor_plan(title, numbered):
    pages = (NUMBERED if numbered else [P(1, "A1.1", "1ST FLOOR PLAN")]) + [P(3, "A-102.00" if numbered else "A1.2", title)]
    r = D.pair_plan_sheets(pages)
    assert taken(r) == ["A-101.00" if numbered else "A1.1"], (title, taken(r))


@pytest.mark.parametrize("title", ALONE_ONLY + ["1ST FLOOR CONSTRUCTION PLAN"])
def test_the_only_plan_of_its_floor_stands_for_it(title):
    r = D.pair_plan_sheets([P(1, "A-101.00", title), P(2, "M-101.00", "1ST FLOOR HVAC PLAN")])
    assert taken(r) == ["A-101.00"]


@pytest.mark.parametrize("numbers", [("A-101.00", "A-102.00"), ("A1.1", "A1.2")])
def test_a_construction_plan_beside_the_floor_plan_takes_neither(numbers):
    r = D.pair_plan_sheets([P(1, numbers[0], "1ST FLOOR PLAN"), P(2, numbers[1], "1ST FLOOR CONSTRUCTION PLAN"),
                            P(3, "M-101.00" if numbers[0].startswith("A-") else "M1.1", "1ST FLOOR HVAC PLAN")])
    assert taken(r) == []
    assert all(numbers[0] in w and numbers[1] in w for p, w, _r in r["refused"] if p["sheet_number"] in numbers)


@pytest.mark.parametrize("title", NEVER)
def test_alone_it_is_still_not_the_floor_plan_and_is_said(title):
    r = D.pair_plan_sheets([P(1, "A-101.00", title), P(2, "M-101.00", "1ST FLOOR HVAC PLAN")])
    assert taken(r) == []
    if "DEMOLITION" not in title:
        assert any(p["sheet_number"] == "A-101.00" for p, _w, _r in r["refused"]), r["refused"]


@pytest.mark.parametrize("numbers", [("A-100.00", "A-101.00"), ("A1.1", "A1.2")])
def test_two_that_claim_a_floor_are_both_named_and_neither_is_picked(numbers):
    r = D.pair_plan_sheets([P(1, numbers[0], "1ST FLOOR PLAN"), P(2, numbers[1], "1ST FLOOR PLAN"), P(3, "A-102.00", "2ND FLOOR PLAN"),
                            P(4, "M-100.00" if numbers[0].startswith("A-") else "M1.1", "1ST FLOOR HVAC PLAN")])
    assert taken(r) == ["A-102.00"]
    whys = [w for _p, w, _r in r["refused"]]
    assert sum(1 for w in whys if numbers[0] in w and numbers[1] in w) == 2, whys


def test_plain_titles_pair_as_before():
    pages = [P(1, "A-101.00", "PROPOSED 1ST FLOOR PLAN"), P(2, "M-101.00", "1ST FLOOR HVAC PLAN"),
             P(3, "A-105.00", "ROOF AND BULKHEAD PLAN"), P(4, "A-104.00", "TYPICAL 2ND - 4TH FLOOR PLAN"),
             P(5, "A-103.00", "MEZZANINE PLAN")]
    r = D.pair_plan_sheets(pages)
    assert taken(r) == ["A-101.00", "A-103.00", "A-104.00", "A-105.00"] and not r["refused"]


def test_the_structural_pairing_uses_the_same_claim():
    pages = [P(1, "A-101.00", "1ST FLOOR PARTITION PLAN"), P(2, "S-101.00", "1ST FLOOR FRAMING PLAN"),
             P(3, "A-111.00", "1ST FLOOR DEMOLITION PLAN")]
    for p, d in zip(pages, ("AR", "ST", "AR")):
        p["discipline"] = d
    assert [x["a"]["sheet_number"] for x in T.pair_by_level(pages)["pairs"]] == ["A-101.00"]      # alone, it stands for its floor
    assert T.pair_by_level(pages[1:])["pairs"] == []                                              # a demolition plan never does
    two = pages[:2] + [dict(P(4, "A-121.00", "1ST FLOOR DIMENSION PLAN"), discipline="AR")]
    # of two work plans the structure step takes the first in the clash check's order (construction, partition, dimension; ruled 2026-12-24)
    assert [x["a"]["sheet_number"] for x in T.pair_by_level(two)["pairs"]] == ["A-101.00"]
    same = pages[:2] + [dict(P(5, "A-131.00", "1ST FLOOR PARTITION PLAN"), discipline="AR")]
    assert T.pair_by_level(same)["pairs"] == []                                                   # and of two of one kind, neither is picked
