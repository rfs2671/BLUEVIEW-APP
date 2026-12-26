"""A sheet that is laid right may still have one bathroom, one wall or one floor's riser at another place, and a sheet that lies on a plan may
be of another floor or another building. On invented drawings with a known truth: each is told, with its true reason, or the sheet is refused;
and a right sheet (furred walls, beams, a plot a little out of scale) is not refused or accused for what it is not."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib import plan_clash as C, plan_clash_parts as CP, plan_parts as PARTS, plan_sheet_kind as K, plan_stacks as SK, plan_structural as ST  # noqa: E402
from tests import invented_plans as I  # noqa: E402

SEEDS = [201, 202, 203, 205]


def judged(c):
    return I.judge(c["kind"], c["A"], c["O"], c["els"], c["bods"])


def framed(A, Q, seed, behind=None, **kw):
    """The framing of Q over the plan A; `behind`: the floor whose walls the engineer has screened behind it."""
    S = I.framing(Q, seed, **kw) + (I.rects(behind.ext + behind.walls) if behind else [])
    c = I.pack("S", A, Q, seed, S=S)
    return (c, *judged(c))


# -- a plumbing sheet ----------------------------------------------------------

def with_bath(P, by=(0.0, 0.0)):
    """The floor with a bathroom of its own beside the corridor, drawn `by` from its place, and that place."""
    y = P.core[0][3] + 31.0
    at = (40.0, y, 112.0, y + 110.0)
    clear = lambda q: not (min(q[0], q[2]) < at[2] + 40 and max(q[0], q[2]) > at[0] - 20 and min(q[1], q[3]) < at[3] + 40 and max(q[1], q[3]) > at[1] - 2)   # noqa: E731
    corridor = [q for q in P.walls if q[2] - q[0] > P.W - 30]
    a, b, c, d = at[0] + by[0], at[1] + by[1], at[2] + by[0], at[3] + by[1]
    Q = P.copy()
    Q.walls = ([q for q in P.walls if clear(q) and q not in corridor] + corridor
               + [(a, b, a + 5, d), (c - 5, b, c, d - 36), (a + 5, d - 5, c - 5, d), (a + 5, b + 62, a + 40, b + 67)])
    Q.lines = [q for q in P.lines if clear(q)] + I.rect((a + 8, b + 4, c - 8, b + 36)) + I.rect((a + 8, d - 30, a + 28, d - 10))
    return Q, ((a + c) / 2, (b + d) / 2)


@pytest.mark.parametrize("seed, by", [(s, (d, 0.0)) for s in SEEDS for d in (8.0, 14.0)] + [(s, (0.0, 10.0)) for s in (202, 203, 205)])
def test_one_bathroom_drawn_inches_away_is_a_part_elsewhere_with_its_distance(seed, by):
    P = I.tower(seed, seed + 1)
    Q, mid = with_bath(P, by)
    c = I.pack("P", with_bath(P)[0], Q, seed)
    rg, used, why = judged(c)
    assert used, why
    assert PARTS.part_at(rg, *map(float, c["fa"](np.array([mid]))[0]))[0] == PARTS.ELSEWHERE
    assert [np.abs(np.subtract(g["by_in"], by)).max() <= 1.0 for g in rg["parts"]["elsewhere"]] == [True]


@pytest.mark.parametrize("seed, error", [(201, 0.003), (203, 0.003), (206, 0.002), (206, -0.002), (208, 0.003), (211, 0.003)])
def test_a_plot_a_little_out_of_scale_has_no_part_elsewhere(seed, error):
    P = I.tower(seed, seed + 1)
    c = I.pack("P", P, P, seed, sx=error)
    rg, used, why = judged(c)
    assert used and I.error_in(rg, c["fa"], c["fo"], c["pts"]) <= rg["max_in"] + 0.15, why
    assert rg["parts"]["elsewhere"] == []


@pytest.mark.parametrize("seed, other", [(200, 901), (201, 900), (202, 901), (205, 901), (215, 900)])
def test_the_sheet_of_the_ground_under_a_floor_has_no_part_elsewhere(seed, other):
    """It shows the walls of the cellar: one that lies beside a wall of the floor above is not that wall drawn elsewhere."""
    c = I.pack("P", I.tower(seed, seed + 1), I.tower(seed, seed + other), seed)
    c["O"]["below_slab"] = True
    rg, used, why = judged(c)
    assert used and rg["parts"]["elsewhere"] == [] and "one part" not in " ".join(rg.get("remarks") or ()), why
    assert not any(k.isupper() for r in rg["parts"]["rows"] for k in r)


def test_what_is_said_beside_a_part_that_proves_nothing_is_true_of_any_sheet():
    """The ink does not say what is a wall and what a pipe, and what is counted is pairs of straight lines inside the building."""
    rg = {"parts": {"rows": ["x."], "origin": [0.0, 0.0], "cell": 10.0, "elsewhere": []}}
    other, none = PARTS.beside(rg, 5.0, 5.0, "P-1"), PARTS.beside(rg, 15.0, 5.0, "P-1")
    assert "draws walls" not in other and "its own pipes and labels" in other
    assert "draws no walls" not in none and "draws too little that the plan has too" in none
    row = lambda sheet, x: {"record_type": "stack", "plumbing_sheet": sheet, "track": "t", "a_sheet": {"sheet_number": "A-1"}, "registration": rg,      # noqa: E731
                            "footprint_arch": {"x": x, "y": 5.0, "r": 1.0}}
    out = CP.not_held([row("P-1", 5.0), row("P-1", 15.0), row("P-2", 5.0)])
    assert len(out) == 1 and "P-1 on A-1, 2 of 2; P-2 on A-1, 1 of 1" in out[0]["why"]


# -- a framing sheet -----------------------------------------------------------

@pytest.mark.parametrize("at", [(0.75, 0.12), (0.3, 0.72)])
@pytest.mark.parametrize("seed", SEEDS)
def test_a_wall_of_the_structure_in_a_room_is_named(seed, at):
    P = I.tower(seed, seed + 1)
    Q = P.copy()
    x, y = P.W * at[0], P.D * at[1]
    Q.conc = P.conc + [(x, y, x + 10, y + 120.0)]
    _c, rg, used, why = framed(P, Q, seed + 1, P)
    assert used, why
    (g,) = rg["walls_apart"]
    assert g["by_in"] is None and g["whole"] and "where the architect's plan has no wall" in " ".join(rg["remarks"])
    (item,) = CP.walls_apart([{"registration": rg, "s_sheet": {"page_id": "s", "sheet_number": "S-101.00"}, "track": "t",
                               "a_sheet": {"page_id": "a", "sheet_number": "A-101.00", "sheet_title": "FIRST FLOOR PLAN"}}])
    assert "has no wall" in item["story"][0] and "away from" not in item["note"] and item["crop"]["tint"] == []
    flag = {"track": "t", "a_sheet": {"page_id": "a"}, "frame": {"polygon_a": g["drawn"]}}
    CP.say_beside([flag], [], [{"a_sheet": {"page_id": "a"}, "s_sheet": {"sheet_number": "S-101.00"}, "polygon_a": g["drawn"], "attrs": {"drawn_elsewhere": g}}])
    assert flag["part_says"] == ["S-101 draws this wall where the architect's plan has no wall: one of the two drawings has it in the wrong place"]


@pytest.mark.parametrize("seed", SEEDS)
def test_a_shear_wall_moved_far_from_its_own_place_is_named(seed):
    P = I.tower(seed, seed + 1)
    u = max((q for q in P.walls if q[3] - q[1] > q[2] - q[0]), key=lambda q: q[3] - q[1])
    own = (u[0] - 3, u[1], u[0] + 7, min(u[3], u[1] + 150.0))
    A, Q = P.copy(), P.copy()
    A.conc, Q.conc = P.conc + [own], P.conc + [(own[0] + 72, own[1], own[2] + 72, own[3])]
    _c, rg, used, why = framed(A, Q, seed, A)
    assert used, why
    assert len(rg["walls_apart"]) == 1 and rg["walls_apart"][0]["by_in"] in (None, [72.0, 0.0])


@pytest.mark.parametrize("share", [0.38, 0.62, 0.7])
@pytest.mark.parametrize("seed", SEEDS)
def test_a_core_in_the_opposite_hand_in_its_own_place_is_told_by_its_cross_wall(seed, share):
    """The four walls of the shaft stand on themselves in the mirror; only the wall between the stair and the lift does not."""
    P = I.tower(seed, seed + 1)
    (x0, y0, x1, y1), t = P.core[0], 10.0
    shaft = [(x0, y0, x1, y0 + t), (x0, y0 + t, x0 + t, y1), (x1 - t, y0 + t, x1, y1), (x0 + t, y1 - t, x1 - t - 42, y1)]
    a = x0 + (x1 - x0) * share
    A, Q = P.copy(), P.copy()
    A.conc, Q.conc = shaft + [(a, y0 + t, a + t, y1 - t)], shaft + [(x0 + x1 - a - t, y0 + t, x0 + x1 - a, y1 - t)]
    _c, rg, used, why = framed(A, Q, seed, A)
    assert used, why
    assert len(rg["walls_apart"]) == 1


@pytest.mark.parametrize("seed", [202, 203, 205])
@pytest.mark.parametrize("scheme", [0, 1, 2])
def test_another_buildings_framing_whose_walls_stand_in_walls_here_is_refused(seed, scheme):
    """The same lot, core and columns; the shear walls of the other scheme lie, most of them, where some wall of this plan happens to be."""
    P = I.tower(seed, seed + 1)
    R = I.tower(seed, seed + 900 + scheme)
    long_ones = sorted(R.walls, key=lambda q: -max(q[2] - q[0], q[3] - q[1]))[2:5]
    Q = P.copy()
    Q.conc = P.conc + [(a, b, max(c, a + 8), max(d, b + 8)) for a, b, c, d in long_ones]
    _c, _rg, used, why = framed(P, Q, seed + scheme, R)
    assert not used and "drawn behind the structure agree" in why, why


@pytest.mark.parametrize("seed", [201, 203, 205])
def test_framing_with_many_walls_in_rooms_is_refused_though_the_plan_is_behind_it(seed):
    """One wall in a room is a mistake to name; when more of them stand in rooms than in walls, the sheet is not of this floor."""
    P = I.tower(seed, seed + 1)
    Q = P.copy()
    y0, y1 = P.D - 140.0, P.D - 40.0
    clear = lambda x: all(not (q[3] - q[1] > 40 and q[0] - 20 < x + 10 and q[2] + 20 > x and q[3] > y0) for q in P.walls + P.ext)       # noqa: E731
    at = [x for x in np.arange(60.0, P.W - 70.0, 5.0) if clear(x)]
    Q.conc = P.conc + [(at[int(i)], y0, at[int(i)] + 10.0, y1) for i in np.linspace(0, len(at) - 1, 3)]
    _c, _rg, used, why = framed(P, Q, seed, P)
    assert not used and "of its walls" in why, why


@pytest.mark.parametrize("seed", SEEDS)
def test_framing_with_no_plan_behind_it_whose_walls_stand_only_in_partitions_is_refused(seed):
    """The columns and the core are those of every scheme on the lot; its other walls, of 8 in, lie along partitions of 5 in."""
    P = I.tower(seed, seed + 1)
    x0, _y0, x1, _y1 = P.core[0]
    thin = [q for q in P.walls if q[2] - q[0] <= 6 and q[3] - q[1] > 110 and (q[2] < x0 - 24 or q[0] > x1 + 24)]
    Q = P.copy()
    Q.conc = P.conc + [((a + c) / 2 - 4, b + 5, (a + c) / 2 + 4, b + 95) for a, b, c, d in (thin[0], thin[-1])]
    _c, _rg, used, why = framed(P, Q, seed)
    assert not used and "or only in one thinner than they are" in why, why


@pytest.mark.parametrize("beams", [True, False])
@pytest.mark.parametrize("seed", SEEDS + [204, 206])
def test_a_right_framing_sheet_with_nothing_of_the_architects_behind_it_stands(seed, beams):
    """Its beams are pairs of lines like walls, and none of them is a wall of another building."""
    P = I.tower(seed, seed + 1)
    _c, rg, used, why = framed(P, P, seed, beams=beams)
    assert used and not rg.get("walls_apart"), why


@pytest.mark.parametrize("each_side", [2.5, 3.0])
@pytest.mark.parametrize("seed", SEEDS)
def test_concrete_that_the_architect_draws_with_its_furring_is_his_wall(seed, each_side):
    P = I.tower(seed, seed + 1)
    Q = P.copy()
    Q.conc = [(a + each_side, b + each_side, c - each_side, d - each_side) for a, b, c, d in P.conc]
    _c, rg, used, why = framed(P, Q, seed + 2, P)
    assert used and not rg.get("walls_apart"), why


@pytest.mark.parametrize("seed", SEEDS)
def test_a_wall_the_reader_missed_on_the_plan_is_held_by_the_plans_own_lines(seed):
    P = I.tower(seed, seed + 1)
    c = I.pack("S", P, P, seed, S=I.framing(P, seed) + I.rects(P.ext + P.walls))
    n = len(P.ext) + len(P.walls)
    c["bods"] = dict(c["bods"], walls=[w for k, w in enumerate(c["bods"]["walls"]) if k != n + 1])                      # one wall of the core
    rg, used, why = judged(c)
    assert used, why
    assert not rg.get("walls_apart") and "none that was read there" not in " ".join(rg.get("remarks") or ())


# -- a wall of the structure with the architect's openings in it ---------------

def door_row(at, long_in=36.0, way="v", ppi=1.125, page="a"):
    """A door the architect's plan was read with: its middle and its width along the wall."""
    x, y = at
    a = y if way == "v" else x
    return {"record_type": "model3d_doors", "page_id": page, "pt_per_ft": ppi * 12, "doors": [
        {"kind": "door", "axis": way, "c": x if way == "v" else y, "t": 2.0, "a0": a - long_in * ppi / 2, "a1": a + long_in * ppi / 2, "frame_deg": 0.0}]}


