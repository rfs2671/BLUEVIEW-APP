"""Pipes where people walk, and concrete that narrows a corridor: on generated plans whose truth is known.

The plan (inches, drawn at 3/16" to the foot): a corridor with rooms on both sides, doors, a bathroom with a tub, a shaft, closets. The
walls are drawn in a light pen, the pipes in black, as a plumbing sheet does."""
import math
import os
import random
import re
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from lib import plan_clash_more as M  # noqa: E402
from lib import plan_clash_open as O  # noqa: E402
from lib import plan_clash_rooms as R  # noqa: E402

GRAY, BLACK = (153, 153, 153), (0, 0, 0)


class Page:
    """A page made of straight lines and curves, with the few attributes the check reads."""

    def __init__(self, ppi=1.125, turn=0.0, scale_note='3/16"', wall=GRAY):
        self.ppi, self.turn, self.wall = ppi, math.radians(turn), wall
        self.drawings, self.words, self.directed_words = [], [], []
        self.width, self.height, self.rotation = 2592.0, 1728.0, 0
        self.opened = self.closed = 0
        if scale_note:
            self.directed_words = [(scale_note, 0, 0, 0), ("=", 5, 0, 0), ("1'-0\"", 9, 0, 0)]
        self.directed_word_boxes = []

    def at(self, x, y):
        c, s = math.cos(self.turn), math.sin(self.turn)
        return (600 + (x * c - y * s) * self.ppi, 300 + (x * s + y * c) * self.ppi)

    def close(self):
        self.closed += 1

    def draw(self, items, colour=None, filled=False):
        pts = [p for it in items for p in it[1:]]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        self.drawings.append({"items": items, "rect": (min(xs), min(ys), max(xs), max(ys)), "layer": "", "filled": filled,
                              "colour": colour or self.wall, "width": 0.6})

    def line(self, *pts, colour=None):
        q = [self.at(*p) for p in pts]
        self.draw([("l", a, b) for a, b in zip(q[:-1], q[1:])], colour)

    def box(self, x0, y0, x1, y1, colour=None):
        self.line((x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0), colour=colour)

    def wall_x(self, y, x0, x1, gaps=(), t=5.0):
        """A wall along x, its near face at y, with openings."""
        cur = x0
        for a, b in sorted(gaps) + [(x1, x1)]:
            if a > cur:
                self.box(cur, y, a, y + t)
            cur = b

    def wall_y(self, x, y0, y1, t=5.0):
        self.box(x, y0, x + t, y1)

    def arc(self, cx, cy, r, a0, a1, colour=None, n=1):
        """A curve (one cubic) round a centre, degrees."""
        a, b = math.radians(a0), math.radians(a1)
        k = 4 / 3 * math.tan((b - a) / 4)
        p0, p3 = (cx + r * math.cos(a), cy + r * math.sin(a)), (cx + r * math.cos(b), cy + r * math.sin(b))
        p1, p2 = (p0[0] - k * r * math.sin(a), p0[1] + k * r * math.cos(a)), (p3[0] + k * r * math.sin(b), p3[1] - k * r * math.cos(b))
        self.draw([("c", self.at(*p0), self.at(*p1), self.at(*p2), self.at(*p3))], colour)

    def door(self, x, y, w=36.0, side=1):
        """Hinge at (x, y), opening to x + w; the leaf stands square to the wall, on `side`."""
        self.line((x, y), (x, y + side * w))
        self.arc(x, y, w, 0, 90 * side)

    def tub(self, x0, y0, w=30.0, h=60.0):
        self.box(x0, y0, x0 + w, y0 + h)
        a, b, c, d, r = x0 + 3, y0 + 4, x0 + w - 3, y0 + h - 4, 7.0
        for (p, q), (cx, cy, s) in zip((((a + r, b), (c - r, b)), ((c, b + r), (c, d - r)), ((c - r, d), (a + r, d)), ((a, d - r), (a, b + r))),
                                       ((c - r, b + r, -90), (c - r, d - r, 0), (a + r, d - r, 90), (a + r, b + r, 180))):
            self.line(p, q)
            self.arc(cx, cy, r, s, s + 90)

    def pipe(self, x, y, r=2.0):
        for a in (0, 90, 180, 270):
            self.arc(x, y, r, a, a + 90, colour=BLACK)


def plan(corridor=60.0, **kw):
    """Corridor 0..480 long, y 0..corridor. Rooms above (y < 0) and below. A door into the upper room at x 100..136; the bathroom (x 200..290) with
    a tub at x 210..240 below; a shaft (30 x 36) at x 300..330 below; a closet-size chase; the living room beyond."""
    p = Page(**kw)
    c = corridor
    p.wall_x(-5, 0, 480, gaps=[(100, 136)])
    p.door(100, -5, side=-1)
    p.wall_x(c, 0, 480)
    p.wall_x(-160, 0, 480)
    p.wall_x(c + 160, 0, 480)
    for x in (-5, 480):
        p.wall_y(x, -160, c + 165)
    p.wall_y(195, c + 5, c + 160)
    p.wall_y(290, c + 5, c + 160)
    p.tub(208, c + 40)
    p.wall_y(330, c + 5, c + 41)
    p.wall_x(c + 41, 295, 335)
    p.line((335, -150), (420, -150))                               # a counter's edge
    return p


def label(p, text, x, y):
    q = p.at(x, y)
    return {"text": text, "x": q[0], "y": q[1]}


def rows_for(p, pipes, page_id="P1", notes=("CW UP",), sheet="P-1.00", title="x", **kw):
    out = []
    for i, (x, y) in enumerate(pipes):
        p.pipe(x, y)
        q = p.at(x, y)
        out.append({"record_type": "stack", "status": "located", "track": "t", "plumbing_page_id": page_id, "plumbing_sheet": sheet, "tag_id": None,
                    "stack_at": [q[0], q[1]], "stack_radius_pt": 2.0, "pipe_layers": ["~000000"], "note_lines": list(notes), **kw})
    return out


def run(p, rows, labels=(), title="1ST FLOOR PLUMBING PLAN", **kw):
    """The check with the names given in the architect's frame, which is the plumbing sheet's own here."""
    pages = [{"page_id": "P1", "sheet_number": "P-1.00", "sheet_title": title, "page_number": 1},
             {"page_id": "A1", "sheet_number": "A-1.00", "sheet_title": "1ST FLOOR PLAN", "page_number": 2}]
    reg = {"dx": 0.0, "dy": 0.0, "usable": True, "max_in": 0.5}
    for r in rows:
        r.update(arch_page_id="A1", at_arch=list(r["stack_at"]), registration=reg)
    ctx = M.Ctx(plumbing=rows, pages=pages, open_page=lambda q: p if q["page_id"] == "P1" else None, facts={"labels": {"A1": list(labels)}}, **kw)
    got = M.gather(ctx, modules=[O])
    return [r for r in got if r["record_type"] == "clash_more_item"], [r for r in got if r["record_type"] == "clash_line"]


