"""Pipes where people walk, and concrete that narrows a corridor: on generated plans whose truth is known.

The plan (inches, drawn at 3/16" to the foot): a corridor with rooms on both sides, doors, a bathroom with a tub, a shaft, closets. The
walls are drawn in a light pen, the pipes in black, as a plumbing sheet does."""
import math
import os
import random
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


def test_pipes_in_other_rooms_are_one_item_ranked_last():
    p = plan()
    items, _ = run(p, rows_for(p, [(60, -80), (240, -80), (400, -90), (420, 140), (80, 150)]))
    assert len(items) == 1 and items[0]["rank"] == M.OTHER
    assert items[0]["title"] == "5 pipes drawn in open rooms, in 5 places"
    assert len(items[0]["crop"]["marks"]) == 5


def test_a_pipe_against_a_wall_is_counted_and_not_listed():
    p = plan()
    items, lines = run(p, rows_for(p, [(420, 73), (60, -14)]))
    assert items == []
    assert any("close beside a wall" in (l.get("text") or "") for l in lines)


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
    assert "4 ft 2 in" in items[0]["note"]
    assert items[0]["status"] == (M.FLAG if proven else M.SITE)
    assert [l["state"] for l in lines if l["kind"] == R.KIND_WIDTH] == ["compared" if proven else "not_compared"]


def test_a_column_drawn_alike_on_both_plans_or_in_a_room_is_not_listed():
    p = plan()
    p.box(350, 50, 374, 60)
    p.box(420, 130, 430, 140)
    items, _ = run(p, rows_for(p, [(60, -2.5)]), [CORR(p)],
                   gated={"structure": [column(p, 350, 49, 374, 60), column(p, 416, 126, 440, 150)]}, result={})
    assert items == []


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
    spots = []
    for _ in range(200):
        x, y = rnd.uniform(6, 474), rnd.choice([rnd.uniform(-6, c + 6), rnd.uniform(-150, c + 150)])
        if y > c + 5 and 200 < x < 290:
            continue                                               # the bathroom: its own tests
        t = _truth(x, y, c)
        if t != "near" and all(math.dist((x, y), q[:2]) > 40 for q in spots):
            spots.append((x, y, t))
        if len(spots) == 6:
            break
    rows = rows_for(p, [s[:2] for s in spots])
    items, lines = run(p, rows, [CORR(p, c)])
    told = [m[:2] for i in items for m in i["crop"]["marks"]]
    counted = any("beside a wall" in (l.get("text") or "") or "could not be told" in (l.get("why") or "") for l in lines)
    for (x, y, t), r in zip(spots, rows):
        got = any(math.dist(r["stack_at"], m) < 0.1 for m in told)
        if t == "in":
            assert not got, (x, y)
        elif not got:                                              # an open pipe not listed must be against a wall, and counted
            near = min(abs(y - 0), abs(y - c), abs(y + 5), abs(y - c - 5), abs(x - 295), abs(x - 335), abs(x), abs(x - 480), abs(x - 195), abs(y + 155), abs(y - c - 160), abs(y - c - 46), abs(y+150))
            assert counted and near <= R.AGAINST_WALL_IN + 1, (x, y, near)