def wall_row(bare_at, long_in=120.0, thick_in=12.0, ppi=1.125, **more):
    """A structural wall that runs down the page from (100, 100), with these shares of its length in no wall of the plan."""
    L, t = long_in * ppi, thick_in * ppi
    drawn = [[100 + t, 100.0], [100 + t, 100 + L], [100.0, 100 + L], [100.0, 100.0]]
    g = {"tag": None, "name": "a 12 in shear wall 10 ft long", "by_in": None, "way": None, "element": 0, "drawn": drawn, "plan": [],
         "bare_in": round(sum(b - a for a, b in bare_at) * long_in), "whole": False, "bare_at": [list(q) for q in bare_at], **more}
    reg = {"usable": True, "walls_apart": [g], "remarks": [f"the structure has {g['name']} {PARTS.wall_words(g)}", "another remark"]}
    return {"registration": reg, "s_sheet": {"page_id": "s", "sheet_number": "S-101.00"}, "track": "t", "polygon_a": drawn, "levels": ["FLOOR_1"],
            "a_sheet": {"page_id": "a", "sheet_number": "A-101.00", "sheet_title": "FIRST FLOOR PLAN"},
            "attrs": {"drawn_elsewhere": {k: g[k] for k in ("by_in", "way", "bare_in", "whole", "bare_at")}}}


