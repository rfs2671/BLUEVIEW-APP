"""What a placement must also survive: a sheet that runs off scale or askew, two plans on one paper, one of two like stairs,
another floor on the same columns, one frame counted as several proofs, a wall read as the box around its three legs.

Generated geometry only. THE PROPERTY: a pair that is used is never further out than the residual it states."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib import plan_align as AL  # noqa: E402
from lib import plan_clash_concrete as CC  # noqa: E402
from lib import plan_registration_confidence as RC  # noqa: E402
from lib import plan_sheet as PS  # noqa: E402
from lib import plan_structural as ST  # noqa: E402
from tests import test_the_wall_check_compares_whole_walls as W  # noqa: E402
from tests.test_sheets_are_laid_over_each_other_at_any_scale import Building, _box, sheet, true_error_in  # noqa: E402


def laid(A, S, census=PS.register_offset, ppi=1.5, other_ppi=None):
    A["pt_per_in"], S["pt_per_in"] = ppi, other_ppi or ppi
    return AL.register_sheets(A, S, census=census)


# ── a sheet that runs away from the plan towards its edges ─────────────────

@pytest.mark.parametrize("stretch,skew", [(1.002, 0), (0.997, 0), (1.004, 0), (0.994, 0), (1, .06), (1, .15), (1, .2), (1, .3)])
@pytest.mark.parametrize("seed", [1, 4])
def test_a_sheet_off_scale_or_askew_states_its_worst_point_or_is_refused(seed, stretch, skew):
    b = Building(seed)
    A, pa = sheet(b.arch_inches(), 1.5)
    S, ps = sheet([tuple(v * stretch for v in s) for s in b.struct_inches()], 1.5, (440.0, 140.0), skew=skew)
    got = laid(A, S)
    if got["usable"]:
        # `max_in` is kept in inches of a 1/4" sheet: at this scale those are real inches
        assert true_error_in(got, pa[:8], ps[:8], 1.5) <= got["max_in"] + 0.35, got.get("drift")


@pytest.mark.parametrize("skew", [.2, .3])
def test_a_skew_that_leaves_no_straight_line_is_still_seen(skew):
    """Turned by a little more, none of its lines reads as straight across, and the evidence says nothing at all."""
    b = Building(1)
    A, pa = sheet(b.arch_inches(), 1.5)
    S, ps = sheet(b.struct_inches(), 1.5, (440.0, 140.0), skew=skew)
    d = (ps - pa[:len(ps)])[:8].mean(0)
    got = laid(A, S, census=lambda a, o: {"usable": True, "dx": float(d[0]), "dy": float(d[1]), "max_in": 0.9, "anchor_fraction": 0.2})
    assert not got["usable"] and "skewed" in got["refused"]


# ── two plans on one paper ─────────────────────────────────────────────────

def test_a_second_plan_at_another_spacing_refuses_the_sheet():
    """Two floors on one paper: the architect leaves 25 ft between them, the engineer 30."""
    low, up = Building(3), Building(8)
    both = lambda f, gap: f(low) + [(x0, y0 + low.D + gap, x1, y1 + low.D + gap) for x0, y0, x1, y1 in f(up)]  # noqa: E731
    A, pa = sheet(both(Building.arch_inches, 300), 1.0)
    for gap, used in ((360, False), (300, True)):
        S, ps = sheet(both(Building.struct_inches, gap), 1.0, (140.0, 160.0))
        d = (ps[:8] - pa[:8]).mean(0)
        got = laid(dict(A), S, census=lambda a, o: {"usable": True, "dx": float(d[0]), "dy": float(d[1]), "max_in": 0.5}, ppi=1.0)
        assert got["usable"] is used, got.get("refused")
        assert used or "another drawing" in got["refused"]


# ── one of two like stairs ─────────────────────────────────────────────────

def _stair(x, y):
    out = _box(x, y, x + 100, y + 210) + _box(x + 8, y + 8, x + 92, y + 202)
    return out + [(x + 8, y + 40 + 11 * i, x + 92, y + 40 + 11 * i) for i in range(12)]


def test_a_sheet_of_one_of_two_like_stairs_is_not_put_on_either():
    r = np.random.default_rng(3)
    rooms = []
    for _ in range(16):
        x, y = float(r.uniform(150, 900)), float(r.uniform(20, 480))
        rooms += [(x, y, x + 120, y), (x, y + 5, x + 120, y + 5)]
    shell = _box(0, 0, 1100, 620) + _box(8, 8, 1092, 612)
    A, _ = sheet(shell + rooms + _stair(30, 100) + _stair(970, 330), 1.5)
    S, _ = sheet(_stair(970, 330) + [(960, 440, 1080, 440)], 1.5)
    for at in ((30, 100), (970, 330)):                 # whichever of the two the count of corners picks
        a0 = np.asarray(A["segs"]).reshape(-1, 2).min(0)
        s0 = np.asarray(S["segs"]).reshape(-1, 2).min(0)
        d = s0 - (a0 + np.array([at[0] - 10 * (at[0] == 970), at[1]]) * 1.5)
        got = laid(dict(A), dict(S), census=lambda a, o: {"usable": True, "dx": float(d[0]), "dy": float(d[1]), "max_in": 0.5})
        assert not got["usable"], got


# ── what is no second proof ────────────────────────────────────────────────

@pytest.mark.parametrize("kinds,ok", [
    ({"outline", "corners"}, False), ({"columns", "corners"}, False), ({"columns", "outline", "corners"}, False),
    ({"walls"}, False), ({"walls", "corners"}, True), ({"columns", "walls"}, True), ({"grid", "columns"}, False), ({"grid", "walls"}, True)])
def test_one_frame_counted_several_ways_is_one_proof(kinds, ok):
    """Every floor, and the building beside it on the same grid, has these columns, this outline and their corners."""
    assert AL.enough_kinds(kinds) is ok
    got = RC.confidence({"proven_by": "evidence", "usable": True, "holdout_in": 0.2, "scale_check": 0.0, "evidence": {"kinds": sorted(kinds)}}, 0, 0)
    assert got["confident"] is ok, got


def another_core(seed):
    """(plan, structure): the same frame and outline, the core at one end of the plan and at the other of the structure."""
    b, other = Building(seed), Building(seed)

    def shell_and_core(x, y):
        return (_box(0, 0, b.W, b.D) + _box(8, 8, b.W - 8, b.D - 8)
                + _box(x, y, x + 200, y + 110) + _box(x + 8, y + 8, x + 192, y + 102))
    b.walls, other.walls = shell_and_core(60.0, 60.0), shell_and_core(b.W - 280, b.D - 190)
    return sheet(b.arch_inches(), 1.5)[0], sheet(other.struct_inches(), 1.5)[0]


@pytest.mark.parametrize("seed", [1, 2, 3, 5])
def test_another_floor_on_the_same_columns_is_not_proven(seed):
    """A column's own sides stand on the plan's too: they are that column again, never a wall that agrees as well."""
    A, S = another_core(seed)
    got = laid(A, S)
    assert not got["usable"] or AL.not_proven(got), got.get("confirmation")


def test_columns_alone_do_not_say_which_floor():
    cols = [W.rect(x, y, x + 16, y + 16) for x in (100, 340, 610) for y in (120, 420, 700)]
    reg = {"usable": True, "dx": 0.0, "dy": 0.0, "second_peak": [300.0, 0.0], "independently_confirmed": False}
    got = W.check(W.elements(cols, "column"), {"bodies": W.bodies([], cols)}, reg)
    assert not got["ok"] and "every floor" in got["why"]
    # placed by names or walls, the columns are a second reading
    assert W.check(W.elements(cols, "column"), {"bodies": W.bodies([], cols)}, W.fit(("grid", "walls")))["ok"]


def test_walls_that_stand_in_nothing_are_not_hidden_by_the_columns():
    cols = [W.rect(x, y, x + 24, y + 24) for x in (100, 340, 610, 900) for y in (120, 420, 700, 900)]
    far = [[[x + 900.0, y + 50.0] for x, y in p] for p in W.WALLS]
    els = W.elements(W.WALLS) + W.elements(cols, "column")
    reg = {"usable": True, "dx": 0.0, "dy": 0.0, "second_peak": [300.0, 0.0], "independently_confirmed": True}
    got = W.check(els, {"bodies": W.bodies(far, cols)}, reg)
    assert not got["ok"] and "structure's walls stand" in got["why"]
    assert W.check(els, {"bodies": W.bodies(W.WALLS, cols)}, reg)["ok"]


def test_the_next_floor_does_not_overrule_walls_that_stand_elsewhere():
    """The walls hold a place 6 inches off clearly better than this one: the floor beside it cannot vouch for this one."""
    six = [[[x + 6 * W.PPI, y] for x, y in p] for p in W.WALLS]
    some = six + [W.h(100, 100, 500)]
    got = W.check(W.elements(W.WALLS), {"bodies": W.bodies(some), **W.put(0, 0)}, W.fit())
    assert not got["ok"] and got.get("witness") is None


# ── a placement the count got wrong ────────────────────────────────────────

def test_a_contradicted_count_is_asked_where_the_drawings_put_the_sheet():
    b = Building(2)
    A, pa = sheet(b.arch_inches(), 1.5)
    S, ps = sheet(b.struct_inches(), 1.5, (440.0, 140.0))
    got = laid(A, S, census=lambda a, o: {"usable": True, "dx": 410.0, "dy": -60.0, "max_in": 0.5, "anchor_fraction": 0.2})
    assert got["usable"] and got["proven_by"] == "evidence" and true_error_in(got, pa[:16], ps[:16], 1.5) < 0.5
    assert AL.not_proven(got) is None and "independently_confirmed" not in got       # nothing said of the count's own offset is left


def test_five_sixteenths_is_a_scale_plans_are_drawn_at():
    b = Building(2)
    A, pa = sheet(b.arch_inches(), 1.5)
    S, ps = sheet(b.struct_inches(), 1.875, (150.0, 260.0))
    got = AL.align(A, S, ppi_arch=1.5)
    assert got["usable"] and true_error_in(got, pa[:16], ps[:16], 1.5) < 0.5


@pytest.mark.parametrize("ppi", [0.75, 1.125, 2.25])
def test_the_residual_is_in_one_unit_whoever_placed_the_sheet(ppi):
    """Every reader takes a stored residual for inches of a 1/4" sheet and scales it by the plan's own scale."""
    b = Building(8)
    A, _ = sheet(b.arch_inches(), ppi)
    S, _ = sheet(b.struct_inches(), 1.5, (150.0, 260.0))
    for i, s in enumerate(S["segs"]):                       # a third of an inch of drawing noise, in real inches
        S["segs"][i] = tuple(v + 0.35 * 1.5 * (-1) ** (i // 4) for v in s)
    S["corners"] = PS.corners(S["segs"])
    got = AL.align(A, S, ppi_arch=ppi, ppi_other=1.5, walls_follow=True)
    assert got["usable"], got["refused"]
    a, o = AL._features(A, ppi, 0), AL._features(S, 1.5, 0)
    real = AL._widened(AL.worst_in(AL.read_placement(a, o, np.array([got["dx"], got["dy"]]) / ppi)), got["drift"])
    assert real > 0.3 and got["max_in"] * PS.PT_PER_INCH / ppi == pytest.approx(real, rel=0.05)
    view = {k: got[k] for k in ("max_in", "rms_in")}
    assert CC._scaled_residual(view, dict(view, max_in=0.0), ppi)["p_to_a_max_in"] == pytest.approx(real, rel=0.05)


# ── a wall is its legs ─────────────────────────────────────────────────────

U = [(0, 0), (120, 0), (120, 96), (110, 96), (110, 10), (10, 10), (10, 96), (0, 96)]


def test_a_u_shaped_wall_is_three_walls_and_a_plain_one_is_one():
    legs = ST.legs_of(U)
    area = sum((x1 - x0) * (y1 - y0) for x0, y0, x1, y1 in legs)
    assert len(legs) == 3 and area == 120 * 10 + 2 * 86 * 10
    assert all(min(x1 - x0, y1 - y0) == 10 for x0, y0, x1, y1 in legs)
    assert [tuple(map(float, q)) for q in ST.legs_of([(0, 0), (80, 0), (80, 8), (0, 8)])] == [(0.0, 0.0, 80.0, 8.0)]


def test_a_joined_wall_is_counted_once():
    from lib import plan_takeoff_trades as TT
    from tests import test_clash_pairs_runs_sensitivity as T
    row = next(r for r in T.srows() if r["element"] == "shear_wall")
    row = dict(row, record_type="structure", attrs=dict(row.get("attrs") or {}))
    legs = [dict(row, attrs=dict(row["attrs"], leg=n, legs=3)) for n in (1, 2, 3)]
    one = TT.structure_lines([row], {}, [])
    assert len(one.lines) + len(one.refused) == 1 and TT.structure_lines(legs, {}, []) == one


def test_a_wall_round_a_shaft_is_read_as_its_legs_at_the_sheets_own_scale():
    """A closed U drawn at 3/16" = 1'-0": three 10 in walls, not one wall as thick as the shaft is deep."""
    from tests.test_structure_is_read_in_the_architects_frame import _d, _Page
    ppi = 1.125
    pts = [(600 + x * ppi, 400 + y * ppi) for x, y in U]
    page = _Page([_d([("l", pts[i], pts[(i + 1) % len(pts)]) for i in range(len(pts))], "S-WALL")], [])
    got = [e for e in ST.read_elements(page, ppi)["elements"] if "wall" in e["element"]]
    assert sorted((e["attrs"]["thickness_in"], e["attrs"]["length_in"]) for e in got) == [(10.0, 86.0), (10.0, 86.0), (10.0, 120.0)]
    assert [e["attrs"]["leg"] for e in got] == [1, 2, 3] and {e["attrs"]["legs"] for e in got} == {3}
    assert not any("leg" in e["attrs"] for e in ST.read_elements(_Page([_d(
        [("l", (600, 400), (700, 400)), ("l", (700, 400), (700, 410)), ("l", (700, 410), (600, 410)), ("l", (600, 410), (600, 400))],
        "S-WALL")], []), ppi)["elements"])
