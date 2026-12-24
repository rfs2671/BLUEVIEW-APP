"""The structure's own check on an S/A placement: whole walls inside whole walls.

Generated geometry only. The old check counted single S wall FACES near any A
wall line, so a placement one wall thickness off could score higher than the
truth (measured on a real set: 67.7% against 57.6%). A wall or column now counts
only when its whole footprint lies inside an architect's wall body (or the
reverse) with a thickness that fits, its length once; the placement must beat
every rival, the shifts of 4 to 14 inches among them; and what is checked must
not be what the placement was fitted on."""
import numpy as np
import pytest

from lib import plan_align as AL, plan_clash as C, plan_structural as ST

PPI = 1.5


def rect(x0, y0, x1, y1):
    """inches -> a polygon in pt"""
    return [[x0 * PPI, y0 * PPI], [x1 * PPI, y0 * PPI], [x1 * PPI, y1 * PPI], [x0 * PPI, y1 * PPI]]


def v(x, y0, y1, t=8.0):
    return rect(x - t / 2, y0, x + t / 2, y1)


def h(y, x0, x1, t=8.0):
    return rect(x0, y - t / 2, x1, y + t / 2)


#: centre lines of a building's walls, inches
WALLS = [v(100, 100, 400), v(460, 100, 300), v(800, 120, 500), h(100, 100, 500), h(450, 200, 700), h(300, 520, 760)]


def elements(polys, kind="shear_wall"):
    return [{"element": kind, "polygon": p} for p in polys]


def bodies(walls, columns=(), why=None):
    return {"ppi": PPI, "walls": list(walls), "columns": list(columns), "why": why}


def lines_of(polys):
    """The same walls as A-Wall LINES, as the old check read them."""
    att = []
    for p in polys:
        for i in range(4):
            (x0, y0), (x1, y1) = p[i], p[(i + 1) % 4]
            att.append(((x0, y0, x1, y1), "A-Wall"))
    return att


def fit(kinds=("columns", "corners"), dx=0.0, dy=0.0, second=(300.0, 0.0), **kw):
    reg = {"usable": True, "dx": dx, "dy": dy, "second_peak": list(second), "proven_by": "evidence",
           "ratio": 1.0, "rotation": 0, "evidence": {"kinds": list(kinds)}}
    reg.update(kw)
    return reg


def check(els, arch, reg):
    return ST.wall_check(els, arch, reg)


def test_the_true_offset_passes_and_names_what_it_checked():
    got = check(elements(WALLS), {"bodies": bodies(WALLS), "att": lines_of(WALLS)}, fit())
    assert got["ok"], got["why"]
    assert got["wall_check_kind"] == "wall bodies"
    assert got["wall_share_best"] == pytest.approx(1.0) and got["wall_share_second"] < got["wall_share_best"]


@pytest.mark.parametrize("dx,dy", [(8, 0), (-8, 0), (0, 8), (0, -8), (4, 4), (14, -14), (5, 0)])
def test_a_placement_a_wall_thickness_off_is_refused(dx, dy):
    # the architect draws each wall with a finish line one thickness out, as real plans do
    doubled = lines_of(WALLS) + [((x0 + dx * PPI, y0 + dy * PPI, x1 + dx * PPI, y1 + dy * PPI), l)
                                 for (x0, y0, x1, y1), l in lines_of(WALLS)]
    got = check(elements(WALLS), {"bodies": bodies(WALLS), "att": doubled},
                fit(dx=dx * PPI, dy=dy * PPI, second=(300.0, 0.0)))
    assert not got["ok"], got


def test_the_length_is_counted_once():
    got = check(elements(WALLS), {"bodies": bodies(WALLS + WALLS)}, fit())
    assert got["wall_share_best"] == pytest.approx(1.0)
    assert got["wall_length_pt"] == pytest.approx(sum((p[2][0] - p[0][0]) if (p[2][0] - p[0][0]) > (p[2][1] - p[0][1])
                                                     else (p[2][1] - p[0][1]) for p in WALLS), rel=0.02)


