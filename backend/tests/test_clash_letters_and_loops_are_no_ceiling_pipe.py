"""A pipe layer holds more than pipes that run: the letters of the line's own name, ticks, and circles for the pipes that go up. Only the run is held
against the steel and the concrete as a run, over its dashes and its letters; a letter or a tick never makes a place, moves a depth or takes a place
away, and a circle is an upright pipe whatever strokes it is made of and whatever line touches it."""
import math
import os
import random
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lib import plan_clash as C                      # noqa: E402

A = {"page_id": "a3", "sheet_number": "A-103", "sheet_title": "THIRD FLOOR PLAN"}
PAGES = [dict(A), {"page_id": "s3", "sheet_number": "S-203", "sheet_title": "3RD FLOOR FRAMING PLAN"}, {"page_id": "p3", "sheet_number": "P-103", "sheet_title": "THIRD FLOOR PLUMBING PLAN"}]
REG = {"usable": True, "wall_check": True, "independently_confirmed": True, "margin": 4.0, "anchors": 5000, "best_peak_anchors": 900, "second_peak_anchors": 100, "corners_arch": 1000, "corners_other": 1000, "anchor_fraction": 0.9,
       "max_in": 1.0, "rms_in": 0.5, "wall_share_best": 0.5, "wall_share_second": 0.1, "dx": 0.0, "dy": 0.0}
S, V, T = "sanitary", 1.4, 3.0


def turned(segs, deg, about=(300.0, 300.0)):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    f = lambda x, y: [about[0] + (x - about[0]) * c - (y - about[1]) * s, about[1] + (x - about[0]) * s + (y - about[1]) * c]      # noqa: E731
    return [[*f(a, b), *f(x, y), k] for a, b, x, y, k in segs]


def letters(x, y, word, h=4.0):
    """Letters `h` high standing on both sides of the line at y, from x on: (strokes, width)."""
    shape = {"V": [(0, -1, 1, 1), (1, 1, 2, -1)], "S": [(2, -1, 0, -1), (0, -1, 0, 0), (0, 0, 2, 0), (2, 0, 2, 1), (2, 1, 0, 1)], "T": [(0, -1, 2, -1), (1, -1, 1, 1)],
             "D": [(0, -1, 0, 1), (0, 1, 1.4, 0.7), (1.4, 0.7, 1.4, -0.7), (1.4, -0.7, 0, -1)], "H": [(0, -1, 0, 1), (2, -1, 2, 1), (0, 0, 2, 0)], "W": [(0, -1, .6, 1), (.6, 1, 1.1, -1), (1.1, -1, 1.6, 1), (1.6, 1, 2.2, -1)]}
    out = []
    for n, ch in enumerate(word):
        x0 = x + n * h * 0.85
        out += [[x0 + a * h / 3.4, y + b * h / 2, x0 + c * h / 3.4, y + d * h / 2, S] for a, b, c, d in shape[ch]]
    return out, len(word) * h * 0.85


def lettered_line(x0, x1, y, word, dash, gap=1.6, start=0.0):
    """The line from x0 to x1 as a drafter's line type: dash, letters, dash ..."""
    segs, marks, x = [], [], x0 - start
    while x < x1:
        a, b = max(x, x0), min(x + dash, x1)
        if b - a >= 2.5:
            segs.append([a, y, b, y, S])
        x += dash + gap
        strokes, w = letters(x, y, word)
        if x > x0 + 3 and x + w + gap + 3 < x1:
            marks += strokes
        elif x < x1 and x + w + gap > x0:
            segs.append([max(x - gap, x0), y, min(x + w + gap, x1), y, S])
        x += w + gap
    return segs, marks


def circle_of(x, y, r, n=24, start=0.3, turn=2 * math.pi):
    p = [(x + r * math.cos(start + turn * k / n), y + r * math.sin(start + turn * k / n)) for k in range(n + 1)]
    return [[*a, *b, S] for a, b in zip(p, p[1:])]


def check(poly, segs, curves=(), material="steel"):
    el = {"record_type": "structure", "track": "filed", "level": "FLOOR_3", "element": "shear_wall", "tag": "SW 1", "label": "S-203 SW 1", "polygon_a": poly, "placement": "placed",
          "attrs": {"drawn_as": "at_level", **({"material": "concrete"} if material == "concrete" else {})}, "a_sheet": dict(A), "s_sheet": {"page_id": "s3", "sheet_number": "S-203"},
          "registration": dict(REG), "emit_version": 1, "refused": None}
    row = {"record_type": "pipe_segments", "track": "filed", "plumbing_sheet": "P-103", "plumbing_page_id": "p3", "arch_page_id": "a3", "a_sheet": dict(A), "segments": [list(s) for s in segs],
           "curves": [list(c) for c in curves], "registration": dict(REG), "placement_refused": None}
    return C.check_gated([el], [row], PAGES, scales={"a3": 1.125})


