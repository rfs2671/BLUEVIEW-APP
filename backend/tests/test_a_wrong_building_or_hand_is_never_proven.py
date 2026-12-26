"""What a proof must be made of, on invented buildings (tests/invented_plans.py): the walls INSIDE a building say which building it
is, which floor plan it was drawn on and which way round; its bays, its names, its dimension strings and its outline do not.

THE PROPERTY of every wrong pair here: it is refused or said to be not proven. Of every right one: it is used, and stands no
further out than the residual it states."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib import plan_align as AL, plan_clash as C, plan_stacks as SK, plan_structural as ST  # noqa: E402
from tests import invented_plans as I  # noqa: E402
from tests import test_the_wall_check_compares_whole_walls as W  # noqa: E402


def result(c):
    rg, used, why = I.judge(c["kind"], c["A"], c["O"], c["els"], c["bods"])
    off = I.error_in(rg, c["fa"], c["fo"], c["pts"]) if rg.get("dx") is not None else None
    return used, why, off, float(rg.get("max_in") or 0.0) * 1.5 / c["fa"].k


def column(P):
    a, b, c, d = P.cols[0]
    return c - a, d - b


# ── the frame is not the building ──────────────────────────────────────────

def another(seed, names, strings):
    """Another building on the same bays: its own core and flats; the grid names, or dimension strings round each plan."""
    P = I.tower(seed, seed + 1, nx=5, ny=3)
    Q = I.tower(seed + 5000, seed + 5001, xs=P.xg, ys=P.yg, size=column(P))
    return I.pack("P", P, Q, seed, truth="wrong", ga=names, go=names, xa=I.dims(P, 60.0) if strings else (),
                  S=I.underlay(Q, seed) + (I.dims(Q, 84.0) if strings else []))


@pytest.mark.parametrize("seed,names,strings", [(9017, False, True), (9219, False, True), (17, True, False)])
def test_another_building_on_the_same_bays_is_not_proven(seed, names, strings):
    """A dimension string outside the building made its outer walls 'inner walls', and names counted beside columns."""
    used, why, _off, _said = result(another(seed, names, strings))
    assert not used, why


def test_the_right_plan_with_dimension_strings_is_proven():
    P = I.tower(9017, 9018, nx=5, ny=3)
    used, why, off, said = result(I.pack("P", P, P, 9017, xa=I.dims(P, 60.0), S=I.underlay(P, 9017) + I.dims(P, 84.0)))
    assert used and off <= said + 0.15, why


def test_names_and_columns_are_one_frame():
    assert not AL.enough_kinds({"grid", "columns"}) and not AL.enough_kinds({"grid", "outline", "corners"})
    assert AL.enough_kinds({"grid", "walls"})
    # two floors of one building share no wall for certain: the frame lays one on the other
    assert AL.enough_kinds({"columns", "outline"}, floors=True) and not AL.enough_kinds({"grid", "columns"}, floors=True)


def test_two_floors_of_one_building_are_laid_on_each_other_by_the_frame():
    P, Q = I.tower(17, 18, nx=5, ny=3), I.tower(17, 717, nx=5, ny=3)
    c = I.pack("P", P, Q, 17, S=Q.arch())
    c["A"]["pt_per_in"] = c["O"]["pt_per_in"] = 1.5
    got = AL.checked_shift(c["A"], c["O"], census=I.PS.register_offset, floors=True)
    assert got["usable"] and got["independently_confirmed"], got
    assert I.error_in(got, c["fa"], c["fo"], c["pts"]) < 0.5


# ── which way round ────────────────────────────────────────────────────────

def test_the_opposite_hand_of_a_symmetrical_frame_is_not_proven():
    P = I.symmetric(17, 18, nx=5)
    used, why, _off, _said = result(I.pack("P", P, P.map(lambda S: I.flip(S, P.W)), 17, truth="wrong"))
    assert not used and "opposite hand" in why, why


def mirror_like(seed):
    """Two floors of a building whose frame and core are the same from both sides, each with its own rooms."""
    P, Q = I.symmetric(seed, seed + 1, nx=5), I.symmetric(seed, seed + 700, nx=5)
    c = I.pack("P", P, Q, seed, S=Q.arch())
    c["A"]["pt_per_in"] = c["O"]["pt_per_in"] = 1.5
    return c


@pytest.mark.parametrize("seed", [17, 18, 19])
def test_a_floor_of_a_building_alike_from_both_sides_stands_in_the_picture_and_is_not_called_proven(seed):
    """The second floor was left out of the 3D building: "489 anchors as drawn, 492 when it is mirrored". One set draws its floors one way
    round; nothing measured may stand on it."""
    c = mirror_like(seed)
    door = dict(census=I.PS.register_offset, floors=True)
    plain = AL.checked_shift(c["A"], c["O"], **door)
    assert not plain["usable"] and "which way round" in plain["refused"], plain
    assert not AL.proven_shift(c["A"], c["O"], **door)["usable"]
    seen = AL.checked_shift(c["A"], c["O"], picture=True, **door)
    assert seen["usable"] and "which way round" in AL.not_proven(seen), seen
    assert I.error_in(seen, c["fa"], c["fo"], c["pts"]) < 0.5
    assert not AL.proven_shift(c["A"], c["O"], picture=True, **door)["usable"]


def test_a_plan_that_fits_clearly_better_in_a_mirror_stays_out_of_the_picture():
    P = I.tower(17, 18, nx=5, ny=3)
    c = I.pack("P", P, P.map(lambda S: I.flip(S, P.W)), 17, truth="wrong")
    assert not AL.checked_shift(c["A"], c["O"], census=I.PS.register_offset, floors=True, picture=True)["usable"]


@pytest.mark.parametrize("how", ["mirror", "turn"])
def test_one_wall_on_one_side_tells_the_structures_hand_and_turn(how):
    """Frame and core are the same both ways; ten feet of concrete stand on one side only."""
    P = I.symmetric(17, 18, nx=5)
    P.conc.append((60.0, P.core[0][1] - 80, 180.0, P.core[0][1] - 70))
    els = lambda f: I.elements(I.Paper(P.W, P.D, "1/4", (260.0, 280.0)), f(P.conc), f(P.cols))      # noqa: E731
    bods = I.bodies(I.Paper(P.W, P.D, "1/4", (260.0, 280.0)), P)
    here = {"usable": True, "dx": 0.0, "dy": 0.0, "independently_confirmed": True}
    assert ST.wall_check(els(lambda S: S), {"bodies": bods}, here)["ok"]
    other = (lambda S: I.flip(S, P.W)) if how == "mirror" else (lambda S: I.flipy(I.flip(S, P.W), P.D))
    got = ST.wall_check(els(other), {"bodies": bods}, here)
    assert not got["ok"] and ("opposite hand" if how == "mirror" else "turned half round") in got["why"], got


# ── a frame that is longer than the plan ───────────────────────────────────

def test_columns_outside_everything_the_plan_walls_in_refuse_the_sheet():
    cols = [W.rect(x, y, x + 16, y + 24) for x in (100, 340, 610, 780) for y in (120, 420)]
    more = [W.rect(x, y, x + 16, y + 24) for x in (1000, 1220) for y in (120, 420)]
    arch = {"bodies": W.bodies(W.WALLS, cols)}
    assert W.check(W.elements(W.WALLS) + W.elements(cols, "column"), arch, W.fit(("corners",)))["ok"]
    got = W.check(W.elements(W.WALLS) + W.elements(cols + more, "column"), arch, W.fit(("corners",)))
    assert not got["ok"] and "outside everything" in got["why"], got


# ── a column is a column on any layer ──────────────────────────────────────

@pytest.mark.parametrize("off", [6.0, 36.0, 120.0, 240.0])
def test_columns_drawn_on_the_wall_layer_do_not_vouch_for_a_moved_core(off):
    """12x24 columns on the layer of the walls: in place they hid shear walls that stand in nothing."""
    cols = [W.rect(x, y, x + 24, y + 12) for x in (150, 300, 600, 700, 900) for y in (160, 240, 380, 520)]
    core = [[[x + off * W.PPI, y] for x, y in p] for p in W.WALLS]
    reg = {"usable": True, "dx": 0.0, "dy": 0.0, "second_peak": [300.0, 0.0], "independently_confirmed": True}
    for kind in ("shear_wall", "column"):
        arch = {"bodies": W.bodies(W.WALLS, cols)}
        assert W.check(W.elements(W.WALLS) + W.elements(cols, kind), arch, reg)["ok"]
        got = W.check(W.elements(core) + W.elements(cols, kind), arch, reg)
        assert not got["ok"], (kind, got)


# ── a part that fits in two places, and a sheet that is stretched ──────────

def test_a_sheet_of_one_of_two_like_floors_on_a_page_is_not_put_on_either():
    P = I.tower(17, 18, nx=5, ny=3)
    A = I.revise(P, 17, 0.6)
    used, why, _off, _said = result(I.pack("P", A, P, 17, xa=I.move(I.revise(P, 22, 0.15).arch(), P.W + 160.0), sa="1/8", so="1/8"))
    assert not used, why


def test_three_of_five_like_houses_revised_since_are_not_put_on_the_next_three():
    P = I.row_houses(118, 5)
    A = I.row_houses(118, 5, revise_i={0, 1, 2}, share=0.7)
    used, why, off, _said = result(I.pack("P", A, P, 118, box=(-3, -4, 731.0, 604.0), pts=[(0, 0), (720.0, 600.0)]))
    assert not used or off < 1, why


@pytest.mark.parametrize("across", [True, False])
@pytest.mark.parametrize("e", [0.003, -0.005])
def test_a_sheet_stretched_one_way_states_its_worst_point_or_is_refused(across, e):
    P = I.tower(219, 220, nx=6, ny=3)
    used, why, off, said = result(I.pack("P", P, P, 219, sx=e if across else 0.0, sy=0.0 if across else e))
    assert not used or off <= said + 0.15, (off, said)
    assert used or "in one direction" in why, why


def test_a_position_nothing_decides_says_nothing_of_the_scale(monkeypatch):
    """Laid where the evidence does not choose, a sheet's lines run away from the plan's because the place is wrong."""
    monkeypatch.setattr(AL, "_drift_why", lambda d: "OFF SCALE")
    c = another(17, True, False)
    rg = AL.align(c["A"], c["O"], ppi_arch=c["A"]["pt_per_in"], ppi_other=c["O"]["pt_per_in"])
    assert not rg["usable"] and "do not agree on one placement" in rg["refused"] and "OFF SCALE" not in rg["refused"], rg["refused"]


def test_a_sheet_whose_two_ends_meet_the_plan_is_not_called_off_scale():
    """A lot line at each side stays on the plan's: the pavers between, set out again, say nothing of the scale."""
    P = I.tower(17, 18, nx=5, flats=2, fix=0.0)
    P.walls = P.walls[-2:]
    b = (14.0, 14.0, P.W - 14, P.D - 14)
    tiles = lambda o: [(x, b[1], x, b[3]) for x in np.arange(b[0] + o, b[2], 24.0)] + [(b[0], y, b[2], y) for y in np.arange(b[1] + o, b[3], 24.0)]   # noqa: E731
    used, why, off, said = result(I.pack("P", P, P, 17, S=I.underlay(P, 17, pipes=12) + tiles(0.0), xa=tiles(12.0)))
    assert used and off <= said + 0.15, why


