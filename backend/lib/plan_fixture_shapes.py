"""TOILETS, BATHTUBS, SHOWERS AND THEIR DRAINS, read from the lines a plan draws them with.

    read(drawings, ppi) -> {"toilets": [...], "tubs": [...], "showers": [...], "drain_marks": [...], "rings": [...]}, all in the sheet's points

No layer, no colour and no block name is trusted: one office draws its fixtures on a layer of their own, the next prints a plan without any. What is
the same everywhere is the size and the make of the thing:
  - a TOILET is a closed oval 9 to 16 in wide and 12 to 21 in long, with a tank behind it that is as far to one side of the bowl's middle line as to the
    other, and a wall right behind the tank;
  - a BATHTUB is a closed basin 18 to 34 in wide and 40 to 68 in long; its drain is a small circle on the middle line near one end;
  - a SHOWER is a floor pan with a small circle in it to which slanted lines run;
  - a square of about a foot with a circle in its middle is the usual mark of a floor drain.
What does not fit is not one. A bowl with a wall behind it and no tank is given as such ("tank": False): it may hang on the wall, and the caller must ask.

Pure numpy: strokes in, plain data out."""
from __future__ import annotations

import math
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np

Pt = Tuple[float, float]

#: a bowl (inches), length over width, and how much of its box an oval fills
BOWL_W, BOWL_L, BOWL_LONG, BOWL_FILL = (9.0, 16.2), (12.0, 21.5), (1.07, 1.95), (0.70, 0.895)
#: half the width of a tank, how far its two halves may differ, how far behind the bowl it may reach
TANK_HALF, TANK_EVEN, TANK_REACH = (6.0, 12.8), 1.5, 15.0
#: and its front is no further behind the bowl than this
TANK_FRONT = 4.0
#: the square of a floor drain's mark (inches)
FD_SIDE = (7.0, 16.0)
#: a tank has a line this long right across the middle line
TANK_ACROSS = 11.0
#: from the front of the bowl to the wall behind the tank; and how far a wall may stand behind the tank's back
TOILET_DEPTH, WALL_GAP = (22.0, 35.0), 4.0
#: a wall's face is drawn at least this long, and over this much of the 16 in behind the toilet's middle
WALL_LONG, WALL_OVER = 26.0, 0.5
#: a tub's basin
BASIN_W, BASIN_L, BASIN_LONG = (17.0, 34.5), (40.0, 69.0), 1.45
#: how far (inches) the middle of a basin may wander from its long middle line: a car's window is wider on one side
BASIN_EVEN = 0.5
#: a drain's circle, how far from the middle line and from the basin's end it stands
DRAIN_D, DRAIN_OFF, DRAIN_END = (0.9, 4.6), 3.0, (1.5, 18.0)
#: a shower's floor
PAN = (28.0, 74.0)
SHOWER_DRAIN_D = (1.5, 6.5)
#: strokes whose ends are this near (inches) go on in one another, and turn no more than this (degrees) where others meet too
JOIN_IN, SMOOTH = 0.3, 42.0
#: a line that all but closes: the gap (inches), and its share of the whole line
GAP_IN, GAP_SHARE = 8.0, 0.08


# ── strokes ────────────────────────────────────────────────────────────────

