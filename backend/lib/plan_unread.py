"""WHAT A PIPE GOES THROUGH THAT NO READER NAMED, from the drawing's own objects.

A fill is something repeated or toned over an AREA; annotation runs along a line. So the page is not searched for shapes
that are known: every painted object is taken, lettering and symbols are taken away only where their own structure proves
them, and an area is kept when one of these holds:

  tone      the sheet as printed is inked, without a gap, at least 4 inches both ways
  painted   a filled outline, a picture or a shading whose inside shows any ink
  lines     at least three strokes side by side, about evenly spaced
  marks     small like marks standing beside each other in both directions
  outline   a closed ring of the size of a column, a wall or a beam

Limits are inches on the building, or multiples of the sheet's own lettering height. Nothing here knows a project."""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

from lib import plan_unread_objects as U
from lib import plan_unread_outlines as O

#: the smallest thing that counts, both ways, in inches on the building
LEAST_IN = 4.0
#: a closed ring with more room than this inside is a room or a slab, not a member (inches)
MEMBER_MAX_IN = 62.0
#: ... unless it is drawn by itself, in one go: then up to this
CAP_IN = 124.0
#: a line drawing this much lighter than black is the architect's background (0 black, 255 paper)
BACKGROUND_LUM = 190.0
#: paper, in the printed picture
PAPER = 246
#: strokes or marks of one fill stand no further apart than this many heights of the sheet's lettering
PITCH_TEXT = 1.4
#: ... and no more than this apart on the building (inches)
PITCH_IN = 14.0
#: strokes at one spacing exactly, and dots standing alone together, may stand this many heights apart
FAR_TEXT = 4.0
#: a light pen with more strokes than this draws no outlines of members: it is the background
LIGHT_MOST = 4000
#: neighbours in one fill differ in spacing by no more than this factor
EVEN = 3.0
#: pixels to a point
PX = 3
#: lettering is taken to be this high (points) on a sheet with none proven
TEXT_PT = 7.0
#: lettering lower than this cannot be read on a printed sheet: limits taken from the lettering stop here
TEXT_LEAST_PT = 6.0


def lum(c) -> float:
    return 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]


class Mark:
    """One stroke or one filled ring."""
    __slots__ = ("p", "z", "obj", "closed", "curved", "fill", "style", "box", "size", "straight", "len", "why", "row")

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