def at_share(s, long_in=120.0, ppi=1.125):
    return (100 + 6 * ppi, 100 + s * long_in * ppi)


def told(row, doors=(), more=()):
    openings = PARTS.openings_drawn(doors)
    for o in more:
        openings.setdefault(o["page_id"], []).append(o)
    (r,) = CP.with_openings([row], openings)
    return r, CP.walls_apart([r])


def test_a_wall_whose_bare_part_is_the_architects_door_is_not_missing():
    r, (item,) = told(wall_row([(0.0, 0.35)]), [door_row(at_share(0.175))])
    assert "draws openings in" in item["title"] and "solid where the architect draws openings in it" in item["story"][0]
    assert "no wall" not in item["note"] and "does not have" not in item["title"] and "wrong place" not in item["note"]
    assert r["registration"]["remarks"] == ["the structure has a 12 in shear wall 10 ft long solid where the architect draws an opening in it", "another remark"]
    flag = {"track": "t", "a_sheet": {"page_id": "a"}, "frame": {"polygon_a": r["polygon_a"]}}
    CP.say_beside([flag], [], [r])
    assert flag["part_says"] == ["S-101 draws this wall solid where the architect draws an opening in it: ask which is right"]


def test_it_is_not_said_twice_where_the_line_on_doors_through_solid_walls_names_the_wall():
    named = {"page_id": "a", "at": list(at_share(0.175)), "to": [0.0, 21 * 1.125], "kind": "doors", "told": True}
    r, items = told(wall_row([(0.0, 0.35)]), [door_row(at_share(0.175))], [named])
    assert items == [] and "no wall" not in " ".join(r["registration"]["remarks"])
    _r, (item,) = told(wall_row([(0.0, 0.35)]), [], [dict(named, kind="windows", told=False)])       # a window only: no line says it
    assert "draws openings in" in item["title"]
    _r, (item,) = told(wall_row([(0.0, 0.35)]), [], [dict(named, page_id="another floor")])
    assert "does not have there" in item["title"]


