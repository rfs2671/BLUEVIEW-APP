"""AN OFFICE FLOOR whose doors are known, at random: two rows of rooms on a corridor, doors of every kind in their walls
(single, pair, pair of two widths, folding, pocket, sliding), drawn and marked the way different offices draw them, with
the things that are no doors but look like their marks: wall types, window tags, room numbers, dimensions. A helper of
the door tests. Synthetic drawings only.

`plan(mode, seed)` gives the sheet, its schedules and the truth: [{"kind", "says", "w", "at", "tag"}]."""
import math
import random

import fitz

from door_sheet import Sheet, schedule

#: the five layer situations: none; a door layer; door, tag, window and wall layers in two manners of naming them; a door
#: layer while the tags stand on the drawing's common layer
LAYERS = {
    "none": {},
    "doors": {"door": "DOORS"},
    "ncs": {"door": "XR|A-Door", "iden": "XR|A-Door-Iden", "glaz": "XR|A-Glaz", "glaz tag": "XR|A-Glaz-Iden",
            "wall": "XR|A-Wall"},
    "arch": {"door": "A-DOOR", "iden": "A-DOOR-IDEN", "glaz": "A-GLAZ", "glaz tag": "A-GLAZ-IDEN", "wall": "A-WALL",
             "note": "A-ANNO-TEXT"},
    "half": {"door": "A-DOOR", "wall": "A-WALL", "glaz": "A-GLAZ"},
}
MODES = tuple(LAYERS)
CELLS = {36: "3'-0\"", 32: "2'-8\"", 30: "2'-6\"", 28: "2'-4\""}
MARKS = {"letters": "ABCD", "numbers": "1234", "marks": ("D1", "D2", "D3", "D4"), "two figures": ("01", "02", "03", "04")}
SHAPES = ("circle", "hexagon", "diamond", "box")
BLACK = (0, 0, 0)


