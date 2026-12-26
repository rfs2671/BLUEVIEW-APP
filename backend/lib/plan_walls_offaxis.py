"""WALLS DRAWN AT AN ANGLE OR CURVED, on a layered plan's wall layers (2026-12-24, walls on any set).

lib.plan_walls reads the faces drawn along the sheet's two axes. A wall turned by any other angle, and a curved one (two
arcs round one centre), is the same thing seen in another frame: here its faces are turned (or unrolled) into that frame
and paired by the SAME rules (plan_walls.bands, join_runs, take_corners), so its length is its centre line's and a
straight plan turned by any angle keeps every length.

What pairs with nothing and is no hatch is returned with its feet: named, never dropped.

Pure of the database and of R2.
"""
from __future__ import annotations

import math
from collections import defaultdict
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from lib import plan_walls as W

Pt = Tuple[float, float]
#: strokes whose directions differ by less than this (degrees) are drawn in one frame
ANGLE_TOL = 0.5
#: a family of at least this many strokes of one direction and one length, each shorter than HATCH_STROKE_MAX_IN, is hatch
HATCH_FAMILY = 5
#: a curve is an arc when its quarter points lie on the circle of its ends and middle to this share of the radius
ARC_TOL = 0.02
#: an arc drawn as chords: at least this many, each turned by this many degrees from the one before
CHORDS, CHORD_TURN = 4, (0.5, 20.0)
#: arcs round centres this close (points) are round one centre
CENTRE_TOL_PT = 2.0
#: an arc's chunks as polygons turn no more than this each (degrees)
CHUNK_DEG = 7.5


def ink(page, wall_layers: Iterable[str] = (), only_named: bool = False) -> Tuple[List[Tuple[Pt, Pt]], List[Tuple[Pt, ...]]]:
    """(the straight strokes on no axis, the curves) drawn on the wall layers."""
    extra = W._upper_set(wall_layers)
    seg, cur = [], []
    for d in getattr(page, "drawings", None) or ():
        if not W.is_wall_layer(d.get("layer"), extra) or (
                only_named and W.own_layer_name(d.get("layer")).upper() not in extra):
            continue
        for it in d.get("items") or ():
            if it[0] == "l":
                (x1, y1), (x2, y2) = it[1], it[2]
                if abs(x2 - x1) >= 0.1 and abs(y2 - y1) >= 0.1:
                    seg.append(((float(x1), float(y1)), (float(x2), float(y2))))
            elif it[0] == "c" and len(it) >= 5:
                cur.append(tuple((float(p[0]), float(p[1])) for p in it[1:5]))
    return seg, cur


def _bez(c, t: float) -> Pt:
    if c[0] == "arc":
        (cx, cy, r), (a, b) = c[1], _sweep(c[1], c[2])
        return cx + r * math.cos(a + (b - a) * t), cy + r * math.sin(a + (b - a) * t)
    u = 1 - t
    k = (u ** 3, 3 * u * u * t, 3 * u * t * t, t ** 3)
    return sum(w * p[0] for w, p in zip(k, c)), sum(w * p[1] for w, p in zip(k, c))


def arc_of(c: Sequence[Pt]) -> Optional[Tuple[float, float, float, float, float]]:
    """(cx, cy, radius, from, to) of a curve that is an arc (angles in radians, from < to), or None."""
    if c and c[0] == "arc":
        return c[1] + _sweep(c[1], c[2])
    a, m, b = _bez(c, 0.0), _bez(c, 0.5), _bez(c, 1.0)
    k = _circle(a, m, b)
    if k is None or any(abs(math.dist(p, k[:2]) - k[2]) > max(0.3, ARC_TOL * k[2]) for p in (_bez(c, 0.25), _bez(c, 0.75))):
        return None
    return k + _sweep(k, [a, m, b])


