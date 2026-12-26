"""Pipes and concrete where people walk: what looks like a wall and is none, a patterned floor, and a door opening as a passage of its own.

Every plan is drawn by the test (inches) and its truth is known."""
import math
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from lib import plan_clash_more as M  # noqa: E402
from lib import plan_clash_rooms as R  # noqa: E402
from tests.test_clash_pipes_in_open_floor import Page, CORR, column, label, plan, rows_for, run  # noqa: E402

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

@pytest.mark.parametrize("x0, x1, left", [(96, 120, "1 ft 4 in"), (116, 140, "1 ft 4 in"), (100, 134, "about 2 in"), (98, 140, None)])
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


@pytest.mark.parametrize("leaf", [28.0, 36.0, 42.0])
@pytest.mark.parametrize("near", [0.0, 1.5, 3.0])
@pytest.mark.parametrize("turn", [0.0, 37.0])
def test_small_circles_about_a_leaf_away_are_no_door_and_a_swing_is(leaf, near, turn):
    import math
    ppi = 1.125
    at = lambda r, deg: (500 + r * math.cos(math.radians(deg + turn)), 500 + r * math.sin(math.radians(deg + turn)))
    line = [*at(0, 0), *at(leaf * ppi, 0)]
    rings = []
    for k, deg in enumerate(range(3, 80, 7)):                     # taps and pipes, their edges about a leaf's length from the line's end
        cx, cy = at((leaf + (near if k % 2 else -near)) * ppi + 2.2 * (1 if k % 3 else -1), deg)
        rings += [[cx + 2.2 * math.cos(j * math.pi / 8), cy + 2.2 * math.sin(j * math.pi / 8), cx + 2.2 * math.cos((j + 1) * math.pi / 8), cy + 2.2 * math.sin((j + 1) * math.pi / 8)] for j in range(16)]
    S = np.array([line])
    assert R.door_swings(S, np.array([line] + rings), 500, 500, ppi) == []
    for long_ in (0.0, 1.5):                                       # the swing may be drawn a little past its leaf, dashed or whole
        for dash in (1.0, 0.55):
            arc = [[*at((leaf + long_) * ppi, d), *at((leaf + long_) * ppi, d + 6 * dash)] for d in range(0, 84, 6)]
            assert len(R.door_swings(S, np.array([line] + arc + rings[:32]), 500, 500, ppi)) == 1


@pytest.mark.parametrize("turn", [0.0, 55.0, 160.0])
@pytest.mark.parametrize("swing", [27, 34, 44])
def test_a_leader_and_an_arrow_are_no_short_swing_and_dashes_are(turn, swing):
    import math
    R_ = 48.0
    at = lambda r, deg: (500 + r * math.cos(math.radians(deg + turn)), 500 + r * math.sin(math.radians(deg + turn)))
    leaf = [*at(0, 0), *at(R_, 0)]
    stray = [[*at(48, 0), *at(48.4, 7)], [*at(48.8, 10), *at(49.1, 18)], [*at(47.9, 18), *at(48.8, swing + 4)]]
    assert R.door_swings(np.array([leaf]), np.array([leaf] + stray), 500, 500, 1.5) == []
    dashes = [[*at(48, d), *at(48, d + 1.6)] for d in np.arange(0.5, swing + 1, 2.6)]
    assert len(R.door_swings(np.array([leaf]), np.array([leaf] + dashes), 500, 500, 1.5)) == 1


def test_one_column_in_a_corridor_and_in_the_door_of_it_is_one_place(monkeypatch):
    """The two measures of one column on one floor are one line that says both."""
    p = plan()
    real = R.in_door
    corridor, _ = width(p, [column(p, 200, 0, 224, 24)], [CORR(p)])
    assert len(corridor) == 1 and "corridor" in corridor[0]["title"]
    monkeypatch.setattr(R, "in_door", lambda doors, poly, ppi: real(R.door_swings(np.array(p.segs) if hasattr(p, "segs") else R.segments(p.drawings), R.segments(p.drawings), 118 * ppi, 0, ppi), poly, ppi)
                        or {"door": {"hinge": (0, 0), "shut": (36, 0), "leaf_in": 36.0}, "drawn_in": 36.0, "left_in": 29.0, "takes_in": 7.0, "past_both": False, "from": (0, 0), "to": (29, 0), "mid": (18, 0)})
    both, _ = width(p, [column(p, 200, 0, 224, 24)], [CORR(p)])
    assert len(both) == 1 and any(d["label"] == "Also at this place" and "door opening" in d["value"] for d in both[0]["detail"])