class Office(Sheet):
    """One floor in one manner of drawing: at random by `seed`, but for what `manner` settles."""

    def __init__(self, mode, seed=0, **manner):
        r = self.r = random.Random(seed * 101 + 13)
        super().__init__("", layers=LAYERS[mode] or None, ppi=manner.get("ppi") or r.choice((1.5, 1.5, 2.25)))
        self.thick = r.choice((5, 6, 8))
        self.wall_as = r.choice(("rect", "outline", "solid", "lines"))
        self.leaf_as = r.choice(("masked", "masked", "lines", "filled", "thin"))
        self.arc_as = r.choice(("curve", "curve", "lines", "dashes"))
        self.sill, self.frame = r.random() < 0.35, r.random() < 0.35
        self.says_as = r.choice((*MARKS, *MARKS, "width", "width", "width in a tag", "mark over width"))
        self.shape = r.choice(SHAPES)
        others = [s for s in SHAPES if s != self.shape]
        self.wall_shape, self.window_shape = r.sample(others, 2)
        self.wall_marks, self.window_marks = r.choice((None, "1234", "ABCD")), r.choice((None, "1234", "ABCD", "W"))
        self.truth = []
        for name, value in manner.items():
            setattr(self, name, value)

    # ── strokes ──
    def _path(self, pts, layer, pen, fill=None):
        self.page.draw_polyline([self.at(*p) for p in pts], color=BLACK, fill=fill, width=pen, closePath=True,
                                oc=self.layers.get(layer, 0))

    def band(self, a, b):
        if b - a < 0.5:
            return
        pts = [(a, -self.thick), (b, -self.thick), (b, 0), (a, 0)]
        if self.wall_as == "outline":
            self._path(pts, "wall", 1.1)
        elif self.wall_as == "solid":
            self._path(pts, "wall", 0.2, BLACK)
        else:
            self.poly(pts, "wall", 1.3)

    def panel(self, hinge, deg, n, side):
        a, t = math.radians(deg), 1.75
        u, v = (math.cos(a), math.sin(a)), (-math.sin(a) * t * side, math.cos(a) * t * side)
        tip = (hinge[0] + u[0] * n, hinge[1] + u[1] * n)
        pts = [hinge, tip, (tip[0] + v[0], tip[1] + v[1]), (hinge[0] + v[0], hinge[1] + v[1])]
        if self.leaf_as == "lines":
            self.poly(pts, "door", 0.6)
        else:
            self._path(pts, "door", 0.12 if self.leaf_as == "thin" else 0.5,
                       {"masked": (1, 1, 1), "filled": BLACK}.get(self.leaf_as))

    def swing(self, c, n, a0, a1):
        {"curve": self.curve, "lines": self.arc, "dashes": self.dashes}[self.arc_as](c, n, a0, a1)

    def tag(self, x, y, words, shape, layer="iden", over=None):
        """A tag: `words` in an outline, or two halves of a circle with a mark `over` its width."""
        c, oc = self.at(x, y), self.layers.get(layer, 0)
        half = max(9.5, 4 + 2 * len(words))
        ring = {"hexagon": [(-half, 0), (-half / 2, -7), (half / 2, -7), (half, 0), (half / 2, 7), (-half / 2, 7)],
                "diamond": [(-half - 3, 0), (0, -10), (half + 3, 0), (0, 10)],
                "box": [(-half, -5.5), (half, -5.5), (half, 5.5), (-half, 5.5)]}.get(shape)
        if ring:
            self.page.draw_polyline([(c.x + p, c.y + q) for p, q in ring], color=BLACK, width=0.5, closePath=True, oc=oc)
        else:
            self.page.draw_circle(c, 10, color=BLACK, width=0.5, oc=oc)
        lines = ((words, 2.2),)
        if over:
            self.page.draw_line((c.x - 10, c.y), (c.x + 10, c.y), color=BLACK, width=0.4, oc=oc)
            lines = ((over, -2.0), (words, 7.0))
        for said, dy in lines:
            size = 5.5 if over else 6.0
            self.page.insert_text((c.x - fitz.get_text_length(said, fontsize=size) / 2, c.y + dy), said, fontsize=size)

    # ── a door in the doorway [0, gap] of the current frame ──
    def draw(self, kind, w, gap, hand):
        inset = 0.0
        if self.frame:
            inset = 1.5
            for x, d in ((0, 1), (gap, -1)):
                self._path([(x, -self.thick - 0.5), (x + 1.5 * d, -self.thick - 0.5), (x + 1.5 * d, 0.5), (x, 0.5)], "door", 0.4)
        if self.sill:
            for y in (0, -self.thick):
                self.line((0, y), (gap, y), "door", 0.2)
        mid = -self.thick / 2
        if kind == "single":
            x, at, n = (inset, 90, gap - 2 * inset) if hand == 1 else (gap - inset, 90, gap - 2 * inset)
            self.panel((x, 0), at, n, -hand)
            self.swing((x, 0), n, 0 if hand == 1 else 180, 90)
        elif kind in ("pair", "uneven"):
            for x, n, side, a0 in ((inset, w - inset, -1, 0), (gap - inset, gap - w - inset, 1, 180)):
                self.panel((x, 0), 90, n, side)
                self.swing((x, 0), n, a0, 90)
        elif kind == "folding":
            self.panel((0, mid), 50, w / 2, 1)
            self.panel((w * math.cos(math.radians(50)), mid), 130, w / 2, -1)
        elif kind == "pocket":
            self._path([(-0.55 * w, mid - 0.8), (0.45 * w, mid - 0.8), (0.45 * w, mid + 0.8), (-0.55 * w, mid + 0.8)], "door", 0.4)
        else:
            for x, y in ((0, mid - 1.5), (gap - w, mid + 0.3)):
                self._path([(x, y), (x + w, y), (x + w, y + 1.2), (x, y + 1.2)], "door", 0.4)

    def door(self, kind, w, gap, hand):                                         # noqa: D102 (another door than Sheet's)
        self.draw(kind, w, gap, hand)
        how, x = self.says_as, gap / 2
        y = {"single": 16.0, "pair": 16.0, "uneven": 14.0, "folding": 0.45 * w + 8 / self.ppi}.get(kind, 6 + 9 / self.ppi)
        marks, rank = MARKS.get(how), (36, 32, 30, 28).index(w) if w in CELLS else 0
        said = None
        if marks and kind == "single":
            said = marks[rank]
            self.tag(x, y, said, self.shape)
        elif how == "mark over width" and kind == "single":
            said = f"D{rank + 1}"
            self.tag(x, y, f'{w}"', self.shape, over=said)
        elif how == "width in a tag":
            self.tag(x, y, f'{w}"', "box")
        else:
            self.text(x, y, f'(2){w}"' if kind == "pair" else f'{w}"', 6)
        at = self.at(gap / 2, 0)
        self.truth.append({"kind": kind, "mark": said, "w": w, "at": (at.x, at.y)})

    def run(self, length, doors):
        """A wall `length` inches long from the frame's origin, with `doors` [(from, kind, w, gap, hand)] in it."""
        home, at = (self.origin, self.turn), 0.0
        for x, kind, w, gap, hand in sorted(doors):
            self.origin, self.turn = home
            self.band(at, x)
            p = self.at(x, 0)
            self.cell(p.x, p.y, self.turn)
            self.door(kind, w, gap, hand)
            at = x + gap
        self.origin, self.turn = home
        self.band(at, length)


