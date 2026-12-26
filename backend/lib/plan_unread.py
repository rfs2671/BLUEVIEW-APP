"""WHAT IS SURELY DRAWN AS SOMETHING SOLID AND THAT NO READER NAMED, from the drawing's own objects.

Listed one by one, so only what is sure (ruling 2026-12-24): a shape with an outline of its own, closed or between two faces,
of a member's size, that is

  fill      painted, or with ink of its own standing everywhere in it: a colour, hatching, dots, any pattern
  outline   empty, and joined to something that is concrete: it stands round it, touches it, runs from one to the next, or has
            its very size

What is written, pointed at or measured, a bar, a stair flight, a shaft crossed by its diagonals, a table and the architect's
light lines are none. An arrow, a dimension or a bubble on a filled shape does not make it less of one. What is drawn in any
other way, or cannot be told, is not listed, and the clash list says so for the sheet (plan_clash_concrete.style_notes).

Limits are inches on the building, or multiples of the sheet's own lettering height. Nothing here knows a project."""
from __future__ import annotations

import math
import re
import time
from collections import Counter, defaultdict
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

from lib import plan_unread_objects as U
from lib import plan_unread_outlines as O

#: the processor time (seconds) one sheet may take; after that it is given up, and said not to have been looked at
LOOK_S = 15.0
#: the smallest thing that counts, both ways, in inches on the building
LEAST_IN = 6.0
#: a shape with more room than this inside is a room or a slab, not a footing (inches)
CAP_IN = 124.0
#: a fill in one wider than this has its marks no further apart than SPREAD_IN from any point: joists in a bay are none
MEMBER_MAX_IN, SPREAD_IN = 62.0, 4.0
#: an empty outline wider than this is a landing, a balcony or a slab step, unless it stands round a column
EMPTY_MAX_IN = 48.0
#: a line drawing this much lighter than black is the architect's background (0 black, 255 paper)
BACKGROUND_LUM = 190.0
#: ... and one in plain grey may be that from here on: an empty outline drawn so says nothing
GREY_LUM = 110.0
#: paper, in the printed picture
PAPER = 246
#: the treads of a stair stand this far apart, and are this long (inches)
TREAD_IN, TREAD_LONG_IN = (8.5, 14.0), (28.0, 120.0)
#: pixels to a point
PX = 3
#: lettering is taken to be this high (points) on a sheet with none printed
TEXT_PT = 7.0
#: lettering lower than this cannot be read on a printed sheet: limits taken from the lettering stop here
TEXT_LEAST_PT = 6.0


class TooLong(Exception):
    """The sheet took more than its time."""


class _Clock:
    def __init__(self, seconds: float):
        self.end = time.thread_time() + seconds

    def check(self) -> None:
        if time.thread_time() > self.end:
            raise TooLong()


def lum(c) -> float:
    return 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]


class Mark:
    """One stroke or one filled ring."""
    __slots__ = ("p", "z", "obj", "closed", "curved", "fill", "style", "box", "size", "straight", "len", "why", "row", "stops")

    def __init__(self, p, obj, closed, curved, fill):
        self.p, self.obj, self.z, self.closed, self.curved, self.fill = p, obj, obj.z, closed, curved, fill
        lo, hi = p.min(axis=0), p.max(axis=0)
        self.box = (lo[0], lo[1], hi[0], hi[1])
        self.size = float(max(hi[0] - lo[0], hi[1] - lo[1]))
        self.len = math.dist(p[0], p[1]) if len(p) == 2 else float(np.hypot(*(p[1:] - p[:-1]).T).sum())
        self.straight = not closed and self.len <= math.dist(p[0], p[-1]) * 1.001 + 1e-6
        self.style = ("f", obj.fill) if fill else ("s", obj.stroke, round(obj.pen, 2))
        self.why = None                                    # what this mark was proven to be
        self.row = None                                    # the row of lettering it stands in
        self.stops = None                                  # its corners and the middles between them, as shapely points


def _stops(marks: Sequence[Mark]) -> None:
    """Sets `stops`, for all the marks at once."""
    from shapely import points
    q = [np.vstack([m.p, (m.p[1:] + m.p[:-1]) / 2]) for m in marks]
    every, k = points(np.vstack(q)) if q else (), 0
    for m, v in zip(marks, q):
        m.stops, k = every[k:k + len(v)], k + len(v)


def _drawn(marks: Sequence[Mark]) -> np.ndarray:
    """The marks as shapely lines."""
    from shapely import linestrings
    return linestrings(np.vstack([m.p for m in marks]), indices=np.repeat(np.arange(len(marks)), [len(m.p) for m in marks]))


def _steps(lines: Sequence[np.ndarray], step: float) -> Tuple[np.ndarray, np.ndarray]:
    """Points along polylines no further apart than `step`, with the direction of the piece each is on, and how many points
    each polyline has: N x 3, counts."""
    n = np.array([len(p) for p in lines])
    P = np.vstack(lines)
    last = np.cumsum(n) - 1
    piece = np.ones(len(P), dtype=bool)
    piece[last] = False
    a = np.flatnonzero(piece)
    of = np.repeat(np.arange(len(n)), n)[a]
    d = P[a + 1] - P[a]
    k = np.maximum(np.ceil(np.hypot(d[:, 0], d[:, 1]) / step).astype(int), 1)
    i = np.repeat(np.arange(len(a)), k)
    t = (np.arange(len(i)) - np.repeat(np.cumsum(k) - k, k) + 0.5) / k[i]
    way = np.arctan2(d[:, 1], d[:, 0]) % math.pi
    return np.column_stack([P[a[i]] + d[i] * t[:, None], way[i]]), np.bincount(of, weights=k, minlength=len(n)).astype(int)


def _shows(img: np.ndarray, q: np.ndarray) -> np.ndarray:
    """Is there ink on the printed sheet at each point (within a pixel)?"""
    h, w = img.shape
    x, y = (q[:, 0] * PX).astype(int), (q[:, 1] * PX).astype(int)
    out = np.zeros(len(q), dtype=bool)
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            u, v = x + dx, y + dy
            ok = (u >= 0) & (v >= 0) & (u < w) & (v < h)
            out[ok] |= img[v[ok], u[ok]] < PAPER
    return out


# ───────────────────────── lettering ─────────────────────────

class _Sets:
    def __init__(self, n):
        self.a = list(range(n))

    def top(self, i):
        while self.a[i] != i:
            self.a[i] = self.a[self.a[i]]
            i = self.a[i]
        return i

    def join(self, i, j):
        i, j = self.top(i), self.top(j)
        if i != j:
            self.a[j] = i


def _clumps(marks: Sequence[Mark], tol: float) -> List[List[int]]:
    """Marks that touch: [[index]]."""
    from shapely import STRtree
    if len(marks) < 2 or tol > 0.1 and all(m.fill for m in marks):   # filled letters may touch: each ring is its own
        return [[i] for i in range(len(marks))]
    s = _Sets(len(marks))
    g = _drawn(marks)
    a, b = STRtree(g).query(g, predicate="dwithin", distance=tol)
    for i, j in zip(a, b):
        if i < j:
            s.join(int(i), int(j))
    out = defaultdict(list)
    for i in range(len(marks)):
        out[s.top(i)].append(i)
    return list(out.values())


def _bends(marks: Sequence[Mark]) -> int:
    """How often the pen turns within a letter."""
    ends = Counter()
    n = 0
    for m in marks:
        if len(m.p) > 2:
            d = np.diff(m.p, axis=0)
            d = d[np.hypot(d[:, 0], d[:, 1]) > 1e-3]
            a = np.arctan2(d[:, 1], d[:, 0])
            turn = np.abs((np.diff(a) + math.pi) % (2 * math.pi) - math.pi)
            if m.closed or turn.sum() > 1.0:                       # (a stroke that only leans over is no more a letter than a straight one)
                n += int((turn > 0.12).sum())
        if not m.closed:
            for q in (m.p[0], m.p[-1]):
                ends[(round(q[0] * 5), round(q[1] * 5))] += 1
    return n + sum(v - 1 for v in ends.values() if v > 1)


def _shape(P: np.ndarray, h: float) -> frozenset:
    """A letter's shape: the cells of a grid of eighths of its height that it goes through."""
    o = P.min(axis=0)
    return frozenset(map(tuple, np.floor((P - o) / (h / 8.0) + 0.25).astype(int)))


def _alike(a: frozenset, b: frozenset) -> bool:
    return len(a & b) >= 0.8 * max(len(a), len(b))


def _block(marks: Sequence[Mark]) -> bool:
    """A plain block: one filled ring without a dent. A letter has dents or holes."""
    if not all(m.fill for m in marks):
        return False
    from shapely import convex_hull, polygons, area
    g = polygons(max(marks, key=lambda m: m.size).p) if len(max(marks, key=lambda m: m.size).p) > 3 else None
    return g is None or area(g) >= 0.93 * max(float(area(convex_hull(g))), 1e-9)