# ── the lot as a witness ───────────────────────────────────────────────────

@pytest.mark.parametrize("lot,ok", [((40, 95, 900, 700), True), ((40, 40, 860, 520), False), (None, False)])
def test_a_lot_both_sheets_draw_vouches_for_walls_that_gave_the_offset(lot, ok):
    """It runs along the walls on one side and clear of them on another; a frame at one distance all round is no lot."""
    reg = W.fit(("outline", "walls"), lot=lot and {"box": [float(v) for v in lot], "off_in": 0.1, "ppi": W.PPI})
    got = W.check(W.elements(W.WALLS), {"bodies": W.bodies(W.WALLS)}, reg)
    assert got["ok"] is ok, got
    assert not ok or got["witness"] == AL.LOT
    # the lot says where the sheet lies, not whose structure is drawn on it: with the plan's walls unread nothing says that
    unread = W.check(W.elements(W.WALLS), {"bodies": W.bodies([], why="no wall legend")}, reg)
    assert not unread["ok"] and (not ok or "no wall legend" in unread["why"]), unread
    if ok:
        rg = ST.with_wall_check(dict(reg), got)
        assert AL.not_proven(rg) is None and C._wall_problem(rg) is None and "by the lot" in AL.position_basis(rg)


@pytest.mark.parametrize("kinds", [("outline", "walls"), ("corners", "outline", "walls")])
@pytest.mark.parametrize("by,ok", [(0, True), (30, False)])
def test_with_a_lot_the_engineers_bare_walls_may_stand_inside_the_architects_finished_ones(by, ok, kinds):
    """Every wall stands 4 in further out on the plan, as a finished wall does. No one shift undoes that, and the walls alone name a place
    a few inches off; the lot says where the sheet goes. Walls that stand together 30 in away are another plan's all the same."""
    out = [(-4, 0), (4, 0), (4, 0), (0, -4), (0, 4), (0, 4)]
    drawn = [[[x + (dx + by) * W.PPI, y + dy * W.PPI] for x, y in p] for p, (dx, dy) in zip(W.WALLS, out)]
    lot = {"box": [40.0, 95.0, 900.0, 700.0], "off_in": 0.1, "ppi": W.PPI}
    got = W.check(W.elements(W.WALLS), {"bodies": W.bodies(drawn)}, W.fit(kinds, lot=lot, second=(by * W.PPI or 300.0, 0.0)))
    assert got["ok"] is ok and not (ok and got["doubt_in"]), got
    assert not W.check(W.elements(W.WALLS), {"bodies": W.bodies(drawn)}, W.fit(("columns", "corners")))["ok"]


