"""WHERE THE ARCHITECT REALLY DRAWS A STRUCTURAL COLUMN OR WALL: measured on the faces that show.

The architect's concrete is a fill. Other ink of the same colour touches it: the slanted ticks and arrowheads of a dimension, leaders, letters,
the line of a finish, the box round a mark. All of it is THIN, concrete is not, so everything thinner than THIN_IN is taken off a fill before
anything is measured on it (`solid`). That is a rule about shape only: it holds at any angle, at any scale and for any drawing.

`fit`       a column of the structural plan, looked for in the concrete round it: the rectangle whose faces are faces of that concrete. A column
            drawn against a wall shows three of them; each is measured, and a side that does not show is said not to show.
`sides`     how far past, or short of, each face of a column that concrete stops: the size he draws, wherever two opposite faces show.
`stands_out` how far a member reaches out of the concrete, and to which side, when no such rectangle is there.
`wall_faces` a wall, cut across every inch of its length: where its two faces are on the architect's plan, and where there is no concrete.

Points of the architect's sheet in, inches out. Pure: no page, no database."""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

#: what is thinner than this (inches) is a line, a tick, a letter or a finish, and no concrete
THIN_IN = 4.0
#: a rectangle of the architect's concrete is a column up to this long (inches)
COLUMN_LONG_IN = 48.0
#: the least side of a column or a wall (inches)
SIDE_MIN_IN = 5.5
#: raster step of the search (inches)
CELL_IN = 0.5
#: an edge belongs to a frame when it runs within this many degrees of it
TURN_DEG = 3.0
#: what each face that shows is worth, in inches of distance: a place with four faces is taken before a nearer one with three
FACE_WORTH_IN = 3.0

Pt = Tuple[float, float]


def _parts(g) -> List[Any]:
    return [p for p in (g.geoms if hasattr(g, "geoms") else [g]) if p.geom_type == "Polygon" and not p.is_empty]


def whole(poly: Sequence[Sequence[float]]):
    """An outline as a shape (shapely), all of it: one that touches or crosses itself (a slit to a hole, a corner drawn twice) loses no part."""
    from shapely import make_valid
    from shapely.geometry import MultiPolygon, Polygon
    from shapely.ops import unary_union
    g = Polygon(poly)
    if g.is_valid:
        return g
    m = make_valid(g)
    return unary_union([g.buffer(0), *(p for q in (m.geoms if hasattr(m, "geoms") else [m]) for p in _parts(q))]) or MultiPolygon()


def solid(polys: Sequence[Sequence[Sequence[float]]], ppi: float, thin_in: float = THIN_IN):
    """The outlines as ONE shape (shapely) with everything thinner than `thin_in` taken off it. A corner stays a corner."""
    from shapely.geometry import MultiPolygon
    from shapely.ops import unary_union
    gs = []
    for p in polys:
        if len(p) < 3:
            continue
        gs.append(whole([tuple(map(float, q[:2])) for q in p]))
    if not gs:
        return MultiPolygon()
    seam = 0.15                                                       # the pieces of one fill are drawn a hair apart
    u = unary_union([g.buffer(seam, quad_segs=2) for g in gs]).buffer(-seam, quad_segs=2)       # (mitred, the paper inside a ring can be lost here)
    r = thin_in / 2.0 * ppi * 0.98
    core = u.buffer(-r, quad_segs=4)                                   # (a mitred inward buffer can lose a whole wall that has ticks on it)
    if core.is_empty:
        return MultiPolygon()
    # grown back: square at its corners, but the little nub that is left where a line met the body does not grow a point of its own
    square = unary_union([g.simplify(0.15 * ppi).buffer(r, join_style=2, mitre_limit=1.55) for g in _parts(core)])
    return MultiPolygon(_parts(unary_union([square, core.buffer(r, quad_segs=4)]).intersection(u).buffer(0)))


def bodies_of(polys: Sequence[Sequence[Sequence[float]]], ppi: float) -> List[List[Pt]]:
    """Each outline without its thin parts: the outlines of what is left (none for a tick, more than one for two bodies a line joined)."""
    out: List[List[Pt]] = []
    for p in polys:
        for g in _parts(solid([p], ppi)):
            g = g.simplify(0.05 * ppi)
            rooms = [list(r.coords)[:-1] for r in g.interiors if not whole(list(r.coords)[:-1]).buffer(-ROOM_IN / 2.0 * ppi).is_empty]
            out.append(with_rooms(_corners([(float(x), float(y)) for x, y in g.exterior.coords[:-1]], 0.05 * ppi), rooms))
    return out