def test_a_thickness_that_does_not_fit_does_not_count():
    thick = [v(100, 100, 400, 20), v(460, 100, 300, 20), v(800, 120, 500, 20), h(100, 100, 500, 20),
             h(450, 200, 700, 20), h(300, 520, 760, 20)]
    got = check(elements(WALLS), {"bodies": bodies(thick)}, fit())
    assert not got["ok"] and got["wall_share_best"] == 0.0


def test_walls_that_repeat_do_not_choose():
    twice = WALLS + [[[x + 46 * PPI, y] for x, y in p] for p in WALLS]
    got = check(elements(WALLS), {"bodies": bodies(twice)}, fit(second=(-46 * PPI, 0.0)))
    assert not got["ok"] and "do not choose" in got["why"]


def test_walls_of_one_direction_cannot_fix_the_other():
    one = [v(100, 100, 400), v(460, 100, 300), v(800, 120, 500)]
    got = check(elements(one), {"bodies": bodies([v(100, 50, 460), v(460, 50, 360), v(800, 60, 560)])}, fit())
    assert not got["ok"], got


def test_a_fit_made_on_the_walls_is_checked_on_the_columns():
    cols = [rect(x, y, x + 12, y + 24) for x, y in ((150, 150), (400, 200), (610, 170), (300, 380), (700, 420))]
    els = elements(WALLS) + elements(cols, "column")
    got = check(els, {"bodies": bodies(WALLS, cols)}, fit(kinds=("walls", "outline")))
    assert got["ok"], got["why"]
    assert got["wall_check_kind"] == "column bodies"
    assert got["fit_kinds"] == ["outline", "walls"]


def test_nothing_independent_left_is_refused_with_that_reason():
    got = check(elements(WALLS), {"bodies": bodies(WALLS)}, fit(kinds=("walls", "outline")))
    assert not got["ok"] and "independent" in got["why"]


def test_a_shift_only_fit_was_made_on_corners_so_walls_are_independent():
    got = check(elements(WALLS), {"bodies": bodies(WALLS)},
                {"usable": True, "dx": 0.0, "dy": 0.0, "second_peak": [300.0, 0.0]})
    assert got["ok"], got["why"]
    assert got["fit_kinds"] == ["corners"]


def test_the_reader_saying_why_it_reads_no_walls_is_passed_on():
    got = check(elements(WALLS), {"bodies": bodies([], why="no wall legend on this sheet")}, fit())
    assert not got["ok"] and "no wall legend" in got["why"]


def test_a_turned_and_rescaled_sheet_is_checked_in_the_architects_frame():
    from lib import plan_align as AL
    s = [[(x, y) for x, y in AL.quarter(np.array(p) * 0.75, 270).tolist()] for p in WALLS]
    got = check(elements(s), {"bodies": bodies(WALLS)}, fit(ratio=4 / 3, rotation=90))
    assert got["ok"], got["why"]


# ── a small doubt costs certainty, not the floor (ruling 2026-12-23) ──────

def twice_along_x(walls, by):
    """The A plan draws every wall where it is and `by` inches to the right: an offset the walls cannot tell apart."""
    return list(walls) + [[[x + by * PPI, y] for x, y in p] for p in walls]


def thick(t):
    return [v(100, 100, 400, t), v(460, 100, 300, t), v(800, 120, 500, t), h(100, 100, 500, t),
            h(450, 200, 700, t), h(300, 520, 760, t)]


def test_a_doubt_within_half_the_thinnest_member_stays_usable_and_says_how_far():
    got = check(elements(thick(12.0)), {"bodies": bodies(twice_along_x(thick(12.0), 4))}, fit())
    assert got["ok"], got["why"]
    assert got["doubt_in"] == pytest.approx(5.0)            # 5 in is within the body tolerance of 4: not ruled out either
    rg = ST.with_wall_check(dict(fit(), max_in=0.9), got)
    assert rg["usable"] and rg["max_in"] == pytest.approx(5.9) and rg["doubt_in"] == pytest.approx(5.0)
    assert "lined up to within about 5 in" in rg["lined_up"]


