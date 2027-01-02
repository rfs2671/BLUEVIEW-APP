"""The titles of two drawings can be known to the last word and the drawings still be of two halves of a floor: the finish plan of the east half beside
the construction plan of the west half. A drawing is left out as the same floor again only when it lies on the floor's plan
(lib.plan_one_over_the_other). Made-up drawings, no customer's."""
from __future__ import annotations

import math
import os
import sys
from types import SimpleNamespace

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), HERE]

import _generated_plan_set as gen  # noqa: E402
from lib import plan_derive as D  # noqa: E402
from lib import plan_glyph_pass as GP  # noqa: E402
from lib import plan_one_over_the_other as L  # noqa: E402
from test_a_plan_is_counted_for_every_floor_it_is_titled_for import Pg, counted, held, may_be_parts, row  # noqa: E402
from test_grid_lines_and_stroke_lettering import _circle, _feet, _word  # noqa: E402

PPF = 9.0                                      # 1/8" = 1'-0"
#: rooms: (walls up the page at x, walls across at y from x to x), in feet, of a floor of 60 by 40
WEST = ([13.3, 33.3], [(16.7, 13.8, 33.3)])
EAST = ([22.2, 45.6], [(24.4, 22.7, 45.6)])
MIRRORED = ([26.2, 46.2], [(16.7, 26.7, 46.2)])
CHANGED = ([20.0, 41.0, 50.5], [(28.0, 20.5, 41.0)])


def plan(pg, x, y, rooms, *, k=1.0, wide=60.0, high=40.0, double=True):
    f = PPF * k
    for d in (0, 0.7) if double else (0,):
        pg.poly("A-WALL", [(x + d * f, y + d * f), (x + (wide - d) * f, y + d * f), (x + (wide - d) * f, y + (high - d) * f), (x + d * f, y + (high - d) * f)])
    for v in rooms[0]:
        for d in (0, 0.45) if double else (0,):
            pg.line("A-WALL", (x + (v + d) * f, y + 0.7 * f), (x + (v + d) * f, y + (high - 0.7) * f))
    for v, a, b in rooms[1]:
        for d in (0, 0.45) if double else (0,):
            pg.line("A-WALL", (x + a * f, y + (v + d) * f), (x + b * f, y + (v + d) * f))
    return (x - 100, y - 100, x + wide * f + 30, y + high * f + 30)


def grid(pg, x, y, up, across, *, k=1.0, wide=60.0, high=40.0):
    """lines up the page {name: feet} and across it, each with its bubble, and the printed distance between neighbours"""
    f = PPF * k
    for names, flat in ((up, False), (across, True)):
        at = sorted(names.items(), key=lambda t: t[1])
        for n, v in at:
            a, b = ((x - 60, y + v * f), (x + wide * f + 20, y + v * f)) if flat else ((x + v * f, y - 60), (x + v * f, y + high * f + 20))
            c = (a[0] - 12, a[1]) if flat else (a[0], a[1] - 12)
            pg.drawings += [_circle(c, 12.0), {"items": [("l", a, b)], "layer": "GRID", "filled": False, "width": 0.5}]
            pg.directed_word_boxes.append(_word(n, *c, w=8.0))
        for (_n, v), (_m, w) in zip(at, at[1:]):
            mid = (v + w) / 2 * f
            pg.directed_word_boxes.append(_word(_feet((w - v) * 12), *((x - 50, y + mid) if flat else (x + mid, y - 50))))


def finish(pg):
    for d in pg.drawings:
        xs, ys = zip(*(p for it in d["items"] for p in it[1:]))
        d["rect"] = (min(xs), min(ys), max(xs), max(ys))
    return pg


def two(first, second, *, grids=(None, None), k=1.0, words=((), ()), **kw):
    pg, boxes = Pg(), []
    for i, (rooms, g, kk, said) in enumerate(zip((first, second), grids, (1.0, k), words)):
        x, y = 200 + i * 900, 300
        boxes.append(plan(pg, x, y, rooms, k=kk, **kw))
        if g:
            grid(pg, x, y, *g, k=kk)
        for t, a, b in said:
            pg.directed_word_boxes.append(_word(t, x + a * PPF * kk, y + b * PPF * kk))
    views = [SimpleNamespace(drawing_bbox=b, note=SimpleNamespace(pt_per_in=PPF * kk / 12)) for b, kk in zip(boxes, (1.0, k))]
    return finish(pg), views


def lies(*a, **k):
    pg, (v, w) = two(*a, **k)
    return L.lies_on(pg, v, w)


@pytest.mark.parametrize("second,k,is_", [(WEST, 1.0, True), (WEST, 0.5, True), ((WEST[0] + [51.0], WEST[1]), 1.0, True), (EAST, 1.0, False), (EAST, 0.5, False), (MIRRORED, 1.0, False),
                                          (CHANGED, 1.0, False)])
def test_the_same_walls_outside_and_inside_or_it_is_another_place(second, k, is_):
    assert lies(WEST, second, k=k) is is_