@pytest.mark.parametrize("why, bare, door", [
    ("the door stands in the part he does have", (0.0, 0.35), door_row(at_share(0.8))),
    ("across the wall", (0.0, 0.35), door_row(at_share(0.175), way="h")),
    ("beside the wall", (0.0, 0.35), door_row((100 - 12, at_share(0.175)[1]))),
    ("on another page", (0.0, 0.35), door_row(at_share(0.175), page="b")),
])
def test_a_door_that_is_not_in_the_missing_part_changes_nothing(why, bare, door):
    row = wall_row([bare])
    r, (item,) = told(row, [door])
    assert "does not have there" in item["title"] and "3 ft 6 in of it where the architect's plan has no wall" in item["note"], why
    assert r["registration"]["walls_apart"] == row["registration"]["walls_apart"]


def test_what_is_missing_beside_a_door_is_still_named_and_only_that_much():
    _r, (item,) = told(wall_row([(0.0, 0.9)]), [door_row(at_share(0.175))])
    assert "does not have there" in item["title"] and "5 ft" in item["note"] and "9 ft" not in item["note"]
    # a door in a thin partition that runs through a wall he does not draw at all: more is missing than is there
    _r, (item,) = told(wall_row([(0.0, 1.0)], long_in=72.0), [door_row(at_share(0.3, 72.0))])
    assert "does not have there" in item["title"]


