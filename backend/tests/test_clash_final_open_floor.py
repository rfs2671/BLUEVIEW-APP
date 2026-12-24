"""Pipes and concrete where people walk: what looks like a wall and is none, a patterned floor, and a door opening as a passage of its own.

Every plan is drawn by the test (inches) and its truth is known."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from lib import plan_clash_more as M  # noqa: E402
from lib import plan_clash_rooms as R  # noqa: E402
from tests.test_clash_pipes_in_open_floor import CORR, column, label, plan, rows_for, run  # noqa: E402

CHECKED = {"floors": [{"floor": "1", "track": "t", "status": "checked"}]}


def pipes(got):
    items, lines = got
    return [i for i in items if i["kind"] == R.KIND_PIPES], [l for l in lines if l["kind"] == R.KIND_PIPES and l["state"] == "not_compared"]


def width(p, members, labels, **kw):
    items, lines = run(p, rows_for(p, [(60, -2.5)]), labels, gated={"structure": members}, result=kw.get("result", CHECKED))
    return [i for i in items if i["kind"] == R.KIND_WIDTH], [l for l in lines if l["kind"] == R.KIND_WIDTH]


# ── the strip beside an elevator's car ─────────────────────────────────────

def hoistway(p, gap, cross=True, rails=False):
    p.box(360, -150, 456, -66)
    p.box(352, -158, 464, -58)
    x0, y0, x1, y1 = 360 + gap, -142, 456 - gap, -80
    p.box(x0, y0, x1, y1)
    if cross:
        p.line((x0, y0), (x1, y1))
        p.line((x0, y1), (x1, y0))
    if rails:
        p.box(360, -113, 362, -109)
        p.box(454, -113, 456, -109)


@pytest.mark.parametrize("name", ["ELEVATOR", "ELEV. 1", "LIFT", "HOISTWAY", None])
@pytest.mark.parametrize("gap", [4, 6, 10])
@pytest.mark.parametrize("side", ["left", "right"])
def test_a_pipe_beside_the_car_is_in_the_shaft_and_not_in_a_wall(name, gap, side):
    for cross, rails, turn in ((True, False, 0.0), (False, True, 90.0)):
        p = plan(turn=turn)
        hoistway(p, gap, cross, rails)
        x = 360 + gap / 2 if side == "left" else 456 - gap / 2
        found, unsure = pipes(run(p, rows_for(p, [(x, -90)]), [label(p, name, 408, -120)] if name else []))
        if name:
            assert [i["title"] for i in found] == ["1 pipe drawn in the elevator shaft"], (cross, turn)
        else:
            assert found or unsure, (cross, turn)


def test_a_pipe_in_the_shafts_own_wall_stays_in_the_wall():
    p = plan()
    hoistway(p, 6)
    found, unsure = pipes(run(p, rows_for(p, [(356, -100), (408, -62)]), [label(p, "ELEVATOR", 408, -120)]))
    assert not found and not unsure


# ── something set against a wall ───────────────────────────────────────────

THINGS = {"heater": ((200, 50, 260, 60), (230, 55)), "heater on the other wall": ((200, 0, 260, 10), (230, 5)), "radiator cover": ((200, 53, 300, 60), (230, 56.5)),
          "counter": ((200, 42, 260, 60), (230, 51)), "long cover": ((150, 53, 320, 60), (230, 56.5))}


@pytest.mark.parametrize("name", THINGS)
@pytest.mark.parametrize("turn", [0.0, 90.0])
def test_the_space_behind_a_cover_is_not_called_a_wall(name, turn):
    p = plan(turn=turn)
    box, at = THINGS[name]
    p.box(*box)
    found, unsure = pipes(run(p, rows_for(p, [at]), [CORR(p)]))
    assert found or unsure


@pytest.mark.parametrize("gap", [4, 6, 9])
def test_the_gap_between_a_vanity_and_a_tub_is_not_called_a_wall(gap):
    p = plan()
    p.box(400, -155 + 0, 422, -100)                                 # the vanity, off the upper wall
    p.line((300, -100 + gap), (478, -100 + gap))                    # the tub's long side runs on past it
    found, unsure = pipes(run(p, rows_for(p, [(411, -100 + gap / 2)])))
    assert found or unsure


def test_pipes_in_real_walls_are_still_in_walls():
    p = plan()
    found, unsure = pipes(run(p, rows_for(p, [(60, -2.5), (240, 62.5), (160, 62.5), (197.5, 145), (292.5, 80), (-2.5, 100)]), [CORR(p)]))
    assert not found and not unsure


# ── a floor drawn with a pattern ───────────────────────────────────────────

def slant(p, step, lean, other):
    """Lines across the corridor (60 in) on the slant, `lean` in along for the whole width."""
    for k in range(-lean, 480 + lean, step):
        a, b = (k, 0.0), (k + lean, 60.0)
        t0, t1 = max(0.0, (0 - a[0]) / lean), min(1.0, (480 - a[0]) / lean)
        if t1 - t0 > 0.1:
            q = [(a[0] + t * lean, 60 * t) for t in (t0, t1)]
            p.line(*[(x, 60 - y) if other else (x, y) for x, y in q])


@pytest.mark.parametrize("step", [12, 24, 48])
@pytest.mark.parametrize("lean", [60, 35, 104])
@pytest.mark.parametrize("other", [False, True])
def test_a_slanted_floor_hides_no_lost_width(step, lean, other):
    for name in ("CORRIDOR", "VESTIBULE"):
        p = plan()
        slant(p, step, lean, other)
        items, lines = width(p, [column(p, 350, 36, 374, 65)], [label(p, name, 240, 30)])
        assert items and "about 3 ft" in items[0]["title"] or any(l["state"] == "not_compared" and "C1" in l["what"] for l in lines), name


@pytest.mark.parametrize("name", ["PASSAGE", "HALL", "PUBLIC CORRIDOR"])
def test_the_usual_hatch_is_measured_through(name):
    p = plan()
    slant(p, 24, 60, False)
    items, _ = width(p, [column(p, 350, 36, 374, 65)], [label(p, name, 240, 30)])
    assert len(items) == 1 and items[0]["status"] == M.FLAG and "about 3 ft" in items[0]["title"]


def test_a_column_whose_passage_nobody_could_measure_is_named():
    p = plan()
    for k in range(40):                                             # a floor scribbled over: nothing can be measured
        p.line((300 + 4 * k, 3 + (7 * k) % 23), (306 + 4 * k, 58 - (11 * k) % 19))
    items, lines = width(p, [column(p, 350, 20, 374, 44)], [])
    assert items or any(l["state"] == "not_compared" and "C1" in l["what"] and "S-1" in l["what"] and "P-1" in l["what"] for l in lines)
    assert not any(l["state"] == "compared" and not l["text"].startswith("the other") for l in lines) or items


# ── a door opening is a passage ────────────────────────────────────────────

@pytest.mark.parametrize("x0, x1, left", [(96, 120, "1 ft 4 in"), (116, 140, "1 ft 3 in"), (100, 134, None), (98, 140, None)])
@pytest.mark.parametrize("turn", [0.0, 90.0])
def test_a_column_in_a_door_opening_is_listed_with_the_width_left(x0, x1, left, turn):
    p = plan(turn=turn)
    items, _ = width(p, [column(p, x0, -20, x1, 0)], [CORR(p)])
    it, = items
    assert it["rank"] == M.EXIT and it["status"] == M.FLAG and "door opening" in it["title"] and "corridor" in it["where"]
    assert left in it["title"] if left else "closes" in it["title"]


def test_a_column_beside_a_door_is_no_place():
    p = plan()
    items, _ = width(p, [column(p, 60, -20, 94, 0)], [CORR(p)])
    assert items == []


def test_a_reach_into_a_door_that_the_sheets_may_be_off_by_is_checked_on_site():
    p = plan()
    m = column(p, 90, -20, 106, 0)
    m["registration"] = {"max_in": 6.0}
    it, = width(p, [m], [CORR(p)])[0]
    assert it["status"] == M.SITE and "Check on site" in it["story"][1]


# ── a wall the plumbing plan itself marks as the structure's ───────────────

@pytest.mark.parametrize("mark, tells", [("SW1", True), ("SW-2", True), ("CW", False), ("BEDROOM", False)])
def test_pipes_in_a_marked_wall_are_named_when_no_structural_plan_lies_under_the_sheet(mark, tells):
    p = plan()
    p.wall_x(-100, 0, 480, t=14.0)                                  # a 14 in wall with its mark in the middle
    x, y = p.at(100, -93)
    p.words = [(mark, x, y)]
    items, lines = run(p, rows_for(p, [(60, -93), (140, -93)]), [CORR(p)])
    got = [i for i in items if i["kind"] == R.KIND_MARKED]
    if tells:
        it, = got
        assert it["status"] == M.FLAG and mark in it["title"] and "2 pipes" in it["title"] and "not checked against the structural plan" in it["story"][1]
    else:
        assert not got
        assert any(l["state"] == "compared" and "2 pipes on P-1 stand in a wall or a shaft" in l["text"] and "was not checked" in l["text"] for l in lines if l["kind"] == R.KIND_PIPES)
