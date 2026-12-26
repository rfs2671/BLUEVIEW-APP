"""A building with one small core: when the architect draws one of its walls elsewhere, the columns still say where the sheet lies.

The walls alone decided, so one wall drawn 8 in off outvoted twenty columns and the whole structural plan was refused; the wall itself was never told. Now
a pattern of columns that fits nowhere else proves the place. What fits elsewhere as well (an even grid a bay off, a mirror) proves nothing."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from lib import plan_structural as ST  # noqa: E402
from tests import test_the_wall_check_compares_whole_walls as W  # noqa: E402

XS, YS = (0, 170, 400, 655, 905), (0, 215, 398, 690)                 # no two bays alike
CORE = [(300, 60, 310, 260), (410, 60, 420, 260)]                    # two walls, 110 in apart


def cols(xs=XS, ys=YS):
    return [W.rect(x - 12, y - 6, x + 12, y + 6) for x in xs for y in ys]


def judge(structure, architect, s_cols=None, a_cols=None, **kw):
    kw = {"kinds": ("corners",), "independently_confirmed": True, **kw}
    return W.check(W.elements([W.rect(*r) for r in structure]) + W.elements(s_cols or cols(), "column"),
                   {"bodies": W.bodies([W.rect(*r) for r in architect], a_cols or cols())}, W.fit(**kw))


def moved(by):
    return [CORE[0], (CORE[1][0] + by, CORE[1][1], CORE[1][2] + by, CORE[1][3])]


@pytest.mark.parametrize("his", [moved(5), moved(-7), moved(8), moved(12), [CORE[0]], [CORE[0], (410, 60, 432, 260)]])
def test_twenty_columns_hold_the_sheet_when_one_core_wall_differs(his):
    got = judge(CORE, his)
    assert got["ok"], got["why"]
    assert got.get("settled_by") == "columns" and got["doubt_in"] is None


@pytest.mark.parametrize("dx,dy", [(8, 0), (-5, 0), (0, 12), (170, 0), (0, 215)])
def test_a_sheet_laid_elsewhere_stays_refused(dx, dy):
    assert not judge(CORE, moved(8), dx=dx * W.PPI, dy=dy * W.PPI)["ok"]


@pytest.mark.parametrize("bays", [1, -1])
def test_an_even_grid_a_bay_off_stays_refused(bays):
    """Sixteen of twenty columns stand a bay further too, and one wall of the other plan happens to stand under each of the core's."""
    xs, ys = [216 * i for i in range(5)], [200 * i for i in range(4)]
    his = [*CORE, (CORE[0][0] - 216 * bays, 60, CORE[0][2] - 216 * bays, 260)]
    got = judge(CORE, his, cols(xs, ys), cols(xs, ys), dx=216 * bays * W.PPI)
    assert not got["ok"]
    even = judge(CORE, moved(8), cols(xs, ys), cols(xs, ys))         # and in its true place an even grid proves nothing by itself
    assert not even["ok"] and even.get("settled_by") is None


def test_the_opposite_hand_stays_refused():
    far = XS[-1]
    s = [(far - x1, y0, far - x0, y1) for x0, y0, x1, y1 in CORE]
    assert not judge(s, [*CORE, s[0]], cols([far - x for x in XS]), cols())["ok"]
    xs = (0, 170, 452.5, 735, 905)                                   # columns that are the same in a mirror
    assert not judge(s, [*CORE, s[0]], cols(xs), cols(xs))["ok"]


def test_another_building_on_the_same_columns_stays_refused():
    other = [(500, 300, 510, 520), (620, 300, 630, 520)]
    assert not judge(CORE, other)["ok"]


def test_few_columns_or_columns_that_do_not_stand_prove_nothing():
    few = cols(XS[:3], YS[:3])
    assert not judge(CORE, moved(8), few, few)["ok"]
    off = [[[x + (9 * W.PPI if n % 3 == 0 else 0), y] for x, y in p] for n, p in enumerate(cols())]
    assert not judge(CORE, moved(8), off, cols())["ok"]


def test_the_columns_say_how_many_and_that_no_other_place_suits():
    placed = [ST._oriented([[v / W.PPI for v in q] for q in p]) for p in cols()]
    assert "20 of the structure's 20 columns stand on the architect's here" in ST._columns_prove(placed, placed)