def test_a_wall_with_no_known_place_of_its_gaps_or_drawn_elsewhere_stays_as_it_was():
    door = door_row(at_share(0.175))
    old = wall_row([(0.0, 0.35)])
    del old["registration"]["walls_apart"][0]["bare_at"]
    moved = wall_row([(0.0, 0.35)], by_in=[14.0, 0.0])
    for row, title in ((old, "does not have there"), (moved, "has elsewhere")):
        _r, (item,) = told(row, [door])
        assert title in item["title"]


@pytest.mark.parametrize("seed", SEEDS)
def test_the_reading_says_which_part_of_a_wall_is_missing(seed):
    P = I.tower(seed, seed + 1)
    Q = P.copy()
    x, y = P.W * 0.75, P.D * 0.12
    Q.conc = P.conc + [(x, y, x + 10, y + 120.0)]
    _c, rg, used, why = framed(P, Q, seed + 1, P)
    assert used, why
    (g,) = rg["walls_apart"]
    assert abs(sum(b - a for a, b in g["bare_at"]) * 120.0 - g["bare_in"]) <= 2.0 and all(0 <= a < b <= 1 for a, b in g["bare_at"])


# -- which floor ---------------------------------------------------------------

NTH = {1: "1ST", 2: "2ND", 3: "3RD"}


def pg(n, title):
    return {"sheet_number": n, "sheet_title": title, "page_id": n, "file_id": n[0], "file_name": n[0], "page_number": 1, "track": "t"}


def plans(letter, first, floors, word):
    return [pg(f"{letter}-{first + i}.00", f"{NTH.get(f, f'{f}TH')} FLOOR {word}PLAN" if isinstance(f, int) else f"{f} {word}PLAN") for i, f in enumerate(floors)]


