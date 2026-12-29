"""WHAT A SKIPPED OUTLINE IS, PROVEN ON THE DRAWING (so that nobody is asked "Is this a column?" about it).

lib.plan_structural_concrete names two things it skipped as something else than a column: a note symbol, and the end of a
hatched wall. A name is not a proof. Here each is looked at again, and `proven` is said only where the drawing carries every
part of the evidence. A real column at the end of a wall is common: anything missing leaves the question.

  A NOTE SYMBOL (a material bubble): its outline closes and is made of curves alone, no straight side; it is a cloud, with
      two inward corners or more (no column, round or oval, has one); a round solid dot stands in it, and a leader from well
      outside ends on that dot.
  A WALL'S END: every hatch line of the patch lies in a long straight hatched band that runs into it without missing a line -
      the same direction, the same spacing, the same two faces - and stops only at those faces or at a drawn line that ends the
      band; no line divides the patch from its band except the side of a column that is itself read; no concrete dots in it.

That the architect draws no column at the place is the third part, and is lib.plan_column_proof's to say.
Pure of the database and of the file; it reads the page's ink."""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

#: the corners of an outline drawn in several arcs meet within this (points)
JOIN_PT = 1.5
#: an inward corner turns at least this much (degrees), and a cloud has at least this many
INWARD_DEG, INWARD_MIN = 15.0, 2
#: the dot fills this share of the circle round it, and is this share of the bubble's short side across
DOT_ROUND, DOT_SHARE = 0.85, (0.08, 0.6)
#: the leader ends this near the dot's centre (in dot radii), and starts this far off (in bubble lengths)
LEADER_ON, LEADER_FAR = 1.3, 1.5
DARK_MAX = 90.0

#: hatch lines are parallel within this (degrees)
SAME_DEG = 2.0
#: an end of a hatch line lies on a face, or on the line that ends the band, within this (points)
ON_PT = 1.3
#: a band: this many lines one after the other, and this many times as long as it is thick
BAND_LINES, BAND_LONG = 6, 3.0
#: this many small pieces in the patch are a concrete's dots (one or two are the clipped tips of a hatch)
DOTS_MIN = 3
#: how far round the patch its bands are looked for (inches)
LOOK_IN = 400.0


def _lum(c) -> float:
    if not c:
        return 0.0
    v = [float(x) for x in c][:3]
    m = sum(v) / len(v)
    return m * 255.0 if max(v) <= 1.0 else m


# ── a note symbol ───────────────────────────────────────────────────────────

def _cubic(it, n: int = 8) -> List[Tuple[float, float]]:
    p0, c1, c2, p3 = it[1], it[2], it[3], it[4]
    return [tuple((1 - t) ** 3 * p0[i] + 3 * (1 - t) ** 2 * t * c1[i] + 3 * (1 - t) * t * t * c2[i] + t ** 3 * p3[i] for i in (0, 1))
            for t in (k / n for k in range(n + 1))]


def _closed_of_curves(arcs: List[List[Tuple[float, float]]]) -> Optional[List[Tuple[List[Tuple[float, float]]]]]:
    """The arcs in order round one closed outline, each end meeting the next arc's start, or None. Every arc is used."""
    left = [list(a) for a in arcs]
    out = [left.pop(0)]
    while left:
        end = out[-1][-1]
        k = min(range(len(left)), key=lambda i: min(math.dist(end, left[i][0]), math.dist(end, left[i][-1])))
        a = left.pop(k)
        if math.dist(end, a[-1]) < math.dist(end, a[0]):
            a.reverse()
        if math.dist(end, a[0]) > JOIN_PT:
            return None
        out.append(a)
    return out if math.dist(out[-1][-1], out[0][0]) <= JOIN_PT else None


def _inward_corners(ring: Sequence[Sequence[Tuple[float, float]]]) -> int:
    pts = [p for a in ring for p in a]
    turn = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(pts, pts[1:] + pts[:1]))
    way, n = (1.0 if turn > 0 else -1.0), 0
    for a, b in zip(ring, list(ring[1:]) + [ring[0]]):
        ux, uy = a[-1][0] - a[-2][0], a[-1][1] - a[-2][1]
        vx, vy = b[1][0] - b[0][0], b[1][1] - b[0][1]
        n += way * math.degrees(math.atan2(ux * vy - uy * vx, ux * vx + uy * vy)) <= -INWARD_DEG
    return n