#: paper left free inside a fill is a room when it is this wide (inches): less is a bar, a dot or a letter drawn in white on the concrete
ROOM_IN = 12.0


def with_rooms(ring: Sequence[Pt], rooms: Sequence[Sequence[Pt]]) -> List[Pt]:
    """One outline round a body with the rooms inside it left out: a cut without width runs from the outline to each room where they are nearest."""
    from shapely.geometry import LinearRing
    from shapely.ops import nearest_points
    out = [(float(x), float(y)) for x, y in ring]
    for room in rooms:
        r = [(float(x), float(y)) for x, y in room]
        a, b = nearest_points(_line(out), _line(r))
        o, i = _opened_at(out, (a.x, a.y)), _opened_at(r, (b.x, b.y))
        if (LinearRing(ring).is_ccw) == (LinearRing(r).is_ccw):
            i = [i[0], *i[:0:-1]]
        out = [*o, o[0], *i, i[0]]
    return out


def _line(ring: Sequence[Pt]):
    from shapely.geometry import LineString
    return LineString([*ring, ring[0]])


def _opened_at(ring: List[Pt], p: Pt) -> List[Pt]:
    """The ring begun at the point `p` that lies on it."""
    best, at = math.inf, 0
    for k, (a, b) in enumerate(zip(ring, [*ring[1:], ring[0]])):
        L = (b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2
        t = 0.0 if not L else min(1.0, max(0.0, ((p[0] - a[0]) * (b[0] - a[0]) + (p[1] - a[1]) * (b[1] - a[1])) / L))
        d = math.hypot(p[0] - a[0] - t * (b[0] - a[0]), p[1] - a[1] - t * (b[1] - a[1]))
        if d < best - 1e-9:
            best, at = d, k
    out = [*ring[at + 1:], *ring[:at + 1]]
    return out if out and math.dist(out[0], p) < 1e-6 else out[-1:] + out[:-1] if math.dist(out[-1], p) < 1e-6 else [p, *out]


def _corners(ring: List[Pt], tol: float) -> List[Pt]:
    """A ring without the points that lie on the straight line between their neighbours, the one it starts at too."""
    k = 0
    while k < len(ring) and len(ring) > 3:
        (ax, ay), (x, y), (bx, by) = ring[k - 1], ring[k], ring[(k + 1) % len(ring)]
        n = math.hypot(bx - ax, by - ay)
        if n > 0 and abs((bx - ax) * (y - ay) - (by - ay) * (x - ax)) / n <= tol and (x - ax) * (bx - x) + (y - ay) * (by - y) >= 0:
            ring = ring[:k] + ring[k + 1:]
        else:
            k += 1
    return ring


# ---- the frame of one member

class _Frame:
    """The plane turned so that one member lies square at the origin, in inches: u along its long side, v across."""

    def __init__(self, centre: Pt, angle: float, ppi: float):
        self.c, self.a, self.ppi = centre, math.radians(angle), ppi
        self.cos, self.sin = math.cos(self.a), math.sin(self.a)

    def to(self, P) -> np.ndarray:
        q = (np.asarray(P, dtype=float)[:, :2] - np.array(self.c)) / self.ppi
        return np.stack([q[:, 0] * self.cos + q[:, 1] * self.sin, -q[:, 0] * self.sin + q[:, 1] * self.cos], 1)

    def back(self, u: float, v: float) -> Pt:
        x, y = u * self.cos - v * self.sin, u * self.sin + v * self.cos
        return self.c[0] + x * self.ppi, self.c[1] + y * self.ppi

    def way(self, u: float, v: float) -> Pt:
        """A direction of the frame on the sheet (x to the right, y down), in inches."""
        return u * self.cos - v * self.sin, u * self.sin + v * self.cos


def _rings(U, fr: _Frame) -> List[np.ndarray]:
    out = []
    for g in _parts(U):
        for r in [g.exterior, *g.interiors]:
            out.append(fr.to(np.array(r.coords)))
    return out


def _edges(U, fr: _Frame, reach: float) -> Dict[str, List[Tuple[float, float, float]]]:
    """The faces of the concrete that run along the frame: {"u+": [(at, from, to)]} ... "u+" is a face that looks toward +u. Pieces of one face are one."""
    from shapely.geometry import Point
    from shapely.prepared import prep
    got: Dict[str, List[Tuple[float, float, float]]] = {"u+": [], "u-": [], "v+": [], "v-": []}
    inside = prep(U)
    lim = math.sin(math.radians(TURN_DEG))
    for ring in _rings(U, fr):
        for a, b in zip(ring[:-1], ring[1:]):
            d = b - a
            n = float(np.hypot(*d))
            if n < 0.75:
                continue
            for k, name in ((0, "u"), (1, "v")):
                if abs(d[k]) > lim * n:
                    continue
                at, lo, hi = float((a[k] + b[k]) / 2), float(min(a[1 - k], b[1 - k])), float(max(a[1 - k], b[1 - k]))
                if abs(at) > reach or hi < -reach or lo > reach:
                    continue
                m = (a + b) / 2
                off = np.array([0.4, 0.0]) if k == 0 else np.array([0.0, 0.4])
                plus = inside.contains(Point(*fr.back(*(m + off))))
                minus = inside.contains(Point(*fr.back(*(m - off))))
                if plus != minus:
                    got[name + ("-" if plus else "+")].append((at, lo, hi))
    for k, v in got.items():
        v.sort()
        one: List[List[float]] = []
        for at, lo, hi in v:
            near = next((o for o in one if abs(o[0] - at) <= 0.35 and lo <= o[2] + 6.0 and hi >= o[1] - 6.0), None)
            if near:
                w0, w1 = near[2] - near[1], hi - lo
                near[0] = (near[0] * w0 + at * w1) / max(w0 + w1, 1e-9)
                near[1], near[2] = min(near[1], lo), max(near[2], hi)
            else:
                one.append([at, lo, hi])
        got[k] = [tuple(o) for o in one]
    return got


class _Raster:
    """The concrete in cells round the member, added up so that the share of any rectangle is read at once."""

    def __init__(self, U, fr: _Frame, half_u: float, half_v: float, cell: float = CELL_IN):
        self.hu, self.hv, self.cell = half_u, half_v, cell
        s = cell
        self.nu, self.nv = int(2 * half_u / s) + 1, int(2 * half_v / s) + 1
        self.m = np.zeros((self.nu, self.nv), dtype=bool)
        cu, cv = -half_u + s * (np.arange(self.nu) + 0.5), -half_v + s * (np.arange(self.nv) + 0.5)
        for g in _parts(U):
            on = np.zeros_like(self.m)
            for r in [g.exterior, *g.interiors]:
                on ^= _fill(fr.to(np.array(r.coords)), cu, cv)
            self.m |= on
        self.s = np.zeros((self.nu + 1, self.nv + 1))
        self.s[1:, 1:] = self.m.cumsum(0).cumsum(1)

    def share(self, u0: float, v0: float, u1: float, v1: float) -> float:
        i0, i1 = (int(round((x + self.hu) / self.cell)) for x in (u0, u1))
        j0, j1 = (int(round((x + self.hv) / self.cell)) for x in (v0, v1))
        if i0 < 0 or j0 < 0 or i1 > self.nu or j1 > self.nv or i1 <= i0 or j1 <= j0:
            return 0.0
        S = self.s
        return float(S[i1, j1] - S[i0, j1] - S[i1, j0] + S[i0, j0]) / ((i1 - i0) * (j1 - j0))


def _fill(ring: np.ndarray, cu: np.ndarray, cv: np.ndarray) -> np.ndarray:
    """The cells whose middle a ring holds, row by row."""
    out = np.zeros((len(cu), len(cv)), dtype=bool)
    a, b = ring[:-1], ring[1:]
    for j, v in enumerate(cv):
        hit = (a[:, 1] > v) != (b[:, 1] > v)
        if hit.any():
            p, q = a[hit], b[hit]
            xs = np.sort(p[:, 0] + (v - p[:, 1]) * (q[:, 0] - p[:, 0]) / (q[:, 1] - p[:, 1]))
            out[:, j] = np.searchsorted(xs, cu) % 2 == 1
    return out


# ---- a column

def _over(edge: Tuple[float, float, float], lo: float, hi: float) -> float:
    return max(0.0, min(edge[2], hi) - max(edge[1], lo)) / max(hi - lo, 1e-9)


def _spans(minus, plus, size: float, reach: float) -> List[Tuple[float, float, Optional[tuple], Optional[tuple]]]:
    """Where a column can lie along one axis: between two faces, against one of them with its own size, or where it is drawn."""
    out: List[Tuple[float, float, Optional[tuple], Optional[tuple]]] = [(-size / 2, size / 2, None, None)]
    for a in minus:
        out.append((a[0], a[0] + size, a, None))
        for b in plus:
            if SIDE_MIN_IN <= b[0] - a[0] <= COLUMN_LONG_IN:
                out.append((a[0], b[0], a, b))
    out += [(b[0] - size, b[0], None, b) for b in plus]
    return [s for s in out if abs((s[0] + s[1]) / 2) <= reach]


def fit(centre: Pt, angle: float, long_in: float, short_in: float, U, ppi: float, tol_in: float, reach_in: float, others: Sequence[Sequence[Sequence[float]]] = ()) -> Optional[Dict[str, Any]]:
    """The rectangle of the architect's concrete `U` that is this column: {"du", "dv" (inches along and across the column), "dx", "dy" (inches on the
    sheet, x right, y down), "off_in", "long_in", "short_in" (None for a side that does not show), "faces", "turned", "polygon"}. At least three of
    its faces must show: a corner of two walls, or the end of a wall as thick as the column, is no column anybody can see. None when there is none.
    `others`: the other structural members, whose concrete is not this one's."""
    fr = _Frame(centre, angle, ppi)
    far = reach_in + COLUMN_LONG_IN
    E = _edges(U, fr, far)
    if not (E["u+"] or E["u-"]) or not (E["v+"] or E["v-"]):
        return None
    R = _Raster(U, fr, far + 2, far + 2)
    theirs = [fr.to(p) for p in others]
    boxes = [(t[:, 0].min(), t[:, 1].min(), t[:, 0].max(), t[:, 1].max()) for t in theirs if len(t)]
    best = None
    for turned, (lu, lv) in enumerate(((long_in, short_in), (short_in, long_in))):
        if turned and long_in / max(short_in, 1e-9) < 1.2:
            continue
        us, vs = _spans(E["u-"], E["u+"], lu, reach_in), _spans(E["v-"], E["v+"], lv, reach_in)
        for u0, u1, ua, ub in us:
            for v0, v1, va, vb in vs:
                if not (ua or ub) or not (va or vb):
                    continue
                du, dv = (u0 + u1) / 2, (v0 + v1) / 2
                off = math.hypot(du, dv)
                if off > reach_in or R.share(u0 + CELL_IN, v0 + CELL_IN, u1 - CELL_IN, v1 - CELL_IN) < 0.98:
                    continue
                seen = [_over(e, *q) for e, q in ((ua, (v0, v1)), (ub, (v0, v1)), (va, (u0, u1)), (vb, (u0, u1))) if e]
                if len(seen) < 3 or min(seen) < 0.45:
                    continue
                # both long faces run on past the open side: the end of a wall as thick as the column, and no column that shows
                if len(seen) == 3 and (_runs_on(va, vb, u0, u1) if va and vb else _runs_on(ua, ub, v0, v1)):
                    continue
                # moved, and told so by one face alone that goes on past the column: that is where the wall it is cast into stands, not the column
                if (abs(du) > ONE_FACE_IN and bool(ua) != bool(ub) and _goes_on(ua or ub, v0, v1)) or (abs(dv) > ONE_FACE_IN and bool(va) != bool(vb) and _goes_on(va or vb, u0, u1)):
                    continue
                su, sv = (u1 - u0) if ua and ub else None, (v1 - v0) if va and vb else None
                d = max(abs((su if su is not None else lu) - lu), abs((sv if sv is not None else lv) - lv))
                own_box = (-long_in / 2, -short_in / 2, long_in / 2, short_in / 2)
                mine = _share_box(own_box, (u0, v0, u1, v1))
                # of another size or turned AND beside it: nothing says that is this column (it is the corner of a wall more often than not)
                if (turned or d > tol_in) and max(mine, _share_box((u0, v0, u1, v1), own_box)) < 0.2:
                    continue
                if any(_share_box(b, (u0, v0, u1, v1)) > max(0.6, mine) for b in boxes):
                    continue
                cost = off - FACE_WORTH_IN * sum(seen) + (0.0 if d <= tol_in else 4.0 + 2.0 * d) + (12.0 if turned else 0.0)
                if best is None or cost < best[0] - 1e-9:
                    x, y = fr.way(du, dv)
                    best = (cost, {"du": du, "dv": dv, "dx": x, "dy": y, "off_in": off, "along_in": sv if turned else su, "across_in": su if turned else sv, "faces": len(seen),
                                   "turned": bool(turned), "polygon": [fr.back(*q) for q in ((u0, v0), (u1, v0), (u1, v1), (u0, v1))]})
    if best is None:
        return None
    b = best[1]
    b["long_in"], b["short_in"] = b.pop("along_in"), b.pop("across_in")
    return b


def _runs_on(a, b, lo: float, hi: float, by: float = 4.0) -> bool:
    """Whether two opposite faces both go on past the same side of (lo, hi)."""
    return (a[1] < lo - by and b[1] < lo - by) or (a[2] > hi + by and b[2] > hi + by)


def _goes_on(a, lo: float, hi: float, by: float = 4.0) -> bool:
    """Whether a face goes on past an end of (lo, hi)."""
    return a[1] < lo - by or a[2] > hi + by


def _share_box(a, b) -> float:
    """How much of box b lies in box a."""
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    return max(w, 0.0) * max(h, 0.0) / max((b[2] - b[0]) * (b[3] - b[1]), 1e-9)


#: where the concrete stops to one side of a column: rows this far apart (inches), stops within this of each other are one face, a face shows over
#: at least this much of the column's side, and concrete that goes on this far past it hides where it ends
ROW_IN, ONE_FACE_IN, FACE_SEEN_IN, GOES_ON_IN = 0.25, 0.75, 3.0, 24.0


def _spans_of(rings: Sequence[np.ndarray], at: float, k: int) -> List[Tuple[float, float]]:
    """The stretches of concrete on one straight cut: along axis 1-k at `at` of axis k."""
    xs: List[float] = []
    for r in rings:
        a, b = r[:-1], r[1:]
        hit = (a[:, k] > at) != (b[:, k] > at)
        if hit.any():
            p, q = a[hit], b[hit]
            xs += (p[:, 1 - k] + (at - p[:, k]) * (q[:, 1 - k] - p[:, 1 - k]) / (q[:, k] - p[:, k])).tolist()
    xs.sort()
    return list(zip(xs[0::2], xs[1::2]))


def sides(centre: Pt, angle: float, long_in: float, short_in: float, U, ppi: float, others: Sequence[Sequence[Sequence[float]]] = ()) -> Dict[str, Optional[float]]:
    """Where the architect's concrete stops to each side of a column, measured from the column's own face there (inches, more than 0 = his goes on
    past it): {"u+", "u-" (its two ends), "v+", "v-" (its two long sides)}. None where that face does not show: the concrete runs on, or what
    lies past the column is another structural member (`others`) or a wall that runs across. Cut row by row, so the face is found wherever it
    is and not only where it was expected."""
    fr = _Frame(centre, angle, ppi)
    rings = _rings(U, fr)
    half = (long_in / 2, short_in / 2)
    out: Dict[str, Optional[float]] = {"u+": None, "u-": None, "v+": None, "v-": None}
    raw: Dict[str, Tuple[float, List[float]]] = {}
    for k, name in ((0, "u"), (1, "v")):                              # along u the cuts lie at one v each, and the other way round
        h, across = half[k], half[1 - k]
        n = max(int(2 * across / ROW_IN), 1)
        rows = [-across + (i + 0.5) * 2 * across / n for i in range(n)]
        stops: Dict[str, List[Tuple[float, float]]] = {"+": [], "-": []}
        for at in rows:
            near = max(_spans_of(rings, at, 1 - k), key=lambda q: min(q[1], h) - max(q[0], -h), default=None)
            if near is None or min(near[1], h) - max(near[0], -h) < 1.0:
                continue
            stops["+"].append((near[1] - h, at))
            stops["-"].append((-h - near[0], at))
        for way, got in stops.items():
            got = sorted(q for q in got if q[0] <= GOES_ON_IN)
            best: Tuple[float, float, List[float]] = (0.0, 0.0, [])
            j = 0
            for i in range(len(got)):
                while got[i][0] - got[j][0] > ONE_FACE_IN:
                    j += 1
                seen, mid = (i - j + 1) * 2 * across / n, got[(i + j) // 2][0]
                if seen > best[0] + 0.5 or (seen > best[0] - 0.5 and abs(mid) < abs(best[1])):
                    best = (seen, mid, [q[1] for q in got[j:i + 1]])
            if best[0] >= min(FACE_SEEN_IN, 1.2 * across):
                raw[name + way] = (best[1], best[2])
    theirs = [q for q in (_poly_in(fr, p) for p in others if len(p) >= 3) if q is not None]
    for side, (off, at) in raw.items():
        k, sign = (0 if side[0] == "u" else 1), (1.0 if side[1] == "+" else -1.0)
        if off > ONE_FACE_IN and _is_other(rings, theirs, k, sign, half, off, at, raw):
            continue
        out[side] = off
    return out


def _poly_in(fr: _Frame, p):
    from shapely.geometry import Polygon
    g = Polygon(fr.to(p)).buffer(0)
    return None if g.is_empty else g


def _is_other(rings, theirs, k: int, sign: float, half, off: float, at: Sequence[float], raw) -> bool:
    """Whether the concrete between a column's face and the place it stops is another member's, or a wall that runs across the column's end."""
    from shapely.geometry import box
    from shapely.ops import unary_union
    a, b = sorted((sign * half[k], sign * (half[k] + off)))
    lo, hi = min(at), max(at)
    strip = box(a, lo, b, hi) if k == 0 else box(lo, a, hi, b)
    if theirs and strip.area > 0 and unary_union(theirs).intersection(strip).area >= 0.6 * strip.area:
        return True
    side = "v" if k == 0 else "u"
    mid = (lo + hi) / 2
    for way, s in (("+", 1.0), ("-", -1.0)):
        if side + way not in raw:
            continue
        face = half[1 - k] + raw[side + way][0]                       # how far his column reaches to that side
        past = cuts = 0
        for i in range(8):
            d = a + (i + 0.5) * (b - a) / 8
            run = next((q for q in _spans_of(rings, d, k) if q[0] <= mid <= q[1]), None)
            cuts += 1
            past += run is not None and (run[1] if s > 0 else -run[0]) > face + 3.0
        if cuts and past >= 0.5 * cuts:
            return True
    return False


def shows(centre: Pt, angle: float, long_in: float, short_in: float, U, ppi: float, tol_in: float) -> Tuple[bool, bool]:
    """Whether a face of the concrete lies on a face of the member (along its length, across it): where it does, that place is proven."""
    fr = _Frame(centre, angle, ppi)
    E = _edges(U, fr, max(long_in, short_in))
    on = lambda es, at, half: any(abs(e[0] - at) <= tol_in and _over(e, -half, half) >= 0.45 for e in es)         # noqa: E731
    return (on(E["u+"], long_in / 2, short_in / 2) or on(E["u-"], -long_in / 2, short_in / 2),
            on(E["v+"], short_in / 2, long_in / 2) or on(E["v-"], -short_in / 2, long_in / 2))


def stands_out(centre: Pt, angle: float, long_in: float, short_in: float, U, ppi: float) -> Dict[str, Any]:
    """How far a member reaches out of the concrete: {"out_in", "dx", "dy" (the way it reaches out, on the sheet), "share" (of it that is outside)}.
    Measured from each of its four faces inward to the concrete, over the greater part of that face."""
    fr = _Frame(centre, angle, ppi)
    R = _Raster(U, fr, long_in / 2 + 1, short_in / 2 + 1)
    i0, i1 = int(round((R.hu - long_in / 2) / CELL_IN)), int(round((R.hu + long_in / 2) / CELL_IN))
    j0, j1 = int(round((R.hv - short_in / 2) / CELL_IN)), int(round((R.hv + short_in / 2) / CELL_IN))
    M = R.m[i0:i1, j0:j1]
    share = 1.0 - float(M.mean()) if M.size else 0.0
    best = (0.0, 0.0, 0.0)
    for A, (wu, wv) in ((M, (-1, 0)), (M[::-1], (1, 0)), (M.T, (0, -1)), (M.T[::-1], (0, 1))):
        first = np.where(A.any(0), A.argmax(0), A.shape[0])              # cells before the concrete, row by row from this face
        deep = float(np.sort(first)[int(0.6 * (len(first) - 1))]) * CELL_IN if len(first) else 0.0
        if deep > best[0]:
            best = (deep, wu, wv)
    if best[0] == 0.0 and share > 0:                                   # out at a corner only: the side of a square of that size
        best = (math.sqrt(share * long_in * short_in), 0.0, 0.0)
    x, y = fr.way(best[1], best[2])
    return {"out_in": best[0], "dx": x, "dy": y, "share": share}


# ---- a wall

def wall_faces(centre: Pt, angle: float, long_in: float, thick_in: float, U, ppi: float, tol_in: float, reach_in: float = 24.0) -> Dict[str, Any]:
    """A wall cut across at every inch: {"runs": [{"from", "to" (inches along it), "lo", "hi" (its two faces from the structural ones, None where a
    face does not show)}], "bare": [(from, to)] with no concrete across from it, "crossed": inches where another wall runs through}."""
    fr = _Frame(centre, angle, ppi)
    half = thick_in / 2
    s = CELL_IN / 2
    R = _Raster(U, fr, long_in / 2 + 1, half + reach_in + 2, s)
    n = max(int(long_in), 1)
    cuts: List[Tuple[float, Optional[Tuple[Optional[float], Optional[float]]]]] = []
    far = half + reach_in
    for k in range(n):
        u = -long_in / 2 + (k + 0.5) * long_in / n
        col = R.m[min(max(int((u + R.hu) / s), 0), R.nu - 1)]
        d = np.diff(np.concatenate(([0], col.astype(np.int8), [0])))
        spans = [(a * s - R.hv, b * s - R.hv) for a, b in zip(np.nonzero(d == 1)[0], np.nonzero(d == -1)[0]) if (b - a) * s >= THIN_IN - CELL_IN]
        near = max(spans, key=lambda q: (min(min(q[1], half) - max(q[0], -half), 0.0) if min(q[1], half) <= max(q[0], -half) else min(q[1], half) - max(q[0], -half), -abs(q[0] + q[1])), default=None)
        if near is None or max(near[0] - half, -half - near[1]) > reach_in:
            cuts.append((u, None))
        else:
            cuts.append((u, (near[0] + half if near[0] > -far else None, near[1] - half if near[1] < far else None)))
    runs: List[Dict[str, Any]] = []
    bare: List[Tuple[float, float]] = []
    step = long_in / max(n, 1)
    for u, c in cuts:
        a, b = u - step / 2, u + step / 2
        if c is None:
            if bare and abs(bare[-1][1] - a) < 1e-6:
                bare[-1] = (bare[-1][0], b)
            else:
                bare.append((a, b))
            continue
        same = lambda x, y: (x is None) == (y is None) and (x is None or abs(x - y) <= CELL_IN * 1.01)       # noqa: E731
        if runs and abs(runs[-1]["to"] - a) < 1e-6 and same(runs[-1]["lo"], c[0]) and same(runs[-1]["hi"], c[1]):
            runs[-1]["to"] = b
        else:
            runs.append({"from": a, "to": b, "lo": c[0], "hi": c[1]})
    return {"runs": runs, "bare": bare, "way": fr.way(0.0, 1.0), "along": fr.way(1.0, 0.0), "length_in": long_in, "thick_in": thick_in}


def side_words(dx: float, dy: float) -> str:
    """The way of (dx, dy) on the sheet as it is printed: "to the left", "up and to the right"."""
    if math.hypot(dx, dy) < 1e-6:
        return ""
    a = math.degrees(math.atan2(-dy, dx)) % 360.0
    names = ("to the right", "up and to the right", "up", "up and to the left", "to the left", "down and to the left", "down", "down and to the right")
    k = int(((a + 22.5) % 360.0) // 45.0)
    if k % 2 and min(abs(dx), abs(dy)) < 0.35 * max(abs(dx), abs(dy)):
        k = int(((a + 45.0) % 360.0) // 90.0) * 2
    return names[k]


__all__ = ["THIN_IN", "whole", "solid", "bodies_of", "fit", "sides", "shows", "stands_out", "wall_faces", "side_words"]