def test_the_lot_is_read_from_both_sheets():
    house = I.rects([(110, 105, 700, 115), (110, 500, 700, 510), (110, 115, 120, 500), (690, 115, 700, 500)])
    lot = I.rect((50, 100, 1250, 700))
    f = lambda S, at: AL.Features(I.sheet(I.Paper(1300, 800, "1/4", at), S, "x"), 1.5)     # noqa: E731
    a, o = f(house + lot, (100.0, 100.0)), f(house + lot, (160.0, 130.0))
    got = AL.lot_agrees(a, o, np.array([40.0, 20.0]))
    assert got["off_in"] < 0.05 and np.allclose(np.subtract(got["box"][2:], got["box"][:2]), (1200, 600), atol=0.1)
    assert AL.lot_agrees(a, o, np.array([50.0, 20.0]))["off_in"] == pytest.approx(10.0, abs=0.05)
    other = AL.lot_agrees(a, f(house + I.rect((50, 100, 1250, 720)), (100.0, 100.0)), np.zeros(2))
    assert other is None or other["box"][2] - other["box"][0] < 1000            # a lot of another size is not this one


# ── a stored structure row ─────────────────────────────────────────────────

def test_a_structure_row_that_stored_its_shares_and_no_verdict_is_not_proven():
    """The older count kept two shares. They pass today's words and say nothing of today's rules."""
    old = {"usable": True, "dx": 1.0, "dy": 1.0, "wall_share_best": 0.7, "wall_share_second": 0.2}
    assert AL.not_proven(old) == AL.PROOF_NOT_RECORDED and C._wall_problem(old) == AL.PROOF_NOT_RECORDED
    assert "run the pass again" in AL.position_basis(old)
    new = dict(old, wall_check=True)
    assert AL.not_proven(new) is None and C._wall_problem(new) is None


