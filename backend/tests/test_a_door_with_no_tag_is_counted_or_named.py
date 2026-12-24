"""Doors with no tag, on generated plans by a random architect: walls with caps, leaves open 90 or 45 degrees, with
or without a swing arc or a frame, turned any way, among things drawn like doors (a cabinet, a shower, an
appliance, a legend symbol, a casement, a turning circle, a door to be removed, a dashed door). The generator knows
what it drew: a counted width is never wrong, no decoy is counted, and every door is counted or named."""
import importlib
import math
import random

import pytest

fitz = pytest.importorskip("fitz")


class _Late:
    def __init__(self, name):
        self.name = name

    def __getattr__(self, attr):
        return getattr(importlib.import_module(self.name), attr)


dl = _Late("lib.plan_door_leaves")
ppt = _Late("lib.plan_plan_tags")

PPI = 1.5
WALL, LEAF, THIN = 1.4, 0.7, 0.35


class Sheet:
    def __init__(self, layered):
        self.doc = fitz.open()
        self.page = self.doc.new_page(width=2000, height=1500)
        self.layers = {n: self.doc.add_ocg(n) for n in ("DOORS", "A-DOOR-DEMO", "A-GLAZ")} if layered else {}
        self.page.insert_text((1700, 1470), 'SCALE: 1/4" = 1\'-0"', fontsize=9)
        self.origin, self.turn = (0.0, 0.0), 0

    def at(self, x, y):
        """A point of the cell, inches along the wall and across it, turned with the cell."""
        a = math.radians(self.turn)
        px, py = x * PPI, y * PPI
        return fitz.Point(self.origin[0] + px * math.cos(a) - py * math.sin(a),
                          self.origin[1] + px * math.sin(a) + py * math.cos(a))

    def line(self, p, q, width=WALL, layer=None):
        self.page.draw_line(self.at(*p), self.at(*q), color=(0, 0, 0), width=width, oc=self.layers.get(layer, 0))

    def poly(self, pts, width, layer=None, closed=True):
        for p, q in zip(pts, pts[1:] + (pts[:1] if closed else [])):
            self.line(p, q, width, layer)

    def arc(self, c, r, a0, a1, layer=None):
        pts = [(c[0] + r * math.cos(math.radians(a0 + (a1 - a0) * k / 18)),
                c[1] + r * math.sin(math.radians(a0 + (a1 - a0) * k / 18))) for k in range(19)]
        self.poly(pts, THIN, layer, closed=False)

    def words(self, x, y, text):
        p = self.at(x, y)
        self.page.insert_text((p.x - 2 * len(text), p.y + 3), text, fontsize=8)

    def walls(self, gap):
        """A 5" wall with a doorway of `gap` inches starting at 0."""
        for x0, x1 in ((-30.0, 0.0), (gap, gap + 30.0)):
            self.poly([(x0, -5.0), (x1, -5.0), (x1, 0.0), (x0, 0.0)], WALL)

    def leaf(self, hinge, deg, length, layer=None, width=LEAF):
        a = math.radians(deg)
        u, v = (math.cos(a), math.sin(a)), (-math.sin(a), math.cos(a))
        t = 1.3 if u[0] >= 0 else -1.3
        tip = (hinge[0] + u[0] * length, hinge[1] + u[1] * length)
        self.poly([hinge, tip, (tip[0] + v[0] * t, tip[1] + v[1] * t), (hinge[0] + v[0] * t, hinge[1] + v[1] * t)],
                  width, layer)

    def door(self, w, rnd, *, pair=False, text=True, style=None, says=None):
        """One doorway of leaf width `w` (two leaves when `pair`)."""
        open_deg = style.get("deg", 90)
        gap, short = (2 * w if pair else w), style["frame"]
        layer = "DOORS" if self.layers else None
        self.walls(gap)
        if short:                                       # the frame's stops at each jamb
            for x0 in (0.0, gap - short / 2):
                self.poly([(x0, -5.0), (x0 + short / 2, -5.0), (x0 + short / 2, 0.0), (x0, 0.0)], LEAF, layer)
        length = w - short
        hinges = [(short / 2, 0.0, open_deg, 0)] + ([(gap - short / 2, 0.0, 180 - open_deg, 180)] if pair else [])
        for x, y, deg, closed in hinges:
            self.leaf((x, y), deg, length, layer)
            if style["arc"]:
                self.arc((x, y), length, closed, deg, layer)
        if text:
            self.words(gap / 2, w * 0.45 + 6, f'(2){says or w}"' if pair else f'{says or w}"')

    # things drawn like doors
    def cabinet(self, rnd):
        w = rnd.choice((15, 18, 24))
        self.poly([(-20, -14), (w + 20, -14), (w + 20, 0), (-20, 0)], THIN)
        self.leaf((0, 0), 90, w, width=LEAF)
        self.arc((0, 0), w, 0, 90)
        if rnd.random() < 0.5:
            self.words(w / 2, w * 0.45 + 6, f'{w}"')

    def shower(self, rnd):
        self.poly([(-6, -36), (42, -36), (42, 0), (-6, 0)], THIN)
        self.leaf((0, 0), 90, 26)
        self.arc((0, 0), 26, 0, 90)

    def legend(self, rnd):
        self.leaf((0, 0), 90, 30)
        self.arc((0, 0), 30, 0, 90)
        self.words(50, 10, "DOOR SWING")

    def casement(self, rnd):
        layer = "A-GLAZ" if self.layers else None
        self.walls(36)
        self.leaf((0, 0), 5, 36, layer)                 # a sash lying in its frame

    def turning(self, rnd):
        self.arc((0, 40), 30, 0, 360)

    def removed(self, rnd):
        if not self.layers:
            return                                      # without layers a removed door has nothing to say so
        self.walls(36)
        self.leaf((0, 0), 90, 34, "A-DOOR-DEMO")
        self.arc((0, 0), 34, 0, 90, "A-DOOR-DEMO")

    def dashed(self, rnd):
        for k in range(0, 34, 6):
            self.line((0, k), (0, k + 3), LEAF)
            self.line((1.3, k), (1.3, k + 3), LEAF)

    def read(self, tmp_path):
        from lib.plan_page import PlanPage
        path = str(tmp_path / f"p{random.randrange(10**9)}.pdf")
        self.doc.save(path)
        return PlanPage(path, 1)