def _letters(marks: Sequence[Mark], seen: Optional[list] = None) -> Tuple[List[List[List[int]]], float]:
    """Which marks of one run (drawn one after the other with one pen) are lettering, and how high it is. Lettering stands in
    rows: letters of one height on one base line, side by side and not touching, bent, and not one mark over and over. A row is
    its letters, a letter its marks. `seen` collects the points of every shape looked at."""
    groups = _clumps(marks, 0.12)
    if len(groups) < 2:
        return [], 0.0
    bends = [0 if _block([marks[i] for i in g]) else _bends([marks[i] for i in g]) for g in groups]
    if sum(b > 0 for b in bends) == 0:
        return [], 0.0
    all_, n = _steps([m.p for m in marks], 0.5)
    fine = np.split(all_[:, :2], np.cumsum(n)[:-1])
    pts = [np.vstack([fine[i] for i in g] + [marks[i].p for i in g]) for g in groups]
    if seen is not None:
        seen += pts
    d = np.vstack([np.diff(m.p, axis=0) for m in marks])
    ways = np.round(np.degrees(np.arctan2(d[:, 1], d[:, 0])) % 90 / 2).astype(int) * 2 % 90
    turn = Counter({int(a): float(w) for a, w in enumerate(np.bincount(ways, weights=np.hypot(d[:, 0], d[:, 1]))) if w > 0})
    best: Tuple[float, List[List[int]], float] = (0.0, [], 0.0)
    total = sum(m.len for m in marks)
    for a, w in turn.most_common(4):
        if w < 0.08 * total:
            break
        for t in (a, a + 90):
            c, s = math.cos(math.radians(t)), math.sin(math.radians(t))
            F = np.array([[c, -s], [s, c]])                      # u along the row, v across it
            B = np.array([[*(q := p @ F).min(axis=0), *q.max(axis=0)] for p in pts])
            H = B[:, 3] - B[:, 1]
            W = B[:, 2] - B[:, 0]
            for h in {round(float(v), 1) for v in H if 2.0 <= v <= 40.0}:
                full = np.flatnonzero((np.abs(H - h) <= 0.16 * h) & (W <= 1.35 * h))
                if len(full) < 2:
                    continue
                got: List[List[int]] = []
                base = B[full, 3]
                left = set(full.tolist())
                for i in full[np.argsort(base)]:
                    if i not in left:
                        continue
                    row = [j for j in left if abs(B[j, 3] - B[i, 3]) <= 0.16 * h and abs(B[j, 1] - B[i, 1]) <= 0.24 * h]
                    left -= set(row)
                    row.sort(key=lambda j: B[j, 0])
                    part = [row[0]]
                    parts = [part]
                    for j in row[1:]:
                        if B[j, 0] - B[part[-1], 2] > 2.2 * h:
                            part = []
                            parts.append(part)
                        part.append(j)
                    for part in parts:
                        if len(part) < 2 or any(B[y, 0] - B[x, 2] < -0.12 * h for x, y in zip(part, part[1:])):
                            continue                             # one letter on another: not a row of letters
                        if min(B[y, 0] - B[x, 2] for x, y in zip(part, part[1:])) > 0.8 * h and not any(
                                H[j] <= 0.5 * h and W[j] <= 0.8 * h and B[j, 1] >= B[x, 1] - 0.1 * h and B[j, 3] <= B[x, 3] + 0.1 * h
                                and B[j, 0] >= B[x, 2] and B[j, 2] <= B[y, 0] for x, y in zip(part, part[1:]) for j in range(len(B))):
                            continue                             # no two of them stand together, nor a dot or a dash between: not a word
                        shapes: List[frozenset] = []
                        kinds = Counter()
                        for j in part:
                            f = _shape(pts[j] @ F, h)
                            k = next((n for n, g in enumerate(shapes) if _alike(f, g)), None)
                            if k is None:
                                shapes.append(f)
                                k = len(shapes) - 1
                            kinds[k] += 1
                        if len(shapes) < 2 or max(kinds.values()) > 0.67 * len(part) or sum(bends[j] > 0 for j in part) < 0.3 * len(part):
                            continue
                        u0, u1 = B[part[0], 0] - 1.6 * h, B[part[-1], 2] + 1.6 * h
                        v0, v1 = min(B[j, 1] for j in part) - 0.3 * h, max(B[j, 3] for j in part) + 0.3 * h
                        got.append(part + [j for j in range(len(B)) if j not in part and H[j] <= 1.2 * h and W[j] <= 1.5 * h
                                           and B[j, 0] >= u0 and B[j, 2] <= u1 and B[j, 1] >= v0 and B[j, 3] <= v1])
                score = sum(marks[i].len for g in {g for row in got for g in row} for i in groups[g])
                if score > best[0] * 1.02:
                    best = (score, got, h)
    # lettering stands clear: where like marks that are no letters stand among the letters, it is a pattern
    out, h = [], best[2]
    ink = [sum(marks[i].len for i in g) for g in groups]
    box_ = np.array([[*p.min(axis=0), *p.max(axis=0)] for p in pts])
    mid = (box_[:, :2] + box_[:, 2:]) / 2
    size = (box_[:, 2:] - box_[:, :2]).max(axis=1)
    every = {g for row in best[1] for g in row}
    for row in best[1]:
        lo, hi = box_[row, :2].min(axis=0) - 0.6 * h, box_[row, 2:].max(axis=0) + 0.6 * h
        other = [g for g in range(len(groups)) if g not in every and size[g] <= 1.4 * h and (mid[g] > lo).all() and (mid[g] < hi).all()]
        if sum(ink[g] for g in other) > 0.4 * sum(ink[g] for g in row):
            continue
        out.append([groups[g] for g in row])
    return out, h


def _one_middle(letters: Sequence[np.ndarray], h: float) -> bool:
    """Are most of these the arcs of circles round one point? No row of letters is."""
    mid = []
    for p in letters:
        q = p - p.mean(axis=0)
        A = np.column_stack([2 * q, np.ones(len(q))])
        s, _r, rank, _s = np.linalg.lstsq(A, (q ** 2).sum(axis=1), rcond=None)
        if rank < 3:
            continue
        r = math.sqrt(max(float(s[2] + s[0] ** 2 + s[1] ** 2), 0.0))
        if r <= 12 * h and np.abs(np.hypot(*(q - s[:2]).T) - r).max() <= 0.05 * h:
            mid.append(s[:2] + p.mean(axis=0))
    return len(mid) >= 2 and len(mid) >= 0.6 * len(letters) and float(np.ptp(np.array(mid), axis=0).max()) <= 0.4 * h


