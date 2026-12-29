"""THE FILED SET PROVES NOTHING OF THE POST-CO SET. LEVEL 1 tied to the ground floor in one drawing set leaves the other's LEVEL 1 as printed: that set may count its
cellar. And where the two are read together, a "1ST FLOOR" of the one and a "LEVEL 1" of the other are neither made one nor reported as missing. Made-up sets."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parent.parent)]

from lib import plan_sheet_ledger as L, plan_sleeve_store as S, plan_stacks as ST, plan_structural as SR  # noqa: E402
from lib.plan_floors_by_the_set import numbered  # noqa: E402

DISC = {"A": "architectural", "P": "plumbing", "S": "structural", "M": "mechanical"}


def sheets(track, *rows):
    return [{"page_id": f"{track}-{n}", "_id": f"{track}-{n}", "file_id": f"f-{track}", "page_number": i, "sheet_number": n, "sheet_title": t, "discipline": DISC[n[0]]}
            for i, (n, t) in enumerate(rows, 1)]


def trades(name):
    return [(f"{d}-10{i}", f"{name(i)} {w}PLAN") for d, w in (("A", ""), ("P", "PLUMBING "), ("S", "FRAMING ")) for i in (1, 2, 3)]


LEVEL = lambda i: f"LEVEL {i}"                                                                # noqa: E731
FLOOR = lambda i: ("1ST", "2ND", "3RD")[i - 1] + " FLOOR"                                      # noqa: E731
TIED = [("A-100", "LEVEL 1 - GROUND FLOOR PLAN"), *trades(LEVEL)]
POST = [("A-101", "LEVEL 1 PLAN"), ("A-102", "LEVEL 2 PLAN"), ("A-103", "LEVEL 3 PLAN")]
titles = lambda ps: [p["sheet_title"] for p in ps]                                            # noqa: E731


def job(filed=TIED, post=POST):
    return numbered([("filed", sheets("filed", *filed)), ("post_co", sheets("post", *post))])


def test_the_filed_sets_proof_is_not_the_post_co_sets():
    got = dict(job())
    assert titles(got["filed"])[1:4] == ["1ST FLOOR PLAN", "2ND FLOOR PLAN", "3RD FLOOR PLAN"]
    assert titles(got["post_co"]) == [t for _n, t in POST]
    assert titles(numbered([("post_co", sheets("post", *POST))])[0][1]) == [t for _n, t in POST]


def test_nor_the_other_way_round():
    got = dict(job(filed=POST, post=TIED))
    assert titles(got["filed"]) == [t for _n, t in POST] and "1ST FLOOR PLAN" in titles(got["post_co"])


def test_a_set_that_does_not_agree_with_itself_stops_only_its_own_numbers():
    got = dict(job(post=[*POST, ("A-104", "LEVEL 1 - CELLAR PLAN")]))
    assert "2ND FLOOR PLAN" in titles(got["filed"]) and "LEVEL 2 PLAN" in titles(got["post_co"])


def test_a_mechanical_plan_of_the_filed_set_is_named_as_the_set_it_is_read_with():
    filed = sheets("filed", *TIED, ("M-102", "LEVEL 2 MECHANICAL PLAN"))
    got = dict(numbered([("filed", filed), ("post_co", sheets("post", *POST) + [filed[-1]])]))
    assert got["filed"][-1]["sheet_title"] == "2ND FLOOR MECHANICAL PLAN" and got["post_co"][-1]["sheet_title"] == "LEVEL 2 MECHANICAL PLAN"


def test_framing_and_plumbing_of_the_filed_set_are_laid_under_the_level_both_print():
    tr = job()
    post = {t: ps for t, ps, _s in SR.pages_per_track(tr)}["post_co"]
    assert titles(post)[3:] == ["LEVEL 1 FRAMING PLAN", "LEVEL 2 FRAMING PLAN", "LEVEL 3 FRAMING PLAN"]
    assert titles(ST.plumbing_per_track(tr)["post_co"]) == ["LEVEL 1 PLUMBING PLAN", "LEVEL 2 PLUMBING PLAN", "LEVEL 3 PLUMBING PLAN"]
    assert titles(ST.plumbing_per_track(tr)["filed"]) == ["1ST FLOOR PLUMBING PLAN", "2ND FLOOR PLUMBING PLAN", "3RD FLOOR PLUMBING PLAN"]


def pairs(tr, track):
    from lib import plan_sheet_kind as K
    own = ST.plumbing_per_track(tr)[track]
    return sorted((p["sheet_title"], a["sheet_title"]) for p, a, _o in ST.pair_by_title_level(own, [p for p in dict(tr)[track] if K.disciplines_of(p) == ["A"] or p["sheet_number"][0] == "A"])["pairs"])


def test_two_sets_that_print_no_common_name_are_not_paired():
    """The filed set prints 2ND FLOOR and never LEVEL 2: nothing says that the post-CO set's LEVEL 2 is that floor."""
    tr = job(filed=trades(FLOOR))
    assert titles(ST.plumbing_per_track(tr)["post_co"])[1] == "2ND FLOOR PLUMBING PLAN" and pairs(tr, "post_co") == []
    assert [p for p, _a in pairs(job(), "post_co")] == ["LEVEL 1 PLUMBING PLAN", "LEVEL 2 PLUMBING PLAN", "LEVEL 3 PLUMBING PLAN"]


@pytest.mark.parametrize("filed", [TIED, trades(FLOOR)])
def test_the_page_ledger_reports_no_floor_of_the_other_set_as_missing(filed):
    raw = [("filed", sheets("filed", *filed)), ("post_co", sheets("post", *POST))]
    _entries, gaps = L.read([p for _t, ps in raw for p in ps], numbered(raw))
    assert [g for g in gaps if g["track"] == "post_co"] == []
    assert not [f for g in gaps for f in g["floors"] if f.startswith("level")]


def test_a_sleeve_drawing_gets_its_own_sets_names():
    tr = job()
    rows = [{"record_type": "stack", "track": t, "plumbing_page_id": "filed-P-102", "sheet_title": n} for t, n in (("filed", "2ND FLOOR PLUMBING PLAN"), ("post_co", "LEVEL 2 PLUMBING PLAN"))]
    got = {t["track"]: t for t in S.job_of(tr, rows, [], None)["tracks"]}
    assert got["filed"]["titles"]["filed-P-102"] == "2ND FLOOR PLUMBING PLAN" and got["post_co"]["titles"]["filed-P-102"] == "LEVEL 2 PLUMBING PLAN"
    assert got["filed"]["floor_names"]["printed"]["2"] == ["level_2"] and got["post_co"]["floor_names"]["printed"] == {f"level_{i}": [f"level_{i}"] for i in (1, 2, 3)}


def test_a_typical_plan_is_counted_for_its_own_sets_floors():
    got = dict(job(filed=[*TIED, ("A-104", "LEVEL 4-6 PLAN")], post=[*POST, ("A-104", "LEVEL 4-6 PLAN")]))
    assert titles(got["filed"])[-1] == "FLOORS 4-6 PLAN" and titles(got["post_co"])[-1] == "LEVEL 4-6 PLAN"
