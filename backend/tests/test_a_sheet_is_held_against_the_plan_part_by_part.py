"""A sheet is laid by what it has in common with the plan, and then every part of it is held against the plan's own walls there. On
invented floors with a known truth: a flat drawn elsewhere, or in the other hand, is found with its distance and leaves the rest of the
sheet proven; a right sheet has none; what stands in such a part is compared at no place, and the list says so once."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib import plan_align as AL, plan_clash_parts as CP, plan_parts as PARTS  # noqa: E402
from tests import invented_plans as I  # noqa: E402

SEEDS = [201, 202, 203, 204, 205, 206]


def judged(c):
    return I.judge(c["kind"], c["A"], c["O"], c["els"], c["bods"])


def corner_flat(P):
    """The flat in the corner under the corridor: its box."""
    core = P.core[0]
    return 11.0, core[3] + 31.0, P.W / 2 - 1.0, P.D - 11.0


def with_flat(P, change):
    """The floor with that flat's own partitions and fixtures changed; the shell, the columns and the core stay."""
    x0, y0, x1, y1 = corner_flat(P)
    inside = lambda q: x0 <= min(q[0], q[2]) and max(q[0], q[2]) <= x1 and y0 <= min(q[1], q[3]) and max(q[1], q[3]) <= y1      # noqa: E731
    Q = P.copy()
    Q.walls = [change(q) if inside(q) else q for q in P.walls]
    Q.lines = [change(q) if inside(q) else q for q in P.lines]
    return Q


def at_plan(c, x, y):
    return tuple(float(v) for v in c["fa"](np.array([[x, y]]))[0])


def middle(P):
    x0, y0, x1, y1 = corner_flat(P)
    return (x0 + x1) / 2, (y0 + y1) / 2


# -- the parts of a plumbing sheet --------------------------------------------

@pytest.mark.parametrize("seed", SEEDS)
def test_a_right_sheet_has_no_part_elsewhere(seed):
    P = I.tower(seed, seed + 1)
    c = I.pack("P", P, P, seed)
    rg, used, why = judged(c)
    assert used, why
    parts = rg["parts"]
    assert not parts["elsewhere"] and parts["agree"] >= 0.8
    assert PARTS.part_at(rg, *at_plan(c, *middle(P)))[0] != PARTS.ELSEWHERE
    assert PARTS.part_at(rg, *at_plan(c, -400.0, -400.0))[0] == PARTS.NOTHING_THERE


@pytest.mark.parametrize("by", [(-32.0, 0.0), (24.0, 0.0), (0.0, 26.0)])
@pytest.mark.parametrize("seed", SEEDS)
def test_a_flat_drawn_elsewhere_is_found_with_its_distance_and_the_sheet_stands(seed, by):
    """The walls that run along the way it moved still lie on themselves: a flat with 8 ft of walls across it is found, or, with a few
    short ones only, marked as walls the plan does not have. It is never passed over."""
    P = I.tower(seed, seed + 1)
    Q = with_flat(P, lambda q: (q[0] + by[0], q[1] + by[1], q[2] + by[0], q[3] + by[1]))
    c = I.pack("P", P, Q, seed)
    rg, used, why = judged(c)
    assert used and I.error_in(rg, c["fa"], c["fo"], c["pts"]) <= rg["max_in"] + 0.15, why
    found = rg["parts"]["elsewhere"]
    assert all(g["way"] == "" and np.abs(np.subtract(g["by_in"], by)).max() <= 2.0 for g in found), found
    k = 1 if by[0] else 0
    across = sum(a[2 + k] - a[k] for a, b in zip(P.walls, Q.walls) if a != b)
    if not found and across >= 96:
        x0, y0, x1, y1 = corner_flat(P)
        marks = [PARTS.part_at(rg, *at_plan(c, x, y))[0] for x in np.arange(x0, x1, 25) for y in np.arange(y0, y1, 25)]
        assert across < 200 and marks.count(PARTS.NOT_THE_PLANS) >= 8, (across, marks)


@pytest.mark.parametrize("seed", SEEDS)
def test_a_flat_in_the_other_hand_is_found(seed):
    P = I.tower(seed, seed + 1)
    x0, _y0, x1, _y1 = corner_flat(P)
    c = I.pack("P", P, with_flat(P, lambda q: (x0 + x1 - q[2], q[1], x0 + x1 - q[0], q[3])), seed)
    rg, used, why = judged(c)
    assert used, why
    assert "mirrored left to right" in [g["way"] for g in rg["parts"]["elsewhere"]], rg["parts"]["elsewhere"]


