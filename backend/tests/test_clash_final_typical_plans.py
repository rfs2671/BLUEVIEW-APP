"""An architect's plan titled for several floors is the plan of each floor it names: a sheet of one of them is paired with it, whatever numbers the sets use."""
import itertools

import pytest

from lib import plan_clash as C, plan_clash_concrete as CC, plan_clash_pages as CP, plan_sheet_kind as K, plan_stacks as PS, plan_structural as T


def nth(n):
    return f"{n}{'TH' if 10 <= n % 100 <= 20 else {1: 'ST', 2: 'ND', 3: 'RD'}.get(n % 10, 'TH')}"


def pg(num, title, disc=None):
    return {"sheet_number": num, "sheet_title": title, "page_id": num, "discipline": disc or {"P": "PL", "A": "AR", "S": "ST"}[num[0]], "drawing_track": "filed"}


def arch(groups, first=1, keep=False, word="PROPOSED {} FLOOR PLAN"):
    """one plan per group of floors; `keep`: a number is left for every floor of a plan drawn once"""
    out, at = [], first
    for g in groups:
        out.append(pg(f"A-1{at:02d}", word.format(nth(g[0]) if len(g) == 1 else f"{nth(g[0])}-{nth(g[-1])}")))
        at += len(g) if keep else 1
    return out


GROUPS = [[[1], [2], [3], [4, 5, 6], [7], [8], [9, 10]], [[1], [2, 3, 4, 5, 6, 7]], [[1], [2, 3], [4, 5], [6, 7]], [[1], [2], [3, 4, 5, 6, 7, 8, 9], [10]]]


@pytest.mark.parametrize("groups, keep, first", itertools.product(GROUPS, [False, True], [1, 2]))
@pytest.mark.parametrize("disc", ["P", "S"])
def test_every_floor_is_paired_with_the_plan_that_names_it(groups, keep, first, disc):
    a = arch(groups, first, keep)
    floors = [f for g in groups for f in g]
    o = [pg(f"{disc}-1{f:02d}", f"{nth(f)} FLOOR {'SANITARY' if disc == 'P' else 'FRAMING'} PLAN") for f in floors]
    want = {x["sheet_number"]: next(p["sheet_number"] for p, g in zip(a, groups) if f in g) for x, f in zip(o, floors)}
    if disc == "P":
        got = PS.pair_by_title_level(o, a)
        pairs = {p["sheet_number"]: q["sheet_number"] for p, q, _o in got["pairs"]}
    else:
        got = T.pair_by_level(o + a)
        pairs = {p["s"]["sheet_number"]: p["a"]["sheet_number"] for p in got["pairs"]}
    assert pairs == want, got["refused"]


@pytest.mark.parametrize("disc", ["P", "S"])
def test_the_plan_of_that_floor_alone_comes_first(disc):
    a = [pg("A-101", "1ST FLOOR PLAN"), pg("A-102", "2ND FLOOR PLAN"), pg("A-103", "3RD FLOOR PLAN"), pg("A-104", "2ND-6TH FLOOR PLAN")]
    o = [pg(f"{disc}-10{f}", f"{nth(f)} FLOOR PLAN") for f in (1, 2, 3)]
    pairs = PS.pair_by_title_level(o, a)["pairs"] if disc == "P" else [(p["s"], p["a"]) for p in T.pair_by_level(o + a)["pairs"]]
    assert [p[1]["sheet_number"] for p in pairs] == ["A-101", "A-102", "A-103"]


@pytest.mark.parametrize("disc", ["P", "S"])
def test_two_plans_that_name_the_floor_are_a_refusal_that_names_both(disc):
    a = [pg("A-101", "1ST FLOOR PLAN"), pg("A-102", "2ND-4TH FLOOR PLAN"), pg("A-103", "3RD-5TH FLOOR PLAN")]
    o = [pg(f"{disc}-10{f}", f"{nth(f)} FLOOR PLAN") for f in (1, 2, 3)]
    got = PS.pair_by_title_level(o, a)["refused"] if disc == "P" else [(r["page"], r["reason"]) for r in T.pair_by_level(o + a)["refused"]]
    why = next(w for p, w in got if p["sheet_number"].endswith("3"))
    assert "A-102" in why and "A-103" in why and "no architect" not in why


