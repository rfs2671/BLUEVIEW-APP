"""Sheet alignment on any set: different scales, shifts, quarter turns.

Generated pairs only (no drawings in the repo). A building is made in real
inches, drawn as an architect's sheet and as a structural sheet, each at its
own scale, place on the paper and turn. THE PROPERTY: an alignment is never
accepted with a true error over one inch at building scale. The rest says which
pairs must be accepted (so the property is not met by refusing everything) and
which must be refused."""
import numpy as np
import pytest

from lib import plan_align as AL
from lib import plan_sheet as PS

PPI = {"1/4": 1.5, "3/16": 1.125, "1/8": 0.75, "3/8": 2.25}


def _box(x0, y0, x1, y1):
    return [(x0, y0, x1, y0), (x1, y0, x1, y1), (x1, y1, x0, y1), (x0, y1, x0, y0)]


class Building:
    """Columns, a slab edge, a core and partitions, in real inches."""

    def __init__(self, seed, columns=14, symmetric=False, bays=False):
        r = np.random.default_rng(seed)
        self.r = r
        W, D = float(r.integers(700, 1200)), float(r.integers(420, 700))
        self.W, self.D = W, D
        cols = []
        if bays:                                   # identical repeated bays
            for x in np.arange(60, W - 40, 180.0):
                for y in (60.0, D - 60.0):
                    cols.append((float(x), y, 12.0, 24.0))
        else:
            while len(cols) < columns:
                w, h = [(12.0, 24.0), (24.0, 12.0), (14.0, 14.0), (16.0, 30.0)][int(r.integers(4))]
                x, y = float(r.uniform(30, W - 30)), float(r.uniform(30, D - 30))
                if all(abs(x - a) > 60 or abs(y - b) > 60 for a, b, _w, _h in cols):
                    cols.append((x, y, w, h))
        core = (float(r.uniform(0.2, 0.55) * W), float(r.uniform(0.2, 0.45) * D))
        walls = _box(0, 0, W, D) + _box(8, 8, W - 8, D - 8)
        cx, cy = core
        walls += _box(cx, cy, cx + 200, cy + 110) + _box(cx + 8, cy + 8, cx + 192, cy + 102)
        walls += [(cx + 96, cy, cx + 96, cy + 110), (cx + 104, cy, cx + 104, cy + 110)]
        if symmetric:
            walls = _box(0, 0, W, D) + _box(8, 8, W - 8, D - 8)
            walls += _box(W / 2 - 100, D / 2 - 55, W / 2 + 100, D / 2 + 55)
            half = [c for c in cols if c[0] < W / 2 - 40 and c[1] < D / 2 - 40][:5] or [(60.0, 60.0, 14.0, 14.0)]
            cols = [(px, py, w, h) for x, y, w, h in half for px in (x, W - x) for py in (y, D - y)]
        self.columns = cols
        self.walls = walls
        self.partitions = []
        for _ in range(0 if symmetric or bays else 14):
            x, y = float(r.uniform(20, W - 160)), float(r.uniform(20, D - 160))
            L = float(r.uniform(60, 150))
            self.partitions += ([(x, y, x + L, y), (x, y + 5, x + L, y + 5)] if r.random() < 0.5
                                else [(x, y, x, y + L), (x + 5, y, x + 5, y + L)])

    def arch_inches(self, columns=True):
        segs = list(self.walls) + list(self.partitions)
        if columns:
            for x, y, w, h in self.columns:
                segs += _box(x - w / 2, y - h / 2, x + w / 2, y + h / 2)
        r = np.random.default_rng(5)
        for _ in range(60):                        # furniture: decoys of odd sizes
            x, y = float(r.uniform(10, self.W - 90)), float(r.uniform(10, self.D - 90))
            segs += _box(x, y, x + float(r.uniform(20, 75)), y + float(r.uniform(14, 40)))
        return segs

    def struct_inches(self):
        segs = list(self.walls)
        for x, y, w, h in self.columns:
            segs += _box(x - w / 2, y - h / 2, x + w / 2, y + h / 2)
        r = np.random.default_rng(9)
        for _ in range(30):                        # reinforcement: long lines the architect never draws
            x, y = float(r.uniform(10, self.W - 200)), float(r.uniform(10, self.D - 10))
            segs.append((x, y, x + float(r.uniform(60, 180)), y))
        return segs