def test_the_same_doubt_on_a_sheet_with_a_thin_member_is_refused():
    els = elements(thick(12.0)) + elements([rect(200, 200, 203.5, 205.5)], "post")
    got = check(els, {"bodies": bodies(twice_along_x(thick(12.0), 4))}, fit())
    assert not got["ok"] and "do not choose" in got["why"]


@pytest.mark.parametrize("by", [8, 11, 14])
def test_a_candidate_further_than_a_few_inches_is_refused(by):
    got = check(elements(thick(24.0)), {"bodies": bodies(twice_along_x(thick(24.0), by))}, fit())
    assert not got["ok"], got


def test_no_doubt_adds_nothing_to_the_residual():
    got = check(elements(WALLS), {"bodies": bodies(WALLS)}, fit())
    rg = ST.with_wall_check(dict(fit(), max_in=0.9), got)
    assert got["ok"] and not got["doubt_in"] and rg["max_in"] == 0.9 and "lined_up" not in rg


@pytest.mark.parametrize("seed", range(40))
def test_another_buildings_walls_are_still_refused(seed):
    r = np.random.default_rng(seed)

    def building():
        out = []
        for _ in range(7):
            x, y = r.uniform(50, 800), r.uniform(50, 500)
            n = r.uniform(80, 300)
            out.append(v(x, y, y + n, 12.0) if r.random() < 0.5 else h(y, x, x + n, 12.0))
        return out

    got = check(elements(building()), {"bodies": bodies(building())}, fit())
    assert not got["ok"], got


# ── a second witness: the floor next to this one ──────────────────────────

def put(x_in, y_in):
    return {"neighbour": {"at": (x_in * PPI, y_in * PPI), "text": "S-102 stands in the walls of A-102"}}


def test_the_neighbouring_floor_settles_what_the_walls_cannot():
    two = bodies(twice_along_x(thick(6.0), 4))
    got = check(elements(thick(6.0)), {"bodies": two}, fit())
    assert got["ok"] is False and "do not choose" in got["why"]      # by itself: 6 in walls bound the doubt at 3
    got = check(elements(thick(6.0)), {"bodies": two, **put(0.4, -0.3)}, fit())
    assert got["ok"], got["why"]
    assert got["witness"] == AL.NEIGHBOUR and "0.5 in" in got["witness_text"] and not got["doubt_in"]
    rg = ST.with_wall_check(fit(), got)
    assert rg["usable"] and C._wall_problem(rg) is None


@pytest.mark.parametrize("dx,dy", [(4, 0), (-4, 0), (0, 5), (2, 0), (180, 0)])
def test_a_neighbour_that_puts_the_sheet_elsewhere_vouches_for_nothing(dx, dy):
    got = check(elements(thick(6.0)), {"bodies": bodies(twice_along_x(thick(6.0), 4)), **put(dx, dy)}, fit())
    assert not got["ok"] and not got.get("witness")


def test_the_neighbour_does_not_replace_the_walls():
    far = [[[x + 900.0, y] for x, y in p] for p in WALLS]            # this sheet's walls stand on none of the plan's
    got = check(elements(WALLS), {"bodies": bodies(far), **put(0, 0)}, fit())
    assert not got["ok"] and "0 of 168 ft of the structure's walls stand" in got["why"]


def test_the_clash_takes_an_even_wall_check_only_with_the_neighbours_proof():
    even = {"wall_share_best": 0.2593, "wall_share_second": 0.2601, "wall_check": True}
    assert "does not choose" in C._wall_problem(even)
    assert "does not choose" in C._wall_problem(dict(even, witness="column outlines"))
    assert C._wall_problem(dict(even, witness=AL.NEIGHBOUR)) is None
    assert C._wall_problem(dict(even, witness=AL.NEIGHBOUR, wall_check=False))