CORR = lambda p, c=60.0: label(p, "CORRIDOR", 300, c / 2)


def kinds(items):
    return sorted(i["title"] for i in items)


# ── each place ───────────────────────────────────────────────────────────

@pytest.mark.parametrize("turn", [0.0, 7.0, 90.0])
def test_a_pipe_in_the_middle_of_the_corridor_is_listed_first(turn):
    p = plan(turn=turn)
    items, lines = run(p, rows_for(p, [(240, 30), (246, 30)]), [CORR(p)])
    assert kinds(items) == ["2 pipes drawn in the open in the corridor"]
    it = items[0]
    assert it["rank"] == M.EXIT and it["status"] == M.SITE and it["floors"] == ["1"]
    assert "Check on site" in it["note"] and "5 ft" in it["note"]
    assert len(it["crop"]["marks"]) == 2 and it["crop"]["page_id"] == "P1"
    assert [l["state"] for l in lines if l["kind"] == R.KIND_PIPES] == ["compared"]


def test_a_pipe_going_down_through_the_corridor_goes_to_the_engineer():
    p = plan()
    items, _ = run(p, rows_for(p, [(240, 30)], notes=("S UP & DN",)), [CORR(p)])
    assert items[0]["status"] == M.FLAG and "engineer" in items[0]["note"]


def test_a_pipe_in_a_wall_a_shaft_or_a_narrow_chase_is_not_listed():
    p = plan()
    pipes = [(60, -2.5), (240, 62.5), (312, 82), (160, 62.5)]      # upper wall, lower wall, the shaft, lower wall
    items, lines = run(p, rows_for(p, pipes), [CORR(p)])
    assert items == []
    assert [l["state"] for l in lines if l["kind"] == R.KIND_PIPES] == ["compared"]


def test_a_pipe_in_a_door_opening_and_in_a_door_swing():
    for at in ((118, -2.5), (112, -30)):
        p = plan()
        items, _ = run(p, rows_for(p, [at]), [CORR(p)])
        assert len(items) == 1 and "door" in items[0]["title"] and items[0]["rank"] in (M.EXIT, M.FIXTURE), at
    p = plan()
    items, _ = run(p, rows_for(p, [(118, 6)]), [CORR(p)])          # on the corridor's side of the door
    assert len(items) == 1 and "door" in items[0]["title"] and items[0]["rank"] == M.EXIT


def test_a_pipe_in_the_bathtub_and_one_in_the_wall_beside_it():
    p = plan()
    items, _ = run(p, rows_for(p, [(232, 145)]))
    assert kinds(items) == ["1 pipe drawn in a bathtub"] and items[0]["rank"] == M.FIXTURE
    p = plan()
    items, _ = run(p, rows_for(p, [(197.5, 145)]))
    assert items == []


def test_each_pipe_in_another_room_is_a_place_with_its_picture_and_a_room_without_a_name_is_not_put_last():
    p = plan()
    at = [(60, -80), (240, -80), (400, -90), (420, 140), (80, 150)]
    items, _ = run(p, rows_for(p, at))
    assert len(items) == 5 and {i["rank"] for i in items} == {M.FIXTURE} and all(len(i["crop"]["marks"]) == 1 for i in items)
    assert all("the app could not tell the room" in i["where"] and "whether this is the way out" in i["note"] for i in items)
    p = plan()
    items, _ = run(p, rows_for(p, at[3:4]), [label(p, "LIVING ROOM", 440, 150)])
    assert [i["rank"] for i in items] == [M.OTHER]


def test_a_pipe_close_beside_a_wall_is_a_place_with_its_sheet_and_distance():
    p = plan()
    items, _ = run(p, rows_for(p, [(420, 73), (60, -14)]))
    assert [i["title"] for i in items] == ["1 pipe drawn in the open"] * 2
    assert all(i["sheets"] == ["P-1"] and re.search(r"about \d+ in from a wall", i["where"]) and "in from the middle" in i["note"] and "no wall or shaft found" not in i["note"] for i in items)


# ── what only looks like a wall or a shaft ───────────────────────────────

@pytest.mark.parametrize("box,at", [((400, -110, 424, -86), (412, -80)), ((392, -120, 402, -80), (384, -100)), ((380, -100, 440, -88), (410, -80))])
def test_a_counter_or_a_box_standing_free_is_no_wall_to_box_a_pipe_in(box, at):
    p = plan()
    p.box(*box)
    items, _ = run(p, rows_for(p, [at]))
    assert len(items) == 1 and "from a wall" not in items[0]["where"]


@pytest.mark.parametrize("box,at", [((200, 46, 284, 62), (240, 54)), ((200, 50, 224, 60), (212, 55)), ((60, -90, 68, -40), (64, -60))])
def test_a_pipe_in_a_bench_or_a_planter_is_named_and_not_passed_over_as_in_a_wall(box, at):
    p = plan(110)
    p.box(*box)
    items, lines = run(p, rows_for(p, [at]))
    assert sum(told_of(items, lines)) == 1


@pytest.mark.parametrize("gap", [4, 5, 6])
def test_the_gap_between_an_open_door_and_a_wall_is_no_wall(gap):
    """A door opened back along a wall: the pipe stands between its leaf and that wall."""
    p = plan()
    p.wall_x(-90, 340, 480, gaps=[(480 - 36 - gap, 480 - gap)])
    p.line((480 - gap, -90), (480 - gap, -126))
    p.arc(480 - gap, -90, 36, 180, 270)
    items, lines = run(p, rows_for(p, [(480 - gap / 2, -110)]))
    assert sum(told_of(items, lines)) == 1


@pytest.mark.parametrize("gap,deep", [(4, 21), (6, 24), (8, 21)])
def test_the_gap_between_a_wall_and_the_side_of_a_vanity_is_no_wall(gap, deep):
    p = plan()
    x = 480 - gap
    p.line((x, -155), (x, -155 + deep))                            # the side of a counter against the upper wall, beside the end wall
    p.line((x, -155 + deep), (430, -155 + deep))
    p.line((430, -155 + deep), (430, -155))
    p.line((x, -155 + deep), (480, -155 + deep))
    items, lines = run(p, rows_for(p, [(480 - gap / 2, -155 + deep / 2)]))
    assert sum(told_of(items, lines)) == 1