DECOYS = ("cabinet", "shower", "legend", "casement", "turning", "removed", "dashed")


def build(seed):
    rnd = random.Random(seed)
    s = Sheet(layered=seed % 2 == 0)
    style = {"arc": seed % 5 != 0, "frame": rnd.choice((0, 0, 2)), "deg": rnd.choice((90, 90, 45))}
    cells = [(230 + 250 * i, 180 + 250 * j) for i in range(7) for j in range(5)]
    rnd.shuffle(cells)
    doors, decoys = [], []
    for _ in range(rnd.randint(3, 14)):
        s.origin, s.turn = cells.pop(), rnd.choice((0, 90, 180, 270))
        pair = rnd.random() < 0.2
        w = rnd.choice((15, 18, 24) if pair else (24, 28, 30, 32, 36))
        text = rnd.random() > 0.15
        says = w + 8 if text and rnd.random() < 0.1 else None          # a text that is not this door's width
        s.door(w, rnd, pair=pair, text=text, style=style, says=says)
        doors.append({"at": s.at(w if pair else w / 2, 6), "n": 2 if pair else 1, "w": w, "text": text,
                      "reach": 2.0 * w * PPI, "lie": bool(says)})
    for _ in range(rnd.randint(1, 10)):
        s.origin, s.turn = cells.pop(), rnd.choice((0, 90, 180, 270))
        kind = rnd.choice(DECOYS)
        getattr(s, kind)(rnd)
        decoys.append({"at": s.at(10, 8), "kind": kind})
    return s, doors, decoys