def places(res):
    """What the list rests on: kind, status and depth of every place found by a pipe that runs."""
    return sorted((f["kind"], st, round(f["overlap_in"], 1)) for st in ("flags", "within_tolerance") for f in res[st] if f.get("overlap_in") is not None and not _all_upright(f))


def _all_upright(f):
    return bool(f.get("pieces")) and all(p["piece"] == "upright" for p in f["pieces"])


def wall(x0, y0, x1, y1, deg=0):
    return [list(s[:2]) for s in turned([[x0, y0, 0, 0, 0], [x1, y0, 0, 0, 0], [x1, y1, 0, 0, 0], [x0, y1, 0, 0, 0]], deg)]


@pytest.mark.parametrize("material", ["steel", "concrete"])
@pytest.mark.parametrize("word", ["V", "ST", "DHW"])
@pytest.mark.parametrize("deg", [0, 90, 180, 37])
def test_letters_never_make_a_place(material, word, deg):
    """The line runs beside the wall, its letters reach into it."""
    segs, marks = lettered_line(200, 400, 300, word, 9)
    beside = wall(210, 301.2, 390, 309, deg)
    assert marks and places(check(beside, turned(segs, deg), material=material)) == []
    assert places(check(beside, turned(segs + marks, deg), material=material)) == []


@pytest.mark.parametrize("material", ["steel", "concrete"])
@pytest.mark.parametrize("seed", range(24))
def test_a_line_crossing_is_one_place_of_one_depth_wherever_the_dash_or_the_letter_falls(material, seed):
    rng = random.Random(seed)
    word, dash, deg = rng.choice(["V", "ST", "DHW"]), rng.uniform(4, 14), rng.choice([0, 90, 12, 151])
    y = 300 + rng.uniform(-1, 1)
    x0 = rng.uniform(290, 310)
    crossed = wall(x0, 250, x0 + 8, 350, deg)
    whole = places(check(crossed, turned([[200, y, 400, y, S]], deg), material=material))
    segs, marks = lettered_line(200, 400, y, word, dash, start=rng.uniform(0, dash))
    order = segs + marks
    rng.shuffle(order)
    assert len(whole) == 1
    assert places(check(crossed, turned(order, deg), material=material)) == whole


@pytest.mark.parametrize("material", ["steel", "concrete"])
def test_a_plain_dashed_line_is_one_line(material):
    crossed = wall(300, 250, 308, 350)
    whole = places(check(crossed, [[200, 300, 400, 300, S]], material=material))
    for start in (0, 2, 4, 6, 8):
        dashes = [[x, 300, x + 9, 300, S] for x in [200 + start + 13.5 * k for k in range(13)]]
        assert places(check(crossed, dashes, material=material)) == whole


def test_two_pipes_end_to_end_with_one_gap_stay_two():
    """No letters, no other gap like it: nothing says the pipe goes on through the wall."""
    assert places(check(wall(300, 250, 308, 350), [[200, 300, 298, 300, S], [312, 300, 400, 300, S]])) == []


@pytest.mark.parametrize("material", ["steel", "concrete"])
def test_a_tick_is_no_depth(material):
    line, tick = [[200, 300, 400, 300, S]], [[300, 297.5, 300, 302.5, S]]
    beside = wall(210, 301.2, 390, 309)
    assert places(check(beside, line + tick, material=material)) == []


@pytest.mark.parametrize("material", ["steel", "concrete"])
@pytest.mark.parametrize("deg", [0, 90, 37])
@pytest.mark.parametrize("two", [False, True])
def test_the_collar_of_a_fitting_is_the_pipe_at_its_full_width(material, deg, two):
    """A stroke squarely across the pipe, as long as the pipe's circle is wide: the pipe reaches that far, whether its line is one stroke or two there."""
    line = [[200, 300, 300, 300, S], [300, 300, 400, 300, S]] if two else [[200, 300, 400, 300, S]]
    ring, collar = circle_of(200, 300, 2.25), [[300, 297.75, 300, 302.25, S]]
    beside = wall(210, 301.2, 390, 309, deg)
    assert places(check(beside, turned(line + ring, deg), material=material)) == []
    got = places(check(beside, turned(line + ring + collar, deg), material=material))
    assert len(got) == 1 and got[0][2] == pytest.approx(1.05 / (1.5 if material == "steel" else 1.125), abs=0.06)
    # another length than the circle's, or its middle off the line: a tick
    for a, b in ((297.0, 303.0), (299.0, 303.5)):
        assert places(check(beside, turned(line + ring + [[300, a, 300, b, S]], deg), material=material)) == []