@pytest.mark.parametrize("ends", [(), ("ROOF",), ("CELLAR", "ROOF"), ("CELLAR", "ROOF", "BULKHEAD")])
@pytest.mark.parametrize("top", [3, 4, 5])
def test_a_title_copied_from_the_next_floor_pairs_with_no_floor(top, ends):
    floors = [e for e in ends if e == "CELLAR"] + list(range(1, top + 1)) + [e for e in ends if e != "CELLAR"]
    for floor in range(2, top + 1):
        for copied in (floor - 1, floor + 1):
            if copied > top:
                continue
            for letter, first, word in (("P", 200, "SANITARY "), ("S", 100, "FRAMING ")):
                arch, mine = plans("A", 100, floors, ""), plans(letter, first, floors, word)
                it = mine[floors.index(floor)]
                it["sheet_title"] = mine[floors.index(copied)]["sheet_title"]
                if letter == "P":
                    got = SK.pair_by_title_level(mine, arch)
                    bad, why = [a for p, a, _o in got["pairs"] if p is it], [w for p, w in got["refused"] if p is it]
                else:
                    pages = arch + mine
                    got = ST.pair_by_level(pages, series=ST.plan_series(pages, "S"), arch_series=ST.plan_series(pages, "A"))
                    bad, why = [q["a"] for q in got["pairs"] if q["s"] is it], ["refused"]
                assert not bad and why and why[0], (letter, floor, copied, bad)


def test_two_sheets_of_one_floor_say_which_floor_has_none():
    sheets = plans("P", 201, [2, 2], "SANITARY ")                            # which of the two titles is the copy the numbers do not say
    why = K.number_contradicts(sheets, plans("A", 101, [1, 2], ""))
    assert {id(p) for p in sheets} == set(why)
    assert all("Sheets P-201.00 and P-202.00 both say 2ND FLOOR; one title may be wrong" in w for w in why.values())
    assert set(K.number_contradicts(sheets, plans("A", 101, [2], ""))) == {id(p) for p in sheets}      # nor where no floor waits for a sheet
    known = plans("P", 201, [1, 2, 2], "SANITARY ")
    why = K.number_contradicts(known, plans("A", 101, [1, 2, 3], ""))
    assert set(why) == {id(known[2])} and "P-203.00 is 3RD FLOOR, which no other sheet prints" in why[id(known[2])]    # the others do say it here


def test_the_plans_of_what_is_there_today_do_not_climb_with_the_new_ones():
    new = plans("A", 101, [1, 2, 3, 4], "")
    old = [dict(p, sheet_title="EXISTING " + p["sheet_title"]) for p in plans("A", 105, [1, 2, 3, 4], "")]
    assert K.number_contradicts(new + old) == {}


@pytest.mark.parametrize("title, floors", [
    ("2ND FLOOR SOIL, WASTE & VENT PLAN", ("FLOOR_2",)), ("3RD FLOOR GAS PIPING PLAN", ("FLOOR_3",)), ("1ST FLOOR PARTITION PLAN", ("FLOOR_1",)),
    ("2ND FLOOR DIMENSION PLAN", ("FLOOR_2",)), ("4-6TH FLOOR PLAN", ("FLOOR_4", "FLOOR_5", "FLOOR_6")),
    ("4TH-6TH TYPICAL FLOOR PLAN", ("FLOOR_4", "FLOOR_5", "FLOOR_6")), ("SANITARY PLAN - FLOORS 4-6", ("FLOOR_4", "FLOOR_5", "FLOOR_6"))])
def test_an_ordinary_title_is_read(title, floors):
    assert tuple(K.floors_of(title)) == floors


# -- the clash list ------------------------------------------------------------