def arcs_of_chords(segs: Sequence[Tuple[Pt, Pt]]) -> Tuple[List[Tuple[Pt, Pt]], List[Tuple[Pt, ...]]]:
    """(the strokes that are no arc, the arcs drawn as chains of short chords, as curves): at least CHORDS strokes end to
    end, each turned the same way from the one before by CHORD_TURN degrees, all their ends on one circle."""
    at: Dict[Tuple[int, int], List[int]] = defaultdict(list)
    key = lambda p: (int(round(p[0] * 2)), int(round(p[1] * 2)))                  # noqa: E731
    for i, (a, b) in enumerate(segs):
        at[key(a)].append(i)
        at[key(b)].append(i)

    def step(i, end):
        """the one other stroke at this end, and its far end"""
        o = [j for j in at[key(end)] if j != i]
        if len(o) != 1:
            return None
        a, b = segs[o[0]]
        return o[0], (b if key(a) == key(end) else a)
    head = lambda p, q: math.degrees(math.atan2(q[1] - p[1], q[0] - p[0]))        # noqa: E731
    turn = lambda x, y: (y - x + 180.0) % 360.0 - 180.0                           # noqa: E731
    used: set = set()
    arcs: List[Tuple[Pt, ...]] = []
    for i in range(len(segs)):
        if i in used:
            continue
        pts, ids = [segs[i][0], segs[i][1]], [i]
        for side in (0, 1):
            while True:
                got = step(ids[-1], pts[-1])
                if got is None or got[0] in ids or got[0] in used:
                    break
                t = turn(head(pts[-2], pts[-1]), head(pts[-1], got[1]))
                if not CHORD_TURN[0] <= abs(t) <= CHORD_TURN[1]:
                    break
                if len(pts) > 2 and abs(t - turn(head(pts[-3], pts[-2]), head(pts[-2], pts[-1]))) > max(1.0, 0.4 * abs(t)):
                    break
                ids.append(got[0])
                pts.append(got[1])
            pts.reverse()
            ids.reverse()
        if len(ids) < CHORDS:
            continue
        a, m, b = pts[0], pts[len(pts) // 2], pts[-1]
        c = _circle(a, m, b)
        if c is None or any(abs(math.dist(p, c[:2]) - c[2]) > max(0.3, ARC_TOL * c[2]) for p in pts):
            continue
        used.update(ids)
        arcs.append(("arc", c, pts))
    return [s for i, s in enumerate(segs) if i not in used], arcs


def _circle(a: Pt, m: Pt, b: Pt) -> Optional[Tuple[float, float, float]]:
    d = 2 * (a[0] * (m[1] - b[1]) + m[0] * (b[1] - a[1]) + b[0] * (a[1] - m[1]))
    if abs(d) < 1e-6:
        return None
    sq = [p[0] ** 2 + p[1] ** 2 for p in (a, m, b)]
    cx = (sq[0] * (m[1] - b[1]) + sq[1] * (b[1] - a[1]) + sq[2] * (a[1] - m[1])) / d
    cy = (sq[0] * (b[0] - m[0]) + sq[1] * (a[0] - b[0]) + sq[2] * (m[0] - a[0])) / d
    return cx, cy, math.hypot(a[0] - cx, a[1] - cy)


def _sweep(c: Tuple[float, float, float], pts: Sequence[Pt]) -> Tuple[float, float]:
    """(from, to), radians, from < to: the angle the points sweep round the centre, in their order."""
    ang = [math.atan2(p[1] - c[1], p[0] - c[0]) for p in pts]
    tot = sum((y - x + math.pi) % (2 * math.pi) - math.pi for x, y in zip(ang, ang[1:]))
    return tuple(sorted((ang[0], ang[0] + tot)))


def _box(ps: Iterable[Pt]) -> List[float]:
    xs, ys = zip(*ps)
    return [round(min(xs), 1), round(min(ys), 1), round(max(xs), 1), round(max(ys), 1)]


def _in_poly(p: Pt, q: Sequence[Pt], tol: float = 1.0) -> bool:
    """The point is in the convex polygon grown by tol."""
    sign = None
    n = len(q)
    for i in range(n):
        (x0, y0), (x1, y1) = q[i], q[(i + 1) % n]
        ln = math.hypot(x1 - x0, y1 - y0) or 1.0
        k = ((x1 - x0) * (p[1] - y0) - (y1 - y0) * (p[0] - x0)) / ln
        if abs(k) <= abs(tol):
            if tol < 0:
                return False
            continue
        if sign is None:
            sign = k > 0
        elif (k > 0) != sign:
            return False
    if tol < 0:
        return sign is not None
    xs, ys = [z[0] for z in q], [z[1] for z in q]
    return min(xs) - tol <= p[0] <= max(xs) + tol and min(ys) - tol <= p[1] <= max(ys) + tol


def _hatch(segs: Sequence[Tuple[Pt, Pt]], ppi: float) -> set:
    fam: Dict[Tuple[int, int], List[int]] = defaultdict(list)
    for i, (a, b) in enumerate(segs):
        ln = math.hypot(b[0] - a[0], b[1] - a[1])
        if ln < W.HATCH_STROKE_MAX_IN * ppi:
            fam[(int(round(math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 180.0)) % 180, int(round(ln)))].append(i)
    return {i for ix in fam.values() if len(ix) >= HATCH_FAMILY for i in ix}


def _frames(segs: Sequence[Tuple[Pt, Pt]]) -> List[Tuple[float, List[Tuple[Pt, Pt]]]]:
    """[(angle in radians, its strokes)]: the strokes grouped by direction, a direction and its perpendicular one frame."""
    got = sorted(((math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 90.0, math.hypot(b[0] - a[0], b[1] - a[1]), (a, b))
                  for a, b in segs), key=lambda g: (g[0], g[2]))
    out: List[List[Tuple[float, float, Tuple[Pt, Pt]]]] = []
    for g in got:
        if out and g[0] - out[-1][0][0] <= ANGLE_TOL:
            out[-1].append(g)
        else:
            out.append([g])
    if len(out) > 1 and out[0][0][0] + 90.0 - out[-1][-1][0] <= ANGLE_TOL:      # 89.9 and 0.1 are one direction
        out[0] = [(a - 90.0, ln, s) for a, ln, s in out.pop()] + out[0]
    return [(math.radians(sum(a * ln for a, ln, _s in g) / sum(ln for _a, ln, _s in g)), [s for _a, _l, s in g]) for g in out]


def _finish(w: Dict[str, Any], quads: List[List[Pt]], shape: str, deg: Optional[float]) -> Dict[str, Any]:
    w["quads"] = [[[round(x, 1), round(y, 1)] for x, y in q] for q in quads]
    w["pieces"] = [_box(q) for q in quads]
    w["skew_deg"] = deg
    w["shape"] = shape
    bx = _box(p for q in quads for p in q)
    w["axis"] = "h" if bx[2] - bx[0] >= bx[3] - bx[1] else "v"
    w["from_pt"] = w["to_pt"] = None
    w["center_pt"] = round((bx[1] + bx[3]) / 2 if w["axis"] == "h" else (bx[0] + bx[2]) / 2, 1)
    return w


def walls(segs: Sequence[Tuple[Pt, Pt]], curves: Sequence[Tuple[Pt, ...]], covers: Sequence[Tuple[float, float, float, float]],
          tags: Sequence[Tuple[str, Pt]], ppi: float, max_t_in: float, fits: Sequence[float], space, v,
          openings: Sequence[Tuple[float, float, float, float]] = (), thick: Optional[Dict[str, Optional[float]]] = None
          ) -> Tuple[List[Dict[str, Any]], List[Tuple[float, List[float]]], List[Tuple[int, int]]]:
    """(wall dicts, [(feet, box)] of the ink that is in none of them, [(tag index, wall index)]). `covers`: the boxes of
    the walls read along the axes (a stroke inside one is its hatch); `tags`: [(text, where a leader ends)]; `thick`: {tag: its
    type's thickness}. A wall no tag settles as one wall or two (W.OneOrTwo) carries "_doubt", the reason."""
    out: List[Dict[str, Any]] = []
    left: List[Tuple[float, List[float]]] = []
    named: List[Tuple[int, int]] = []
    inside = lambda x, y: any(b[0] - 0.5 <= x <= b[2] + 0.5 and b[1] - 0.5 <= y <= b[3] + 0.5 for b in covers)   # noqa: E731
    segs, chords = arcs_of_chords(segs)
    curves = list(curves) + chords
    drop = _hatch(segs, ppi)
    segs = [s for i, s in enumerate(segs) if i not in drop
            and not inside((s[0][0] + s[1][0]) / 2, (s[0][1] + s[1][1]) / 2)]

    def types_in(quads):
        on = [k for k, (_t, p) in enumerate(tags) if any(_in_poly(p, q) for q in quads)]
        return on, sorted({tags[k][0] for k in on})

    def give(w, quads, shape, deg):
        on, types = types_in(quads)
        w["tags"] = sorted(tags[k][0] for k in on)
        if len(types) == 1:
            w.update(status=W.TYPED, type=types[0], why="")
        elif types:
            w.update(status=W.AMBIGUOUS, type=None, why="tags of different types: " + ", ".join(types))
        else:
            w.update(status=W.UNTYPED, type=None, why="no wall-type tag reaches this wall")
        named.extend((k, len(out)) for k in on)
        out.append(_finish(w, quads, shape, deg))
    found: List[List[Pt]] = []
    size = lambda f: -sum(math.dist(a, b) for a, b in f[1])                      # noqa: E731
    for ang, mine in sorted(_frames(segs), key=lambda f: (round(size(f), 1), f[0])):
        mine = [(a, b) for a, b in mine if not any(_in_poly(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), q, -0.5) for q in found)]
        c, s = math.cos(ang), math.sin(ang)
        turn = lambda p: (p[0] * c + p[1] * s, -p[0] * s + p[1] * c)              # noqa: E731
        back = lambda x, y: (x * c - y * s, x * s + y * c)                        # noqa: E731
        lines: Dict[str, List[Tuple[float, float, float]]] = {"h": [], "v": []}
        for a, b in mine:
            (x0, y0), (x1, y1) = turn(a), turn(b)
            if abs(x1 - x0) >= abs(y1 - y0):
                lines["h"].append(((y0 + y1) / 2, min(x0, x1), max(x0, x1)))
            else:
                lines["v"].append(((x0 + x1) / 2, min(y0, y1), max(y0, y1)))
        fill = W.fill_strokes(lines, ppi)
        lines = {ax: [ln for i, ln in enumerate(lines[ax]) if i not in fill[ax]] for ax in ("h", "v")}
        th_ = {t: float(x) if x else None for t, _p in tags for x in ((thick or {}).get(t),)}
        said = [(*turn(p), th_[t]) for t, p in tags]
        side = W.OneOrTwo({"h": said, "v": [(y, x, th) for x, y, th in said]}, ppi, th_)
        for _again in range(2):
            aside: List[Dict[str, Any]] = []
            pieces = [W.Piece(ax, s_, e_, a_, b_) for ax in ("h", "v") for s_, e_, a_, b_ in
                      W.bands(lines[ax], ppi, max_t_in, (), fits, lines["v" if ax == "h" else "h"], aside=aside,
                              side=side, axis=ax)]
            if side.settled or not side.seen:
                break
            side.settle()
        across = W.inside_perpendicular(pieces)
        pieces = [p for p, x in zip(pieces, across) if not x]
        pieces = [p for p in pieces if p.length >= p.t and not W.in_the_gap(p, pieces)]
        if pieces:
            run_of, joints = W.join_runs(pieces, ppi, (), lines, max_t_in, None)
            runs: Dict[int, List[int]] = defaultdict(list)
            for i, r in enumerate(run_of):
                runs[r].append(i)
            ws = [W._wall(runs[r], [], pieces, joints, [], ppi, v, None, {}) for r in sorted(runs)]
            ws = W.merge_overlaps(ws, fits, ppi, None, v)
            ws = W.take_corners(ws, ppi, None, (), lines)
            W.once_at_crossings(ws, ppi, lines)
        else:
            ws = []
        boxes = []
        for w in ws:
            boxes += W._wall_boxes(w)
            quads = []
            for q in w["_ps"]:
                x0, y0, x1, y1 = q.rect()
                quads.append([back(x0, y0), back(x1, y0), back(x1, y1), back(x0, y1)])
            found += quads
            ax = w["axis"]                                    # (its axis in this turned frame: give() names the page's)
            give(w, quads, "at an angle", round(math.degrees(ang), 2))
            why = side.doubted(dict(w, axis=ax))
            if why:
                w["_doubt"] = why
        for ax, c_, a_, b_ in W.unread_lines(lines, boxes, ppi):
            ends = (back(a_, c_), back(b_, c_)) if ax == "h" else (back(c_, a_), back(c_, b_))
            left.append(((b_ - a_) / ppi / 12, _box(ends)))
    # curves: every arc round one centre, unrolled along the angle
    groups: List[Dict[str, Any]] = []
    for cv in curves:
        m = _bez(cv, 0.5)
        if inside(*m):
            continue
        a = arc_of(cv)
        ln = sum(math.dist(_bez(cv, k / 8), _bez(cv, (k + 1) / 8)) for k in range(8))
        if a is None:
            if ln >= W.UNREAD_MIN_IN * ppi:
                left.append((ln / ppi / 12, _box(_bez(cv, k / 8) for k in range(9))))
            continue
        g = next((g for g in groups if math.dist(g["at"], a[:2]) <= CENTRE_TOL_PT), None)
        if g is None:
            g = {"at": a[:2], "arcs": []}
            groups.append(g)
        g["arcs"].append(a[2:])
    for g in groups:
        k = max(r for r, _a, _b in g["arcs"])
        base = min(a for _r, a, _b in g["arcs"])
        turns = lambda a: (a - base) % (2 * math.pi)                              # noqa: E731
        lines = [(r, turns(a) * k, turns(a) * k + (b - a) * k) for r, a, b in g["arcs"]]
        ps = [p for p in W.bands(lines, ppi, max_t_in, (), fits) if (p[3] - p[2]) / k * (p[0] + p[1]) / 2 >= p[1] - p[0]]
        cx, cy = g["at"]
        pt = lambda r, a: (cx + r * math.cos(a + base), cy + r * math.sin(a + base))      # noqa: E731
        done = []
        for s_, e_, a_, b_ in W.bands(lines, ppi, max_t_in, (), fits) if ps else ():
            if (s_, e_, a_, b_) not in ps:
                continue
            mid = (s_ + e_) / 2
            ln = (b_ - a_) / k * mid
            n = max(1, int(math.ceil(math.degrees((b_ - a_) / k) / CHUNK_DEG)))
            quads = []
            for i in range(n):
                u0, u1 = (a_ + (b_ - a_) * i / n) / k, (a_ + (b_ - a_) * (i + 1) / n) / k
                quads.append([pt(s_, u0), pt(e_, u0), pt(e_, u1), pt(s_, u1)])
            lf = round(ln / ppi / 12, 2)
            done.append((a_, s_, b_, e_))
            give({"thick_in": round((e_ - s_) / ppi, 2), "drawn_lf": lf, "joint_lf": 0.0, "opening_lf": 0.0, "lf": lf,
                  "viewport": v.title}, quads, "curved", None)
        for _ax, r, a_, b_ in W.unread_lines({"h": lines, "v": []}, done, ppi):
            left.append(((b_ - a_) / k * r / ppi / 12, _box(pt(r, (a_ + (b_ - a_) * i / 8) / k) for i in range(9))))
    # a door's leaf or swing drawn on the wall layer is the door's
    left = [(f, r) for f, r in left if not any(b[0] - 2 <= (r[0] + r[2]) / 2 <= b[2] + 2 and b[1] - 2 <= (r[1] + r[3]) / 2 <= b[3] + 2
                                               for b in openings)]
    return out, left, named


__all__ = ["ink", "walls", "arc_of"]