def lettering(marks: Sequence[Mark], printed: Sequence[float] = ()) -> float:
    """Marks every mark that is proven lettering (`why` = "text"); returns the sheet's lettering height in points
    (the middle one of its rows; `printed`: the heights of its printed text)."""
    n = len(marks)
    if n < 2:
        return TEXT_PT
    B = np.array([m.box for m in marks])
    size = np.array([m.size for m in marks])
    small = size <= 45.0
    reach = size.copy()
    for k in range(1, 5):                                          # the size of what is drawn just before and after
        reach[k:] = np.maximum(reach[k:], np.where(small[:-k], size[:-k], 0))
        reach[:-k] = np.maximum(reach[:-k], np.where(small[k:], size[k:], 0))
    style = [m.style for m in marks]
    near = np.maximum(reach, 1.0)
    sets = _Sets(n)
    for k in range(1, 25):                                         # filled letters are not always written in reading order
        if k >= n:
            break
        gx = np.maximum(np.maximum(B[k:, 0] - B[:-k, 2], B[:-k, 0] - B[k:, 2]), 0)
        gy = np.maximum(np.maximum(B[k:, 1] - B[:-k, 3], B[:-k, 1] - B[k:, 3]), 0)
        ok = small[k:] & small[:-k] & (np.hypot(gx, gy) <= 1.3 * np.minimum(near[k:], near[:-k]))
        for i in np.flatnonzero(ok):
            if style[i] == style[i + k] and (k == 1 or marks[i].fill):
                sets.join(int(i), int(i + k))
    runs = defaultdict(list)
    for i in range(n):
        if small[i]:
            runs[sets.top(i)].append(i)
    rows: List[Tuple[float, List[np.ndarray], List[Mark]]] = []
    shapes: List[np.ndarray] = []
    for run in runs.values():
        if len(run) < 2:
            continue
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
    high = []
    for (h, _p, mine), pattern in zip(rows, _over_and_over([r[:2] for r in rows], shapes)):
        if pattern:
            for m in mine:
                m.why = m.row = None
        else:
            high.append(round(h * 2) / 2)
    every = sorted(high + [h for h in printed if h > 2.0])
    return max(float(every[len(every) // 2]), TEXT_LEAST_PT) if every else TEXT_PT


# ───────────────────────── symbols ─────────────────────────

def _brackets(marks: Sequence[Mark], text_pt: float, least: float) -> None:
    """The halves of a small dashed outline look like brackets, and a sheet full of them like lettering. Pieces that close up into a
    rectangle, taller than the lettering, with a gap in at least two of its sides, are its outline again."""
    from shapely import STRtree, Polygon, box
    side = max(least, 1.2 * text_pt)
    some = []
    for m in marks:
        if m.why == "text" and not m.fill and not m.closed and not m.curved and 2 <= len(m.p) <= 6 and m.size >= 0.6 * side:
            d = np.diff(m.p, axis=0)
            n = np.hypot(*d.T)
            if len(d) == 1 or (n > 0).all() and np.abs((d[:-1] * d[1:]).sum(axis=1)).max() <= 0.02 * (n[:-1] * n[1:]).max():
                some.append(m)
    if len(some) < 2:
        return
    ls = O.lines(some, lambda a, b: False)
    gaps = [np.array(l.p) for l in ls if l.gap > 0.5]
    tree = None
    for p in O.joined([(l.p, l.gap) for l in ls if l.len >= 0.5 * side], 0.8):
        g = Polygon(p)
        if len(p) > 8 or not g.is_valid or g.area < 0.97 * g.minimum_rotated_rectangle.area or g.buffer(-0.49 * side).is_empty:
            continue
        if sum(g.exterior.distance(_mid(q)) <= 0.5 for q in gaps) < 2:
            continue
        tree = tree or STRtree([box(*m.box) for m in some])
        for i in tree.query(g.buffer(0.6), predicate="contains"):
            if g.exterior.buffer(0.6).contains(_drawn([some[i]])[0]):
                some[i].why = some[i].row = None


def _mid(q: np.ndarray):
    from shapely import Point
    return Point((q[0] + q[1]) / 2)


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


def _tree(lines):
    from shapely import STRtree
    return STRtree(lines)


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
    """Arrowheads (a small triangle whose axis is the line it ends) and the dot where an arrowed line crosses a bar."""
    from shapely import Point
    big = [m for m in marks if not m.fill and m.why is None and not m.closed and m.len > 1.5 * text_pt]
    if not big:
        return
    lines = _drawn(big)
    tree = _tree(lines)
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
    # a compass needle: a filled half and its empty twin on the other side of one axis, and the ring round them
    whole = [(m, _corners(m.p)) for m in marks if m.why is None and m.closed and not m.curved and len(m.p) < 9 and m.size > text_pt]
    fills = [t for t in whole if t[0].fill and 3 <= len(t[1]) <= 5]
    whole = [t for t in whole if not t[0].fill]
    for m, c in fills:
        for e, d in whole:
            if e.z == m.z or len(d) != len(c) or abs(e.size - m.size) > 0.4 * m.size:
                continue
            D = np.hypot(c[:, None, 0] - d[None, :, 0], c[:, None, 1] - d[None, :, 1])
            i, j = np.nonzero(D < 0.4)
            if len(i) != 2:
                continue
            v = c[i[1]] - c[i[0]]
            L = float(np.hypot(*v))
            if L < text_pt:
                continue
            v = v / L
            w = d - c[i[0]]
            back = c[i[0]] + 2 * np.outer(w @ v, v) - w            # the twin folded over the axis
            if max(np.hypot(*(c - q).T).min() for q in back) < 0.6:
                m.why = e.why = "compass needle"
                mid = (c[i[0]] + c[i[1]]) / 2
                for q in marks:
                    if q.why is None and q.closed and q.curved and not q.fill and 0.6 * L < q.size < 2.0 * L \
                            and math.dist(mid, ((q.box[0] + q.box[2]) / 2, (q.box[1] + q.box[3]) / 2)) < 0.35 * q.size:
                        q.why = "compass ring"
    rings = [(m, (m.box[0] + m.box[2]) / 2, (m.box[1] + m.box[3]) / 2) for m in marks if m.closed and not m.fill and m.size < 2.4 * text_pt]
    for (x, y), w, run in _discs([m for m in marks if m.why is None], 2.0 * text_pt):
        c = Point(x, y)
        through = [int(j) for j in tree.query(c, predicate="dwithin", distance=0.12 * w + 0.15)]
        if len(through) >= 2 and any(j in arrowed for j in through):
            for m in run:
                m.why = "dot on a bar"
            for m, u, v in rings:
                if m.why is None and m.size < 1.2 * w and math.hypot(x - u, y - v) < 0.1 * w:
                    m.why = "dot on a bar"


# ───────────────────────── areas ─────────────────────────

def _mask_runs(mask: np.ndarray) -> List[Tuple[int, int, int, int]]:
    """The set pixels of a picture as rectangles: rows of runs, equal runs joined down."""
    open_: dict = {}
    out = []
    for y in range(mask.shape[0] + 1):
        runs = set()
        if y < mask.shape[0]:
            e = np.flatnonzero(np.diff(np.concatenate(([0], mask[y].view(np.int8), [0]))))
            runs = {(int(a), int(b)) for a, b in zip(e[::2], e[1::2])}
        for r in [r for r in open_ if r not in runs]:
            out.append((r[0], open_.pop(r), r[1], y))
        for r in runs:
            open_.setdefault(r, y)
    return out


def _mask_shape(mask: np.ndarray, x0: float, y0: float, unit: float):
    """The set pixels of a picture as one shapely shape."""
    from shapely import box
    from shapely.ops import unary_union
    return unary_union([box(x0 + a * unit, y0 + t * unit, x0 + b * unit, y0 + u * unit) for a, t, b, u in _mask_runs(mask)])


def _paint(shape, marks: Sequence[Mark], x0: float, y0: float, unit: float) -> np.ndarray:
    from PIL import Image, ImageDraw
    im = Image.new("1", (shape[1], shape[0]), 0)
    g = ImageDraw.Draw(im)
    for m in marks:
        q = [((x - x0) / unit, (y - y0) / unit) for x, y in m.p]
        if m.fill and len(q) > 2:
            g.polygon(q, fill=1, outline=1)
        else:
            g.line(q, fill=1, width=max(int(round(m.obj.pen / unit)), 1) + 1)
    return np.array(im, dtype=bool)


def _run(a: np.ndarray, n: int, pick) -> np.ndarray:
    """The smallest (`pick` = np.minimum) or largest value among the n x n points right of and below each point."""
    for axis in (0, 1):
        have = 1
        a = a.copy()
        while have < n:
            k = min(have, n - have)
            u, v = (a[:-k], a[k:]) if axis == 0 else (a[:, :-k], a[:, k:])
            pick(u, v.copy(), out=u)
            have += k
    return a


def _tone(img: np.ndarray, least: float, proven: Sequence[Mark], thin: Sequence[Mark], back: Sequence[Mark]) -> List:
    """Places inked without a gap at least `least` points both ways, on the printed sheet."""
    from scipy import ndimage as N
    from shapely import STRtree, box
    if back:                                                       # the background's own light lines are no part of a tone
        lines = _paint(img.shape, back, 0.0, 0.0, 1.0 / PX)
        img = np.where(lines & (img > BACKGROUND_LUM - 5), 255, img).astype(np.uint8)
        del lines
    # gaps of two thirds of a point are part of a tone: every 3 x 3 square with paper only is a gap
    h, w = img.shape
    pad = np.pad(img, 2, mode="edge")
    dark = _run(pad, 3, np.minimum)                                # [i, j]: the darkest of the square whose first corner is i, j
    a = _run(dark, 3, np.maximum)[:h, :w]
    del pad, dark
    r = least * PX / 2.0 - 0.35
    side = max(int(r * math.sqrt(2.0)), 2)
    core = _run(a, side, np.maximum)[:max(h - side + 1, 0), :max(w - side + 1, 0)] < PAPER
    core = np.pad(core, ((side // 2, h - core.shape[0] - side // 2), (side // 2, w - core.shape[1] - side // 2)))
    tile, pad = 256, int(2 * r) + 6
    ys, xs = np.nonzero(core)
    tiles = np.unique(np.column_stack([ys // tile, xs // tile]), axis=0) if len(ys) else np.zeros((0, 2), dtype=int)
    del core
    tree = STRtree([box(*m.box) for m in proven]) if proven else None
    lt = STRtree([box(*m.box) for m in thin]) if thin else None
    pieces = []
    for ty, tx in tiles:
        y0, y1 = max(ty * tile - pad, 0), min((ty + 1) * tile + pad, img.shape[0])
        x0, x1 = max(tx * tile - pad, 0), min((tx + 1) * tile + pad, img.shape[1])
        ink = a[y0:y1, x0:x1] < PAPER
        mid = N.distance_transform_edt(np.pad(ink, 1))[1:-1, 1:-1] > r
        if not mid.any():
            continue
        area = (N.distance_transform_edt(~mid) <= r) & ink
        if tree is not None:
            near = [proven[i] for i in tree.query(box(x0 / PX, y0 / PX, x1 / PX, y1 / PX))]
            if near:
                known = N.binary_closing(_paint(area.shape, near, x0 / PX, y0 / PX, 1.0 / PX), structure=np.ones((3, 3)))
                parts, n = N.label(area, structure=np.ones((3, 3)))
                for i in range(1, n + 1):
                    if known[parts == i].mean() > 0.6:
                        area[parts == i] = False
        if lt is not None and area.any():                          # where a few lines cross is not a tone
            parts, n = N.label(area, structure=np.ones((3, 3)))
            for i, sl in enumerate(N.find_objects(parts), 1):
                b = (x0 + sl[1].start) / PX, (y0 + sl[0].start) / PX, (x0 + sl[1].stop) / PX, (y0 + sl[0].stop) / PX
                few = [thin[j] for j in lt.query(box(*b))]
                few = [m for m in few if (_paint(parts[sl].shape, [m], b[0], b[1], 1.0 / PX) & (parts[sl] == i)).any()] if len(few) <= 12 else few
                word = [proven[j] for j in tree.query(box(*b))] if tree is not None and 0 < len(few) <= 4 else []
                if 0 < len(few) <= 4 and _paint(parts[sl].shape, few + word, b[0], b[1], 1.0 / PX)[parts[sl] == i].mean() > 0.8:
                    area[parts == i] = False
        yy, xx = ty * tile - y0, tx * tile - x0
        area = area[yy:yy + tile, xx:xx + tile]
        if area.any():
            pieces.append(_mask_shape(area, tx * tile / PX, ty * tile / PX, 1.0 / PX))
    from shapely.ops import unary_union
    whole = unary_union(pieces) if pieces else None
    out = [] if whole is None else list(getattr(whole, "geoms", [whole]))
    return out


def _two_ways(g, least: float) -> bool:
    """At least `least` across both ways as a whole, and a shape rather than a bent line (a steel section counts)."""
    r = g.minimum_rotated_rectangle
    if r.geom_type != "Polygon":
        return False
    c = np.array(r.exterior.coords)
    return min(math.dist(c[0], c[1]), math.dist(c[1], c[2])) >= 0.92 * least and g.area >= 0.2 * r.area


def _painted(objs: Sequence[U.Obj], marks: Sequence[Mark], img: np.ndarray, least: float) -> List:
    """Filled outlines, pictures and shadings with some ink showing in them."""
    from shapely import Polygon, box, contains_xy
    out = []

    def shows(g) -> bool:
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
        return len(v) > 0 and float((v < PAPER).mean()) >= 0.03
    by_obj = defaultdict(list)
    for m in marks:
        if m.fill and m.why is None and m.size >= least * 0.9:
            by_obj[m.z].append(m)
    for o in objs:
        if o.kind == "picture":
            g = Polygon(o.subs[0][0]).buffer(0)
            if not g.buffer(-0.45 * least).is_empty and shows(g):
                out.append(g)
        elif o.kind == "path" and by_obj.get(o.z):
            for m in by_obj[o.z]:
                if len(m.p) < 4:
                    continue
                g = Polygon(m.p).buffer(0)
                if g.is_empty or not _two_ways(g, least):
                    continue
                if len(o.subs) <= 60:
                    for p, _c, _u in o.subs:
                        if p is not m.p and len(p) > 3:
                            h = Polygon(p).buffer(0)
                            if h.area < g.area and g.contains(h):
                                g = g.difference(h)
                if shows(g):
                    out.append(g)
    return out


_CELL = 0.5
_BINS = 30


def _side_by_side(marks: Sequence[Mark], width: float, height: float, pitch: float, region: np.ndarray, even: float = EVEN, waves: bool = False) -> None:
    """Paints on `region` what lies between three or more strokes of one pen, side by side and about evenly spaced (no gap more
    than `even` times the next). Beside a wave stands the next one square to where the wave as a whole goes, not to each bend."""
    H, W = region.shape
    groups = defaultdict(list)
    for m in marks:
        if m.why is None and not m.fill and not (m.closed and m.curved):
            groups[m.style].append(m)
    from scipy import ndimage as N
    grid = np.zeros((H, W + 1), dtype=np.uint32)
    own = np.zeros((H, W), dtype=np.uint8)
    reach = 1.25 * pitch
    for _style, ms in sorted(groups.items(), key=lambda kv: str(kv[0])):
        if len(ms) < 2 and not any(len(m.p) > 5 for m in ms) or waves and len(ms) < 3:
            continue
        S, own_len = _steps([m.p for m in ms], 0.4)
        of = np.repeat(np.arange(len(ms)), own_len)
        ok = (S[:, 0] >= 0) & (S[:, 1] >= 0) & (S[:, 0] < width) & (S[:, 1] < height)
        S, of = S[ok], of[ok]
        if len(S) < 6:
            continue
        ix, iy = (S[:, 0] / _CELL).astype(int), (S[:, 1] / _CELL).astype(int)
        b = (S[:, 2] / math.pi * _BINS).astype(int) % _BINS
        grid[:] = 0
        np.bitwise_or.at(grid, (iy, ix), np.uint32(1) << b.astype(np.uint32))
        grid[:, 1:] |= grid[:, :-1].copy()
        one = np.uint32(1)
        want = (one << b.astype(np.uint32)) | (one << ((b + 1) % _BINS).astype(np.uint32)) | (one << ((b - 1) % _BINS).astype(np.uint32))
        nx, ny = -np.sin(S[:, 2]), np.cos(S[:, 2])
        if waves:
            way = np.array([m.p[-1] - m.p[0] for m in ms])
            way = way / np.hypot(*way.T)[:, None]
            nx, ny = -way[of, 1], way[of, 0]
        gaps = np.full((2, 4, len(S)), np.inf)                     # to the next stroke on each side, to the one after it ...
        for side, sg in enumerate((1.0, -1.0)):
            left = np.arange(len(S))
            on = np.zeros(len(S), dtype=bool)
            many = np.zeros(len(S), dtype=int)
            for d in np.arange(1.05, reach + 0.01, 0.45):
                x = ((S[left, 0] + sg * d * nx[left]) / _CELL).astype(int)
                y = ((S[left, 1] + sg * d * ny[left]) / _CELL).astype(int)
                inside = (x >= 0) & (y >= 0) & (x < W) & (y < H)
                hit = np.zeros(len(left), dtype=bool)
                hit[inside] = (grid[y[inside], x[inside]] & want[left[inside]]) != 0
                new = left[hit & ~on[left]]
                gaps[side, many[new], new] = d
                many[new] += 1
                on[left] = hit
                left = left[many[left] < 4]
                if not len(left):
                    break
        # strokes drawn in twos or threes: the nearer side is taken one stroke further until the two sides are alike
        at = np.zeros((2, len(S)), dtype=int)
        every = np.arange(len(S))
        for _again in range(6):
            gap = np.stack([gaps[k, at[k], every] for k in (0, 1)])
            odd = np.isfinite(gap).all(axis=0) & (gap.max(axis=0) > even * gap.min(axis=0) + 0.5) & (at < 3).all(axis=0)
            if not odd.any():
                break
            at[gap[:, odd].argmin(axis=0), np.flatnonzero(odd)] += 1
        both = np.isfinite(gap).all(axis=0)
        both &= np.where(both, np.maximum(gap[0], gap[1]) <= even * np.minimum(gap[0], gap[1]) + 0.5, False)
        if not both.any():
            continue
        # the strokes of a pattern in a narrow strip pass each other only in part: a stroke that counts for a quarter counts whole
        n = np.bincount(of[both], minlength=len(ms))
        whole = (n >= 0.25 * own_len) & np.array([m.straight or waves for m in ms])
        for side in (0, 1):
            mean = np.bincount(of[both], weights=gap[side, both], minlength=len(ms)) / np.maximum(n, 1)
            more = whole[of] & ~both
            gap[side, more] = mean[of[more]]
        far = np.where(both, 1.4, 0.7)                             # how far a stroke stands for its spacing: past the next one, or half way
        both |= whole[of]
        q = np.flatnonzero(both)
        sure = np.maximum(gap[0, q], gap[1, q]) <= pitch           # a pattern goes on where its spacing is a little wider
        if not sure.any():
            continue
        x0, x1 = max(int((S[q, 0].min() - 1.5 * reach) / _CELL), 0), min(int((S[q, 0].max() + 1.5 * reach) / _CELL) + 2, W)
        y0, y1 = max(int((S[q, 1].min() - 1.5 * reach) / _CELL), 0), min(int((S[q, 1].max() + 1.5 * reach) / _CELL) + 2, H)
        part = own[y0:y1, x0:x1]
        part[:] = 0
        for level, k in ((1, q[~sure]), (2, q[sure])):
            for d in np.arange(-1.4 * reach, 1.4 * reach + 0.01, _CELL * 0.9):     # each stroke stands for half its spacing beyond
                u = k[(d <= far[k] * gap[0, k]) & (-d <= far[k] * gap[1, k])]
                x, y = ((S[u, 0] + d * nx[u]) / _CELL).astype(int) - x0, ((S[u, 1] + d * ny[u]) / _CELL).astype(int) - y0
                inside = (x >= 0) & (y >= 0) & (x < x1 - x0) & (y < y1 - y0)
                part[y[inside], x[inside]] = level
        if not sure.all():
            lab, n = N.label(part > 0, structure=np.ones((3, 3)))
            good = np.zeros(n + 1, dtype=bool)
            good[np.unique(lab[part == 2])] = True
            good[0] = False
            region[y0:y1, x0:x1] |= good[lab]
        else:
            region[y0:y1, x0:x1] |= part > 0


def _stacks(C: np.ndarray, B: np.ndarray, pitch: float, least: float, draw) -> None:
    """One row of like marks, each as wide as the row: three or more, evenly spaced, at least `least` across."""
    from scipy.spatial import cKDTree
    W, H = B[:, 2] - B[:, 0], B[:, 3] - B[:, 1]
    big = np.flatnonzero(np.maximum(W, H) >= 0.8 * least)
    if len(big) < 3:
        return
    d, j = cKDTree(C[big]).query(C[big], k=3)
    for a in range(len(big)):
        if not np.isfinite(d[a]).all() or d[a, 2] > pitch or d[a, 2] > 1.4 * d[a, 1]:
            continue
        t = big[j[a]]                                              # the mark and its two neighbours, one on each side
        u, v = C[t[1]] - C[t[0]], C[t[2]] - C[t[0]]
        if u @ v > -0.96 * d[a, 1] * d[a, 2] or max(W[t].max() - W[t].min(), H[t].max() - H[t].min()) > 0.2 * max(W[t].max(), H[t].max()):
            continue
        across = abs(u[1]) * W[t[0]] / d[a, 1] + abs(u[0]) * H[t[0]] / d[a, 1]
        if across >= 0.8 * least and d[a, 1] <= across:
            b = B[t]
            draw.rectangle([v / _CELL for v in (b[:, 0].min(), b[:, 1].min(), b[:, 2].max(), b[:, 3].max())], fill=255)


def _like_marks(marks: Sequence[Mark], pitch: float, least: float, region: np.ndarray) -> None:
    """Paints on `region` what lies among small like marks standing beside each other in both directions."""
    from PIL import Image, ImageDraw
    from scipy.spatial import Delaunay, QhullError
    groups = defaultdict(list)
    for m in marks:
        if m.why is None and m.size <= pitch:
            groups[m.style].append(m)
    im = Image.fromarray(region.astype(np.uint8) * 255)
    g = ImageDraw.Draw(im)
    for _style, ms in groups.items():
        if len(ms) < 4:
            continue
        B = []
        for c in _clumps(ms, 0.05):
            b = np.array([ms[i].box for i in c])
            b = (b[:, 0].min(), b[:, 1].min(), b[:, 2].max(), b[:, 3].max())
            if max(b[2] - b[0], b[3] - b[1]) <= pitch:
                B.append(b)
        if len(B) < 4:
            continue
        B = np.array(B)
        C = np.column_stack([(B[:, 0] + B[:, 2]) / 2, (B[:, 1] + B[:, 3]) / 2])
        _stacks(C, B, pitch, least, g)
        Z = np.maximum(np.maximum(B[:, 2] - B[:, 0], B[:, 3] - B[:, 1]), 0.4)
        try:
            T = Delaunay(C).simplices
        except QhullError:
            continue
        P = C[T]
        E = np.stack([np.hypot(*(P[:, i] - P[:, (i + 1) % 3]).T) for i in range(3)], axis=1)
        z = Z[T]
        ok = (E.max(axis=1) <= 1.15 * pitch) & (z.max(axis=1) <= 2.6 * z.min(axis=1))
        T = T[ok]
        if not len(T):
            continue
        sets = _Sets(len(C))
        for a, b, c in T:
            sets.join(int(a), int(b))
            sets.join(int(a), int(c))
        n = Counter(sets.top(i) for i in np.unique(T))
        inner = np.zeros(len(C), dtype=bool)
        inner[np.unique(T)] = True
        lone = C[~inner]                                           # the thin scatter all over a slab bunches up here and there
        members = defaultdict(list)
        for i in np.unique(T):
            members[sets.top(i)].append(i)
        for top, c in members.items():
            if len(c) < 10 and len(lone):
                lo, hi = C[c].min(axis=0) - 2.5 * pitch, C[c].max(axis=0) + 2.5 * pitch
                if ((lone > lo) & (lone < hi)).all(axis=1).sum() >= len(c):
                    n[top] = 0
        for t in T:
            if n[sets.top(int(t[0]))] >= 4:
                g.polygon([(C[i, 0] / _CELL, C[i, 1] / _CELL) for i in t], fill=255, outline=255)
                for i in t:
                    g.rectangle([v / _CELL for v in B[i]], fill=255)
    region |= np.array(im) > 0


def _wide_lines(marks: Sequence[Mark], width: float, height: float, pitch: float, done: np.ndarray, texts: Sequence, least: float,
                even: float = 1.5) -> List:
    """The same further apart than small lettering is high: five strokes or more at one spacing. Rules with a row of lettering
    between them are a table."""
    from shapely import STRtree
    left = [m for m in marks if m.why is None and m.straight and not m.fill and m.len >= least]
    if left:
        x = np.clip(np.array([[(m.box[0] + m.box[2]) / 2, (m.box[1] + m.box[3]) / 2] for m in left]) / _CELL, 0, None).astype(int)
        inside = done[np.minimum(x[:, 1], done.shape[0] - 1), np.minimum(x[:, 0], done.shape[1] - 1)]
        left = [m for m, i in zip(left, inside) if not i]
    if len(left) < 5:
        return []
    region = np.zeros_like(done)
    _side_by_side(left, width, height, pitch, region, even)
    if not region.any():
        return []
    lt, tt = STRtree(_drawn(left)), STRtree(list(texts)) if len(texts) else None
    out = []
    for g in _opened(region, least):
        n = len(lt.query(g, predicate="intersects"))
        rows = sum(1 for i in tt.query(g, predicate="intersects") if texts[i].intersection(g).area >= 0.5 * texts[i].area) if tt is not None else 0
        if n >= 5 and rows < 0.4 * n:
            out.append(g)
    return out


def _any_pen(marks: Sequence[Mark], pitch: float, texts: Sequence, least: float) -> List:
    """Equal strokes side by side at one spacing, whatever pens they are drawn with: six or more in a row."""
    from shapely import STRtree, convex_hull, multipoints
    left = [m for m in marks if m.why is None and m.straight and not m.fill and m.len >= least]
    if len(left) < 6:
        return []
    A, B = np.array([m.p[0] for m in left]), np.array([m.p[-1] for m in left])
    d, mid = B - A, (A + B) / 2
    n = np.hypot(*d.T)
    turn = np.degrees(np.arctan2(d[:, 1], d[:, 0])) % 180.0
    tree = STRtree(list(texts)) if len(texts) else None
    out, seen = [], set()
    for shift in (0.0, 0.5):                                       # (strokes on the edge of one class stand in the middle of the other)
        by = defaultdict(list)
        for i in range(len(left)):
            by[int(turn[i] / 2.0 + shift) % 90, int(math.log(n[i]) / 0.1 + shift)].append(i)
        for ids in by.values():
            if len(ids) < 6 or len({left[i].style for i in ids}) < 2:
                continue
            e = d[ids[0]] / n[ids[0]]
            u, v = mid[ids] @ e, mid[ids] @ np.array([-e[1], e[0]])
            rest = [ids[k] for k in np.lexsort((u, v))]
            at = {i: (float(a), float(b)) for i, a, b in zip(ids, u, v)}
            while len(rest) >= 6:
                run, over, gap = [rest[0]], [], None
                for i in rest[1:]:
                    step, off = at[i][1] - at[run[-1]][1], abs(at[i][0] - at[run[-1]][0])
                    if off <= 0.1 * n[i] and step > 0.4 and step <= pitch and (gap is None or gap / 1.5 <= step <= 1.5 * gap):
                        run.append(i)
                        gap = step
                    else:
                        over.append(i)
                rest = over
                if len(run) < 6 or len({left[i].style for i in run}) < 2 or tuple(sorted(run)) in seen:
                    continue
                seen.add(tuple(sorted(run)))
                g = convex_hull(multipoints(np.vstack([A[run], B[run]])))
                rows = sum(1 for i in tree.query(g, predicate="intersects") if texts[i].intersection(g).area >= 0.5 * texts[i].area) if tree is not None else 0
                if rows < 0.4 * len(run) and _two_ways(g, least):
                    out.append(g)
    return out


def _scattered(marks: Sequence[Mark], ls: Sequence[O.Line], pitch: float, reach: float, least: float, done: np.ndarray, most: float = 0.0) -> List:
    """Small marks of any pen standing together further apart than like marks do: eight or more, about evenly, and clearly closer
    than the thin scatter of dots that is drawn all over a slab. `most`: a group no further than this from its edge anywhere, with
    next to nothing round it, counts however thin it is."""
    from scipy.spatial import Delaunay, QhullError, cKDTree
    from shapely import polygons, unary_union
    dashes = {id(m) for l in ls if l.gap > 0 and l.len > 2 * reach for m in l.of}
    small = [m for m in marks if m.why is None and m.size <= pitch and id(m) not in dashes]
    if len(small) < 8:
        return []
    C = []
    for c in _clumps(small, 0.05):
        b = np.array([small[i].box for i in c])
        lo, hi = b[:, :2].min(axis=0), b[:, 2:].max(axis=0)
        if (hi - lo).max() <= pitch:
            c = (lo + hi) / 2
            if not done[min(max(int(c[1] / _CELL), 0), done.shape[0] - 1), min(max(int(c[0] / _CELL), 0), done.shape[1] - 1)]:
                C.append((*c, (hi - lo).max()))
    C = np.array(C)
    if len(C) < 8:
        return []
    C = C[np.unique(np.round(C[:, :2] * 2), axis=0, return_index=True)[1]]
    C, big = C[:, :2], C[:, 2]
    tree = cKDTree(C)
    near = tree.query(C, k=min(4, len(C)))[0][:, -1]
    try:
        T = Delaunay(C).simplices
    except QhullError:
        return []
    E = np.stack([np.hypot(*(C[T[:, i]] - C[T[:, (i + 1) % 3]]).T) for i in range(3)], axis=1)
    T = T[E.max(axis=1) <= (np.minimum(1.7 * near[T].max(axis=1), 1.4 * reach) if not most else np.minimum(4.0 * np.median(near[T], axis=1), 1.4 * reach))]
    if not len(T):
        return []
    sets = _Sets(len(C))
    for a, b, c in T:
        sets.join(int(a), int(b))
        sets.join(int(a), int(c))
    group = defaultdict(list)
    for t in T:
        group[sets.top(int(t[0]))].append(t)
    out = []
    for ts in group.values():
        ts = np.array(ts)
        own = np.unique(ts)
        if len(own) < 8:
            continue
        area = unary_union(polygons(C[ts]))
        # as thick on the ground as the marks round about: the scatter itself, bunched up here
        lo, hi = C[own].min(axis=0) - 2 * reach, C[own].max(axis=0) + 2 * reach
        round_ = ((C > lo) & (C < hi)).all(axis=1).sum() - len(own)
        wide = float(np.prod(hi - lo)) - area.area
        if round_ >= 4 and round_ / wide > 0.25 * len(own) / max(area.area, 1e-6):
            continue
        if most:
            if len(own) >= 12 and round_ / max(wide, 1e-6) <= 0.1 * len(own) / max(area.area, 1e-6) and area.buffer(-most).is_empty \
                    and big[own].max() <= 3 * max(big[own].min(), 0.5) and _two_ways(area, least):
                out.append(area.buffer(0.1))
            continue
        # (dots far apart next to their own size, and not at one spacing, are the scatter on a slab as well)
        step = tree.query(C[own], k=2)[0][:, 1]
        even = np.mean(np.abs(step - np.median(step)) <= 0.12 * np.median(step)) >= 0.75
        if area.area / len(own) <= (0.42 * reach * reach if even else min(0.42 * reach * reach, (6 * np.median(big[own])) ** 2)) and _two_ways(area, least):
            out.append(area.buffer(0.1))
    return out


def _opened(region: np.ndarray, least: float, marks: Sequence[Mark] = ()) -> List:
    """The parts of a painted region at least `least` points wide both ways. In a very small area the strokes are shorter than
    the area: there three or more parallel strokes (`marks`) count by the outline round them."""
    from scipy import ndimage as N
    from shapely import STRtree, box, convex_hull, multipoints
    short = [m for m in marks if m.why is None and m.straight and not m.fill and 0.4 * least <= m.len <= 3 * least]
    tree = STRtree(_drawn(short)) if short else None
    out = []
    lab, _n = N.label(region, structure=np.ones((3, 3)))
    r = 0.8 * least / _CELL / 2.0
    for i, sl in enumerate(N.find_objects(lab), 1):
        h, w = sl[0].stop - sl[0].start, sl[1].stop - sl[1].start
        if tree is not None and max(h, w) <= 3 * least / _CELL and min(h, w) >= 0.3 * least / _CELL:
            at = box(sl[1].start * _CELL, sl[0].start * _CELL, sl[1].stop * _CELL, sl[0].stop * _CELL)
            by = defaultdict(list)
            for j in tree.query(at, predicate="intersects"):
                v = short[j].p[-1] - short[j].p[0]
                by[(short[j].style, round(math.atan2(v[1], v[0]) % math.pi * 20 / math.pi) % 20)].append(short[j].p)
            for q in by.values():
                g = convex_hull(multipoints(np.vstack(q)))
                if len(q) >= 3 and g.geom_type == "Polygon" and _two_ways(g, least):
                    out.append(g)
        if min(h, w) < least / _CELL * 0.7:
            continue
        part = np.pad(lab[sl] == i, 5)
        part = N.binary_closing(part, structure=np.ones((3, 3)), iterations=2)
        mid = N.distance_transform_edt(part) > max(r - 0.5, 1.0)
        if mid.any():
            keep = (N.distance_transform_edt(~mid) <= max(r, 1.0) + 1.0) & part
            out.append(_mask_shape(keep, (sl[1].start - 5) * _CELL, (sl[0].start - 5) * _CELL, _CELL))
    return out


# ───────────────────────── outlines ─────────────────────────

def _joined_dashes(ms: Sequence[Mark], text_pt: float) -> List[Tuple[np.ndarray, float, List[int]]]:
    """Dashes drawn one by one, put together as the line they make: [(2 x 2 ends, widest gap, the pieces)]."""
    st = [m for m in ms if m.straight and m.len <= 3.0 * text_pt]
    if len(st) < 2:
        return []
    from scipy.spatial import cKDTree
    A = np.array([m.p[0] for m in st])
    B = np.array([m.p[-1] for m in st])
    L = np.maximum(np.hypot(*(B - A).T), 1e-6)
    D = (B - A) / L[:, None]
    ends = np.vstack([A, B])
    out_dir = np.vstack([-D, D])
    n = len(st)
    k = cKDTree(ends)
    sets = _Sets(n)
    pairs = k.query_pairs(1.2 * text_pt, output_type="ndarray")
    if not len(pairs):
        return []
    i, j = pairs[:, 0], pairs[:, 1]
    v = ends[j] - ends[i]
    g = np.hypot(*v.T)
    v = v / np.maximum(g, 1e-6)[:, None]
    good = (i % n != j % n) & (g > 0.05) & ((v * out_dir[i]).sum(axis=1) > 0.985) & ((v * out_dir[j]).sum(axis=1) < -0.985) \
        & (g <= 2.5 * np.maximum(L[i % n], L[j % n]))
    wide = defaultdict(float)
    joins = list(zip((i[good] % n).tolist(), (j[good] % n).tolist(), g[good].tolist()))
    for a, b, _w in joins:
        sets.join(a, b)
    for a, _b, w in joins:
        wide[sets.top(a)] = max(wide[sets.top(a)], w)
    lines = defaultdict(list)
    for a in range(n):
        lines[sets.top(a)].append(a)
    out = []
    for top, c in lines.items():
        if len(c) < 2:
            continue
        q = np.vstack([A[c], B[c]])
        d = D[max(c, key=lambda a: L[a])]
        t = q @ d
        out.append((np.array([q[t.argmin()], q[t.argmax()]]), wide[top], [id(st[a]) for a in c]))
    return out


def _rings(marks: Sequence[Mark], text_boxes: np.ndarray, text_pt: float, least: float, most: float) -> List[np.ndarray]:
    """Closed outlines: drawn in one go, or put together from strokes that end where the next begins, or closed but for the
    gap a label stands in."""
    out = [m.p for m in marks if m.closed and m.why is None and len(m.p) > 3 and not m.fill]
    groups = defaultdict(list)
    for m in marks:
        if m.why is None and not m.closed and not m.fill:
            groups[m.style].append(m)
    for _style, ms in groups.items():
        dashes = _joined_dashes(ms, text_pt)
        used_up = {i for _p, _g, ids in dashes for i in ids}
        lines = [(m.p, 1.2) for m in ms if m.len >= 0.8 * least and id(m) not in used_up]
        lines += [(p, max(1.2, 1.5 * g)) for p, g, _i in dashes]
        if not lines:
            continue
        ends = np.array([q for p, _t in lines for q in (p[0], p[-1])])
        tol = np.repeat([t for _p, t in lines], 2)
        from scipy.spatial import cKDTree
        k = cKDTree(ends)
        mate: Dict[int, int] = {}
        far, near = k.query(ends, k=min(4, len(ends)))
        for e in range(len(ends)):                                 # each end goes on with the end nearest to it
            for d, g in zip(far[e], near[e]):
                if g // 2 != e // 2:
                    if d <= max(tol[e], tol[g]):
                        mate[e] = int(g)
                    break
        used = set()
        for a in range(len(lines)):
            if a in used:
                continue
            chain, seen, closed = [(a, False)], {a}, False
            for back in (False, True):                             # walk on from the end, then from the start
                while not closed:
                    i, rev = chain[0] if back else chain[-1]
                    e = 2 * i + ((0 if rev else 1) if not back else (1 if rev else 0))
                    f = mate.get(e)
                    if f is None or mate.get(f) != e:
                        break
                    j = f // 2
                    if j in seen:
                        closed = len(chain) > 1 and j == (chain[-1] if back else chain[0])[0]
                        break
                    seen.add(j)
                    step = (j, f % 2 == 1) if not back else (j, f % 2 == 0)
                    chain.insert(0, step) if back else chain.append(step)
                if closed:
                    break
            used |= seen
            p = np.vstack([lines[i][0][::-1] if rev else lines[i][0] for i, rev in chain])
            if closed and len(p) > 2:
                out.append(np.vstack([p, p[:1]]))
            elif len(p) > 2 and len(text_boxes):
                g = math.dist(p[0], p[-1])
                run = float(np.hypot(*np.diff(p, axis=0).T).sum())
                if g <= 0.5 * run and g <= 8 * text_pt:
                    c = (p[0] + p[-1]) / 2
                    in_gap = (np.abs((text_boxes[:, 0] + text_boxes[:, 2]) / 2 - c[0]) <= 0.5 * g + 0.5 * text_pt) \
                        & (np.abs((text_boxes[:, 1] + text_boxes[:, 3]) / 2 - c[1]) <= 0.5 * g + 0.5 * text_pt)
                    if in_gap.any():
                        out.append(np.vstack([p, p[:1]]))
    return out


def _lines(marks: Sequence[Mark], img: np.ndarray, text_boxes: np.ndarray, text_pt: float) -> List[O.Line]:
    """The sheet's straight lines, without those that carry a dimension: these are marked as what they are."""

    def stands(a, b) -> bool:
        """Lettering stands in the gap between two ends."""
        g = math.dist(a, b)
        if g > 8 * text_pt or not len(text_boxes):
            return False
        x, y = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        return bool(((text_boxes[:, 0] - 1.5 <= x) & (x <= text_boxes[:, 2] + 1.5) & (text_boxes[:, 1] - 1.5 <= y) & (y <= text_boxes[:, 3] + 1.5)).any())
    open_ = [m for m in marks if m.why is None and not m.fill and not m.closed]
    ls = O.lines(open_, stands)
    tips = [np.array([(m.box[0] + m.box[2]) / 2, (m.box[1] + m.box[3]) / 2]) for m in marks if m.why == "arrowhead"]
    dims = O.measured(ls, open_, tips, text_pt)
    for i in dims:
        for m in ls[i].of:
            if m.straight:
                m.why = "dimension"
    short = [m for m in open_ if m.why is None and m.straight and m.len <= 1.5 * text_pt]
    if len(short) >= 5:                                            # ticks along a line, further apart than they are long
        mid, way = np.array([(m.p[0] + m.p[-1]) / 2 for m in short]), np.array([(m.p[-1] - m.p[0]) / max(m.len, 1e-6) for m in short])
        size = np.array([m.len for m in short])
        for l in ls:
            if l.len < 6 * text_pt:
                continue
            e = (l.p[1] - l.p[0]) / l.len
            v = mid - l.p[0]
            u = v @ e
            on = np.flatnonzero((np.abs(v[:, 0] * e[1] - v[:, 1] * e[0]) <= 0.1 * size + 0.1) & (np.abs(way @ e) <= 0.2) & (u > -0.5) & (u < l.len + 0.5))
            if len(on) >= 5 and np.diff(np.sort(u[on])).min() >= 1.3 * size[on].max():
                for i in on:
                    short[i].why = "tick"
    if dims:                                                       # the ticks on it belong to it
        a, b = np.array([ls[i].p[0] for i in dims]), np.array([ls[i].p[1] for i in dims])
        L = np.hypot(*(b - a).T)
        e = (b - a) / L[:, None]
        for m in open_:
            if m.why is None and m.straight and m.len <= 1.8 * text_pt:
                v = (m.p[0] + m.p[-1]) / 2 - a
                u = (v * e).sum(axis=1)
                if ((np.abs(v[:, 0] * e[:, 1] - v[:, 1] * e[:, 0]) <= 0.45) & (u > -0.5) & (u < L + 0.5)).any():
                    m.why = "dimension"
    return [l for i, l in enumerate(ls) if i not in dims]


def _ink(img: np.ndarray) -> np.ndarray:
    """Where the sheet is printed on, one pixel wider all round."""
    from scipy import ndimage as N
    return N.binary_dilation(img < PAPER, structure=np.ones((3, 3))).astype(np.uint8)


def _outlines(live: Sequence[Mark], ls: Sequence[O.Line], img: np.ndarray, text_pt: float, ppi: float, least: float, most: float) -> List[np.ndarray]:
    """Outlines put together from lines, dashes and faces (lib.plan_unread_outlines)."""
    open_ = [m for m in live if not m.fill and not m.closed]
    base = min(max(O.CORNER_IN * ppi, 0.8), 2.0)
    round_, dots = O.dotted(live)
    ls = [*ls, *dots]
    bent = [(m.p, 0.0) for m in open_ if not m.straight and (m.curved or len(m.p) > 40)]
    out = round_ + O.joined([(l.p, l.gap) for l in ls if l.len >= 0.25 * least] + bent, base)
    ink = _ink(img)
    out += O.strips(ls, ppi, text_pt, ink, PX, least, most)
    # lines of far-off dashes with dots between are mostly grid and lot lines: two of them are one member only where they stand
    # close to each other
    far = [l for l in O.lines(open_, lambda a, b: False, text_pt, live) if l.jump > max(O.DASH_GAP_PT, l.gap) or l.gap > O.DASH_GAP_PT]
    out += O.strips(far, ppi, text_pt, ink, PX, least, most, True)
    out += O.loops(open_, text_pt)
    return out


#: what is written on a member: its mark, its size, its bars, or a word for what it is
_MARK = re.compile(r"[A-Z]{1,4}[-. ]?\d{1,2}[A-Z]?")
_SIZE = re.compile(r"\d+[\"'\u201d]?[ ]?[X\u00d7][ ]?\d+[\"'\u201d]?.*|\(?\d*\)?-?#\d+.*")
_WORD = re.compile(r"\b(CONC|CONCRETE|WALLS?|COLS?|COLUMNS?|PIERS?|BEAMS?|GIRDERS?|CAPS?|PILES?|FOOTINGS?|FTGS?|FDN|FOUNDATION|LINTEL|HEADER|JOISTS?|SHEAR|DIA|CMU|BRICK|STEEL|CORE)\b|\u00d8|\u2300")
#: a note is longer than what is written on a member
_LABEL_WORDS = 8


def _names(words: Sequence[Optional[str]]) -> Optional[str]:
    """What an outline's own lettering says it is: "member" where it reads like what is written on one, "name" for a letter or a
    number alone, "note" for anything else, None where the lettering is drawn and cannot be read here."""
    if not words or any(w is None for w in words):
        return None
    t = " ".join(words).upper()
    part = t.split()
    if not any(c.isalnum() for c in t):
        return None
    if len(part) <= _LABEL_WORDS and (_WORD.search(t) or any(_MARK.fullmatch(p) or _SIZE.fullmatch(p) for p in [*part, *(w.upper() for w in words)])):
        return "member"
    return "name" if re.fullmatch(r"[A-Z]{1,2}([.']?\d*)?|\d{1,3}([.']?\d+|[A-Z])?|[A-Z]\.?\d*", t.replace(" ", "")) else "note"


def _held(g, lines: Sequence) -> bool:
    """Does the bubble hang on a line (one straight line leaves its rim, away from its middle), or does a line cut it in two?"""
    o = np.array([g.centroid.x, g.centroid.y])
    size = max(g.bounds[2] - g.bounds[0], g.bounds[3] - g.bounds[1])
    from shapely import Point
    ways = []
    for l in lines:
        a, b = np.asarray(l.p[0]), np.asarray(l.p[-1])
        n = math.dist(a, b)
        if n < 0.8 * size:
            continue
        e = (b - a) / n
        off = abs((o - a) @ np.array([-e[1], e[0]]))
        on = [g.exterior.distance(Point(q)) <= max(0.06 * size, 0.6) for q in (a, b)]
        if all(on) and off <= 0.3 * size:
            return True
        if off <= 0.15 * size and (on[0] or on[1]):
            out = a if on[1] else b
            if math.dist(out, o) >= size:
                ways.append((out - o) / math.dist(out, o))
    return bool(ways) and not any(p @ q < -0.9 for p in ways for q in ways)


def _tag(g, rows: Sequence, inside_marks: Sequence[Mark], text_pt: float, says: Optional[str] = None, lines: Sequence = ()) -> bool:
    """Is this outline drawn round a piece of lettering? Its lettering stands wholly inside, in the middle, and fits it. What
    may be a member with its own name in it is no tag: a plain rectangle with one or two rows of lettering that cannot be read,
    and any outline whose lettering reads like a member's, unless it hangs on a line as a bubble does."""
    from shapely import box
    from shapely.ops import unary_union
    if says == "member":
        return g.area < 0.97 * g.minimum_rotated_rectangle.area and _held(g, lines)
    if len(inside_marks) > 24 or len(_clumps(inside_marks, 0.12)) > 8 if inside_marks else False:      # more stands in it than lettering
        return False
    if rows:
        t = unary_union([*rows, *(box(*m.box) for m in inside_marks if m.size <= 1.6 * text_pt)])
    else:                                                          # one or two letters alone are not provable: small marks in the middle
        c = _clumps(inside_marks, 0.12) if inside_marks else []
        k = len(_corners(np.array(g.exterior.coords)))
        if 3 <= k <= 8 and any(m.closed and len(_corners(m.p)) == k for m in inside_marks):       # (the same shape again is no letter)
            return False
        if not c or len(c) > 4 or sum(_bends([inside_marks[i] for i in g]) > 0 for g in c) < 0.5 * len(c):
            return False
        t = unary_union([box(*m.box) for m in inside_marks])
        b = t.bounds
        if not 0.5 * text_pt <= max(b[2] - b[0], b[3] - b[1]) <= 2.2 * text_pt or (b[2] - b[0]) * (b[3] - b[1]) > 0.75 * g.area:
            return False
    x0, y0, x1, y1 = g.bounds
    if t.centroid.distance(g.centroid) > 0.2 * max(x1 - x0, y1 - y0):
        return False
    if g.area < 0.97 * g.convex_hull.area:
        return False
    if g.area > 0.97 * g.minimum_rotated_rectangle.area:
        return len(rows) >= 3 or _note_box(g, rows, says) and sum(box(*m.box).distance(t.convex_hull) > 0.1 * text_pt for m in inside_marks) <= 2
    c = _corners(np.array(g.exterior.coords))
    if len(c) == 4:                                                # of the four-sided shapes only the diamond is a tag
        e = np.hypot(*(np.roll(c, -1, axis=0) - c).T)
        if e.max() > 1.06 * e.min():
            return False
    own = np.array(t.minimum_rotated_rectangle.exterior.coords) if t.area > 0 else np.zeros((3, 2))
    a, b = sorted((math.dist(own[0], own[1]), math.dist(own[1], own[2])))
    if says == "name" and max(x1 - x0, y1 - y0) <= 3.6 * max(text_pt, b):      # (a letter alone is narrow)
        return True
    return g.exterior.distance(t) <= 0.75 * max(text_pt, min(b, 1.4 * a))


def _one_in_another(g, rings: Sequence) -> bool:
    """Is this one of three or more like outlines standing one in the other round one middle, each set in from the next by one
    distance or in one proportion? That is a fill, not a frame."""
    c, size = g.centroid, math.sqrt(g.area)
    a = sorted([g, *(r for r in rings if r.centroid.distance(c) <= 0.2 * max(size, math.sqrt(r.area))
                     and (r.within(g) or g.within(r)))], key=lambda r: r.area)
    at, n, most = a[0], 1, 1
    for r in a[1:]:
        if r.area <= 1.15 * at.area:                               # (the same one drawn twice)
            continue
        p, q = np.array(at.bounds), np.array(r.bounds)
        by = np.abs(q - p)
        (w, h), (W, H) = p[2:] - p[:2], q[2:] - q[:2]
        like = by.max() - by.min() <= 0.35 * by.mean() + 0.3 or abs(w * H - h * W) <= 0.1 * h * W
        n = n + 1 if like else 1
        most, at = max(most, n), r
    return most >= 3


def _runs_out(g, near: Sequence) -> bool:
    """Do the marks in this outline run up to it on every side? A fill is cut off by its outline, lettering keeps off its frame."""
    size = math.sqrt(g.area)
    from shapely import Point, linestrings
    c, sides, n = g.centroid, set(), 0
    w, h = max(g.bounds[2] - g.bounds[0], 1e-3), max(g.bounds[3] - g.bounds[1], 1e-3)
    for m in near:
        if m.size > 0.6 * size or len(m.p) < 2 or m.obj.fill is not None:      # (the solid pointers of a section mark stand on it)
            continue
        s = linestrings(m.p)
        if s.distance(g.exterior) <= 0.3 and s.intersection(g).length >= 0.3 * m.len:
            on = [q for q in m.p if g.exterior.distance(Point(q)) <= 0.3]
            if m.straight and len(on) == len(m.p):                 # (a line from side to side divides a table)
                continue
            n += 1
            for q in on:
                sides.add(int((math.degrees(math.atan2((q[1] - c.y) / h, (q[0] - c.x) / w)) + 45) % 360 // 90))
    return n >= 4 and len(sides) >= 3


def _note_box(g, rows: Sequence, says: Optional[str] = None) -> bool:
    """A frame drawn close round a note. A name of up to six or seven letters that cannot be read is left alone: it may be a
    member's."""
    if not rows:
        return False
    from shapely.ops import unary_union
    long_, high = 0.0, []
    for r in rows:
        c = np.array(r.minimum_rotated_rectangle.exterior.coords)
        if len(c) < 5:
            return False
        a, b = sorted((math.dist(c[0], c[1]), math.dist(c[1], c[2])))
        long_ += b
        high.append(a)
    h = max(high)
    c = np.array(g.minimum_rotated_rectangle.exterior.coords)
    t = unary_union(list(rows))
    if long_ < 6.0 * h and says != "note":
        return False
    from shapely import LineString
    return all(LineString(c[i:i + 2]).distance(t) <= (2.0 if says == "note" else 1.1) * h for i in range(4))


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


def _symbol_ring(g, p: np.ndarray, near: Sequence[Mark], lines: Sequence, text_pt: float, every: Sequence[Mark] = ()) -> bool:
    """A small ring that belongs to a line: a triangle standing on a longer line, or a circle with a stroke from its middle
    to just outside it."""
    size = max(g.bounds[2] - g.bounds[0], g.bounds[3] - g.bounds[1])
    c = _corners(p)
    from shapely import Point, linestrings
    if 2.2 * text_pt < size <= 4.5 * text_pt and g.area > 0.75 * size * size and len(p) > 8:      # a ring with an arrow right through it
        o, r = np.array([g.centroid.x, g.centroid.y]), size / 2
        for m in [*near, *lines]:
            q = (m.p[0], m.p[-1])
            if not getattr(m, "closed", False) and getattr(m, "straight", True) and Point(o).distance(s := linestrings(np.array(q))) <= 0.15 * r and s.intersection(g).length >= 1.6 * r \
                    and any(a.why == "arrowhead" and Point(o).distance(linestrings(a.p)) <= 1.4 * r and min(math.dist(e, v) for e in q for v in a.p) <= 0.3 * r for a in every):
                return True
    if size > (3.2 if len(c) == 3 else 2.2) * text_pt:
        return False
    if len(c) == 3:
        return any(m.len > 1.5 * size and any(Point(q).distance(linestrings(m.p)) <= 0.4 for q in c) for m in [*near, *lines] if not getattr(m, "closed", False))
    if g.area > 0.75 * size * size and len(p) > 8:
        o, r = np.array([g.centroid.x, g.centroid.y]), size / 2
        for m in near:
            if m.straight:
                d = sorted((math.dist(m.p[0], o), math.dist(m.p[-1], o)))
                if d[0] <= 0.2 * r and 1.1 * r < d[1] <= 2.5 * r:
                    return True
                if 0.85 * r <= d[0] <= 1.2 * r and 1.8 * r <= d[1] <= 6 * r and abs(d[1] - d[0] - m.len) <= 0.1 * r:
                    # ... or the ring is the tail of an arrow that points away from it
                    end = m.p[0] if math.dist(m.p[0], o) > r * 1.5 else m.p[-1]
                    head = [q for q in near if q is not m and q.size <= 1.3 * size and any(math.dist(end, v) <= 0.15 * r + 0.6 for v in q.p)]
                    if head or any(q.why == "arrowhead" and Point(end).distance(linestrings(q.p)) <= 0.5 * size for q in every):
                        return True
    return False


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


def _caps(drawn: Sequence, members: Sequence, most: float) -> List:
    """Outlines wider than a member that are drawn by themselves, in one go, up to CAP_IN clear: a pile cap, a footing, a very wide
    girder. One that runs along members on half its length is the room or the bay between them."""
    from shapely import STRtree, unary_union
    out = []
    cap = [g for g in drawn if g.buffer(-0.5 * most * CAP_IN / MEMBER_MAX_IN).is_empty]
    if not cap:
        return out
    tree = STRtree(list(members)) if members else None
    for g in cap:
        near = [m.boundary for i in tree.query(g, predicate="dwithin", distance=1.0) if (m := members[i]).area < 0.9 * g.area] if tree is not None else []
        if not near or g.exterior.intersection(unary_union(near).buffer(1.0)).length < 0.5 * g.exterior.length:
            out.append(g)
    return out


def _empty(marks: Sequence[Mark], ls: Sequence[O.Line], texts: Sequence, text_boxes: np.ndarray, img: np.ndarray, text_pt: float,
           ppi: float, least: float, words: Sequence[Optional[str]] = (), wide: Optional[list] = None, maybe: Optional[list] = None) -> List:
    """The empty outlines of structural size. One made round its lettering is a tag, and what stands in it or points from it is
    marked as part of it. `wide` collects the outlines too wide for a member; `maybe` what is drawn as a
    member may be and as a floor area, a bay or two unrelated lines may be too."""
    from shapely import Point, Polygon, STRtree, box, convex_hull, polygons
    most = MEMBER_MAX_IN * ppi
    live = [m for m in marks if m.why is None]
    if not live:
        return []
    mt, at = STRtree([box(*m.box) for m in live]), STRtree(_drawn(live))
    tt = STRtree(list(texts)) if len(texts) else None
    rings_ = [q for m in marks if m.closed and m.obj.fill is None and m.why in (None, "text") and len(m.p) >= 4 and m.size >= 0.5 * least
              and (q := Polygon(m.p)).is_valid and q.area > 0]
    small = [m for m in marks if m.why in (None, "text") and not (m.fill and m.size > text_pt)]
    st = STRtree(_drawn(small)) if small else None
    lt = STRtree([box(*np.min(l.p, axis=0), *np.max(l.p, axis=0)) for l in ls]) if ls else None
    out, tags, rooms, named = [], [], [], []
    tips = [m for m in marks if m.why == "arrowhead"]
    rings = _rings(marks, text_boxes, text_pt, least, most) + _outlines(live, ls, img, text_pt, ppi, least, most)
    for p in rings:
        g = Polygon(p)
        if not g.is_valid:
            g = g.buffer(0)
            if g.geom_type != "Polygon":
                g = max(getattr(g, "geoms", [g]), key=lambda q: q.area)
        # (walls in one outline fill little of the box round them: there the outline's own width counts)
        if g.is_empty or not _two_ways(g, least) and g.buffer(-0.44 * least).is_empty:
            continue
        if _cloud(p, text_pt):
            for i in at.query(g.exterior.buffer(0.3), predicate="contains"):
                live[i].why = "cloud"
            continue
        if not g.buffer(-0.5 * most).is_empty:
            rooms.append((p, g))
            continue
        round_ = [i for i in tt.query(g.buffer(0.3), predicate="intersects")] if tt is not None else []
        round_ = [i for i in sorted(round_) if texts[i].intersection(g).area >= (0.75 if len(p) > 12 else 0.97) * texts[i].area]      # (a word may touch its bubble)
        it = [t if t.intersection(g).area >= 0.97 * t.area else t.intersection(g) for t in (texts[i] for i in round_)]
        said = [words[i] if i < len(words) else None for i in round_]
        im = [live[i] for i in at.query(g, predicate="contains") if live[i].p is not p]
        end = _steps([p[-2:]], 0.5)[0] if math.dist(p[-2], p[-1]) > 1.5 * text_pt else None      # (closed by us over a label's gap: no tag)
        # (a frame round lettering is drawn whole; a dashed outline is something hidden, whatever is written in it)
        if (end is None or _shows(img, end).mean() > 0.5) and _shows(img, _steps([p], 0.4)[0]).mean() > 0.96 \
                and not (st is not None and _runs_out(g, [m for i in st.query(g, predicate="intersects") if (m := small[i]).p is not p])) \
                and not _one_in_another(g, rings_):
            says = _names(said)
            frame = _tag(g, it, im, text_pt, says, [ls[i] for i in lt.query(g.buffer(1.0))] if lt is not None else [])
            # (drawn as a tag is, or hanging on a line as a bubble does, with a member's name in it: it may be the member)
            if frame or says == "member" and _tag(g, it, im, text_pt):
                between = frame and re.fullmatch(r"[A-Z]{1,2}[.]\d+", "".join(said).upper().replace(" ", "")) if says == "member" else None
                (named if says == "member" and not between else tags).append(g)      # (A.5 is the grid line between A and B)
                for i in mt.query(g.buffer(0.3), predicate="contains"):
                    live[i].why = "tag"
                continue
        size = max(g.bounds[2] - g.bounds[0], g.bounds[3] - g.bounds[1])
        if _symbol_ring(g, p, [live[i] for i in mt.query(g.buffer(0.5 + (2 * size if size <= 2.2 * text_pt else 0.0))) if live[i].p is not p],
                        [ls[i] for i in lt.query(g.buffer(0.5))] if lt is not None else [], text_pt, tips) \
                and not _one_in_another(g, rings_):
            continue
        out.append(g)
    whole = {id(m.p): m for m in live if m.closed and not m.fill}
    # the sides of an outline round a room are faces of its walls, and so are those of the outline of the room itself
    own = {id(p) for p, _g in rooms}
    rt = STRtree([r.buffer(0.1) for _p, r in rooms]) if rooms else None
    for p in rings if rooms else []:
        m = whole.get(id(p))
        if m is None or len(p) <= 3 or id(p) in own:
            continue
        q = Polygon(p)
        if q.is_valid and any(8 * q.area >= rooms[i][1].area and m.size < float(np.ptp(rooms[i][0], axis=0).max()) + 1.0 for i in rt.query(q, predicate="within")):
            own.add(id(p))
    faces = [*ls, *(l for i in own if (m := whole.get(i)) is not None and not m.curved and len(m.p) <= 40 for l in O.sides(m.p, m))]
    drawn = [g for p, g in rooms if id(p) in whole]
    rooms = [g for _p, g in rooms]
    if wide is not None:
        wide += rooms
    out += O.nested(rooms, rooms + out, least, most)
    # two faces with nothing between them are a wall whatever it is made of, and a floor line beside another as well
    band = [g for p in O.bands(faces, ppi, text_pt, _ink(img), PX, least, most) if (g := Polygon(p)).is_valid and _two_ways(g, 0.9 * least)]
    bows = [g for p in O.bows([m for m in live if m.why is None], least, most) if (g := Polygon(p)).is_valid and _two_ways(g, least)]
    maybe = out if maybe is None else maybe
    maybe += _caps(drawn, out + band, most) + band + bows + named
    for t in tags:                                                 # the solid pointer on a tag: a triangle standing on it
        c, r = t.centroid, math.sqrt(t.area / math.pi)
        for i in mt.query(t.buffer(0.5), predicate="intersects"):
            m = live[i]
            if m.why is None and m.fill and len(m.p) > 3 and m.size <= 3.2 * r and Point((m.box[0] + m.box[2]) / 2, (m.box[1] + m.box[3]) / 2).distance(c) <= 1.6 * r \
                    and (h := convex_hull(polygons(m.p)).simplify(0.04 * m.size)).geom_type == "Polygon" and len(_corners(np.array(h.exterior.coords))) == 3:
                m.why = "tag"
    return [g for g in out if not any(t.contains(g.centroid) and g.area < 1.05 * t.area for t in tags)]


def _patterns(marks: Sequence[Mark], ls: Sequence[O.Line], texts: Sequence, width: float, height: float, pitch: float, wide: float,
              least: float, text_pt: float, ppi: float) -> List[Tuple[str, object]]:
    """What is drawn over and over: strokes side by side, like marks beside each other."""
    H, W = int(height / _CELL) + 2, int(width / _CELL) + 2
    found: List[Tuple[str, object]] = []
    region = np.zeros((H, W), dtype=bool)
    _side_by_side(marks, W * _CELL, height, pitch, region)
    found += [("lines", g) for g in _opened(region, least, marks)]
    found += [("lines", g) for g in _wide_lines(marks, W * _CELL, height, wide, region, texts, least)]
    if FAR_TEXT * text_pt > wide:                                  # further apart still: only at one spacing exactly
        found += [("far", g) for g in _wide_lines(marks, W * _CELL, height, FAR_TEXT * text_pt, region, texts, least, 1.1)]
    found += [("lines", g) for g in _any_pen(marks, wide, texts, least)]
    region[:] = False
    _side_by_side([m for m in marks if not m.closed and not m.fill and not m.straight and len(m.p) >= 6 and math.dist(m.p[0], m.p[-1]) >= max(least, 0.3 * m.len)],
                  W * _CELL, height, wide, region, 1.5, True)
    found += [("lines", g) for g in _opened(region, least, marks)]
    region[:] = False
    _like_marks(marks, pitch, least, region)
    found += [("marks", g) for g in _opened(region, least)]
    found += [("marks", g) for g in _scattered(marks, ls, pitch, wide, least, region)]
    if FAR_TEXT * text_pt > wide:
        found += [("far", g) for g in _scattered(marks, ls, pitch, FAR_TEXT * text_pt, least, np.zeros_like(region), 0.5 * CAP_IN * ppi)]
    return found


def _light(back: Sequence[Mark], img: np.ndarray, texts: Sequence, words: Sequence, text_pt: float, ppi: float, least: float, height: float,
           pitch: float, wide: float) -> Tuple[List[Tuple[str, object]], List]:
    """What is drawn in light pens: (areas, areas that may be the background's own). Where the light pens do little else than fill
    or outline things of a member's size, they draw members; where they draw rooms and doors as well, that is the architect's
    background, and a light fill cannot be told from the architect's own."""
    from shapely import contains_xy, prepare, unary_union
    found: List[Tuple[str, object]] = []
    by = defaultdict(list)
    for m in back:
        by[m.obj.stroke].append(m)
    if back:
        lettering(back)
    held, every, room = 0.0, 0.0, False
    for ms in by.values():
        ms = [m for m in ms if m.why is None]
        if not ms:
            continue
        ls = _lines(ms, img, np.zeros((0, 4)), text_pt)
        got = _patterns(ms, ls, texts, img.shape[1] / PX, height, pitch, wide, least, text_pt, ppi)
        if len(ms) <= LIGHT_MOST:
            rooms: list = []
            loose: list = []                                       # (two light lines side by side are the walls of the background)
            own = _empty(ms, ls, texts, np.zeros((0, 4)), img, text_pt, ppi, least, words, rooms, loose)
            got += [("outline", g) for g in own] if not rooms else []      # (a pen that draws rooms draws the building)
            room = room or bool(rooms)
        S, _n = _steps([m.p for m in ms], 1.0)
        every += len(S)
        if not got:
            continue
        u = unary_union([g for _w, g in got]).buffer(1.0)
        prepare(u)
        share = float(contains_xy(u, S[:, 0], S[:, 1]).mean())
        held += share * len(S)
        found += [(w, g) for w, g in got if w != "outline" or share >= 0.6]
    if found and (room or len(back) > LIGHT_MOST or held < 0.6 * every):
        return [], [g for _w, g in found]
    return found, []


def _beside_known(found: Sequence[Tuple[str, object]], known_u: Sequence, ppi: float, least: float) -> List[Tuple[str, object]]:
    """What of each shape is not read already."""
    from shapely import STRtree, unary_union
    if not known_u:
        return list(found)
    kt = STRtree(known_u)
    left = []
    for why, g in found:
        near = [known_u[i] for i in kt.query(g)]
        if near:
            # (round a wall that was read, what its outline leaves over is its rim: less than half as thick as the outline)
            thin = 0.4 * least
            if why in ("outline", "maybe") and g.geom_type == "Polygon" and len(g.exterior.coords) <= 60 and not g.buffer(-0.5 * thin).is_empty:
                lo, hi = thin, MEMBER_MAX_IN * ppi
                s = g.simplify(0.1 * least)
                while hi - lo > 0.1 * lo:
                    lo, hi = ((lo + hi) / 2, hi) if not s.buffer(-(lo + hi) / 4).is_empty else (lo, (lo + hi) / 2)
                thin = max(thin, 0.24 * lo)
            g = g.difference(unary_union(near).buffer(0.12 * least + 1.0))
            # what is left must be a thing itself: the teeth and slivers along the edge of what was read are not
            wide_ = g.buffer(-thin)
            if wide_.is_empty:
                continue
            g = g.intersection(wide_.buffer(thin + 1.0))
        left.append((why, g))
    return left


def _together(found: Sequence[Tuple[str, object]], ppi: float, least: float) -> List[dict]:
    """The shapes as places."""
    from shapely import STRtree, unary_union
    # what covers the same ground is one place, and so are pieces of a fill that touch; but two fills lying along each other
    # are two: a stair beside a wall
    out: List[dict] = []
    if found:
        gs = [g for _w, g in found]
        s = _Sets(len(gs))
        a, b = STRtree(gs).query(gs, predicate="dwithin", distance=0.5)
        near = [(int(i), int(j)) for i, j in zip(a, b) if i < j]
        for i, j in near:
            if gs[i].intersection(gs[j]).area >= 0.25 * min(gs[i].area, gs[j].area):
                s.join(i, j)
        parts = defaultdict(list)
        for i in range(len(gs)):
            parts[s.top(i)].append(i)
        whole = {k: (unary_union([gs[i] for i in c]), any(found[i][0] != "outline" for i in c)) for k, c in parts.items()}
        for i, j in {(min(p), max(p)) for x, y in near if len(set(p := (s.top(x), s.top(y)))) == 2}:
            (g, fill), (o, fill_) = whole[i], whole[j]
            along = g.buffer(0.6).intersection(o.boundary).length
            side = along > 0.3 * min(g.length, o.length) / 2 and along > 2 * least
            # outlines with a side in common are one drawing (the treads of a stair); where one ends on another or crosses it
            # they are two members, and so are an outline and the filled thing beside it
            if side if fill and fill_ else fill or fill_ or not side:
                continue
            s.join(i, j)
        parts = defaultdict(list)
        for i in range(len(gs)):
            parts[s.top(i)].append(i)
        for c in parts.values():
            g = unary_union([gs[i] for i in c])
            x0, y0, x1, y1 = g.bounds
            out.append({"why": sorted({found[i][0] for i in c}), "shape": g, "box": [x0, y0, x1, y1],
                        "size_in": [round((x1 - x0) / ppi), round((y1 - y0) / ppi)]})
    return out


def find(page, ppi: Optional[float], known: Sequence = (), edge: Optional[float] = None, debug: Optional[dict] = None) -> List[dict]:
    """[area]: {"why": what holds, "shape": shapely shape, "box", "size_in"} for everything on the page, in the sheet's points,
    that nothing in `known` (polygons already read or listed) accounts for."""
    if not ppi:
        return []
    from shapely import Polygon, STRtree, convex_hull, multipoints, points
    least = LEAST_IN * ppi
    objs = U.read(page)
    img = U.picture(page, PX)
    if edge is not None:
        img = img[:, :max(int(edge * PX), 1)]
        objs = [o for o in objs if o.box[0] < edge]
    marks: List[Mark] = []
    texts = [Polygon(o.subs[0][0]) for o in objs if o.kind == "text"]
    words = [getattr(o, "text", "") or None for o in objs if o.kind == "text"]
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
            if o.fill and (lum(o.fill) < PAPER or min(o.fill) < 235):
                if not (o.stroke and len(p) < 4):
                    marks.append(Mark(p, o, closed, curved, True))
            if o.stroke:
                marks.append(Mark(p, o, closed, curved, False))
    printed = [min(math.dist(o.subs[0][0][0], o.subs[0][0][1]), math.dist(o.subs[0][0][1], o.subs[0][0][2])) for o in objs if o.kind == "text"]
    # what is printed over by white, or cut off by a clip, is not there
    if len(marks):
        # (but a line runs on under the white that is laid behind a word)
        white = [(o.z, q, min(math.dist(a, b) for a, b in zip(o.subs[0][0][:3], o.subs[0][0][1:4]))) for o in objs
                 if o.kind == "path" and o.fill and min(o.fill) >= 250 and len(o.subs) == 1 and 4 <= len(o.subs[0][0]) <= 6
                 and (q := Polygon(o.subs[0][0])).is_valid and q.area > 0]
        if white:
            size = lettering(marks, printed)
            for m in marks:
                m.why = m.row = None                               # (read again below, without what is not there)
            white = [(z, q) for z, q, side in white if side <= 2.5 * size]
        under = STRtree([q.buffer(0.6, join_style=2) for _z, q in white]) if white else None
        S, n = _steps([m.p for m in marks], 1.0)
        cut = np.concatenate([[0], np.cumsum(n)]).tolist()
        seen = _shows(img, S)
        shares = (np.add.reduceat(seen.astype(float), cut[:-1]) / n).tolist()
        left = []
        for m, share, a, b in zip(marks, shares, cut[:-1], cut[1:]):
            if (m.fill and m.size >= 0.9 * least) or m.obj.kind == "glyphs" or share >= 0.9 or m.obj.dash and share >= 0.2:
                left.append(m)
            elif m.straight and not m.fill and share > 0:          # only the part that is printed
                q = S[a:b, :2]
                if under is not None and m.len >= 2 * size:
                    gone = np.flatnonzero(~seen[a:b])
                    pt, of = under.query(points(q[gone]), predicate="within")
                    if len(set(pt[[white[j][0] > m.obj.z for j in of]].tolist())) == len(gone):
                        left.append(m)
                        continue
                i = np.flatnonzero(seen[a:b])
                for part in np.split(i, np.flatnonzero(np.diff(i) > 3) + 1):
                    if len(part) > 1 or len(q) < 3:
                        left.append(Mark(np.array([q[part[0]], q[part[-1]]]) if len(part) > 1 else m.p, m.obj, False, False, False))
            elif share >= 0.34:
                left.append(m)
        marks = left
    back = [m for m in marks if not m.fill and lum(m.obj.stroke) >= BACKGROUND_LUM and min(m.obj.stroke) < PAPER]      # (white on white is nothing)
    marks = [m for m in marks if m.fill or lum(m.obj.stroke) < BACKGROUND_LUM]
    text_pt = lettering(marks, printed)
    _brackets(marks, text_pt, least)
    targets(marks, img, text_pt)
    symbols(marks, text_pt)
    pitch = PITCH_TEXT * max(text_pt, 6.5)
    wide = max(pitch, min(PITCH_IN * ppi, 2.6 * text_pt))          # long strokes hold together further apart than small marks
    rows = defaultdict(list)
    for m in marks:
        if m.why == "text":
            rows[m.row].append(m.p)
    texts += [convex_hull(multipoints(np.vstack(v))) for v in rows.values()]
    text_boxes = np.array([t.bounds for t in texts]).reshape(-1, 4)
    ls = _lines(marks, img, text_boxes, text_pt)
    maybe: list = []
    empty = _empty(marks, ls, texts, text_boxes, img, text_pt, ppi, least, words, None, maybe)
    found: List[Tuple[str, object]] = []
    found += [("tone", g) for g in _tone(img, least, [m for m in marks if m.why], [m for m in marks if not m.fill and m.why is None and m.obj.pen < 0.9 * least], back)]
    found += [("painted", g) for g in _painted(objs, marks, img, least)]
    found += _patterns(marks, ls, texts, img.shape[1] / PX, page.height, pitch, wide, least, text_pt, ppi)
    found += [("outline", g) for g in empty]
    light, pale = _light(back, img, texts, words, text_pt, ppi, least, page.height, pitch, wide)
    found += light
    maybe += pale + [g for w, g in found if w == "far"]
    found = [(w, g) for w, g in found if w != "far"]
    if debug is not None:
        debug.update(marks=marks, text_pt=text_pt, found=found + [("maybe", g) for g in maybe], pitch=pitch, lines=ls)
    known_u = [Polygon(k).buffer(0) if not hasattr(k, "geom_type") else k for k in known if hasattr(k, "geom_type") or len(k) >= 3]
    sure = _together(_beside_known(found, known_u, ppi, least), ppi, least)
    rest = _beside_known([("maybe", g.simplify(0.05 * least)) for g in maybe], known_u, ppi, least)
    if sure and rest:                                              # (what is listed for certain is not listed again)
        there = [g for a in sure for g in getattr(a["shape"], "geoms", [a["shape"]])]
        tree = STRtree(there)
        rest = [(w, g) for w, g in rest if sum(there[i].intersection(g).area for i in tree.query(g, predicate="intersects")) < 0.5 * g.area]
    return sure + _together(rest, ppi, least)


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


def areas(page, ppi: Optional[float], known: Sequence = (), edge: Optional[float] = None,
          seen: Optional[list] = None) -> Optional[List[dict]]:
    """`find`, as plain lists; None when the sheet could not be looked at (no scale, or no drawing file behind the page).
    `seen` collects every shape found, before what is known is taken away."""
    if not ppi or not hasattr(page, "_to_display"):
        return None
    debug: dict = {}
    got = find(page, ppi, known, edge, debug)
    if seen is not None:
        seen += [g for _w, g in debug.get("found") or []]
    kind = lambda why: "maybe" if why == ["maybe"] else "fill" if {"tone", "painted"} & set(why) else "outline" if why == ["outline"] else "lines"
    return [{"ink": kind(a["why"]), "box": [round(v, 2) for v in a["box"]], "size_in": a["size_in"],
             "polys": pieces(a["shape"])} for a in got]


__all__ = ["areas", "find", "pieces", "places", "LEAST_IN"]