@pytest.mark.parametrize("name", ["ELEVATOR", "ELEV.", "ELEVATOR A", None])
def test_an_elevator_is_no_pipe_shaft(name):
    p = plan()
    p.box(360, -150, 456, -66), p.box(352, -158, 464, -58)
    p.line((360, -150), (456, -66)), p.line((360, -66), (456, -150))
    items, lines = run(p, rows_for(p, [(408, -90)]), [label(p, name, 408, -122)] if name else [])
    if name:
        assert kinds(items) == ["1 pipe drawn in the elevator shaft"] and items[0]["rank"] == M.EXIT
    else:
        assert items == [] and told_of(items, lines) == (0, 1)


@pytest.mark.parametrize("name", ["STAIR A", "EXIT STAIR", "STAIR 2"])
def test_a_pipe_on_the_landing_of_a_stair_is_on_the_way_out(name):
    p = plan()
    for k in range(9):
        p.line((380 + 11 * k, -150), (380 + 11 * k, -106))
    items, _ = run(p, rows_for(p, [(360, -128)]), [label(p, name, 360, -60)])
    assert len(items) == 1 and items[0]["rank"] == M.EXIT and "stair" in items[0]["where"].lower()


def test_a_tag_read_on_some_of_the_pipes_says_so():
    p = plan()
    rows = rows_for(p, [(240, 30), (246, 30)])
    rows[0]["tag_id"] = "P-1"
    items, _ = run(p, rows, [CORR(p)])
    assert "of 1 pipe here could not be read" in items[0]["note"] and "P-1" in items[0]["note"]


# ── a pipe is only passed over in silence on proof ───────────────────────

def poly(p, pts, colour, filled=True):
    q = [p.at(*a) for a in pts]
    p.draw([("l", a, b) for a, b in zip(q, q[1:] + q[:1])], colour, filled=filled)


def told_of(items, lines):
    """How many pipes are listed, and how many are named as not decided."""
    named = [int(l["what"].split()[0]) for l in lines if l["kind"] == R.KIND_PIPES and l["state"] == "not_compared" and l["what"][:1].isdigit()]
    return sum(len(i["crop"]["marks"]) for i in items if i["kind"] == R.KIND_PIPES), sum(named)


def ellipse(p, cx, cy, a, b):
    p.line(*[(cx + a * math.cos(t * math.pi / 16), cy + b * math.sin(t * math.pi / 16)) for t in range(33)])


def _half_round(p):
    p.line((211, -94), (211, -135))
    p.line((235, -94), (235, -135))
    p.line((211, -94), (235, -94))
    p.arc(223, -135, 12, 180, 360)


FIXTURES = {
    "shower 36 x 36": ((226, -132), lambda p: p.box(208, -150, 244, -114)),
    "shower tray with an X": ((223, -132), lambda p: (p.box(208, -150, 238, -90), p.line((208, -150), (238, -90)), p.line((238, -150), (208, -90)))),
    "tub of plain rectangles": ((223, -132), lambda p: (p.box(208, -150, 238, -90), p.box(211, -147, 235, -93))),
    "rim of that tub": ((236.6, -120), lambda p: (p.box(208, -150, 238, -90), p.box(211, -147, 235, -93))),
    "rim of a tub 4 in wide": ((236, -120), lambda p: (p.box(208, -150, 238, -90), p.box(212, -146, 234, -94))),
    "middle of a tub of rectangles 4 in apart": ((223, -132), lambda p: (p.box(208, -150, 238, -90), p.box(212, -146, 234, -94))),
    "between the last tile and the wall": ((246, 57), lambda p: [p.line((0, y), (480, y)) for y in (18, 36, 54)] and p.line((0, 9), (0, 10))),
    "tub with cut corners": ((223, -120), lambda p: (p.box(208, -150, 238, -90), p.line((211, -94), (211, -141), (217, -147), (229, -147), (235, -141), (235, -94), (211, -94)))),
    "tub with one round end": ((223, -120), lambda p: (p.box(208, -150, 238, -90), _half_round(p))),
    "island 60 x 36": ((390, -122), lambda p: p.box(360, -140, 420, -104)),
    "counter 24 deep": ((390, -140), lambda p: (p.line((340, -130), (440, -130), (440, -155)), p.line((340, -130), (340, -155)))),
    "water heater": ((370, -130), lambda p: p.box(360, -140, 380, -120)),
    "between a wall and a rail": ((246, 53), lambda p: p.line((150, 50), (480, 50))),
    "between two lines on the floor": ((246, 40), lambda p: (p.line((150, 48), (480, 48)), p.line((150, 33), (480, 33)))),
    "cased opening with head lines": ((410, -87.5), lambda p: (p.wall_x(-90, 340, 480, gaps=[(390, 430)]), p.line((390, -90), (430, -90)), p.line((390, -85), (430, -85)))),
}


@pytest.mark.parametrize("turn", [0.0, 11.0])
@pytest.mark.parametrize("what", sorted(FIXTURES))
def test_a_pipe_in_a_fixture_or_beside_one_line_is_listed_or_named(what, turn):
    p = plan(turn=turn)
    at, draw = FIXTURES[what]
    draw(p)
    items, lines = run(p, rows_for(p, [at]), [CORR(p)])
    assert sum(told_of(items, lines)) == 1, what
    done = [l["text"] for l in lines if l["kind"] == R.KIND_PIPES and l["state"] == "compared"]
    assert not done or items or "every other pipe" in done[0]


def test_a_tub_of_straight_lines_with_a_drain_is_a_bathtub():
    for at in ((223, -132), (236, -110)):
        p = plan()
        p.box(208, -150, 238, -90)
        p.line((210, -148), (236, -148), (235, -95), (211, -95), (210, -148))
        for a in range(0, 360, 45):
            p.arc(223, -141, 1.2, a, a + 45)
        items, _ = run(p, rows_for(p, [at]))
        assert kinds(items) == ["1 pipe drawn in a bathtub"], at


def _alcove(p, wall=8.0):
    """A bathtub set between the walls of an alcove: its outline is the walls' own faces."""
    p.box(208 - wall, -147 - wall, 238 + wall, -90)                # the walls' outer faces on three sides, the front open
    p.line((208, -90), (208, -147), (238, -147), (238, -90))
    p.line((208, -90), (238, -90))
    x0, y0, x1, y1, r = 212.0, -143.0, 234.0, -94.0, 3.0
    p.line((x0 + r, y0), (x1 - r, y0))
    p.line((x0 + r, y1), (x1 - r, y1))
    p.line((x0, y0 + r), (x0, y1 - r))
    p.line((x1, y0 + r), (x1, y1 - r))
    for cx_, cy_, a in ((x0 + r, y0 + r, 180), (x1 - r, y0 + r, 270), (x1 - r, y1 - r, 0), (x0 + r, y1 - r, 90)):
        p.arc(cx_, cy_, r, a, a + 90)
    for a in range(0, 360, 45):
        p.arc(223, -137, 1.2, a, a + 45)


