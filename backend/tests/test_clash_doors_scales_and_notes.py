"""Doors in walls of any thickness, plans of any scale, notes with two directions, and a corridor beside a door set back in its wall."""
import itertools
import math
from types import SimpleNamespace

import numpy as np
import pytest

from lib import plan_clash_more as M
from lib import plan_clash_rooms as R
from lib import plan_clash_run as RUN
from lib import plan_clash_steel as T
from tests.test_clash_pipes_in_open_floor import CORR, column, plan, width_of

PPI = {'1/8"': 0.75, '3/16"': 1.125, '1/4"': 1.5}


def door_wall(leaf, thick, ppi, pieces=16, quarter=0, mirror=False, dashed=False):
    """a straight wall with a hinged door: jambs across the wall at both ends of the opening, the leaf square to it. Returns (lines, to page)"""
    c, s = math.cos(math.radians(90 * quarter)), math.sin(math.radians(90 * quarter))
    f = -1.0 if mirror else 1.0
    at = lambda x, y: (500 + (f * x * c - y * s) * ppi, 500 + (f * x * s + y * c) * ppi)
    out = []
    line = lambda a, b, p, q: out.append((*at(a, b), *at(p, q)))
    for y in (0, thick):
        line(-120, y, 0, y)
        line(leaf, y, leaf + 120, y)
    line(0, 0, 0, thick)
    line(leaf, 0, leaf, thick)
    line(0, 0, 0, -leaf)
    line(1.5, 0, 1.5, -leaf)
    line(0, -leaf, 1.5, -leaf)
    p = [(leaf * math.sin(a), -leaf * math.cos(a)) for a in np.linspace(0, math.pi / 2, pieces + 1)]
    for i, (a, b) in enumerate(zip(p[:-1], p[1:])):
        if not dashed or i % 2 == 0:
            line(*a, *b)
    return np.array(out), at


@pytest.mark.parametrize("thick", [4, 5, 6, 8, 10, 12, 14])
@pytest.mark.parametrize("quarter, mirror", itertools.product(range(4), (False, True)))
def test_a_post_in_a_door_is_seen_in_a_wall_of_any_thickness(thick, quarter, mirror):
    for leaf, ppi, pieces in itertools.product((24, 30, 36, 42), PPI.values(), (8, 16)):
        S, at = door_wall(leaf, thick, ppi, pieces, quarter, mirror)
        c = (leaf / 2, thick / 2)
        post = [at(c[0] + a, c[1] + b) for a, b in ((-3, -3), (3, -3), (3, 3), (-3, 3))]
        got = [o for o in T.openings_at(S, post, ppi) if o["what"] == "door"]
        assert len(got) == 1, (leaf, ppi, pieces)
        assert abs(got[0]["wide_in"] - leaf) <= 1.0, (leaf, ppi, pieces, got[0]["wide_in"])


@pytest.mark.parametrize("thick", [6, 12])
def test_a_dashed_swing_ends_at_the_far_jamb_too(thick):
    S, at = door_wall(36, thick, 1.5, 24, dashed=True)
    (d,) = R.door_swings(S, S, *at(18, 3), 1.5)
    assert math.dist(d["shut"], at(36, 0)) <= 1.5 * 1.5


@pytest.mark.parametrize("ppi", PPI.values())
@pytest.mark.parametrize("dashes", [((0, 4.3), (10.4, 16.6), (23.5, 27.3)), ((1, 7), (12, 18), (22, 28)), ((3, 6), (15, 18), (24, 27))])
@pytest.mark.parametrize("hinge_off", [0.0, 0.6, 1.2])
def test_a_door_drawn_half_open_with_a_few_dashes_is_still_a_door(ppi, dashes, hinge_off):
    """The leaf stands at 30 degrees, three short dashes of its swing are drawn, and the leaf's corner is not quite the middle of the swing."""
    at = lambda x, y: (500 + x * ppi, 500 + y * ppi)
    on = lambda deg, r: (r * math.cos(math.radians(deg)), 6 + r * math.sin(math.radians(deg)))
    out = [(*at(-120, y), *at(0, y)) for y in (0, 6)] + [(*at(36, y), *at(156, y)) for y in (0, 6)] + [(*at(x, 0), *at(x, 6)) for x in (0, 36)]
    far, off = on(30, 36), (-0.9, 1.5)
    a, b = (hinge_off * 0.7, 6 + hinge_off * 0.7), far
    out += [(*at(*a), *at(*b)), (*at(a[0] + off[0], a[1] + off[1]), *at(b[0] + off[0], b[1] + off[1])), (*at(*b), *at(b[0] + off[0], b[1] + off[1]))]
    out += [(*at(*on(p, 36)), *at(*on(q, 36))) for p, q in dashes]
    S = np.array(out)
    (d,) = R.door_swings(S, S, *at(33, -4), ppi)
    assert R.at_door([d], *at(33, -4), ppi)


