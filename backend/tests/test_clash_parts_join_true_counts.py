"""HOLES AND PIPES ARE EACH COUNTED ONCE, and a pipe inside an opening that is for something else is a place.

Two sleeve drawings of a floor, one pipe on two plumbing plans, one tag at two places, a hole whose kind cannot be read, a pipe inside a duct
opening, an elevator or a stair: each has one true answer. Generated rows only, with a known truth."""
from __future__ import annotations

import copy
import random

import pytest

from tests import test_a_missing_hole_is_said_truly as A
from tests import test_every_drawing_is_compared_or_named as E
from tests import test_pipes_and_holes_are_matched_one_to_one as T
from lib import plan_clash as C
from lib.plan_clash_list import every_place
from lib import plan_clash_more as M

FOUR = T.FOUR


def says(pay):
    return [A.said(i) for i in every_place(pay["items"])]


def run(pipes, holes, structure=(), pages=T.PAGES, labels=None):
    res = C.check_gated(list(structure) + T.FAR, list(pipes), pages, sleeves=list(holes), scales={"a3": T.PPI, "a4": T.PPI}, facts=labels or T.LABELS)
    res["more"] = C.more_checks(res, structure=list(structure) + T.FAR, plumbing=pipes, sleeves=holes, sleeve_sheets=[], pages=pages, page_tracks={p["page_id"]: "t" for p in pages}, scales={"a3": T.PPI, "a4": T.PPI}, facts=labels or T.LABELS)
    return res, T.payload(res)


# ── a pipe inside an opening that is for something else ─────────────────────────────────────────────────────────────

def test_a_pipe_drawn_inside_a_duct_opening_is_a_place_for_the_engineer():
    pipes = T.group(240, 240) + T.group(600, 600, tag="P-2")
    holes = A.own_holes(240, 240) + A.own_holes(600, 600) + [T.opening(232, 232, 14, 14)]
    _res, pay = run(pipes, holes)
    (it,) = [i for i in every_place(pay["items"]) if i.get("kind") == "pipes_in_openings"]
    assert it["status"] == "flag" and "P-1" in A.said(it) and "duct opening" in A.said(it) and "P-103" in " ".join(it["sheets"])
    assert it["crop"]["page_id"] == "a3"


def test_a_pipe_beside_a_duct_opening_is_no_place():
    _res, pay = run(T.group(240, 240), A.own_holes(240, 240) + [T.opening(262, 232, 14, 14)])
    assert not [i for i in every_place(pay["items"]) if i.get("kind") == "pipes_in_openings"]


def test_a_pipe_inside_by_less_than_the_line_up_error_is_checked_on_site():
    _res, pay = run([T.pipe(240, 240, ("vent",), "P-1")] + T.group(600, 600, tag="P-2"), [T.hole(240, 241, "vent"), T.opening(239.4, 232, 14, 14)] + A.own_holes(600, 600))
    (it,) = [i for i in every_place(pay["items"]) if i.get("kind") == "pipes_in_openings"]
    assert it["status"] == "within_tolerance"


@pytest.mark.parametrize("name,listed", [("ELEVATOR", True), ("STAIR A", True), ("PLUMBING SHAFT", False), ("MECH SHAFT", False)])
def test_a_pipe_in_a_floor_opening_is_a_place_unless_pipes_belong_there(name, listed):
    lab = {"labels": {p: T.LABELS["labels"][p] + [{"text": name, "x": T.pt(290), "y": T.pt(280)}] for p in ("a3", "a4")}}
    _res, pay = run(T.group(260, 280) + T.group(700, 700, tag="P-2"), A.own_holes(700, 700), [T.member("slab_opening", 230, 230, 100, 90)], labels=lab)
    got = [i for i in every_place(pay["items"]) if i.get("kind") == "pipes_in_openings"]
    assert bool(got) == listed
    if listed:
        assert ("elevator" in A.said(got[0])) == (name == "ELEVATOR") and "P-1" in A.said(got[0])