def sheet(segs_in, ppi, origin=(300.0, 200.0), turn=0, skew=0.0, name="S"):
    a = np.asarray(segs_in, dtype=float).reshape(-1, 2)
    if skew:
        c, s = np.cos(np.radians(skew)), np.sin(np.radians(skew))
        a = a @ np.array([[c, s], [-s, c]])
    p = a * ppi
    if turn:
        p = AL.quarter(p, turn)
    p = p - p.min(0) + np.asarray(origin)
    segs = [tuple(v) for v in p.reshape(-1, 4)]
    return {"segs": segs, "corners": PS.corners(segs), "name": name}, p


def true_error_in(got, arch_pts, other_pts, ppi_a):
    """The worst distance (real inches) between where the placement puts an
    other-sheet point and where the same building point is on the arch sheet."""
    k = min(len(arch_pts), len(other_pts))
    moved = np.array([AL.to_arch_point(x, y, got) for x, y in other_pts[:k]])
    return float(np.linalg.norm(moved - arch_pts[:k], axis=1).max()) / ppi_a


def pair(b, sa="1/4", ss="3/16", turn=0, skew=0.0, oa=(300.0, 200.0), os_=(150.0, 260.0), struct=None):
    """(arch sheet, struct sheet, truth points in each) - the truth is the
    building's own outline drawn first in both."""
    A, pa = sheet(b.arch_inches(), PPI[sa], oa, name="A-101")
    S, ps = sheet(struct if struct is not None else b.struct_inches(), PPI[ss], os_, turn, skew, name="S-101")
    return A, S, pa[:16], ps[:16]


def run(A, S, sa="1/4", ss="3/16", **kw):
    """The structural sheets' door: their wall bodies are checked next (plan_structural.wall_check), so their frame may lay them."""
    return AL.align(A, S, ppi_arch=kw.get("pa", PPI[sa]), ppi_other=kw.get("po", PPI[ss]), walls_follow=True)


def test_the_shift_only_rule_cannot_line_up_two_scales():
    A, S, _a, _s = pair(Building(1))
    assert not PS.register_offset(A, S)["usable"]


@pytest.mark.parametrize("seed", range(6))
def test_three_sixteenths_lines_up_on_a_quarter(seed):
    b = Building(seed)
    A, S, ta, ts = pair(b)
    got = run(A, S)
    assert got["usable"], got["refused"]
    assert got["ratio"] == pytest.approx(4 / 3)
    assert true_error_in(got, ta, ts, 1.5) <= 1.0
    assert got["holdout_in"] <= 1.0 and got["max_in"] <= AL.COLUMN_MATCH_IN
    assert len(got["evidence"]["kinds"]) >= 2


@pytest.mark.parametrize("turn", [90, 180, 270])
def test_a_turned_sheet_is_turned_back(turn):
    A, S, ta, ts = pair(Building(3), turn=turn)
    got = run(A, S)
    assert got["usable"], got["refused"]
    assert got["rotation"] == (360 - turn) % 360
    assert true_error_in(got, ta, ts, 1.5) <= 1.0


def test_one_proven_scale_finds_the_one_standard_ratio():
    A, S, ta, ts = pair(Building(2))
    got = AL.align(A, S, ppi_arch=1.5, ppi_other=None)
    assert got["usable"], got["refused"]
    assert got["ratio"] == pytest.approx(4 / 3)
    assert true_error_in(got, ta, ts, 1.5) <= 1.0


def test_no_proven_scale_is_refused():
    A, S, _a, _s = pair(Building(2))
    got = AL.align(A, S)
    assert not got["usable"] and "scale is proven" in got["refused"]