# ── the scale of the architect's plan ──
class Page:
    def __init__(self, segs, note):
        self.drawings = [{"items": [("l", (a, b), (c, d))], "colour": (0, 0, 0), "width": 0.5, "filled": False, "layer": "", "rect": (0, 0, 1, 1)} for a, b, c, d in segs]
        self.directed_word_boxes = [(t, 100 + 30 * i, 600, 126 + 30 * i, 610, "ltr") for i, t in enumerate(["SCALE:", note, "=", "1'-0\""])] if note else []

    def close(self):
        pass


def _steel(note, thick=8):
    ppi = PPI[note or '1/8"']
    S, at = door_wall(36, thick, ppi)
    post = [list(at(18 + a, thick / 2 + b)) for a, b in ((-3, -3), (3, -3), (3, 3), (-3, 3))]
    pg = Page(S.tolist(), note)
    page = {"page_id": "A1", "sheet_number": "A-101", "sheet_title": "1ST FLOOR PLAN"}
    ref = {"page_id": "A1", "sheet_number": "A-101"}
    row = {"track": "t", "level": "FLOOR_1", "element": "post", "polygon_a": post, "a_sheet": ref, "s_sheet": {"sheet_number": "S-101"}, "registration": {"max_in": 0.0}}
    job = {"by_track": [("t", [page])], "structure": [row], "plumbing": [], "sleeve_sheets": [], "scales": {}}
    scales = RUN._scales(job, lambda p: pg) if hasattr(RUN, "_scales") else {}
    return M.Ctx(structure=[row], pages=[page], open_page=lambda p: pg, gated={"structure": [row]}, scales=scales, facts={}, result={})


@pytest.mark.parametrize("note", PPI)
def test_the_same_door_and_width_at_every_scale(note):
    items = T.clash_more(_steel(note))["items"]
    assert [i["title"] for i in items] == ["Door drawn where a steel post stands"]
    assert "about 3 ft wide" in items[0]["note"]


def test_without_a_scale_nothing_is_measured_and_the_check_is_named():
    got = T.clash_more(_steel(None))
    assert not got["items"]
    (line,) = [l for l in got["lines"] if l["state"] == "not_compared" and "scale could not be read" in str(l)]
    assert "Windows and doors" in str(line) and "floor 1" in str(line)


# ── a note with two directions ──
@pytest.mark.parametrize("text, want", [('71 7 UP 7J DN', "unclear"), ('2" UP 3" DN', "unclear"), ('2" UP', "up"), ('3" DN', "down"), ('2" CW UP & DN', "down"),
                                        ('2" CW UP 8 DN', "down"), ("UP&DN", "down"), ("DN 2 UP", "unclear")])
def test_up_and_dn_beside_one_pipe_are_not_made_into_down(text, want):
    assert R.ocr_way({"note_ocr": {"right": text}}) == want


def test_two_sides_that_disagree_are_told_as_both_read():
    row = {"note_ocr": {"left": "UP", "right": "DN"}, "note_lines": []}
    assert R.way([row]) == "unclear" and R.ocr_said(row) == ["UP", "DN"]
    said = R._way_words("unclear", 1, [], R.ocr_said(row))
    assert said == "UP and DN were both read near this pipe; which one belongs to it could not be told. Check on site."
    assert "up and down through this floor" in R._way_words("down", 1, [], ["UP", "DN"])
    assert "go down" not in said and "goes down" not in said


# ── a door set back in the wall of a corridor ──
def _recess(deep, at=(300, 344), thick=10.0, turn=0.0):
    p = plan(60.0, turn=turn)
    p.drawings = []
    p.wall_x(-5, 0, 480)
    lo, hi = at
    p.wall_x(60, 0, 480, gaps=[at], t=thick)
    for y in dict.fromkeys((60 + deep, 60 + thick)):
        p.line((lo, y), (hi, y))
    p.wall_x(-160, 0, 480)
    p.wall_x(220, 0, 480)
    for x in (-5, 480):
        p.wall_y(x, -160, 225)
    return p


@pytest.mark.parametrize("deep", [0, 2, 4, 5, 6, 8, 10])
@pytest.mark.parametrize("turn", [0.0, 90.0])
def test_a_wall_across_a_door_set_back_takes_nothing_from_the_corridor(deep, turn):
    p = _recess(deep, turn=turn)
    items, _ = width_of(p, [column(p, 280, 60, 364, 70, element="shear_wall", tag="SW1")], [CORR(p)])
    assert items == []