@pytest.mark.parametrize("seed", SEEDS[:3])
def test_a_row_of_units_along_one_wall_is_no_part_of_the_building(seed):
    """The sheet draws the units under the windows and the plan the edge of the balconies outside them: one row, no room moved."""
    P = I.tower(seed, seed + 1)
    x = P.W / 2 + 9.0
    row_at = lambda d: [(x + d + k, 40.0 + 130.0 * n, x + d + k, 130.0 + 130.0 * n) for n in range(4) for k in (0.0, 9.0, 18.0)]      # noqa: E731
    A, Q = P.copy(), P.copy()
    A.lines, Q.lines = P.lines + row_at(40.0), P.lines + row_at(0.0)
    rg, used, why = judged(I.pack("P", A, Q, seed))
    assert used and not rg["parts"]["elsewhere"], (why, rg["parts"]["elsewhere"])


# -- what is done with such a part --------------------------------------------

def moved_sheet(seed=201, by=(-32.0, 0.0)):
    P = I.tower(seed, seed + 1)
    c = I.pack("P", P, with_flat(P, lambda q: (q[0] + by[0], q[1] + by[1], q[2] + by[0], q[3] + by[1])), seed)
    rg, used, why = judged(c)
    assert used and rg["parts"]["elsewhere"], why
    b = rg["parts"]["elsewhere"][0]["box"]
    return P, c, rg, ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)


def row(rg, at, tag, sheet="P-201.00", **kw):
    ref = {"page_id": "a1", "sheet_number": "A-101.00", "sheet_title": "FIRST FLOOR PLAN"}
    return dict({"record_type": "stack", "status": "located", "tag_id": tag, "plumbing_sheet": sheet, "track": "t", "a_sheet": ref, "registration": rg,
                 "footprint_arch": {"type": "circle", "x": at[0], "y": at[1], "r": 3.0}}, **kw)


def test_pipes_in_a_part_drawn_elsewhere_are_held_back_and_said_once():
    P, c, rg, spot = moved_sheet()
    x0, y0 = at_plan(c, 60.0, 60.0)
    assert PARTS.part_at(rg, *spot)[0] == PARTS.ELSEWHERE and PARTS.part_at(rg, x0, y0)[0] != PARTS.ELSEWHERE
    pipes = {**row(rg, spot, None), "record_type": "pipe_segments", "footprint_arch": None,
             "segments": [[*spot, spot[0] + 5, spot[1], "SANITARY"], [x0, y0, x0 + 9, y0, "SANITARY"]]}
    rows, _s, _r, items = CP.hold_apart([row(rg, spot, "V-1"), row(rg, (x0, y0), "V-2"), row(rg, spot, "V-1", "P-101.00"), pipes])
    assert [r["tag_id"] for r in rows if r["record_type"] == "stack"] == ["V-2"]
    assert [len(r["segments"]) for r in rows if r["record_type"] == "pipe_segments"] == [1]
    assert len(items) == 1
    it = items[0]
    assert "about 2 ft 8 in to the left" in it["story"][0] and "P-201" in it["story"][0] and "P-101" in it["story"][0]
    assert it["story"][1] == "It may be drawn on an older plan. Ask which is right."
    assert "V-1" in it["detail"][0]["value"] and "V-2" not in it["detail"][0]["value"] and it["status"] == "plan_difference"
    b = it["crop"]["box"]
    assert b[0] <= spot[0] <= b[2] and b[1] <= spot[1] <= b[3] and it["floors"] == ["1"] and it["counts"]["held_back"] == 3


def test_the_other_readers_say_a_thing_there_is_in_no_room():
    _P, c, rg, spot = moved_sheet()
    why = PARTS.elsewhere_why(rg, *spot, "P-201")
    assert why and "2 ft 8 in" in why and PARTS.elsewhere_why(rg, *at_plan(c, 60.0, 60.0), "P-201") is None
    assert PARTS.elsewhere_why(None, *spot, "P-201") is None and PARTS.elsewhere_why({}, *spot, "P-201") is None


def test_a_part_without_walls_is_said_beside_its_pipes():
    P = I.tower(201, 202)
    c = I.pack("P", P, P, 201)
    rg, _used, _why = judged(c)
    held = next(at for x in range(20, 900, 40) for y in range(20, 500, 40)
                for at in [at_plan(c, float(x), float(y))] if PARTS.part_at(rg, *at)[0] not in (PARTS.NOTHING_THERE, PARTS.NOT_THE_PLANS))
    out = CP.not_held([row(rg, at_plan(c, -400.0, -400.0), "V-9"), row(rg, held, "V-2")])
    assert len(out) == 1 and "P-201 on A-101, 1 of 2" in out[0]["why"] and "draws too little there that the plan has too" in out[0]["why"]


# -- a framing sheet, wall by wall --------------------------------------------