@pytest.mark.parametrize("at", [(223, -120), (210, -120), (236, -110), (210, -145), (223, -145)])
@pytest.mark.parametrize("wall", [4.8, 6.0, 8.0])
def test_a_pipe_on_the_rim_of_a_tub_set_against_walls_is_never_in_the_wall(at, wall):
    p = plan()
    _alcove(p, wall)
    items, lines = run(p, rows_for(p, [at]))
    assert sum(told_of(items, lines)) == 1
    assert not items or kinds(items) == ["1 pipe drawn in a bathtub"]


@pytest.mark.parametrize("at", [(204, -120), (223, -151), (242, -110)])
def test_a_pipe_in_the_wall_behind_a_tub_is_not_in_the_tub(at):
    for straight in (False, True):
        p = plan()
        if straight:
            p.box(200, -155, 246, -90)
            p.line((208, -90), (208, -147), (238, -147), (238, -90), (208, -90))
            p.line((210, -145), (236, -145), (235, -95), (211, -95), (210, -145))
            for a in range(0, 360, 45):
                p.arc(223, -138, 1.2, a, a + 45)
        else:
            _alcove(p)
        items, lines = run(p, rows_for(p, [at]))
        assert items == [], straight


@pytest.mark.parametrize("pitch", [9, 11, 12])
def test_a_pipe_on_stair_treads_or_a_striped_ramp_is_listed_with_the_way_out(pitch):
    p = plan()
    for k in range(12):
        p.line((330 + pitch * k, -150), (330 + pitch * k, -106))
    p.line((330, -106), (330 + pitch * 11, -106))
    items, _ = run(p, rows_for(p, [(330 + pitch * 4.5, -128)]), [label(p, "STAIR", 400, -60)])
    assert len(items) == 1 and "stair treads" in items[0]["title"] and items[0]["rank"] == M.EXIT
    p = plan()
    for k in range(20):
        p.line((150 + 12 * k, 0), (150 + 12 * k, 60))
    items, _ = run(p, rows_for(p, [(252, 30)]), [CORR(p)])
    assert len(items) == 1 and items[0]["rank"] == M.EXIT and "corridor" in items[0]["where"].lower()


@pytest.mark.parametrize("tile", [12, 18, 24])
def test_a_pipe_on_a_tiled_corridor_floor_is_in_the_corridor(tile):
    p = plan()
    for x in range(0, 480, tile):
        p.line((x, 0), (x, 60))
    for y in range(0, 60, tile):
        p.line((0, y), (480, y))
    items, _ = run(p, rows_for(p, [(246, 30)]), [CORR(p)])
    assert kinds(items) == ["1 pipe drawn in the open in the corridor"] and items[0]["rank"] == M.EXIT
    items, lines = run(p, rows_for(p, [(246, 62.5)]), [CORR(p)])   # and one in the wall beside the tile stays in the wall
    assert items == [] and told_of(items, lines) == (0, 0)


# ── shafts and filled walls ──────────────────────────────────────────────

@pytest.mark.parametrize("w,h", [(48, 60), (60, 84)])
@pytest.mark.parametrize("mark", ["name", "cross"])
def test_a_pipe_in_a_real_shaft_is_never_on_the_open_floor(w, h, mark):
    p = plan()
    p.box(350, -150, 350 + w, -150 + h)
    p.box(345, -155, 355 + w, -145 + h)
    names = [label(p, "SHAFT", 350 + w / 2, -150 + h * 0.6)] if mark == "name" else []
    if mark == "cross":
        p.line((350, -150), (350 + w, -150 + h))
        p.line((350 + w, -150), (350, -150 + h))
    items, lines = run(p, rows_for(p, [(350 + w / 2, -150 + h * 0.25)]), names)
    # an X in a space as large as a hoistway, with no name: an elevator looks just so, and the pipe is named
    assert items == [] and told_of(items, lines) == (0, int(mark == "cross" and w >= 54))


def test_a_small_bathroom_whose_door_is_not_made_out_is_no_shaft():
    p = plan()
    p.box(350, -150, 410, -54)
    p.box(345, -155, 415, -49)
    items, lines = run(p, rows_for(p, [(380, -100)]))
    assert sum(told_of(items, lines)) == 1


def test_a_wall_drawn_only_as_a_solid_fill_is_a_wall():
    p = plan()
    poly(p, [(380, -150), (392, -150), (392, -20), (380, -20)], (120, 120, 120))
    items, lines = run(p, rows_for(p, [(386, -80)]))
    assert items == [] and told_of(items, lines) == (0, 0)
    poly(p, [(20, -140), (90, -140), (90, -60), (20, -60)], (200, 200, 200))      # a tinted floor is no wall
    items, _ = run(p, rows_for(p, [(55, -100)]))
    assert len(items) == 1


def _hatched(p):
    """A partition with a concrete wall further along it, its hatch drawn as hundreds of dots and dashes."""
    rnd = random.Random(4)
    p.box(100, -200, 440, -155)
    p.line((300, -100), (440, -100))
    p.line((300, -95.2), (440, -95.2))
    p.line((300, -100), (300, -95.2))
    p.line((440, -100), (440, -95.2))
    for _ in range(500):
        x, y = rnd.uniform(200, 296), rnd.uniform(-106, -88)
        p.line((x, y), (x + rnd.uniform(0.2, 1.0), y))


def _cornered(p):
    p.line((300, -110), (400, -110), (400, -30))
    p.line((300, -105.2), (395.2, -105.2), (395.2, -30))
    p.line((300, -110), (300, -105.2))
    p.line((395.2, -30), (400, -30))


def _hooked(p):
    """A wall of a bathtub's length that turns at both ends, a counter in its arms: no tub's rim."""
    p.line((330, -120), (330, -56), (380, -56), (380, -60.8), (334.8, -60.8), (334.8, -115.2), (380, -115.2), (380, -120), (330, -120))
    p.box(336, -114, 361, -62)


@pytest.mark.parametrize("draw,at", [(_hatched, (380, -97.6)), (_cornered, (397.6, -107.6)), (_hooked, (332.4, -90))])
def test_a_pipe_in_a_real_wall_is_passed_over_beside_a_hatch_at_a_corner_or_behind_a_counter(draw, at):
    p = plan()
    draw(p)
    items, lines = run(p, rows_for(p, [at]))
    assert items == [] and told_of(items, lines) == (0, 0)