def test_a_stretch_of_pipe_between_two_collars_is_no_letter():
    """The pipe of a fitting: circle, collar, a short stretch, a gap where another pipe passes over it, the next collar and the pipe again."""
    from lib.plan_pipe_strokes import split
    segs = circle_of(200, 300, 2.25) + [[202.25, 300, 204.5, 300, S], [204.5, 297.75, 204.5, 302.25, S], [204.5, 300, 206.5, 300, S],
                                        [212, 297.75, 212, 302.25, S], [212, 300, 260, 300, S]]
    got = split(segs, [])
    held = lambda x: any(p["what"] == "straight" and min(q[0] for q in p["points"]) <= x <= max(q[0] for q in p["points"]) for p in got)      # noqa: E731
    assert sorted(round(p["points"][0][0], 1) for p in got if p["what"] == "collar") == [204.5, 212]
    assert held(203) and held(205.5) and held(240)
    ends = circle_of(100, 300, 2.25) + [[200, 300, 250, 300, S], [250, 297.75, 250, 302.25, S], [262, 297.75, 262, 302.25, S], [262, 300, 300, 300, S]]
    assert len([p for p in split(ends, []) if p["what"] == "collar"]) == 2                     # the ends of two pipes, each with its collar


def test_a_collar_is_known_by_any_pipe_circle_of_the_sheet_and_in_a_gap_of_the_dashes():
    from lib.plan_pipe_strokes import split
    collars = lambda segs: sorted(p["index"] for p in split(segs, []) if p["what"] == "collar")                       # noqa: E731
    mark = [[300, 297.75, 300, 302.25, S]]
    other = [[*s[:4], "vent"] for s in circle_of(100, 100, 2.25)]                                                     # another system's circle
    half = circle_of(100, 100, 2.25, turn=math.radians(280))                                                          # a circle left open where its line comes in
    assert collars(mark + [[200, 300, 400, 300, S]]) == []                                                            # nothing says how wide the pipes are
    for ring in (other, half):
        assert collars(mark + [[200, 300, 400, 300, S]] + ring) == [0]
    dashes = [[x, 300, x + 9, 300, S] for x in [208 + 13.5 * k for k in range(7)] + [302.5 + 13.5 * k for k in range(7)]]
    assert collars(mark + dashes + other) == [0]


@pytest.mark.parametrize("word", ["H", "T", "ST", "DHW"])
def test_letters_as_high_as_a_pipe_circle_are_letters_still(word):
    from lib.plan_pipe_strokes import split
    segs, marks = lettered_line(200, 400, 300, word, 9)
    got = split(segs + marks + circle_of(198, 300, 2.0), [])
    assert marks and not [p for p in got if p["what"] == "collar"] and len([p for p in got if p["what"] == "straight"]) == 1


@pytest.mark.parametrize("material", ["steel", "concrete"])
def test_a_short_branch_that_goes_on_is_no_tick(material):
    """Its far end meets another pipe: it is pipe."""
    beside = wall(210, 301.2, 390, 309)
    segs = [[200, 300, 400, 300, S], [300, 300, 300, 304, S], [300, 304, 350, 304, S]]
    assert places(check(beside, segs, material=material))


@pytest.mark.parametrize("touch", [False, True])
@pytest.mark.parametrize("how", ["straight pieces", "curves", "open"])
def test_a_circle_is_an_upright_pipe_in_the_concrete_whatever_it_is_made_of(how, touch):
    """In the concrete it is held by the rule for upright pipes, never "a ceiling pipe crosses"."""
    segs = circle_of(300, 304, 3.0) if how == "straight pieces" else circle_of(300, 304, 3.0, start=0.9, turn=math.radians(280)) if how == "open" else []
    curves = []
    if how == "curves":
        for q in range(4):
            p = [[300 + 3 * math.cos(math.pi / 2 * (q + k / 6)), 304 + 3 * math.sin(math.pi / 2 * (q + k / 6))] for k in range(7)]
            curves.append([p, S])
    if touch:
        segs = segs + [[300, 300.9, 300, 280, S]]                    # ends on the rim, outside the wall
    res = check(wall(250, 301.2, 350, 309), segs, curves, "concrete")
    got = res["flags"] + res["within_tolerance"]
    assert len(got) == 1 and "horizontal" not in got[0]["kind"], [f["kind"] for f in got]
    assert got[0]["entries"][0]["what"] == "riser"