def framed(seed, change=None, inner=None):
    """The floor's own framing over its screened walls; `change` of the core's walls, `inner`: whose walls stand behind it."""
    P = I.tower(seed, seed + 1)
    Q = P.copy()
    Q.conc = change(P) if change else P.conc
    S = I.framing(Q, seed) + I.rects((inner or P).ext + (inner or P).walls)
    c = I.pack("S", P, Q, seed, S=S)
    return P, c, *judged(c)


@pytest.mark.parametrize("seed", SEEDS)
def test_a_right_framing_sheet_has_no_wall_elsewhere(seed):
    _P, _c, rg, used, why = framed(seed)
    assert (used and not rg.get("walls_apart")) or "do not choose this offset" in why, (why, rg.get("walls_apart"))


@pytest.mark.parametrize("by", [9.0, 14.0, 24.0])
@pytest.mark.parametrize("seed", SEEDS)
def test_a_shear_wall_drawn_elsewhere_is_named_with_its_distance(seed, by):
    def one(P):
        w = max(P.conc, key=lambda q: max(q[2] - q[0], q[3] - q[1]))
        d = (by, 0.0) if w[3] - w[1] > w[2] - w[0] else (0.0, by)
        return [(q[0] + d[0], q[1] + d[1], q[2] + d[0], q[3] + d[1]) if q == w else q for q in P.conc]
    _P, _c, rg, used, why = framed(seed, one)
    if not used:
        assert why
        return
    got = rg.get("walls_apart")
    assert got and len(got) == 1 and abs(max(map(abs, got[0]["by_in"])) - by) <= 2.0, got
    items = CP.walls_apart([{"registration": rg, "s_sheet": {"page_id": "s", "sheet_number": "S-101.00"}, "track": "t",
                             "a_sheet": {"page_id": "a", "sheet_number": "A-101.00", "sheet_title": "FIRST FLOOR PLAN"}}] * 3)
    assert len(items) == 1 and items[0]["status"] == "plan_difference" and "S-101" in items[0]["story"][0]


def test_enough_of_those_sheets_are_proven_for_the_test_above_to_say_something():
    n = 0
    for seed in SEEDS:
        P = I.tower(seed, seed + 1)
        w = max(P.conc, key=lambda q: max(q[2] - q[0], q[3] - q[1]))
        d = (14.0, 0.0) if w[3] - w[1] > w[2] - w[0] else (0.0, 14.0)
        n += framed(seed, lambda P: [(q[0] + d[0], q[1] + d[1], q[2] + d[0], q[3] + d[1]) if q == w else q for q in P.conc])[3]
    assert n >= 3, n


@pytest.mark.parametrize("seed", SEEDS)
def test_another_buildings_framing_on_the_same_core_is_not_proven_in_silence(seed):
    P = I.tower(seed, seed + 1)
    R = I.tower(seed + 5000, seed + 5001, xs=P.xg, ys=P.yg, flats=6)
    x0, y0, x1, y1 = P.core[0]
    clear = [q for q in R.walls if q[2] < x0 or q[0] > x1 or q[3] < y0 or q[1] > y1]
    Q = P.copy()
    Q.walls = clear
    extra = sorted(clear, key=lambda q: -max(q[2] - q[0], q[3] - q[1]))[1:5]
    Q.conc = P.conc + [(a, b, max(c, a + 8), max(d, b + 8)) for a, b, c, d in extra]
    c = I.pack("S", P, Q, seed, S=I.framing(Q, seed) + I.rects(Q.ext + Q.walls))
    rg, used, why = judged(c)
    assert not used and why, rg.get("walls_apart")


# -- the sister sheets ---------------------------------------------------------

def open_place(**kw):
    return dict({"usable": False, "refused": "x", "dx": 100.0, "dy": 50.0, "ratio": 1.0, "rotation": 0, "max_in": 0.5, "proven_by": "evidence",
                 "open": {"ppi": 1.5, "hand": None, "lot_in": None, "agree": 0.70, "reach": 1.0}}, **kw)


def sisters(*off, **kw):
    return [dict({"name": f"P-{n}", "dx": 100.0 + d, "dy": 50.0, "ratio": 1.0, "rotation": 0}, **kw) for n, d in enumerate(off)]


def test_two_sisters_at_its_own_place_settle_a_sheet_whose_walls_are_the_plans():
    got = AL.by_sisters(open_place(), sisters(0.0, 1.0))
    assert got["usable"] and got["witness"] == AL.SISTER and (got["dx"], got["dy"]) == (100.0, 50.0) and "open" not in got
    assert "sister sheets" in AL.position_basis(got) and AL.not_proven(got) is None