# ── which plan a sheet is compared with ────────────────────────────────────

def pages(letter, titles, first=0, series=""):
    return [{"sheet_number": f"{letter}-{series}{n:0{3 - len(series)}d}.00", "sheet_title": t} for n, t in enumerate(titles, first)]


def paired(others, arch):
    got = SK.pair_by_title_level(others, arch)
    f = lambda rows: {p["sheet_number"]: a["sheet_number"] for p, a, *_ in rows}      # noqa: E731
    return f(got["pairs"]), f(got["below_slab"]), {p["sheet_number"]: w for p, w in got["refused"]}


ARCH = pages("A", ["CELLAR FLOOR PLAN", "1ST FLOOR PLAN", "2ND FLOOR PLAN", "3RD-5TH FLOOR PLAN", "6TH FLOOR PLAN", "7TH FLOOR PLAN", "ROOF & BULKHEAD PLAN"], 1)
PIPES = pages("P", ["CELLAR FLOOR SANITARY PLAN"] + [f"{n} FLOOR SANITARY PLAN" for n in ("1ST", "2ND", "3RD", "4TH", "5TH", "6TH", "7TH")] + ["ROOF SANITARY PLAN", "BULKHEAD SANITARY PLAN"], 1, "2")


def test_a_series_that_runs_away_by_the_sheets_the_architect_saved_is_paired():
    pairs, _below, refused = paired(PIPES, ARCH)
    # the typical plan "3RD-5TH FLOOR PLAN" is the plan of each floor it names (ruling 2026-12-17)
    assert pairs == {"P-201.00": "A-001.00", "P-202.00": "A-002.00", "P-203.00": "A-003.00",
                     "P-204.00": "A-004.00", "P-205.00": "A-004.00", "P-206.00": "A-004.00", "P-207.00": "A-005.00", "P-208.00": "A-006.00",
                     "P-209.00": "A-007.00", "P-210.00": "A-007.00"}
    assert refused == {}