def _gap(kind, w):
    return {"pair": 2 * w, "uneven": w + 18, "sliding": 2 * w - 2}.get(kind, w)


def plan(mode, seed):
    s = Office(mode, seed)
    r, ppi = s.r, s.ppi
    n, depth, corridor = r.choice((3, 4)), 160, 72
    rooms = [r.choice((126, 140, 160)) for _ in range(n)]
    wide, high = sum(rooms), 2 * depth + corridor
    x0, y0 = 1200 - wide * ppi / 2, 850 - high * ppi / 2

    def frame(x, y, turn=0):
        s.cell(x0 + x * ppi, y0 + y * ppi, turn)
    for row in (0, 1):
        x = 0
        for i, w_ in enumerate(rooms):
            kind = r.choice(("single", "single", "single", "single", "pair", "uneven"))
            w = r.choice((36, 36, 32, 30)) if kind == "single" else 36
            gap = _gap(kind, w)
            door = (r.uniform(14, w_ - gap - 14), kind, w, gap, r.choice((1, -1)))
            frame(*((x + w_, depth, 180) if row == 0 else (x, depth + corridor, 0)))
            s.run(w_, [door])
            if i < n - 1:                                                       # the wall to the next room, a closet in it
                inner = []
                if r.random() < 0.55:
                    k = r.choice(("single", "folding", "pocket", "sliding"))
                    v = r.choice((30, 32)) if k in ("pocket", "single") else r.choice((30, 36))
                    inner = [(62 + r.uniform(0, 12), k, v, _gap(k, v), r.choice((1, -1)))]
                frame(x + w_ - s.thick / 2, 0 if row == 0 else depth + corridor, 90)
                s.run(depth, inner)
                if s.wall_marks:
                    at = 20 if inner else r.uniform(30, 110)
                    s.line((at, 0), (at, 8), "note", 0.3)
                    s.tag(at, 8 + 9 / ppi, r.choice(s.wall_marks), s.wall_shape, "note")
            frame(*((x, 0, 0) if row == 0 else (x + w_, high, 180)))            # the outside wall and its window
            a = (w_ - 48) / 2
            s.band(0, a)
            s.band(a + 48, w_)
            for y in (-s.thick, -s.thick / 2, 0):
                s.line((a, y), (a + 48, y), "glaz", 0.25)
            if s.window_marks:
                k = r.randrange(4)
                words = f"W{k + 1}" if s.window_marks == "W" else s.window_marks[k]
                s.tag(a + 24, -s.thick - 14 / ppi - 3, words, s.window_shape, "glaz tag")
            frame(x + w_ / 2, 0.42 * depth if row == 0 else depth + corridor + 0.62 * depth)
            s.text(0, 0, r.choice(("OFFICE", "STORAGE", "LOUNGE", "EXAM")), 6)
            x += w_
    x = 0
    for w_ in rooms:                                                            # the dimension string
        frame(0, -46)
        s.text(x + w_ / 2, -5, f"{w_ // 12}'-{w_ % 12}\"", 6)
        s.line((x, 0), (x + w_, 0), "note", 0.2)
        x += w_
    lists = []
    marks = MARKS.get(s.says_as) or (("D1", "D2", "D3", "D4") if s.says_as == "mark over width" else None)
    if marks:
        lists.append(schedule(dict(zip(marks, CELLS.values()))))
    if s.window_marks:
        words = [f"W{k}" for k in range(1, 5)] if s.window_marks == "W" else list(s.window_marks)
        lists.append(schedule({m: "4'-0\"" for m in words}, name="WINDOW SCHEDULE"))
    return s, lists
