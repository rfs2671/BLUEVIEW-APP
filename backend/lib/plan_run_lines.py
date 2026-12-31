"""THE SPRINKLER PIPES AND DUCTS THAT RUN SIDEWAYS, read off one sprinkler or mechanical plan for the 3D view, and for nothing else.

No clash, no take-off and no sleeve reads these lines: a plan prints no height for them.

What is on the paper, and what makes a line a pipe or a duct. A guess is worse than a gap: a line that lacks its proof is left out and counted (`unread`).

  SPRINKLER  one pen draws the pipes of a sheet. It is the pen whose lines run to the round heads, and it is the heaviest pen that does. A connected line
             of that pen counts when a head, a riser the sheet names or a printed pipe size (1 1/4") stands on it.
  DUCT, ONE LINE   a connected line that ends at a crossed outline (a register, a duct going up or down) and has a duct's size (5Ø, 8X6) lettered along it.
             Each end of it that leads neither to an outline nor along a size is cut off again.
  DUCT, TWO LINES  two lines of one pen side by side. They count when the size lettered between them is the width they are drawn at, or when they lead on, at one
             width, to a piece that is so proven or from one crossed outline to another.

Never a duct or pipe: the background another trade drew (pale, or on a referenced layer), lettering, a line that ends in an arrow or a slash (leader, dimension),
an outline of equipment.

A size is given to the stretch it is lettered along, between two joints, and to no other. Pure geometry on one page (`drawings`, `directed_word_boxes`)."""
from __future__ import annotations

import logging
import math
import re
from collections import Counter, defaultdict
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from lib import plan_duct_marks as D
from lib import plan_sleeve_titles as TI
from lib import plan_stroke_text as T
from lib.plan_run_clock import tick

log = logging.getLogger(__name__)

Pt = Tuple[float, float]
Box = Tuple[float, float, float, float]

#: a pipe drawn as a filled strip is this wide (points), and this many times longer than wide
STRIP_PT, STRIP_LONG = (1.2, 6.0), 2.5
#: ends that meet, besides half the width of the two lines
MEET_PT = 0.7
#: a break in a pipe where a valve or a letter stands in it; and where another pipe passes through the break
BREAK_PT, CROSS_BREAK_PT = 18.0, 30.0
#: half of the S that breaks a line off is no longer than this, and the line stops this near its middle
CURL_PT, TO_CURL_PT = 8.0, 3.5
#: a line that comes this near to another one joins it, when it is asked how far the pipes of a plan go
JOIN_PT = 2.0
#: a head's ring, and how far from it a pipe may stop
HEAD_PT, HEAD_GAP_PT = (2.2, 9.0), 5.0
#: a kind of symbol is a head's when it stands on the pipes this many times, and this share of its kind does
HEAD_LEAST, HEAD_SHARE = 3, 0.6
#: and no more than this share of its kind stands right beside another round thing
CROWDED = 0.3
#: the pipes' pen is this much heavier than any other that runs to the heads
HEAVIER = 1.25
#: lettering along a line: its near side is at most this many letter heights off the line
ALONG_H = 1.6
SPRINKLER_SIZES_IN = (0.5, 12.0)
DUCT_SIZES_IN = (3.0, 120.0)


# ── small geometry ─────────────────────────────────────────────────────────

def _unit(a: Pt, b: Pt) -> Pt:
    m = math.dist(a, b) or 1e-9
    return (b[0] - a[0]) / m, (b[1] - a[1]) / m


def _foot(p: Pt, a: Pt, b: Pt) -> Tuple[float, float]:
    """(how far along the line, how far off it) a point stands."""
    u = _unit(a, b)
    return (p[0] - a[0]) * u[0] + (p[1] - a[1]) * u[1], (p[0] - a[0]) * u[1] - (p[1] - a[1]) * u[0]


def _at(a: Pt, b: Pt, t: float) -> Pt:
    u = _unit(a, b)
    return a[0] + u[0] * t, a[1] + u[1] * t


