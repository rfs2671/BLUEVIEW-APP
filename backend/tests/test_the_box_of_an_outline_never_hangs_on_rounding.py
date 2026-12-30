"""The size said of an outline that is no rectangle is the smallest box round it. A triangle without a blunt corner has more
than one that are exactly as large, and which one was said was left to rounding: one drawing read twice gave two notes. Made-up shapes only."""
import math

import pytest

from lib import plan_column_ink as INK


def _pointer(x, y, leg=9.93, turn=45.0):
    """The pointer of a section bubble: a square corner and two equal sides."""
    a = math.radians(turn)
    return [(x + u * math.cos(a) - v * math.sin(a), y + u * math.sin(a) + v * math.cos(a)) for u, v in ((0, 0), (leg, 0), (0, leg))]


def _said(pts):
    return tuple(round(v, 3) for v in INK._turned_box(pts))


def test_one_pointer_is_one_size_wherever_it_stands_and_wherever_its_outline_starts():
    said = {_said(p[k:] + p[:k]) for x in range(40, 2400, 197) for y in range(60, 1600, 173) for turn in (0.0, 45.0, 90.0, 225.0)
            for p in (_pointer(x + 0.13, y + 0.37, turn=turn),) for k in range(3)}
    assert said == {(7.022, 14.043)}


@pytest.mark.parametrize("way", (1, -1))
def test_the_way_round_it_is_drawn_changes_nothing(way):
    assert _said(_pointer(400, 500)[::way]) == (7.022, 14.043)


def test_a_smaller_box_is_still_the_one_that_is_said():
    assert _said([(0, 0), (20, 0), (20, 12), (4, 12)]) == (12.0, 20.0)
    assert _said([(0, 0), (30, 0), (30, 9), (10, 9), (0, 5)]) == (9.0, 30.0)


def _kept(polys):
    """The triangles that are still among the outlines of a page."""
    class Page:
        directed_word_boxes, word_boxes, width, height = [], [], 2000.0, 1500.0
        drawings = [{"filled": True, "colour": (0, 0, 0), "fill": (0, 0, 0), "width": 0.5, "items": [("l", p[k], p[(k + 1) % 3]) for k in range(3)]} for p in polys]
    return len(INK.raw_shapes(INK.Ink(Page())))


def test_a_filled_corner_is_named_and_not_dropped_for_an_arrow_head_by_a_hair():
    assert [_kept([_pointer(400.3, 500.7, leg)]) for leg in (9.0, 9.88, 9.93)] == [1, 1, 1]          # 13.97 and 14.04 on the paper: either side of the limit
    assert _kept([[(400, 500), (411, 498), (411, 502)]]) == 0                                       # an arrow's head is one in every box round it


def test_every_triangle_is_as_thick_as_it_is():
    assert _said([(100, 100), (109.93, 100), (100, 109.8)]) == (6.975, 13.952)          # two unequal sides: the boxes are equal all the same
    assert _said([(0, 0), (9.93, 0), (0, 9.0)]) == (6.669, 13.402)