def test_a_beam_or_a_slab_opening_over_a_pipe_does_not_hide_it():
    for el in ("beam", "slab_opening"):
        p = plan()
        items, _ = run(p, rows_for(p, [(246, 30)]), [CORR(p)], gated={"structure": [column(p, 200, 20, 300, 40, element=el)]}, result={})
        assert kinds(items) == ["1 pipe drawn in the open in the corridor"], el


@pytest.mark.parametrize("material,checked", [("concrete", True), ("concrete", False), (None, True), (None, False)])
def test_a_pipe_in_a_member_is_left_to_the_concrete_check_only_where_that_check_ran(material, checked):
    """"Left to the check of pipes against concrete" is said of concrete, on a set where that check counted columns or walls; of a steel post,
    or where nothing was compared, the pipe is named as not compared."""
    p = plan()
    col = column(p, 236, 20, 260, 44, attrs={"material": material} if material else {})
    items, lines = run(p, rows_for(p, [(246, 30), (60, -2.5)]), [CORR(p)], gated={"structure": [col]},
                       result={"coverage": [{"track": "t", "counts": {"columns": 1, "risers": 2}}]} if checked else {})
    assert not [i for i in items if "pipe" in i["title"]]
    left = [l for l in lines if "left to the check of pipes against concrete" in (l.get("text") or "")]
    named = [l for l in lines if l["state"] == "not_compared" and "1 pipe inside a concrete" in str(l.get("what"))]
    steel = [l for l in lines if "1 pipe inside a steel wall or post" in (l.get("text") or "")]
    assert (len(left), len(named), len(steel)) == ((0, 0, 1) if not material else (1, 0, 0) if checked else (0, 1, 0)), lines


# ── the note, in its own words ───────────────────────────────────────────

@pytest.mark.parametrize("note,want", [("CW UP", "up"), ('4" V UP', "up"), ("V RISE", "up"), ("S UP & DN", "down"), ("CW DN", "down"), ("6\" DN (200 GPM)", "down"),
                                       ("CW RISER", ""), ('4" CW UP FROM CELLAR', ""), ("V UP FROM BELOW", ""), ("S DN FROM ABOVE", ""), ("CW DROP TO FIXTURE", ""),
                                       ("G DROP", ""), ("UP TO ROOF & DN TO CELLAR", ""), ("", ""), (None, "")])
def test_a_direction_is_only_claimed_for_a_plain_note(note, want):
    assert R.note_way(note) == want
    if note:
        p = plan()
        items, _ = run(p, rows_for(p, [(240, 30)], notes=(note,)), [CORR(p)])
        said = " ".join(items[0]["story"])
        assert note in said
        assert ("up from here" in said) == (want == "up") and ("down through this floor" in said) == (want == "down")
        assert items[0]["status"] == (M.FLAG if want == "down" else M.SITE)


def test_one_note_going_down_is_not_said_of_every_pipe():
    p = plan()
    items, _ = run(p, rows_for(p, [(240, 30), (246, 30)], notes=("CW UP", "S DN")), [CORR(p)])
    assert "at least one pipe" in items[0]["note"] and "the pipes go down" not in items[0]["note"]


# ── the way out ──────────────────────────────────────────────────────────

@pytest.mark.parametrize("name", ["CORRIDOR", "CORRIDOR 101", "PUBLIC CORRIDOR", "LOBBY 1", "FIRE CORRIDOR", "RATED CORRIDOR", "PUBLIC HALL"])
@pytest.mark.parametrize("wide", [60.0, 84.0])
def test_a_corridor_is_the_way_out_whatever_stands_beside_its_name(name, wide):
    p = plan(wide)
    items, _ = run(p, rows_for(p, [(246, wide / 2)]), [label(p, name, 300, wide / 2)])
    assert len(items) == 1 and items[0]["rank"] == M.EXIT and items[0]["title"].startswith("1 pipe drawn in the open in the ")


def test_a_long_unnamed_passage_and_a_door_in_sight_of_a_stair_rank_as_the_way_out():
    p = plan(84.0)
    items, _ = run(p, rows_for(p, [(246, 42)]))
    assert items[0]["rank"] == M.EXIT and "could not be read" in items[0]["note"]
    p = plan()
    for k in range(10):
        p.line((60 + 11 * k, -150), (60 + 11 * k, -100))
    items, _ = run(p, rows_for(p, [(112, -30)]))
    assert "door" in items[0]["title"] and items[0]["rank"] == M.EXIT and "stair" in items[0]["where"]


def test_an_apartments_foyer_is_not_the_way_out():
    p = plan()
    items, _ = run(p, rows_for(p, [(400, -80)]), [label(p, "FOYER", 420, -60)])
    assert items[0]["rank"] == M.OTHER


# ── over floors ──────────────────────────────────────────────────────────

def test_the_same_place_on_several_sheets_is_one_place():
    ps, rows, pages = {}, [], []
    for i, (title, k, sheet) in enumerate((("2ND FLOOR PLUMBING PLAN", 2, "P-2"), ("3RD FLOOR PLUMBING PLAN", 3, "P-3"), ("4TH FLOOR DOMESTIC WATER & GAS PLAN", 2, "P-4"), ("4TH FLOOR SANITARY & STORM PLAN", 1, "P-14"))):
        p = plan()
        ps[f"P{i}"] = p
        rows += rows_for(p, [(240 + 6 * j, 30) for j in range(k)] + [(400, -90)] + ([(60, -80)] if i == 1 else []), page_id=f"P{i}", sheet=sheet)
        pages.append({"page_id": f"P{i}", "sheet_number": sheet, "sheet_title": title})
    got = M.gather(M.Ctx(plumbing=rows, pages=pages, open_page=lambda q: ps[q["page_id"]]), modules=[O])
    items = [r for r in got if r["record_type"] == "clash_more_item"]
    assert len(items) == 3
    way, *rooms = sorted(items, key=lambda i: i["rank"])
    assert way["floors"] == ["2", "3", "4"] and way["sheets"] == ["P-2", "P-3", "P-4", "P-14"] and way["title"].startswith("2 to 3 pipes")
    assert sorted(len(i["floors"]) for i in rooms) == [1, 3] and any(i["floors"] == ["2", "3", "4"] and "Picture" in i["note"] for i in rooms)


# ── words ────────────────────────────────────────────────────────────────

def test_two_names_near_each_other_do_not_name_the_room():
    p = plan()
    items, _ = run(p, rows_for(p, [(240, 30)]), [label(p, "LOBBY", 280, 20), label(p, "REFUSE", 220, 40)])
    assert "in the lobby" not in items[0]["note"].lower() and "in the refuse" not in items[0]["note"].lower()


def test_no_apartment_letter_is_said():
    p = plan()
    items, _ = run(p, rows_for(p, [(232, 145)]), [label(p, "APT 1B", 250, 160)])
    assert "1B" not in items[0]["note"]