def test_a_pipe_in_an_opening_never_excuses_the_pipe_beside_it():
    """The vent stands in the opening; the drain of the same tag stands outside and has no hole."""
    _res, pay = run([T.pipe(240, 240, ("vent",), "P-1"), T.pipe(262, 240, ("sanitary",), "P-1")], [T.hole(1500, 900, "vent"), T.hole(1500, 1000, "sanitary")],
                    [T.member("slab_opening", 230, 230, 20, 20)])
    miss = [t for t in says(pay) if "o hole" in t]
    assert len(miss) == 1 and "drain" in miss[0]


# ── a hole whose kind could not be read ───────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("system", [None, "unknown"])
@pytest.mark.parametrize("off", [13, 20, 28])
def test_a_near_hole_of_unread_kind_is_named_and_never_called_absent(system, off):
    h = T.hole(240, 240 + off, "vent")
    h["system"] = system
    _res, pay = run([T.pipe(240, 240, ("vent",), "P-1")] + T.group(600, 600, tag="P-2"), [h] + A.own_holes(600, 600))
    text = " ".join(says(pay))
    (it,) = [i for i in every_place(pay["items"]) if "P-1" in A.said(i)]
    assert it["status"] == "within_tolerance" and "does not say what kind" in A.said(it) and str(off) in A.said(it)
    assert "no hole of any kind" not in text and "no hole and no opening" not in text


def test_a_kind_is_not_called_never_drawn_while_holes_could_not_be_read():
    u = T.hole(1500, 1500, "vent")
    u["system"] = None
    res, pay = run(T.group(240, 240) + T.group(600, 600, tag="P-2"), A.own_holes(240, 240, skip=("vent",)) + A.own_holes(600, 600, skip=("vent",)) + [u])
    assert not T.summary(res)["counts"].get("kind_never_drawn")
    assert "never" not in " ".join(says(pay))