def test_the_words_say_upright_pipe_not_lines_in_the_steel_wall():
    """A circle in a steel wall is no "drain line drawn in it"."""
    from tests import test_clash_steel_buildings as B
    ring = [[(x / B.PPI, y / B.PPI), (u / B.PPI, v / B.PPI)] for x, y, u, v, _k in circle_of(300, 304, 2.0)]
    wall_ = B.member("shear_wall", "3", (150, 200, 250, 206), "SW 1")
    said = str(B.payload([wall_], [B.line_run("3", *ring)]))
    assert "an upright drain pipe stands in it" in said and "lines are drawn in it" not in said
    beside = [[(x / B.PPI, y / B.PPI), (u / B.PPI, v / B.PPI)] for x, y, u, v, _k in circle_of(300, 298.5, 2.0)]     # reaches less far than the drawings line up
    said = str(B.payload([wall_], [B.line_run("3", *beside)]))
    assert "Drain pipes drawn at steel braced wall SW 1" in said and "an upright drain pipe stands at it" in said and "in this wall" not in said
    said = str(B.payload([wall_], [B.line_run("3", ((200, 150), (200, 250)))]))
    assert "drain lines are drawn in it" in said and "upright drain" not in said


def test_an_o_among_letters_is_a_letter_and_a_circle_by_itself_in_the_line_is_a_pipe():
    from lib.plan_pipe_strokes import split
    up = lambda segs: len([p for p in split(segs, []) if p["what"] == "upright"])                      # noqa: E731
    v, _w = letters(292.5, 300, "V")
    line = [[250, 300, 291, 300, S], [303, 300, 350, 300, S]]
    assert up(line + v + circle_of(299.5, 300, 1.8)) == 0
    assert up([[250, 300, 291, 300, S], [303, 300, 350, 300, S], [303, 297, 303, 303, S], [291, 300, 293.4, 300, S], [297.6, 300, 303, 300, S]] + circle_of(295.5, 300, 2.1)) == 1     # a fitting, its pipe and a tick
    assert up(line + circle_of(297, 300, 1.8)) == 1 and up(line + circle_of(297, 300, 6.0)) == 1


def test_a_box_a_fitting_and_a_corner_are_no_letters():
    """What goes on out of the gap, stands beside the line or closes on the line itself stays pipe."""
    from lib.plan_pipe_strokes import split
    n = lambda segs: len([p for p in split(segs, []) if p["what"] == "straight"])                      # noqa: E731
    corner = [[200, 300, 250, 300, S], [250, 300, 250, 340, S]]
    assert n(corner) == 2
    offset = [[200, 300, 250, 300, S], [250, 300, 256, 306, S], [256, 306, 300, 306, S]]
    assert n(offset) == 3
    branch = [[200, 300, 250, 300, S], [260, 300, 300, 300, S], [255, 296, 255, 330, S], [251, 296, 255, 296, S]]
    assert n(branch) == 4


@pytest.mark.parametrize("seed", range(40))
def test_strokes_that_meet_repeat_or_have_no_length_stop_nothing(seed):
    """Real sheets draw a dash twice, end two dashes at one point and leave strokes of no length. None of it may stop the check of the whole set."""
    import random
    from lib import plan_pipe_strokes as S
    rnd = random.Random(seed)
    step = rnd.choice((0.5, 1.0, 2.0, 4.0))
    at = lambda: (step * rnd.randint(0, 24), step * rnd.randint(0, 3))          # noqa: E731
    segs, curves = [], []
    for _ in range(rnd.randint(2, 70)):
        (x, y), (u, v) = at(), at()
        if rnd.random() < 0.6:
            v = y
        segs.append((x, y, u, v, rnd.choice(("sanitary", "vent"))))
    for _ in range(rnd.randint(0, 6)):
        curves.append(([at() for _ in range(rnd.randint(1, 5))], "sanitary"))
    got = S.split(segs, curves)
    assert all(r["points"] for r in got)


def test_a_dash_drawn_over_the_end_of_another_with_small_strokes_between_is_read():
    from lib import plan_pipe_strokes as S
    segs = [(0, 0, 40, 0, "vent"), (40, 0, 80, 0, "vent"), (39, 0, 41, 0, "vent"), (39, 0, 39, 2, "vent"), (41, 0, 41, 2, "vent")]
    assert any(r["what"] == "straight" for r in S.split(segs, []))