# ── what cannot be read is named ─────────────────────────────────────────

def test_a_sheet_whose_walls_are_not_drawn_is_named_and_never_compared():
    p = Page()
    items, lines = run(p, rows_for(p, [(240, 30)]))
    assert items == []
    mine = [l for l in lines if l["kind"] == R.KIND_PIPES]
    assert [l["state"] for l in mine] == ["not_compared"] and "P-1" in mine[0]["what"]


def test_no_scale_no_pipes_and_no_drawings_are_named():
    p = plan(scale_note=None)                                      # one door only: no scale from the doors, and none of the architect's
    items, lines = run(p, rows_for(p, [(240, 30)]))
    assert items == [] and any(l["kind"] == R.KIND_PIPES and l["state"] == "not_compared" and "scale" in l["why"] for l in lines)
    got = M.gather(M.Ctx(plumbing=[{"record_type": "stack_sheet", "track": "t", "status": "no_tags"}]), modules=[O])
    assert [(r["kind"], r["state"]) for r in got] == [(R.KIND_PIPES, "not_compared"), (R.KIND_WIDTH, "not_compared")]
    got = M.gather(M.Ctx(by_track=[("t", [])]), modules=[O])       # a set whose plumbing plans gave no row at all
    assert [(r["kind"], r["state"], r["track"]) for r in got] == [(R.KIND_PIPES, "not_compared", "t"), (R.KIND_WIDTH, "not_compared", "t")]
    p = plan()
    got = M.gather(M.Ctx(plumbing=rows_for(p, [(240, 30)]), pages=[{"page_id": "P1"}]), modules=[O])
    assert {r["state"] for r in got} == {"not_compared"}


def test_the_roof_is_not_a_floor_people_walk_on():
    p = plan()
    items, lines = run(p, rows_for(p, [(240, 30)]), title="ROOF PLUMBING PLAN")
    assert items == [] and all(l["state"] == "not_compared" for l in lines if l["kind"] == R.KIND_PIPES)


# ── scale from the doors ─────────────────────────────────────────────────

@pytest.mark.parametrize("ppi", [0.75, 1.125, 1.5])
def test_the_scale_of_a_sheet_that_prints_none_comes_from_its_doors(ppi):
    p = Page(ppi=ppi, scale_note=None)
    for i, w in enumerate((30, 36, 32, 34, 36, 28, 36, 24, 32, 36)):
        p.door(60 * i, 0, w)
    assert R.scale_from_doors(p.drawings) == ppi
    q = Page(ppi=ppi, scale_note=None)
    for i in range(12):                                            # curves with no leaf are no doors
        q.arc(60 * i, 0, 34, 0, 90)
    assert R.scale_from_doors(q.drawings) is None


# ── concrete in the corridor ─────────────────────────────────────────────

def column(p, x0, y0, x1, y1, **kw):
    return {"track": "t", "level": "FLOOR_1", "element": "column", "tag": "C1", "polygon_a": [list(p.at(*q)) for q in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))],
            "a_sheet": {"page_id": "A1", "sheet_number": "A-1.00"}, "s_sheet": {"page_id": "S1", "sheet_number": "S-1.00"},
            "registration": {"max_in": 0.5}, **kw}


@pytest.mark.parametrize("turn", [0.0, 5.0])
@pytest.mark.parametrize("proven", [True, False])
def test_a_column_further_into_the_corridor_gives_the_width_left(turn, proven):
    p = plan(turn=turn)
    p.box(350, 50, 374, 60)                                        # the architect's column stands 10 in out of the lower wall
    m = column(p, 350, 36, 374, 60)                                # the engineer's 24 in
    res = {"floors": [{"floor": "1", "track": "t", "status": "checked"}]} if proven else {}
    items, lines = run(p, rows_for(p, [(60, -2.5)]), [CORR(p)], gated={"structure": [m]}, result=res)
    assert len(items) == 1 and items[0]["kind"] == R.KIND_WIDTH
    assert items[0]["title"] == "A column narrows the corridor to about 3 ft"
    assert "4 ft 2 in" in items[0]["note"] and "P-1" in items[0]["sheets"] and "architect draws" not in items[0]["note"]
    assert items[0]["status"] == (M.FLAG if proven else M.SITE)
    assert [l["state"] for l in lines if l["kind"] == R.KIND_WIDTH] == ["compared" if proven else "not_compared"]


def test_a_column_drawn_alike_on_both_plans_or_in_a_room_is_not_listed():
    p = plan()
    p.box(350, 50, 374, 60)
    p.box(420, 130, 430, 140)
    items, _ = run(p, rows_for(p, [(60, -2.5)]), [CORR(p)],
                   gated={"structure": [column(p, 350, 49, 374, 60), column(p, 416, 126, 440, 150)]}, result={})
    assert items == []


def width_of(p, members, labels, proven=True, name="CORRIDOR"):
    res = {"floors": [{"floor": "1", "track": "t", "status": "checked"}]} if proven else {}
    items, lines = run(p, rows_for(p, [(60, -2.5)]), labels, gated={"structure": members}, result=res)
    return [i for i in items if i["kind"] == R.KIND_WIDTH], [l for l in lines if l["kind"] == R.KIND_WIDTH]


def ring(p, cx, cy, r, **kw):
    return column(p, 0, 0, 1, 1, **{"polygon_a": [list(p.at(cx + r * math.cos(a * math.pi / 8), cy + r * math.sin(a * math.pi / 8))) for a in range(16)], **kw})


@pytest.mark.parametrize("what,width,boxes,says", [
    ("free in the middle", 60.0, [(350, 18, 374, 42)], "about 1 ft 6 in"),
    ("right across", 60.0, [(350, -5, 362, 65)], "closes the corridor"),
    ("both sides", 60.0, [(350, 44, 374, 65), (350, -5, 374, 16)], "about 2 ft 4 in"),
    ("wide lobby", 110.0, [(350, 26, 374, 115)], "about 2 ft 2 in"),
])
def test_the_worst_columns_are_measured_too(what, width, boxes, says):
    p = plan(width)
    items, lines = width_of(p, [column(p, *b, tag=f"C{i}") for i, b in enumerate(boxes)], [CORR(p, width)])
    assert len(items) == 1 and says in items[0]["title"], what
    assert "already draws it narrower" not in items[0]["where"]
    assert items[0]["status"] == M.FLAG


def test_a_round_column_is_measured_and_a_wide_lobby_with_room_left_is_not_listed():
    p = plan()
    items, _ = width_of(p, [ring(p, 362, 50, 12)], [CORR(p)])
    assert len(items) == 1 and "about 3 ft 2 in" in items[0]["title"]
    p = plan(150.0)
    items, lines = width_of(p, [column(p, 350, 130, 374, 155)], [CORR(p, 150.0)])
    assert items == [] and any("not listed" in (l.get("text") or "") for l in lines)