@pytest.mark.parametrize("tilt", [0.0, 18.0])
@pytest.mark.parametrize("half", [35, 45, 60])
@pytest.mark.parametrize("side", [1, -1])
def test_a_door_drawn_half_open_across_a_stair_shuts_along_the_stair_edge(tilt, half, side):
    """The leaf stands slanted, the edge of a stair lies where the door shuts and is as long: the opening is the edge, never the leaf."""
    import math
    ppi, leaf = 1.125, 36.0
    at = lambda r, deg: (500 + r * ppi * math.cos(math.radians(side * deg + tilt)), 500 + r * ppi * math.sin(math.radians(side * deg + tilt)))
    edge, slanted = [*at(0, 0), *at(leaf, 0)], [*at(0, 0), *at(leaf, half)]
    walls = [[*at(0, 0), *at(150, 90)], [*at(0, 0), *at(150, -90)]]
    walls += [[a + 40 * ppi * math.cos(math.radians(tilt)) * k, b + 40 * ppi * math.sin(math.radians(tilt)) * k, c + 40 * ppi * math.cos(math.radians(tilt)) * k,
               d + 40 * ppi * math.sin(math.radians(tilt)) * k] for a, b, c, d in walls for k in (1,)]
    arc = [[*at(leaf, d), *at(leaf, min(half, d + 4))] for d in range(0, half, 4)]
    S = np.array([edge, slanted] + walls)
    got = R.door_swings(S, np.array([edge, slanted] + walls + arc), 500, 500, ppi)
    assert len(got) == 1
    assert math.dist(got[0]["shut"], at(leaf, 0)) < 4 * ppi and math.dist(got[0]["open"], at(leaf, half)) < 4 * ppi
    # with no line at the other end the drawn leaf is the leaf, however short the swing that is drawn
    S = np.array([edge] + walls)
    got = R.door_swings(S, np.array([edge] + walls + arc), 500, 500, ppi)
    assert len(got) == 1 and math.dist(got[0]["open"], at(leaf, 0)) < 1


@pytest.mark.parametrize("turn", [0.0, 90.0])
@pytest.mark.parametrize("xs, y, title", [((112, 118, 124), -2.5, "3 pipes drawn in a door opening"), ((112, 118, 124), 6, "3 pipes drawn right in front of a door opening"),
                                          ((130, 139, 148), 6, "3 pipes drawn right in front of a door opening or beside it"), ((139, 145), 6, "2 pipes drawn right beside a door opening")])
def test_a_row_of_pipes_that_reaches_past_the_door_is_not_called_all_in_the_opening(xs, y, title, turn):
    p = plan(turn=turn)                                             # the door's opening runs from 100 to 136, in a wall from -5 to 0
    found, _unsure = pipes(run(p, rows_for(p, [(x, y) for x in xs]), [CORR(p)]))
    if y > 0 and "front" in title:
        assert any(d["label"] == "From the line of the door" and d["value"] == "about 11 in out" for d in found[0]["detail"])
    assert [i["title"] for i in found] == [title]


# ── a pair of doors is one opening, and it is as deep as its wall ──────────

def pair_plan(turn=0.0, scale=1.0, wall=5.0):
    """The room above the corridor is entered through a pair of 32 in leaves, hinged at x 100 and at x 164."""
    p = Page(turn=turn)
    p.wall_x(-wall, 0, 480, gaps=[(100, 164)], t=wall)
    for y in (60, -160, 220):
        p.wall_x(y, 0, 480)
    for x in (-5, 480):
        p.wall_y(x, -160, 225)
    for hinge, way in ((100, 1), (164, -1)):
        p.line((hinge, -wall), (hinge, -wall - 32))
        arc = [(hinge + way * 32 * math.sin(a), -wall - 32 * math.cos(a)) for a in np.linspace(0, math.pi / 2, 13)]
        p.line(*arc)
    return p


@pytest.mark.parametrize("turn", [0.0, 90.0, 180.0])
@pytest.mark.parametrize("x0, x1, left", [(98, 110, "4 ft 6 in"), (154, 170, "4 ft 6 in"), (126, 138, "2 ft 2 in")])
def test_a_pair_of_doors_is_one_opening(x0, x1, left, turn):
    p = pair_plan(turn)
    items, _ = width(p, [column(p, x0, -20, x1, 0)], [CORR(p)])
    it, = items
    assert it["status"] == M.FLAG and it["title"].endswith("about " + left) and "about 5 ft 4 in wide" in it["story"][0], (it["title"], it["story"])


@pytest.mark.parametrize("wall", [4.0, 5.0])
@pytest.mark.parametrize("pair", [False, True])
@pytest.mark.parametrize("behind", [2.0, 4.0])
def test_a_column_just_behind_the_wall_is_not_said_to_stand_in_its_door(wall, pair, behind):
    """It is listed to be looked at, in words that are true: it is not in the opening, and nobody has to move it before the pour."""
    p = pair_plan(wall=wall)
    if not pair:
        p = plan()
        wall = 5.0
    items, _ = width(p, [column(p, 98, -wall - behind - 15, 112, -wall - behind)], [CORR(p)])
    it, = items
    assert it["status"] == M.SITE and "behind a door opening" in it["title"] and "in this door opening" not in it["note"], it["title"]
    assert "Check on site." in it["story"][1] and "has to move" not in it["note"]