def _bend(p0, p1, p2, p3, n: int = 6) -> List[Pt]:
    out = []
    for i in range(1, n + 1):
        t = i / n
        a, b, c, d = (1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t * t, t ** 3
        out.append((a * p0[0] + b * p1[0] + c * p2[0] + d * p3[0], a * p0[1] + b * p1[1] + c * p2[1] + d * p3[1]))
    return out


def polylines(drawings: Iterable[dict], longest: float) -> Tuple[List[np.ndarray], List[int]]:
    """(the stroked lines of a page as polylines, the pen of each), those no longer than `longest` points; a line drawn twice at one place is kept once."""
    out, pens, seen, pen = [], [], set(), {}
    for d in drawings:
        if d.get("width") is None and d.get("filled"):
            continue
        r = d.get("rect")
        if r and len(d["items"]) < 2 and max(r[2] - r[0], r[3] - r[1]) > longest:
            continue
        cur: List[Pt] = []
        runs: List[List[Pt]] = []
        for it in d["items"]:
            if it[0] not in ("l", "c"):
                continue
            a = it[1]
            if not cur or abs(cur[-1][0] - a[0]) > 1e-3 or abs(cur[-1][1] - a[1]) > 1e-3:
                if len(cur) > 1:
                    runs.append(cur)
                cur = [tuple(a)]
            cur += _bend(*it[1:5]) if it[0] == "c" else [tuple(it[2])]
        if len(cur) > 1:
            runs.append(cur)
        k = pen.setdefault((str(d.get("layer") or ""), d.get("colour")), len(pen))
        for q in runs:
            xs, ys = [float(p[0]) for p in q], [float(p[1]) for p in q]     # (a plain list: most lines have two points)
            x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
            if max(x1 - x0, y1 - y0) > longest or max(x1 - x0, y1 - y0) < 1e-3:
                continue
            e = sorted([(round(xs[0], 1), round(ys[0], 1)), (round(xs[-1], 1), round(ys[-1], 1))])
            key = (e[0], e[1], len(q), round(x0, 1), round(y0, 1), round(x1, 1), round(y1, 1))
            if key in seen:
                continue
            seen.add(key)
            out.append(np.array(q, float))
            pens.append(k)
    return out, pens


def segments(drawings: Iterable[dict]) -> np.ndarray:
    """Every straight stroke of a page, [x0, y0, x1, y1]: the long ones too."""
    out = [(*it[1], *it[2]) for d in drawings if not (d.get("width") is None and d.get("filled")) for it in d["items"] if it[0] == "l"]
    return np.array(out, float).reshape(-1, 4)


def _turn(a: np.ndarray, b: np.ndarray) -> float:
    """How many degrees a line turns that comes along `a` and goes on along `b`."""
    n = math.hypot(*a) * math.hypot(*b)
    return 180.0 if n <= 0 else math.degrees(math.acos(max(-1.0, min(1.0, float(a @ b) / n))))


def chains(lines: Sequence[np.ndarray], pens: Sequence[int], join: float) -> List[Tuple[np.ndarray, bool, int]]:
    """The lines put end to end: [(points, whether it closes, its pen)]. Two ends that meet alone are one line whatever the corner; where more meet, the pair that
    goes on straightest is, and only when it hardly turns."""
    from scipy.spatial import cKDTree
    out: List[Tuple[np.ndarray, bool, int]] = []
    open_ = []
    for i, a in enumerate(lines):
        if len(a) > 3 and math.dist(a[0], a[-1]) <= join:
            out.append((a, True, pens[i]))
        else:
            open_.append(i)
    if not open_:
        return out
    ends = np.array([lines[i][0 if e == 0 else -1] for i in open_ for e in (0, 1)])
    away = []                                                       # the way the line leaves its end, over about an inch
    for i in open_:
        a = lines[i]
        if len(a) == 2:
            away += [a[1] - a[0], a[0] - a[1]]
            continue
        for p in (a, a[::-1]):
            k = 1
            while k < len(p) - 1 and math.dist(p[0], p[k]) < 2 * join:
                k += 1
            away.append(p[k] - p[0])
    pairs = cKDTree(ends).query_pairs(join, output_type="ndarray").reshape(-1, 2)
    pen = np.array([pens[i] for i in open_])
    pairs = pairs[(pairs[:, 0] // 2 != pairs[:, 1] // 2) & (pen[pairs[:, 0] // 2] == pen[pairs[:, 1] // 2])]
    met = np.bincount(pairs.ravel(), minlength=len(ends)).tolist()
    way = np.array(away)
    way /= np.maximum(np.hypot(way[:, 0], way[:, 1]), 1e-9)[:, None]
    turn = np.degrees(np.arccos(np.clip(-(way[pairs[:, 0]] * way[pairs[:, 1]]).sum(1), -1.0, 1.0)))
    keep = np.flatnonzero(turn <= 125.0)
    keep = keep[np.lexsort((pairs[keep, 1], pairs[keep, 0], turn[keep]))]
    mate: Dict[int, int] = {}
    for t, (u, v) in zip(turn[keep].tolist(), pairs[keep].tolist()):
        if u in mate or v in mate:
            continue
        if t <= SMOOTH or (met[u] == met[v] == 1 and t <= 125.0):
            mate[u], mate[v] = v, u
    used = set()
    for s in range(len(open_)):
        if s in used:
            continue
        # back to one end of the chain, or round it
        e, seen = 2 * s, {s}
        while e in mate and mate[e] // 2 not in seen:
            e = mate[e] ^ 1
            seen.add(e // 2)
        first, at = e, e
        pts: List[np.ndarray] = []
        closed = False
        while True:
            i = at // 2
            used.add(i)
            a = lines[open_[i]]
            pts.append(a if at % 2 == 0 else a[::-1])
            nxt = mate.get(at ^ 1)
            if nxt is None:
                break
            if nxt == first:
                closed = True
                break
            if nxt // 2 in used:
                break
            at = nxt
        p = np.vstack(pts)
        out.append((p, closed or (len(p) > 3 and math.dist(p[0], p[-1]) <= join), pens[open_[s]]))
    return out


class Loop:
    """A closed line measured in its own axes: `c` its middle, `u` the way it is long, `l` and `w` its length and width (points), `fill` its area over its
    box's, `corner` its sharpest corner (degrees)."""
    __slots__ = ("p", "c", "u", "l", "w", "area", "fill", "corner", "pen")

    def __init__(self, p: np.ndarray, pen: int = -1):
        self.pen = pen
        if len(p) > 3 and math.dist(p[0], p[-1]) < 1e-2:
            p = p[:-1]
        self.p = p
        q = np.vstack([p, p[:1]])
        x, y = q[:, 0] - p[0, 0], q[:, 1] - p[0, 1]
        k = x[:-1] * y[1:] - x[1:] * y[:-1]
        a = k.sum() / 2
        self.area = abs(float(a))
        if self.area < 1e-6:
            self.c, self.u, self.l, self.w, self.fill, self.corner = p.mean(0), np.array([1.0, 0.0]), 0.0, 0.0, 0.0, 180.0
            return
        cx, cy = ((x[:-1] + x[1:]) * k).sum() / (6 * a), ((y[:-1] + y[1:]) * k).sum() / (6 * a)
        ixx = ((x[:-1] ** 2 + x[:-1] * x[1:] + x[1:] ** 2) * k).sum() / 12 / a - cx * cx
        iyy = ((y[:-1] ** 2 + y[:-1] * y[1:] + y[1:] ** 2) * k).sum() / 12 / a - cy * cy
        ixy = ((x[:-1] * y[1:] + 2 * x[:-1] * y[:-1] + 2 * x[1:] * y[1:] + x[1:] * y[:-1]) * k).sum() / 24 / a - cx * cy
        t = 0.5 * math.atan2(2 * ixy, ixx - iyy)
        u = np.array([math.cos(t), math.sin(t)])
        self._axes(p, u)
        if self.w > self.l:
            self._axes(p, np.array([-u[1], u[0]]))
        self.fill = self.area / max(self.l * self.w, 1e-9)
        self.corner = max(self.turns(self.w / 12), default=180.0)

    def turns(self, step: float) -> List[float]:
        """How much the line turns at each of its points (degrees), in steps no shorter than `step`: what two pieces overlap by is no corner."""
        s = [self.p[0]]
        for v in self.p[1:]:
            if math.dist(s[-1], v) >= step:
                s.append(v)
        while len(s) > 3 and math.dist(s[-1], s[0]) < step:
            s.pop()
        if len(s) < 3:
            return []
        s = np.array(s)
        d = np.roll(s, -1, 0) - s
        return [_turn(d[i - 1], d[i]) for i in range(len(s))]

    def _axes(self, p, u):
        v = np.array([-u[1], u[0]])
        a, b = p @ u, p @ v
        self.u, self.l, self.w = u, float(a.max() - a.min()), float(b.max() - b.min())
        self.c = u * (a.max() + a.min()) / 2 + v * (b.max() + b.min()) / 2

    def holds(self, q: Sequence[float]) -> bool:
        x, y = float(q[0]), float(q[1])
        p, r = self.p, np.roll(self.p, -1, 0)
        s = (p[:, 1] > y) != (r[:, 1] > y)
        if not s.any():
            return False
        xs = p[s, 0] + (y - p[s, 1]) / (r[s, 1] - p[s, 1]) * (r[s, 0] - p[s, 0])
        return bool((xs > x).sum() % 2)


# ── the page, ready to be asked ────────────────────────────────────────────

class _Page:
    def __init__(self, drawings, ppi: float):
        self.ppi = ppi
        self.lines, self.pens = polylines(drawings, 80.0 * ppi)
        self.segs = segments(drawings)
        self.lo = np.array([a.min(0) for a in self.lines]).reshape(-1, 2)
        self.hi = np.array([a.max(0) for a in self.lines]).reshape(-1, 2)
        self.s_lo, self.s_hi = np.minimum(self.segs[:, :2], self.segs[:, 2:]), np.maximum(self.segs[:, :2], self.segs[:, 2:])
        self.chains = chains(self.lines, self.pens, JOIN_IN * ppi)
        big = [(p, c, k) for p, c, k in self.chains if len(p) > 3 and float((p.max(0) - p.min(0)).max()) >= 8.0 * ppi]
        self.loops = [Loop(p, k) for p, c, k in big if c or self._all_but(p)]
        self.open = [p for p, c, _k in big if not c]
        self.rings = self._rings()

    def _all_but(self, p: np.ndarray) -> bool:
        """A long line that comes back to where it began but for a small gap: a basin whose rim a faucet is drawn over."""
        gap = math.dist(p[0], p[-1])
        return gap <= GAP_IN * self.ppi and gap <= GAP_SHARE * float(np.hypot(*np.diff(p, axis=0).T).sum())

    def _rings(self) -> List[Tuple[float, float, float, int]]:
        """The small circles: [(x, y, how wide, its pen)]."""
        out: List[Tuple[float, float, float, int]] = []
        k = self.ppi
        for p, c, pen in self.chains:
            if not c or len(p) < 7:
                continue
            lo, hi = p.min(0), p.max(0)
            w = hi - lo
            if not (DRAIN_D[0] * k <= w.min() and w.max() <= 1.02 * FD_SIDE[1] * k) or w.max() - w.min() > 0.12 * w.max() + 0.15:
                continue
            m = (lo + hi) / 2
            r = np.hypot(*(p - m).T)
            if r.max() - r.min() <= 0.12 * r.max() + 0.1:
                out.append((float(m[0]), float(m[1]), float(w.mean()), pen))
        return out

    def near(self, c, reach: float) -> List[np.ndarray]:
        """The lines that lie whole within `reach` points of a place."""
        c = np.asarray(c)
        return [self.lines[i] for i in np.flatnonzero(((self.lo >= c - reach) & (self.hi <= c + reach)).all(1))]

    def segs_near(self, c, reach: float) -> np.ndarray:
        c = np.asarray(c)
        return self.segs[((self.s_hi >= c - reach) & (self.s_lo <= c + reach)).all(1)]


def _spans(rows: List[Tuple[float, float]]) -> List[Tuple[float, float]]:
    out: List[List[float]] = []
    for a, b in sorted(rows):
        if out and a <= out[-1][1] + 0.5:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [(a, b) for a, b in out]


def wall_behind(pg: _Page, c: np.ndarray, u: np.ndarray, near: float, far: float) -> Optional[float]:
    """How far (inches) from `c` along `u` the first wall face stands that runs across it, between `near` and `far`; None when none is drawn there."""
    k = pg.ppi
    s = pg.segs_near(c + u * (near + far) / 2 * k, 40.0 * k)
    if not len(s):
        return None
    v = np.array([-u[1], u[0]])
    a, b = s[:, :2] - c, s[:, 2:] - c
    ua, ub, va, vb = a @ u / k, b @ u / k, a @ v / k, b @ v / k
    ok = (np.abs(ua - ub) <= 0.045 * np.abs(va - vb) + 0.02) & (np.abs(va - vb) >= 1.0)
    m = (ua + ub) / 2
    ok &= (m >= near) & (m <= far)
    rows = sorted(zip(m[ok].tolist(), np.minimum(va, vb)[ok].tolist(), np.maximum(va, vb)[ok].tolist()))
    i = 0
    while i < len(rows):
        g = [r for r in rows[i:] if r[0] - rows[i][0] <= 0.4]
        sp = _spans([(r[1], r[2]) for r in g])
        over = sum(max(0.0, min(q, 8.0) - max(p, -8.0)) for p, q in sp) / 16.0
        if over >= WALL_OVER and any(q - p >= WALL_LONG and p <= 10.0 and q >= -10.0 for p, q in sp):
            return float(np.median([r[0] for r in g]))
        i += 1
    return None


# ── toilets ────────────────────────────────────────────────────────────────

def _bowls(pg: _Page) -> List[Tuple[np.ndarray, np.ndarray, float, float, bool, bool]]:
    """What may be a bowl: [(its middle, its long axis, half its length, half its width, whether its line closes, whether a drain is drawn in it)], in points."""
    k, out = pg.ppi, []
    ok = lambda v, r: r[0] * k <= v <= r[1] * k
    for g in pg.loops:
        if ok(g.w, BOWL_W) and ok(g.l, BOWL_L) and BOWL_LONG[0] <= g.l / g.w <= BOWL_LONG[1] and BOWL_FILL[0] <= g.fill <= BOWL_FILL[1] and g.corner <= 75.0:
            sink = any(p == g.pen and d <= DRAIN_D[1] * k and g.holds((x, y)) for x, y, d, p in pg.rings)      # its own drain is drawn in it, in its own pen
            out.append((g.c, g.u, g.l / 2, g.w / 2, True, sink))
    for p in pg.open:                                               # a bowl whose line runs into the tank: a U, its two ends side by side
        d = p[-1] - p[0]
        n = math.hypot(*d)
        if not 6.0 * k <= n <= 17.0 * k:
            continue
        v = d / n
        u = np.array([-v[1], v[0]])
        a, b = (p - p[0]) @ u, (p - p[0]) @ v
        if abs(a.min()) > abs(a.max()):
            u, a = -u, -a
        if a.min() < -1.0 * k or not ok(b.max() - b.min(), BOWL_W) or not 12.0 * k <= a.max() <= 24.0 * k or abs((b.max() + b.min()) / 2 - n / 2) > 1.0 * k:
            continue
        g = Loop(p)
        if 0.72 <= g.area / (a.max() * (b.max() - b.min())) <= 0.95:
            mid = p[0] + v * n / 2 + u * a.max() / 2
            out.append((mid, -u, a.max() / 2, (b.max() - b.min()) / 2, False, False))
    return out


def _tank(pg: _Page, c: np.ndarray, u: np.ndarray, half: float) -> Optional[Tuple[float, float]]:
    """(how far behind the bowl's middle the tank's back is, half its width), inches: the lines behind the bowl that have as much on one side of the middle
    line as on the other. None when there are none."""
    k = pg.ppi
    v = np.array([-u[1], u[0]])
    lo, hi = half / k - 3.0, half / k + TANK_REACH
    rows = []
    for p in pg.near(c + u * (lo + hi) / 2 * k, 1.3 * (hi - lo) * k):
        a, b = (p - c) @ u / k, (p - c) @ v / k
        if a.min() >= lo and a.max() <= hi and abs(b).max() <= TANK_HALF[1] + 0.7:
            rows.append((float(b.min()), float(b.max()), float(a.min()), float(a.max())))
    pair = lambda r, q: abs(r[0] + q[1]) <= TANK_EVEN and abs(r[1] + q[0]) <= TANK_EVEN and abs(r[3] - q[3]) <= 1.5
    even = [r for r in rows if any(pair(r, q) for q in rows)]
    even = [r for r in even if max(abs(r[0]), abs(r[1])) >= 4.0]
    if not even:
        return None
    w = max(max(abs(r[0]), abs(r[1])) for r in even)
    across = _spans([(r[0], r[1]) for r in even if r[3] - r[2] <= 3.0 and r[1] - r[0] >= 3.0] + [(-w, w) for r in even if r[0] < -0.8 * w and r[1] > 0.8 * w])
    if not any(a <= 0.0 <= b and b - a >= TANK_ACROSS for a, b in across):      # hatching has two sides alike too, and nothing that runs right across
        return None
    if not TANK_HALF[0] <= w <= TANK_HALF[1] + 0.7 or min(r[2] for r in even) > half / k + TANK_FRONT:
        return None
    back = max(r[3] for r in even)
    return (back, w) if back >= half / k + 2.0 else None


def _lettered(pg: _Page, c: np.ndarray, u: np.ndarray, hl: float, hw: float) -> bool:
    """Whether the oval is a letter O of a printed line: strokes as high as it is stand right beside it, on its own line."""
    v = np.array([-u[1], u[0]])
    for p in pg.near(c, 6.0 * hl):
        a, b = (p - c) @ u, (p - c) @ v
        if abs(a.max() - hl) <= 0.16 * hl and abs(a.min() + hl) <= 0.16 * hl and (0.8 * hw <= b.min() <= 3.4 * hl or 0.8 * hw <= -b.max() <= 3.4 * hl):
            return True
    return False


def _boxed(pg: _Page, c: np.ndarray, u: np.ndarray, half: float) -> bool:
    """Whether a closed box of a tank's size stands behind the bowl, square to it."""
    k, v = pg.ppi, np.array([-u[1], u[0]])
    for g in pg.loops:
        a, b = (g.p - c) @ u / k, (g.p - c) @ v / k
        if half / k - 2.0 <= a.min() <= half / k + TANK_FRONT and 4.0 <= a.max() - a.min() <= 12.0 and 2 * TANK_HALF[0] <= b.max() - b.min() <= 2 * TANK_HALF[1] + 1.4 and abs(b.max() + b.min()) <= 2 * TANK_EVEN:
            return True
    return False


def toilets(pg: _Page) -> List[Dict[str, Any]]:
    k, got = pg.ppi, []
    for c, axis, hl, hw, closed, drain in _bowls(pg):
        best = None
        for u in ((axis, -axis) if closed else (axis,)):
            tank = _tank(pg, c, u, hl)
            if tank and drain and not _boxed(pg, c, u, hl):         # an oval with a drain in it is a washbasin, unless a tank stands behind it
                tank = None
            if tank:
                w = wall_behind(pg, c, u, max(hl / k + 3.0, TOILET_DEPTH[0] - hl / k), tank[0] + WALL_GAP)      # the first long line behind the bowl: what lies past it is in the wall
                depth = hl / k + (w if w is not None else tank[0])
                if not TOILET_DEPTH[0] <= depth <= TOILET_DEPTH[1] or drain and w is None:
                    continue
                cand = (0 if w is not None else 1, abs(depth - 29.0), u, w, tank)
            else:
                w = None if drain else wall_behind(pg, c, u, hl / k - 0.5, hl / k + 9.0)
                if w is None or not 17.0 <= hl / k + w <= 29.0 or _lettered(pg, c, u, hl, hw):
                    continue
                cand = (2, abs(hl / k + w - 24.0), u, w, None)
            if best is None or cand[:2] < best[:2]:
                best = cand
        if best is None:
            continue
        rank, _d, u, w, tank = best
        got.append({"at": [float(c[0]), float(c[1])], "back": [float(u[0]), float(u[1])], "half": [hl / k, hw / k], "wall_in": w, "tank": tank is not None,
                    "tank_in": tank[0] if tank else None, "half_width_in": max(hw / k, tank[1] if tank else 0.0), "_rank": (rank, 0 if closed else 1, -hl * hw)})
    out: List[Dict[str, Any]] = []
    for g in sorted(got, key=lambda g: (g["_rank"], g["at"])):       # the rims of one bowl, and a sink's basin that lies in it
        if all(math.dist(g["at"], o["at"]) > 9.0 * k for o in out):
            out.append(g)
    for g in out:
        g.pop("_rank")
    return out


# ── tubs and showers ───────────────────────────────────────────────────────

def tubs(pg: _Page) -> List[Dict[str, Any]]:
    """The basins of a tub's size with their drain, when one is drawn: {"at", "axis", "size_in", "drain": [x, y] | None, "round": whether its corners are}."""
    k, got = pg.ppi, []
    ok = lambda v, r: r[0] * k <= v <= r[1] * k
    for g in pg.loops:
        if not (ok(g.w, BASIN_W) and ok(g.l, BASIN_L) and g.l / g.w >= BASIN_LONG and g.fill >= 0.70 and _lopsided(g) <= BASIN_EVEN * k):
            continue
        v = np.array([-g.u[1], g.u[0]])
        on = []
        for x, y, d, _pen in pg.rings:
            if not DRAIN_D[0] * k <= d <= DRAIN_D[1] * k:
                continue
            q = np.array([x, y]) - g.c
            a, b = float(q @ g.u) / k, float(q @ v) / k
            end = g.l / 2 / k - abs(a)
            if abs(b) <= DRAIN_OFF and DRAIN_END[0] <= end <= DRAIN_END[1] and g.holds((x, y)):
                on.append((abs(b), x, y, d / k))
        corners = _square_corners(g)
        got.append({"at": [float(g.c[0]), float(g.c[1])], "axis": [float(g.u[0]), float(g.u[1])], "size_in": [g.l / k, g.w / k], "drain": None, "rings": sorted(on), "round": corners < 3})
    out: List[Dict[str, Any]] = []
    for g in sorted(got, key=lambda g: (not g["rings"], g["size_in"][0] * g["size_in"][1], g["at"])):
        same = next((o for o in out if math.dist(o["at"], g["at"]) <= 14.0 * k), None)
        if same is None:
            out.append(g)
        else:
            same["round"] = same["round"] or g["round"]
            same["nested"] = True
    for g in out:
        r = g.pop("rings")
        places = [q for i, q in enumerate(r) if all(math.dist(q[1:3], o[1:3]) > 1.0 * k for o in r[:i])]
        g["drain"] = [places[0][1], places[0][2]] if len(places) == 1 else None
        g["drains"] = len(places)
        g.setdefault("nested", False)
    return out


def _lopsided(g: Loop) -> float:
    """How far the middle of a loop lies from its long middle line, in points: the mean over cuts across it."""
    q = np.vstack([g.p, g.p[:1]]) - g.c
    a, b = q @ g.u, q @ np.array([-g.u[1], g.u[0]])
    off = []
    for x in np.linspace(-0.47, 0.47, 24) * g.l:
        i = np.flatnonzero((a[:-1] <= x) != (a[1:] <= x))
        if len(i) >= 2:
            y = b[i] + (x - a[i]) * (b[i + 1] - b[i]) / (a[i + 1] - a[i])
            off.append(abs(float(y.max() + y.min())) / 2)
    return float(np.mean(off)) if off else 0.0


def _square_corners(g: Loop) -> int:
    """How many corners of a loop are square."""
    return sum(1 for t in g.turns(g.w / 14) if t >= 70.0)


def showers(pg: _Page) -> List[Dict[str, Any]]:
    """Floor pans with a drain in them to which at least two slanted lines run from the corners: {"at", "size_in", "drain"}."""
    k, out = pg.ppi, []
    for x, y, d, _pen in pg.rings:
        if not SHOWER_DRAIN_D[0] * k <= d <= SHOWER_DRAIN_D[1] * k:
            continue
        for g in sorted(pg.loops, key=lambda g: g.area):
            if not (PAN[0] * k <= g.w and g.l <= PAN[1] * k and g.fill >= 0.9 and _square_corners(g) >= 3 and g.holds((x, y))):
                continue
            s = pg.segs_near((x, y), 60.0 * k)
            a, b = s[:, :2] - (x, y), s[:, 2:] - (x, y)
            for p, q in ((a, b), (b, a)):                           # ends at the drain, starts at a corner of the pan
                near = np.hypot(*p.T) <= d / 2 + 2.0 * k
                long_ = np.hypot(*(q - p).T) >= 9.0 * k
                p_, q_ = p[near & long_], q[near & long_] + (x, y)
                if p is a:
                    ends = [q_]
                else:
                    ends.append(q_)
            ends = np.vstack(ends)
            corners = _corners(g)
            n = sum(1 for c in corners if len(ends) and np.hypot(*(ends - c).T).min() <= 4.0 * k)
            if n >= 2 and all(math.dist(o["drain"], (x, y)) > 6.0 * k for o in out):
                out.append({"at": [float(g.c[0]), float(g.c[1])], "size_in": [g.l / k, g.w / k], "drain": [x, y]})
            break
    return out


def drain_marks(pg: _Page) -> List[List[float]]:
    """The squares with a circle in their middle, the usual mark of a floor drain: [x, y, side]."""
    k, out = pg.ppi, []
    for g in pg.loops:
        if not (FD_SIDE[0] * k <= g.w and g.l <= FD_SIDE[1] * k and g.l <= 1.12 * g.w and g.fill >= 0.93 and _square_corners(g) == 4):
            continue
        if any(math.dist((x, y), g.c) <= 0.08 * g.w and 0.45 * g.w <= d <= 1.02 * g.w for x, y, d, _pen in pg.rings) and all(math.dist(o[:2], g.c) > 0.5 * g.w for o in out):
            out.append([float(g.c[0]), float(g.c[1]), g.w])
    return out


def _corners(g: Loop) -> np.ndarray:
    v = np.array([-g.u[1], g.u[0]])
    return np.array([g.c + g.u * a * g.l / 2 + v * b * g.w / 2 for a in (-1, 1) for b in (-1, 1)])


def read(drawings: Sequence[dict], ppi: float) -> Dict[str, Any]:
    """The toilets, tubs and showers a sheet draws, in its own points."""
    pg = _Page(drawings, ppi)
    t = toilets(pg)
    b = [x for x in tubs(pg) if all(math.dist(x["at"], y["at"]) > 6.0 * ppi for y in t)]
    return {"toilets": t, "tubs": b, "showers": showers(pg), "drain_marks": drain_marks(pg), "rings": [list(r[:3]) for r in pg.rings]}


__all__ = ["read", "polylines", "segments", "chains", "Loop", "toilets", "tubs", "showers", "drain_marks", "wall_behind"]