class _Grid:
    """Straight lines by the cells they pass."""

    def __init__(self, segs: Sequence[Tuple[Pt, Pt]], cell: float = 16.0):
        self.s, self.c, self.g = segs, cell, defaultdict(list)
        for i, (a, b) in enumerate(segs):
            tick()
            n = max(1, int(math.dist(a, b) / (cell / 2)) + 1)
            seen = set()
            for k in range(n + 1):
                q = (int((a[0] + (b[0] - a[0]) * k / n) // cell), int((a[1] + (b[1] - a[1]) * k / n) // cell))
                if q not in seen:
                    seen.add(q)
                    self.g[q].append(i)

    def near(self, p: Pt, r: float) -> List[int]:
        """The lines that pass within r of a point."""
        tick()
        out = set()
        for x in range(int((p[0] - r) // self.c), int((p[0] + r) // self.c) + 1):
            for y in range(int((p[1] - r) // self.c), int((p[1] + r) // self.c) + 1):
                out.update(self.g.get((x, y), ()))
        got = []
        for i in out:
            a, b = self.s[i]
            t, o = _foot(p, a, b)
            L = math.dist(a, b)
            if math.hypot(max(0.0, -t, t - L), o) <= r:
                got.append(i)
        return sorted(got)


# ── the ink ────────────────────────────────────────────────────────────────

def strips(d: dict) -> List[Tuple[Pt, Pt, float]]:
    """[(from, to, width)] of a filled shape that is a line drawn with its width, straight or with corners; [] for any other shape."""
    count: Dict[Tuple[Pt, Pt], int] = defaultdict(int)
    r = lambda p: (round(p[0], 2), round(p[1], 2))         # noqa: E731
    for it in d["items"]:
        if it[0] != "l":
            return []
        a, b = r(it[1]), r(it[2])
        if a != b:
            count[(min(a, b), max(a, b))] += 1
    # a filled shape may come cut into triangles: a side two of them share is inside it
    edges = [e for e, n in count.items() if n % 2]
    if not 4 <= len(edges) <= 24:
        return []
    joined: List[Tuple[Pt, Pt]] = []                    # an edge drawn in two goes on as one
    for a, b in edges:
        k = next((k for k, (c, e) in enumerate(joined) if {a, b} & {c, e} and abs(_foot(a, c, e)[1]) < 0.05 and abs(_foot(b, c, e)[1]) < 0.05
                  and math.dist(a, b) + math.dist(c, e) <= max(math.dist(p, q) for p in (a, b) for q in (c, e)) + 0.02), None)
        if k is None:
            joined.append((a, b))
        else:
            joined[k] = max(((p, q) for p in (a, b) for q in joined[k]), key=lambda e: math.dist(*e))
    out, used = [], set()
    order = sorted(range(len(joined)), key=lambda i: -math.dist(*joined[i]))
    for i in order:
        if i in used:
            continue
        a, b = joined[i]
        L = math.dist(a, b)
        if L < STRIP_LONG * STRIP_PT[0]:
            continue
        best = None
        for j in order:
            if j == i or j in used:
                continue
            c, e = joined[j]
            (t0, o0), (t1, o1) = _foot(c, a, b), _foot(e, a, b)
            if abs(o0 - o1) > 0.3 or not STRIP_PT[0] <= abs(o0 + o1) / 2 <= STRIP_PT[1]:
                continue
            lo, hi = max(0.0, min(t0, t1)), min(L, max(t0, t1))
            if hi - lo >= 0.8 * min(L, abs(t1 - t0)) and (best is None or hi - lo > best[0]):
                best = (hi - lo, j, (min(t0, t1)) / 2, (L + max(t0, t1)) / 2, (o0 + o1) / 2)
        if best and best[3] - best[2] >= STRIP_LONG * abs(best[4]):
            _n, j, t0, t1, o = best
            u = _unit(a, b)
            off = (u[1] * o / 2, -u[0] * o / 2)
            p, q = _at(a, b, t0), _at(a, b, t1)
            out.append(((p[0] + off[0], p[1] + off[1]), (q[0] + off[0], q[1] + off[1]), abs(o)))
            used |= {i, j}
    long_ = sum(math.dist(*e) for k, e in enumerate(joined) if k in used)
    # what is left over may only be the caps: a shape with more to its outline is no line
    return out if out and long_ >= 0.75 * sum(math.dist(*e) for e in joined) else []


class Ink:
    """What the sheet's own trade drew: its lines by pen, and its outlines (lib.plan_duct_marks._Page)."""

    def __init__(self, page: Any, pg: Any = None):
        self.pg = pg or D._Page(page)
        self.words = page.directed_word_boxes
        self.read: Dict[Tuple, str] = {}                     # what each heap of strokes was read as, by its shape
        self.pens: Dict[Tuple, List[Tuple[Pt, Pt, float]]] = defaultdict(list)
        self.dots: List[Tuple[float, float, float]] = []
        self.bent: List[List[Pt]] = []                       # small open curves
        for d in page.drawings:
            if not d.get("items") or not D._own(d):
                continue
            colour, layer = tuple(d.get("colour") or ()), d.get("layer") or ""
            if d.get("filled"):
                for a, b, w in strips(d):
                    self.pens[("strip", layer, colour, None)].append((a, b, w))
                continue
            if D._arrow(d) or D._ring(d):
                continue
            w = float(d.get("width") or 0.0)
            if all(it[0] == "c" for it in d["items"]):
                pts = [tuple(p) for it in d["items"] for p in it[1:]]
                if 1.5 <= math.dist(pts[0], pts[-1]) <= CURL_PT:
                    self.bent.append(pts)
            for it in d["items"]:
                if it[0] == "l" and math.dist(it[1], it[2]) > 0.05:
                    self.pens[("line", layer, colour, round(w, 2))].append((tuple(it[1]), tuple(it[2]), w))


    def curls(self) -> List[Pt]:
        """The middles of the small S curves of the sheet: the mark that a line is broken off there."""
        whole = [(q, ((q[0][0] + q[-1][0]) / 2, (q[0][1] + q[-1][1]) / 2)) for q in self.bent]
        by = defaultdict(list)
        for i, q in enumerate(self.bent):
            for e in (0, -1):
                by[(round(q[e][0] / 2), round(q[e][1] / 2))].append((i, e))
        for i, q in enumerate(self.bent):                    # or in two halves, end to end
            for e in (0, -1):
                c = (round(q[e][0] / 2), round(q[e][1] / 2))
                for j, g in ((j, g) for dx in (-1, 0, 1) for dy in (-1, 0, 1) for j, g in by.get((c[0] + dx, c[1] + dy), ()) if j > i):
                    if math.dist(self.bent[j][g], q[e]) <= 0.4:
                        whole.append(((q if e == -1 else q[::-1]) + (self.bent[j] if g == 0 else self.bent[j][::-1]), q[e]))
        out = []
        for q, m in whole:
            L = math.dist(q[0], q[-1])
            off = [_foot(p, q[0], q[-1])[1] for p in q]
            if 3.0 <= L <= 2 * CURL_PT and max(off) >= 0.08 * L and min(off) <= -0.08 * L:
                out.append(m)
        return out


# ── lettering ──────────────────────────────────────────────────────────────

def _heaps(polys: Sequence[Sequence[Pt]], most: float = 7.0) -> List[List[int]]:
    """Strokes that stand together as one word does: apart by less than two thirds of the taller of the two."""
    bx = [T.box([p]) for p in polys]
    tall = [min(most, max(2.6, 0.68 * max(b[2] - b[0], b[3] - b[1]))) for b in bx]
    gap = most
    parent = list(range(len(polys)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    cell = defaultdict(list)
    for i, b in enumerate(bx):
        for x in range(int((b[0] - gap) // 10), int((b[2] + gap) // 10) + 1):
            for y in range(int((b[1] - gap) // 10), int((b[3] + gap) // 10) + 1):
                cell[(x, y)].append(i)
    for ids in cell.values():
        tick()
        for n, i in enumerate(ids):
            for j in ids[n + 1:]:
                gap = max(tall[i], tall[j])
                if bx[i][0] - gap <= bx[j][2] and bx[j][0] - gap <= bx[i][2] and bx[i][1] - gap <= bx[j][3] and bx[j][1] - gap <= bx[i][3]:
                    a, b = find(i), find(j)
                    if a != b:
                        parent[a] = b
    out = defaultdict(list)
    for i in range(len(polys)):
        out[find(i)].append(i)
    return list(out.values())


_PIPE_SIZE = re.compile(r"(\d{1,2}(?:[ \-]\d/\d{1,2})?|\d/\d{1,2}) ?\"")
_ROUND_SIZE = re.compile(r"(\d{1,3}) ?\"? ?Ø|Ø ?(\d{1,3}) ?\"?")
_RECT_SIZE = re.compile(r"(\d{1,3}) ?\"? ?X ?(\d{1,3}) ?\"?")


def size_of(text: str, duct: bool) -> Optional[Dict[str, Any]]:
    """{"text", "in": (inches..)} when a piece of lettering is a size and nothing else."""
    s = D.norm(text)
    if duct:
        m = _RECT_SIZE.fullmatch(s)
        if m:
            v = (float(m.group(1)), float(m.group(2)))
            return {"text": f"{m.group(1)}x{m.group(2)}", "in": v} if all(DUCT_SIZES_IN[0] <= q <= DUCT_SIZES_IN[1] for q in v) else None
        m = _ROUND_SIZE.fullmatch(s)
        if m:
            v = float(m.group(1) or m.group(2))
            return {"text": f"{m.group(1) or m.group(2)}\"Ø", "in": (v,)} if DUCT_SIZES_IN[0] <= v <= DUCT_SIZES_IN[1] else None
        return None
    s = re.sub(r"(?<=\") ?(DRY|WET|FDC)$", "", s)
    m = _PIPE_SIZE.fullmatch(re.sub(r"(?<=\d)(?=\d/\d)", " ", s) if re.fullmatch(r"\d{2}/\d ?\"", s) else s)
    if not m:
        return None
    v = D._inches(m.group(1))
    return {"text": m.group(1).replace("-", " ") + '"', "in": (v,)} if SPRINKLER_SIZES_IN[0] <= v <= SPRINKLER_SIZES_IN[1] else None


def _labels(ink: Ink, near: _Grid, duct: bool) -> List[Dict[str, Any]]:
    """The sizes lettered near the lines of a grid: [{"text", "in", "box", "way"}]."""
    out = []
    for q in D._word_lines(_Words(ink.words)):
        size = size_of(q["text"], duct)
        if size:
            out.append(dict(size, box=D._back(q["box"], q["way"]), way="v" if q["way"] != "ltr" else "h"))
    for polys in ink.pg.letters.values():
        some = [p for p in polys if near.near(T.box([p])[:2], 18.0)]
        bx = [T.box([p]) for p in polys]
        for ids in _heaps(some):
            if not 2 <= len(ids) <= 18:
                continue
            heap = [some[i] for i in ids]
            b = T.box(heap)
            w, h = b[2] - b[0], b[3] - b[1]
            if max(w, h) > 60 or max(w, h) < 3:
                continue
            tries = [(heap, None)]
            if len(heap) <= 9:                               # a small arc may lead from the size to the line
                tries += [([p for p in heap if p is not q], q) for q in heap if len(q) > 3 and min(_off_lines(near, q[0]), _off_lines(near, q[-1])) <= 1.2]
            for ps0, arc in tries:
                b = T.box(ps0)
                w, h = b[2] - b[0], b[3] - b[1]
                size = None
                for way in ("ltr", "btt") if w >= h else ("btt", "ltr"):
                    ps = ps0 if way == "ltr" else [[(-y, x) for x, y in p] for p in ps0]
                    key = (way, tuple(tuple((round(x - b[0], 1), round(y - b[1], 1)) for x, y in p) for p in ps0))     # drawn alike, read alike
                    if key not in ink.read:                  # one line of lettering: a heap of two lines reads as no size
                        ink.read[key] = T.read_line(T.joined(ps)).strip()
                    size = size_of(ink.read[key], duct)
                    if size:
                        break
                if size:
                    # more lettering on the same line, before it or after it: a dimension or a note, of which this is a part
                    t = h if way == "ltr" else w
                    r = (b[0] - 1.6 * t, b[1] + 0.2 * t, b[2] + 1.6 * t, b[3] - 0.2 * t) if way == "ltr" else (b[0] + 0.2 * t, b[1] - 1.6 * t, b[2] - 0.2 * t, b[3] + 1.6 * t)
                    k = 0 if way == "ltr" else 1
                    if any(q[0] < r[2] and q[2] > r[0] and q[1] < r[3] and q[3] > r[1] and (q[k + 2] <= b[k] + 0.1 * t or q[k] >= b[k + 2] - 0.1 * t)
                           and 0.5 * t <= max(q[2] - q[0], q[3] - q[1]) <= 1.3 * t and near.near(((q[0] + q[2]) / 2, (q[1] + q[3]) / 2), 0.3 * t) == [] for q in bx if arc is None or q != T.box([arc])):
                        break
                    q = dict(size, box=b, way="h" if way == "ltr" else "v")
                    if arc:                                  # the arc says which line
                        q["to"] = min((arc[0], arc[-1]), key=lambda p: _off_lines(near, p))
                    out.append(q)
                    break
    return out


def _off_lines(near: _Grid, p: Pt) -> float:
    """How far a point stands off the nearest line (9 when none is near)."""
    best = 9.0
    for i in near.near(p, 4.0):
        a, b = near.s[i]
        t, o = _foot(p, a, b)
        best = min(best, math.hypot(max(0.0, -t, t - math.dist(a, b)), o))
    return best


class _Words:
    def __init__(self, boxes):
        self.directed_word_boxes = boxes


# ── lines that hang together ───────────────────────────────────────────────

def merged(segs: Sequence[Tuple[Pt, Pt, float]], gap: float = 0.6) -> List[Tuple[Pt, Pt, float]]:
    """Lines drawn over each other or in pieces, each as one."""
    rows: Dict[int, List[Tuple[float, float, float, float]]] = defaultdict(list)
    for a, b, w in segs:
        L = math.dist(a, b)
        if L < 0.05:
            continue
        ang = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 180.0
        rows[round(ang * 2) % 360].append((a, b, w, ang))
    out = []
    for _k, items in sorted(rows.items()):
        a0, b0 = items[0][0], items[0][1]
        u = _unit(a0, b0)
        lanes = []
        for a, b, w, _g in items:
            ts = sorted((a[0] * u[0] + a[1] * u[1], b[0] * u[0] + b[1] * u[1]))
            off = ((a[0] + b[0]) / 2) * u[1] - ((a[1] + b[1]) / 2) * u[0]
            lanes.append((off, ts[0], ts[1], w, a, b))
        lanes.sort(key=lambda v: v[0])
        lane, n = [], 0
        for k, v in enumerate(lanes):
            n += k > 0 and v[0] - lanes[k - 1][0] > 0.2
            lane.append((n,) + v)
        cur = None
        for n, off, t0, t1, w, a, b in sorted(lane, key=lambda v: (v[0], v[2])):
            if cur and n == cur["n"] and t0 <= cur["t1"] + gap:
                if t1 > cur["t1"]:
                    cur["t1"], cur["e"] = t1, max((a, b), key=lambda p: p[0] * u[0] + p[1] * u[1])
                cur["w"] = max(cur["w"], w)
                continue
            if cur:
                out.append((cur["s"], cur["e"], cur["w"]))
            s, e = sorted((a, b), key=lambda p: p[0] * u[0] + p[1] * u[1])
            cur = {"n": n, "t1": t1, "w": w, "s": s, "e": e}
        if cur:
            out.append((cur["s"], cur["e"], cur["w"]))
    return out


class Net:
    """Lines as a net of joints and stretches. `knots`: places a line runs to and stops short of (heads, risers, outlines): [(point, how far short, how far
    off its middle, how far short with a valve between)]. `stops`: what a line that ends at a place, going a way, ends at (the middle of that outline), or None."""

    def __init__(self, segs: Sequence[Tuple[Pt, Pt, float]], knots: Sequence[Tuple[Pt, float, float, float]] = (), breaks: float = 0.0, stops=None):
        self.stops = stops
        self.segs = [[a, b, w] for a, b, w in segs]
        self.knots = list(knots)
        self.nodes: List[Pt] = []
        self.knot_at: Dict[int, int] = {}                  # joint -> which knot stands on it
        self.cuts: List[List[Tuple[float, int]]] = [[] for _ in self.segs]
        self.links: List[Tuple[int, int]] = []             # over a break in a line
        self.edges: List[Dict[str, Any]] = []
        self._build(breaks)

    def _node(self, p: Pt, reach: float = 0.9) -> int:
        for n in self._ngrid[(int(p[0] // 8), int(p[1] // 8))]:
            if math.dist(self.nodes[n], p) <= reach:
                return n
        self.nodes.append(p)
        n = len(self.nodes) - 1
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                self._ngrid[(int(p[0] // 8) + dx, int(p[1] // 8) + dy)].append(n)
        return n

    def _build(self, breaks: float):
        self._ngrid: Dict[Tuple[int, int], List[int]] = defaultdict(list)
        segs = self.segs
        grid = self.grid = _Grid([(a, b) for a, b, _w in segs])
        ends: Dict[Tuple[int, int], int] = {}
        # a line runs to a knot: straight at its middle
        for k, (c, reach, aside, _far) in enumerate(self.knots):
            hit = None
            for i in grid.near(c, reach):
                a, b, w = segs[i]
                L = math.dist(a, b)
                t, o = _foot(c, a, b)
                if abs(o) > max(1.2 + w / 4, aside):
                    continue
                n = hit if hit is not None else self._node(c)
                hit = n
                self.knot_at[n] = k
                if 0.5 < t < L - 0.5 and min(t, L - t) > reach:
                    self.cuts[i].append((t, n))
                else:
                    e = 0 if t < L / 2 else 1
                    ends[(i, e)] = n
        # an end on another line, or two ends together
        for i, (a, b, w) in enumerate(segs):
            for e, p in enumerate((a, b)):
                if (i, e) in ends:
                    continue
                best = None
                for j in grid.near(p, 6.0):
                    if j == i:
                        continue
                    c, d, v = segs[j]
                    L = math.dist(c, d)
                    t, o = _foot(p, c, d)
                    past = max(0.0, -t, t - L)
                    tol = MEET_PT + (w + v) / 2
                    if math.hypot(past, o) > tol:
                        continue
                    u, q = _unit(a, b), _unit(c, d)
                    side = abs(u[0] * q[1] - u[1] * q[0])
                    x = None
                    if side > 0.1:                         # where the two would cross
                        s = ((c[0] - a[0]) * q[1] - (c[1] - a[1]) * q[0]) / (u[0] * q[1] - u[1] * q[0])
                        x = (a[0] + u[0] * s, a[1] + u[1] * s)
                        if math.dist(x, p) > 2.5 * tol + 1.0:
                            x = None
                    x = x or p
                    tx = _foot(x, c, d)[0]
                    corner = min(tx, L - tx) <= tol + 0.3
                    key = (0 if side > 0.1 else 1, math.hypot(past, o))
                    if best is None or key < best[0]:
                        best = (key, j, x, tx, corner, L)
                if best:
                    _k, j, x, tx, corner, L = best
                    n = self._node(x, 1.2)
                    ends[(i, e)] = n
                    if corner:
                        f = 0 if tx < L / 2 else 1
                        if (j, f) not in ends:
                            ends[(j, f)] = n
                        elif ends[(j, f)] != n:
                            self.links.append((ends[(j, f)], n))
                    else:
                        self.cuts[j].append((tx, n))
        for i, (a, b, _w) in enumerate(segs):
            for e, p in enumerate((a, b)):
                if (i, e) not in ends:
                    ends[(i, e)] = self._node(p, 0.4)
        self.ends = ends
        for i, (a, b, w) in enumerate(segs):
            L = math.dist(a, b)
            row = [(0.0, ends[(i, 0)])] + sorted(self.cuts[i]) + [(L, ends[(i, 1)])]
            for (t0, m), (t1, n) in zip(row, row[1:]):
                if m != n:
                    self.edges.append({"n": (m, n), "seg": i, "t": (t0, t1), "w": w})
        if breaks:
            self._bridge(breaks)
        for m, n in self.links:
            if m != n and math.dist(self.nodes[m], self.nodes[n]) > 0.05:
                self.edges.append({"n": (m, n), "seg": None, "t": None, "w": 0.0})
        seen = set()
        keep = []
        for g in self.edges:                               # one stretch once
            k = tuple(sorted(g["n"]))
            if k not in seen:
                seen.add(k)
                keep.append(g)
        self.edges = keep

    def _bridge(self, most: float):
        """A line that stops and goes on, straight ahead at the same width, is one line."""
        deg = Counter(n for g in self.edges for n in g["n"])
        loose = [(i, e, n) for (i, e), n in sorted(self.ends.items()) if deg[n] == 1 and n not in self.knot_at]
        can = []
        by = defaultdict(list)
        for x, (i, e, _m) in enumerate(loose):
            q = self.segs[i][e]
            by[(int(q[0] // CROSS_BREAK_PT), int(q[1] // CROSS_BREAK_PT))].append(x)
        for x, (i, e, m) in enumerate(loose):
            tick()
            a, b, w = self.segs[i]
            p, back = (a, b) if e == 0 else (b, a)
            u = _unit(back, p)
            c0 = (int(p[0] // CROSS_BREAK_PT), int(p[1] // CROSS_BREAK_PT))
            for y in sorted(y for dx in (-1, 0, 1) for dy in (-1, 0, 1) for y in by.get((c0[0] + dx, c0[1] + dy), ()) if y > x):
                j, f, n = loose[y]
                if j == i or n == m:
                    continue
                c, d, v = self.segs[j]
                q, far = (c, d) if f == 0 else (d, c)
                gap = math.dist(p, q)
                if gap > CROSS_BREAK_PT or abs(v - w) > 0.35 * max(v, w):
                    continue
                r = _unit(q, far)
                turn = u[0] * r[0] + u[1] * r[1]
                g = (q[0] - p[0], q[1] - p[1])
                o0, o1 = abs(g[0] * u[1] - g[1] * u[0]), abs(g[0] * r[1] - g[1] * r[0])
                ahead, back_ = g[0] * u[0] + g[1] * u[1] > 0, g[0] * r[0] + g[1] * r[1] > 0
                if turn > 0.9995 and max(o0, o1) <= 0.7 and ahead:
                    cost = gap                               # straight on
                elif turn > -0.1 and (o0 <= 1.0 and ahead or o1 <= 1.0 and back_):
                    cost = gap + 30.0                        # it turns in the break
                elif turn > 0.7 and gap <= 12.0 and ahead and back_ and min(o0, o1) <= 1.0 + 0.3 * gap:
                    cost = gap + 60.0
                else:
                    continue
                if gap > most and not self._passes(p, q, (i, j)):
                    continue
                if self.stops:                               # from one riser to the riser beside it: two lines, each at its own
                    one, two = self.stops(p, u), self.stops(q, (-r[0], -r[1]))
                    if one and two and math.dist(one, two) > 1.5:
                        continue
                can.append((cost, m, n, None))
            for k, (c, _reach, _aside, far) in enumerate(self.knots):
                t, o = _foot(c, back, p)
                gap = t - math.dist(back, p)
                if abs(o) <= 1.2 and 0 < gap <= far:
                    can.append((gap, m, None, k))
        done = set()
        for _cost, m, n, k in sorted(can, key=lambda c: c[:2]):
            if m in done or n in done:
                continue
            if n is None:
                n = next((n for n, q in self.knot_at.items() if q == k), None)
                if n is None:
                    n = self._node(self.knots[k][0])
                    self.knot_at[n] = k
            else:
                done.add(n)
            done.add(m)
            self.links.append((m, n))

    def _passes(self, p: Pt, q: Pt, but: Tuple[int, int]) -> bool:
        """Another line of the net goes through between two points."""
        L = math.dist(p, q)
        for k in self.grid.near(((p[0] + q[0]) / 2, (p[1] + q[1]) / 2), L / 2):
            if k in but:
                continue
            a, b, _w = self.segs[k]
            (ta, oa), (tb, ob) = _foot(a, p, q), _foot(b, p, q)
            if oa * ob < 0 and abs(oa) > 1 and abs(ob) > 1 and 0 < ta + (tb - ta) * oa / (oa - ob) < L:
                return True
        return False

    def parts(self) -> List[List[int]]:
        """The stretches that hang together."""
        parent = list(range(len(self.nodes)))

        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i
        for g in self.edges:
            parent[find(g["n"][0])] = find(g["n"][1])
        out = defaultdict(list)
        for k, g in enumerate(self.edges):
            out[find(g["n"][0])].append(k)
        return [out[k] for k in sorted(out)]

    def label(self, labels: Sequence[Dict[str, Any]], stubs: bool = False):
        """Each size on the one stretch it is lettered along. A size that stands as near to a second stretch is given to none. `stubs`: beside a stretch too
        short to be lettered along (a branch to a register), a size may be that one's: it counts only where no other size stands on the same duct."""
        doubt: List[Tuple[int, Dict[str, Any]]] = []
        loose: Dict[int, Set[str]] = defaultdict(set)         # sizes that stand on a duct and could not be given to one stretch of it
        at = defaultdict(list)
        for k, g in enumerate(self.edges):
            for n in g["n"]:
                at[n].append(k)
        turns = any(q["way"] == "v" for q in labels)          # the sheet letters each line along it; or else all its sizes stand level
        for q in labels:
            b = q["box"]
            c = ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
            w, h = b[2] - b[0], b[3] - b[1]
            tall = max(h if q["way"] == "h" else w, 3.0)
            hits = []
            tick()
            for k, g in enumerate(self.edges):
                p, r = self.nodes[g["n"][0]], self.nodes[g["n"][1]]
                L = math.dist(p, r)
                if L < 2.0:
                    continue
                if q.get("to"):
                    t, o = _foot(q["to"], p, r)
                    d = math.hypot(max(0.0, -t, t - L), o)
                    if d <= 1.6:
                        hits.append((0, d, k))
                    continue
                t, o = _foot(c, p, r)
                u = _unit(p, r)
                level = abs(u[0]) > 0.94 if q["way"] == "h" else abs(u[1]) > 0.94
                slant = not (abs(u[0]) > 0.94 or abs(u[1]) > 0.94)
                off = abs(o) - (abs(u[1]) * w + abs(u[0]) * h) / 2
                if off > ALONG_H * tall or not -0.25 * tall <= t <= L + 0.25 * tall:
                    continue
                hits.append(((0 if level else 1 if slant else 2) if turns else 0, max(off, 0.0) + max(0.0, -t, t - L), k))
            hits.sort()
            if not hits:
                continue
            same = [x for x in hits if x[0] == hits[0][0]]
            nearer = [x for x in hits if x[0] != hits[0][0] and x[1] < hits[0][1] - 0.2 * tall]                   # a stretch the lettering does not run along, but stands closer to
            if nearer:
                same = [hits[0]] + nearer
            if nearer or len(same) > 1 and same[1][1] - same[0][1] < 0.35 * tall and (same[0][1] > 0.2 * tall or not turns):
                for x in same:
                    loose[x[2]].add(q["text"])
                    if any(set(self.edges[x[2]]["n"]) & set(self.edges[y[2]]["n"]) for y in same if y is not x):       # not between two lines side by side
                        self.edges[x[2]]["beside"] = True
                continue
            k = hits[0][2]
            if stubs and not q.get("to") and any(self._beside(b, j, max(w, h), tall) for n in self.edges[k]["n"] for j in at[n] if j != k):
                doubt.append((k, q))
                self.edges[k]["beside"] = True
                continue
            self.edges[k].setdefault("sizes", []).append(q)
        if doubt:
            for ks in self.parts():
                mine = [(k, q) for k, q in doubt if k in set(ks)]
                if mine and len({q["text"] for _k, q in mine} | {q["text"] for k in ks for q in self.edges[k].get("sizes") or ()} | {t for k in ks for t in loose[k]}) == 1:
                    for k, q in mine:
                        self.edges[k].setdefault("sizes", []).append(q)

    def _beside(self, b: Box, k: int, wide: float, tall: float) -> bool:
        """Whether a stretch shorter than the lettering stands right beside it."""
        p, r = (self.nodes[n] for n in self.edges[k]["n"])
        if math.dist(p, r) > max(1.2 * wide, 3.0 * tall):
            return False
        return any(math.hypot(max(b[0] - x, 0.0, x - b[2]), max(b[1] - y, 0.0, y - b[3])) <= 1.3 * tall for x, y in (p, ((p[0] + r[0]) / 2, (p[1] + r[1]) / 2), r))

    def lines(self, ks: Iterable[int], also=lambda k: None) -> List[Dict[str, Any]]:
        """The stretches as lines: one after the other straight on with one size (or none), and round a corner where nothing else meets."""
        ks = list(ks)
        at = defaultdict(list)
        for k in ks:
            for n in self.edges[k]["n"]:
                at[n].append(k)
        self._carry(ks)
        size = {k: (self._size(k), also(k)) for k in ks}
        left, out = set(ks), []
        for k0 in ks:
            if k0 not in left:
                continue
            left.discard(k0)
            path = list(self.edges[k0]["n"])
            for end in (1, 0):
                k = k0
                while True:
                    n = path[-1] if end else path[0]
                    prev = path[-2] if end else path[1]
                    u = _unit(self.nodes[prev], self.nodes[n])
                    go = None
                    for j in at[n]:
                        if j not in left or size[j] != size[k0]:
                            continue
                        m = next(x for x in self.edges[j]["n"] if x != n)
                        v = _unit(self.nodes[n], self.nodes[m])
                        if u[0] * v[0] + u[1] * v[1] > 0.998 or len(at[n]) == 2:
                            go = (j, m)
                            break
                    if not go:
                        break
                    left.discard(go[0])
                    k = go[0]
                    path = path + [go[1]] if end else [go[1]] + path
            pts = [self.nodes[n] for n in path]
            slim = [pts[0]]
            for p, q in zip(pts[1:], pts[2:]):
                if abs(_foot(p, slim[-1], q)[1]) > 0.35:
                    slim.append(p)
            slim.append(pts[-1])
            out.append({"pts": slim, "size": size[k0][0], "also": size[k0][1], "nodes": path})
        return out

    def _carry(self, ks: Sequence[int]):
        """A size goes round a corner: where one stretch leads into one other and nothing else joins, they are one run."""
        at = defaultdict(list)
        for k in ks:
            for n in self.edges[k]["n"]:
                at[n].append(k)
        bare = {k for k in ks if not self.edges[k].get("sizes")}
        while bare:                                        # the stretches without a size that lead into each other, and the sizes at their ends
            group, todo, found = set(), [bare.pop()], []
            while todo:
                k = todo.pop()
                group.add(k)
                for n in self.edges[k]["n"]:
                    j = next((x for x in at[n] if x != k), None) if len(at[n]) == 2 and n not in self.knot_at else self._on(k, n, at[n])
                    if j is None or j in group:
                        continue
                    w, v = self.edges[k].get("wide"), self.edges[j].get("wide")
                    if w and v and abs(w - v) > 0.12 * max(w, v):
                        continue
                    if j in bare:
                        bare.discard(j)
                        todo.append(j)
                    elif self.edges[j].get("sizes"):
                        found.append(j)
            said = {self._size(j) for j in found}
            if len(said) == 1 and None not in said:
                for k in group:
                    self.edges[k]["sizes"] = list(self.edges[found[0]]["sizes"])

    def _on(self, k: int, n: int, ks: Sequence[int]) -> Optional[int]:
        """The stretch that goes straight on from k past a joint, drawn at the very same width (ducts drawn with their width alone)."""
        w = self.edges[k].get("wide")
        if not w:
            return None
        far = lambda j: self.nodes[next(x for x in self.edges[j]["n"] if x != n)]                                    # noqa: E731
        u = _unit(far(k), self.nodes[n])
        for j in ks:
            v = _unit(self.nodes[n], far(j))
            if j != k and self.edges[j].get("wide") and abs(self.edges[j]["wide"] - w) <= 0.05 * w and u[0] * v[0] + u[1] * v[1] > 0.99:
                return j
        return None

    def _size(self, k: int) -> Optional[str]:
        got = {q["text"] for q in self.edges[k].get("sizes") or ()}
        return next(iter(got)) if len(got) == 1 else None


# ── sprinkler ──────────────────────────────────────────────────────────────

def _symbols(ink: Ink, marks: Sequence[dict]) -> List[Dict[str, Any]]:
    """The round symbols of the sheet: rings about one middle are one. A riser the sheet names is none."""
    out: List[Dict[str, Any]] = []
    grid = defaultdict(list)
    for c in sorted((c for c in ink.pg.rings if not c.get("open") and HEAD_PT[0] <= c["r"] <= HEAD_PT[1]), key=lambda c: -c["r"]):
        cell = (int(c["x"] // 10), int(c["y"] // 10))
        s = next((s for dx in (-1, 0, 1) for dy in (-1, 0, 1) for s in grid[(cell[0] + dx, cell[1] + dy)] if math.dist((s["x"], s["y"]), (c["x"], c["y"])) <= 0.6), None)
        if s:
            s["rs"].add(round(c["r"] / s["r"], 1))
        else:
            s = {"x": c["x"], "y": c["y"], "r": c["r"], "rs": {1.0}}
            grid[cell].append(s)
            out.append(s)
    return [s for s in out if not any(math.dist((s["x"], s["y"]), m["at"]) <= 3.0 for m in marks)]


def _kinds(symbols: Sequence[Dict[str, Any]]) -> List[List[Dict[str, Any]]]:
    """The symbols by size and make: drawn alike."""
    out: List[List[Dict[str, Any]]] = []
    for s in sorted(symbols, key=lambda s: s["r"]):
        k = next((k for k in out if abs(k[0]["r"] - s["r"]) <= 0.04 * s["r"] + 0.05), None)
        if k is None:
            out.append([s])
        else:
            k.append(s)
    return out


def _crowded(ink: Ink, s: Dict[str, Any]) -> bool:
    """Another round thing stands right beside it, or a larger one on either side of it in one line: a valve or a meter in a row of fittings, not a head."""
    tick()
    r = s["r"]
    near = [((c["x"] - s["x"]) / r, (c["y"] - s["y"]) / r, c["r"] / r) for c in ink.pg.rings if not c.get("open") and abs(c["x"] - s["x"]) <= 6 * r and abs(c["y"] - s["y"]) <= 6 * r]
    if any(big >= 0.5 and 0.6 < math.hypot(x, y) <= 3.3 for x, y, big in near):
        return True
    ways = [_unit((0.0, 0.0), (x, y)) for x, y, big in near if big >= 1.2 and 0.6 < math.hypot(x, y) <= 6.0]
    return any(a[0] * b[0] + a[1] * b[1] < -0.98 for n, a in enumerate(ways) for b in ways[n + 1:])


def _lettered(ink: Ink, s: Dict[str, Any]) -> bool:
    """Letters or a number stand inside it: a tag."""
    tick()
    c, r = (s["x"], s["y"]), s["r"]
    if any(math.dist(((w[1] + w[3]) / 2, (w[2] + w[4]) / 2), c) <= 0.5 * r and max(w[3] - w[1], w[4] - w[2]) <= 2.2 * r for w in ink.words):
        return True
    for polys in ink.pg.letters.values():
        some = [p for p in polys if all(math.dist(q, c) <= 0.95 * r for q in p) and max(T.box([p])[2] - T.box([p])[0], T.box([p])[3] - T.box([p])[1]) >= 0.4 * r]
        if some and re.fullmatch(r"[A-Z0-9]{2,3}|[A-NP-Z1-9]", T.read_line(T.joined(some)).strip()):
            return True
    return False


def _ends_on(segs: Sequence[Tuple[Pt, Pt, float]], symbols: Sequence[Dict[str, Any]]) -> int:
    """At how many of the symbols a line ends, or passes through the middle."""
    grid = _Grid([(a, b) for a, b, _w in segs])
    n = 0
    for s in symbols:
        c = (s["x"], s["y"])
        n += any(abs(_foot(c, *segs[i][:2])[1]) <= 1.2 and math.dist(*segs[i][:2]) > 2 * s["r"] for i in grid.near(c, s["r"] + HEAD_GAP_PT)) or bool(grid.near(c, s["r"] + 0.7))
    return n


def _no_fittings(segs: Sequence[Tuple[Pt, Pt, float]]) -> Tuple[List[Tuple[Pt, Pt, float]], List[Pt]]:
    """(the lines without the small strokes of valves and meters drawn with the pipes' own pen, where those stood): five or more short strokes in one spot,
    or two that cross at their middles (a bow tie), with what ties their ends."""
    short = [s for s in segs if math.dist(s[0], s[1]) <= 16.0]
    mid = [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b, _w in short]
    out = set()
    for i, (m, s) in enumerate(zip(mid, short)):
        tick()
        by = [j for j, q in enumerate(mid) if j != i and math.dist(m, q) <= 9.0]
        if math.dist(s[0], s[1]) <= 10.0 and sum(math.dist(*short[j][:2]) <= 10.0 for j in by) >= 4:
            out.add(i)
        u = _unit(s[0], s[1])
        for j in by:
            v = _unit(short[j][0], short[j][1])
            if math.dist(m, mid[j]) <= 1.0 and 0.2 < abs(u[0] * v[1] - u[1] * v[0]) and abs(math.dist(*s[:2]) - math.dist(*short[j][:2])) <= 1.0 and (abs(u[0] * u[1]) > 0.1 or abs(v[0] * v[1]) > 0.1):
                out |= {i, j}
    tips = [q for i in out for q in short[i][:2]]
    out |= {i for i, s in enumerate(short) if tips and all(min(math.dist(p, q) for q in tips) <= 0.8 for p in s[:2])}
    gone = {id(short[i]) for i in out}
    return [s for s in segs if id(s) not in gone], [mid[i] for i in out]


def _split(net: Net, ks: Sequence[int], at: set) -> List[List[int]]:
    """The stretches that hang together without passing through one of these joints (a riser: what joins there need not be one system)."""
    left, out = set(ks), []
    while left:
        part, todo = [], [min(left)]
        left.discard(todo[0])
        while todo:
            tick()
            k = todo.pop()
            part.append(k)
            for n in net.edges[k]["n"]:
                if n not in at:
                    more = [j for j in left if n in net.edges[j]["n"]]
                    left.difference_update(more)
                    todo += more
        out.append(sorted(part))
    return out


def _only_to(net: Net, ks: Sequence[int], goals: set) -> List[int]:
    """The stretches that lead to these joints and to nothing else: from each such end back to where another line joins."""
    left = set(ks)
    out: List[int] = []
    for g in sorted(goals):
        n = g
        while True:
            at = [k for k in left if n in net.edges[k]["n"]]
            if len(at) != 1 or n != g and n in net.knot_at:
                break
            left.discard(at[0])
            out.append(at[0])
            n = next(x for x in net.edges[at[0]]["n"] if x != n)
    return sorted(out)


def sprinkler(page: Any, marks: Sequence[dict] = (), ink: Optional[Ink] = None) -> Dict[str, Any]:
    """{"lines": [{"pts", "system", "size", "width_pt", "kind"}], "heads": [{"x", "y"}], "unread": [(x, y)..], "why"}: the pipes of one sprinkler plan. `marks`: the risers
    the sheet names (lib.plan_duct_marks.read)."""
    ink = ink or Ink(page)
    none = lambda why: {"lines": [], "heads": [], "unread": [], "why": why}
    symbols = _symbols(ink, marks)
    kinds = [k for k in _kinds(symbols) if len(k) >= HEAD_LEAST and sum(_crowded(ink, s) for s in k) < CROWDED * len(k)]
    kinds = [k for k in kinds if sum(_lettered(ink, s) for s in k) < 0.5 * len(k)]
    # one pen: its colour and its width, whatever layer it draws on (mains, branches and standpipes may each have their own)
    by: Dict[Tuple, List[Tuple[Pt, Pt, float]]] = defaultdict(list)
    for (kind, _layer, colour, w), segs in ink.pens.items():
        by[(kind, colour, w)] += segs
    pens: Dict[Tuple, List[Tuple[Pt, Pt, float]]] = {}
    for pen, segs in by.items():
        if pen[0] == "strip":                                # the widths of one strip pen differ by a hair
            wide: Dict[float, float] = defaultdict(float)
            for a, b, w in segs:
                wide[round(w * 2) / 2] += math.dist(a, b)
            most = max(wide, key=lambda w: wide[w])
            segs = [s for s in segs if abs(s[2] - most) <= 0.35 * most]
        pens[pen] = [s for s in merged(segs) if math.dist(s[0], s[1]) >= 3.0]
    score = []
    for pen, segs in pens.items():
        if not segs or sum(math.dist(a, b) for a, b, _w in segs) < 60:
            continue
        hit = sum(n for n, k in ((_ends_on(segs, k), k) for k in kinds) if n >= HEAD_SHARE * len(k))
        heavy = sorted(w for _a, _b, w in segs)[len(segs) // 2] + (1.0 if pen[0] == "strip" else 0.0)
        score.append((hit, heavy, pen))
    if not kinds or not score:
        return none("no sprinkler heads could be told on this sheet, so its pipes could not be told from its other lines")
    good = sorted((s for s in score if s[0] >= HEAD_LEAST), key=lambda s: -s[1])
    if not good:
        return none("no line on this sheet runs from sprinkler head to sprinkler head, so its pipes could not be told from its other lines")
    if len(good) > 1 and good[0][1] < HEAVIER * good[1][1]:
        return none("two kinds of line run to the sprinkler heads, and the sheet does not show which are the pipes")
    pen = good[0][2]
    segs = pens[pen]
    whole = _Grid([(a, b) for a, b, _w in segs])           # a short end drawn along a longer pipe is that pipe
    segs = [q for q in segs if not _lies_on(q[:2], _Longer(whole, math.dist(q[0], q[1])), 0.6)]
    segs, fittings = _no_fittings(segs)
    fit = lambda s: any(math.dist((s["x"], s["y"]), f) <= 2 * s["r"] for f in fittings)              # noqa: E731
    kinds = [k for k in kinds if sum(map(fit, k)) < CROWDED * len(k)]                                # the round parts of valves
    heads = [s for k in kinds if _ends_on(segs, k) >= HEAD_SHARE * len(k) for s in k if not _crowded(ink, s) and not fit(s)]
    knots = [((s["x"], s["y"]), s["r"] + HEAD_GAP_PT, 0.4 * s["r"], 0.0) for s in heads]
    knots += [(tuple(m["at"]), max(m.get("d") or 0, m.get("w") or 0, 4.0) / 2 + HEAD_GAP_PT, 1.5, CROSS_BREAK_PT) for m in marks]
    net = Net(segs, knots, breaks=BREAK_PT)
    net.label(_labels(ink, _Grid([(a, b) for a, b, _w in segs]), False))
    lines, unread, no_head = [], [], set()
    for ks in net.parts():
        feet = sum(math.dist(*(net.nodes[n] for n in net.edges[k]["n"])) for k in ks)
        at = {net.knot_at[n] for k in ks for n in net.edges[k]["n"] if n in net.knot_at}
        h, m = {k for k in at if k < len(heads)}, [marks[k - len(heads)] for k in at if k >= len(heads)]
        sized = any(net.edges[k].get("sizes") for k in ks)
        if len(h) == 1 and not m and sum(net.knot_at.get(n) in h for k in ks for n in net.edges[k]["n"]) == 2:
            no_head |= h                                   # the one ring on a line that only passes through it: a meter or a gauge on the service
            h = set()
        if not (h or m) or feet < 6.0 or not h and not sized:
            if feet >= 6.0:
                unread.append(net.nodes[net.edges[ks[0]]["n"][0]])
            continue
        for part in _split(net, ks, {n for n, k in net.knot_at.items() if k >= len(heads)}):
            at = {net.knot_at[n] for k in part for n in net.edges[k]["n"] if n in net.knot_at}
            named = {marks[k - len(heads)].get("service") for k in at if k >= len(heads)}
            if not any(k < len(heads) for k in at):
                system = "standpipe" if "standpipe" in named and named <= {"standpipe", "combined", "fire main"} else "sprinkler" if named == {"sprinkler"} else None
                lines += [dict(q, system=system) for q in net.lines(part)]
                continue
            only = _only_to(net, part, {n for n, k in net.knot_at.items() if k >= len(heads) and marks[k - len(heads)].get("service") == "standpipe"})
            lines += [dict(q, system="standpipe") for q in net.lines(only)] + [dict(q, system="sprinkler") for q in net.lines([k for k in part if k not in only])]
    lines = [{"pts": q["pts"], "system": q["system"], "size": q["size"], "width_pt": None, "kind": "run"} for q in _apart(lines)]
    shown = _Grid([e for q in lines for e in zip(q["pts"], q["pts"][1:])])
    return {"lines": lines, "heads": [{"x": s["x"], "y": s["y"]} for i, s in enumerate(heads) if i not in no_head and shown.near((s["x"], s["y"]), 2.2 * s["r"])],
            "unread": unread, "why": None if lines else "no pipe on this sheet could be proven"}


# ── ducts ──────────────────────────────────────────────────────────────────

#: an outline a duct ends at: how far short of it, or how far into it, a line may stop
OUTLINE_PT = 2.0


class _Ends:
    """What a duct may end at: crossed outlines (a register, a duct through the slab), the risers the sheet names, crossed rings."""

    def __init__(self, ink: Ink, marks: Sequence[dict]):
        pg = ink.pg
        self.rects = [q for q in pg.rects if q["cross"] >= 1 and min(q["w"], q["h"]) >= 3.0]
        self.plain = [q for q in pg.rects if not q["cross"] and min(q["w"], q["h"]) >= 3.0]             # proves nothing, but a duct may lead there
        self.rings = [(c["x"], c["y"], c["r"]) for c in pg.rings if not c.get("open") and c["r"] >= 2.5 and D._ring_crossed(pg, c)]
        self.marks = [(tuple(m["at"]), max(m.get("w") or 0, m.get("h") or 0, m.get("d") or 0, 4.0) / 2, m) for m in marks]
        self.arrows = pg.arrows
        self.grid = defaultdict(list)
        self.crosses = _crosses(pg)
        self.crosses += [c for c in _slashed(pg, self.plain) if not any(math.dist(c[:2], q[:2]) <= 0.6 for q in self.crosses)]
        self.of_mark = lambda x, y, r: next((("mark", (p[0], p[1], q, m)) for p, q, m in self.marks if math.dist(p, (x, y)) <= max(1.5, 0.3 * r)), None)
        for q in self.plain:
            self._put(("plain", q), q["x"], q["y"], math.hypot(q["w"], q["h"]) / 2 + OUTLINE_PT)
        for c in pg.rings:
            if c["r"] >= 2.0:
                self._put(("plain ring", (c["x"], c["y"], c["r"])), c["x"], c["y"], c["r"] + OUTLINE_PT)
        for x, y, r in self.crosses:
            self._put(("cross", (x, y, r)), x, y, 2.4 * r + OUTLINE_PT)
        for q in self.rects:
            self._put(("rect", q), q["x"], q["y"], math.hypot(q["w"], q["h"]) + OUTLINE_PT)
        for x, y, r in self.rings:
            self._put(("ring", (x, y, r)), x, y, r + OUTLINE_PT)
        for (x, y), r, m in self.marks:
            self._put(("mark", (x, y, r, m)), x, y, r + OUTLINE_PT)

    def of_side(self, a: Pt, b: Pt) -> bool:
        """Whether a stroke is a side of a crossed outline."""
        for x, y in ((a, b), (b, a)):
            for kind, q in self.grid.get((int(x[0] // 32), int(x[1] // 32)), ()):
                if kind == "rect":
                    c = q["corners"]
                    if any(math.dist(x, c[i]) <= 0.6 and math.dist(y, c[(i + 1) % 4]) <= 0.6 for i in range(4)):
                        return True
        return False

    def covers(self, a: Pt, b: Pt) -> bool:
        """Whether most of a line lies on outlines: two risers side by side are no duct."""
        n = max(4, int(math.dist(a, b) / 3.0))
        on = 0
        for t in range(n + 1):
            p = (a[0] + (b[0] - a[0]) * t / n, a[1] + (b[1] - a[1]) * t / n)
            on += any(kind == "rect" and D._inside(q["corners"], p, 0.3) for kind, q in self.grid.get((int(p[0] // 32), int(p[1] // 32)), ()))
        return on > 0.6 * (n + 1)

    def within(self, a: Pt, b: Pt) -> bool:
        """Whether both ends are inside one register, fan or riser as drawn, its frame with it."""
        for kind, q in self.grid.get((int(a[0] // 32), int(a[1] // 32)), ()):
            if kind in ("plain", "plain ring"):
                continue
            x, y, r = (q["x"], q["y"], max(q["w"], q["h"]) / 2 * 1.5) if kind == "rect" else (q[0], q[1], q[2] * (1.5 if kind == "cross" else 1.0) + 0.5)
            if max(abs(a[0] - x), abs(a[1] - y), abs(b[0] - x), abs(b[1] - y)) <= r:
                return True
        return False

    def hatch(self, a: Pt, b: Pt) -> bool:
        """Whether a stroke lies in one small outline, from side to side."""
        return any(kind in ("rect", "plain") and max(q["w"], q["h"]) <= 30.0 and D._inside(q["corners"], a, 1.0) and D._inside(q["corners"], b, 1.0)
                   for kind, q in self.grid.get((int(a[0] // 32), int(a[1] // 32)), ()))

    def of_cross(self, a: Pt, b: Pt) -> bool:
        """Whether a stroke is one of the two of an X or a +."""
        m, L = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), math.dist(a, b)
        return any(kind == "cross" and math.dist(q[:2], m) <= 0.4 and L <= 2.1 * q[2] for kind, q in self.grid.get((int(m[0] // 32), int(m[1] // 32)), ()))

    def middle(self, p: Pt, u: Pt) -> Optional[Pt]:
        """The middle of the crossed outline a line ends at."""
        hit = self.at(p, u)
        if not hit or hit[0] == "arrow" or hit[0].startswith("plain"):
            return None
        return (hit[1]["x"], hit[1]["y"]) if hit[0] == "rect" else tuple(hit[1][:2])

    def _put(self, it, x, y, r):
        for cx in range(int((x - r) // 32), int((x + r) // 32) + 1):
            for cy in range(int((y - r) // 32), int((y + r) // 32) + 1):
                self.grid[(cx, cy)].append(it)

    def at(self, p: Pt, u: Optional[Pt] = None, slack: float = OUTLINE_PT) -> Optional[Tuple[str, Any]]:
        """What a line that ends at p, going the way u, ends at."""
        tick()
        got = None
        for kind, q in self.grid.get((int(p[0] // 32), int(p[1] // 32)), ()):
            if kind in ("rect", "plain"):
                hit = D._inside(q["corners"], p, slack)
                if not hit and kind == "rect" and u is not None:     # a frame stands round it
                    g, r = (q["x"] - p[0], q["y"] - p[1]), min(q["w"], q["h"]) / 2
                    hit = math.hypot(*g) <= 2.0 * r and abs(g[0] * u[1] - g[1] * u[0]) <= 0.35 * r and g[0] * u[0] + g[1] * u[1] > 0
            elif kind == "cross":                          # the frame round it may be drawn any way: the line must run at its middle
                g = (q[0] - p[0], q[1] - p[1])
                hit = math.hypot(*g) <= q[2] + slack or u is not None and math.hypot(*g) <= 2.4 * q[2] and abs(g[0] * u[1] - g[1] * u[0]) <= 0.35 * q[2] and g[0] * u[0] + g[1] * u[1] > 0
            else:
                hit = math.dist(p, q[:2]) <= q[2] + slack
            if hit:
                if kind == "mark":
                    return kind, q
                if got is None or got[0].startswith("plain"):
                    got = (kind, q)
        if (got is None or got[0].startswith("plain")) and u is not None:                  # it goes on as an arrow: air that leaves the building
            for tip, back in self.arrows:
                m = ((back[0][0] + back[1][0]) / 2, (back[0][1] + back[1][1]) / 2)
                t, o = _foot(m, p, (p[0] + u[0], p[1] + u[1]))
                if 6.0 <= t <= 45.0 and abs(o) <= 1.0 and abs(_foot(tip, p, (p[0] + u[0], p[1] + u[1]))[1]) <= 1.0:
                    return "arrow", tip
        if got and not got[0].startswith("plain"):         # the outline of a riser the sheet names
            q = got[1]
            return (self.of_mark(q["x"], q["y"], min(q["w"], q["h"])) if got[0] == "rect" else self.of_mark(*q[:3])) or got
        return got


def _slashed(pg, plain: Sequence[dict]) -> List[Tuple[float, float, float]]:
    """(middle, reach) of each square inside a frame whose one slash runs over both, from corner to corner: a register."""
    by = defaultdict(list)
    for a, b in pg.segs:
        L = math.dist(a, b)
        if 8.0 <= L <= 90.0 and 0.35 <= abs(a[0] - b[0]) / L <= 0.94:
            by[(int((a[0] + b[0]) / 2 // 4), int((a[1] + b[1]) / 2 // 4))].append((a, b, L))
    out = []
    for q in plain:
        diag, c = math.hypot(q["w"], q["h"]), (int(q["x"] // 4), int(q["y"] // 4))
        for a, b, L in (s for dx in (-1, 0, 1) for dy in (-1, 0, 1) for s in by.get((c[0] + dx, c[1] + dy), ())):
            on = any(all(abs(_foot(k, a, b)[1]) <= 0.06 * diag for k in two) for two in (q["corners"][::2], q["corners"][1::2]))
            if on and 1.3 * diag <= L <= 2.6 * diag and math.dist(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), (q["x"], q["y"])) <= 0.6:
                out.append((q["x"], q["y"], L / 2 * 0.72))
                break
    return out


def _crosses(pg) -> List[Tuple[float, float, float]]:
    """(middle, reach) of each X or + whose two strokes are equal and halve each other, on its own or in an outline: a register or a fan."""
    some = [(a, b, ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), math.dist(a, b)) for a, b in pg.segs if 5.0 <= math.dist(a, b) <= 60.0]
    by = defaultdict(list)
    for i, s in enumerate(some):
        by[(round(s[2][0] / 2), round(s[2][1] / 2))].append(i)
    out: List[Tuple[float, float, float]] = []
    for i, (a, b, m, L) in enumerate(some):
        u = _unit(a, b)
        c = (round(m[0] / 2), round(m[1] / 2))
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for j in by.get((c[0] + dx, c[1] + dy), ()):
                    if j <= i or math.dist(some[j][2], m) > 0.4 or abs(some[j][3] - L) > 0.05 * L:
                        continue
                    v = _unit(some[j][0], some[j][1])
                    if abs(u[0] * v[0] + u[1] * v[1]) <= 0.35 and not any(math.dist(m, o[:2]) <= 0.5 for o in out):
                        slant = abs(u[0] * u[1]) > 0.2
                        # a + is a register only inside a square of its own
                        if slant or any(math.dist((q["x"], q["y"]), m) <= 0.6 and max(q["w"], q["h"]) <= 2.2 * L for q in pg.rects):
                            out.append((m[0], m[1], L / 2))
    return out


_AIR = (("exhaust air", r"\b(EXHAUST|EXH)\b"), ("supply air", r"\bSUPPLY\b"), ("return air", r"\bRETURN\b"), ("outside air", r"\b(OUTSIDE|OUTDOOR|FRESH|MAKE ?-?UP)\b"))


def air_of(words: str) -> Optional[str]:
    """The air a few words name; None when they name none or two."""
    got = {name for name, w in _AIR if re.search(w, words.upper())}
    return next(iter(got)) if len(got) == 1 else None


def _size_said(said: dict) -> Optional[str]:
    """A riser's printed size as `size_of` writes one."""
    v = [float(x) for x in said.get("size") or ()]
    return f"{v[0]:g}x{v[1]:g}" if said.get("kind") == "rect" and len(v) == 2 else f'{v[0]:g}"Ø' if said.get("kind") == "round" and len(v) == 1 else None


def _riser(tag: Any) -> Optional[str]:
    """The name of a riser without the air it carries: KE 7-80 and KE 7-120 are both KE 7."""
    t = re.sub(r"\W+", "-", D.norm(str(tag or ""))).strip("-")
    if not _letters_of(t):
        return None
    m = re.fullmatch(r"([A-Z]+-?\d{1,2})-(\d{2,5})", t)
    return m[1] if m and int(m[2]) % 5 == 0 else t


class _Longer:
    """The lines of a grid that are longer than L."""

    def __init__(self, grid: _Grid, L: float):
        self.s, self.near = grid.s, lambda p, r: [i for i in grid.near(p, r) if math.dist(*grid.s[i]) > 1.2 * L]


def _lies_on(pts: Sequence[Pt], shown: _Grid, reach: float) -> bool:
    """Whether a line runs on another over all its length."""
    for a, b in zip(pts, pts[1:]):
        L, u = math.dist(a, b), _unit(a, b)
        n = max(2, int(L / 6.0))
        if not all(any(abs(u[0] * v[0] + u[1] * v[1]) > 0.98 for v in (_unit(*shown.s[k]) for k in shown.near(_at(a, b, L * t / n), reach))) for t in range(n + 1)):
            return False
    return True


def _between_risers(ink: Ink, ends: _Ends) -> List[Dict[str, Any]]:
    """A duct that goes up at one place and down at another: a line from outline to outline of two risers of one and the same name (KE 8), on a sheet that
    else draws its ducts with their width."""
    by = defaultdict(list)
    for (x, y), r, m in ends.marks:
        tag = _riser(m.get("tag"))
        if tag:
            by[tag].append((x, y, r, m))
    by = {t: v for t, v in by.items() if len(v) > 1}
    if not by:
        return []
    out = []
    pens: Dict[Tuple, List[Tuple[Pt, Pt, float]]] = defaultdict(list)
    for (kind, _layer, colour, w), segs in ink.pens.items():
        if kind == "strip" or w >= 1.0:
            pens[(kind, colour, w)] += [s for s in segs if not ends.of_side(s[0], s[1]) and not ends.of_cross(s[0], s[1])]
    for pen, raw in sorted(pens.items(), key=lambda kv: str(kv[0])):
        segs = [s for s in merged(raw) if math.dist(s[0], s[1]) >= 2.5]
        net = Net(segs, ())
        for ks in net.parts():
            deg = Counter(n for k in ks for n in net.edges[k]["n"])
            loose = [n for n, d in deg.items() if d == 1]
            if len(loose) != 2 or len(ks) > 12 or max(deg.values()) > 2:
                continue
            hit = []
            for n in loose:
                k = next(k for k in ks if n in net.edges[k]["n"])
                u = _unit(net.nodes[next(x for x in net.edges[k]["n"] if x != n)], net.nodes[n])
                hit.append(ends.at(net.nodes[n], u))
            if any(h is None or h[0] != "mark" for h in hit) or hit[0][1][3] is hit[1][1][3]:
                continue
            if not any(all(any(h[1][3] is q[3] for q in v) for h in hit) for v in by.values()):
                continue
            sizes = {_size_said(x) for h in hit for x in h[1][3].get("says") or ()}          # the two notes print one and the same size
            size = next(iter(sizes)) if len(sizes) == 1 else None
            out += [dict(q, size=size, width_pt=None, tags=[h[1][3] for h in hit], duct=("riser", pen, ks[0])) for q in net.lines(ks)]
    return out


def _broken_off(ink: Ink, ends: _Ends) -> List[Dict[str, Any]]:
    """Ducts drawn as one straight line from the ring or the outline they rise at to an S that breaks them off, with the size beside that S: a fan of dryer
    ducts, whose ends lie so close to the next line that their sizes cannot be told by the lines. The S and the size that stand nearest to each other belong
    together; a line without both is left to `_single`."""
    curls = ink.curls()
    if not curls:
        return []
    pens: Dict[Tuple, List[Tuple[Pt, Pt, float]]] = defaultdict(list)
    for (kind, _layer, colour, w), segs in ink.pens.items():
        if kind == "line":
            pens[(kind, colour, w)] += segs
    found = []
    for pen, raw in sorted(pens.items(), key=lambda kv: str(kv[0])):
        for i, (a, b, _w) in enumerate(s for s in merged(raw) if math.dist(s[0], s[1]) >= 15.0):
            for p, q in ((a, b), (b, a)):
                near = [c for c in curls if math.dist(c, q) <= TO_CURL_PT]
                if near and ends.at(p, _unit(q, p)) and not any(math.dist(c, p) <= TO_CURL_PT for c in curls):
                    found.append((pen, i, p, q, min(near, key=lambda c: math.dist(c, q))))
    labels = _labels(ink, _Grid([(p, q) for _pen, _i, p, q, _c in found]), True) if found else []
    off = lambda c, b: math.hypot(max(b[0] - c[0], 0.0, c[0] - b[2]), max(b[1] - c[1], 0.0, c[1] - b[3]))            # noqa: E731
    out = []
    for pen, i, p, q, c in found:
        if sum(g[4] == c for g in found) != 1:
            continue
        near = sorted((off(c, n["box"]), k) for k, n in enumerate(labels))
        if not near:
            continue
        d, k = near[0]
        n = labels[k]
        tall = min(n["box"][2] - n["box"][0], n["box"][3] - n["box"][1])
        if d <= 1.5 * tall and all(g is c or off(g, n["box"]) > d + 0.5 for g in curls):
            hit = ends.at(p, _unit(q, p))
            out.append({"pts": [p, q], "size": n["text"], "width_pt": None, "tags": [hit[1][3]] if hit[0] == "mark" else [], "duct": ("broken off", pen, i), "floors": None})
    return out


def _ring_to_ring(ink: Ink, ends: _Ends) -> List[Pt]:
    """Where three or more like lines side by side run each from a plain ring to another: risers that move over. Neither a size nor a floor is said of them, and
    a typical plan draws the move of one floor for all, so they are left out and counted."""
    by: Dict[Tuple, List[Pt]] = defaultdict(list)
    for (kind, _layer, colour, w), segs in ink.pens.items():
        for a, b, _w in merged(segs) if kind == "line" else ():
            L, (ux, uy) = math.dist(a, b), _unit(a, b)
            if L >= 15.0 and all((h or ("",))[0] in ("plain ring", "ring") and h[1][2] <= 8.0 for h in (ends.at(a, (-ux, -uy)), ends.at(b, (ux, uy)))):
                by[(colour, w, round(L / 2), round(math.degrees(math.atan2(uy, ux)) % 180.0 / 2))].append(_at(a, b, L / 2))
    return [p for ps in by.values() if len(ps) >= 3 for p in ps]


def _single(ink: Ink, ends: _Ends) -> Tuple[List[Dict[str, Any]], List[Pt]]:
    """Ducts drawn as one line."""
    sides = _Grid([(q["corners"][i], q["corners"][(i + 1) % 4]) for q in ink.pg.rects for i in range(4)])

    def of_outline(a: Pt, b: Pt) -> bool:
        return any(abs(_foot(b, *sides.s[i])[1]) <= 0.4 and -0.6 <= _foot(b, *sides.s[i])[0] <= math.dist(*sides.s[i]) + 0.6 for i in sides.near(a, 0.5))
    pens: Dict[Tuple, List[Tuple[Pt, Pt, float]]] = defaultdict(list)
    for (kind, layer, colour, w), segs in ink.pens.items():
        pens[(kind, colour, w)] += [s for s in segs if not of_outline(s[0], s[1]) and not ends.of_cross(s[0], s[1])]
    out, lost = [], []
    for pen, raw in sorted(pens.items(), key=lambda kv: str(kv[0])):
        segs = [s for s in merged(raw) if math.dist(s[0], s[1]) >= 2.5]
        if not segs:
            continue
        labels = _labels(ink, _Grid([(a, b) for a, b, _w in segs]), True)
        if not labels:
            continue
        net = Net(segs, (), breaks=BREAK_PT, stops=ends.middle)
        net.label(labels, stubs=True)
        for ks in net.parts():
            if not any(net.edges[k].get("sizes") or net.edges[k].get("beside") for k in ks):
                continue
            got, why, only = _proven_single(net, ks, ends)
            if not got:
                lost.append(net.nodes[net.edges[ks[0]]["n"][0]])
                continue
            out += [dict(q, width_pt=None, tags=why, duct=(pen, ks[0]), floors=q["also"]) for q in net.lines(got, only.get)]
    return out, lost


def _flags(net: Net, ks: Sequence[int]) -> set:
    """The strokes of a connected line that close a small triangle."""
    to: Dict[int, Dict[int, int]] = defaultdict(dict)
    for k in ks:
        m, n = net.edges[k]["n"]
        if m != n and math.dist(net.nodes[m], net.nodes[n]) <= FLAG_PT:
            to[m][n] = to[n][m] = k
    return {k for m in to for n in to[m] if m < n for x in to[m].keys() & to[n].keys() for k in (to[m][n], to[m][x], to[n][x])}


def _floors_noted(mark: dict) -> Optional[Tuple[int, ...]]:
    """The floors a riser's note speaks of, when each line of it names some: "3FL 8X8 DN" is of the 2nd floor as well, where that riser comes from."""
    says = mark.get("says") or ()
    return tuple(sorted({g for x in says for f in x["floors"] for g in ((f, f - 1) if x.get("way") == "down" else (f,))})) if says and all(x.get("floors") for x in says) else None


def _proven_single(net: Net, ks: Sequence[int], ends: _Ends) -> Tuple[List[int], List[Any], Dict[int, Tuple[int, ...]]]:
    """The stretches of one connected line that are duct, the risers it ends at, and {stretch: the only floors it is on}: a typical plan draws the offset of
    one floor with the ducts of all, and notes it at the riser that offset leads to (7FL 10X8 UP)."""
    at: Dict[int, Any] = {}
    for k in ks:
        m, n = net.edges[k]["n"]
        for x, y in ((m, n), (n, m)):
            at[y] = at.get(y) or ends.at(net.nodes[y], _unit(net.nodes[x], net.nodes[y]))
    inside = lambda k: (lambda a, b: a and b and a[1] is b[1] and a[0] != "arrow")(*(at[n] for n in net.edges[k]["n"]))        # noqa: E731
    ks, flags = list(ks), _flags(net, ks)
    if flags:                                              # a damper: a bar across a duct with a flag at its end
        ks = [k for k in ks if k not in flags]
        if sum(math.dist(*(net.nodes[n] for n in net.edges[k]["n"])) for k in ks) < DAMPER_PT:
            return [], [], {}
    left = {k for k in ks if not inside(k) and not ends.hatch(*(net.nodes[n] for n in net.edges[k]["n"]))}        # the hatch or the slash of an outline is no duct
    def of_symbol(k: int) -> bool:                         # a short slanted last stroke is the slash of an outline, and a tiny one a corner of it
        p, q = (net.nodes[n] for n in net.edges[k]["n"])
        u, L = _unit(p, q), math.dist(p, q)
        return L < 5.0 or L <= SLASH_PT and min(abs(u[0]), abs(u[1])) > 0.35
    deg = Counter(n for k in left for n in net.edges[k]["n"])
    left = {k for k in left if net.edges[k].get("sizes") or sum(deg[n] == 1 for n in net.edges[k]["n"]) != 1 or not of_symbol(k)}
    while True:                                            # an end that leads nowhere, and along no size, goes
        deg = Counter(n for k in left for n in net.edges[k]["n"])
        cut = [k for k in left if not net.edges[k].get("sizes") and not net.edges[k].get("beside") and any(deg[n] == 1 and not at[n] for n in net.edges[k]["n"])]
        if not cut:
            break
        left.difference_update(cut)
    hits = {n: at[n] for k in left for n in net.edges[k]["n"] if at[n]}
    if all(h[0].startswith("plain") for h in hits.values()) or not any(net.edges[k].get("sizes") or net.edges[k].get("beside") for k in left):
        return [], [], {}
    deg, on = Counter(n for k in left for n in net.edges[k]["n"]), defaultdict(list)
    for k in left:
        for n in net.edges[k]["n"]:
            on[n].append(k)
    only: Dict[int, Tuple[int, ...]] = {}
    for n, (kind, q) in hits.items():
        floors, k = _floors_noted(q[3]) if kind == "mark" and deg[n] == 1 else None, on[n][0]
        if not floors:
            continue
        while k is not None:                               # as far as the first joint
            only[k] = tuple(sorted(set(floors) & set(only.get(k, floors)))) or floors
            n = next(x for x in net.edges[k]["n"] if x != n)
            k = next((j for j in on[n] if j not in only), None) if deg[n] == 2 else None
    return sorted(left), [q[3] for kind, q in hits.values() if kind == "mark"], only


#: the flag of a damper is no larger than this, and its bar no longer (points)
FLAG_PT, DAMPER_PT = 16.0, 45.0
#: the slash of the outline of a riser is no longer than this
SLASH_PT = 20.0
#: a duct is this wide (inches), and is drawn at its printed size within this
DUCT_WIDE_IN, DRAWN_IN = (2.6, 60.0), 1.0


class _Piece:
    __slots__ = ("a", "b", "w", "sides", "size", "caps", "ends", "shut")

    def __init__(self, a, b, w, sides):
        self.a, self.b, self.w, self.sides, self.size, self.caps, self.ends, self.shut = a, b, w, sides, None, 0, [None, None], []

    @property
    def length(self) -> float:
        return math.dist(self.a, self.b)


def _pairs(segs: Sequence[Tuple[Pt, Pt, float]], k: float) -> List[_Piece]:
    """Two lines side by side, at a duct's width, with no line of the same pen between them over the length they share."""
    lo_w, hi_w = DUCT_WIDE_IN[0] / k, DUCT_WIDE_IN[1] / k
    by: Dict[int, List[int]] = defaultdict(list)
    for i, (a, b, _w) in enumerate(segs):
        by[round(math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 180.0 * 2) % 360].append(i)
    out, seen = [], set()
    for g in sorted(by):                                   # a short line's direction is only so exact: each two neighbouring ones together
        ids = by[g] + by.get((g + 1) % 360, [])
        r = math.radians(g / 2)
        u, n = (math.cos(r), math.sin(r)), (-math.sin(r), math.cos(r))
        row = []
        for i in ids:
            a, b, _w = segs[i]
            t = sorted((a[0] * u[0] + a[1] * u[1], b[0] * u[0] + b[1] * u[1]))
            row.append((((a[0] + b[0]) * n[0] + (a[1] + b[1]) * n[1]) / 2, t[0], t[1], i))
        row.sort()
        for x, (o, t0, t1, i) in enumerate(row):
            tick()
            free = [(t0, t1)] if t1 - t0 >= 4.0 else []
            for v, l0, l1, j in row[x + 1:]:
                w = v - o
                if not free or w > hi_w:
                    break
                if w <= 0.3:
                    continue
                if w >= lo_w:
                    for lo, hi in free:
                        c, d = max(lo, l0), min(hi, l1)
                        if d - c >= max(4.0, 0.45 * w) and (min(i, j), max(i, j), round(c / 4)) not in seen:
                            seen.add((min(i, j), max(i, j), round(c / 4)))
                            m = o + w / 2
                            out.append(_Piece((u[0] * c + n[0] * m, u[1] * c + n[1] * m), (u[0] * d + n[0] * m, u[1] * d + n[1] * m), w, (i, j)))
                free = [p for lo, hi in free for p in ((lo, min(hi, l0)), (max(lo, l1), hi)) if p[1] - p[0] >= 4.0]
    return out


def _whole(pieces: List[_Piece]) -> List[_Piece]:
    """A duct drawn with its middle line gives two halves side by side: they are one, where a duct as wide as both goes on in the same line."""
    by: Dict[int, List[int]] = defaultdict(list)
    for i, p in enumerate(pieces):
        for x in p.sides:
            by[x].append(i)
    gone, more = set(), []
    for x, on in by.items():
        for n, i in enumerate(on):
            for j in on[n + 1:]:
                tick()
                p, q = pieces[i], pieces[j]
                if abs(p.w - q.w) > 0.06 * p.w or i in gone or j in gone:
                    continue
                t = sorted(_foot(e, p.a, p.b)[0] for e in (q.a, q.b))
                off = _foot(q.a, p.a, p.b)[1]
                if abs(abs(off) - p.w) > 0.1 * p.w or abs(t[0]) > 1.5 or abs(t[1] - p.length) > 1.5:
                    continue
                u = _unit(p.a, p.b)
                a, b = ((e[0] + u[1] * off / 2, e[1] - u[0] * off / 2) for e in (p.a, p.b))
                w = p.w + q.w
                if any(o.length >= 0.5 * w and abs(o.w - w) <= 0.06 * w and all(abs(_foot(e, a, b)[1]) <= 0.8 for e in (o.a, o.b))
                       and min(math.dist(e, f) for e in (o.a, o.b) for f in (a, b)) <= 2.0 * w for o in pieces):
                    gone |= {i, j}
                    more.append(_Piece(a, b, w, tuple(y for y in p.sides + q.sides if y != x)))
    return [p for i, p in enumerate(pieces) if i not in gone] + more


def _double(ink: Ink, ends: _Ends, k: Optional[float], mains: Sequence[dict] = ()) -> Tuple[List[Dict[str, Any]], List[Pt], int, set]:
    """Ducts drawn with their width. The number: how many sizes are printed on two lines drawn at that very width: the sheet draws its ducts so. The last:
    which figure of 12x8 is the width that is drawn."""
    if not k:
        return [], [], 0, set()
    order = set()
    main = _Grid([(tuple(a), tuple(b)) for q in mains for a, b in zip(q["pts"], q["pts"][1:])])
    pens: Dict[Tuple, List[Tuple[Pt, Pt, float]]] = defaultdict(list)
    for (kind, layer, colour, w), segs in ink.pens.items():
        if kind == "line":
            pens[(layer, colour, w)] += [q for q in segs if not ends.of_side(q[0], q[1]) and not ends.of_cross(q[0], q[1])]
    out, lost, shown = [], [], 0
    for _pen, raw in sorted(pens.items(), key=lambda kv: str(kv[0])):
        segs = [s for s in merged(raw) if math.dist(s[0], s[1]) >= 1.5]
        pieces = _whole(_pairs(segs, k))
        if not pieces:
            continue
        labels = _labels(ink, _Grid([(p.a, p.b) for p in pieces]), True)
        short = _Grid([(a, b) for a, b, _w in segs], 16.0)
        closing: Dict[int, List[_Piece]] = defaultdict(list)
        for p in pieces:                                   # a line across an end closes it
            u = _unit(p.a, p.b)
            for e in (p.a, p.b):
                shut = [i for i in short.near(e, 1.0) if abs(_foot(e, *short.s[i])[1]) <= 0.8 and abs(_unit(*short.s[i])[0] * u[0] + _unit(*short.s[i])[1] * u[1]) < 0.1 and 0.85 * p.w <= math.dist(*short.s[i]) <= 1.6 * p.w + 2]
                p.caps += bool(shut)
                for i in shut:
                    closing[i].append(p)
                p.shut.append(set(shut))
        for q in labels:
            b = q["box"]
            c = ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
            fit = []
            for p in pieces:
                t, o = _foot(c, p.a, p.b)
                if abs(o) <= p.w / 2 + 1.0 and -14.0 <= t <= p.length + 14.0 and any(abs(p.w * k - v) <= DRAWN_IN for v in q["in"]):
                    fit.append((max(0.0, -t, t - p.length), abs(o), len(fit), p))
            fit.sort(key=lambda f: f[:3])
            for n, (off, _o, _i, p) in enumerate(fit[:2]):   # the lettering may break the lines in two
                if n == 0 or off <= max(b[2] - b[0], b[3] - b[1]) / 2 + 3.0:
                    p.size = q if p.size is None or p.size["text"] == q["text"] else p.size
            shown += bool(fit)
            if fit and len(q["in"]) == 2:
                is_wide = [abs(fit[0][3].w * k - v) <= DRAWN_IN for v in q["in"]]
                if is_wide[0] != is_wide[1]:
                    order.add("width first" if is_wide[0] else "depth first")
        # between the closed ends of two ducts that face each other there is no third duct; the two ends of one duct are only its box read the other way
        sized = lambda i: [q for q in closing.get(i, ()) if q.size or q.length >= q.w]                                        # noqa: E731
        slim = lambda q, p: bool(q.size) or q.length * p.w >= p.length * q.w                                                  # noqa: E731
        facing = lambda p: any(q is not r or slim(q, p) for q in sized(p.sides[0]) for r in sized(p.sides[1]))                # noqa: E731
        pieces = [p for p in pieces if p.size or not facing(p)]
        # nor between two lines drawn across one duct
        of_side = defaultdict(list)
        for q in pieces:
            of_side[q.sides[0]].append(q)
        across = lambda p: any(q is not p and slim(q, p) and (q.sides[1] in p.shut[1 - e]) for e in (0, 1) for i in p.shut[e] for q in of_side.get(i, ()))      # noqa: E731
        pieces = [p for p in pieces if p.size or not across(p)]
        pieces = [p for p in pieces if not ends.within(p.a, p.b) and not ends.covers(p.a, p.b)]
        for p in pieces:
            u = _unit(p.a, p.b)
            for e, (at, way) in enumerate(((p.a, (-u[0], -u[1])), (p.b, u))):
                ways = [(way, (0.0, 0.5, 1.0, 1.6))]
                if p.length < 1.2 * p.w:                   # the cut corner of an elbow: the stub after it may be too short to be told
                    c = math.sqrt(0.5)
                    ways += [((c * (way[0] - z * way[1]), c * (way[1] + z * way[0])), (0.5, 1.0, 1.6, 2.2)) for z in (1, -1)]
                for go, fars in ways:
                    for far in fars:
                        hit = ends.at((at[0] + go[0] * far * p.w, at[1] + go[1] * far * p.w), go)
                        if p.ends[e] is None and hit and not hit[0].startswith("plain") and hit[0] != "arrow":
                            p.ends[e] = hit
                if p.ends[e] is None and any(abs(_foot(way, (0.0, 0.0), _unit(*main.s[i]))[0]) < 0.3 for i in main.near(at, 0.5 * p.w + 1.0)):     # it runs into the side of the duct between two risers
                    p.ends[e] = ("main", (at[0], at[1], 0.0))
        # one line is the side of one duct: the better proven pair keeps it
        taken: Dict[int, List[Tuple[Pt, Pt]]] = defaultdict(list)
        good: List[_Piece] = []
        for p in sorted(pieces, key=lambda p: (p.length < p.w and p.size is None, -(4 * (p.size is not None) + p.caps + sum(x is not None for x in p.ends)), p.w, -p.length)):
            if any(max(0.0, min(_foot(x, p.a, p.b)[0], _foot(y, p.a, p.b)[0])) + 2.0 < min(p.length, max(_foot(x, p.a, p.b)[0], _foot(y, p.a, p.b)[0])) for i in p.sides for x, y in taken[i]):
                continue
            good.append(p)
            for i in p.sides:
                taken[i].append((p.a, p.b))
        joins = _joints(good)
        while True:                                        # a piece wider than long is a duct only between an outline and a duct as wide
            led = {n for i, j, _x, how in joins if how != "tee" and abs(good[i].w - good[j].w) <= 0.12 * max(good[i].w, good[j].w) for n in (i, j)}
            led |= {i for i, _j, _x, how in joins if how == "tee"}
            bad = [i for i, p in enumerate(good) if p.length < p.w and not (i in led and (any(p.ends) or p.size))]
            many = Counter(n for i, j, _x, _how in joins for n in (i, j))                       # and a short stub on the side of a duct must lead somewhere
            bad += [i for i, _j, _x, how in joins if how == "tee" and many[i] == 1 and good[i].size is None and not any(good[i].ends) and good[i].w <= good[i].length < 2 * good[i].w]
            if not bad:
                break
            good = [p for i, p in enumerate(good) if i not in set(bad)]
            joins = _joints(good)
        parent = list(range(len(good)))

        def find(i):
            while parent[i] != i:
                i = parent[i]
            return i
        for i, j, _x, _why in joins:
            parent[find(i)] = find(j)
        groups = defaultdict(list)
        for i in range(len(good)):
            groups[find(i)].append(i)
        for g in groups.values():
            hits = {(round(h[1][0] if h[0] != "rect" else h[1]["x"]), round(h[1][1] if h[0] != "rect" else h[1]["y"])): h for i in g for h in good[i].ends if h}
            if not any(good[i].size for i in g) and len(hits) < 2:
                if hits:
                    lost.append(good[g[0]].a)
                continue
            out += [dict(q, duct=(_pen, g[0]), hits=len(hits)) for q in _drawn(good, g, joins, [h[1][3] for h in hits.values() if h[0] == "mark"])]
    return out, lost, shown, order


def _joints(good: Sequence[_Piece]) -> List[Tuple[int, int, Pt, str]]:
    """Where two pieces meet: straight on (lettering, a taper), round an elbow, into the side of another."""
    out, tees = [], set()
    cell = 64.0
    by = defaultdict(set)
    for i, p in enumerate(good):
        n = int(p.length / 32) + 1
        for t in range(n + 1):
            q = _at(p.a, p.b, p.length * t / n)
            by[(int(q[0] // cell), int(q[1] // cell))].add(i)
    for i, p in enumerate(good):
        for e, (at, back) in enumerate(((p.a, p.b), (p.b, p.a))):
            u = _unit(back, at)
            c = (int(at[0] // cell), int(at[1] // cell))
            for j in sorted({j for dx in (-1, 0, 1) for dy in (-1, 0, 1) for j in by.get((c[0] + dx, c[1] + dy), ())} - {i}):
                q = good[j]
                v = _unit(q.a, q.b)
                turn = abs(u[0] * v[1] - u[1] * v[0])
                big = max(p.w, q.w)
                if turn < 0.05:
                    if j < i:
                        continue
                    f = min((q.a, q.b), key=lambda x: math.dist(x, at))
                    t, o = _foot(f, at, (at[0] + u[0], at[1] + u[1]))
                    same = abs(p.w - q.w) <= 0.12 * big
                    if abs(o) <= (0.6 if same else 0.5 * big) and -1.0 <= t <= (18.0 if same else 2.0 * big) and math.dist(f, at) <= 40:
                        out.append((i, j, ((f[0] + at[0]) / 2, (f[1] + at[1]) / 2), "on"))
                    continue
                s = ((q.a[0] - at[0]) * v[1] - (q.a[1] - at[1]) * v[0]) / (u[0] * v[1] - u[1] * v[0])
                x = (at[0] + u[0] * s, at[1] + u[1] * s)
                t = _foot(x, q.a, q.b)[0]
                past = max(-t, t - q.length)               # how far beyond the other's end they would cross
                if past > -0.6 * big and not (p.w < 0.88 * q.w and past <= 1.0 - 0.5 * p.w):
                    if j > i and abs(p.w - q.w) <= 0.12 * big and -0.6 * big <= s <= 1.9 * big and past <= 1.9 * big and turn > 0.25:
                        out.append((i, j, x, "elbow"))
                elif abs(s - q.w / 2) <= 0.25 * q.w + 1.5 and p.w <= 1.1 * q.w:
                    out.append((i, j, x, "tee"))
                    tees.add((i, e))

    def teed(i: int, x: Pt) -> bool:
        return (i, 0 if math.dist(x, good[i].a) < math.dist(x, good[i].b) else 1) in tees
    return [j for j in out if j[3] != "elbow" or not teed(j[0], j[2]) and not teed(j[1], j[2])]      # an end that runs into a side goes round no corner


def _drawn(good: Sequence[_Piece], g: Sequence[int], joins, tags) -> List[Dict[str, Any]]:
    """The centre lines of one duct's pieces, brought together where they meet."""
    end = {i: [good[i].a, good[i].b] for i in g}
    for i, j, x, how in joins:
        if i in end:
            for n in (i, j) if how != "tee" else (i,):
                e = 0 if math.dist(x, good[n].a) < math.dist(x, good[n].b) else 1
                end[n][e] = x
    segs = [(end[i][0], end[i][1], 0.0) for i in g]
    net = Net(segs, ())
    for k, e in enumerate(net.edges):
        p = good[g[e["seg"]]] if e["seg"] is not None else None
        e["wide"] = round(p.w, 2) if p else None
        if p and p.size:
            e["sizes"] = [p.size]
    return [dict(q, width_pt=q["also"], tags=tags) for q in net.lines(range(len(net.edges)), also=lambda k: net.edges[k]["wide"])]


def ducts(page: Any, marks: Sequence[dict] = (), legend: Optional[Dict[str, str]] = None, k: Optional[float] = None, ink: Optional[Ink] = None) -> Dict[str, Any]:
    """{"lines": [{"pts", "system", "size", "width_pt", "kind"}], "unread": [(x, y)..], "why", "size_order"}: the ducts of one mechanical plan. `marks`: the ducts
    through the slab (lib.plan_duct_marks.read); `legend`: what `legend_of` read; `k`: inches on the job for one point on the sheet."""
    return with_legend(_ducts(page, marks, k, ink), legend)


def _ducts(page: Any, marks: Sequence[dict], k: Optional[float], ink: Optional[Ink]) -> Dict[str, Any]:
    """`ducts` before the legend is known: each line with the `letters` of the tags at its ends and the airs `said` in words there."""
    ink = ink or Ink(page)
    ends = _Ends(ink, marks)
    mains = _between_risers(ink, ends)
    got, lost, shown, order = _double(ink, ends, k, mains)
    one = _single(ink, ends) if shown < 2 else None
    fan = _broken_off(ink, ends) if one else []
    if fan:                                                # read by themselves, and not once more with the lines beside them
        on = _Grid([tuple(q["pts"]) for q in fan])
        one = [q for q in one[0] if not _lies_on(q["pts"], on, 1.5)] + fan, one[1]
    if one and got:                                        # the two sides of a duct drawn with its width are no two ducts
        side = _Grid([((a[0] - n[1] * o, a[1] + n[0] * o), (b[0] - n[1] * o, b[1] + n[0] * o)) for q in got if q["hits"] and q["size"] and q["width_pt"] for a, b in zip(q["pts"], q["pts"][1:])
                      for n in (_unit(a, b),) for o in (q["width_pt"] / 2, -q["width_pt"] / 2)])
        bad = {q["duct"] for q in one[0] if any(_lies_on(e, side, 1.0) for e in zip(q["pts"], q["pts"][1:]))}
        one = [q for q in one[0] if q["duct"] not in bad], one[1]
    if one and (one[0] or not shown):
        (got, lost), order = one, set()
    elif one:                                              # one size alone between two lines may stand in a wall: it is a duct where it leads to an outline
        got = [q for q in got if q["hits"]]
        order = order if got else set()
    else:
        drawn = _Grid([(tuple(a), tuple(b)) for q in got for a, b in zip(q["pts"], q["pts"][1:])])
        got += [q for q in mains if not _lies_on(q["pts"], drawn, 1.5)]
    near = _Grid([(tuple(a), tuple(b)) for q in got for a, b in zip(q["pts"], q["pts"][1:])])
    lost = [p for p in lost if not near.near(p, 8.0)]      # the neck of a register whose duct is read
    lost += [p for p in _ring_to_ring(ink, ends) if not near.near(p, 1.0)]
    for q in got:                                          # the same of a duct drawn with its width, where one floor's offset ends at its riser
        if "floors" not in q:
            of = [f for p, r, m in ends.marks for f in [_floors_noted(m)] if f and any(math.dist(p, q["pts"][e]) <= r + 6.0 for e in (0, -1))]
            q["floors"] = tuple(sorted(set(of[0]).intersection(*of[1:]))) or of[0] if of else None
    named, crossed = (_named_ends(ink, ends), _spots(ends)) if got else ([], [])
    tips = Counter((q["duct"], round(q["pts"][e][0]), round(q["pts"][e][1])) for q in got for e in (0, -1))
    letters, said, clear = defaultdict(set), defaultdict(set), defaultdict(set)     # what is said of one line is said of the duct it is a part of
    for q in got:
        for m in q["tags"]:
            tag, air = _letters_of(m.get("tag")), air_of(" ".join(m.get("lines") or ()))
            letters[q["duct"]].add(tag)
            said[q["duct"]].add(air)
            clear[q["duct"]] |= {tag} if air else set()
        letters[q["duct"]] |= {t for e in (0, -1) for t in _named_at(named, crossed, q["pts"][e], tips[q["duct"], round(q["pts"][e][0]), round(q["pts"][e][1])] > 1)}
    lines = [{"pts": q["pts"], "size": q["size"], "width_pt": q["width_pt"], "letters": sorted(letters[q["duct"]] - {None}), "clear": sorted(clear[q["duct"]] - {None}), "said": sorted(said[q["duct"]] - {None}), "floors": q.get("floors")} for q in got]
    lines = _apart(lines)
    return {"lines": lines, "unread": lost, "why": None if lines else "no duct on this sheet could be proven", "orders": sorted(order)}


class _Others:
    """The stretches of a grid without those of one line, and without those left out."""

    def __init__(self, grid: _Grid, of: Sequence[int], gone: Set[int], i: int):
        self.s, self.near = grid.s, lambda p, r: [k for k in grid.near(p, r) if of[k] != i and k not in gone]


def _apart(lines: List[Dict[str, Any]], reach: float = 1.0) -> List[Dict[str, Any]]:
    """The lines without an end stretch that is drawn on another line: a branch lettered along the main it leaves is not twice there."""
    out = [dict(q) for q in lines]
    of = [i for i, q in enumerate(out) for _e in q["pts"][1:]]                       # each stretch of the grid -> its line
    grid = _Grid([(tuple(a), tuple(b)) for q in out for a, b in zip(q["pts"], q["pts"][1:])])
    ks: Dict[int, List[int]] = defaultdict(list)
    for k, i in enumerate(of):
        ks[i].append(k)
    gone: Set[int] = set()                                                           # stretches already left out
    for i in sorted(range(len(out)), key=lambda i: sum(math.dist(a, b) for a, b in zip(out[i]["pts"], out[i]["pts"][1:]))):
        rest, pts, mine = _Others(grid, of, gone, i), out[i]["pts"], list(ks[i])
        while len(pts) > 1 and _lies_on(pts[-2:], rest, reach):
            pts = pts[:-1]
            gone.add(mine.pop())
        while len(pts) > 1 and _lies_on(pts[:2], rest, reach):
            pts = pts[1:]
            gone.add(mine.pop(0))
        out[i]["pts"] = pts
    return [q for q in out if len(q["pts"]) > 1]


def with_legend(got: Dict[str, Any], legend: Optional[Dict[str, str]]) -> Dict[str, Any]:
    """The ducts with the air each carries, where its tags name one and the same air. A tag that neither the legend nor its own note explains may be any
    air's: a duct that also leads there is not named."""
    legend = legend or {}
    lines = []
    for q in got["lines"]:
        air = {legend.get(t) for t in q["letters"]} | set(q["said"])
        dark = any(not legend.get(t) and t not in (q.get("clear") or ()) for t in q["letters"])
        air -= {None}
        lines.append({"pts": q["pts"], "system": next(iter(air)) if len(air) == 1 and not dark else None, "size": q["size"], "width_pt": q["width_pt"], "kind": "run", **({"floors": q["floors"]} if q.get("floors") else {})})
    order = got["orders"][0] if len(got["orders"]) == 1 else legend.get(ORDER) if not got["orders"] else None
    return {"lines": lines, "unread": got["unread"], "why": got["why"], "size_order": order}


def _letters_of(tag: Optional[str]) -> Optional[str]:
    m = re.match(r"[A-Z]+", str(tag or "").upper().replace(" ", ""))
    return m.group(0) if m else None


#: an outline a tag may name or a duct may end at: (x, y, half its size, its corners when it is no round one)
Spot = Tuple[float, float, float, Optional[Tuple[Pt, ...]]]


def _spots(ends: _Ends) -> List[Spot]:
    """The crossed outlines: registers, fans, risers."""
    return [_box(q) for q in ends.rects] + [(*c[:3], None) for c in list(ends.rings) + list(ends.crosses)]


def _box(q: Dict[str, Any]) -> Spot:
    return q["x"], q["y"], max(q["w"], q["h"]) / 2, tuple(tuple(c) for c in q["corners"])


def _on(s: Spot, p: Pt, slack: float) -> bool:
    return D._inside(s[3], p, slack) if s[3] else math.dist(s[:2], p) <= s[2] + slack


def _named_ends(ink: Ink, ends: _Ends) -> List[Tuple[Spot, str]]:
    """The fans and registers with a tag beside them (EF-1, with the air it moves under it): (the outline, the letters).

    A large outline (an air unit) is named by a tag that stands in it, and not by one that is a small outline's: a small one has the tag nearest to it."""
    spots = _spots(ends) + [_box(q) for q in ends.plain]
    tags = []
    for t, x0, y0, x1, y1, *_w in ink.words if spots else ():
        m = re.fullmatch(r"([A-Z]{2,4})-?\d{1,3}[A-Z]?", D.norm(t))
        if m:
            h = y1 - y0
            for w in ink.words:                                # 50 CFM, on the next line
                if re.fullmatch(r"\d{1,5}|CFM", D.norm(w[0])) and w[1] < x1 + h and w[3] > x0 - h and -0.3 * h <= w[2] - y1 <= 0.9 * h and 0.6 * h <= w[4] - w[2] <= 1.6 * h:
                    y1 = max(y1, w[4])
            tags.append((m.group(1), (x0, y0, x1, y1)))
            tick()
    off = lambda b, s: math.hypot(max(b[0] - s[0], 0.0, s[0] - b[2]), max(b[1] - s[1], 0.0, s[1] - b[3])) - s[2]            # noqa: E731
    near = [[s for s in spots if off(b, s) <= 12.0] for _t, b in tags]
    first: Dict[Spot, float] = {}                              # how near its nearest tag stands to each
    for (_t, b), some in zip(tags, near):
        for s in some:
            first[s] = min(first.get(s, 99.0), off(b, s))
    out = []
    for (t, b), some in zip(tags, near):
        c, long = ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2), b[2] - b[0]
        mine = [s for s in some if s[2] <= long and off(b, s) <= first[s] + 0.01] or [s for s in some if s[2] > long and _on(s, c, 0.0)]
        if mine:
            out.append((min(mine, key=lambda s: (off(b, s), math.dist(c, s[:2]))), t))
    return out


def _named_at(named: Sequence[Tuple[Spot, str]], spots: Sequence[Spot], p: Pt, joint: bool) -> Set[str]:
    """The letters of what a duct ends at. An end on a small outline that is drawn in or at a large one is the small one's, whether that has a tag or not.
    `joint`: the duct goes on from here, and only a crossed outline it lies on is its own."""
    small = [s for s in spots if _on(s, p, OUTLINE_PT)]
    return {t for n, t in named if _on(n, p, OUTLINE_PT if joint else 6.0) and not any(2.0 * o[2] <= n[2] for o in small) and (not joint or n in spots)}


# ── the legend ─────────────────────────────────────────────────────────────

#: the key under which a legend says which figure of 12x8 is the width seen on the plan
ORDER = "12x8"
_LEGEND_TITLE = re.compile(r"\bLEGENDS?\b|\bSYMBOLS?\b|\bABBREVIATIONS?\b|\bNOTES?\b|\bSCHEDULES?\b")


def legend_pages(pages: Sequence[dict]) -> List[dict]:
    """The mechanical sheets that explain the letters: the legend first, then the schedules."""
    from lib import plan_sheet_kind as K
    got = [p for p in pages if K.is_discipline(p, "M") and _LEGEND_TITLE.search(str(p.get("sheet_title") or "").upper())]
    return sorted(got, key=lambda p: (not re.search(r"LEGEND|SYMBOL|ABBREV", str(p.get("sheet_title")).upper()), bool(re.search(r"SCHEDULE", str(p.get("sheet_title")).upper())), str(p.get("sheet_number"))))[:3]


#: a sheet with fewer words than this has its notes lettered in strokes
WORDS_LEAST = 400


def legend_of(page: Any, wanted: Iterable[str], strokes: bool = True) -> Dict[str, str]:
    """{letters: the air they stand for} for the letters a set's tags use, where the sheet explains them (KE  KITCHEN EXHAUST); and ORDER.
    `strokes`: also read a sheet that is lettered in strokes (seconds of work)."""
    wanted = {w for w in wanted if w}
    said: Dict[str, set] = defaultdict(set)
    words = [(D.norm(w[0]), tuple(w[1:5])) for w in page.directed_word_boxes if len(w) < 6 or w[5] in (None, "ltr")]
    _explained(words, wanted, lambda w: w[0], said)
    if strokes and len(words) < WORDS_LEAST and wanted - set(said):      # lettered in strokes
        pens = [polys for polys in D._Page(page).letters.values() if len(polys) >= 8]
        read: Dict[Any, str] = {}

        def text(w):
            tick()
            if w[0] not in read:
                n, ids = w[0]
                read[w[0]] = T.read_line(T.joined([pens[n][i] for i in ids])).strip()
            return read[w[0]]
        _explained([((n, tuple(ids)), b) for n, polys in enumerate(pens) for ids, b in _rows_of_words(polys)], wanted, text, said)
    return {k: next(iter(v)) for k, v in said.items() if len(v) == 1}


def _rows_of_words(polys: Sequence[Sequence[Pt]]) -> List[Tuple[List[int], Box]]:
    """Level lettering cut into words: strokes that stand over each other or side by side, never those of the line above or below."""
    bx = [T.box([p]) for p in polys]
    tall = sorted(b[3] - b[1] for b in bx if b[3] - b[1] > 2.0)
    if not tall:
        return []
    h = tall[int(0.6 * len(tall))]
    order = sorted((i for i, b in enumerate(bx) if b[3] - b[1] <= 1.6 * h and b[2] - b[0] <= 2.0 * h), key=lambda i: bx[i][0])
    open_: Dict[int, List[int]] = defaultdict(list)        # by the line's height on the sheet
    words: List[Tuple[List[int], List[float]]] = []
    for i in order:
        b = bx[i]
        mid, hit = (b[1] + b[3]) / 2, None
        for c in range(int(mid // h) - 1, int(mid // h) + 2):
            for n in open_[c][-6:]:
                w = words[n][1]
                if b[0] - w[2] <= 0.42 * h and max(w[3], b[3]) - min(w[1], b[1]) <= 1.25 * h:
                    hit = n
        if hit is None:
            words.append(([i], list(b)))
            open_[int(mid // h)].append(len(words) - 1)
        else:
            w = words[hit]
            w[0].append(i)
            w[1][:] = [min(w[1][0], b[0]), min(w[1][1], b[1]), max(w[1][2], b[2]), max(w[1][3], b[3])]
    return [(ids, tuple(b)) for ids, b in words]


def _explained(words: Sequence[Tuple[Any, Box]], wanted: set, text, said: Dict[str, set]) -> None:
    """The rows of a legend: letters, and to their right the words that say what they stand for."""
    rows = defaultdict(list)
    for w in words:
        rows[int((w[1][1] + w[1][3]) / 2 // 12)].append(w)

    def after(w, tall):
        x0, y0, x1, y1 = w[1]
        mid = (y0 + y1) / 2
        near = [q for r in range(int(mid // 12) - 2, int(mid // 12) + 3) for q in rows.get(r, ()) if q[1][0] > x1 + 0.3 * tall]
        near = [q for q in near if 0.7 * tall <= q[1][3] - q[1][1] <= 1.5 * tall]
        for off in (0.35, 1.3):                            # on its line; or, for a tag in a ring, at the ring's middle
            line = sorted((q for q in near if abs((q[1][1] + q[1][3]) / 2 - mid) <= off * tall), key=lambda q: q[1][0])
            if not line or line[0][1][0] - x1 > 14 * tall:
                continue
            first = line[0]
            line = [q for q in line if abs(q[1][1] - first[1][1]) <= 0.35 * tall]
            got = [first]
            for q in line[1:]:
                if q[1][0] - got[-1][1][2] > 1.6 * tall or len(got) >= 7:
                    break
                got.append(q)
            return D.norm(" ".join(text(q) for q in got))
        return ""
    for w in words:
        x0, y0, x1, y1 = w[1]
        tall = y1 - y0
        if tall <= 0 or not 0.8 * tall <= x1 - x0 <= 9.0 * tall:
            continue
        mid = (y0 + y1) / 2                                # it begins its line: a word in the middle of a sentence explains nothing
        if any(0 < x0 - q[1][2] + 0.3 * tall <= 2.5 * tall and abs((q[1][1] + q[1][3]) / 2 - mid) <= 0.5 * tall for r in range(int(mid // 12) - 1, int(mid // 12) + 2) for q in rows.get(r, ()) if q is not w):
            continue
        t = text(w)
        kinds = [m.group(1) for m in (re.fullmatch(r"([A-Z]{2,4})-\d{1,2}[A-Z]?", q) for q in t.split("/")) if m]
        if kinds and len(kinds) == t.count("/") + 1 and set(kinds) & wanted:       # ED-1/RG-1  EXHAUST/RETURN GRILLE: each its own
            airs = [air_of(q) for q in after(w, tall).split("/")]
            if len(airs) == len(kinds):
                for a, b in zip(kinds, airs):
                    if a in wanted and b:
                        said[a].add(b)
        elif t in wanted:
            air = air_of(after(w, tall))
            if air:
                said[t].add(air)
        elif t == "FIRST":
            rest = after(w, tall)
            if re.match(r"(FIGURE|DIMENSION|NUMBER|SIZE)\b.*\b(WIDTH|PLAN SIZE|SIDE SHOWN|PLAN DIMENSION|PLAN VIEW)\b", rest):
                said[ORDER].add("width first")
            elif re.match(r"(FIGURE|DIMENSION|NUMBER|SIZE)\b.*\b(DEPTH|HEIGHT)\b", rest):
                said[ORDER].add("depth first")


# ── the rows ───────────────────────────────────────────────────────────────

RECORD = "model3d_lines"
#: how far (inches on the job) two sheets may draw one pipe apart
TWICE_IN = 3.0
ELECTRIC_WHY = "the app does not read electrical plans yet"         # as lib.plan_electric_sheets.NOT_YET says it
MAYBE_WHY = "it may show electric, and the app does not read electrical plans yet"
LIGHTING_WHY = "this is a lighting plan: it shows lights and switches, not where the electric runs"
NOT_READ_WHY = "its lines could not be read"


def of_sheet(page: Any, pg: Any, mechanical: bool, marks: Sequence[dict], k: Optional[float]) -> Dict[str, Any]:
    """What one open plan draws sideways, on its own sheet's points. A failure is a sheet without lines, and says so."""
    try:
        ink = Ink(page, pg)
        return dict(_ducts(page, marks, k, ink) if mechanical else sprinkler(page, marks, ink), failed=False)
    except Exception as e:
        log.exception("sideways lines not read: %r", e)
        return {"lines": [], "heads": [], "unread": [], "orders": [], "why": f"its lines could not be read ({type(e).__name__})", "failed": True}


def level_of(floor: str) -> str:
    """The 3D model's word for a floor of a trade's sheet: "5" -> FLOOR_5, "cellar" -> CELLAR."""
    f = str(floor)
    return f"FLOOR_{f}" if f.isdigit() else {"subcellar": "SUB_CELLAR", "subbasement": "SUB_BASEMENT"}.get(f, re.sub(r"\W+", "_", f).upper())


def _row(track: str, sh: Dict[str, Any], floors: Sequence[str], arch: Optional[str], trade: str) -> Dict[str, Any]:
    levels = [level_of(f) for f in floors]
    return {"record_type": RECORD, "track": track, "level": levels[0] if levels else None, "levels": levels, "sheet": sh.get("sheet"), "sheet_title": sh.get("title"),
            "file_name": sh.get("file_name"), "page_id": sh.get("page_id"), "arch_page_id": arch, "frame": "arch_page_pt", "trade": trade, "lines": [], "heads": [],
            "size_order": None, "registration": None, "unread": 0, "unread_said": None, "beyond": 0, "notes": [], "why_none": None, "not_read": False}


#: a floor of the sheet's title that none of its plans is titled for
NOT_FOUND = "the sheet's title names this floor, and no plan titled for it was found on the sheet"


def placed(reg: Dict[str, Any]) -> Dict[str, Any]:
    """The line-up a row's places were made with, so that who shows them can check it: the measures the shared floors of every line-up are
    read from, its error in inches on the job, and as `matrix` [a, b, c, d, e, f] what it does to a point of the sheet: x' = a x + c y + e, y' = b x + d y + f."""
    from lib.plan_stacks import to_arch
    o, x, y = to_arch(0.0, 0.0, reg), to_arch(1.0, 0.0, reg), to_arch(0.0, 1.0, reg)
    m = [x[0] - o[0], x[1] - o[1], y[0] - o[0], y[1] - o[1], o[0], o[1]]
    return dict({k: v for k, v in reg.items() if k not in ("parts", "area")}, matrix=[round(v, 6) for v in m])


def _with_what_joins(here, lines: Sequence[dict]):
    """`here`, and True as well for the lines that join on to those it holds, as far as they go: the part of a sheet a line-up speaks of ends at the last wall
    both sheets draw, and the pipes of an open garage go on beyond it. Never for a place that is on another plan (`here` says False, not None)."""
    ends = [[tuple(p) for p in q["pts"]] for q in lines]
    says = [[here(p) for p in pts] for pts in ends]
    held = {i for i, v in enumerate(says) if all(v)}
    left = {i for i, v in enumerate(says) if i not in held and not any(x is False for x in v)}
    if not held or not left:
        return here
    more: List[Tuple[Pt, Pt]] = []
    new = [e for i in held for e in zip(ends[i], ends[i][1:])]
    while new and left:
        near, tips = _Grid(new), {p for e in new for p in e}
        got = {i for i in left if any(near.near(p, JOIN_PT) for p in (ends[i][0], ends[i][-1])) or any(_Grid([e]).near(p, JOIN_PT) for e in zip(ends[i], ends[i][1:]) for p in tips)}
        left -= got
        new = [e for i in got for e in zip(ends[i], ends[i][1:])]
        more += new
    if not more:
        return here
    on = _Grid(more)
    return lambda p: here(p) or (here(p) is None and bool(on.near(tuple(p[:2]), JOIN_PT)))


# ── what a plan's title says it is ─────────────────────────────────────────
#
# A plan is PROVEN to be the floor's plan of the new work when every word of its title is known. A word that is not known can only lead to a sentence:
# never to a second plan drawn over the first, and never to a reason that may not be true.

_DEMO = re.compile(r"\bDEMO(?:LITIONS?|S)?\b")
_REMOVAL = re.compile(r"\bREMOVALS?\b")
#: taking smoke, air, heat or grease out of a building is new work: "SMOKE REMOVAL PLAN"
_GOES_OUT = r"(?:SMOKE|AIR|HEAT|FUMES?|DUST|GREASE|ODOU?RS?|CO|CARBON\s+MONOXIDE)"
_NO_REMOVAL = re.compile(rf"\b{_GOES_OUT}(?:\s*(?:&|/|,|\bAND\b)\s*{_GOES_OUT})*[\s-]+REMOVALS?\b"
                         rf"|\bREMOVALS?\s+OF\s+(?:THE\s+)?{_GOES_OUT}(?:\s*(?:&|/|,|\bAND\b)\s*{_GOES_OUT})*\b(?=\s*(?:$|[-,.;:()]|(?:HVAC|MECH[A-Z]*|FLOOR|FL|PLANS?)\b))")
_GONE = re.compile(r"\b(?:DEMOLISH(?:ED|ES|ING)?|REMOV(?:E|ED|ES|ING))\b")
_NEW = re.compile(r"\bNEW\b(?!\s+(?:YORK|LOTS)\b)|\bPROPOSED\b|\bCONSTRUCTION\b")
_NOT_BUILT = re.compile(r"\bNOT\s+FOR\s+CONSTRUCTION\b")
#: "AFTER DEMOLITION", "NO REMOVALS": what the plan does not show
_WITHOUT = re.compile(r"\b(?:AFTER|POST|NO|WITHOUT|EXCLUDING|EXCLUDES)[\s-]+(?:THE\s+)?(?:DEMO(?:LITIONS?|S)?|REMOVALS?)\b")
#: beside DEMOLITION or REMOVALS, in the same clause: a remark on what the plan shows as well, and not what the plan is
_REMARK = frozenset("SHOWN DASHED DASH INDICATED NOTED INCLUDING INCLUDES INCL".split())
_ONE_OF_SOME = re.compile(r"\bALTERNATIVE\b|\bALTERNATE\b(?!\s+FL)|\bALT\.?\s*(?:NO\.?|#)\s*\d|\b(?:OPTION|SCHEME)\s+(?:[A-Z]|\d{1,2})\b")
IS = {"demolition": "a demolition plan", "existing": "the plan of the existing building", "alternate": "an alternate plan", "mixed": "a plan of new work and of work to be taken out"}
DEMOLITION_WHY = "it is a demolition plan: what it draws is taken out"
MAYBE_DEMOLITION_WHY = "its title speaks of demolition or removal, and the app cannot tell whether new work is drawn on it"

#: the words of a title that is the plan of a floor's new work and nothing else. CLOSED: the level, the trade, what the trade draws, PLAN, and what only says that
#: it is to be built. "ALT" is none of them: an alternate, or the kind of job ("ALT-1")
_KNOWN = frozenset("""FLOOR FLOORS FL FLR FLRS FLS LEVEL LEVELS LVL LVLS ROOF BULKHEAD BULKHEADS CELLAR SUBCELLAR SUB BASEMENT MEZZANINE MEZZ PENTHOUSE PH GROUND MAIN
    TOP LOWER UPPER TYPICAL TYP AND THRU THROUGH TO OF THE AT ON FOR WITH OVERALL PLAN PLANS PLN DRAWING DRAWINGS LAYOUT LAYOUTS SYSTEM SYSTEMS WORK NEW PROPOSED
    CONSTRUCTION ALTERATION ALTERATIONS RENOVATION RENOVATIONS HVAC MECHANICAL MECH HEATING HEAT COOLING VENTILATION VENTILATING AIR CONDITIONING AC DUCT DUCTS DUCTWORK
    PIPING PIPE PIPES HYDRONIC REFRIGERANT CONDENSATE CONDENSER CHILLED HOT WATER STEAM GAS EXHAUST SUPPLY RETURN SMOKE REMOVAL REMOVALS SPRINKLER SPRINKLERS
    STANDPIPE STANDPIPES FIRE PROTECTION SUPPRESSION AUTOMATIC""".split())
#: what of a trade a plan is for. A plan of the pipes is no second plan of the ducts, nor is one of the smoke removal
_DRAWS = {**dict.fromkeys(("DUCT", "DUCTS", "DUCTWORK"), "ducts"), **dict.fromkeys("PIPING PIPE PIPES HYDRONIC REFRIGERANT CONDENSATE STEAM GAS".split(), "pipes"), "SMOKE": "smoke",
          "HEATING": "heating", "HEAT": "heating", "COOLING": "cooling", "VENTILATION": "ventilation", "VENTILATING": "ventilation", "EXHAUST": "exhaust", "SUPPLY": "supply",
          "RETURN": "return", "CONDITIONING": "cooling", "AC": "cooling", **dict.fromkeys(("HOT", "CHILLED", "CONDENSER", "WATER"), "pipes"), "SPRINKLER": "sprinkler", "SPRINKLERS": "sprinkler", "STANDPIPE": "standpipe", "STANDPIPES": "standpipe"}
_TRADE_WORD = r"(?:HVAC|MECH(?:ANICAL)?|HEATING|COOLING|VENTILATION|AIR CONDITIONING|DUCT(?:S|WORK)?|SPRINKLERS?|FIRE PROTECTION)"
#: "HVAC AND PIPING PLAN" is the plan of the ducts too
_AND_MORE = re.compile(rf"\b{_TRADE_WORD}\s*(?:&|/|,|\+|\bAND\b|\bWITH\b)|(?:&|/|,|\+|\bAND\b|\bWITH\b)\s*{_TRADE_WORD}\b")
#: "LEVELS 1, 2 & 3"
_FLOOR_NOS = re.compile(r"\b(?:LEVELS?|LVLS?|FLOORS?|FLRS?|FLS?)\.?\s*\d{1,2}(?:\s*(?:,|&|/|\+|-|\b(?:AND|TO|THRU|THROUGH)\b)+\s*\d{1,2})*\b")


def _clean(title: Any) -> str:
    return re.sub(r"\s+", " ", re.sub(r"\bA/C\b", "AC", re.sub(r"[\u2010-\u2015\u2212]", "-", str(title or "").upper()))).strip()


def work_of(title: Any) -> Optional[str]:
    """What a title says a plan is, when that is not simply the new work: "demolition" (and nothing else), "maybe demolition", "mixed" (new work, and work to be taken
    out), "alternate" or "existing"; else None."""
    from lib.plan_clash_titles import other_work
    t = TI.less_the_rest(TI.SEE.sub(" ", _clean(title)))
    left = _WITHOUT.sub(" ", _NO_REMOVAL.sub(" ", t))
    noun = lambda c: bool(_DEMO.search(c) or _REMOVAL.search(c))                                                       # noqa: E731
    if noun(left):
        if _NEW.search(_NOT_BUILT.sub(" ", left)):
            return "mixed"
        if not any(noun(c) and not _REMARK & set(re.findall(r"[A-Z]+", c)) for c in re.split(r"[()\[\],;:]|\s-+\s", left)):
            return "mixed"
        odd = [w for w in _unknown(_NOT_BUILT.sub(" ", left)) if w not in _REMARK and w not in ("BE", "ITEMS", "REMAIN") and not re.search(rf"^(?:EXIST(?:ING)?|EXST)$|{_DEMO.pattern}|{_GONE.pattern}", w)]
        return "maybe demolition" if odd or not _DEMO.search(left) and re.search(r"\b(?:SMOKE|FUMES?)\b", left) else "demolition"
    if _ONE_OF_SOME.search(t):
        return "alternate"
    return "mixed" if _GONE.search(t) else other_work(t)


_NTH = {"ONE": "1", "TWO": "2", "THREE": "3", "FOUR": "4", "I": "1", "II": "2", "III": "3", "IV": "4"}


def _area_of(t: str) -> Dict[str, str]:
    """The part of the floor a title says its plan is of: {"AREA": "A"}, {"PART OF 2": "1"}, {"SIDE": "EAST"}, {"SOME": "PART"} where it does not say which; {} of
    a whole floor."""
    t = TI.less_the_rest(t)
    out = {m[1].replace("BLDG", "BUILDING") if m[1] else f"PART OF {m[4]}": _NTH.get(m[2] or "", m[2] or m[3]) for m in TI.AREA_NO.finditer(t)}
    for m in TI.AREA_SIDE.finditer(t):
        out["WING" if m[2] == "WING" else "SIDE"] = re.sub(r"[\s-]", "", m[1] or m[3])
    if TI.PARTLY.search(TI.AREA_SIDE.sub(" ", TI.AREA_NO.sub(" ", t))):
        out["SOME"] = "PART"
    return out


def _apart_from(a: Dict[str, str], b: Dict[str, str]) -> bool:
    """Whether two parts of a floor are proven to be two."""
    return any(a[k] != b[k] and (k != "SIDE" or any(x in a[k] and y in b[k] for x, y in (("NORTH", "SOUTH"), ("SOUTH", "NORTH"), ("EAST", "WEST"), ("WEST", "EAST"))))
               for k in a.keys() & b.keys())


_WORD = re.compile(r"\d+(?:ST|ND|RD|TH)\b|(\d+)|[A-Z]+|[^\s\-,.;:&/()\[\]'\"#+|_]")


def _unknown(title: Any) -> List[str]:
    """The words of a title that are not known, in its order. An ordinal is known, a number that is a floor's, the part of the floor, and what else is drawn on
    the sheet ("AND DETAILS")."""
    from lib import plan_floor_phrase as PHRASE
    t = _clean(title)
    floors = {*TI.floors_said(t), *(n for m in _FLOOR_NOS.finditer(t) for n in re.findall(r"\d+", m[0]))}
    t = _NO_REMOVAL.sub(" ", TI.less_the_part(TI.less_the_rest(t)))
    t = re.sub(r"\bT\.?\s?O\.?(?=\s*BULKHEAD)|(?<=\d)\s+(?=(?:ST|ND|RD|TH)\b)", "", t)
    out = []
    for m in _WORD.finditer(t):
        w = m.group(0)
        if not (re.match(r"\d+[A-Z]", w) or m[1] and str(int(w)) in {str(int(f)) for f in floors if f.isdigit()} or w in _KNOWN or w in PHRASE.WRITTEN or w in PHRASE.TENS):
            out.append(w)
    return out


def _as_lettered(title: str, words: Sequence[str]) -> List[str]:
    """These words of a title as they stand in it, those beside each other as one: ["N", "I", "C"] of "HVAC PLAN (N.I.C.)" is ["N.I.C."]."""
    out: List[List[int]] = []
    left = list(words)
    for m in _WORD.finditer(title):
        if m[0] not in left:
            continue
        left.remove(m[0])
        if out and re.fullmatch(r"[\s.\-/&']*", title[out[-1][1]:m.start()]):
            out[-1][1] = m.end()
        else:
            out.append([m.start(), m.end()])
    return [title[a:b] + ("." if re.fullmatch(r"(?:[A-Z]\.)+[A-Z]", title[a:b]) and title[b:b + 1] == "." else "") for a, b in out]


#: what says of a plan that it may not count
_MAY_NOT_COUNT = re.compile(r"\bVOID(?:ED)?\b|\bSUPER[SC]EDED\b|\bN\.\s?I\.\s?C\b\.?|\bNIC\b|\bNOT\s+IN\s+(?:THE\s+)?CONTRACT\b|\bNOT\s+FOR\s+CONSTRUCTION\b|\bTEMP(?:ORARY)?\b|\bALT\b\.?"
                            r"|\bOBSOLETE\b|\bCANCELL?ED\b|\bDELETED\b|\bWITHDRAWN\b|\bPRELIMINARY\b|\bDRAFT\b|\b(?:FOR\s+)?REFERENCE\s+ONLY\b|\bNOT\s+USED\b|\b(?:SEE|REFER\s+TO)\b[^()\[\]]*")


def _odd_said(title: str, odd: Sequence[str]) -> List[str]:
    """What a title says that the app does not know, or that may mean that the plan does not count, as it is lettered."""
    known = [m[0] for m in _MAY_NOT_COUNT.finditer(title)]
    left = list(odd)
    for k in known:
        for w in (m[0] for m in _WORD.finditer(k)):
            if w in left:
                left.remove(w)
    return known + _as_lettered(_MAY_NOT_COUNT.sub(lambda m: "|" * len(m[0]), title), left)


def rows(track: str, sheets: Sequence[dict], runs: Dict[str, dict], page_of: Dict[str, str], scales: Dict[str, float], here, legend: Optional[Dict[str, str]] = None,
         arch: Optional[Dict[str, dict]] = None) -> List[Dict[str, Any]]:
    """The stored rows of one set: for each mechanical and sprinkler sheet one for each architect's plan its floors stand on. `sheets`, with their line-up: what
    lib.plan_sleeve_ducts.read_sheets keeps; `runs`: {page id: of_sheet's}; `page_of`: {floor: the architect's page}; `here(sheet, page)`: a function that says
    whether a place of the sheet is drawn on that architect's plan; `arch`: {page id: the architect's page}, for what its title says."""
    from lib.plan_stacks import to_arch
    from lib.plan_lineup import scale_of
    out: List[Dict[str, Any]] = []
    every = []
    for sh in sheets:
        got = runs.get(sh["page_id"])
        if not (got or {}).get("plans"):
            every.append((sh, got, page_of, scales, here, None))
            continue
        for q in got["plans"]:                                           # a sheet of several plans: each by itself, and nothing of it is another's
            every.append((dict(sh, floors=q["floors"], regs=q["regs"], why_not=q["why_not"]), q["run"], q["page_of"], q["scales"], lambda _sh, _pid: lambda _p: True, q))
        left = [f for f in sh["floors"] if not any(f in q["floors"] for q in got["plans"])]
        if left:                                                         # its title names more floors than plans were found on it
            every.append((dict(sh, floors=left, regs={}, why_not=NOT_FOUND), {"lines": [], "failed": False}, {}, {}, lambda _sh, _pid: lambda _p: True, None))
    ppis = dict(scales)
    for sh, got, page_of, scales, here, plan in every:
        ppis.update(scales)
        by: Dict[Optional[str], List[str]] = defaultdict(list)
        for f in sh["floors"]:
            by[page_of.get(f)].append(f)
        for on_page, floors in (by or {None: []}).items():
            row = _row(track, sh, floors, None if str(on_page).startswith("none:") else on_page, sh["trade"])
            if plan:                                                     # which plan of the sheet, and which of the architect's
                row.update(plan_title=plan["title"], plan_box=plan["box"] and [round(v, 1) for v in plan["box"]], arch_box=plan["view"].get(on_page))
            out.append(row)
            reg = sh["regs"].get(on_page or "") or {}
            ppi = scales.get(on_page or "")
            why = sh.get("why_not")
            if why:
                row["not_read"] = plan["failed"] if plan else got is None
            elif not on_page or not reg:
                why = "no architect's plan of this floor could be used"
            elif not reg.get("usable"):
                why = str(reg.get("refused") or "; ".join(reg.get("why_not") or ()) or "it could not be lined up with the architect's plan")
            elif not ppi:
                why = "the scale of the architect's plan was not read"
            elif got is None or got["failed"]:
                why, row["not_read"] = (got or {}).get("why") or "its lines were not read", True
            if why:
                row["why_none"] = why
                continue
            done = with_legend(got, legend) if sh["trade"] == "mechanical" else got
            on, s = _with_what_joins(here(sh, on_page), done["lines"]), scale_of(reg)
            put = lambda p: [round(v, 2) for v in to_arch(p[0], p[1], reg)]                                         # noqa: E731
            row["registration"] = placed(reg)
            theirs = (arch or {}).get(str(on_page)) or {}
            if work_of((plan or {}).get("arch_titles", {}).get(on_page) or theirs.get("sheet_title")) == "existing":
                row["work_said"] = f"It is laid on {theirs.get('sheet_number') or 'a sheet without a number'}, the plan of the existing building: this set has no other plan of the floor to lay it on."
            of: Dict[Tuple[str, ...], Dict[str, Any]] = {tuple(floors): row}
            row["beyond"], elsewhere = got.get("beyond", 0), Counter()
            for q in map(dict, done["lines"]):
                says = [on(p) for p in q["pts"]]
                if any(says) and not any(v is False for v in says):      # one that begins on the plan and goes on past its edge is the plan's
                    said = q.pop("floors", None)
                    if said and not {str(f) for f in said} & set(sh["floors"]):                            # it names floors of the riser, and none of this plan
                        elsewhere[tuple(said)] += 1
                        said = None
                    mine = tuple(f for f in floors if not said or f.isdigit() and int(f) in said)          # an offset that a typical plan notes for one floor
                    if not mine:
                        continue
                    if mine not in of:
                        of[mine] = dict(_row(track, sh, mine, on_page, sh["trade"]), size_order=done.get("size_order"), registration=row["registration"],
                                        **{k: row[k] for k in ("plan_title", "plan_box", "arch_box", "work_said") if k in row})
                        out.append(of[mine])
                    of[mine]["lines"].append(dict(q, pts=[put(p) for p in q["pts"]], width_pt=round(q["width_pt"] * s, 2) if q["width_pt"] else None))
                elif not says or says[0] is None or any(says):
                    row["beyond"] += 1
            row["notes"] = [f"{n} duct{'s are' if n > 1 else ' is'} drawn on this plan with a note for floor{'s' if len(f) > 1 else ''} {', '.join(map(str, f))}, which this plan does not name: shown on the floor it is drawn on"
                            for f, n in elsewhere.items()]
            if row["beyond"]:
                row["notes"].append(f"{row['beyond']} line{'s' if row['beyond'] > 1 else ''} on this sheet {'stand' if row['beyond'] > 1 else 'stands'} outside this plan and {'are' if row['beyond'] > 1 else 'is'} not drawn")
            row["heads"] = [dict(zip("xy", put((h["x"], h["y"])))) for h in done.get("heads") or () if on((h["x"], h["y"]))]
            row["size_order"] = done.get("size_order")
            row["unread"] = sum(1 for p in done["unread"] if on(p))
            if row["unread"]:
                row["unread_said"] = f"{row['unread']} line{'s' if row['unread'] > 1 else ''} on this sheet could not be told apart"
            if not row["lines"]:
                if len(of) == 1:
                    row["why_none"] = done["why"] or "none of its lines is drawn on this floor's plan"
                else:                                                    # every line of a typical plan is noted for one of its floors
                    left = [f for f in floors if not any(f in m for m in of if m != tuple(floors))]
                    if left:
                        row.update(level=level_of(left[0]), levels=[level_of(f) for f in left], why_none="every line on this plan is noted for another floor")
                    else:
                        first = next(r for m, r in of.items() if m != tuple(floors))
                        first.update({k: row[k] for k in ("heads", "unread", "unread_said", "beyond", "notes")})
                        out.remove(row)
    _instead(out, ppis)
    _once(out, ppis)
    return out


def unread(track: str, sheets: Sequence[dict]) -> List[Dict[str, Any]]:
    """The rows of sheets whose lines could not be kept this time."""
    return [dict(_row(track, sh, sh["floors"], None, sh["trade"]), why_none=NOT_READ_WHY, not_read=True) for sh in sheets]


def proven(title: Any) -> bool:
    """Whether a title is, word for word, the one of a floor's plan of the new work."""
    return not work_of(title) and not _unknown(title) and not _REMOVAL.search(_NO_REMOVAL.sub(" ", TI.less_the_rest(_clean(title))))


class _Said:
    """What the titles say of the plan of one row: its own title, and the sheet's for what no plan on it says of itself."""

    def __init__(self, r: Dict[str, Any], out: Sequence[Dict[str, Any]]):
        own, sheet = r.get("plan_title"), r["sheet_title"]
        others = {o.get("plan_title") for o in out if o["page_id"] == r["page_id"]} - {None}
        self.title = _clean(own or sheet)
        self.kind, self.new = work_of(own if own else sheet), bool(_NEW.search(_NOT_BUILT.sub(" ", _clean(own))))
        # a word in the sheet's title is of every plan on it, unless one of them has it in its own, or this one says that it is new work
        if own and not self.kind and not self.new and not any(work_of(t) for t in others):
            self.kind = work_of(sheet)
        self.odd, self.of_the_sheet = _unknown(own or sheet) if not self.kind else [], False
        if own and not self.kind and not self.odd:
            told = {w for t in others for w in re.findall(r"[A-Z0-9]+", _clean(t))}
            self.odd = [w for w in _unknown(sheet) if w not in told] if not self.new and not work_of(sheet) else []
            self.of_the_sheet = True
        #: what else is said of a plan that is drawn: [(whose title says it, what, whether the plan may not count for it)]
        whose = lambda s: "the sheet's title" if s else "its title"                                                    # noqa: E731
        odd = _odd_said(_clean(sheet) if self.of_the_sheet else self.title, self.odd)[:5] if self.odd else []
        self.why = f"{whose(self.of_the_sheet)} also says \"{', '.join(odd)}\"" if odd else None
        told: Dict[str, Tuple[str, str, bool]] = {w: (whose(self.of_the_sheet), w, True) for w in odd}
        of_others = " ".join(_clean(t) for t in others if t != own)
        for t, s in ((self.title, False), (_clean(sheet), True)) if own else ((self.title, False),):
            for w, bad in [(w, True) for w in _odd_said(t, ())] + [(w, False) for w in TI.besides(t)]:
                if not (s and w in of_others) and not (self.kind == "alternate" and w.startswith("ALT")):
                    told.setdefault(w, (whose(s), w, bad))
        self.told = list(told.values())
        self.area = _area_of(self.title)
        self.plain = not self.kind and not self.odd and proven(self.title)
        alone = TI.less_the_rest(self.title)
        out_of = " ".join(m[0] for m in _NO_REMOVAL.finditer(alone))
        self.draws = {v for w, v in _DRAWS.items() if re.search(rf"\b{w}\b", _NO_REMOVAL.sub(" ", alone))}
        if out_of:
            self.draws.add("smoke" if re.search(r"SMOKE|FUME", out_of) else "exhaust")
        if {"heating", "ventilation", "cooling"} <= self.draws:          # HVAC, written out
            self.draws -= {"heating", "ventilation", "cooling"}
        if self.draws and _AND_MORE.search(alone):
            self.draws.add("all")
        self.pipes = r["trade"] == "mechanical" and self.draws == {"pipes"}

    def beats(self, o: "_Said") -> bool:
        """Whether this one is proven to be the floor's plan and the other is not, or shows only a part of what this one shows."""
        return self.plain and not self.area and (not o.plain or bool(o.area))

    def beside(self, o: "_Said") -> Optional[str]:
        """Of two plans of one floor that both count: "" where nothing need be said (two parts of the floor, the ducts and the pipes), else what the other one is
        for; None where they are two plans of the same."""
        if _apart_from(self.area, o.area):
            return ""
        if not self.plain or not o.plain or self.draws == o.draws:
            return None
        if self.pipes != o.pipes and "pipes" not in self.draws & o.draws:
            return ""
        return " and ".join(sorted(o.draws - {"all"})).replace("smoke", "smoke removal") or "the other ducts"


def _instead(out: List[Dict[str, Any]], scales: Dict[str, float]) -> None:
    """TWO PLANS OF ONE TRADE THAT SHOW THE SAME FLOOR ARE NEVER BOTH DRAWN IN SILENCE: that is a building with its pipes twice. The one that is proven to be the
    floor's plan of the new work is drawn, and the other says why it is not; where none is, or more than one, neither is drawn. Two parts of a floor, and its ducts
    and its pipes, are not two plans of the same. A demolition plan is never drawn; what is titled as anything else but the new work is drawn only where it is
    alone, and its lines say it."""
    none = lambda: dict(lines=[], heads=[], unread=0, unread_said=None, beyond=0, notes=[])                          # noqa: E731
    which = lambda r: (r["page_id"], r.get("plan_title"))                                                            # noqa: E731
    name = lambda r: (r["sheet"] or "a sheet without a number") + (f" (\"{r['plan_title']}\")" if r.get("plan_title") else "")       # noqa: E731
    say = {id(r): _Said(r, out) for r in out}
    every, drawn = list(out), {id(r): bool(r["lines"]) for r in out}
    for r in every:
        if say[id(r)].kind in ("demolition", "maybe demolition"):
            r.update(none(), why_none=DEMOLITION_WHY if say[id(r)].kind == "demolition" else MAYBE_DEMOLITION_WHY, not_read=False)
    stand = [r for r in every if say[id(r)].kind not in ("demolition", "maybe demolition") and r.get("why_none") != NOT_FOUND]

    def rivals(r, lv):
        return [o for o in stand if which(o) != which(r) and o["trade"] == r["trade"] and lv in o["levels"] and say[id(r)].beside(say[id(o)]) is None]

    at = {id(r): i for i, r in enumerate(stand)}
    same: Dict[Tuple[int, int], bool] = {}

    def alike(a, b) -> bool:
        """Whether two sheets draw the very same lines."""
        k = (min(id(a), id(b)), max(id(a), id(b)))
        if k not in same:
            same[k] = drawn[id(a)] and drawn[id(b)] and a["arch_page_id"] == b["arch_page_id"] and all(_twice(x, [y], scales) == len(lines[id(x)]) for x, y in ((a, b), (b, a)))
        return same[k]
    lines = {id(r): r["lines"] for r in every}
    done: List[Tuple[Dict[str, Any], Dict[str, str], List[str]]] = []
    for i, r in enumerate(stand):
        me = say[id(r)]
        because = lambda: f"it is titled as {IS[me.kind]}" if me.kind else me.why or "it shows only a part of the floor"                                   # noqa: E731
        if not drawn[id(r)]:
            continue
        why, more = {}, []
        for lv in r["levels"]:
            others = rivals(r, lv)
            over = next((o for o in others if say[id(o)].beats(me) and (drawn[id(o)] or not me.plain)), None)
            ties = [o for o in others if o is not over and not me.beats(say[id(o)])]
            if over and not any(not say[id(o)].beats(say[id(over)]) and not say[id(over)].beats(say[id(o)]) and drawn[id(o)] and not alike(over, o) for o in rivals(over, lv)):
                why[lv] = f"{because()}, and {name(over) if over['page_id'] == r['page_id'] else over['sheet'] or 'another sheet'} is the plan of this floor"
                continue
            both = ([over] if over else []) + [o for o in ties if drawn[id(o)]]
            if both and not over and all(alike(r, o) for o in both):
                if any(at[id(o)] < i for o in both):
                    why[lv] = TWICE_WHY if any(at[id(o)] < i and o["page_id"] != r["page_id"] for o in both) else TWICE_HERE_WHY
            elif both:
                each = list(dict.fromkeys(name(o) for o in [r] + both))
                n = len(each)
                why[lv] = f"{n} plans show this floor ({' and '.join(each)}) and the app cannot tell which one counts" if n > 1 else \
                    f"two sheets show this floor, both numbered {each[0]}, and the app cannot tell which one counts"
            elif ties:
                more.append(f"{name(ties[0])} is titled for this floor too, nothing was drawn from it, and the app cannot tell which one counts.")
        for lv in r["levels"]:
            for o in stand:
                what = me.beside(say[id(o)]) if which(o) != which(r) and o["trade"] == r["trade"] and lv in o["levels"] and drawn[id(o)] else None
                if what:
                    more.append(f"{name(o)} shows this floor too, for {what}: a duct or a pipe may be drawn on both.")
        if me.area and not any(which(o) != which(r) and o["trade"] == r["trade"] and drawn[id(o)] and set(o["levels"]) & set(r["levels"]) and _apart_from(me.area, say[id(o)].area) for o in stand):
            more.insert(0, f"By its title {r['sheet'] or 'this sheet'} shows only a part of the floor.")
        for whose, bad in dict.fromkeys((s, b) for s, _w, b in me.told):
            more.insert(0, f"{r['sheet'] or 'This sheet'}: {whose} also says \"{', '.join(w for s, w, b in me.told if (s, b) == (whose, bad))}\".{' Check that this plan counts.' if bad else ''}")
        done.append((r, why, list(dict.fromkeys(more))))
    for r, why, more in done:
        me = say[id(r)]
        left = [lv for lv in r["levels"] if lv not in why]
        for text in dict.fromkeys(why.values()):
            of = [lv for lv in r["levels"] if why.get(lv) == text]
            if left:
                out.append({**r, **none(), "levels": of, "level": of[0], "why_none": text})
            else:
                r.update(none(), levels=of, level=of[0], why_none=text) if text is next(iter(why.values())) else out.append({**r, **none(), "levels": of, "level": of[0], "why_none": text})
        if left:
            if me.kind == "mixed":
                more.insert(0, f"By its title {r['sheet'] or 'this sheet'} also shows work to be taken out: some of what is drawn may not stay.")
            elif me.kind:
                more.insert(0, f"{r['sheet'] or 'This sheet'} is titled as {IS[me.kind]}: it may not show what will be built.")
            r.update(levels=left, level=left[0])
            if more:
                r["work_said"] = " ".join(more + ([r["work_said"]] if r.get("work_said") else []))


TWICE_WHY = "its lines are drawn on another sheet of the same floor, and are shown from there"
TWICE_HERE_WHY = "its lines are drawn on another plan of the same floor on this sheet, and are shown from there"


def _twice(r: Dict[str, Any], others: Sequence[Dict[str, Any]], scales: Dict[str, float]) -> int:
    """How many of a row's lines the others draw as well."""
    return len(r["lines"]) - len(_only(r, others, scales))


def _only(r: Dict[str, Any], others: Sequence[Dict[str, Any]], scales: Dict[str, float]) -> List[dict]:
    """The lines of a row that none of the others draws."""
    reach = TWICE_IN * (scales.get(r["arch_page_id"] or "") or 0.0)
    if not reach or not others:
        return r["lines"]
    shown = _Grid([(tuple(a), tuple(b)) for o in others for q in o["lines"] for a, b in zip(q["pts"], q["pts"][1:])])

    def twice(q) -> bool:
        for a, b in zip(q["pts"], q["pts"][1:]):
            n = max(2, int(math.dist(a, b) / 12.0))
            u = _unit(a, b)
            for t in range(n + 1):
                p = _at(a, b, math.dist(a, b) * t / n)
                if not any(abs(u[0] * v[0] + u[1] * v[1]) > 0.98 for v in (_unit(*shown.s[k]) for k in shown.near(p, reach))):
                    return False
        return True
    return [q for q in r["lines"] if not twice(q)]


def _once(out: List[Dict[str, Any]], scales: Dict[str, float]) -> None:
    """Two sheets of one floor may draw the same pipe: the sheet that is for fewer floors leaves out what the other shows on all of them."""
    for i, r in enumerate(out):
        reach = TWICE_IN * (scales.get(r["arch_page_id"] or "") or 0.0)
        others = [o for j, o in enumerate(out) if j != i and o["trade"] == r["trade"] and o["arch_page_id"] == r["arch_page_id"] and set(r["levels"]) <= set(o["levels"])
                  and (len(o["levels"]) > len(r["levels"]) or j < i)]
        if not reach or not r["lines"] or not others:
            continue
        r["lines"] = _only(r, others, scales)
        r["heads"] = [h for h in r["heads"] if not any(math.dist((h["x"], h["y"]), (g["x"], g["y"])) <= reach for o in others for g in o["heads"])]
        if not r["lines"]:
            r["why_none"] = TWICE_WHY if any(o["page_id"] != r["page_id"] for o in others) else TWICE_HERE_WHY


def other_rows(by_track: Sequence[Tuple[str, Sequence[dict]]], have: Sequence[dict]) -> List[Dict[str, Any]]:
    """The rows of the sheets nothing is read from: each electrical and lighting plan, the mechanical and sprinkler plans of a set of which no row came back, and
    those that are not read for what they are (lib.plan_sleeve_ducts.set_aside): none is left out without a word, and what an earlier reading kept of them stays (`kept`)."""
    from lib import plan_sleeve_ducts as DU
    out = []
    read = {r["track"] for r in have}
    for track, pages in by_track:
        for p, why in _electric(pages):
            sh = {"sheet": p.get("sheet_number"), "title": p.get("sheet_title"), "file_name": p.get("file_name"), "page_id": str(p.get("page_id"))}
            title = re.sub(r"\bREFLECTED CEILING PLANS?\b( AND\b)?", " ", str(p.get("sheet_title") or "").upper())
            out.append(dict(_row(track, sh, DU._floors_said(title), None, "electrical"), why_none=why))
        of = lambda s: _row(track, {"sheet": s["sheet"], "title": s["title"], "file_name": s["ref"].get("file_name"), "page_id": s["page_id"]}, s["floors"], None, s["trade"])      # noqa: E731
        if track not in read:
            out += [dict(of(s), why_none=NOT_READ_WHY, not_read=True) for s in DU.trade_sheets(pages)]
        out += [dict(of(s), why_none=why) for s, why in DU.set_aside(pages) if why]
    return out


_NO_ELECTRIC_PLAN = re.compile(r"\bENERGY\b|\bRISERS?\b|\bDIAGRAMS?\b|\bSCHEDULES?\b|\bNOTES?\b|\bDETAILS?\b|\bPLOT\b|\bLEGENDS?\b|\bCOVER\b|\bSITE\b|\bCALCULATIONS?\b|\bCOMPLIANCE\b")


def _electric(pages: Sequence[dict]) -> List[Tuple[dict, str]]:
    """Each plan of the lights or of the electric work, by whoever drew it (an architect letters his lighting plan A or E), or that may be one, and why nothing runs
    on it. What a sheet is is told in one place, for the sleeve drawing and for the 3D (lib.plan_electric_sheets)."""
    from lib import plan_electric_sheets as ES
    why = {"lighting": LIGHTING_WHY, "power": ELECTRIC_WHY, "maybe": MAYBE_WHY}
    return [(p, why[k]) for p in pages
            if (not _NO_ELECTRIC_PLAN.search(str(p.get("sheet_title") or "").upper()) or TI.plan_of_a_floor(p.get("sheet_title"))) and (k := ES.kind_of(p))]


def kept(new: Sequence[dict], old: Sequence[dict], pages: Iterable[str], failed: bool = False) -> List[Dict[str, Any]]:
    """What is stored of one reading: its rows, and in place of a sheet that could not be read this time (or of all, when the step `failed`) the rows that
    sheet had, as long as the sheet is still one of the set's pages."""
    here = {str(p) for p in pages}
    sheet = lambda r: (r.get("track"), str(r.get("page_id")))                                                        # noqa: E731
    had: Dict[Tuple, List[dict]] = defaultdict(list)
    for r in old:
        if r.get("record_type") == RECORD and not r.get("not_read") and str(r.get("page_id")) in here:
            had[sheet(r)].append({k: v for k, v in r.items() if k != "_id"})
    # of a sheet that draws several plans, the plan that was not read; of any other, and where the plans were not even told apart, the sheet
    mine = lambda r: [o for o in had.get(sheet(r), ()) if r.get("plan_title") in (None, o.get("plan_title"))]        # noqa: E731
    out = [r for r in new if not (r.get("not_read") and mine(r))]
    have = {sheet(r) for r in new}
    for k, rs in had.items():
        lost = [r for r in new if r.get("not_read") and sheet(r) == k]
        out += rs if failed and k not in have else [o for o in rs if any(r.get("plan_title") in (None, o.get("plan_title")) for r in lost)]
    return out


def looked(by_track: Sequence[Tuple[str, Sequence[dict]]], failed: bool = False) -> List[Dict[str, Any]]:
    """One row for each set: that this reading looked for these lines ("read"), or could not ("failed"), which sheets show electric, and which
    sheets of the ducts and sprinkler pipes name no plan of a floor (`aside`: {trade: [sheet]}). Without it nobody could tell
    a set that has none from one that was read before the app looked."""
    from lib import plan_electric_sheets as ES, plan_sleeve_ducts as DU

    def names(of, pages):
        try:
            return of(pages)
        except Exception:                           # a name less is said; no line is lost over it
            return {}

    def aside(pages):
        got: Dict[str, List[str]] = defaultdict(list)
        for s, why in DU.set_aside(pages):
            if not why:
                got[s["trade"]].append(str(s["sheet"] or s["title"] or "a sheet without a number"))
        return {k: list(dict.fromkeys(v)) for k, v in got.items()}
    return [dict(_row(track, {}, [], None, "looked"), looked="failed" if failed else "read", electric=names(ES.of_pages, pages), aside=names(aside, pages)) for track, pages in by_track]


__all__ = ["looked", "Ink", "sprinkler", "ducts", "with_legend", "legend_pages", "legend_of", "of_sheet", "rows", "unread", "other_rows", "kept", "size_of", "air_of", "RECORD"]
