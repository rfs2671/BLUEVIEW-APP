"""WHERE THE WRITING GOES on a sleeve sheet, so that nothing is written over anything else.

A thing to place is a tag list, a set of dimension lines or a pair of coordinates, each with many places it could stand. The nearest place where its writing
covers no other writing, no sleeve and no column, and no line runs through writing, is taken; when none is wholly free, the one that costs least.
After all are placed each is lifted and placed once more, knowing all the others. Same input, same places.

Pure geometry on page points (y down)."""
from __future__ import annotations

import math
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np

Box = Tuple[float, float, float, float]
Seg = Tuple[float, float, float, float]

#: what one conflict costs, in points of distance: writing over writing or over a sleeve; a line through writing; writing on a column; lines on one another
TEXT, THROUGH, SOLID, ALONG, OUT = 4000.0, 420.0, 90.0, 60.0, 9000.0


def text_box(x: float, y: float, w: float, size: float, angle: float = 0.0, back: float = 0.0) -> Box:
    """The box of a line of text whose foot starts at (x, y), `back` of its width before it, turned by `angle` degrees counter-clockwise."""
    c, s = math.cos(math.radians(angle)), -math.sin(math.radians(angle))
    up = (s, -c)                                       # from the foot of the letters to their head, on a page with y down
    x, y = x - back * w * c, y - back * w * s
    pts = [(x + a * c + b * up[0], y + a * s + b * up[1]) for a in (0.0, w) for b in (-0.22 * size, 0.76 * size)]
    return min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)


def _over(boxes: np.ndarray, b: Box, pad: float = 0.0) -> np.ndarray:
    return (boxes[:, 0] < b[2] + pad) & (boxes[:, 2] > b[0] - pad) & (boxes[:, 1] < b[3] + pad) & (boxes[:, 3] > b[1] - pad)


def _crosses(segs: np.ndarray, b: Box) -> np.ndarray:
    """Which segments run through a box (Liang and Barsky)."""
    x, y = segs[:, 0], segs[:, 1]
    dx, dy = segs[:, 2] - x, segs[:, 3] - y
    lo, hi, ok = np.zeros(len(segs)), np.ones(len(segs)), np.ones(len(segs), bool)
    for d, near, far in ((dx, b[0] - x, b[2] - x), (dy, b[1] - y, b[3] - y)):
        flat = np.abs(d) < 1e-9
        ok &= ~flat | ((near < 0) & (far > 0))
        with np.errstate(divide="ignore", invalid="ignore"):
            t0, t1 = np.where(flat, 0.0, near / d), np.where(flat, 1.0, far / d)
        lo, hi = np.maximum(lo, np.minimum(t0, t1)), np.minimum(hi, np.maximum(t0, t1))
    return ok & (hi - lo > 1e-6)


def _along(segs: np.ndarray, s: Seg, near: float = 3.5) -> int:
    """How many segments run on the same line as `s`, one over the other."""
    a, b = np.array(s[:2]), np.array(s[2:])
    n = float(np.hypot(*(b - a)))
    if n < 4.0 or not len(segs):
        return 0
    u = (b - a) / n
    p, q = segs[:, :2] - a, segs[:, 2:] - a
    off = np.maximum(np.abs(p[:, 0] * u[1] - p[:, 1] * u[0]), np.abs(q[:, 0] * u[1] - q[:, 1] * u[0]))
    t0, t1 = p @ u, q @ u
    share = np.minimum(np.maximum(t0, t1), n) - np.maximum(np.minimum(t0, t1), 0.0)
    return int(((off < near) & (share > 4.0)).sum())