def test_what_cannot_be_shown_is_not_assumed():
    assert lies(WEST, WEST)
    assert not lies(([], []), ([], []))                                   # two empty halves of one size
    assert not lies(WEST, WEST, double=False)                             # walls that are one line
    pg, (v, w) = two(WEST, WEST)
    for a, b in ((v, SimpleNamespace(drawing_bbox=w.drawing_bbox, note=None)), (v, SimpleNamespace(drawing_bbox=w.drawing_bbox, note=SimpleNamespace(pt_per_in=None))),
                 (v, SimpleNamespace(drawing_bbox=(2000, 2000, 2100, 2100), note=w.note))):
        assert not L.lies_on(pg, a, b)


def test_a_longer_building_is_not_the_same_place():
    pg = Pg()
    boxes = [plan(pg, 200, 300, WEST), plan(pg, 1100, 300, WEST, wide=75.0)]
    v, w = (SimpleNamespace(drawing_bbox=b, note=SimpleNamespace(pt_per_in=PPF / 12)) for b in boxes)
    finish(pg)
    assert not L.lies_on(pg, v, w) and not L.lies_on(pg, w, v)


def test_the_same_rooms_with_other_numbers_are_the_next_wing():
    here, there = [("101", 5, 8), ("102", 20, 8), ("103", 45, 20)], [("104", 5, 8), ("105", 20, 8), ("106", 45, 20)]
    assert lies(WEST, WEST, words=(here, here)) and not lies(WEST, WEST, words=(here, there))


UP, ACROSS = {"1": 0.5, "2": 13.5, "3": 33.5, "4": 59.5}, {"A": 0.5, "B": 16.75, "C": 39.5}


@pytest.mark.parametrize("second,k,is_", [((UP, ACROSS), 1.0, True), ((UP, ACROSS), 0.5, True), (({n: UP[n] for n in "134"}, ACROSS), 1.0, True),
                                          ((dict(zip("4567", UP.values())), ACROSS), 1.0, False), ((UP, dict(zip("DEF", ACROSS.values()))), 1.0, False),
                                          (({**UP, "3": 30.0}, ACROSS), 1.0, False), (({**UP, "5": 50.0}, ACROSS), 1.0, False)])
def test_grid_lines_say_it_where_both_have_them(second, k, is_):
    """the rooms inside have changed, as before and after an alteration: the grid proves the place, or proves another one"""
    assert lies(WEST, CHANGED, k=k, grids=((UP, ACROSS), second)) is is_
    if not is_:
        assert lies(WEST, WEST, k=k, grids=((UP, ACROSS), second)) is False       # (the same rooms do not outweigh another grid)


def test_a_grid_does_not_speak_for_a_part_the_plan_does_not_show():
    """both halves of the floor are drawn with the whole building's grid lines"""
    for first, second, is_ in (((0.0, 33.0), (26.0, 60.0), False), ((26.0, 60.0), (0.0, 33.0), False), ((0.0, 60.0), (26.0, 60.0), True)):
        pg, views = Pg(), []
        for i, (a, b) in enumerate((first, second)):
            x = 200 + i * 900
            plan(pg, x + a * PPF, 300, ([26.0] if b - a == 60.0 else [(b - a) * 0.4], []), wide=b - a)
            grid(pg, x, 300, UP, ACROSS)
            views.append(SimpleNamespace(drawing_bbox=(x - 100, 200, x + 570, 690), note=SimpleNamespace(pt_per_in=PPF / 12)))
        finish(pg)
        assert L.lies_on(pg, *views) is is_, (first, second)


def test_one_grid_alone_proves_nothing():
    assert not lies(WEST, CHANGED, grids=((UP, ACROSS), None)) and lies(WEST, WEST, grids=((UP, ACROSS), None))


@pytest.mark.parametrize("first,second", [("3RD FLOOR CONSTRUCTION PLAN", "3RD FLOOR FINISH PLAN"), ("PROPOSED 3RD FLOOR PLAN", "EXISTING 3RD FLOOR PLAN"), ("3RD FLOOR PLAN", "3RD FLOOR REFLECTED CEILING PLAN"),
                                          ("3RD FLOOR PLAN", "REFLECTED CEILING PLAN")])
def test_two_halves_under_known_titles_are_both_read_and_held(first, second):
    def page(a, b):
        pg = Pg()
        gen.title_block(pg)
        for i, (text, rooms) in enumerate(((first, a), (second, b))):
            x, y = 170 + i * 750, 320
            plan(pg, x, y, rooms)
            pg.words(text, x + 60, y + 405)
            pg.words("SCALE: 1/8\" = 1'-0\"", x + 60, y + 420)
        return finish(pg)
    for a, b, same in ((WEST, WEST, True), (WEST, EAST, False), (EAST, WEST, False)):
        alone, paired, _ = GP.resolve_arch_only(D.pair_plan_sheets([row("A-103.00", "3RD FLOOR PLAN", 1)]), GP.masked(lambda _p: page(a, b)))
        got = (alone, paired)
        assert counted(got)[("A", "3")] == 1 and not paired["refused"]
        assert bool(alone[0].get("drawn_again")) is same and held(got) == ([] if same else [("A-103.00", ["3"])])
        assert may_be_parts(got) == ([] if same else [True])
