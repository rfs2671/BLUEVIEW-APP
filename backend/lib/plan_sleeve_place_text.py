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


#: two lines nearer than this, one over the other, read as one
ALONG_PT = 3.5


def text_box(x: float, y: float, w: float, size: float, angle: float = 0.0, back: float = 0.0) -> Box:
    """The box of a line of text whose foot starts at (x, y), `back` of its width before it, turned by `angle` degrees counter-clockwise."""
    c, s = math.cos(math.radians(angle)), -math.sin(math.radians(angle))
    up = (s, -c)                                       # from the foot of the letters to their head, on a page with y down
    x, y = x - back * w * c, y - back * w * s
    pts = [(x + a * c + b * up[0], y + a * s + b * up[1]) for a in (0.0, w) for b in (-0.22 * size, 0.76 * size)]
    return min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)


def _over(boxes: np.ndarray, b: Box, pad: float = 0.0) -> np.ndarray:
    return (boxes[:, 0] < b[2] + pad) & (boxes[:, 2] > b[0] - pad) & (boxes[:, 1] < b[3] + pad) & (boxes[:, 3] > b[1] - pad)


def _reach(segs: np.ndarray) -> np.ndarray:
    """The box around each segment."""
    return np.concatenate([np.minimum(segs[:, :2], segs[:, 2:]), np.maximum(segs[:, :2], segs[:, 2:])], axis=1)


def _pairs(boxes: np.ndarray, near: np.ndarray, pad: float = 0.0) -> Tuple[np.ndarray, np.ndarray]:
    """(i, j) of every box i of the first list that meets box j of the second."""
    a = near[:, None, :]
    return np.nonzero((boxes[:, 0] < a[..., 2] + pad) & (boxes[:, 2] > a[..., 0] - pad) & (boxes[:, 1] < a[..., 3] + pad) & (boxes[:, 3] > a[..., 1] - pad))[::-1]


def _crosses(segs: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Whether each segment runs through its own box, row by row (Liang and Barsky)."""
    at, step = segs[:, :2], segs[:, 2:] - segs[:, :2]
    near, far = b[:, :2] - at, b[:, 2:] - at
    flat = np.abs(step) < 1e-9
    by = np.where(flat, 1.0, step)
    t0, t1 = np.where(flat, 0.0, near / by), np.where(flat, 1.0, far / by)
    lo, hi = np.maximum(np.minimum(t0, t1).max(1), 0.0), np.minimum(np.maximum(t0, t1).min(1), 1.0)
    return (~flat | ((near < 0) & (far > 0))).all(1) & (hi - lo > 1e-6)


def _along(segs: np.ndarray, s: np.ndarray, near: float = ALONG_PT) -> np.ndarray:
    """Whether each segment runs on the same line as its own of `s`, one over the other, row by row."""
    d = s[:, 2:] - s[:, :2]
    n = np.hypot(d[:, 0], d[:, 1])
    u = d / np.maximum(n, 1e-9)[:, None]
    p, q = segs[:, :2] - s[:, :2], segs[:, 2:] - s[:, :2]
    off = np.maximum(np.abs(p[:, 0] * u[:, 1] - p[:, 1] * u[:, 0]), np.abs(q[:, 0] * u[:, 1] - q[:, 1] * u[:, 0]))
    t0, t1 = (p * u).sum(1), (q * u).sum(1)
    share = np.minimum(np.maximum(t0, t1), n) - np.maximum(np.minimum(t0, t1), 0.0)
    return (n >= 4.0) & (off < near) & (share > 4.0)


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
            self._made = f([b for _w, b in self.boxes]), (S := f([s for _w, s in self.segs])), f(self.solid), np.array([w in self.open for w, _b in self.boxes], bool), _reach(S)
        return self._made

    def cost(self, boxes: Sequence[Box], segs: Sequence[Seg], own: Sequence[Box] = (), stop: float = math.inf) -> float:
        """`own`: boxes this thing's lines are meant to touch (its sleeves)."""
        self.looked += 1
        B, S, C, free, R = self._arrays()
        x0, y0, x1, y1 = self.inside
        c = 0.0
        if len(boxes):
            b = np.array(boxes, float)
            c += OUT * int(np.count_nonzero((b[:, 0] < x0) | (b[:, 1] < y0) | (b[:, 2] > x1) | (b[:, 3] > y1)))
            if len(B):
                c += TEXT * len(_pairs(B, b, 1.2)[0])
            if c >= stop:
                return c
            if len(C):
                c += SOLID * len(_pairs(C, b)[0])
            if len(S):                                   # only the few lines whose own box meets a box of this can run through it
                i, j = _pairs(R, b)
                if len(i):
                    c += THROUGH * int(np.count_nonzero(_crosses(S[i], b[j])))
            if c >= stop:
                return c
        if len(segs):
            s = np.array(segs, float)
            r = _reach(s)
            if len(B):
                i, j = _pairs(B, r)
                on = ~free[i]
                i, j = i[on], j[on]
                if len(i):
                    i = i[_crosses(s[j], B[i])]
                    for o in own if len(i) else ():
                        i = i[~np.all(np.abs(B[i] - np.array(o)) < 1e-6, axis=1)]
                    c += THROUGH * len(i)
                    if c >= stop:
                        return c
            if len(S):
                i, j = _pairs(R, r, ALONG_PT + 0.01)
                if len(i):
                    c += ALONG * int(np.count_nonzero(_along(S[i], s[j])))
        return c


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
                if p["boxes"] and len(_pairs(Q, np.array(p["boxes"], float), 1.2)[0]):
                    return True
                if p["segs"]:
                    s = np.array(p["segs"], float)
                    i, j = _pairs(Q, _reach(s))
                    if len(i) and _crosses(s[j], Q[i]).any():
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