class Taken:
    """What already stands on the sheet, by who put it there."""

    def __init__(self, inside: Box):
        self.inside = inside
        self.boxes: List[Tuple[Any, Box]] = []           # writing and sleeves
        self.solid: List[Box] = []                       # columns: better left clear
        self.open: set = set()                           # who may be crossed by a line, though never written over
        self.segs: List[Tuple[Any, Seg]] = []            # lines
        self._made: Optional[tuple] = None
        self.looked = 0                                  # places tried so far

    def add(self, who: Any, boxes: Sequence[Box] = (), segs: Sequence[Seg] = (), open: bool = False):
        if open:
            self.open.add(who)
        self.boxes += [(who, b) for b in boxes]
        self.segs += [(who, s) for s in segs]
        self._made = None

    def lift(self, who: Any):
        self.boxes = [b for b in self.boxes if b[0] != who]
        self.segs = [s for s in self.segs if s[0] != who]
        self._made = None

    def _arrays(self):
        if self._made is None:
            f = lambda v: np.array(v, float).reshape(-1, 4)
            self._made = f([b for _w, b in self.boxes]), f([s for _w, s in self.segs]), f(self.solid), np.array([w in self.open for w, _b in self.boxes], bool)
        return self._made

    def cost(self, boxes: Sequence[Box], segs: Sequence[Seg], own: Sequence[Box] = (), stop: float = math.inf) -> float:
        """`own`: boxes this thing's lines are meant to touch (its sleeves)."""
        self.looked += 1
        B, S, C, free = self._arrays()
        x0, y0, x1, y1 = self.inside
        c = 0.0
        for b in boxes:
            if b[0] < x0 or b[1] < y0 or b[2] > x1 or b[3] > y1:
                c += OUT
            if len(B):
                c += TEXT * int(_over(B, b, 1.2).sum())
            if len(S):
                c += THROUGH * int(_crosses(S, b).sum())
            if len(C):
                c += SOLID * int(_over(C, b).sum())
            if c >= stop:
                return c
        for s in segs:
            if len(B):
                hit = _segment_hits(B, s) & ~free
                if own and hit.any():
                    for o in own:
                        hit &= ~np.all(np.abs(B - np.array(o)) < 1e-6, axis=1)
                c += THROUGH * int(hit.sum())
            c += ALONG * _along(S, s)
            if c >= stop:
                return c
        return c


def _segment_hits(boxes: np.ndarray, s: Seg) -> np.ndarray:
    """Which boxes one segment runs through."""
    x, y, dx, dy = s[0], s[1], s[2] - s[0], s[3] - s[1]
    lo, hi, ok = np.zeros(len(boxes)), np.ones(len(boxes)), np.ones(len(boxes), bool)
    for d, near, far in ((dx, boxes[:, 0] - x, boxes[:, 2] - x), (dy, boxes[:, 1] - y, boxes[:, 3] - y)):
        if abs(d) < 1e-9:
            ok &= (near < 0) & (far > 0)
        else:
            lo, hi = np.maximum(lo, np.minimum(near / d, far / d)), np.minimum(hi, np.maximum(near / d, far / d))
    return ok & (hi - lo > 1e-6)


class Thing:
    """One thing to place. `choices`: [(its distance cost, how)], and `made(how)`: (boxes, segments, what to draw)."""

    def __init__(self, who: Any, choices: List[Tuple[float, Any]], made: Callable[[Any], Tuple[List[Box], List[Seg], Any]], own: Sequence[Box] = ()):
        self.who, self.choices, self.made, self.own = who, sorted(choices, key=lambda c: c[0]), made, list(own)
        self.at: Optional[Dict[str, Any]] = None            # {conflicts, cost, ink, boxes, segs}

    def place(self, taken: Taken) -> None:
        best, got = math.inf, None
        for base, how in self.choices:
            if base >= best:
                break
            boxes, segs, ink = self.made(how)
            c = taken.cost(boxes, segs, self.own, best - base)
            if base + c < best:
                best, got = base + c, {"conflicts": c, "cost": base + c, "ink": ink, "boxes": boxes, "segs": segs}
        self.at = got
        if got:
            taken.add(self.who, got["boxes"], got["segs"])

    def meets(self, other: "Thing") -> bool:
        a, b = self.at, other.at
        if not a or not b:
            return False
        for p, q in ((a, b), (b, a)):
            if q["boxes"]:
                Q = np.array(q["boxes"], float)
                if any(_over(Q, x, 1.2).any() for x in p["boxes"]) or any(_segment_hits(Q, s).any() for s in p["segs"]):
                    return True
        return False


#: places tried on one floor before what stands is taken as it is. Counted, not timed: the same floor always gives the same sheet.
ENOUGH = 8000


def settle(things: Sequence[Thing], taken: Taken, rounds: int = 4) -> None:
    """Every thing placed; then each that stands in conflict is lifted with those it meets and chooses first, and the change is kept when all of them together
    stand better than before."""
    for t in things:
        t.place(taken)
    for _ in range(rounds):
        moved = False
        for t in sorted((t for t in things if t.at and t.at["conflicts"] > 0), key=lambda t: -t.at["conflicts"]):
            if taken.looked > ENOUGH:
                return
            group = [t] + [x for x in things if x is not t and t.meets(x)]
            held = [(x, x.at) for x in group]
            before = sum(x.at["cost"] for x in group)
            for x in group:
                taken.lift(x.who)
            for x in group:
                x.place(taken)
            if sum(x.at["cost"] if x.at else 1e9 for x in group) >= before - 1e-6:
                for x, at in held:
                    taken.lift(x.who)
                    x.at = at
                for x, at in held:
                    taken.add(x.who, at["boxes"], at["segs"])
            else:
                moved = True
        if not moved:
            return


__all__ = ["Taken", "Thing", "settle", "text_box", "TEXT", "THROUGH"]