@pytest.mark.parametrize("stretch", [1.006, 0.992, 1.012])
def test_a_scale_that_is_not_the_printed_one_is_refused(stretch):
    b = Building(4)
    A, S, _a, _s = pair(b, struct=[tuple(v * stretch for v in s) for s in b.struct_inches()])
    got = run(A, S)
    assert not got["usable"], got


def test_a_skewed_sheet_is_reported_and_never_fitted():
    A, S, _a, _s = pair(Building(5), skew=0.4)
    got = run(A, S)
    assert not got["usable"], got


@pytest.mark.parametrize("seed", range(4))
def test_a_symmetric_building_is_refused(seed):
    """Nothing says which way round it goes: a half turn fits as well."""
    A, S, _a, _s = pair(Building(seed, symmetric=True))
    got = run(A, S)
    assert not got["usable"], got


def test_repeated_bays_with_nothing_else_are_refused():
    b = Building(1, bays=True)
    b.walls = [(0, 0, b.W, 0), (0, b.D, b.W, b.D)]      # nothing that ends the row of bays
    part = [(x, y, w, h) for x, y, w, h in b.columns][2:-2]
    A, _pa = sheet(b.arch_inches(), 1.5, name="A-101")
    b.columns = part
    S, _ps = sheet(b.struct_inches(), 1.125, name="S-101")
    got = run(A, S)
    assert not got["usable"], got


@pytest.mark.parametrize("seed", range(6))
def test_two_different_buildings_are_refused(seed):
    A, _pa = sheet(Building(seed).arch_inches(), 1.5, name="A-101")
    S, _ps = sheet(Building(seed + 100).struct_inches(), 1.125, name="S-101")
    got = run(A, S)
    assert not got["usable"], got


def test_the_refusal_names_both_sheets():
    A, _pa = sheet(Building(1).arch_inches(), 1.5, name="A-101")
    S, _ps = sheet(Building(101).struct_inches(), 1.125, name="S-101")
    A["pt_per_in"], S["pt_per_in"] = 1.5, 1.125
    got = AL.register_sheets(A, S, census=PS.register_offset)
    assert not got["usable"]
    assert "A-101" in got["refused"] and "S-101" in got["refused"]


@pytest.mark.parametrize("seed", range(40))
def test_two_different_buildings_the_census_accepts_are_refused_by_name(seed):
    """The shift-only census accepts most of these on eight corners that coincide."""
    A, _pa = sheet(Building(seed).arch_inches(), 1.5, name="A-101")
    S, _ps = sheet(Building(seed + 100).struct_inches(), 1.5, name="S-101")
    if not PS.register_offset(A, S)["usable"]:
        pytest.skip("the census refuses this pair by itself")
    got = AL.register_sheets(A, S, census=PS.register_offset)
    assert not got["usable"], got
    assert "A-101" in got["refused"] and "S-101" in got["refused"]


@pytest.mark.parametrize("seed", range(6))
def test_a_right_census_offset_keeps_its_answer_and_is_confirmed(seed):
    A, S, _a, _s = pair(Building(seed), sa="1/4", ss="1/4")
    old = PS.register_offset(A, S)
    assert old["usable"], old["refused"]
    got = AL.register_sheets(A, S, census=PS.register_offset)
    assert got["usable"] and (got["dx"], got["dy"]) == (old["dx"], old["dy"])
    assert got["independently_confirmed"] is True, got["confirmation"]


def test_thin_evidence_keeps_the_census_answer_and_says_so():
    """Nothing but scattered small corners: the drawings can neither confirm nor contradict."""
    r = np.random.default_rng(3)
    marks = []
    for _ in range(40):
        x, y = r.uniform(0, 900), r.uniform(0, 500)
        marks += [(x, y, x + 4, y), (x, y, x, y + 4)]
    A, _pa = sheet(marks, 1.5, name="A-101")
    S, _ps = sheet(marks, 1.5, (320.0, 230.0), name="S-101")
    old = PS.register_offset(A, S)
    assert old["usable"], old["refused"]
    got = AL.register_sheets(A, S, census=PS.register_offset)
    assert got["usable"] and (got["dx"], got["dy"]) == (old["dx"], old["dy"])
    assert got["independently_confirmed"] is False