def note_symbol(page, box: Sequence[float]) -> bool:
    """Is the drawing in `box` a material bubble: a cloud of curves, a solid dot in it, a leader that ends on the dot?"""
    from shapely.geometry import MultiPoint, Polygon
    from shapely.ops import unary_union
    x0, y0, x1, y1 = (float(v) for v in box)
    w, h = x1 - x0, y1 - y0
    if min(w, h) <= 0:
        return False
    pad = 0.15 * max(w, h)
    inside = lambda p, g=0.0: x0 - g <= p[0] <= x1 + g and y0 - g <= p[1] <= y1 + g      # noqa: E731
    arcs, fills, lines = [], [], []
    for d in page.drawings:
        r = d["rect"]
        if r[0] > x1 + pad or r[2] < x0 - pad or r[1] > y1 + pad or r[3] < y0 - pad or _lum(d.get("colour")) > DARK_MAX:
            continue
        if d.get("filled"):
            if inside(r[:2]) and inside(r[2:]):
                pts = [q for it in d["items"] if it[0] in "lc" for q in ([it[1], it[2]] if it[0] == "l" else _cubic(it))]
                if len(pts) >= 3:
                    fills.append(MultiPoint(pts).convex_hull.buffer(0.02))      # (a dot is often a fan of small triangles)
            continue
        for it in d["items"]:
            if it[0] == "c":
                c = _cubic(it)
                if all(inside(p, pad) for p in c) and max(math.dist(c[0], p) for p in c) >= 0.08 * max(w, h):
                    arcs.append(c)
            elif it[0] == "l":
                lines.append((it[1], it[2]))
    if len(arcs) < 3 or not fills:
        return False
    ring = _closed_of_curves(arcs)
    if ring is None or _inward_corners(ring) < INWARD_MIN:
        return False
    pts = [p for a in ring for p in a]
    if max(p[0] for p in pts) - min(p[0] for p in pts) < 0.85 * w or max(p[1] for p in pts) - min(p[1] for p in pts) < 0.85 * h:
        return False
    u = unary_union(fills)
    dots = []
    for g in getattr(u, "geoms", [u]):
        if g.geom_type != "Polygon" or g.is_empty:
            continue
        c = g.centroid
        R = max(math.dist((c.x, c.y), p) for p in g.exterior.coords)
        if DOT_SHARE[0] <= 2 * R / min(w, h) <= DOT_SHARE[1] and Polygon(g.exterior).area >= DOT_ROUND * math.pi * R * R:
            dots.append((c.x, c.y, R))
    return any(math.dist(e, (cx, cy)) <= LEADER_ON * R and math.dist(o, (cx, cy)) >= LEADER_FAR * max(w, h)
               for cx, cy, R in dots for e, o in _long_ends(lines))


def _long_ends(lines) -> List[Tuple[Tuple[float, float], Tuple[float, float]]]:
    """(one end, the end the line comes from), both ways; a leader drawn in two or three strokes that carry on is one line."""
    out = []
    for a, b in lines:
        for e, o in ((a, b), (b, a)):
            for _ in range(3):
                nxt = next((q if math.dist(p, o) <= 0.5 else p for p, q in lines
                            if (math.dist(p, o) <= 0.5) != (math.dist(q, o) <= 0.5) and {tuple(p), tuple(q)} != {tuple(e), tuple(o)}
                            and math.dist(e, q if math.dist(p, o) <= 0.5 else p) > math.dist(e, o)), None)
                if nxt is None:
                    break
                o = nxt
            out.append((e, o))
    return out


# ── the end of a hatched wall ───────────────────────────────────────────────

class _Hatch:
    """The hatch lines of one direction round a place, each as (offset across the hatch, from, to along it), by offset."""

    def __init__(self, H: np.ndarray, deg: float):
        r = math.radians(deg)
        self.d, self.n = np.array([math.cos(r), math.sin(r)]), np.array([-math.sin(r), math.cos(r)])
        a, b = H[:, :2] @ self.d, H[:, 2:] @ self.d
        self.o = (H[:, :2] @ self.n + H[:, 2:] @ self.n) / 2
        self.lo, self.hi = np.minimum(a, b), np.maximum(a, b)
        order = np.argsort(self.o)
        self.o, self.lo, self.hi, self.at = self.o[order], self.lo[order], self.hi[order], order

    def xy(self, o: float, p: float) -> np.ndarray:
        return self.n * o + self.d * p