@pytest.mark.parametrize("seed", range(60))
def test_no_wrong_count_no_decoy_counted_and_no_door_dropped(tmp_path, seed):
    from lib import plan_tag_symbols as pts
    s, doors, decoys = build(seed)
    page = s.read(tmp_path)
    boxes = pts.word_frame(page)[0]
    found = dl.openings(page, boxes, PPI)
    items = ppt.untagged_items([dict(o, tags=[]) for o in found])
    named = sum(i["count"] for i in items)
    assert named == len(found), "something found is in no row"
    mine = []
    for o in found:
        near = [d for d in doors if math.dist(o["centre"], d["at"]) <= d["reach"]]
        if o["width_in"] is not None:
            assert near, f"counted a door where none was drawn: {[d['kind'] for d in decoys]}"
            assert (o["n"], o["width_in"]) == (near[0]["n"], near[0]["w"]), "a wrong width was counted"
        mine += [id(d) for d in near]
    assert len(mine) == len(set(mine)), "one door counted or asked twice"
    missed = [d for d in doors if id(d) not in mine]
    assert not missed, f"{len(missed)} doors were dropped without a word"
    for i in items:
        if "confirm_width_in" in i:
            assert not i["counted"] and i["places"]


def test_the_readers_counts_are_not_empty(tmp_path):
    """The test above passes on a reader that asks about everything: most doors with a printed width are counted."""
    from lib import plan_tag_symbols as pts
    printed = counted = 0
    for seed in range(1, 41):
        s, doors, _decoys = build(seed)
        page = s.read(tmp_path)
        counted += sum(o["width_in"] is not None for o in dl.openings(page, pts.word_frame(page)[0], PPI))
        printed += sum(d["text"] and not d["lie"] for d in doors)
    assert counted >= 0.9 * printed, f"{counted} of {printed}"


def _openings(sheet, tmp_path):
    from lib import plan_tag_symbols as pts
    page = sheet.read(tmp_path)
    return dl.openings(page, pts.word_frame(page)[0], PPI)


@pytest.mark.parametrize("turn", (0, 90, 180, 270))
def test_two_single_doors_meeting_at_a_corner_are_not_a_pair(tmp_path, turn):
    s = Sheet(layered=True)
    s.origin, s.turn = (600, 600), turn
    s.walls(100)                                        # the sheet's walls run square
    span = 2 * 34 * math.cos(math.radians(45))
    for hinge, deg in (((100.0, 100.0), 0), ((100.0 + span, 100.0 + span), 270)):
        s.leaf(hinge, deg, 34, "DOORS")
        s.arc(hinge, 34, deg, deg + (90 if deg == 0 else -90), "DOORS")
    assert [o["n"] for o in _openings(s, tmp_path)] == [1, 1]


def test_a_casement_on_a_window_layer_is_not_a_door(tmp_path):
    s = Sheet(layered=False)
    s.layers = {"A-GLAZ": s.doc.add_ocg("A-GLAZ")}
    s.origin = (600, 600)
    s.walls(36)
    s.leaf((0, 0), 90, 34, "A-GLAZ")
    s.arc((0, 0), 34, 0, 90, "A-GLAZ")
    assert _openings(s, tmp_path) == []


def test_a_door_to_be_removed_is_neither_counted_nor_asked(tmp_path):
    s = Sheet(layered=True)
    s.origin = (600, 600)
    s.door(36, None, style={"frame": 0, "arc": True, "deg": 90})
    s.origin = (900, 600)
    s.removed(None)
    found = _openings(s, tmp_path)
    assert [o["width_in"] for o in found] == [36]


def test_plain_doors_that_print_no_width_are_named_with_their_number(tmp_path, monkeypatch):
    """Four doors with their swings in their wall openings and nothing printed: read, named, none counted."""
    from lib import plan_takeoff_plain as plain
    s = Sheet(layered=False)
    for k in range(4):
        s.origin = (300 + 250 * k, 600)
        s.door(36, None, text=False, style={"frame": 0, "arc": True, "deg": 90})
    page = s.read(tmp_path)
    monkeypatch.setattr(importlib.import_module("lib.plan_plan_tags"), "page_tags", lambda p: ([], False))
    items = ppt.page_items(page, [], set(), [])                      # no door schedule at all
    assert [(i["counted"], i["count"], len(i["places"])) for i in items] == [(False, 4, 4)]
    assert plain.short_reason("Doors", items[0]["detail"]) == items[0]["detail"]
    assert items[0]["detail"].startswith("4 doors have no tag and are not in this count: no width is printed")