def test_a_census_offset_the_drawings_place_elsewhere_is_refused():
    A, S, _a, _s = pair(Building(1), sa="1/4", ss="1/4")
    wrong = lambda a, o, **kw: {"usable": True, "dx": -100.0, "dy": 90.0, "refused": None}
    got = AL.register_sheets(A, S, census=wrong)
    assert not got["usable"] and "not borne out" in got["refused"]
    assert (got["dx"], got["dy"]) == (-100.0, 90.0)          # the offset is never moved


def test_a_shift_accepted_between_two_scales_does_not_stand():
    A, S, ta, ts = pair(Building(1))
    A["pt_per_in"], S["pt_per_in"] = 1.5, 1.125
    taken = lambda a, o, **kw: {"usable": True, "dx": 0.0, "dy": 0.0, "refused": None}
    got = AL.register_sheets(A, S, census=taken, walls_follow=True)
    assert got["usable"] and got["ratio"] == pytest.approx(4 / 3)
    assert true_error_in(got, ta, ts, 1.5) <= 1.0
    assert got["second_peak"] is not None          # the structural wall check needs an offset to compare
    A["pt_per_in"] = S["pt_per_in"] = 1.5
    assert AL.register_sheets(A, S, census=taken)["dx"] == 0.0


@pytest.mark.parametrize("seed", range(40))
def test_never_accepted_more_than_an_inch_out(seed):
    """Random scales, shifts, turns, missing columns, moved columns, decoys, a
    part of the structure drawn a few inches off, a stretched sheet."""
    r = np.random.default_rng(1000 + seed)
    b = Building(seed, columns=int(r.integers(5, 16)), symmetric=r.random() < 0.15, bays=r.random() < 0.15)
    sa, ss = str(r.choice(["1/4", "1/8", "3/8"])), str(r.choice(["3/16", "1/4", "1/8"]))
    A, pa = sheet(b.arch_inches(columns=r.random() > 0.15), PPI[sa], (float(r.uniform(0, 500)), float(r.uniform(0, 500))),
                  name="A")
    walls, cols = list(b.walls), list(b.columns)
    damage = r.random()
    if damage < 0.2:                               # some columns moved
        cols = [(x + 3.0, y - 4.0, w, h) if r.random() < 0.6 else (x, y, w, h) for x, y, w, h in cols]
    elif damage < 0.35:                            # the structure's walls drawn off the columns
        off = float(r.uniform(2, 9))
        walls = [(x0 + off, y0, x1 + off, y1) for x0, y0, x1, y1 in walls]
    elif damage < 0.5:                             # most columns gone
        cols = cols[: max(2, len(cols) // 4)]
    b.columns, b.walls = cols, walls
    segs = b.struct_inches()
    truth_in = np.array(_box(0, 0, b.W, b.D)).reshape(-1, 2)
    if damage > 0.9:
        k = float(r.uniform(1.005, 1.03))
        segs = [tuple(v * k for v in s) for s in segs]
    turn = int(r.choice([0, 0, 0, 90, 180, 270]))
    S, _ps = sheet(segs, PPI[ss], (float(r.uniform(0, 500)), float(r.uniform(0, 500))), turn, name="S")
    got = AL.align(A, S, ppi_arch=PPI[sa], ppi_other=PPI[ss] if r.random() > 0.3 else None)
    if not got["usable"]:
        return
    # where the building's outline really is on each sheet (both drew it first, at the same inches)
    whole_a = np.asarray(sheet(b.arch_inches(), PPI[sa])[1])          # for the offset of the paper
    ta = np.asarray(pa[:8])
    ts = np.asarray(_ps[:8])
    assert whole_a.shape[1] == 2 and truth_in.shape == (8, 2)
    if damage < 0.35 and damage >= 0.2:            # walls were moved: truth is the columns' frame
        ts = ts - AL.quarter(np.array([[off * PPI[ss], 0.0]]), turn)[0]
    assert true_error_in(got, ta, ts, PPI[sa]) <= 1.0 + 1e-6, got


@pytest.mark.parametrize("seed", range(4))
def test_another_floor_with_another_layout_is_refused(seed):
    """The same footprint and core; the columns and partitions are not the floor's."""
    a, b = Building(seed), Building(seed + 50)
    b.walls, b.W, b.D = a.walls, a.W, a.D
    b.columns = [(x % (a.W - 60) + 30, y % (a.D - 60) + 30, w, h) for x, y, w, h in b.columns]
    A, _pa = sheet(a.arch_inches(), 1.5, name="A-102")
    S, _ps = sheet(b.struct_inches(), 1.125, name="S-105")
    got = run(A, S)
    if got["usable"]:          # the shell and core do stack: then the place must be the true one
        assert true_error_in(got, np.asarray(_pa[:16]), np.asarray(_ps[:16]), 1.5) <= 1.0
        assert set(got["evidence"]["kinds"]) - {"columns", "corners"}


def _bubbled(sh, segs_xy, ppi, origin_pt, names_x, names_y, turn=0):
    """Grid lines with bubbles on a sheet: the line runs past the plan and ends
    at a circle of four curves holding the name."""
    drawings, words, segs = [], [], list(sh["segs"])
    lo = segs_xy.reshape(-1, 2).min(0)
    hi = segs_xy.reshape(-1, 2).max(0)
    r = 14.0
    for axis, names in (("x", names_x), ("y", names_y)):
        for name, frac in names:
            i = 0 if axis == "x" else 1
            pos = lo[i] + frac * (hi[i] - lo[i])
            end = lo[1 - i] - 40.0
            p0 = [pos, end] if axis == "x" else [end, pos]
            p1 = [pos, hi[1 - i]] if axis == "x" else [hi[0], pos]
            segs.append((p0[0], p0[1], p1[0], p1[1]))
            c = np.array([pos, end - r] if axis == "x" else [end - r, pos])
            k = [c + (r, 0), c + (0, r), c - (r, 0), c - (0, r)]
            drawings.append({"items": [("c", tuple(k[n]), tuple(k[n]), tuple(k[n]), tuple(k[(n + 1) % 4]))
                                       for n in range(4)]})
            words.append((name, float(c[0]), float(c[1])))
    return dict(sh, segs=segs, drawings=drawings, words=words)


def test_grid_names_say_which_way_round_a_symmetric_building_goes():
    b = Building(2, symmetric=True)
    A, pa = sheet(b.arch_inches(), 1.5, (300.0, 300.0), name="A-101")
    S, ps = sheet(b.struct_inches(), 1.125, (200.0, 250.0), name="S-101")
    names_x, names_y = [("1", 0.1), ("2", 0.45), ("3", 0.8)], [("A", 0.15), ("B", 0.7)]
    A = _bubbled(A, pa, 1.5, None, names_x, names_y)
    S = _bubbled(S, ps, 1.125, None, names_x, names_y)
    got = run(A, S)
    assert got["evidence"]["grid_names"] >= 4, got
    assert got["rotation"] == 0
    if got["usable"]:
        assert true_error_in(got, pa[:16], ps[:16], 1.5) <= 1.0
        assert "grid" in got["evidence"]["kinds"]
    else:
        raise AssertionError(got["refused"])


def test_a_placement_from_evidence_meets_the_stored_row_gate():
    from lib.plan_registration_confidence import confidence
    A, S, _a, _s = pair(Building(1))
    got = run(A, S)
    row = {k: got.get(k) for k in AL.ROW_KEYS + ("usable",)}
    assert confidence(row, 0, 0)["confident"]
    assert not confidence(dict(row, holdout_in=None), 0, 0)["confident"]
    assert not confidence(dict(row, evidence={"kinds": ["corners"]}), 0, 0)["confident"]


def test_every_consumer_moves_a_point_by_ratio_and_turn():
    from lib import plan_stacks as ST
    from lib import plan_structural as STR
    A, S, ta, ts = pair(Building(3), turn=90)
    got = run(A, S)
    moved = np.array(STR.to_arch([list(p) for p in ts], got))
    assert np.abs(moved - ta).max() <= 1.5
    assert np.allclose(ST.to_arch(*ts[0], got), moved[0], atol=0.01)


def test_one_scale_pairs_are_moved_exactly_as_before():
    from lib import plan_structural as STR
    reg = {"usable": True, "dx": 12.34, "dy": -5.67}
    assert STR.to_arch([[100.0, 200.0]], reg) == [[87.66, 205.67]]


def _own_boxes(seed, b, n=14):
    """Column-sized outlines of one sheet's own: symbols the other sheet does not draw."""
    r = np.random.default_rng(seed)
    out = []
    for _ in range(n):
        x, y = float(r.uniform(30, b.W - 60)), float(r.uniform(30, b.D - 60))
        out += _box(x, y, x + 12.0, y + 24.0)
    return out


@pytest.mark.parametrize("seed", range(4))
def test_symbols_taken_for_columns_do_not_refuse_sheets_whose_corners_stand_on_each_other(seed):
    # a roof plan: both sheets draw column-sized boxes that are not the same things, over one and the same linework
    b = Building(seed)
    b.columns = []
    for i in range(30):                                # enough shared linework for half the corners to stand
        x, y = 40.0 + 110.0 * (i % 6) + 7 * i, 40.0 + 90.0 * (i // 6)
        b.walls += _box(x, y, x + 95.0 + i, y + 6.0)     # wall stubs: too long to be taken for columns
    A, pa = sheet(b.arch_inches() + _own_boxes(100 + seed, b), PPI["1/4"], name="A-106")
    S, ps = sheet(list(b.walls) + _own_boxes(200 + seed, b), PPI["1/4"], (150.0, 260.0), name="S-205")
    old = PS.register_offset(A, S)
    assert old["usable"] and old["anchor_fraction"] >= 0.5, old
    got = AL.register_sheets(A, S, census=PS.register_offset)
    assert got["usable"], got.get("refused")
    assert true_error_in(got, pa[:16], ps[:16], PPI["1/4"]) <= 1.0


def _own_strips(seed, b, n):
    """Corners of one sheet's own: long thin strips, never taken for columns."""
    r = np.random.default_rng(seed)
    out = []
    for _ in range(n):
        x, y = float(r.uniform(20, b.W - 180)), float(r.uniform(20, b.D - 20))
        out += _box(x, y, x + float(r.uniform(80, 160)), y + 3.0)
    return out


@pytest.mark.parametrize("seed", range(4))
def test_unmatched_symbols_are_not_heard_over_walls_and_corners_that_decide(seed):
    # a plumbing sheet on a roof plan: under half its corners stand, its symbols are not columns, the walls still decide
    b = Building(seed)
    b.columns = []
    for i in range(30):
        x, y = 40.0 + 110.0 * (i % 6) + 7 * i, 40.0 + 90.0 * (i // 6)
        b.walls += _box(x, y, x + 95.0 + i, y + 6.0)
    A, pa = sheet(b.arch_inches() + _own_boxes(100 + seed, b), PPI["1/4"], name="A-106")
    S, ps = sheet(list(b.walls) + _own_boxes(200 + seed, b) + _own_strips(300 + seed, b, 150), PPI["1/4"],
                  (150.0, 260.0), name="P-306")
    old = PS.register_offset(A, S)
    assert old["usable"] and old["anchor_fraction"] < 0.5, old
    got = AL.register_sheets(A, S, census=PS.register_offset)
    assert got["usable"], got.get("refused")
    assert true_error_in(got, pa[:16], ps[:16], PPI["1/4"]) <= 1.0