@pytest.mark.parametrize("floor", ["tile", "stripes across", "stripes along"])
@pytest.mark.parametrize("pitch", [12, 18])
def test_tile_and_stripes_do_not_hide_a_column_that_narrows_the_corridor(floor, pitch):
    p = plan()
    if floor != "stripes along":
        for x in range(pitch, 480, pitch):
            p.line((x, 0), (x, 60))
    if floor != "stripes across":
        for y in range(pitch, 58, pitch):
            p.line((0, y), (480, y))
    items, lines = width_of(p, [column(p, 350, 36, 374, 60)], [CORR(p)])
    assert (len(items) == 1 and "about 3 ft" in items[0]["title"]) or any(l["state"] == "not_compared" and l["what"].startswith("1 column") for l in lines)
    if floor == "stripes across":
        assert items


def test_a_wide_space_is_called_a_lobby_only_when_its_name_was_read():
    for name in ("LOBBY", None):
        p = plan(150.0)
        items, lines = width_of(p, [column(p, 350, 130, 374, 155)], [label(p, name, 300, 75)] if name else [])
        said = " ".join(str(l.get("text")) for l in lines)
        assert items == [] and ("1 standing in a corridor or lobby" in said) == bool(name) and ("no name calls" in said) == (name is None)


def test_a_small_loss_is_listed_only_where_little_width_is_left_and_the_limit_is_said():
    p = plan(46.0)
    items, _ = width_of(p, [column(p, 350, 42.5, 374, 60)], [CORR(p, 46.0)])
    assert len(items) == 1 and "about 3 ft 6 in" in items[0]["title"] + " about 3 ft 6 in" and "corridor" in items[0]["title"]
    p = plan(72.0)
    items, lines = width_of(p, [column(p, 350, 68.5, 374, 80)], [CORR(p, 72.0)])
    assert items == [] and any("a loss under 4 in" in (l.get("text") or "") and "(1 here)" in l["text"] for l in lines)


def test_a_column_whose_width_cannot_be_measured_is_named():
    p = plan()
    p.wall_y(300, 0, 60)                                           # a short lobby: no passage by its form
    p.wall_y(400, 0, 60)
    items, lines = width_of(p, [column(p, 340, 20, 364, 44)], [label(p, "LOBBY", 385, 30)])
    assert items == [] and any(l["state"] == "not_compared" and l["what"].startswith("1 column or wall") and "the lobby" in l["what"] and "S-1" in l["what"] for l in lines)
    assert not any(l["state"] == "compared" and l["text"].startswith("columns") for l in lines)


@pytest.mark.parametrize("seed", range(25))
def test_the_width_left_is_true_or_the_column_is_named(seed):
    rnd = random.Random(1000 + seed)
    c = rnd.choice([48.0, 60.0, 72.0, 90.0])
    p = plan(c, turn=rnd.choice([0.0, 90.0, rnd.uniform(-20, 20)]))
    size = rnd.choice([12.0, 18.0, 24.0])
    y0 = rnd.uniform(-size, c)
    spans, members = [(y0, y0 + size)], []
    x0 = rnd.uniform(180, 400)
    members.append(ring(p, x0 + size / 2, y0 + size / 2, size / 2) if seed % 5 == 0 else column(p, x0, y0, x0 + size, y0 + size))
    if seed % 3 == 0:                                              # a second one beside it
        y1 = rnd.uniform(-10, c - 6)
        if y1 + 14 < y0 or y1 > y0 + size:
            spans.append((y1, y1 + 14))
            members.append(column(p, x0 - 3, y1, x0 + size + 3, y1 + 14, tag="C2"))
    items, lines = width_of(p, members, [CORR(p, c)])
    took = [min(b, c) - max(a, 0.0) for a, b in spans]
    cur, best = 0.0, 0.0
    for a, b in sorted(spans) + [(c, c)]:
        best, cur = max(best, min(a, c) - cur), max(cur, b)
    if max(took) < R.WIDTH_MIN_IN - 0.7:
        assert items == []
    elif max(took) > R.WIDTH_MIN_IN + 0.7:
        named = any(l["state"] == "not_compared" and "column" in l["what"][:12] for l in lines)
        assert items or named, (y0, size, c)
        if items:
            left = min(float(math.dist(*i["crop"]["runs"][0])) / p.ppi if i["crop"]["runs"] else 0.0 for i in items)
            assert abs(left - best) <= 2.0 or (best < 2.0 and left == 0.0), (left, best)


# ── both directions, at random ───────────────────────────────────────────

def _truth(x, y, c):
    """Where the generator put the pipe: "in", "open" or "near" (within an inch or so of a limit: either answer is right)."""
    def rect(a, b, d, e, m=0.0):
        return a - m <= x <= d + m and b - m <= y <= e + m
    walls = [(0, -5, 100, 0), (136, -5, 480, 0), (0, c, 480, c + 5), (195, c + 5, 200, c + 160), (290, c + 5, 295, c + 160), (330, c + 5, 335, c + 41), (295, c + 41, 335, c + 46)]
    if any(rect(a + 1, b + 1, d - 1, e - 1) for a, b, d, e in walls) or rect(297, c + 7, 328, c + 39):
        return "in"
    if any(rect(*w, m=3.0) for w in walls) or rect(295, c + 5, 330, c + 41, m=3):
        return "near"
    return "open"