def _over_and_over(rows: Sequence[Tuple[float, List[np.ndarray]]], shapes: Sequence[np.ndarray]) -> List[bool]:
    """Lettering does not say the same thing over itself: Where most of a row's shapes stand again above and below it, or two
    shapes all round, the row belongs to a pattern. `rows`: (height, the points of each letter); `shapes`: all."""
    from scipy.spatial import cKDTree
    if not rows or len(shapes) < 7:
        return [_one_middle(v, h) for h, v in rows]
    lo, hi = np.array([p.min(axis=0) for p in shapes]), np.array([p.max(axis=0) for p in shapes])
    mid, size = (lo + hi) / 2, (hi - lo).max(axis=1)
    tree = cKDTree(mid)
    signs: Dict[Tuple[int, float], frozenset] = {}

    def sign(k: int, h: float) -> frozenset:
        if (k, h) not in signs:
            signs[k, h] = _shape(shapes[k], h)
        return signs[k, h]
    out = []
    for h, letters in rows:
        big = [p for p in letters if float((p.max(axis=0) - p.min(axis=0)).max()) >= 0.6 * h]      # (dots and dashes are alike in any word)
        asked, again = big[::max(len(big) // 8, 1)], 0
        for p in asked:
            a, b = p.min(axis=0), p.max(axis=0)
            s, c = float((b - a).max()), (a + b) / 2
            near = [k for k in tree.query_ball_point(c, 4.5 * h) if 0.75 * s <= size[k] <= 1.33 * s and np.abs(mid[k] - c).max() > 0.05]
            if len(near) < 3:
                continue
            f = _shape(p, h)
            if sum(_alike(f, sign(k, h)) for k in near) >= max(3, 0.6 * len(near)):
                again += 1
            elif len(near) >= 7:
                kinds: List[Tuple[frozenset, List[int]]] = []
                for k in near:
                    q = next((q for q in kinds if _alike(q[0], sign(k, h))), None)
                    q[1].append(k) if q else kinds.append((sign(k, h), [k]))
                n = sorted((len(q[1]) for q in kinds), reverse=True)[:2]
                again += sum(n) >= 0.8 * len(near) and sum(n) >= 2.5 * len(n)
        out.append(bool(asked) and again >= 0.4 * len(asked) or _one_middle(letters, h))
    return out


def lettering(marks: Sequence[Mark], near, clock) -> None:
    """Marks every mark that is proven lettering (`why` = "text", `row`: which row). Only what stands at one of the outlines in `near`
    (a tree of their boxes) is read."""
    from shapely import box
    marks = [m for m in marks if m.why is None]
    n = len(marks)
    if n < 2:
        return
    B = np.array([m.box for m in marks])
    size = np.array([m.size for m in marks])
    small = size <= 45.0
    reach = size.copy()
    for k in range(1, 5):                                          # the size of what is drawn just before and after
        reach[k:] = np.maximum(reach[k:], np.where(small[:-k], size[:-k], 0))
        reach[:-k] = np.maximum(reach[:-k], np.where(small[k:], size[k:], 0))
    style = [m.style for m in marks]
    wide = np.maximum(reach, 1.0)
    sets = _Sets(n)
    for k in range(1, 25):                                         # filled letters are not always written in reading order
        if k >= n:
            break
        gx = np.maximum(np.maximum(B[k:, 0] - B[:-k, 2], B[:-k, 0] - B[k:, 2]), 0)
        gy = np.maximum(np.maximum(B[k:, 1] - B[:-k, 3], B[:-k, 1] - B[k:, 3]), 0)
        ok = small[k:] & small[:-k] & (np.hypot(gx, gy) <= 1.3 * np.minimum(wide[k:], wide[:-k]))
        for i in np.flatnonzero(ok):
            if style[i] == style[i + k] and (k == 1 or marks[i].fill):
                sets.join(int(i), int(i + k))
    runs = defaultdict(list)
    for i in range(n):
        if small[i]:
            runs[sets.top(i)].append(i)
    rows: List[Tuple[float, List[np.ndarray], List[Mark]]] = []
    shapes: List[np.ndarray] = []
    asked = near.query(box(*B.T), predicate="intersects")[0]
    at = np.zeros(n, dtype=bool)
    at[asked] = True
    for run in runs.values():
        if len(run) < 2 or not at[run].any():
            continue
        clock.check()
        for a in range(0, len(run), 400):                          # a long run is read in pieces
            part = [marks[i] for i in run[a:a + 400]]
            for again in range(4):                                 # strings of another height or turn may share the run
                got, h = _letters(part, None if again else shapes)
                for row in got:
                    mine = [part[k] for g in row for k in g]
                    for m in mine:
                        m.why, m.row = "text", len(rows)
                    rows.append((h, [np.vstack([_steps([part[k].p for k in g], 0.5)[0][:, :2], *(part[k].p for k in g)]) for g in row], mine))
                part = [m for m in part if m.why is None]
                if not got or len(part) < 2:
                    break
    for (_h, _p, mine), pattern in zip(rows, _over_and_over([r[:2] for r in rows], shapes)):
        if pattern:
            for m in mine:
                m.why = m.row = None


# ───────────────────────── symbols ─────────────────────────

def _corners(p: np.ndarray) -> np.ndarray:
    """The corners of a closed ring: points where the pen turns."""
    q = p[:-1] if math.dist(p[0], p[-1]) < 0.05 else p
    keep = np.hypot(*(q - np.roll(q, 1, axis=0)).T) > 0.02
    q = q[keep]
    if len(q) < 3:
        return q
    a, b = q - np.roll(q, 1, axis=0), np.roll(q, -1, axis=0) - q
    turn = np.abs(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]) / (np.hypot(*a.T) * np.hypot(*b.T) + 1e-9)
    return q[(turn > 0.05) | ((a * b).sum(axis=1) < 0)]


def _sharp(c: np.ndarray) -> bool:
    """A triangle with a corner sharper than any column has."""
    s = sorted(math.dist(c[i], c[(i + 1) % 3]) for i in range(3))
    return s[0] <= 0.62 * s[1]


def _discs(marks: Sequence[Mark], most: float) -> List[Tuple[Tuple[float, float], float, List[Mark]]]:
    """Solid discs up to `most` across: [(middle, width, what it is painted with)]. A disc may be painted in slices."""
    runs, last = [], None
    for m in marks:
        if not m.fill and m.obj.kind != "strip":
            continue
        ink = m.obj.fill or m.obj.stroke
        if last is not None and ink == (last.obj.fill or last.obj.stroke) and m.z - last.z <= 1 and m.size <= most:
            runs[-1].append(m)
        else:
            runs.append([m])
        last = m
    out = []
    for run in runs:
        if len(run) == 1 and not run[0].curved and len(run[0].p) < 13 or not any(m.fill for m in run):
            continue
        lo, hi = np.min([m.box[:2] for m in run], axis=0), np.max([m.box[2:] for m in run], axis=0)
        w, h = hi - lo
        if max(w, h) > most or max(w, h) < 0.5 or abs(w - h) > 0.1 * max(w, h):
            continue
        c, r = (lo + hi) / 2, max(w, h) / 2
        q = np.vstack([m.p for m in run]) - c
        d = np.hypot(q[:, 0], q[:, 1])
        rim = d > 0.9 * r
        ways = np.unique((np.arctan2(q[rim, 1], q[rim, 0]) / (math.pi / 6)).round() % 12)
        if d.max() <= 1.06 * r and len(ways) == 12:
            out.append(((float(c[0]), float(c[1])), float(2 * r), run))
    return out


def targets(marks: Sequence[Mark], img: np.ndarray, text_pt: float) -> None:
    """A survey target: a small circle inked in two opposite quarters and empty in the other two."""
    done = []
    for m in marks:
        if not (m.closed and m.curved) or m.fill or m.size > 3 * text_pt or m.why:
            continue
        w, h = m.box[2] - m.box[0], m.box[3] - m.box[1]
        if abs(w - h) > 0.05 * max(w, h) or w < 3:
            continue
        cx, cy = (m.box[0] + m.box[2]) / 2, (m.box[1] + m.box[3]) / 2
        for turn in (0.0, math.pi / 4):
            a = turn + np.pi / 4 + np.arange(4) * np.pi / 2
            a = a[:, None] + np.linspace(-0.4, 0.4, 5)[None, :]
            x = (cx + 0.65 * w / 2 * np.cos(a)) * PX
            y = (cy + 0.65 * w / 2 * np.sin(a)) * PX
            v = img[np.clip(y.astype(int), 0, img.shape[0] - 1), np.clip(x.astype(int), 0, img.shape[1] - 1)]
            full, bare = v.max(axis=1) < 130, np.median(v, axis=1) > 200
            if full[0] and full[2] and bare[1] and bare[3] or full[1] and full[3] and bare[0] and bare[2]:
                done.append((m.box, m))
                break
    for b, ring in done:
        for m in marks:
            if m.why is None and m.box[0] > b[0] - 0.6 and m.box[1] > b[1] - 0.6 and m.box[2] < b[2] + 0.6 and m.box[3] < b[3] + 0.6:
                m.why = "target"


def symbols(marks: Sequence[Mark], text_pt: float) -> None:
    """Arrowheads (a small triangle whose axis is the line it ends) and the dot where an arrowed line crosses a bar or a pointing line ends."""
    from shapely import Point, STRtree
    big = [m for m in marks if not m.fill and m.why is None and not m.closed and m.len > 1.5 * text_pt]
    if not big:
        return
    lines = _drawn(big)
    tree = STRtree(lines)
    ends = np.array([q for m in big for q in (m.p[0], m.p[-1])])
    aim = ends - np.array([q for m in big for q in (m.p[1], m.p[-2])])
    aim /= np.hypot(aim[:, 0], aim[:, 1])[:, None] + 1e-9
    from scipy.spatial import cKDTree
    ek = cKDTree(ends)
    arrowed = set()
    for m in marks:
        if m.why or not (m.closed or m.fill) or not 0.2 * text_pt < m.size <= 4.0 * text_pt or m.curved:
            continue
        c = _corners(m.p)
        if m.size > 2.2 * text_pt and not (len(c) == 3 and _sharp(c)):
            continue
        if len(c) == 4:                                           # a barbed head has a notch: its four corners are not a plain box
            e = np.roll(c, -1, axis=0) - c
            w = e[:, 0] * np.roll(e, -1, axis=0)[:, 1] - e[:, 1] * np.roll(e, -1, axis=0)[:, 0]
            if (w > 0).all() or (w < 0).all():
                continue
        elif len(c) != 3:
            continue
        for k in range(len(c)):                                   # tip k, the others behind it
            rest = np.delete(c, k, axis=0)
            far = rest[np.argsort(np.hypot(*(rest - c[k]).T))][-2:] if len(c) == 3 else rest
            back = far.mean(axis=0) if len(c) == 3 else None
            if back is None:                                      # a barbed head: the notch lies between the barbs
                order = sorted(range(3), key=lambda j: np.hypot(*(rest[j] - c[k])))
                back = rest[order[1:]].mean(axis=0)
                far = rest[order[1:]]
            axis = c[k] - back
            L = float(np.hypot(*axis))
            sides = np.hypot(*(far - c[k]).T)
            if L < 0.5 or abs(sides[0] - sides[1]) > 0.12 * max(sides) or np.hypot(*(far[0] - far[1])) > 1.3 * L:
                continue
            axis = axis / L
            hit = [j for q in (back, c[k]) for j in ek.query_ball_point(q, max(0.12 * L, 0.6) + 0.35 * L)
                   if abs(float(aim[j] @ axis)) > 0.985 and abs(float((ends[j] - c[k]) @ np.array([-axis[1], axis[0]]))) < 0.12 * L + 0.2]
            if hit:
                m.why = "arrowhead"
                arrowed.update(j // 2 for j in hit)
                break
    # an open arrowhead: two short strokes, or one bent one, meeting at the end of a line
    short = [m for m in marks if m.why is None and not m.closed and not m.fill and 0.3 * text_pt < m.len <= 3.0 * text_pt and len(m.p) in (2, 3)]
    tips: Dict[int, List[Tuple[Mark, np.ndarray]]] = defaultdict(list)
    free = Counter((round(q[0] * 2), round(q[1] * 2)) for m in marks if not m.closed and not m.fill for q in (m.p[0], m.p[-1]))
    alone = lambda q: sum(free[(round(q[0] * 2) + i, round(q[1] * 2) + j)] for i in (-1, 0, 1) for j in (-1, 0, 1)) == 1
    for m in short:
        if not (alone(m.p[0]) or alone(m.p[-1])):                  # the barbs of an arrow end in nothing
            continue
        for q, r in ([(m.p[0], m.p[1]), (m.p[1], m.p[0])] if len(m.p) == 2 else [(m.p[1], m.p[0]), (m.p[1], m.p[2])]):
            for j in ek.query_ball_point(q, 0.6):
                v = (r - q) / (np.hypot(*(r - q)) + 1e-9)
                if big[j // 2] is not m and alone(r) and -0.985 < float(v @ aim[j]) < -0.7:
                    tips[j].append((m, v))
    for j, got in tips.items():
        side = [v[0] * aim[j][1] - v[1] * aim[j][0] for _m, v in got]
        if side and min(side) < 0 < max(side):
            arrowed.add(j // 2)
            for m, _v in got:
                m.why = "arrowhead"
    rings = [(m, (m.box[0] + m.box[2]) / 2, (m.box[1] + m.box[3]) / 2) for m in marks if m.closed and not m.fill and m.size < 2.4 * text_pt]
    for (x, y), w, run in _discs([m for m in marks if m.why is None], 2.0 * text_pt):
        c = Point(x, y)
        through = [int(j) for j in tree.query(c, predicate="dwithin", distance=0.12 * w + 0.15)]
        if len(through) >= 2 and any(j in arrowed for j in through) or w <= 1.2 * text_pt and through:
            for m in run:
                m.why = "dot on a bar"
            for m, u, v in rings:
                if m.why is None and m.size < 1.2 * w and math.hypot(x - u, y - v) < 0.1 * w:
                    m.why = "dot on a bar"


# ───────────────────────── what is drawn ─────────────────────────

def _whole(subs: Sequence[tuple]) -> List[tuple]:
    """Some programs paint a four-sided strip as two triangles: two that share a side are one."""
    out: List[tuple] = []
    for p, closed, curved in subs:
        if out and closed and not curved and len(p) == 4 and out[-1][1] and len(out[-1][0]) == 4 and not out[-1][2]:
            a, b = out[-1][0][:3], p[:3]
            same = np.hypot(*(a[:, None] - b[None]).transpose(2, 0, 1)) < 0.02
            if same.any(axis=1).sum() == 2 == same.any(axis=0).sum():
                lone, k = b[~same.any(axis=0)][0], int(np.flatnonzero(~same.any(axis=1))[0])
                out[-1] = (np.array([a[k], a[(k + 1) % 3], lone, a[(k + 2) % 3], a[k]]), True, False)
                continue
        out.append((p, closed, curved))
    return out


def _strip(p: np.ndarray) -> Optional[Tuple[np.ndarray, float]]:
    """The middle line of a filled ring that is only a pen's width across, and that width, or None."""
    a, b, c, d = (p[0], p[1], p[2], p[3]) if len(p) == 5 else (p[0], p[1], p[2], p[2])
    if len(p) == 4:
        return None
    s, t = math.dist(a, b), math.dist(b, c)
    if s < t:
        a, b, c, d, s, t = b, c, d, a, t, s
    if t > 2.0 or s < 4 * t or abs(math.dist(c, d) - s) > 0.1 * s:
        return None
    return np.array([(a + d) / 2, (b + c) / 2]), max(round(float(t), 1), 0.25)


def _marks(objs: Sequence[U.Obj], img: np.ndarray) -> List[Mark]:
    """Every stroke and every filled ring that can be seen on the printed sheet; of a line partly hidden, the part that can."""
    marks: List[Mark] = []
    for o in objs:
        if o.kind not in ("path", "glyphs"):
            continue
        for p, closed, curved in (_whole(o.subs) if o.fill and len(o.subs) > 1 else o.subs):
            if o.kind == "glyphs":                                # a letter of a pattern font: a small mark in the middle of its place
                p = p.mean(axis=0) + 0.3 * (p - p.mean(axis=0))
            elif o.fill and closed and len(p) in (4, 5) and (axis := _strip(p)) is not None:
                if lum(o.fill) < BACKGROUND_LUM:                  # a line drawn as a filled strip
                    marks.append(Mark(axis[0], U.Obj(o.z, "strip", [(axis[0], False, False)], None, o.fill, axis[1], 0), False, False, False))
                continue
            if o.fill and min(o.fill) < (235 if max(o.fill) - min(o.fill) < 8 else PAPER) and not (o.stroke and len(p) < 4):
                marks.append(Mark(p, o, closed, curved, True))
            elif o.stroke and min(o.stroke) < PAPER:              # (white on white is nothing)
                marks.append(Mark(p, o, closed, curved, False))
    if not marks:
        return []
    S, n = _steps([m.p for m in marks], 1.0)
    cut = np.concatenate([[0], np.cumsum(n)]).tolist()
    seen = _shows(img, S)
    shares = (np.add.reduceat(seen.astype(float), cut[:-1]) / n).tolist()
    left = []
    for m, share, a, b in zip(marks, shares, cut[:-1], cut[1:]):
        if m.fill and m.size > 2.0 or m.obj.kind == "glyphs" or share >= 0.9 or m.obj.dash and share >= 0.2:
            left.append(m)
        elif m.straight and not m.fill and share > 0:
            q, i = S[a:b, :2], np.flatnonzero(seen[a:b])
            for part in np.split(i, np.flatnonzero(np.diff(i) > 3) + 1):
                if len(part) > (5 if m.len > 12.0 else 1):        # (a bit of a cut off line under the ink of another is no line)
                    left.append(Mark(np.array([q[part[0]], q[part[-1]]]), m.obj, False, False, False))
        elif share >= 0.34:
            left.append(m)
    return left


def _two_ways(g, least: float) -> bool:
    """At least `least` across both ways as a whole, and a shape rather than a bent line (a steel section counts)."""
    r = g.minimum_rotated_rectangle
    if r.geom_type != "Polygon":
        return False
    c = np.array(r.exterior.coords)
    return min(math.dist(c[0], c[1]), math.dist(c[1], c[2])) >= 0.92 * least and (
        g.area >= 0.2 * r.area or g.buffer(-0.45 * least).buffer(0.45 * least).area >= 0.85 * g.area)


def _pointer(p: np.ndarray) -> bool:
    """A triangle, or a shape with a sharp point: it points at something."""
    c = _corners(p)
    if len(c) == 3:
        return True
    a, b = np.roll(c, 1, axis=0) - c, np.roll(c, -1, axis=0) - c
    return len(c) <= 8 and bool(((a * b).sum(axis=1) >= 0.6 * np.hypot(*a.T) * np.hypot(*b.T)).any())


def _painted(objs: Sequence[U.Obj], marks: Sequence[Mark], img: np.ndarray, least: float, text_pt: float, wide: float) -> List:
    """Painted shapes, pictures, shadings and lines as broad as a wall, with their paint showing."""
    from shapely import LineString, Polygon, contains_xy
    out = []

    def shows(g, paint, share=0.03) -> bool:
        if g.is_empty:
            return False
        x0, y0, x1, y1 = [int(v * PX) for v in g.bounds]
        x0, y0, x1, y1 = max(x0, 0), max(y0, 0), min(x1 + 1, img.shape[1]), min(y1 + 1, img.shape[0])
        if x1 <= x0 or y1 <= y0:
            return False
        step = max(int(math.sqrt((x1 - x0) * (y1 - y0) / 40000.0)), 1)
        Y, X = np.mgrid[y0:y1:step, x0:x1:step]
        inside = contains_xy(g, (X.ravel() + 0.5) / PX, (Y.ravel() + 0.5) / PX)
        v = img[Y.ravel()[inside], X.ravel()[inside]]
        # (a pale colour prints hardly darker than paper: there its own tone is looked for)
        return len(v) > 0 and float((v <= max(PAPER - 1, min(lum(paint) + 1.5, 253.0) if paint else 0)).mean()) >= share
    by_obj = defaultdict(list)
    for m in marks:
        if m.fill and m.why is None and m.size >= least * 0.9:
            by_obj[m.z].append(m)
        elif not m.fill and m.obj.pen >= 0.9 * least and m.len > m.obj.pen:
            out.append(LineString(m.p).buffer(m.obj.pen / 2, cap_style="flat"))
    for o in objs:
        if o.kind in ("picture", "shading"):
            g = Polygon(o.subs[0][0]).buffer(0)
            if not g.buffer(-0.45 * least).is_empty and shows(g, None):
                out.append(g)
        elif o.kind == "path" and by_obj.get(o.z):
            for m in by_obj[o.z]:
                if len(m.p) < 4 or m.size <= 6 * text_pt and _pointer(m.p):
                    continue
                g = Polygon(m.p).buffer(0)
                if g.is_empty or not _two_ways(g, least):
                    continue
                hole = False
                if len(o.subs) <= 60:
                    for p, _c, _u in o.subs:
                        if p is not m.p and len(p) > 3:
                            h = Polygon(p).buffer(0)
                            if h.area < g.area and g.contains(h):
                                g = g.difference(h)
                            hole = hole or h.area > g.area and h.contains(g)
                if shows(g, o.fill, 0.5 if hole else 0.03):
                    out.append(g)
    return [g for g in out if g.buffer(-0.5 * wide).is_empty]


# ───────────────────────── outlines ─────────────────────────

def _lines(marks: Sequence[Mark], text_boxes: np.ndarray, text_pt: float, least: float) -> List[O.Line]:
    """The sheet's straight lines, without those that carry a dimension: these are marked as what they are."""

    def stands(a, b) -> bool:
        """Lettering stands in the gap between two ends."""
        g = math.dist(a, b)
        if g > 8 * text_pt or not len(text_boxes):
            return False
        x, y = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        return bool(((text_boxes[:, 0] - 1.5 <= x) & (x <= text_boxes[:, 2] + 1.5) & (text_boxes[:, 1] - 1.5 <= y) & (y <= text_boxes[:, 3] + 1.5)).any())
    open_ = [m for m in marks if m.why is None and not m.fill and not m.closed and (m.straight or m.size >= least)]
    ls = O.lines(open_, stands)
    tips = [np.array([(m.box[0] + m.box[2]) / 2, (m.box[1] + m.box[3]) / 2]) for m in marks if m.why == "arrowhead"]
    dims = O.measured(ls, open_, tips, text_pt)
    for i in dims:
        for m in ls[i].of:
            if m.straight:
                m.why = "dimension"
    return [l for i, l in enumerate(ls) if i not in dims]


def _ink(img: np.ndarray) -> np.ndarray:
    """Where the sheet is printed on, one pixel wider all round."""
    on = img < PAPER
    for _ in range(2):                                             # up and down, then left and right
        wide = on.copy()
        wide[1:] |= on[:-1]
        wide[:-1] |= on[1:]
        on = wide.T
    return on.astype(np.uint8)


def _outlines(marks: Sequence[Mark], ls: Sequence[O.Line], img: np.ndarray, text_pt: float, ppi: float, least: float, most: float) -> List[Tuple[str, np.ndarray]]:
    """[(how it is drawn, its ring)]: closed in one go or put together from lines and dashes ("closed"), two faces with ink across
    both ends ("strip"), two curved faces
    that keep their distance ("curved"), or two straight faces with open ends ("faces")."""
    live = [m for m in marks if m.why is None and not m.fill]
    out = [("closed", m.p) for m in live if m.closed and len(m.p) > 3 and m.size >= 0.9 * least]
    open_ = [m for m in live if not m.closed]
    base = min(max(O.CORNER_IN * ppi, 0.8), 2.0)
    bent = [(m.p, 0.0) for m in open_ if not m.straight and m.size >= 0.5 * least]
    rows, paths = O.loops(open_, text_pt)
    out += [("closed", p) for p in rows + O.joined([(l.p, l.gap) for l in ls if l.len >= 0.25 * least] + bent, base)]
    out += [("strip", p) for p in O.strips(ls, ppi, text_pt, _ink(img), PX, least, most)]
    out += [("curved", p) for p in O.bows([(m.p, m.style) for m in open_ if not m.straight and m.len >= 2 * least] + [q for q in paths if len(q[0]) > 3], least, most)]
    return out + [("faces", p) for p in O.faces(ls, least, most)]


#: what is written on a member: its mark, its size, its bars, or a word for what it is
_MARK = re.compile(r"\d{0,2}[A-Z]{1,4}[-. ]?\d{1,2}[A-Z]?")
_SIZE = re.compile(r"\d+[\"'\u201d]?[ ]?[X\u00d7][ ]?\d+[\"'\u201d]?.*|\(?\d*\)?-?#\d+.*")
_WORD = re.compile(r"\b(CONC|CONCRETE|WALLS?|COLS?|COLUMNS?|PIERS?|BEAMS?|GIRDERS?|CAPS?|PILES?|FOOTINGS?|FTGS?|FDN|FOUNDATION|LINTEL|HEADER|SHEAR|CMU|CORE)\b")
#: the heading of a table or a list has the same words
_HEADING = re.compile(r"\b(SCHEDULES?|NOTES?|LEGEND|DETAILS?|TYPICAL|TYP|MARK|TYPE|SIZE|PLAN|SECTION)\b")
#: the neighbour's house, in a shape wider than any member
_NEXT_DOOR = re.compile(r"\b(ADJACENT|ADJ|NEIGHBOU?R\w*|BUILDING|BLDG|STORY|LOT|N\.?I\.?C)\b")
#: a note is longer than what is written on a member
_LABEL_WORDS = 8


def _member_name(words: Sequence[Optional[str]]) -> bool:
    """Does an outline's own lettering read like what is written on a member?"""
    if not words or any(w is None for w in words):
        return False
    t = " ".join(words).upper()
    part = t.split()
    return len(part) <= _LABEL_WORDS and not _HEADING.search(t) and bool(_WORD.search(t) or any(_MARK.fullmatch(p) or _SIZE.fullmatch(p) for p in [*part, *(w.upper() for w in words)]))


def _inside(g, own: Sequence[Mark], thick: float) -> List[Mark]:
    """What stands in the outline and is no part of it: some of its corners, or the middle of a side, is off the outline's own line."""
    return _off(g, own, max(0.45, 0.05 * thick))


def _off(g, ms: Sequence[Mark], far: float) -> List[Mark]:
    """The marks that come further than that from an outline's line."""
    from shapely import distance
    if not ms:
        return []
    d = distance(np.concatenate([m.stops for m in ms]), g.boundary)
    return [m for m, v in zip(ms, np.maximum.reduceat(d, np.cumsum([0] + [len(m.stops) for m in ms[:-1]]))) if v > far]


def _trimmed(m: Mark) -> np.ndarray:
    """A straight stroke without its last point at each end: one cut off at an outline shows as far as the outline's own ink."""
    u = (m.p[-1] - m.p[0]) / m.len if m.straight and m.len > 3.0 else 0.0
    return np.array([m.p[0] + u, m.p[-1] - u]) if m.straight and m.len > 3.0 else m.p


def _strokes(ms: Sequence[Mark]) -> np.ndarray:
    """The marks as shapely lines."""
    from shapely import linestrings
    ps = [_trimmed(m) for m in ms]
    return linestrings(np.vstack(ps), indices=np.repeat(np.arange(len(ps)), [len(p) for p in ps])) if ps else np.array([])


def _pieces_of(ms: Sequence[Mark]) -> int:
    return sum(1 if m.curved or m.size < 1.0 else min(len(m.p) - 1, 6) for m in ms)


def _ways(ms: Sequence[Mark]) -> int:
    """How many ways the straight pieces of some marks run."""
    a = np.sort(np.concatenate([np.degrees(np.arctan2(*(d := np.diff(m.p, axis=0)).T[::-1]))[np.hypot(*d.T) > 0.5] for m in ms]) % 180.0)
    return 0 if not len(a) else max(int((np.diff(a, append=a[0] + 180.0) > 4.0).sum()), 1)


def _full(g, ms: Sequence[Mark], spread: float, share: float, sided: bool) -> bool:
    """Has the shape a fill of its own: four pieces or more of one pen, standing all over it (what is written in the middle of a
    bubble does not), hardly any part of it further from them than `spread`? A few pieces are a fill only as hatching or a net: the
    arrow in a north sign runs every way. `sided`: only its long sides are drawn as such; what
    runs along with them (bars, the steps of a facade) is then no fill."""
    from scipy import ndimage as N
    from shapely import convex_hull, multipoints
    from PIL import Image, ImageDraw
    if sided:
        e, _a, _b = _axes(g)
        ms = [m for m in ms if not (m.straight and m.len > 2.0 and abs((m.p[-1] - m.p[0]) @ e) >= 0.97 * m.len)]
    by, rim = defaultdict(list), 0.2 * min(g.area / (0.5 * g.length), _axes(g)[2])
    for m in ms:
        by[m.style[1:]].append(m)
    x0, y0, x1, y1 = g.bounds
    unit = max(0.5, math.sqrt((x1 - x0) * (y1 - y0) / 4e5))
    size = int((x1 - x0) / unit) + 3, int((y1 - y0) / unit) + 3
    at = lambda q: [((x - x0) / unit + 1, (y - y0) / unit + 1) for x, y in q]
    for one in by.values():
        if _pieces_of(one) < 4 or convex_hull(multipoints(np.vstack([m.p for m in one]))).intersection(g).area < 0.6 * g.area:
            continue
        if _pieces_of(one) < 12 and _ways(one) > 2:
            continue
        ends = np.array([(m.p[0], m.p[-1]) for m in one if m.straight and m.len > 3.0])
        if len(ends) > 3 and (np.hypot(*(ends - ends[0, :, None, None]).transpose(3, 0, 1, 2)).min(axis=2) < 1.5).mean(axis=1).max() > 0.9:
            continue                                               # (the spokes of a wheel, a winding stair)
        # (a second line along the edge is a border)
        if _pieces_of(_off(g, one, rim)) < 2:
            continue
        im, room = Image.new("1", size, 0), Image.new("1", size, 0)
        d, r = ImageDraw.Draw(im), ImageDraw.Draw(room)
        r.polygon(at(g.exterior.coords), fill=1)
        for h in g.interiors:
            r.polygon(at(h.coords), fill=0)
        for m in one:
            d.line(at(m.p), fill=1)
        v = (N.distance_transform_edt(~np.array(im)) * unit)[np.array(room)]
        if len(v) and float((v <= max(spread, 4.5)).mean()) >= share:
            return True
    return False


def _axes(g) -> Tuple[np.ndarray, float, float]:
    """(the direction of its long side, long side, short side) of the box round a shape."""
    c = np.array(g.minimum_rotated_rectangle.exterior.coords)
    a, b = c[1] - c[0], c[2] - c[1]
    a, b = (a, b) if np.hypot(*a) >= np.hypot(*b) else (b, a)
    return a / max(np.hypot(*a), 1e-9), float(np.hypot(*a)), float(np.hypot(*b))


def _flights(ls: Sequence[O.Line], marks: Sequence[Mark], ppi: float) -> List[Tuple[object, int]]:
    """The stair flights, [(ground, treads)]: three lines or more of one length, one straight behind the other at the step of a
    stair. Where the break line cuts a flight in two it is still one."""
    from shapely import MultiLineString
    from scipy.spatial import cKDTree
    sides = [l.p for l in ls] + [m.p[k:k + 2] for m in marks if m.closed and m.why is None and len(m.p) <= 6 for k in range(len(m.p) - 1)]     # (a tread may be a box)
    L = {tuple(np.round((p[0] + p[1]) / 2)): p for p in sides if TREAD_LONG_IN[0] * ppi <= math.dist(p[0], p[1]) <= TREAD_LONG_IN[1] * ppi}
    if len(L) < 3:
        return []
    P = np.array(list(L.values()))
    M, D = P.mean(axis=1), P[:, 1] - P[:, 0]
    n = np.hypot(*D.T)
    E = D / n[:, None]
    pr = cKDTree(M).query_pairs(6 * TREAD_IN[1] * ppi, output_type="ndarray")
    i, j = pr[:, 0], pr[:, 1]
    v = M[j] - M[i]
    along, off = np.abs((v * E[i]).sum(axis=1)), np.abs(v[:, 0] * E[i][:, 1] - v[:, 1] * E[i][:, 0]) / ppi
    alike = (np.abs((E[i] * E[j]).sum(axis=1)) > 0.999) & (along <= 0.06 * n[i]) & (np.abs(n[i] - n[j]) <= 0.12 * n[i])
    close = np.zeros(len(L), dtype=bool)                           # (hatching: its lines stand closer than any treads)
    for k in (i, j):
        close[k[alike & (off > 0.25 * TREAD_IN[0]) & (off < 0.85 * TREAD_IN[0])]] = True
    alike &= ~(close[i] | close[j])
    s, step = _Sets(len(L)), {}
    for a, b, o in zip(*(k[alike & (off >= TREAD_IN[0]) & (off <= TREAD_IN[1])].tolist() for k in (i, j, off))):
        s.join(a, b)
        step.setdefault(a, []).append(o)
        step.setdefault(b, []).append(o)

    def runs() -> List[List[int]]:
        by = defaultdict(list)
        for k in step:
            by[s.top(k)].append(k)
        return [r for r in by.values() if len(r) >= 3]
    tread = {k for r in runs() if np.ptp([o for k in r for o in step[k]]) <= 0.1 * TREAD_IN[1] for k in r}
    for a, b in zip(i[alike].tolist(), j[alike].tolist()):
        if a in tread and b in tread:
            s.join(a, b)
    out = [(MultiLineString([P[k] for k in r]).convex_hull.buffer(1.0), len(r), E[r[0]]) for r in runs() if r[0] in tread]
    # (what is ruled across as well is a mat of bars or a net)
    return [(f, n) for f, n, e in out if not any(abs(float(e @ u)) < 0.1 and f.intersection(g).area >= 0.6 * f.area for g, _n, u in out)]


def _crossed(g, ms: Sequence[Mark]) -> bool:
    """A shaft or an opening: both its diagonals are drawn (a label may stand in their middle), and next to nothing else."""
    r = np.array(g.minimum_rotated_rectangle.exterior.coords)[:4]
    if _pieces_of(ms) > 12:
        return False
    near, on = 0.12 * max(math.dist(r[0], r[1]), math.dist(r[1], r[2])), 0
    for i in range(4):
        way = r[(i + 2) % 4] - r[i]
        far = float(np.hypot(*way))
        on += any(m.straight and m.len >= 0.12 * far and math.dist(a, r[i]) <= near and float((b - a) @ way) >= 0.995 * m.len * far
                  for m in ms for a, b in ((m.p[0], m.p[-1]), (m.p[-1], m.p[0])))
    return on >= 3


def _cloud(p: np.ndarray, text_pt: float) -> bool:
    """A cloud round a changed note: a ring of eight or more equal bows, each bulging out, meeting in sharp dents."""
    q = p[:-1] if math.dist(p[0], p[-1]) < 0.05 else p
    q = q[np.hypot(*(q - np.roll(q, 1, axis=0)).T) > 0.02]
    if len(q) < 24:
        return False
    a, b = q - np.roll(q, 1, axis=0), np.roll(q, -1, axis=0) - q
    turn = np.degrees(np.arctan2(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0], (a * b).sum(axis=1)))
    if turn.sum() < 0:
        turn = -turn
    dents = np.flatnonzero(turn < -40)
    if len(dents) < 8 or turn[turn > 0].max(initial=0) > 60:
        return False
    d = np.hypot(*(q[dents] - q[np.roll(dents, 1)]).T)
    return float(np.mean(np.abs(d - np.median(d)) <= 0.35 * np.median(d))) >= 0.7 and np.median(d) <= 4 * text_pt


def _thick(g, least: float, most: float) -> float:
    """The width of the widest part of a shape."""
    lo, hi = 0.0, most
    while hi - lo > 0.05 * least:
        mid = (lo + hi) / 2
        lo, hi = (lo, mid) if g.buffer(-mid / 2, quad_segs=2).is_empty else (mid, hi)
    return hi


def _in_a_row(rings: Sequence, ppi: float) -> set:
    """Which outlines stand side by side with two others like themselves, or more: the boxes of a table, the treads of a stair (of
    these two are enough)."""
    from shapely import STRtree
    A, box_ = [g.area for g in rings], [_axes(g) for g in rings]
    s = _Sets(len(rings))
    for a, b in zip(*(k.tolist() for k in STRtree(rings).query(rings, predicate="dwithin", distance=0.6))):
        if a < b and 0.8 <= A[a] / A[b] <= 1.25 and rings[a].intersection(rings[b]).area < 0.1 * A[a]:
            edge = rings[a].buffer(0.6).intersection(rings[b].boundary).length
            if edge >= 0.35 * box_[a][1] and edge >= 0.35 * box_[b][1]:
                s.join(a, b)
    n = Counter(s.top(k) for k in range(len(rings)))
    step = lambda k: TREAD_IN[0] * ppi <= box_[k][2] <= TREAD_IN[1] * ppi and box_[k][1] >= TREAD_LONG_IN[0] * ppi
    return {k for k in range(len(rings)) if n[s.top(k)] >= (2 if step(k) else 3)}


def _beside_known(found: Sequence[Tuple[str, object]], known_u: Sequence, ppi: float, least: float) -> List[Tuple[str, object]]:
    """What of each shape is not read already."""
    from shapely import STRtree, unary_union
    if not known_u:
        return list(found)
    kt = STRtree(known_u)
    left = []
    for why, g in found:
        near = [known_u[i] for i in kt.query(g, predicate="intersects")]
        if near:
            u = unary_union(near)
            # what a wall that was read leaves over of its own outline is its rim, less than half as thick; a cap or a footing has
            # most of its ground outside the column on it, and there all that is wide enough counts
            thin = 0.42 * least
            if u.intersection(g).area >= 0.5 * g.area:
                thin = max(thin, 0.24 * _thick(g, least, CAP_IN * ppi))
            g = g.difference(u.buffer(0.12 * least + (1.0 if u.intersection(g).area >= 0.5 * g.area else 0.0)))
            wide_ = g.buffer(-thin)
            if wide_.is_empty:
                continue
            g = g.intersection(wide_.buffer(thin + 1.0))
        left.append((why, g))
    return left


def _together(found: Sequence[Tuple[str, object]], ppi: float) -> List[dict]:
    """The shapes as places: what covers the same ground is one."""
    from shapely import STRtree, unary_union
    if not found:
        return []
    gs = [g for _w, g in found]
    s = _Sets(len(gs))
    for i, j in zip(*STRtree(gs).query(gs, predicate="intersects")):
        if i < j and gs[i].intersection(gs[j]).area >= 0.25 * min(gs[i].area, gs[j].area):
            s.join(int(i), int(j))
    parts = defaultdict(list)
    for i in range(len(gs)):
        parts[s.top(i)].append(i)
    out: List[dict] = []
    for c in parts.values():
        g = unary_union([gs[i] for i in c])
        x0, y0, x1, y1 = g.bounds
        out.append({"why": sorted({found[i][0] for i in c}), "shape": g, "box": [x0, y0, x1, y1],
                    "size_in": [round((x1 - x0) / ppi), round((y1 - y0) / ppi)]})
    return out


def find(page, ppi: Optional[float], known: Sequence = (), solid: Optional[Sequence] = None, seen: Optional[list] = None) -> List[dict]:
    """[area]: {"why": ["fill" or "outline"], "shape": shapely shape, "box", "size_in"}, in the sheet's points, for every sure shape
    that nothing in `known` (polygons already read or listed) accounts for. `solid`: those of `known` that are concrete (all, when
    not told). `seen` collects every sure shape, before what is known is taken away. Raises TooLong after LOOK_S."""
    if not ppi:
        return []
    from shapely import Polygon, STRtree, box, convex_hull, multipoints
    clock = _Clock(LOOK_S)
    least, most, cap = LEAST_IN * ppi, MEMBER_MAX_IN * ppi, CAP_IN * ppi
    objs = U.read(page)
    clock.check()
    img = U.picture(page, PX)
    clock.check()
    said = [o for o in objs if o.kind == "text"]
    texts, words = [Polygon(o.subs[0][0]) for o in said], [getattr(o, "text", "") or None for o in said]
    high = sorted(h for o in said if (h := min(math.dist(o.subs[0][0][0], o.subs[0][0][1]), math.dist(o.subs[0][0][1], o.subs[0][0][2]))) > 2.0)
    text_pt = max(high[len(high) // 2], TEXT_LEAST_PT) if high else TEXT_PT
    marks = _marks(objs, img)
    dark = [m for m in marks if m.fill or lum(m.obj.stroke) < BACKGROUND_LUM]
    if not marks:
        return []
    targets(dark, img, text_pt)
    symbols(dark, text_pt)
    clock.check()
    ls = _lines(dark, np.array([t.bounds for t in texts]).reshape(-1, 4), text_pt, least)
    clock.check()
    rings: List[Tuple[str, object, float]] = []
    for how, p in _outlines(dark, ls, img, text_pt, ppi, least, most):
        g = Polygon(p)
        if not g.is_valid:
            g = g.buffer(0)
            if g.geom_type != "Polygon":
                g = max(getattr(g, "geoms", [g]), key=lambda q: q.area)
        x0, y0, x1, y1 = g.bounds if not g.is_empty else (0, 0, 0, 0)
        if min(x1 - x0, y1 - y0) >= 0.9 * least and not g.buffer(-0.44 * least).is_empty and g.buffer(-0.5 * cap).is_empty and not _cloud(p, text_pt):
            rings.append((how, g))
    clock.check()
    # an outline drawn twice is looked at once
    rings = list({tuple(round(v) for v in (*g.bounds, g.area / 8)): (how, g) for how, g in reversed(rings)}.values())
    near = [box(*g.bounds) for _h, g in rings] + [box(*m.box) for m in dark if m.fill and m.size >= 0.9 * least]
    if near:
        lettering(dark, STRtree(near), clock)
        rows = defaultdict(list)
        for m in dark:
            if m.why == "text":
                rows[m.row].append(m.p)
        texts += [convex_hull(multipoints(np.vstack(v))) for v in rows.values()]
        words += [None] * len(rows)
    paint = _painted(objs, dark, img, least, text_pt, cap)
    stairs = _flights(ls, dark, ppi)
    known_u = [Polygon(k).buffer(0) for k in known if len(k) >= 3]
    hard = known_u if solid is None else [Polygon(k).buffer(0) for k in solid if len(k) >= 3]
    found, empty = _sure(rings, paint, marks, texts, words, stairs, text_pt, ppi, clock)
    grey = [m for m in dark if not m.fill and max(m.obj.stroke) - min(m.obj.stroke) < 8 and lum(m.obj.stroke) >= GREY_LUM]
    # (what stands in an opening that was read is no concrete to join)
    void = [k for k in known_u if not any(k.equals(h) for h in hard)] if hard else []
    found += _joined_on(empty, hard + [g for _w, g in found if not any(k.intersection(g).area >= 0.5 * g.area for k in void)], grey, ppi)
    if seen is not None:
        seen += [g for _w, g in found]
    return _together(_beside_known(found, known_u, ppi, least), ppi)


def _sure(rings: Sequence[Tuple[str, object]], paint: Sequence, marks: Sequence[Mark], texts: Sequence, words: Sequence, stairs: Sequence,
          text_pt: float, ppi: float, clock: _Clock) -> Tuple[List[Tuple[str, object]], List[Tuple[str, object]]]:
    """(the painted and the filled shapes, the empty ones that could be a member: ["cap" (only round a column), "faces" (only from
    one piece of concrete to the next), "strip" (not round a column) or "any", shape])."""
    from shapely import LineString, STRtree, unary_union
    least, most = LEAST_IN * ppi, MEMBER_MAX_IN * ppi
    free = [m for m in marks if m.why in (None, "dimension", "arrowhead")]
    _stops(free)
    at = STRtree(_strokes(free))
    tt = STRtree(list(texts)) if texts else None
    has = lambda g, share: [i for i in (tt.query(g, predicate="intersects").tolist() if tt is not None else ()) if texts[i].intersection(g).area >= share * texts[i].area]
    # a round outline up to a bubble's size with lettering in it, or with a pointer painted across its rim, is a symbol
    round_ = [g for _h, g in rings if g.area >= 0.94 * g.convex_hull.area and max(_axes(g)[1:]) <= 7 * text_pt and g.area <= 0.9 * g.minimum_rotated_rectangle.area
              and (has(g, 0.6) or any(q.intersects(g.exterior) and q.intersection(g).area < 0.6 * g.area for q in paint))]
    rt = STRtree(round_) if round_ else None

    def pointer(g) -> bool:
        """The painted part of a symbol: no larger than its circle, standing at it, and neither the circle itself nor a ring round it."""
        return rt is not None and any(g.area <= q.area and g.intersection(q).area < 0.6 * q.area and not type(g)(g.exterior).buffer(0.6).contains(q)
                                      and g.intersection(q.buffer(1.5 * text_pt)).area >= 0.8 * g.area for q in (round_[i] for i in rt.query(g, predicate="dwithin", distance=0.6)))
    found, empty, tables = [("fill", g) for g in paint if g.geom_type != "Polygon" or not pointer(g)], [], []
    treads = [f for f, n in stairs if n > 3]                       # (a wall beside a beam as wide is three lines too)
    whole = [g for how, g in rings if how == "closed"]
    wt = STRtree(whole) if whole else None
    for how, g in rings:
        clock.check()
        wide = not g.buffer(-0.5 * most).is_empty
        if wide and how not in ("closed", "strip"):
            continue
        thick, sided = _thick(g, least, CAP_IN * ppi), how in ("faces", "strip")
        on_it = _inside(g, [free[i] for i in at.query(g.buffer(0.4), predicate="contains")], thick)
        noted = [m for m in on_it if m.why is not None]
        # (more "dimensions" than that side by side in one member are the lines of a net)
        ms = on_it if len(noted) > 6 else [m for m in on_it if m.why is None]
        if _crossed(g, ms):
            continue
        if _table(g, ms, thick, len(has(g, 0.6)), ppi):
            tables.append(g)
            continue
        inner = [q for i in wt.query(g, predicate="contains") if (q := whole[i]).area < 0.98 * g.area and not q.buffer(-0.44 * least).is_empty] if how == "closed" else []
        body, fill = _between(g, inner, ms, least)
        if body is None:
            continue                                               # (the outer line of a double frame)
        for f in treads:
            fill = [m for m in fill if not f.contains(LineString(m.p))] if f.intersects(body) else fill
        wide = not body.buffer(-0.5 * most).is_empty
        if wide and any(words[i] and _NEXT_DOOR.search(words[i].upper()) for i in has(g, 0.6)):
            continue
        if _full(body, fill, *((SPREAD_IN * ppi, 0.95) if wide else (2 * SPREAD_IN * ppi, 0.8)), sided):
            found.append(("fill", body))
            continue
        if rt is not None and any(g is q for q in round_) or _stair(g, thick, stairs, ppi) or any(m.why == "dimension" for m in noted) or len(noted) > 2:
            continue                                               # (a symbol, a landing, or something that is measured)
        near = tt.query(g, predicate="intersects").tolist() if tt is not None else []
        if any(texts[i].intersection(g).area >= 0.6 * g.area for i in near):
            continue                                               # (two letters stand side by side like a box)
        on, square = has(g, 0.75), g.area >= 0.97 * g.minimum_rotated_rectangle.area
        named = _member_name([words[i] for i in on])
        if on and not named and unary_union([texts[i] for i in on]).area >= 0.2 * g.area:
            continue                                               # (a frame round a note, a tag)
        six = ms and not square and 5 <= len(_corners(np.array(g.exterior.coords))) <= 8 and g.area >= 0.98 * g.convex_hull.area
        if g.area < 0.8 * g.convex_hull.area and 2 * g.area / g.length < 0.6 * thick:
            continue                                               # (now wide, now narrow: what lies between the slab's edge and the lot line)
        # (with a second outline in it, it may be a bath or a bed)
        bath = sum(q.area for q in inner) >= 0.3 * g.area
        empty.append((how if sided else "cap" if noted or six or bath or on and not named else "any", g))
    return found, [(k, g) for k, g in empty if not any(t.distance(g) < 1.0 for t in tables)]


def _between(g, inner: Sequence, ms: Sequence[Mark], least: float) -> Tuple[Optional[object], Sequence[Mark]]:
    """(what an outline and the outlines in it have between them, the marks there) where the fill stands only there: a core, a
    tube. (None, ()) for the outer line of a double frame. Else the outline itself with all its marks."""
    from shapely import contains, intersects, prepare, unary_union
    if not inner:
        return g, ms
    body = g.difference(unary_union(inner))
    if body.buffer(-0.3 * least).is_empty:
        return None, ()
    if body.geom_type != "Polygon" or not ms:
        return g, ms
    ground, deep, lines = body.buffer(0.4), body.buffer(-0.4), _strokes(ms)
    prepare(ground)
    prepare(deep)
    on = contains(ground, lines)
    there = [m for m, k in zip(ms, on) if k]
    # (a line that runs on through the inner outline fills both)
    if _pieces_of(there) >= 4 and not intersects(deep, lines[~on]).any():
        return body, there
    return g, ms


def _stair(g, thick: float, stairs: Sequence, ppi: float) -> bool:
    """In a stair flight, or its landing: as wide as a flight and at the end of one."""
    return any(f.intersects(g) and (f.intersection(g).area >= 0.6 * g.area or thick >= TREAD_LONG_IN[0] * ppi) for f, _n in stairs)


def _table(g, ms: Sequence[Mark], thick: float, texts: int, ppi: float) -> bool:
    """Ruled both ways along its own sides, wider than a wall, and written in: a table."""
    if texts < 3 or not ms or thick < TREAD_LONG_IN[0] * ppi:
        return False
    e, _a, _b = _axes(g)
    c = [abs(float((m.p[-1] - m.p[0]) @ e)) / m.len if m.straight else 0.5 for m in ms]
    along, across = (sum(m.len for m, v in zip(ms, c) if ok(v)) for ok in (lambda v: v >= 0.99, lambda v: v <= 0.02))
    return min(along, across) > 0 and along + across >= 0.9 * sum(m.len for m in ms)


def _joined_on(empty: Sequence[Tuple[str, object]], hard: Sequence, grey: Sequence[Mark], ppi: float) -> List[Tuple[str, object]]:
    """The empty outlines that are joined to concrete: round it, touching it, of the very size of something else that is, or two faces
    that run from one piece of it to the next. One wider than a beam or a wall only round it. One drawn in the background's grey never."""
    from shapely import Polygon, STRtree, points, unary_union
    if not empty or not len(hard):
        return []
    tree, gs = STRtree(list(hard)), [g for k, g in empty if k != "faces"]
    row = {id(gs[k]) for k in _in_a_row(gs, ppi)} if len(gs) > 1 else set()
    gt = STRtree(_drawn(grey)) if grey else None
    sizes = np.array([_axes(h)[1:] if h.area >= 0.95 * h.minimum_rotated_rectangle.area else (0, 0) for h in hard if not h.is_empty])
    out = []
    for kind, g in empty:
        if id(g) in row:
            continue
        near = [hard[i] for i in tree.query(g, predicate="dwithin", distance=O.CORNER_IN * ppi)]
        size, narrow = np.array(_axes(g)[1:]), g.buffer(-0.5 * EMPTY_MAX_IN * ppi).is_empty
        # (one that lies along a whole side is a wall, with the line that measures it)
        cap = kind != "strip" and any(h.geom_type == "Polygon" and Polygon(h.exterior).area < 0.8 * g.area and h.intersection(g).area >= 0.9 * h.area
                                      and not (_axes(h)[1] >= 0.7 * size[0] and g.exterior.intersection(h.buffer(1.0)).length >= 0.7 * size[0]) for h in near)
        if cap and not narrow:                                     # (walls round a room, a shaft, are no cap's column)
            u = unary_union([h for h in near if h.intersection(g).area >= 0.9 * h.area])
            cap = u.area >= 0.5 * g.area or u.convex_hull.area < 0.7 * g.area
        if kind == "faces":
            got = _from_to(g, near, ppi) if narrow and len(near) > 1 else []
        else:
            got = [g] if cap or kind != "cap" and narrow and (
                near or bool((np.abs(sizes - size) <= 0.04 * size).all(axis=1).any())) else []
        if kind != "faces" and got and not cap and g.exterior.intersection(unary_union(near).buffer(0.6)).length >= 0.75 * g.exterior.length:
            continue                                               # (the inside of a core)
        for q in got:
            if gt is not None:
                on = points(_steps([np.array(q.exterior.coords)], 1.0)[0][:, :2])
                if len(set(gt.query(on, predicate="dwithin", distance=0.6)[0].tolist())) >= 0.5 * len(on):
                    continue
            out.append(("outline", q))
    return out


def _over(h, o, N, c0: float, c1: float) -> float:
    """How far a shape reaches out past two faces."""
    from shapely import get_coordinates
    v = (get_coordinates(h) - o) @ N
    return max(c0 - float(v.min()), float(v.max()) - c1)


def _from_to(g, hard: Sequence, ppi: float) -> List:
    """The parts of the ground between two faces that run from one piece of concrete to the next, each standing across it."""
    from shapely import Polygon, get_coordinates
    e, long_, wide = _axes(g)
    N, o = np.array([-e[1], e[0]]), np.array(g.minimum_rotated_rectangle.exterior.coords)[0]
    c = (get_coordinates(g.exterior) - o) @ N
    c0, c1, ends = c.min(), c.max(), []
    for h in hard:
        q = h.intersection(g.buffer(O.CORNER_IN * ppi))
        if q.is_empty:
            continue
        p = get_coordinates(q) - o
        a, b = float((p @ N).min()) - c0, c1 - float((p @ N).max())
        # it takes up most of the width, or stands inside it: what it only laps over is another line's business
        if wide - a - b >= 0.55 * wide or wide - a - b >= 0.33 * wide and _over(h, o, N, c0, c1) <= 0.15 * wide:
            ends.append((float((p @ e).min()), float((p @ e).max())))
    ends.sort()
    out, stop = [], None
    for a, b in ends:
        if stop is not None and a - stop >= LEAST_IN * ppi:
            out.append(Polygon([o + e * u + N * v for u, v in ((stop, c0), (a, c0), (a, c1), (stop, c1))]))
        stop = b if stop is None else max(stop, b)
    return out


def places(areas: Sequence[dict], pipes: Sequence[dict]) -> List[dict]:
    """[{"pipes": ids, "box", "why"}]: the areas a pipe goes through. A pipe is {"id", "kind": "riser", "x", "y", "r"} or
    {"id", "kind", "points"}: a run's line, an opening's outline."""
    from shapely import LineString, Point, Polygon, STRtree
    if not areas:
        return []
    G = [Point(p["x"], p["y"]).buffer(p["r"]) if p["kind"] == "riser" else LineString(p["points"]) if p["kind"] == "run"
         else Polygon(p["points"]).buffer(0) for p in pipes]
    t = STRtree([a["shape"] for a in areas])
    by = defaultdict(list)
    for i, g in enumerate(G):
        for j in t.query(g, predicate="intersects"):
            by[int(j)].append(pipes[i]["id"])
    return [{"pipes": ids, "box": areas[j]["box"], "why": areas[j]["why"]} for j, ids in sorted(by.items())]


def pieces(shape) -> List[List[List[float]]]:
    """A shape as plain rings: one with a hole in it is cut through the hole."""
    from shapely import box
    out: List[List[List[float]]] = []
    left = [g for g in getattr(shape, "geoms", [shape]) if g.geom_type == "Polygon"]
    while left:
        g = left.pop()
        holes = [h for h in g.interiors if h.length > 2.0]         # (one of a point or less is a stroke's edge)
        if not holes:
            q = g.buffer(0.15, join_style="mitre").simplify(0.15)          # (fewer points, and never less than the shape)
            q = q if q.geom_type == "Polygon" and not q.is_empty else g
            out.append([[round(x, 2), round(y, 2)] for x, y in q.exterior.coords[:-1]])
            continue
        x0, y0, x1, y1 = g.bounds
        c = holes[0].centroid
        halves = [box(x0 - 1, y0 - 1, c.x, y1 + 1), box(c.x, y0 - 1, x1 + 1, y1 + 1)] if x1 - x0 >= y1 - y0 \
            else [box(x0 - 1, y0 - 1, x1 + 1, c.y), box(x0 - 1, c.y, x1 + 1, y1 + 1)]
        for h in halves:
            q = g.intersection(h)
            left += [k for k in getattr(q, "geoms", [q]) if k.geom_type == "Polygon" and k.area > 0.05]
    return out


def areas(page, ppi: Optional[float], known: Sequence = (), solid: Optional[Sequence] = None, seen: Optional[list] = None) -> Optional[List[dict]]:
    """`find`, as plain lists; None when the sheet could not be looked at (no scale, no drawing file behind the page, or more to
    look at than LOOK_S is enough for)."""
    if not ppi or not hasattr(page, "_to_display"):
        return None
    try:
        got = find(page, ppi, known, solid, seen)
    except TooLong:
        return None
    return [{"ink": a["why"][0], "box": [round(v, 2) for v in a["box"]], "size_in": a["size_in"], "polys": pieces(a["shape"])} for a in got]


__all__ = ["areas", "find", "pieces", "places", "TooLong", "LEAST_IN", "LOOK_S"]