def concrete(places, sheets, below=()):
    """The list of a building with one concrete wall round each place a riser stands at; `places` {floor: x}, `sheets` [[floors of one sheet]];
    `below`: rows of a sheet of the pipes in the ground."""
    reg = {"usable": True, "dx": 0.0, "dy": 0.0, "ratio": 1.0, "margin": 4.0, "anchors": 5000, "best_peak_anchors": 900, "second_peak_anchors": 100,
           "corners_arch": 1000, "corners_other": 1000, "anchor_fraction": 0.9, "max_in": 0.5, "rms_in": 0.2, "independently_confirmed": True}
    title = lambda g, w: (NTH.get(g[0], f"{g[0]}TH") + (f"-{g[-1]}TH" if len(g) > 1 else "") + f" FLOOR {w}PLAN")      # noqa: E731
    floors = sorted(places)
    A, S = [pg(f"A-{100 + f}.00", title([f], "")) for f in floors], [pg(f"S-{100 + f}.00", title([f], "FRAMING ")) for f in floors]
    P = [pg(f"P-{200 + g[0]}.00", title(g, "SANITARY ")) for g in sheets]
    got = SK.pair_by_title_level(P, A)
    typ, prow, srow = {(id(p), id(a)): f for p, a, f in got["typical"]}, [], []
    assert len(got["pairs"]) == len(floors), got["refused"]
    for p, a, _o in got["pairs"]:
        x = places[next(g for g in sheets if f"P-{200 + g[0]}.00" == p["sheet_number"])[0]]
        tag = {"id": "S-1", "letter": "S", "number": 1, "x": 50.0, "y": 50.0,
               "leaders": [{"tip": (x, 200.0), "stack": {"x": x, "y": 200.0, "r": 3.0, "layers": ["P"], "systems": ["SAN"]}}]}
        prow += SK.stack_rows("t", p, a, [tag], dict(reg), True, [], floors=got["floors"][(id(p), id(a))], typical=typ.get((id(p), id(a))))
    for f, a, s in zip(floors, A, S):
        q = [[places[f] - 4, 150.0], [places[f] + 4, 150.0], [places[f] + 4, 250.0], [places[f] - 4, 250.0]]
        srow.append({"track": "t", "level": f"FLOOR_{f}", "element": "shear_wall", "tag": "SW 1", "label": "SW 1", "s_sheet": ST._page_ref(s),
                     "a_sheet": ST._page_ref(a), "polygon_a": q, "polygon_s": q, "placement": "placed", "registration": dict(reg, wall_check=True, wall_share_best=0.8, wall_share_second=0.1),
                     "attrs": {"material": "concrete", "drawn_as": "at_level"}})
    res = C.check_gated(srow, prow + [dict(r, a_sheet=ST._page_ref(A[0])) for r in below], A + S + P, scales={p["page_id"]: 1.5 for p in A + S + P})
    return res["flags"] + res["within_tolerance"], res


@pytest.mark.parametrize("name, places, sheets, says", [
    ("one floor alone", {1: 200.0, 2: 200.0, 3: 221.0, 4: 200.0, 5: 200.0}, [[1], [2], [3], [4], [5]], "14 in away on floor 3"),
    ("the lowest floor", {1: 221.0, 2: 200.0, 3: 200.0, 4: 200.0}, [[1], [2], [3], [4]], "14 in away on floors 2 to 4"),
    ("at a typical sheet", {1: 200.0, 2: 200.0, 3: 221.0, 4: 221.0, 5: 221.0, 6: 221.0}, [[1], [2], [3, 4, 5, 6]], "14 in away on floors 3 to 6")])
def test_a_riser_at_two_places_in_concrete_keeps_every_flag_and_each_asks_which_is_right(name, places, sheets, says):
    flags, res = concrete(places, sheets)
    assert len({f["level"] for f in flags}) == len(places), res["not_checked"]
    assert all(says in " ".join(f.get("riser_says") or ()) and "ask which is right" in f["riser_says"][0] for f in flags), [f.get("riser_says") for f in flags]


def test_a_riser_at_one_place_in_concrete_is_asked_nothing():
    flags, _res = concrete({1: 200.0, 2: 200.0, 3: 200.0}, [[1], [2], [3]])
    assert flags and not any(f.get("riser_says") for f in flags)


def test_the_sheet_of_the_pipes_in_the_ground_is_named_as_left_out_in_concrete_too():
    row = {"record_type": "pipe_segments", "track": "t", "level": SK.BELOW_SLAB, "plumbing_sheet": "P-100.00", "arch_sheet": "A-101.00",
           "segments": [[100.0, 200.0, 300.0, 200.0, "P"]], "registration": {"usable": True}}
    _flags, res = concrete({1: 200.0, 2: 200.0}, [[1], [2]], [row])
    assert [r["plumbing_sheet"] for r in res["skipped"]] == ["P-100.00"]
