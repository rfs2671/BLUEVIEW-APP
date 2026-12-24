"""Where one plan lies on another: found over every place the two overlap, at one real size, the right way round, or refused with the reason."""
import math
import os
import random
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from lib import plan_sheet as PS  # noqa: E402
from lib import plan_structural as T  # noqa: E402


def plan(seed, w=700.0, h=420.0, n=26):
    """Straight walls of an invented plan: long lines with short crossings, no two rooms alike."""
    r, segs = random.Random(seed), []
    xs = sorted(r.uniform(0, w) for _ in range(n))
    ys = sorted(r.uniform(0, h) for _ in range(n // 2))
    for x in xs:
        a, b = sorted(r.sample(ys, 2))
        segs += [(x, a, x, b), (x + 6, a, x + 6, b), (x, a, x + 6, a), (x, b, x + 6, b)]
    for y in ys:
        a, b = sorted(r.sample(xs, 2))
        segs += [(a, y, b, y), (a, y + 6, b, y + 6), (a, y, a, y + 6), (b, y, b, y + 6)]
    return np.array(segs)


def ends(segs):
    return segs.reshape(-1, 2)


def turn(segs, m, about=(350.0, 210.0)):
    p = (segs.reshape(-1, 2) - about) @ np.array(m, float).T + about
    return p.reshape(-1, 4)


def sheet(segs, extra=()):
    s = np.vstack([segs, np.array(list(extra), float).reshape(-1, 4)]) if len(extra) else segs
    return {"corners": ends(s), "segs": [tuple(q) for q in s], "att": [(tuple(q), "A-WALL") for q in segs]}


def junk(seed, x, y, n=40, w=260.0, h=700.0):
    """A block of notes, a legend, a second drawing: corners that are not on the architect's plan."""
    r = random.Random(seed)
    return [(a, b, a + r.uniform(8, 60), b) for a, b in ((x + r.uniform(0, w), y + r.uniform(0, h)) for _ in range(n))]


ROT = lambda deg: ((math.cos(math.radians(deg)), -math.sin(math.radians(deg))), (math.sin(math.radians(deg)), math.cos(math.radians(deg))))


@pytest.mark.parametrize("seed, d, notes", [(0, (0, 0), None), (1, (430, 0), (1500, -200)), (2, (-900, 500), (1500, -200)), (3, (900, -700), None),
                                            (4, (30, 650), (-1400, 900)), (5, (430, 0), (-1400, 900)), (0, (0, 0), (1500, -200)), (1, (-300, 500), (-1400, 900))])
def test_a_plan_is_found_wherever_it_stands_on_its_sheet(seed, d, notes):
    a = plan(seed)
    keep = a[np.random.default_rng(seed).random(len(a)) < 0.6]                       # the engineer draws part of what the architect draws
    b = keep + np.array([*d, *d], float)
    got = PS.register_offset(sheet(a), sheet(b, junk(seed, *notes) if notes else ()))
    assert got["usable"], got["refused"]
    assert math.dist((got["dx"], got["dy"]), d) < 1.0


@pytest.mark.parametrize("seed", range(2))
def test_a_chance_place_near_the_middles_does_not_win_over_the_true_place_outside_the_window(seed):
    a = plan(seed)
    part = a[: len(a) // 5]
    b = np.vstack([a + np.array([800, 500, 800, 500.0]), part + np.array([10, 20, 10, 20.0])])   # a detail of one corner is drawn again near the middle
    got = PS.register_offset(sheet(a), sheet(b, junk(seed, -900, -900)))
    assert got["usable"] and math.dist((got["dx"], got["dy"]), (800, 500)) < 1.0


@pytest.mark.parametrize("seed", range(2))
def test_two_whole_copies_far_apart_are_two_places_and_neither_is_used(seed):
    a = plan(seed)
    b = np.vstack([a, a + np.array([1300, 0, 1300, 0.0])])
    assert not PS.register_offset(sheet(a), sheet(b))["usable"]


@pytest.mark.parametrize("seed", range(2))
def test_two_different_buildings_never_line_up(seed):
    assert not PS.register_offset(sheet(plan(seed)), sheet(plan(seed + 50) + 40.0))["usable"]


@pytest.mark.parametrize("seed, m", enumerate([((0, -1), (1, 0)), ((-1, 0), (0, -1)), ((0, 1), (-1, 0)), ((-1, 0), (0, 1)), ((1, 0), (0, -1)), ((0, 1), (1, 0)),
                                                ((0, -1), (-1, 0))]))
def test_a_turned_or_mirrored_plan_is_named_and_never_used(seed, m):
    got = PS.register_offset(sheet(plan(seed)), sheet(turn(plan(seed), m) + 25.0))
    assert not got["usable"] and got["turned"] and got["refused"].startswith("the sheet is drawn ")


@pytest.mark.parametrize("deg", [0.4, 1.0, 2.0, 5.0, -3.0])
def test_a_plan_turned_by_a_few_degrees_is_named_and_never_used(deg):
    got = PS.register_offset(sheet(plan(1)), sheet(turn(plan(1), ROT(deg))))
    assert not got["usable"] and got["turned"] == "turned by a few degrees"


def test_a_house_that_is_nearly_its_own_mirror_image_still_lines_up_as_drawn():
    half = plan(3, w=330)
    other = half * np.array([-1, 1, -1, 1.0]) + np.array([700, 0, 700, 0.0])
    own = plan(9, w=700, n=8)
    a = np.vstack([half, other, own])
    got = PS.register_offset(sheet(a), sheet(a + 15.0))
    assert got["usable"] and math.dist((got["dx"], got["dy"]), (15, 15)) < 1.0


# ── two scales ─────────────────────────────────────────────────────────────

class Paper:
    rotation = 0

    def __init__(self, segs, scale, layer="A-WALL"):
        self.width, self.height = 2592.0, 1728.0
        self.drawings = [{"items": [("l", tuple(s[:2]), tuple(s[2:]))], "layer": layer, "filled": False, "colour": (0, 0, 0), "width": 0.8,
                          "rect": (min(s[0], s[2]), min(s[1], s[3]), max(s[0], s[2]), max(s[1], s[3]))} for s in segs.tolist()]
        note = [(scale + '"', 300.0, 1600.0), ("=", 320.0, 1600.0), ("1'-0\"", 340.0, 1600.0)] if scale else []
        self.words = note
        self.directed_words = [(*w, "ltr") for w in note]


PPI = {"1/8": 0.75, "3/16": 1.125, "1/4": 1.5}


def lay(a_scale, o_scale, said_a=True, said_o=True, seed=2):
    from lib import plan_lineup as LU
    base = plan(seed) + np.array([200, 200, 200, 200.0])
    A = Paper(base * PPI[a_scale] / 1.5, a_scale if said_a else None)
    O = Paper(base * PPI[o_scale] / 1.5 + 60.0, o_scale if said_o else None)
    sa = PS.load_sheet(A)
    return LU.at_one_scale(PS.register_offset(sa, PS.load_sheet(O)), A, O, lambda p: PS.register_offset(sa, PS.load_sheet(p))), PPI[a_scale] / PPI[o_scale]


@pytest.mark.parametrize("a, o", [("1/4", "3/16"), ("3/16", "1/4"), ("1/4", "1/8"), ("1/8", "3/16"), ("3/16", "3/16")])
def test_two_printed_scales_are_brought_to_one_size(a, o):
    got, k = lay(a, o)
    assert got["usable"], got["refused"]
    assert float(got.get("scale") or 1.0) == pytest.approx(k)
    q = T.to_arch([[60.0 + 300 * PPI[o] / 1.5, 60.0 + 300 * PPI[o] / 1.5]], got)[0]             # one real point, from the other sheet onto the architect's
    assert math.dist(q, (300 * PPI[a] / 1.5, 300 * PPI[a] / 1.5)) < 1.0


@pytest.mark.parametrize("a, o, a_says", [("1/4", "3/16", True), ("1/8", "1/4", False), ("3/16", "1/8", True)])
def test_a_sheet_that_prints_no_scale_proves_it_by_the_line_up_or_says_so(a, o, a_says):
    got, k = lay(a, o, a_says, not a_says)
    assert got["usable"] and float(got["scale"]) == pytest.approx(k)


def test_a_sheet_of_unknown_scale_that_does_not_line_up_says_why():
    from lib import plan_lineup as LU
    A, O = Paper(plan(2) + 200.0, "1/4"), Paper(plan(77) + 200.0, None)
    sa = PS.load_sheet(A)
    got = LU.at_one_scale(PS.register_offset(sa, PS.load_sheet(O)), A, O, lambda p: PS.register_offset(sa, PS.load_sheet(p)))
    assert not got["usable"] and "prints no scale" in got["refused"]


def test_the_pipes_of_a_sheet_at_another_scale_land_at_their_real_place_and_size():
    from lib import plan_stacks as K
    reg = {"dx": 10.0, "dy": 20.0, "scale": 4 / 3, "usable": True}
    assert K.to_arch(300.0, 150.0, reg) == pytest.approx((390.0, 180.0))
    row = K.pipe_segment_row("t", {}, {}, [((0, 0), (30, 0), "P-SAN")], reg, True, [])
    assert row["segments"][0][:4] == [-10.0, -20.0, 30.0, -20.0] and row["segments_p"][0][:4] == [0, 0, 30, 0]
    assert row["registration"]["scale"] == pytest.approx(4 / 3)


# ── the walls' own proof ───────────────────────────────────────────────────

def near(margin, fraction=0.2, **kw):
    return dict({"usable": False, "refused": "registration not confident: margin 1.15 under 1.30 over the second peak", "margin": margin, "anchor_fraction": fraction,
                 "anchors": 60, "dx": 40.0, "dy": 30.0, "second_peak": [300.0, 200.0], "max_in": 0.9}, **kw)


def walls(d, seed=4):
    a = plan(seed)
    els = [{"element": "shear_wall", "attrs": {}, "polygon": [[s[0] + d[0], s[1] + d[1]], [s[2] + 6 + d[0], s[1] + d[1]], [s[2] + 6 + d[0], s[3] + d[1]], [s[0] + d[0], s[3] + d[1]]]}
           for s in a[::4] if s[0] == s[2]]
    els += [{"element": "shear_wall", "attrs": {}, "polygon": [[s[0] + d[0], s[1] + d[1]], [s[2] + d[0], s[1] + d[1]], [s[2] + d[0], s[1] + 6 + d[1]], [s[0] + d[0], s[1] + 6 + d[1]]]}
            for s in a[::4] if s[1] == s[3]]
    return els, {"att": [(tuple(s), "A-WALL") for s in a]}


def test_walls_that_choose_the_same_place_accept_a_margin_just_under_the_limit():
    els, arch = walls((40, 30))
    got = T.walls_prove(els, arch, near(1.15))
    assert got["usable"] and got["confirmed_by"] == "walls" and got["max_in"] >= 0.9


@pytest.mark.parametrize("d, reg", [((90, 30), near(1.15)), ((40, 30), near(1.05)), ((40, 30), near(1.15, 0.06)), ((40, 30), near(1.15, turned="mirrored")),
                                    ((40, 30), near(1.15, refused="two peaks tie: 30 anchors"))])
def test_walls_that_choose_another_place_or_too_little_else_accept_nothing(d, reg):
    els, arch = walls(d)
    assert not T.walls_prove(els, arch, reg)["usable"]


def test_one_scale_note_is_read_however_its_words_are_cut():
    from lib.plan_structural_concrete import printed_scales

    class W:
        def __init__(self, *t):
            self.directed_words = [(x, 0, 0, "ltr") for x in t]
    for t in (('1/4"', "=", "1'-0\""), ('1/4"', "=1'-0\""), ("1/4\"=1'-0\"",), ("1/4\"=", "1'-0\"")):
        assert printed_scales(W(*t)) == {1.5}, t
    assert printed_scales(W('1/4"', "THICK", "PLATE")) == set()


@pytest.mark.parametrize("known", [(3, 4), (3, 8), (1, 4), (3, 16), (1, 8), (3, 32), (1, 16), (3, 64), (1, 32)])
@pytest.mark.parametrize("cut", [0, 1, 2])
def test_a_scale_note_that_lost_its_stroke_is_that_scale_or_none(known, cut):
    from lib.plan_structural_concrete import printed_scales
    n, d = known
    words = [[f'{n}{d}"', "=", "1'-0\""], [f"{n}{d}\"=1'-0\""], [f'{n}{d}"', "=1'-0\""]][cut]
    page = type("W", (), {"directed_words": [(w, 0, 0, 0) for w in words]})()
    assert printed_scales(page) == {6.0 * n / d}


@pytest.mark.parametrize("note", ['12"', '7"', '25"', '316/4"', '5/7"', '1185"', '0/4"'])
def test_no_other_number_is_a_scale(note):
    from lib.plan_structural_concrete import printed_scales
    got = printed_scales(type("W", (), {"directed_words": [(w, 0, 0, 0) for w in (note, "=", "1'-0\"")]})())
    assert got <= {72.0}                       # 12 in to the foot is full size