def two_floors(turn=0, ss="1/4", other=None):
    """staged pairs, their wall checks and a page loader for two floors of one building, each sheet at its own place on
    the paper; the registrations are the true ones"""
    from tests import test_sheets_are_laid_over_each_other_at_any_scale as T
    k = T.PPI["1/4"] / T.PPI[ss]
    floors = [T.Building(1), T.Building(other or 1)]
    if not other:                                                    # the same frame and walls, other rooms
        floors[1].partitions = T.Building(7).partitions[:6]
    staged, sheets = [], {}
    for n, (b, oa, os_) in enumerate(zip(floors, [(300.0, 200.0), (312.0, 187.0)], [(150.0, 260.0), (201.0, 243.0)]), 1):
        A, S, a, o = T.pair(b, sa="1/4", ss=ss, turn=turn, oa=oa, os_=os_)
        rot = (360 - turn) % 360
        d = (k * AL.quarter(np.asarray(o, float).reshape(-1, 2), rot) - np.asarray(a, float).reshape(-1, 2)).mean(axis=0)
        rg = {"usable": True, "dx": float(d[0]), "dy": float(d[1]), "ratio": k, "rotation": rot}
        s_row, a_row = ({"sheet_number": f"{c}-10{n}", "page_id": f"{c}{n}"} for c in "SA")
        sheets[f"S{n}"] = S
        staged.append(({}, s_row, a_row, None, [], False, rg, {}, A))
    good = {"ok": True, "wall_share_best": 0.8, "wall_share_second": 0.2}
    return staged, [{"ok": False}, good], lambda row: sheets[row["page_id"]]


@pytest.mark.parametrize("turn,ss", [(0, "1/4"), (0, "3/16"), (90, "1/4"), (270, "3/16")])
def test_the_neighbour_gives_the_true_position_at_any_scale_and_turn(turn, ss):
    staged, checks, load = two_floors(turn, ss)
    got = ST.neighbour_position(0, staged, checks, load)
    assert got is not None and "S-102 stands in the walls of A-102" in got["text"]
    off = np.asarray(got["at"]) - [staged[0][6]["dx"], staged[0][6]["dy"]]
    assert np.linalg.norm(off) / PPI < 1.0


def test_a_neighbour_that_is_not_proven_by_itself_is_not_asked():
    staged, checks, load = two_floors()
    for worse in ({"ok": False}, {"doubt_in": 4.0}, {"witness": AL.NEIGHBOUR}, {"wall_share_second": 0.7}):
        assert ST.neighbour_position(0, staged, [checks[0], dict(checks[1], **worse)], load) is None, worse


def test_a_neighbour_at_another_scale_or_on_the_same_page_is_not_asked():
    staged, checks, load = two_floors()
    row = list(staged[1])
    assert ST.neighbour_position(0, [staged[0], (*row[:6], dict(row[6], ratio=2.0), *row[7:])], checks, load) is None
    assert ST.neighbour_position(0, [staged[0], (row[0], staged[0][1], *row[2:])], checks, load) is None


@pytest.mark.parametrize("seed", [2, 3, 5, 8])
def test_another_building_is_no_neighbour(seed):
    staged, checks, load = two_floors(other=seed)
    assert ST.neighbour_position(0, staged, checks, load) is None


def test_a_row_says_how_closely_its_sheets_were_lined_up():
    assert ST.row_note(None, {}) is None
    assert ST.row_note(None, {"lined_up": "lined up to within about 4 in"}) == "lined up to within about 4 in"
    assert ST.row_note("structure per filed set S-101", {"lined_up": "lined up to within about 4 in"}) == \
        "structure per filed set S-101; lined up to within about 4 in"