def _bands(h: _Hatch, own: np.ndarray, s: float) -> List[Dict[str, Any]]:
    """Runs of six lines or more outside the patch, one after the other at the hatch's spacing, whose two ends lie on two
    straight parallel faces: {"lo": (at 0, slope), "hi": ..., "from", "to" (offsets)}."""
    idx = [i for i in range(len(h.o)) if not own[i]]
    after: Dict[int, List[int]] = {}
    for i in idx:
        after[i] = [j for j in idx if 0.8 * s <= h.o[j] - h.o[i] <= 1.2 * s and abs((h.lo[j] - h.lo[i]) - (h.hi[j] - h.hi[i])) <= ON_PT
                    and abs(h.lo[j] - h.lo[i]) <= 12.0 * s]
    out, seen = [], set()
    for i in idx:
        for j in after[i]:
            if (i, j) in seen:
                continue
            k = h.lo[j] - h.lo[i]
            run = [i, j]
            while True:
                last = run[-1]
                nx = [q for q in after[last] if abs((h.lo[q] - h.lo[last]) - k * (h.o[q] - h.o[last]) / (h.o[j] - h.o[i])) <= ON_PT]
                if not nx:
                    break
                run.append(nx[0])
            seen |= set(zip(run, run[1:]))
            if len(run) < BAND_LINES:
                continue
            o, lo, hi = h.o[run], h.lo[run], h.hi[run]
            fl, fh = np.polyfit(o, lo, 1), np.polyfit(o, hi, 1)
            if np.abs(np.polyval(fl, o) - lo).max() > ON_PT or np.abs(np.polyval(fh, o) - hi).max() > ON_PT:
                continue
            face = h.xy(1.0, fl[0]) / np.hypot(*h.xy(1.0, fl[0]))          # along the wall
            length = float((o[-1] - o[0]) * np.hypot(1.0, fl[0]))
            across = np.array([-face[1], face[0]])
            thick = float(np.median(np.abs((hi - lo) * (h.d @ across))))
            if thick <= 0 or length < BAND_LONG * thick:
                continue
            out.append({"lo": fl, "hi": fh, "from": float(o[0]), "to": float(o[-1]), "face": face, "thick": thick})
    return out


def _on_line(p, segs: np.ndarray, skip_deg: Sequence[float]) -> bool:
    """Does the point lie on a drawn straight line that runs in none of the directions `skip_deg` (degrees)?"""
    if not len(segs):
        return False
    v = segs[:, 2:] - segs[:, :2]
    L2 = np.maximum((v ** 2).sum(axis=1), 1e-9)
    t = np.clip(((p - segs[:, :2]) * v).sum(axis=1) / L2, 0.0, 1.0)
    near = np.hypot(*(segs[:, :2] + v * t[:, None] - p).T) <= ON_PT
    ang = np.degrees(np.arctan2(v[:, 1], v[:, 0])) % 180.0
    for a in skip_deg:
        off = np.abs(ang - a % 180.0)
        near &= np.minimum(off, 180.0 - off) > 10.0
    return bool(near.any())


def wall_end(ink: Dict[str, Any], box: Sequence[float], ppi: Optional[float], members: Sequence[Sequence[Sequence[float]]] = ()) -> bool:
    """Is the hatched patch in `box` nothing but the end of the long hatched band, or bands, that run into it? `members`: the
    outlines of the columns and walls that were read (the side of one may cross the band)."""
    H, segs, dots = (np.asarray(ink.get(k) if ink.get(k) is not None else [], dtype=float) for k in ("hatch", "segs", "speckle"))
    if not ppi or not len(H):
        return False
    H, segs, dots = H.reshape(-1, 4), segs.reshape(-1, 4), dots.reshape(-1, 2)
    x0, y0, x1, y1 = (float(v) for v in box)
    if len(dots) and ((dots[:, 0] >= x0) & (dots[:, 0] <= x1) & (dots[:, 1] >= y0) & (dots[:, 1] <= y1)).sum() >= DOTS_MIN:
        return False
    mid = (H[:, :2] + H[:, 2:]) / 2
    r = LOOK_IN * ppi
    H = H[(mid[:, 0] >= x0 - r) & (mid[:, 0] <= x1 + r) & (mid[:, 1] >= y0 - r) & (mid[:, 1] <= y1 + r)]
    mid = (H[:, :2] + H[:, 2:]) / 2
    ang = np.degrees(np.arctan2(H[:, 3] - H[:, 1], H[:, 2] - H[:, 0])) % 180.0
    mine = (mid[:, 0] >= x0 - 0.5) & (mid[:, 0] <= x1 + 0.5) & (mid[:, 1] >= y0 - 0.5) & (mid[:, 1] <= y1 + 0.5)
    if int(mine.sum()) < 3:
        return False
    deg = float(np.median(ang[mine]))
    off = np.abs(ang - deg)
    off = np.minimum(off, 180.0 - off)
    if (off[mine] > SAME_DEG).any():                 # another hatch, or crossed lines: something of its own
        return False
    keep = off <= SAME_DEG
    h = _Hatch(H[keep], deg)
    own = mine[keep][h.at]
    steps = np.diff(np.sort(h.o[own]))
    steps = steps[steps > 0.5]
    if not len(steps):
        return False
    s = float(np.median(steps))
    bands = _bands(h, own, s)
    used: List[Dict[str, Any]] = []
    todo = [i for i in range(len(h.o)) if own[i]]
    offs = sorted({round(float(h.o[i]), 1) for i in todo})
    for b in bands:                                   # the patch's lines go on from the band's, none missing between
        reach = []
        for way, at in ((1, b["to"]), (-1, b["from"])):
            cur, got = at, []
            for o in (offs if way > 0 else offs[::-1]):
                if way * (o - cur) > 0.3 * s:
                    if way * (o - cur) > 1.2 * s:
                        break
                    if not 0.8 * s <= way * (o - cur):
                        got = []
                        break
                    if not any(abs(h.o[i] - o) <= 0.1 and h.lo[i] < np.polyval(b["hi"], o) - ON_PT and h.hi[i] > np.polyval(b["lo"], o) + ON_PT
                               for i in todo):
                        break
                    cur = o
                    got.append(o)
            if got:
                reach.append((min(got), max(got)))
        if reach:
            used.append(dict(b, span=reach))
    if not used:
        return False
    hatch_deg = math.degrees(math.atan2(h.d[1], h.d[0]))
    ends: List[Tuple[Dict[str, Any], float]] = []
    for i in todo:                                    # every line lies in the bands, and stops at a face or at a drawn end
        o = float(h.o[i])
        strips = sorted((float(np.polyval(b["lo"], o)), float(np.polyval(b["hi"], o)), k) for k, b in enumerate(used)
                        if any(a - 0.2 <= o <= z + 0.2 for a, z in b["span"]))
        cur = float(h.lo[i])
        if not strips or cur < strips[0][0] - ON_PT:
            return False
        last = None
        for a, z, k in strips:
            if z > cur + ON_PT and a <= cur + ON_PT and cur < h.hi[i] - ON_PT:
                cur, last = z, k
        if last is None or h.hi[i] > cur + ON_PT:
            return False
        for p, faces in ((float(h.lo[i]), [a for a, _z, _k in strips] + [z for _a, z, _k in strips]),
                         (float(h.hi[i]), [z for _a, z, _k in strips] + [a for a, _z, _k in strips])):
            if min(abs(p - f) for f in faces) <= ON_PT:
                continue
            k = next((k for a, z, k in strips if a - ON_PT <= p <= z + ON_PT), None)
            face = used[k]["face"] if k is not None else None
            if face is None or not _on_line(h.xy(o, p), segs, (hatch_deg, math.degrees(math.atan2(face[1], face[0])))):
                return False
            ends.append((used[k], float(h.xy(o, p) @ face)))
    return not any(_divided(h, b, s, segs, members, [e for q, e in ends if q is b]) for b in used)