def test_a_part_of_a_floor_with_a_duct_opening_is_not_said_to_have_no_opening():
    pipes = [p for k in range(4) for p in T.group(240 + 60 * (k % 2), 240 + 60 * (k // 2), tag=f"P-{k + 1}")] + T.group(1200, 1200, tag="P-9")
    holes = A.own_holes(1200, 1200)
    _r, bare = run(pipes, holes)
    assert any("no hole and no opening of any kind" in t for t in says(bare))
    _r, pay = run(pipes, holes + [T.opening(270, 262, 14, 14)])
    assert not any("no hole and no opening of any kind" in t for t in says(pay))


# ── each hole and each pipe once ──────────────────────────────────────────────────────────────────────────────────

def _again(holes, date="3/3/2025"):
    out = copy.deepcopy(holes)
    for h in out:
        h["sheet"] = {"page_id": "sl3b", "sheet_number": None, "sheet_title": "3RD FLOOR SLEEVES REV"}
        h["revision_dates"] = [date]
    return out


TWO = T.PAGES + [{"page_id": "sl3b", "sheet_number": None, "sheet_title": "3RD FLOOR SLEEVES REV"}]


def test_one_hole_on_two_sleeve_drawings_serves_one_pipe():
    two = [T.pipe(240, 240, ("vent",), "P-1"), T.pipe(248, 240, ("vent",), "P-2")] + T.group(600, 600, tag="P-3")
    holes = [T.hole(244, 243, "vent")] + A.own_holes(600, 600)
    one, pay1 = run(two, holes)
    both, pay = run(two, holes + _again(holes), pages=TWO)
    assert T.summary(both)["counts"]["matched"] == T.summary(one)["counts"]["matched"] == 5
    assert any("two sleeve drawings" in w or "2 sleeve drawings" in w for w in E.words(pay)) and len(pay["items"]) == len(pay1["items"])


def test_a_hole_only_one_of_two_sleeve_drawings_shows_is_a_place_to_check():
    pipes = T.group(240, 240) + T.group(600, 600, tag="P-3")
    old = A.own_holes(240, 240) + A.own_holes(600, 600)
    new = _again([h for h in old if not (h["system"] == "vent" and h["footprint_arch"]["y"] < T.pt(400))])
    _res, pay = run(pipes, old + new, pages=TWO)
    (it,) = [i for i in every_place(pay["items"]) if "P-1" in A.said(i)]
    assert it["status"] == "within_tolerance" and "only one of" in A.said(it) and "vent" in A.said(it)
    assert any("1 hole is on only one" in w for w in E.words(pay))


def _sheet(holes, page):
    return [dict(h, sheet={"page_id": page, "sheet_number": None, "sheet_title": "3RD FLOOR SLEEVES " + page}) for h in copy.deepcopy(holes)]


@pytest.mark.parametrize("lacks", [0, 1, 2])
def test_a_hole_one_of_three_sleeve_drawings_does_not_show_is_a_place_to_check(lacks):
    pipes = T.group(240, 240) + T.group(600, 600, tag="P-3")
    every = A.own_holes(240, 240) + A.own_holes(600, 600)
    fewer = [h for h in every if not (h["system"] == "vent" and h["footprint_arch"]["y"] < T.pt(400))]
    ids = ["sl3", "sl3b", "sl3c"]
    pages = T.PAGES + [{"page_id": i, "sheet_number": None, "sheet_title": "3RD FLOOR SLEEVES " + i} for i in ids[1:]]
    res, pay = run(pipes, [h for n, i in enumerate(ids) for h in _sheet(fewer if n == lacks else every, i)], pages=pages)
    (it,) = [i for i in every_place(pay["items"]) if "P-1" in A.said(i)]
    assert it["status"] == "within_tolerance" and "not all of them have the hole" in A.said(it) and "two sleeve drawings" not in A.said(it)
    assert T.summary(res)["counts"]["matched"] == 7
    assert any("1 hole is missing from at least one of them" in w for w in E.words(pay))


def test_a_sheet_of_one_part_says_nothing_about_a_hole_of_the_other_part():
    """One drawing of the whole floor and one of each half: every hole is on every drawing of its half."""
    pipes = T.group(240, 240) + T.group(600, 600, tag="P-3")
    one, two = A.own_holes(240, 240), A.own_holes(600, 600)
    pages = T.PAGES + [{"page_id": i, "sheet_number": None, "sheet_title": "3RD FLOOR SLEEVES " + i} for i in ("sl3b", "sl3c")]
    res, pay = run(pipes, _sheet(one + two, "sl3") + _sheet(one, "sl3b") + _sheet(two, "sl3c"), pages=pages)
    assert T.summary(res)["counts"]["matched"] == 8 and not pay["items"]


def test_a_hole_off_to_the_side_is_left_for_the_pipe_that_has_no_other():
    """The first vent stands on a hole whose kind could not be read, so the vent hole between the two is the second one's."""
    from lib import plan_clash_match as match
    odd = T.hole(0, 0, "vent")
    odd["system"] = None
    got = match.match({1: [T.pipe(0, 0, ("vent",), "P-1")], 2: [T.pipe(30, 0, ("vent",), "P-2")]}, [T.hole(15, 0, "vent"), odd], T.PPI)
    assert got[1][0]["state"] == "unread" and got[2][0]["state"] == "away" and got[2][0]["nearest_in"] == 15.0


def test_two_openings_near_each_other_never_share_a_picture():
    pipes = [T.pipe(85, 240, ("vent",), "P-1"), T.pipe(107, 240, ("vent",), "P-2")] + T.group(600, 600, tag="P-3")
    openings = [T.opening(78, 233, 14, 14), T.opening(100, 233, 14, 14)]
    seen = []
    for order in (openings, openings[::-1]):
        _res, pay = run(pipes, [T.hole(85, 240, "vent"), T.hole(107, 240, "vent")] + A.own_holes(600, 600) + order)
        places = [i for i in every_place(pay["items"]) if i.get("kind") == "pipes_in_openings"]
        assert len(places) == 2 and len({i["id"] for i in places}) == 2
        seen.append({str(i.get("tag")): i["id"] for i in places})
    assert seen[0] == seen[1]                                        # whatever order the drawing holds them in


def test_two_sleeve_drawings_of_two_parts_of_a_floor_are_all_its_holes():
    a, b = A.own_holes(240, 240), _again(A.own_holes(600, 600))
    res, pay = run(T.group(240, 240) + T.group(600, 600, tag="P-3"), a + b, pages=TWO)
    assert T.summary(res)["counts"]["matched"] == 8 and not pay["items"] and not any("which one is current" in w for w in E.words(pay))


def test_a_pipe_on_a_drain_plan_and_on_a_water_plan_is_one_pipe():
    pages = T.PAGES + [{"page_id": "p3w", "sheet_number": "P-203", "sheet_title": "THIRD FLOOR WATER PLAN"}]
    twice = copy.deepcopy(T.group(240, 240))
    for p in twice:
        p.update(plumbing_page_id="p3w", plumbing_sheet="P-203")
        p["footprint_arch"]["x"] += T.pt(0.5)
    res, pay = run(T.group(240, 240) + twice, A.own_holes(240, 240), pages=pages)
    n = T.summary(res)["counts"]
    assert n["risers"] == 4 and n["matched"] == 4 and not pay["items"]


def test_one_tag_at_two_places_is_two_groups():
    res, pay = run(T.group(240, 240) + T.group(900, 900), A.own_holes(240, 240))
    n = T.summary(res)["counts"]
    assert n["groups"] == 2 and n["matched"] == 4
    (it,) = [i for i in every_place(pay["items"]) if "P-1" in A.said(i)]
    assert it["crop"]["box"][2] > T.pt(800)


# ── only what was compared is said to be ─────────────────────────────────────────────────────────────────────────────

def test_ceiling_pipes_against_beams_is_never_called_compared():
    segs = T.segments([(T.pt(100), T.pt(100), T.pt(500), T.pt(100))])
    segs["ceiling"] = True
    st = [T.member("beam", 200, 300, 200, 20)]
    _r, pay = run([segs] + T.group(240, 640), A.own_holes(240, 640), st)
    done = " ".join(str(x) for x in pay["compared_kinds"]) if pay.get("compared_kinds") else repr(pay)
    for w in [w for w in E.words(pay)] + [done]:
        assert "sideways against concrete columns, walls and beams" not in w
    assert any("beams of the floor above" in w for w in E.words(pay))


# ── at random, both directions ───────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("seed", range(40))
def test_random_pipes_in_duct_openings(seed):
    """Pipes and duct openings anywhere: every pipe whose middle is inside one is in a place, and no other pipe is."""
    rng = random.Random(seed)
    pipes, holes, inside, outside = [], [], set(), set()
    for k in range(rng.randint(3, 8)):
        x, y, tag = 200 + 200 * (k % 4), 200 + 300 * (k // 4), f"P-{k + 1}"
        pipes.append(T.pipe(x, y, ("vent",), tag))
        holes.append(T.hole(x + rng.uniform(-1, 1), y, "vent"))
        if rng.random() < 0.7:
            w, h = rng.randint(8, 30), rng.randint(8, 30)
            dx, dy = rng.uniform(-6, w + 6), rng.uniform(-6, h + 6)
            holes.append(T.opening(x - dx, y - dy, w, h))
            (inside if 0 < dx < w and 0 < dy < h else outside).add(tag)
        else:
            outside.add(tag)
    _r, pay = run(pipes, holes)
    got = {t for i in every_place(pay["items"]) if i.get("kind") == "pipes_in_openings" for t in str(i.get("tag") or "").split(", ")}
    text = " ".join(A.said(i) for i in every_place(pay["items"]) if i.get("kind") == "pipes_in_openings")
    named = {t for t in inside | outside if any(w.strip(",.") == t for w in text.split())}
    assert named == inside, (inside, named, got)


@pytest.mark.parametrize("seed", range(30))
def test_random_two_versions_never_count_a_hole_twice(seed):
    """Two drawings of a floor that differ in some holes: a pipe is matched only by a hole both show; every pipe whose hole is on one drawing is named."""
    rng = random.Random(seed)
    pipes, old, new, both, one = [], [], [], set(), set()
    for k in range(rng.randint(6, 12)):
        x, y, tag = 200 + 150 * (k % 6), 200 + 200 * (k // 6), f"P-{k + 1}"
        pipes.append(T.pipe(x, y, ("vent",), tag))
        h = T.hole(x + rng.uniform(-3, 3), y + rng.uniform(-3, 3), "vent")
        r = rng.random()
        if r < 0.7 or k < 4:
            old.append(h), new.append(h), both.add(tag)
        else:
            (old if r < 0.85 else new).append(h), one.add(tag)
    res, pay = run(pipes, old + _again(new), pages=TWO)
    assert T.summary(res)["counts"]["matched"] == len(both)
    text = " ".join(says(pay))
    named = {t for t in both | one if any(w.strip(",.") == t for w in text.split())}
    assert named == one