def test_a_set_with_no_door_schedule_still_counts_its_untagged_doors(tmp_path):
    s = Sheet(layered=False)
    for k in range(4):
        s.origin = (300 + 250 * k, 600)
        s.door(36, None, style={"frame": 2, "arc": True, "deg": 90})
    items = ppt.page_items(s.read(tmp_path), [], set(), [])
    assert [(i["subject"], i["count"], i["counted"], len(i["places"])) for i in items
            if i["class"] == "untagged"] == [('36" doors', 4, True, 4)]


def test_a_door_with_no_printed_width_is_asked_once_per_width_from_the_drawing(tmp_path):
    s = Sheet(layered=False)
    for k, (w, text) in enumerate(((36, True), (36, True), (30, True), (36, False), (36, False), (24, False))):
        s.origin = (250 + 260 * k, 600)
        s.door(w, None, text=text, style={"frame": 2, "arc": True, "deg": 90})
    items = ppt.page_items(s.read(tmp_path), [], set(), [])
    assert sorted((i["confirm_width_in"], i["count"], i["counted"]) for i in items
                  if "confirm_width_in" in i) == [(24, 1, False), (36, 2, False)]


def test_a_door_tag_with_no_door_drawn_is_named(tmp_path, monkeypatch):
    s = Sheet(layered=False)
    for k in range(3):
        s.origin = (300 + 250 * k, 600)
        s.door(36, None, style={"frame": 0, "arc": True, "deg": 90})
    page = s.read(tmp_path)
    monkeypatch.setattr(importlib.import_module("lib.plan_plan_tags"), "page_tags",
                        lambda p: ([{"text": "D-7", "x": 1500, "y": 1100, "shape": "stadium", "layer_kind": None}], False))
    items = ppt.page_items(page, [], {"door"}, [])
    assert [(i["subject"], i["count"]) for i in items if i["class"] == "tag_no_door"] == [("D-7", 1)]


@pytest.mark.parametrize("deg", [30, 45, 60, 75, 90, 120])
@pytest.mark.parametrize("arc", [True, False])
def test_a_pair_is_one_opening_at_any_angle(tmp_path, deg, arc):
    s = Sheet(layered=False)
    for k in range(4):
        s.origin = (200 + 400 * k, 600)
        s.door(32, None, pair=True, style={"frame": 2, "arc": arc, "deg": deg})
    items = ppt.page_items(s.read(tmp_path), [], set(), [])
    assert [(i["subject"], i["count"], i["counted"]) for i in items if i["class"] == "untagged"] \
        == [('pair of 32" doors', 4, True)]


def _shafts(tmp_path, *, capped, words):
    """One shaft a word: two sliding panels on two tracks under it, their ends closed or open."""
    s = Sheet(layered=False)
    for k, word in enumerate(words):
        s.origin = (300 + 400 * k, 600)
        s.walls(42)
        for x0, y in ((0.0, -2.0), (21.0, -3.33)):
            for dy in (0.0, 1.33):
                s.line((x0, y + dy), (x0 + 21.0, y + dy), THIN)
            if capped:
                for x in (x0, x0 + 21.0):
                    s.line((x, y), (x, y + 1.33), THIN)
        s.words(21, 30, word)
    return s.read(tmp_path)


@pytest.mark.parametrize("capped", [True, False])
def test_each_labelled_shaft_has_its_elevator_door_however_the_panels_end(tmp_path, capped):
    pg = _shafts(tmp_path, capped=capped, words=["ELEVATOR", "ELEVATOR"])
    found = dl.openings(pg, importlib.import_module("lib.plan_tag_symbols").word_frame(pg)[0], PPI)
    for o in found:
        o["tags"] = []
    assert [(i["count"], i["counted"]) for i in ppt.untagged_items(found) if i["class"] == "elevator"] \
        == [(2, True)]


def test_a_labelled_shaft_with_no_door_read_is_not_a_count():
    o = {"n": 2, "tags": [], "gaps": [], "on_layer": False, "width_in": None, "centre": (40.0, 0.0),
         "box": (0.0, 0.0, 80.0, 3.0), "drawn_in": 36.0, "why": "two sliding panels", "elevator": True, "shafts": 2}
    assert [(i["count"], i["counted"]) for i in ppt.untagged_items([o])] == [(1, False)]