def _divided(h: _Hatch, b: Dict[str, Any], s: float, segs: np.ndarray, members, ends: Sequence[float]) -> bool:
    """Is a line drawn across the band from face to face where the patch goes on from it, or in the patch before its end? A
    column drawn at a wall's end has such a line. The side of a column that is itself read is not one."""
    from shapely.geometry import Point, Polygon
    if not len(segs):
        return False
    face, across = b["face"], np.array([-b["face"][1], b["face"][0]])
    # the band's two faces, as distances across it
    om = (b["from"] + b["to"]) / 2
    c0, c1 = sorted((float(h.xy(om, float(np.polyval(b["lo"], om))) @ across), float(h.xy(om, float(np.polyval(b["hi"], om))) @ across)))
    step = s * math.hypot(1.0, float(b["lo"][0]))
    lo = min(float(h.xy(o, float(np.polyval(f, o))) @ face) for sp in b["span"] for o in sp for f in (b["lo"], b["hi"]))
    hi = max(float(h.xy(o, float(np.polyval(f, o))) @ face) for sp in b["span"] for o in sp for f in (b["lo"], b["hi"]))
    A, B = np.stack([segs[:, :2] @ face, segs[:, :2] @ across], 1), np.stack([segs[:, 2:] @ face, segs[:, 2:] @ across], 1)
    c_lo, c_hi = np.minimum(A[:, 1], B[:, 1]), np.maximum(A[:, 1], B[:, 1])
    m = (np.abs(c_lo - c0) <= 2 * ON_PT) & (np.abs(c_hi - c1) <= 2 * ON_PT) & (np.abs(A[:, 0] - B[:, 0]) <= 0.5 * (c1 - c0))
    polys = [Polygon([tuple(map(float, p)) for p in q]) for q in members if len(q) >= 3]
    for a, z in zip(A[m], B[m]):
        at = (a[0] + z[0]) / 2
        if not lo - step <= at <= hi + step:
            continue
        if any(abs(at - e) <= max(3.0, 0.25 * (c1 - c0)) for e in ends):      # the line the band ends at
            continue
        p = Point(*(face * at + across * (c0 + c1) / 2))
        if any(q.exterior.distance(p) <= 1.5 for q in polys):
            continue
        return True
    return False


__all__ = ["note_symbol", "wall_end"]