def test_the_clash_and_the_takeoff_take_a_place_the_sisters_settled():
    """Such a row carries one kind of evidence, no hold-out and no scale check of its own; without its witness it is refused for that."""
    from lib import plan_clash as C, plan_stacks as SK, plan_takeoff_trades as TT
    one = open_place(evidence={"kinds": ["outline"]}, holdout_in=None, scale_check=None)
    got = SK._reg_view(AL.by_sisters(one, sisters(0.0, 1.0)), True, [])
    assert C._floors_problem(got) is None and TT.registration_ok(got) == (True, "")
    for bare in (dict(got, witness=None), dict(got, witness_text=None), dict(got, max_in=None)):
        assert C._floors_problem(bare) and not TT.registration_ok(bare)[0]


@pytest.mark.parametrize("name, rg, places, through", [
    ("one sister", open_place(), sisters(0.0), None),
    ("the same sister twice", open_place(), sisters(0.0) * 2, None),
    ("they lie 3 in away", open_place(), sisters(4.5, 4.5), None),
    ("in another scale", open_place(), sisters(0.0, 0.0, ratio=1.333), None),
    ("turned", open_place(), sisters(0.0, 0.0, rotation=90), None),
    ("another building's walls", open_place(open={"ppi": 1.5, "hand": None, "lot_in": 0.0, "agree": 0.49, "reach": 1.0}), sisters(0.0, 0.0), None),
    ("the same through one", open_place(open={"ppi": 1.5, "hand": None, "lot_in": 0.0, "agree": 0.49, "reach": 1.0}), sisters(0.0), "a sister"),
    ("no lot, through one", open_place(open={"ppi": 1.5, "hand": None, "lot_in": 9.0, "agree": 0.56, "reach": 1.0}), sisters(0.0), "a sister"),
    ("one end of the building", open_place(open={"ppi": 1.5, "hand": None, "lot_in": None, "agree": 0.8, "reach": 0.4}), sisters(0.0, 0.0), None),
    ("either hand", open_place(open={"ppi": 1.5, "hand": "either", "lot_in": None, "agree": 0.8, "reach": 1.0}), sisters(0.0, 0.0), None),
    ("something else is against it", {k: v for k, v in open_place().items() if k != "open"}, sisters(0.0, 0.0), None)])
def test_a_sisters_place_alone_never_proves(name, rg, places, through):
    assert AL.by_sisters(rg, places, through) == rg, name


def test_a_wrong_floor_leaves_no_place_open_to_a_sister_that_its_walls_do_not_hold():
    """Another building on the same grid and core: whatever place it comes nearest, two sisters standing there do not prove it."""
    for seed in SEEDS:
        P = I.tower(seed, seed + 1)
        R = I.tower(seed + 5000, seed + 5001, xs=P.xg, ys=P.yg, flats=6)
        Q = P.copy()
        Q.walls, Q.lines = R.walls, R.lines
        c = I.pack("P", P, Q, seed)
        rg, used, _why = judged(c)
        assert not used
        if rg.get("dx") is not None:
            two = [{"name": n, **{k: rg.get(k) for k in ("dx", "dy", "ratio", "rotation")}} for n in ("P-1", "P-2")]
            got = AL.by_sisters(rg, two)
            assert not got.get("usable") or AL.not_proven(got)


# -- the readers beside the clash list ----------------------------------------

def test_a_stack_in_such_a_part_is_in_no_apartment_and_not_in_the_3d_model():
    from lib import plan_stacks as SK
    from tests import test_a_stack_is_the_pipe_its_tag_points_at as T
    from tests import test_plan_model3d as M3
    tag, _pc = T._located_tag(SK)
    reg = {"dx": 0.0, "dy": 0.0, "usable": True, "ratio": 1.0}
    pages = T._pg("P-204.00", "x"), T._pg("A-103.00", "y")
    asked = []

    def placed(x, y):
        asked.append((x, y))
        return "2A", "inside"
    (plain,) = SK.stack_rows("t", *pages, [tag], reg, True, [], placed=placed)
    x, y = plain["at_arch"]
    assert plain["space"] == "2A" and "drawn_elsewhere" not in plain and len(asked) == 1
    apart = dict(reg, parts={"rows": ["A"], "origin": [x - 50, y - 50], "cell": 100.0, "agree": 0.6, "within_in": 1,
                             "elsewhere": [{"way": "", "by_in": [-32.0, 0.0], "lines_in": 300, "box": [x - 50, y - 50, x + 50, y + 50]}]})
    (moved,) = SK.stack_rows("t", *pages, [tag], apart, True, [], placed=placed)
    assert moved["space"] is None and "2 ft 8 in" in moved["space_how"] and moved["drawn_elsewhere"] == moved["space_how"] and len(asked) == 1

    def mark(_w, _s, stacks, _a):
        stacks[0]["drawn_elsewhere"] = moved["drawn_elsewhere"]
    drawn, held = M3.build(), M3.build(mutate=mark)
    n = lambda m: sum(1 for r in m["refused_detail"] if "2 ft 8 in" in str(r))                                          # noqa: E731
    assert n(drawn) == 0 and n(held) == 1