@pytest.mark.parametrize("disc", ["P", "S"])
def test_a_wrong_title_is_still_caught_by_its_number(disc):
    a = arch([[1], [2], [3], [4, 5, 6], [7], [8]])
    o = [pg(f"{disc}-1{f:02d}", f"{nth(f)} FLOOR PLAN") for f in (1, 2, 3, 4, 5, 7)] + [pg(f"{disc}-106", "8TH FLOOR PLAN")]
    got = PS.pair_by_title_level(o, a) if disc == "P" else T.pair_by_level(o + a)
    names = [(p[0] if disc == "P" else p["s"])["sheet_number"] for p in got["pairs"]]
    # The sheet beside it (floor 7) is held back too: the numbers 106 and 107 cross, and the drawings do not say which of the two titles is
    # the wrong one. Stricter than before the sheets were lined up by their titles, when the count of the other six numbers decided it.
    assert f"{disc}-106" not in names and f"{disc}-107" not in names and len(names) == 5
    why = str(got["refused"][0][1] if disc == "P" else got["refused"][0]["reason"])
    assert "do not agree" in CP.plain_reason(why)


@pytest.mark.parametrize("why", ["P-104: series P-1xx has no majority offset ({-1: 3, 1: 2}); not paired", "the pair is not shown to be one floor: the track's P/A pairs state no one series offset",
                                 "P-107 pairs with A-006 at +1 in the series; the track's offset is -1", "the set states no series offset: 2 sheet(s) at +0"])
def test_a_number_that_does_not_fit_is_not_called_a_line_up(why):
    assert CP.plain_reason(why) == "its sheet number and its title do not agree on which architect's plan it belongs to"


REG = {"usable": True, "margin": 3.0, "anchor_fraction": 0.5, "corners_arch": 400, "corners_other": 400, "best_peak_anchors": 200, "second_peak_anchors": 60, "anchors": 200,
       "wall_check": {"ok": True, "fraction": 0.9}, "max_in": 0.5}


@pytest.mark.parametrize("groups", GROUPS)
def test_the_two_gates_keep_a_floor_paired_with_a_typical_plan(groups, monkeypatch):
    monkeypatch.setattr(C, "_floors_problem", lambda r: None)
    monkeypatch.setattr(C, "_wall_problem", lambda r: None)
    a = arch(groups)
    floors = [f for g in groups for f in g]
    s = [pg(f"S-1{i:02d}", p["sheet_title"].replace("PROPOSED ", "")) for i, p in enumerate(a, 1)]
    p = [pg(f"P-1{f:02d}", f"{nth(f)} FLOOR SANITARY PLAN") for f in floors]
    on = {f: q for q, g in zip(a, groups) for f in g}
    structure = [{"track": "filed", "element": "shear_wall", "level": f"FLOOR_{g[0]}", "s_sheet": x, "a_sheet": q, "registration": REG, "attrs": {}} for x, q, g in zip(s, a, groups)]
    plumbing = [{"track": "filed", "record_type": "stack", "footprint_arch": [[0, 0]], "plumbing_page_id": x["page_id"], "plumbing_sheet": x["sheet_number"],
                 "level": f"FLOOR_{f}", "a_sheet": on[f], "registration": REG} for x, f in zip(p, floors)]
    g1 = C.pair_gate([r for r, g in zip(structure, groups)], plumbing, s + p + a)
    g2 = CC.gate(structure, plumbing, [], s + p + a)
    for g in (g1, g2):
        assert not g["refused"] and len(g["plumbing"]) == len(floors) and len(g["structure"]) == len(groups)


@pytest.mark.parametrize("title", ["1ST PROPOSED FLOOR PLAN", "FIRST NEW FLOOR PLAN", "1ST PROPOSED FLOOR SANITARY PLAN"])
def test_the_floor_to_be_built_is_the_floor(title):
    assert K.floors_of(title) == ("FLOOR_1",)


@pytest.mark.parametrize("title", ["1ST DEMOLITION FLOOR PLAN", "2 PROPOSED FLOOR PLAN"])
def test_another_drawing_of_the_floor_is_not(title):
    assert K.floors_of(title) == ()


@pytest.mark.parametrize("title", ["1ST EXISTING FLOOR PLAN", "EXISTING 1ST FLOOR PLAN"])
@pytest.mark.parametrize("disc", ["P", "S"])
def test_the_floor_as_it_stands_today_is_never_taken_beside_the_floors_own_plan(title, disc):
    """The one title parser reads its floor; nothing is laid on it where the new plan of the floor is there."""
    a, o = [pg("A-101", title), pg("A-111", "1ST FLOOR PLAN"), pg("A-112", "2ND FLOOR PLAN")], [pg(f"{disc}-101", "1ST FLOOR PLAN"), pg(f"{disc}-102", "2ND FLOOR PLAN")]
    got = PS.pair_by_title_level(o, a) if disc == "P" else T.pair_by_level(o + a)
    assert [(p[1] if disc == "P" else p["a"])["sheet_number"] for p in got["pairs"]] == ["A-111", "A-112"]