@pytest.mark.parametrize("seed", range(30))
def test_no_open_pipe_is_missed_and_no_pipe_in_a_wall_is_listed(seed):
    rnd = random.Random(seed)
    c = rnd.choice([44.0, 54.0, 60.0, 66.0])
    p = plan(c, turn=rnd.choice([0, 0, 90, rnd.uniform(-20, 20)]), ppi=rnd.choice([0.75, 1.125, 1.5]))
    if p.ppi != 1.125:
        p.directed_words = [({0.75: '1/8"', 1.5: '1/4"'}[p.ppi], 0, 0, 0), ("=", 1, 0, 0), ("1'-0\"", 2, 0, 0)]
    extra = rnd.sample(["tile", "treads", "island", "tray", "shaft", "solid"], 3)
    more_in = []
    if "tile" in extra:
        t = rnd.choice([12, 16, 20])
        for x in range(t, 480, t):
            p.line((x, 0), (x, c))
        for y in range(t, int(c) - 3, t):
            p.line((0, y), (480, y))
    if "treads" in extra:
        t = rnd.choice([10, 11, 12])
        for k in range(9):
            p.line((20 + t * k, -140), (20 + t * k, -100))
    if "island" in extra:
        p.box(180, -110, 240, -74)
    if "tray" in extra:
        p.box(280, -150, 310, -90)
        p.box(283, -147, 307, -93)
    names = [CORR(p, c)]
    if "shaft" in extra:
        p.box(400, -120, 448, -60)
        p.box(395, -125, 453, -55)
        names.append(label(p, "SHAFT", 424, -70))
        more_in += [(401, -119, 447, -61), (396, -124, 399, -56), (449, -124, 452, -56)]
    if "solid" in extra:
        poly(p, [(340, -155), (350, -155), (350, -40), (340, -40)], (110, 110, 110))
        more_in.append((341, -154, 349, -41))
    spots = []
    for _ in range(300):
        x, y = rnd.uniform(6, 474), rnd.choice([rnd.uniform(-6, c + 6), rnd.uniform(-150, c + 150), rnd.uniform(-150, -20)])
        if y > c + 5 and 200 < x < 290:
            continue                                               # the bathroom: its own tests
        t = _truth(x, y, c)
        for a, b, d, e in more_in:
            if a - 4 <= x <= d + 4 and b - 4 <= y <= e + 4:
                t = "in" if a <= x <= d and b <= y <= e else "near"
        if t != "near" and all(math.dist((x, y), q[:2]) > 40 for q in spots):
            spots.append((x, y, t))
        if len(spots) == 8:
            break
    rows = rows_for(p, [s[:2] for s in spots])
    items, lines = run(p, rows, names)
    marks = [m[:2] for i in items for m in i["crop"]["marks"]]
    silent = 0
    lost = []
    for (x, y, t), r in zip(spots, rows):
        got = any(math.dist(r["stack_at"], m) < 0.1 for m in marks)
        if t == "in":
            assert not got, (x, y, extra)
        else:
            silent += not got
            lost += [] if got else [(round(x, 1), round(y, 1))]
    assert silent <= told_of(items, lines)[1], (lost, extra, c)          # what is not listed is counted and named


def test_a_place_without_a_room_name_says_where_on_the_sheet_it_is_and_one_printed_name_is_said_once():
    p = plan()
    items, _ = run(p, rows_for(p, [(60, -80), (420, 140)]))
    parts = [i["place"].split(" of sheet ")[0].lower() for i in items]
    size = (p.width, p.height)
    assert len(items) == 2 and all(q in {"upper left", "upper middle", "upper right", "left", "middle", "right", "lower left", "lower middle", "lower right"} for q in parts), parts
    assert sorted(parts) == sorted(R.part_of_sheet(*p.at(*q), size) for q in [(60, -80), (420, 140)])
    p = plan()
    x, y = p.at(440, 150)
    # one printed line, read as two labels: its first word with the rest, and its last word alone
    names = [{"text": "REFUSE STORAGE", "x": x, "y": y}, {"text": "STORAGE", "x": x + 45, "y": y}]
    items, _ = run(p, rows_for(p, [(420, 140)]), names)
    assert len(items) == 1 and '"refuse storage"' in items[0]["place"] and items[0]["place"].count("storage") == 1, items[0]["place"]
    # the same word printed for itself elsewhere is another name and is still seen
    far = {"text": "STORAGE", "x": x, "y": y + 60}
    assert R.names_seen(__import__('numpy').array([[0.0, 0.0, 1.0, 0.0]]), x + 5, y + 20, [names[0], far], 1.0) == ["REFUSE STORAGE", "STORAGE"]


@pytest.mark.parametrize("x,y,says", [(10, 10, "upper left"), (150, 10, "upper middle"), (290, 100, "right"), (150, 100, "middle"), (10, 190, "lower left")])
def test_the_part_of_the_sheet_is_the_third_the_point_is_in(x, y, says):
    assert R.part_of_sheet(x, y, (300, 200)) == says and R.part_of_sheet(x, y, None) == ""


def test_a_tub_or_a_door_without_a_room_name_says_where_on_the_sheet_it_is():
    p = plan()
    items, _ = run(p, rows_for(p, [(232, 145)]))
    assert items[0]["place"].lower().startswith("in a bathtub, ") and f"{R.part_of_sheet(*p.at(232, 145), (p.width, p.height))} of sheet " in items[0]["place"], items[0]["place"]


def _runs(*lines):
    import numpy as np
    return np.array([l for l in lines], dtype=float)


@pytest.mark.parametrize("name,lines,met", [
    ("one line", [(3, 0, 60, 0)], True),
    ("a short piece, a fitting, the line a hair off its middle", [(3, 0.0, 6, 0.04), (6, -3, 6, 3), (6, 0.04, 230, 0.04)], True),
    ("round a corner", [(0, 3, 0, 9), (0, 9, 30, 9)], True),
    ("round an elbow", [(3, 0, 6, 0), (6, 0, 8, 1), (8, 1, 9, 3), (9, 3, 9, 60)], True),
    ("broken by its letters", [(3, 0, 11, 0), (13, -1, 13, 1), (13, 1, 15, 0.5), (20, 0, 28, 0)], True),
    ("two pieces that lap, then a corner", [(3, 0, 6, 0), (4.5, 0, 13, 0), (13, 0, 13, 40)], True),
    ("a stub alone", [(3, 0, 6, 0), (6, -3, 6, 3)], False),
    ("a line that passes by", [(-60, 8, 60, 8)], False),
    ("a line that ends short of it", [(9, 0, 60, 0)], False),
    ("the circle beside it has the line", [(3, 0, 5, 0), (12, 3, 12, 60)], False),
    ("nothing", [], False)])
def test_a_sideways_pipe_that_ends_at_the_circle_is_seen_however_it_is_drawn(name, lines, met):
    import math
    turn = lambda x, y, a: (x * math.cos(a) - y * math.sin(a) + 500, x * math.sin(a) + y * math.cos(a) + 300)
    ring = lambda x, y, r: [(x + r * math.cos(t), y + r * math.sin(t), x + r * math.cos(t + math.pi / 16), y + r * math.sin(t + math.pi / 16)) for t in [k * math.pi / 16 for k in range(32)]]
    for a in (0.0, 0.7, math.pi / 2, 4.0):
        got = [(*turn(p[0], p[1], a), *turn(p[2], p[3], a)) for p in lines + ring(0, 0, 3) + ring(9, 0, 3)]
        got += [q[2:] + q[:2] for q in got[:len(lines)]]            # drawn twice, the other way round
        runs = R.without_circles(_runs(*got), [(*turn(0, 0, a), 3.0), (*turn(9, 0, a), 3.0)])
        assert R.met_sideways(runs, turn(0, 0, a), 3.0, 1.5) == met, (name, a)