@pytest.mark.parametrize("deep", [5, 10])
def test_a_wall_that_stands_out_past_the_face_is_measured_from_the_face(deep):
    p = _recess(deep)
    items, _ = width_of(p, [column(p, 280, 46, 364, 70, element="shear_wall", tag="SW1")], [CORR(p)])
    assert len(items) == 1 and "about 3 ft 10 in" in items[0]["title"] and "of 5 ft" in items[0]["note"], items


# ── a swing drawn as a few straight strokes ─────────────────────────────────────────────────

def _few_strokes(ppi, strokes, outside, quarter=0, mirror=False, leaf=34.0, breaks=None):
    """A door leaf and its swing of a few straight strokes, the corners outside the circle or on it."""
    R = leaf * ppi
    turn = np.linspace(0.0, math.pi / 2, strokes + 1) if not outside else np.concatenate([[0.0], (np.arange(strokes - 1) + 0.5) * math.pi / 2 / (strokes - 1), [math.pi / 2]])
    out = 1.0 / math.cos(math.pi / 4 / (strokes - 1)) if outside else 1.0
    pts = [(R * (out if 0 < i < strokes else 1.0) * math.cos(a), R * (out if 0 < i < strokes else 1.0) * math.sin(a)) for i, a in enumerate(turn)]
    lines = [(0.0, 0.0, *pts[0])] + [(*a, *b) for k, (a, b) in enumerate(zip(pts, pts[1:])) if k != breaks]
    c, s = [(1, 0), (0, 1), (-1, 0), (0, -1)][quarter]
    put = lambda x, y: (300 + c * x - s * (-y if mirror else y), 300 + s * x + c * (-y if mirror else y))
    return np.array([[*put(*q[:2]), *put(*q[2:])] for q in lines], float), put(*pts[-1])


@pytest.mark.parametrize("ppi", [0.75, 1.125, 1.5])
@pytest.mark.parametrize("strokes, outside", [(3, True), (3, False), (4, True), (5, False), (6, True)])
@pytest.mark.parametrize("quarter, mirror", [(0, False), (1, True), (2, False), (3, True)])
def test_a_swing_of_a_few_straight_strokes_is_a_door(ppi, strokes, outside, quarter, mirror):
    S, shut = _few_strokes(ppi, strokes, outside, quarter, mirror)
    door, = R.door_swings(S, S, 300 + 10 * ppi, 300 + 10 * ppi, ppi)
    assert math.dist(door["hinge"], (300, 300)) < 0.01 and math.dist(door["shut"], shut) < 0.01 and abs(door["leaf_in"] - 34.0) < 0.1
    assert len(R.without_doors(S, [door], ppi)) == 0


@pytest.mark.parametrize("breaks", [0, 1, 2])
def test_strokes_that_do_not_go_from_the_leaf_to_the_jamb_are_no_swing(breaks):
    S, _shut = _few_strokes(1.125, 3, True, breaks=breaks)
    assert R.door_swings(S, S, 310, 310, 1.125) == []


def test_the_corner_of_a_box_beside_a_line_is_no_swing():
    S = np.array([(300, 300, 338, 300), (338, 300, 338, 338), (338, 338, 300, 338), (300, 338, 300, 300)], float)
    assert R.door_swings(S, S, 310, 310, 1.125) == []


@pytest.mark.parametrize("short", [0.94, 0.96, 1.0, 1.04])
@pytest.mark.parametrize("strokes", [3, 5, 8])
def test_a_column_at_the_jamb_takes_nothing_from_a_door_whose_swing_is_drawn_a_little_short(short, strokes):
    ppi, leaf = 1.125, 36.0
    S, _shut = _few_strokes(ppi, strokes, False, leaf=leaf)
    S = np.vstack([S[:1], 300 + (S[1:] - 300) * short])
    door, = R.door_swings(S, S, 310, 310, ppi)
    assert abs(math.dist(door["shut"], door["hinge"]) - leaf * ppi) < 0.01
    jamb = 300 + leaf * ppi - 1.0 * ppi                        # the column's face stands one inch inside the leaf's length
    assert R.in_door([door], [[298, jamb], [309, jamb], [309, jamb + 27], [298, jamb + 27]], ppi) is None
    deep = R.in_door([door], [[298, jamb - 9 * ppi], [309, jamb - 9 * ppi], [309, jamb + 27], [298, jamb + 27]], ppi)
    assert deep and abs(deep["takes_in"] - 10.0) < 0.1