REG = {"usable": True, "margin": 4.0, "anchors": 5000, "best_peak_anchors": 900, "second_peak_anchors": 100, "corners_arch": 1000, "corners_other": 1000,
       "anchor_fraction": 0.9, "max_in": 1.0, "rms_in": 0.5, "wall_share_best": 0.5, "wall_share_second": 0.1, "wall_check": True,
       "independently_confirmed": True}


def gates(others, arch, pairs):
    """What each clash gate says of the pairs the pairing made, as (steel, concrete) reasons of the refused plumbing pairs."""
    from lib import plan_clash_concrete as X
    book = [dict(p, page_id=p["sheet_number"]) for p in others + arch]
    of = {p["sheet_number"]: p for p in book}
    rows = [{"record_type": "stack", "track": "t", "tag_id": "S-1", "plumbing_page_id": p, "plumbing_sheet": p, "a_sheet": of[a],
             "footprint_arch": {"type": "circle", "x": 9.0, "y": 9.0, "r": 3.0}, "registration": dict(REG)} for p, a in pairs.items()]
    both = (C.pair_gate([], rows, book), X.gate([], rows, [], book))
    return [{r["plumbing_sheet"]: r["reason"] for r in g["refused"]} for g in both]


def test_the_clash_gates_count_the_series_as_the_pairing_did():
    """The upper floors were paired and then dropped: "pairs at +2 in the series; the track's offset is +1"."""
    pairs, _below, _refused = paired(PIPES, ARCH)
    assert gates(PIPES, ARCH, pairs) == [{}, {}]
    # one roof and bulkhead sheet at the end of a series that holds everywhere else
    arch = pages("A", ["FIRST FLOOR PLAN", "SECOND FLOOR PLAN", "THIRD FLOOR PLAN", "ROOF AND BULKHEAD PLAN"], 0, "1")
    pipes = pages("P", [f"{n} SANITARY PLAN" for n in ("FIRST FLOOR", "SECOND FLOOR", "THIRD FLOOR", "ROOF", "BULKHEAD")], 1, "2")
    pairs, _below, refused = paired(pipes, arch)
    assert pairs["P-204.00"] == pairs["P-205.00"] == "A-103.00" and not refused and gates(pipes, arch, pairs) == [{}, {}]
    # a floor two sheets claim, and no level that waits for one of them, is held back by both
    odd = dict(pairs, **{"P-209.00": "A-101.00"})
    more = pipes + [{"sheet_number": "P-209.00", "sheet_title": "SECOND FLOOR SANITARY PLAN"}]
    assert all("P-202.00 and P-209.00 both say 2ND FLOOR; one title may be wrong" in g[n] for g in gates(more, arch, odd) for n in ("P-202.00", "P-209.00"))


def test_a_series_that_no_count_explains_is_still_refused():
    odd = [dict(p, sheet_number="P-215.00") if p["sheet_number"] == "P-208.00" else p for p in PIPES]
    pairs, _below, refused = paired(odd, ARCH)
    assert "P-215.00" not in pairs and "P-215.00" in refused


def test_a_roof_plan_that_shows_the_bulkhead_too_is_the_plan_of_the_roof():
    arch = pages("A", ["FIRST FLOOR PLAN", "SECOND FLOOR PLAN", "THIRD FLOOR PLAN", "ROOF & BULKHEAD PLAN"], 0, "1")
    pipes = pages("P", ["FIRST FLOOR SANITARY PLAN", "SECOND FLOOR SANITARY PLAN", "THIRD FLOOR SANITARY PLAN", "ROOF SANITARY PLAN"], 1, "2")
    assert paired(pipes, arch)[0]["P-204.00"] == "A-103.00"


@pytest.mark.parametrize("title,plan", [
    ("CELLAR FLOOR SANITARY PLAN UNDERGROUND", "A-001.00"), ("UNDERGROUND SANITARY PLAN", "A-001.00"), ("FIRST UNDERGROUND FLOOR SANITARY PLAN", "A-002.00")])
def test_pipes_under_a_slab_go_to_the_storey_that_stands_on_it(title, plan):
    p = {"sheet_number": "P-200.00", "sheet_title": title}
    assert paired([p], ARCH)[1] == {"P-200.00": plan}
    # a set that draws nothing under the first floor: that is the slab on the ground
    if "CELLAR" not in title:
        assert paired([p], ARCH[1:])[1] == {"P-200.00": "A-002.00"}
    else:
        assert paired([p], ARCH[1:])[1] == {}


def test_what_is_said_of_a_below_slab_plan_is_true_with_a_cellar_too():
    assert "no cellar" not in C.BELOW_SLAB_NOTE and "not a storey" in C.BELOW_SLAB_NOTE