# ── a door drawn open with a sill in its opening shuts in the wall, not where its leaf stands ──────────

def sill_door(turn, leaf, wall, mirror, gap=0.0):
    """A door in a long wall, drawn open at a quarter turn: a line at both ends of its swing, the leaf (two lines) and the sill (three)."""
    ppi, c, s = 1.125, math.cos(math.radians(turn)), math.sin(math.radians(turn))
    at = lambda u, v: (500 + ppi * (u * c - mirror * v * s), 500 + ppi * (u * s + mirror * v * c))
    line = lambda a, b: [*at(*a), *at(*b)]
    S = [line((0, v), (leaf, v)) for v in (0.0, wall / 2, wall)]                                            # the sill, over the wall's thickness
    S += [line((u, 0), (u, -leaf)) for u in (0.0, 1.5)] + [line((0, -leaf), (1.5, -leaf))]                  # the leaf, standing open
    for v in (0.0, wall):
        S += [line((-90, v), (-gap, v)), line((leaf + gap, v), (leaf + 90, v))]
    S += [line((0, 0), (0, wall)), line((leaf, 0), (leaf, wall))]
    S += [line((-16, -7), (-16, -62))]                                                                    # a rail beside the leaf is not the wall it shuts in
    arc = [line((leaf * math.cos(math.radians(d)), -leaf * math.sin(math.radians(d))), (leaf * math.cos(math.radians(d + 4)), -leaf * math.sin(math.radians(d + 4)))) for d in range(0, 88, 4)]
    return ppi, at, np.array(S), np.array(S + arc)


@pytest.mark.parametrize("turn", [0.0, 90.0, 180.0, 33.0])
@pytest.mark.parametrize("leaf, wall", [(28.0, 5.0), (34.0, 8.0), (42.0, 12.0)])
@pytest.mark.parametrize("mirror", [1, -1])
def test_a_door_with_a_sill_shuts_in_its_wall(turn, leaf, wall, mirror):
    ppi, at, S, ink = sill_door(turn, leaf, wall, mirror)
    box = lambda u0, u1, v0, v1: [at(u0, v0), at(u1, v0), at(u1, v1), at(u0, v1)]
    doors = R.clash_doors(S, ink, *at(leaf / 2, 0), ppi)
    assert len(doors) == 1 and math.dist(doors[0]["shut"], at(leaf, 0)) < 3 * ppi and math.dist(doors[0]["open"], at(0, -leaf)) < 3 * ppi
    # a column in the wall beside the hinge, and one before the wall there, take nothing from the opening; one in the opening does
    for b in (box(-27, -3.6, 0, 12), box(-14, -3.6, -3, 21)):
        assert R.in_door(R.clash_doors(S, ink, *np.array(b).mean(0), ppi), b, ppi) is None
    b = box(-10, 8, -1, wall + 1)
    assert R.in_door(R.clash_doors(S, ink, *np.array(b).mean(0), ppi), b, ppi)["takes_in"] == pytest.approx(8.0, abs=0.6)


# ── a passage has two walls, and a column in a door is not also harmless ──────────────────────────────────

@pytest.mark.parametrize("turn", [0.0, 90.0])
@pytest.mark.parametrize("walls", [True, False])
def test_a_line_painted_on_a_garage_floor_is_no_side_of_a_passage(walls, turn):
    """The back wall of the elevators and, 6 ft 3 in off, a wall or the painted edge of a row of parking spaces."""
    p = Page(turn=turn)
    p.wall_x(-8, 0, 480, t=8)
    if walls:
        p.wall_x(75, 0, 480, t=8)
    else:
        p.line((0, 75), (480, 75))
        for x in range(0, 481, 108):
            p.line((x, 75), (x, 291))
    p.wall_x(500, 0, 480, t=8)
    (i,), _unsure = pipes(run(p, rows_for(p, [(240, 40)]), []))
    assert ("in a passage 6 ft 3 in wide" in i["title"]) is walls, i["title"]
    assert walls or i["title"] == "1 pipe drawn in the open" and i["rank"] == M.FIXTURE       # still listed, as what it is


@pytest.mark.parametrize("deep", [0, 3])
def test_a_column_in_a_door_is_not_counted_as_harmless_too(deep):
    p = plan()
    items, lines = width(p, [column(p, 96, -20, 120, deep)], [CORR(p)])
    assert len(items) == 1 and "narrows a door opening" in items[0]["title"]
    said = " ".join(str(l.get("text") or "") for l in lines)
    assert "standing in a wide space" not in said and "here)" not in said, said