def test_a_note_about_an_elevator_is_not_a_shaft():
    boxes = [("ELEVATOR", 100, 100, 150, 108, "ltr"), ("#2", 154, 100, 164, 108, "ltr"),
             ("SEE", 100, 300, 118, 308, "ltr"), ("ELEVATOR", 122, 300, 172, 308, "ltr"),
             ("ELEVATOR", 100, 500, 150, 508, "ltr")]
    assert len(dl.shaft_labels(boxes)) == 2


def test_two_doors_opening_away_from_each_other_across_a_wall_are_not_a_pair(tmp_path):
    """Their free ends are a door's width apart, as a pair's hinges are; a wall runs between the hinges."""
    s = Sheet(layered=False)
    for k in range(3):
        s.origin = (300 + 300 * k, 600)
        s.walls(36)                                     # the sheet's walls, so its wall weight and angle are known
        s.door(32, None, style={"frame": 2, "arc": True, "deg": 90})
        s.origin = (300 + 300 * k, 900)
        s.poly([(-2, -5), (2, -5), (2, 40), (-2, 40)], WALL)
        s.leaf((-10, 0), 120, 20)
        s.leaf((10, 0), 60, 20)
    pg = s.read(tmp_path)
    assert [o["n"] for o in dl.openings(pg, importlib.import_module("lib.plan_tag_symbols").word_frame(pg)[0], PPI)
            if o["n"] == 2] == []


class Painted(Sheet):
    """Walls as shapes of colour with no line weight of their own, as many programs export them."""

    def paint(self, x0, y0, x1, y1, colour=(0.99, 0.96, 0.78)):
        self.page.draw_polyline([self.at(*p) for p in ((x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0))],
                                color=None, fill=colour, width=0, closePath=True)

    def walls(self, gap):
        self.paint(-30, -5, 0, 0)
        self.paint(gap, -5, gap + 30, 0)


def _gaps(tmp_path, s):
    pg = s.read(tmp_path)
    words = importlib.import_module("lib.plan_tag_symbols").word_frame(pg)[0]
    return [(o["n"], o["width_in"], bool(o["gaps"])) for o in dl.openings(pg, words, PPI)]


def test_a_painted_wall_is_a_wall_whichever_end_the_arc_is_read_round(tmp_path):
    s = Painted(layered=False)
    for k, deg in enumerate((90, 45, 30)):
        s.origin = (300 + 300 * k, 600)
        s.door(32, None, style={"frame": 2, "arc": k != 1, "deg": deg})
    assert _gaps(tmp_path, s) == [(1, 32, True)] * 3


def test_a_thing_standing_before_an_unbroken_wall_has_no_gap(tmp_path):
    """Two joints across a wall a leaf's length apart are not a doorway: the wall runs on between them."""
    s = Painted(layered=False)
    for k in range(3):
        s.origin = (300 + 300 * k, 600)
        s.paint(-40, -5, 70, 0)
        for x in (0, 30):
            s.line((x, -5), (x, 0), WALL)
        s.leaf((0, 0), 45, 30)
    assert not any(gap for _n, _w, gap in _gaps(tmp_path, s))


@pytest.mark.parametrize("arc", [True, False])
def test_two_doors_facing_each_other_across_a_corridor_are_not_a_pair(tmp_path, arc):
    """Both stand open into a corridor two leaves wide, tip to tip; each hinge is in its own long wall."""
    s = Sheet(layered=False)
    s.origin = (300, 400)
    for y, deg in ((0, 90), (64, -90)):
        out = -5 if deg > 0 else 5                       # a 5" wall behind each, its doorway 32" wide
        for x0, x1 in ((-60, 0), (32, 90)):
            s.poly([(x0, y + out), (x1, y + out), (x1, y), (x0, y)], WALL)
        s.leaf((0, y), deg, 32)
        if arc:
            s.arc((0, y), 32, 0 if deg > 0 else 270, 90 if deg > 0 else 360)
    assert [n for n, _w, _gap in _gaps(tmp_path, s)] == [1, 1]
