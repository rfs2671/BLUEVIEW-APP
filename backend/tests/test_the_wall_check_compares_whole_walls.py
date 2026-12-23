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

from lib import plan_structural as ST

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
