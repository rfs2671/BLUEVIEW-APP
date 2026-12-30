"""Door openings read off the drawing itself: a LEAF (a thin closed rectangle as long as the door is wide) with a
SWING (a quarter circle round one of its ends) or a second leaf facing it (a pair), and the width printed beside it.

A door here is what is drawn, not what is tagged. Which drawn door a tag names is settled one tag to one opening
(`claim`); what is left over is a door with no tag. A width is taken from the text at the opening and checked against
the drawn leaf at the sheet's scale; missing or disagreeing, it is asked, never filled in.

Where the drawing has a layer named for doors only that layer is read, and a leaf alone on it is a door. With no such
layer a leaf needs a swing or a facing leaf, because a thin rectangle alone is also a shelf or a mullion.

A door drawn in a way this reader does not measure (one line and an arc, a dashed leaf, a leaf on another layer) is
never dropped: `unread_doors` finds its swing, on any layer, and it is named."""
from __future__ import annotations

import itertools
import logging
import math
import re
from collections import defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

from lib import plan_layer_words as plw

log = logging.getLogger(__name__)

#: a leaf is this long (inches), this thick
LEAF_IN = (10.0, 62.0)
THICK_IN = (0.6, 2.8)
#: the drawn leaf may be this much off the printed width (a frame's stop on each side)
WIDTH_TOL_IN = 3.0
#: the printed width and the wall opening drawn agree within this (inches)
AGREE_IN = 1.5
#: a leaf may be drawn this much short of its width: the frame's stops
FRAME_IN = 2.0
#: a swing must cover this much of the circle (degrees) to be a swing
SWING_DEG = 40
#: and this much, unbroken, to be one drawn round a corner of the leaf
CORNER_DEG = 70
#: how far a width's text may stand from its leaf, in leaf lengths
TEXT_REACH = 1.6
#: how far a tag may stand from the opening it names (inches)
TAG_REACH_IN = 60.0
#: a tag's symbol is no bigger than this round its middle (points)
TAG_SYMBOL_PT = 18.0
#: how far the word ELEVATOR may stand from the sliding panels it names (inches)
ELEVATOR_REACH_IN = 96.0
_WIDTH = re.compile(r"""^(?:\((\d)\))?\s*(\d{1,2})\s*(?:"|”|″)$""")

Point = Tuple[float, float]


def door_layers(page) -> List[str]:
    return sorted({d.get("layer") or "" for d in page.drawings if plw.is_door(d.get("layer"))})


def _dark(colour) -> bool:
    if not colour:
        return False
    vals = [c / 255.0 if max(colour) > 1.0 else c for c in colour]
    return sum(vals) / len(vals) < 0.35


def _coloured(colour) -> bool:
    if not colour:
        return False
    return min(c / 255.0 if max(colour) > 1.0 else c for c in colour) < 0.98


def _segments(drawings) -> List[Tuple[Point, Point]]:
    out = []
    for d in drawings:
        for it in d.get("items") or []:
            if it[0] == "l":
                out.append(((it[1][0], it[1][1]), (it[2][0], it[2][1])))
            elif it[0] == "re":
                r = it[1]
                c = [(r[0], r[1]), (r[2], r[1]), (r[2], r[3]), (r[0], r[3])]
                out += [(c[i], c[(i + 1) % 4]) for i in range(4)]
    return out


def find_leaves(segs: Sequence[Tuple[Point, Point]], ppi: float, capped_only: bool = True) -> List[Dict[str, Any]]:
    """Every thin closed rectangle of a leaf's length: two equal parallel sides a leaf's thickness apart, closed at
    both ends. [{"a", "b" (the two ends of its centre line), "len" (points)}]."""
    lo, hi = LEAF_IN[0] * ppi, LEAF_IN[1] * ppi
    tlo, thi = max(0.6, THICK_IN[0] * ppi), THICK_IN[1] * ppi
    longs, caps = [], defaultdict(list)
    for a, b in segs:
        n = math.dist(a, b)
        if lo <= n <= hi:
            if (b[0], b[1]) < (a[0], a[1]):
                a, b = b, a
            longs.append((a, b, n))
        elif tlo - 0.2 <= n <= thi + 0.2:
            m = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
            caps[(int(m[0] // 4), int(m[1] // 4))].append((m, n))

    def capped(p, q) -> bool:
        m, t = ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2), math.dist(p, q)
        return any(math.dist(m, cm) <= 0.8 and abs(ct - t) <= 0.8
                   for i in (-1, 0, 1) for j in (-1, 0, 1)
                   for cm, ct in caps.get((int(m[0] // 4) + i, int(m[1] // 4) + j), ()))
    # the two long sides of one leaf have their middles a thickness apart: cells that size keep a hatched sheet, with
    # hundreds of thousands of short lines, from being compared line with line
    cell = max(3.0, thi + 2.0)
    grid = defaultdict(list)
    for k, (a, b, n) in enumerate(longs):
        grid[(int((a[0] + b[0]) / 2 // cell), int((a[1] + b[1]) / 2 // cell))].append(k)
    out: List[Dict[str, Any]] = []
    kept: Dict[Tuple[int, int], List[Dict[str, Any]]] = defaultdict(list)
    for k, (a, b, n) in enumerate(longs):
        cx, cy = int((a[0] + b[0]) / 2 // cell), int((a[1] + b[1]) / 2 // cell)
        for i in (-1, 0, 1):
            for j in (-1, 0, 1):
                for m in grid.get((cx + i, cy + j), ()):
                    if m <= k:
                        continue
                    c, d, n2 = longs[m]
                    if abs(n - n2) > 0.8:
                        continue
                    if math.dist(a, c) > math.dist(a, d):
                        c, d = d, c
                    t1, t2 = math.dist(a, c), math.dist(b, d)
                    if not (tlo <= t1 <= thi and abs(t1 - t2) <= 0.6):
                        continue
                    ux, uy = (b[0] - a[0]) / n, (b[1] - a[1]) / n
                    if abs((c[0] - a[0]) * ux + (c[1] - a[1]) * uy) > 1.0 \
                            or capped_only and not (capped(a, c) and capped(b, d)):
                        continue
                    leaf = {"a": ((a[0] + c[0]) / 2, (a[1] + c[1]) / 2), "b": ((b[0] + d[0]) / 2, (b[1] + d[1]) / 2),
                            "len": (n + n2) / 2, "thick": (t1 + t2) / 2}
                    at = (int(leaf["a"][0] // 4), int(leaf["a"][1] // 4))
                    if not any(math.dist(leaf["a"], o["a"]) < 4 and math.dist(leaf["b"], o["b"]) < 4
                               for di in (-1, 0, 1) for dj in (-1, 0, 1) for o in kept.get((at[0] + di, at[1] + dj), ())):
                        out.append(leaf)
                        kept[at].append(leaf)
    return out


class _Ink:
    """Points along every drawn line with the line's direction, by cell, for the swing test."""

    def __init__(self, drawings):
        self.cells: Dict[Tuple[int, int], List[Tuple[float, float, float, float]]] = defaultdict(list)
        for d in drawings:
            for it in d.get("items") or []:
                if it[0] == "l":
                    self._line(it[1], it[2])
                elif it[0] == "c":
                    p0, c1, c2, p3 = it[1], it[2], it[3], it[4]
                    pts = []
                    for k in range(9):
                        t = k / 8
                        u = 1 - t
                        pts.append(tuple(u ** 3 * p0[i] + 3 * u * u * t * c1[i] + 3 * u * t * t * c2[i]
                                         + t ** 3 * p3[i] for i in (0, 1)))
                    for p, q in zip(pts, pts[1:]):
                        self._line(p, q)

    def _line(self, p, q):
        n = math.hypot(q[0] - p[0], q[1] - p[1])
        if n <= 0 or n > 40:                # an arc is drawn as short pieces; a long line is a wall
            return
        ux, uy = (q[0] - p[0]) / n, (q[1] - p[1]) / n
        steps = max(1, int(n // 2))
        for k in range(steps + 1):
            x, y = p[0] + (q[0] - p[0]) * k / steps, p[1] + (q[1] - p[1]) * k / steps
            self.cells[(int(x // 16), int(y // 16))].append((x, y, ux, uy))

    def near(self, x, y, r):
        for i in range(int((x - r) // 16), int((x + r) // 16) + 1):
            for j in range(int((y - r) // 16), int((y + r) // 16) + 1):
                yield from self.cells.get((i, j), ())


def swing_of(leaf: Dict[str, Any], ink: _Ink, ppi: float) -> Optional[Point]:
    """The hinge (one end of the leaf) a swing is drawn round, or None. The swing is a quarter circle whose radius is
    the leaf's length (or the opening's, a little more) running ON from the leaf's free end, drawn round the other end's
    middle or a corner of it. Of two ends with as much ink round them, the swing that runs on unbroken from the free end
    is the one. The leaf also gets "sweep": the way its free end moves to close, None when it swings both ways or no
    swing is drawn, and "open": how many degrees its swing runs (a leaf folded back on its wall is drawn 180 open).
    "shut" is where its free end stands when the door is shut, unless something is drawn round the hinge on both its sides (a
    piece of the swing of the next door, hung back to back with it, is no second side)."""
    best = None
    leaf["sweep"], leaf["open"] = None, 0
    half = leaf.get("thick", 0.0) / 2
    lo, hi = leaf["len"] - 1.2 - half, leaf["len"] + 4.0 * ppi + 1.2 + half
    # the ink a leaf's length from each end, fetched once for all the circles tried round it
    round_ = {end: [p for p in ink.near(end[0], end[1], hi) if lo <= math.hypot(p[0] - end[0], p[1] - end[1]) <= hi]
              for end in (leaf["a"], leaf["b"])}
    for (hinge, tip), corner in itertools.product(((leaf["a"], leaf["b"]), (leaf["b"], leaf["a"])),
                                                  (0.0, half, -half) if half else (0.0,)):
        base = math.atan2(tip[1] - hinge[1], tip[0] - hinge[0])
        end, hinge = hinge, (hinge[0] - math.sin(base) * corner, hinge[1] + math.cos(base) * corner)
        for grow in (0.0, 1.0, 2.0, 3.0, 4.0):
            r = leaf["len"] + grow * ppi
            hit = {1: set(), -1: set()}
            on: Dict[int, set] = {1: set(), -1: set()}
            for x, y, ux, uy in round_[end]:
                vx, vy = x - hinge[0], y - hinge[1]
                dist = math.hypot(vx, vy)
                if abs(dist - r) > 1.2 or abs(vx * ux + vy * uy) > 0.3 * dist:
                    continue
                turn = math.degrees((math.atan2(vy, vx) - base + math.pi) % (2 * math.pi) - math.pi)
                if abs(turn) >= 3:
                    on[1 if turn > 0 else -1].add(int(abs(turn) // 10))
                if 3 <= abs(turn) <= 100:
                    hit[1 if turn > 0 else -1].add(int(abs(turn) // 10))
            for way, side in hit.items():
                runs = next((k for k in range(18) if not {k, k + 1} & on[way]), 18)
                # (round a corner only a nearly whole quarter circle is one: with three centres to an end, marks that lie
                # about by chance come to a few of its degrees)
                if min(len(side), runs) * 10 >= CORNER_DEG if corner else len(side) * 10 >= SWING_DEG:
                    if best is not None and (len(side), runs) <= best[0]:
                        continue
                    both = len(hit[-way]) * 10 >= SWING_DEG
                    ux, uy = math.cos(base), math.sin(base)
                    turned = base + way * math.radians(min(90, 10 * (max(side) + 1)))
                    shut = None if both and 2 * len(hit[-way]) > len(side) else \
                        (end[0] + leaf["len"] * math.cos(turned), end[1] + leaf["len"] * math.sin(turned))
                    best = ((len(side), runs), end, None if both else (-uy * way, ux * way), 10 * runs, shut)
    leaf["shut"] = best[4] if best else None
    if best:
        leaf["sweep"], leaf["open"] = best[2:4]
    return best[1] if best else None


def _facing(a: Dict[str, Any], b: Dict[str, Any], ppi: float, angles: Sequence[float] = ()
            ) -> Optional[Tuple[Point, Point]]:
    """Two leaves of one opening, open at any one angle: hinged the sum of their lengths apart, mirroring each other,
    both on one side of the opening, the hinges on one wall: two single doors meeting at a corner mirror each other
    too, across a line at 45 degrees. Returns the two hinges, else None."""
    if abs(a["len"] - b["len"]) > 2.0:
        return None
    # the end a swing is drawn round is tried as the hinge first: at 90 degrees the free ends span the same
    ends = [sorted(((lf["a"], lf["b"]), (lf["b"], lf["a"])), key=lambda e: e[0] != lf.get("hinge")) for lf in (a, b)]
    for ha, ta in ends[0]:
        for hb, tb in ends[1]:
            span = math.dist(ha, hb)
            # two swung leaves may stand a frame further apart than two bare ones can be trusted to
            if abs(span - (a["len"] + b["len"])) > (5.0 if a.get("hinge") and b.get("hinge") else 4.0) * ppi:
                continue
            ux, uy = (hb[0] - ha[0]) / span, (hb[1] - ha[1]) / span
            along_a = (ta[0] - ha[0]) * ux + (ta[1] - ha[1]) * uy
            along_b = -((tb[0] - hb[0]) * ux + (tb[1] - hb[1]) * uy)
            side_a = -(ta[0] - ha[0]) * uy + (ta[1] - ha[1]) * ux
            side_b = -(tb[0] - hb[0]) * uy + (tb[1] - hb[1]) * ux
            # a leaf swung past square leans back, up to 120 degrees of opening
            if (along_a >= -0.5 * a["len"] - 1 and along_b >= -0.5 * a["len"] - 1 and abs(along_a - along_b) <= 0.25 * a["len"]
                    and abs(side_a - side_b) <= 0.25 * a["len"] and _runs_as_a_wall(ha, hb, angles)):
                return ha, hb
    return None


def _parted(a: Dict[str, Any], b: Dict[str, Any], hinges: Tuple[Point, Point], walls: "_Walls",
            weight: float) -> bool:
    """A wall line crosses between the two leaves' other ends."""
    p, q = (max((lf["a"], lf["b"]), key=lambda e, h=h: math.dist(e, h)) for lf, h in zip((a, b), hinges))

    def side(u, v, w) -> float:
        return (v[0] - u[0]) * (w[1] - u[1]) - (v[1] - u[1]) * (w[0] - u[0])
    d = math.dist(p, q)
    if d <= 8.0 * walls.ppi:                        # free ends that meet have nothing between them
        return False
    k = 4.0 * walls.ppi / d                         # the leaves' own thickness stands at each end
    p, q = ((p[0] + (q[0] - p[0]) * k, p[1] + (q[1] - p[1]) * k),
            (q[0] + (p[0] - q[0]) * k, q[1] + (p[1] - q[1]) * k))
    mid = ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)
    return any(w >= weight and n >= 18.0 * walls.ppi and side(p, q, c) * side(p, q, d) < 0
               and side(c, d, p) * side(c, d, q) < 0 for c, d, w, n in walls.near(mid, math.dist(p, q) / 2 + 1))


def _face_each_other(a: Dict[str, Any], b: Dict[str, Any], hinges: Tuple[Point, Point], walls: "_Walls",
                     weight: float) -> bool:
    """Two doors on the two sides of a corridor, both standing open: the leaves run along the line between the
    hinges, and at each hinge a long wall crosses that line. A pair's hinges are in one wall, which runs ALONG it."""
    (ha, hb), ppi = hinges, walls.ppi
    d = math.dist(ha, hb)
    ux, uy = (hb[0] - ha[0]) / d, (hb[1] - ha[1]) / d
    for lf, h in ((a, ha), (b, hb)):
        tip = max((lf["a"], lf["b"]), key=lambda e: math.dist(e, h))
        if abs(-(tip[0] - h[0]) * uy + (tip[1] - h[1]) * ux) > 0.17 * lf["len"]:
            return False
    return all(any(w >= weight and n >= 18.0 * ppi and abs((q[0] - p[0]) * ux + (q[1] - p[1]) * uy) <= 0.1 * n
                   and _seg_dist(h, p, q) <= 8.0 * ppi for p, q, w, n in walls.near(h, 8.0 * ppi))
               for h in (ha, hb))


def _shut_together(a: Dict[str, Any], b: Dict[str, Any], hinges: Sequence[Point]) -> Optional[bool]:
    """The two leaves of a pair shut toward each other: a leaf that leans to the other hinge does, and one that stands square does by its
    swing. False: one of them shuts away from the other. None: their swings do not say it of both."""
    d, says = math.dist(*hinges), []
    for lf, h, to in ((a, hinges[0], hinges[1]), (b, hinges[1], hinges[0])):
        def along(p: Point) -> float:
            return ((p[0] - h[0]) * (to[0] - h[0]) + (p[1] - h[1]) * (to[1] - h[1])) / d
        says.append(True if along(max((lf["a"], lf["b"]), key=lambda p: math.dist(p, h))) > 0.25 * lf["len"] else
                    along(lf["shut"]) > 0 if lf.get("shut") and lf["hinge"] == h else None)
    return False if False in says else None if None in says else True


def one_opening(o: Dict[str, Any]) -> bool:
    """The two leaves of a pair are proven to be one opening: they shut toward each other, and the wall is open from hinge to hinge."""
    return bool(o.get("sliding")) or bool(o.get("gaps") and o.get("hinges") and _shut_together(*o["leaves"], o["hinges"]))


def _only_a_line_between(ha: Point, hb: Point, walls: "_Walls", weight: float) -> bool:
    """What crosses between the two hinges is one line with no other beside it, no thicker than the walls' own lines (a way
    out, a grid line, the middle of a room), and not a wall, which has two faces. Nothing else stands there."""
    d, ppi = math.dist(ha, hb), walls.ppi
    if d <= 0:
        return False
    u = ((hb[0] - ha[0]) / d, (hb[1] - ha[1]) / d)
    ways = [round(s, 1) for way in (u, (-u[0], -u[1])) for s, cap, _a, _b in walls.jambs(ha, u, 8 * ppi, d - 8 * ppi, way, weight) if not cap]
    if not ways or max(ways) - min(ways) > 1.0 * ppi:
        return False
    at = (ha[0] + u[0] * ways[0], ha[1] + u[1] * ways[0])
    return not any(w == math.inf and _seg_dist(at, a, b) <= 1.5 * ppi and abs((b[0] - a[0]) * u[0] + (b[1] - a[1]) * u[1]) <= 0.07 * n
                   for a, b, w, n in walls.near(at, 2.0 * ppi))


def _wall_stands_between(ha: Point, hb: Point, a: Dict[str, Any], b: Dict[str, Any], walls: "_Walls", weight: float) -> bool:
    """WHAT PARTS TWO DOORS IN ONE LINE OF WALL, seen in the ink between their hinges: a post (a short piece of wall drawn as one
    heavy stroke along the doorway, clear of both shut leaves), or a partition that starts at the wall there and runs into the
    room, with its two faces a wall's thickness apart or as one heavy stroke."""
    d, ppi = math.dist(ha, hb), walls.ppi
    if d <= 0:
        return False
    faces: List[Tuple[float, float, float]] = []
    for p, q, w, n in walls.near(((ha[0] + hb[0]) / 2, (ha[1] + hb[1]) / 2), d / 2 + 1):
        if w < weight:
            continue
        (sp, tp), (sq, tq) = _along(p, ha, hb), _along(q, ha, hb)
        s0, s1, t0, t1 = min(sp, sq), max(sp, sq), min(tp, tq), max(tp, tq)
        heavy = HEAVY_IN * ppi <= w < math.inf
        if heavy and t1 - t0 <= 0.05 * n and n >= 2.0 * ppi and min(abs(tp), abs(tq)) <= WALL_THICK_IN / 2 * ppi \
                and s0 >= a["len"] - 2.0 * ppi and s1 <= d - b["len"] + 2.0 * ppi:
            return True
        if s1 - s0 <= 0.05 * n and n >= 18.0 * ppi and min(abs(tp), abs(tq)) <= WALL_THICK_IN * ppi \
                and a["len"] - 2.0 * ppi <= s0 and s1 <= d - b["len"] + 2.0 * ppi:
            if heavy:
                return True
            faces.append(((s0 + s1) / 2, t0, t1))
    return any(2.0 * ppi <= abs(e[0] - f[0]) <= WALL_THICK_IN * ppi and min(e[2], f[2]) - max(e[1], f[1]) >= 18.0 * ppi
               for i, e in enumerate(faces) for f in faces[i + 1:])


#: the leaves of a pair, shut, stand this far apart at the most (inches): the frame's two sides and the play between them
PAIR_APART_IN = 3.6
#: a wall drawn as one stroke is at least this thick (inches)
HEAVY_IN = 2.0


#: how thick a post between two doors is drawn (inches), at the least: two lines nearer than this are one mullion
POST_IN = 1.5


def _between(o: Dict[str, Any], walls: "_Walls") -> Optional[Tuple[str, float, float]]:
    """What is drawn in the wall between the two shut leaves of a pair, WHATEVER ITS PEN: ("post", from, to), a closed box as deep as a
    wall, along the way from hinge to hinge; ("line", at, at), a line across the doorway and no box; None, and the doorway is open."""
    (ha, hb), (a, b), ppi = o["hinges"], o["leaves"], walls.ppi
    d = math.dist(ha, hb)
    lo, hi = a["len"] - 2.5 * ppi, d - b["len"] + 2.5 * ppi
    across, along = [], []
    for p, q, _w, n in walls.near(((ha[0] + hb[0]) / 2, (ha[1] + hb[1]) / 2), d / 2 + 1):
        (sp, tp), (sq, tq) = _along(p, ha, hb), _along(q, ha, hb)
        s0, s1, t0, t1 = min(sp, sq), max(sp, sq), min(tp, tq), max(tp, tq)
        if s0 < lo or s1 > hi or (0.0 if t0 <= 0 <= t1 else min(abs(t0), abs(t1))) > 8.0 * ppi:
            continue
        if s1 - s0 <= 0.07 * n and WALL_LEAST_IN * ppi <= n <= WALL_THICK_IN * ppi:
            across.append(((s0 + s1) / 2, t0, t1))
        elif t1 - t0 <= 0.07 * n:
            along.append((s0, s1, (t0 + t1) / 2))
    near = 1.0 * ppi
    for i, (s, t0, t1) in enumerate(across):
        for r, u0, u1 in across[i + 1:]:
            x0, x1 = min(s, r), max(s, r)
            if x1 - x0 >= POST_IN * ppi - 0.01 and abs(t0 - u0) <= near and abs(t1 - u1) <= near \
                    and all(any(abs(t - e) <= near and abs(p - x0) <= near and abs(q - x1) <= near for p, q, t in along) for e in (t0, t1)):
                return "post", x0, x1
    # (the end of a swing stands on the swing's side alone; a mullion stands in the wall, on the other side too)
    tip = _along(max((o["leaves"][0]["a"], o["leaves"][0]["b"]), key=lambda p: math.dist(p, ha)), ha, hb)[1]
    lines = [s for s, t0, t1 in across if (-t0 if tip > 0 else t1) >= 2.0 * ppi]
    return ("line", lines[0], lines[0]) if lines else None


def _two_at_a_post(o: Dict[str, Any], post: Tuple[float, float], walls: "_Walls", weight: float) -> List[Dict[str, Any]]:
    """The two single doors a pair is when a post stands between its leaves, each with the doorway from its jamb to the post."""
    ppi, out = walls.ppi, []
    ha, hb = o["hinges"]
    d = math.dist(ha, hb)
    for lf, h, g, s1 in ((o["leaves"][0], ha, hb, post[0]), (o["leaves"][1], hb, ha, d - post[1])):
        u = ((g[0] - h[0]) / d, (g[1] - h[1]) / d)
        one = dict(_opening([lf], ppi), strips=o["strips"], on_layer=o["on_layer"])
        ends = [s for s, _c, _a, _b in walls.jambs(h, u, -7.0 * ppi, 4.0 * ppi, (-u[0], -u[1]), weight, but=o["leaves"])]
        s0 = min(ends, key=abs) if ends else None
        one["gaps"] = [round((s1 - s0) / ppi, 1)] if s0 is not None else []
        one["wall_gaps"] = list(one["gaps"])
        one["doorways"] = [((h[0] + u[0] * s0, h[1] + u[1] * s0), (h[0] + u[0] * s1, h[1] + u[1] * s1))] if s0 is not None else []
        out.append(one)
    return out


def over_each_leaf(o: Dict[str, Any], places: Sequence[Sequence[float]], ppi: float) -> Tuple[int, int]:
    """(how many of the two leaves of a pair have one of `places` over them, how many places are at the middle, over both)."""
    ha, hb = o["hinges"]
    mid, reach = math.dist(ha, hb) / 2, 0.2 * o["leaves"][0]["len"]
    at = [_along(p, ha, hb)[0] - mid for p in places]
    return (any(s < -reach for s in at) + any(s > reach for s in at)), sum(abs(s) <= reach for s in at)


def part_at_posts(page, found: List[Dict[str, Any]], boxes: Sequence[Any], marks: Sequence[Dict[str, Any]], ppi: float,
                  tied: Sequence[Tuple[int, int]] = ()) -> List[Dict[str, Any]]:
    """TWO LEAVES ARE A PAIR ONLY WHERE THEY MEET IN ONE OPENING. With a post drawn between them they are two doors, but where one mark
    names both: one that says two leaves, or the only one there, at the middle. `marks`: the door marks that are no size; `tied`: (mark,
    opening) that a line ties. The openings, with those pairs that are two doors as two."""
    if not any(o.get("post") for o in found):
        return found
    from lib import plan_door_sizes as pds
    sizes, out = pds.sheet_sizes(page, boxes)[0], []

    def at(o, p: Point) -> bool:
        near = _at_door(o, p, ppi)
        return near <= TAG_REACH_IN * ppi and all(near <= _at_door(q, p, ppi) for q in found)
    for i, o in enumerate(found):
        if o.get("post"):
            said = [t for t in sizes if not t.get("room") and at(o, t["at"])]
            of_mark = [(t["x"], t["y"]) for t in marks if at(o, (t["x"], t["y"]))]
            each, both = over_each_leaf(o, of_mark or [t["at"] for t in said], ppi)
            if not (any(t["n"] == 2 for t in said) or each == 0 and both == 1 or each < 2 and any(k == i for _j, k in tied)):
                out += [dict(p, leaves=list(p["leaves"]), tags=[]) for p in o["post"]]
                continue
        out.append(o)
    return out


def _may_be_one(ha: Point, hb: Point, a, b, walls: "_Walls", weight: float) -> bool:
    """The two leaves close one doorway and no wall's END stands between their hinges, only lines that run through: they
    are read as two doors, and may be the two leaves of one."""
    d, ppi = math.dist(ha, hb), walls.ppi
    if not gaps_of({"leaves": [a, b], "sliding": False, "hinges": (ha, hb)}, walls, weight) \
            or _wall_stands_between(ha, hb, a, b, walls, weight):
        return False
    u = ((hb[0] - ha[0]) / d, (hb[1] - ha[1]) / d)
    ways = [x for way in (u, (-u[0], -u[1])) for x in walls.jambs(ha, u, 8 * ppi, d - 8 * ppi, way, weight)]
    return bool(ways) and not any(x[1] for x in ways)


def facing_leaves(found: Sequence[Dict[str, Any]], ppi: float) -> List[Tuple[int, int]]:
    """The doors read as two single ones, with no width at either, whose leaves mirror each other as the two leaves of a pair
    do: as far apart as both are wide, on one side of the wall, each with no doorway of its own size. Whether they are one
    door of two leaves is not known."""
    free = [(i, o, o["leaves"][0]) for i, o in enumerate(found)
            if o["n"] == 1 and not o["tags"] and o["width_in"] is None and not o.get("unread") and not o["sliding"]
            and o.get("kind") is None and not o.get("removal") and not o.get("elevator")
            and not any(abs(g - o["drawn_in"]) <= 3.0 for g in o.get("wall_gaps") or [])]
    out = []
    for k, (i, o, a) in enumerate(free):
        for j, p, b in free[k + 1:]:
            if abs(a["len"] - b["len"]) > AGREE_IN * ppi:
                continue
            for s, s2 in ((a["a"], a["b"]), (a["b"], a["a"])):
                for t, t2 in ((b["a"], b["b"]), (b["b"], b["a"])):
                    d = math.dist(s, t)
                    if not -2.0 * ppi <= d - a["len"] - b["len"] <= 8.0 * ppi:
                        continue
                    ux, uy = (t[0] - s[0]) / d, (t[1] - s[1]) / d
                    (ax, ay), (bx, by) = (s2[0] - s[0], s2[1] - s[1]), (t2[0] - t[0], t2[1] - t[1])
                    # (along the wall toward each other alike, off it to one side alike)
                    if abs((ax * ux + ay * uy) + (bx * ux + by * uy)) <= 0.12 * a["len"] and \
                            abs((ay * ux - ax * uy) - (by * ux - bx * uy)) <= 0.12 * a["len"] and ax * ux + ay * uy >= -0.05 * a["len"] \
                            and abs(ay * ux - ax * uy) >= 0.3 * a["len"]:
                        out.append((i, j))
    return sorted(set(out))


def _wall_ends_between(ha: Point, hb: Point, walls: "_Walls", weight: float, line: bool = False) -> bool:
    """A PAIR'S DOORWAY IS OPEN FROM HINGE TO HINGE. True when a wall end stands between the two hinges in the very
    wall whose ends the doorway's own jambs are, or a long wall crosses there: two doorways, two doors. (`line`: what
    crosses is no wall.)"""
    d, ppi = math.dist(ha, hb), walls.ppi
    if d <= 0:
        return False
    u = ((hb[0] - ha[0]) / d, (hb[1] - ha[1]) / d)
    back = (-u[0], -u[1])
    jambs = [j for j in walls.jambs(ha, u, -7 * ppi, 4 * ppi, back, weight)
             + walls.jambs(ha, u, d - 4 * ppi, d + 7 * ppi, u, weight) if j[1]]
    for way in (u, back):
        for _s, cap, lo, hi in walls.jambs(ha, u, 8 * ppi, d - 8 * ppi, way, weight):
            if not cap:
                if line:
                    continue
                return True
            for _t, _c, l, h in jambs or [(0.0, True, -ppi, ppi)]:
                if min(hi, h) - max(lo, l) >= (0.5 * min(hi - lo, h - l) if jambs else 0.0):
                    return True
    return False


def _two_doors(a: Dict[str, Any], b: Dict[str, Any], hinges: Tuple[Point, Point], walls: "_Walls",
               weight: float) -> bool:
    """Two leaves that mirror each other and are still two doors: a wall stands between the hinges, a leaf standing
    square to the wall swings AWAY from the other leaf, or no wall gap is seen and a swing disagrees with the pair."""
    ha, hb = hinges
    d = (hb[0] - ha[0], hb[1] - ha[1])
    span = math.hypot(*d)
    # (one doorway as wide as both leaves, and a line drawn through it: it is one door still)
    line = bool(gaps_of({"leaves": [a, b], "sliding": False, "hinges": hinges}, walls, weight)) \
        and _only_a_line_between(ha, hb, walls, weight)
    if _wall_ends_between(ha, hb, walls, weight, line) or _wall_stands_between(ha, hb, a, b, walls, weight):
        return True
    own = [[w for w in _doorways(lf, walls, weight) if _fits(lf, w, walls.ppi)
            # (with a line in the middle of a pair's doorway each leaf seems to have the half up to the line)
            and not (line and _along(w[1], h, g)[0] > 0)] for lf, h, g in ((a, ha, hb), (b, hb, ha))]
    if own and all(own) and not any(_same_doorway(v, w, walls.ppi) for v in own[0] for w in own[1]):
        return True                                     # each stands in a doorway of its own width
    sides = ((a, ha, 1), (b, hb, -1))
    for lf, h, s in sides:
        tip = max((lf["a"], lf["b"]), key=lambda e: math.dist(e, h))
        w = lf.get("sweep")
        if w and lf.get("hinge") and math.dist(lf["hinge"], h) <= 1 \
                and abs((tip[0] - h[0]) * d[0] + (tip[1] - h[1]) * d[1]) <= 0.3 * span * lf["len"] \
                and s * (w[0] * d[0] + w[1] * d[1]) < -0.5 * span:
            return True
    if gaps_of({"leaves": [a, b], "sliding": False, "hinges": hinges}, walls, weight):
        return False
    for lf, h, s in sides:
        w = lf.get("sweep")
        if lf.get("hinge") and math.dist(lf["hinge"], h) > 1 \
                or w and s * (w[0] * d[0] + w[1] * d[1]) < -0.3 * span:
            return True
    return False


def _overlap(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    """Two panels on two tracks pass each other along their length: one sliding door, never two doors."""
    ux, uy = (a["b"][0] - a["a"][0]) / a["len"], (a["b"][1] - a["a"][1]) / a["len"]
    lo, hi = sorted((q[0] - a["a"][0]) * ux + (q[1] - a["a"][1]) * uy for q in (b["a"], b["b"]))
    off = abs(-(b["a"][0] - a["a"][0]) * uy + (b["a"][1] - a["a"][1]) * ux)
    least = 0.2 if off >= 0.8 * a.get("thick", math.inf) else 1.0          # (beside each other, however little they lap)
    return lo < a["len"] - least and hi > least


def _stacked(a: Dict[str, Any], b: Dict[str, Any], run: float = 1.0) -> bool:
    """Two leaves lying side by side along one line: sliding panels."""
    if abs(a["len"] - b["len"]) > 2.0:
        return False
    ux, uy = (a["b"][0] - a["a"][0]) / a["len"], (a["b"][1] - a["a"][1]) / a["len"]
    if abs((b["b"][0] - b["a"][0]) * uy - (b["b"][1] - b["a"][1]) * ux) > 1.0:
        return False
    mx = (b["a"][0] + b["b"][0] - a["a"][0] - a["b"][0]) / 2
    my = (b["a"][1] + b["b"][1] - a["a"][1] - a["b"][1]) / 2
    return abs(mx * uy - my * ux) <= 8.0 and abs(mx * ux + my * uy) <= run * a["len"]


def _in_its_pocket(leaf: Dict[str, Any], strip: Dict[str, Any], walls: "_Walls", weight: float) -> bool:
    """`leaf` slides into the pocket `strip`: it lies in it along part of its length and stands out of it at one end, on
    one line with it, and the strip has the wall's two faces on its two sides."""
    ppi, n = walls.ppi, strip["len"]
    if not -1.0 * ppi <= n - leaf["len"] <= 8.0 * ppi:
        return False
    (sa, ta), (sb, tb) = _along(leaf["a"], strip["a"], strip["b"]), _along(leaf["b"], strip["a"], strip["b"])
    if max(abs(ta), abs(tb)) > 2.0 * ppi or min(max(sa, sb), n) - max(min(sa, sb), 0.0) < 0.1 * n:
        return False
    if min(sa, sb) >= -1.0 * ppi and max(sa, sb) <= n + 1.0 * ppi:
        return False                                    # it lies wholly in the strip
    mid = ((strip["a"][0] + strip["b"][0]) / 2, (strip["a"][1] + strip["b"][1]) / 2)
    sides = set()
    for p, q, w, m in walls.near(mid, 10.0 * ppi):
        (sp, tp), (sq, tq) = _along(p, strip["a"], strip["b"]), _along(q, strip["a"], strip["b"])
        if w >= weight and abs(tp - tq) <= 0.05 * m and 0.6 * ppi <= abs(tp) <= 10.0 * ppi \
                and min(max(sp, sq), n) - max(min(sp, sq), 0.0) >= 0.7 * n and m >= 0.9 * n:
            sides.add(tp > 0)
    return len(sides) == 2


def _half_in_the_wall(lf: Dict[str, Any], walls: "_Walls", weight: float, layered: bool) -> bool:
    """A SHUT PANEL WITH ITS POCKET NOT DRAWN: one end of it lies inside the wall, between the wall's two faces, and the
    rest stands in the doorway. With no door layer the doorway's far end has to be found too (a strip drawn in a wall is
    many things)."""
    ppi, n = walls.ppi, lf["len"]
    if lf.get("hinge") and (lf.get("open") or 0) >= SWING_DEG:      # (a chair's curve beside it is no swing that runs from it)
        return False
    mid = ((lf["a"][0] + lf["b"][0]) / 2, (lf["a"][1] + lf["b"][1]) / 2)
    for a, b in ((lf["a"], lf["b"]), (lf["b"], lf["a"])):               # `a`: the end in the wall
        sides: Dict[bool, Tuple[float, float]] = {}
        for p, q, w, m in walls.near(mid, n / 2 + 10.0 * ppi):
            (sp, tp), (sq, tq) = _along(p, a, b), _along(q, a, b)
            if w < weight or abs(tp - tq) > 0.05 * m or not 0.4 * ppi <= abs(tp) <= 10.0 * ppi \
                    or min(sp, sq) > 1.0 * ppi or not 0.12 * n <= max(sp, sq) <= 0.9 * n:
                continue
            if (tp > 0) not in sides or abs(tp) < sides[tp > 0][0]:
                sides[tp > 0] = (abs(tp), max(sp, sq))
        if len(sides) < 2 or sum(s[0] for s in sides.values()) > WALL_THICK_IN * ppi \
                or abs(sides[True][1] - sides[False][1]) > 2.0 * ppi:
            continue
        if layered:
            return True
        at, u = max(s[1] for s in sides.values()), ((b[0] - a[0]) / n, (b[1] - a[1]) / n)
        if any(c for _s, c, _l, _h in walls.jambs(a, u, at - 3 * ppi, at + 3 * ppi, (-u[0], -u[1]), weight, lf)) \
                and any(c for _s, c, _l, _h in walls.jambs(a, u, at + 0.7 * n, at + 1.15 * n, u, weight, lf)):
            return True
    return False


#: how far off the wall's face a door that slides along it is drawn, and how much longer or shorter than its doorway (inches)
ON_FACE_IN, FACE_LAP_IN = 4.5, (-2.0, 10.0)


def _on_the_face(lf: Dict[str, Any], walls: "_Walls", weight: float,
                 taken: Sequence[Tuple[Point, Point]] = ()) -> bool:
    """A DOOR THAT SLIDES ON THE WALL'S FACE: a leaf with no swing, lying along the outside of a wall and before a doorway of
    its own size (shut, part open, or slid clear with its end at the doorway's side)."""
    ppi, n = walls.ppi, lf["len"]
    # (an arc that belongs to something else may pass an end of the leaf: a short one that shuts no doorway is not its own)
    if n < 24.0 * ppi or lf.get("hinge") and ((lf.get("open") or 0) >= SWING_DEG or lf.get("ways") or _doorways(lf, walls, weight)):
        return False
    a, b = lf["a"], lf["b"]
    u, back = ((b[0] - a[0]) / n, (b[1] - a[1]) / n), ((a[0] - b[0]) / n, (a[1] - b[1]) / n)
    lo, hi = -n - 8 * ppi, 2 * n + 8 * ppi
    near = [j for j in walls.jambs(a, u, lo, hi, back, weight, lf, [lf]) if j[1]]
    far = [j for j in walls.jambs(a, u, lo, hi, u, weight, lf, [lf]) if j[1]]
    for s0, _c, a0, b0 in near:
        for s1, _d, a1, b1 in far:
            wide = s1 - s0
            if not FACE_LAP_IN[0] * ppi <= n - wide <= FACE_LAP_IN[1] * ppi or s0 > n + 4 * ppi or s1 < -4 * ppi:
                continue
            # (both ends are of one wall, and the leaf lies outside it: a leaf between the faces is shut in its frame)
            if min(b0, b1) - max(a0, a1) < 0.5 * min(b0 - a0, b1 - a1):
                continue
            t0, t1 = max(a0, a1), min(b0, b1)
            off = t0 if t0 > 0 else -t1 if t1 < 0 else 0.0
            if 0.3 * ppi <= off <= ON_FACE_IN * ppi and not walls.runs_across(a, u, s0, s1, (t0, t1)) \
                    and not any(s0 + 3 * ppi < s < s1 - 3 * ppi for s, _x, _y, _z in near + far):
                at = lambda s: (a[0] + u[0] * s, a[1] + u[1] * s)           # noqa: E731
                if not any(_same_doorway((at(s0), at(s1)), w, ppi) for w in taken):
                    return True
    return False


def _two_on_the_face(p: Dict[str, Any], q: Dict[str, Any], walls: "_Walls", weight: float,
                     taken: Sequence[Tuple[Point, Point]] = ()) -> bool:
    """ONE DOOR OF TWO PANELS THAT PART ALONG THE WALL'S FACE: two leaves as long, on one line outside the wall, each as far
    from the middle of a doorway that the two of them shut."""
    ppi, n = walls.ppi, (p["len"] + q["len"]) / 2
    if n < 18.0 * ppi or abs(p["len"] - q["len"]) > 1.0 * ppi or any(
            lf.get("hinge") and ((lf.get("open") or 0) >= SWING_DEG or lf.get("ways")) for lf in (p, q)):
        return False
    a, b = p["a"], p["b"]
    if max(abs(_along(x, a, b)[1]) for x in (q["a"], q["b"])) > 1.0 * ppi:
        return False
    m, k = (((lf["a"][0] + lf["b"][0]) / 2, (lf["a"][1] + lf["b"][1]) / 2) for lf in (p, q))
    far = math.dist(m, k)
    if not n - 2 * ppi <= far <= 3 * n + 8 * ppi:
        return False
    c, u = ((m[0] + k[0]) / 2, (m[1] + k[1]) / 2), ((k[0] - m[0]) / far, (k[1] - m[1]) / far)
    lo, hi = n - FACE_LAP_IN[1] * ppi / 2 - 2 * ppi, n - FACE_LAP_IN[0] * ppi / 2 + 2 * ppi
    both = [p, q]
    near = [j for j in walls.jambs(c, u, -hi, -lo, (-u[0], -u[1]), weight, p, both) if j[1]]
    away = [j for j in walls.jambs(c, u, lo, hi, u, weight, p, both) if j[1]]
    for s0, _c, a0, b0 in near:
        for s1, _d, a1, b1 in away:
            if not FACE_LAP_IN[0] * ppi <= 2 * n - (s1 - s0) <= FACE_LAP_IN[1] * ppi or abs(s0 + s1) > 4 * ppi \
                    or min(b0, b1) - max(a0, a1) < 0.5 * min(b0 - a0, b1 - a1):
                continue
            t0, t1 = max(a0, a1), min(b0, b1)
            off = t0 if t0 > 0 else -t1 if t1 < 0 else 0.0
            way = tuple((c[0] + u[0] * s, c[1] + u[1] * s) for s in (s0, s1))
            if 0.3 * ppi <= off <= ON_FACE_IN * ppi and not walls.runs_across(c, u, s0, s1, (t0, t1)) \
                    and not any(_same_doorway(way, w, ppi) for w in taken):
                return True
    return False


#: the two tracks of a sliding door are no further apart than this (inches)
TRACKS_IN = 4.0
#: two leaves of one doorway this much apart (inches) are of two widths, not a pair drawn a little off
UNEVEN_IN = 4.0


def drawn_words(o: Dict[str, Any], ppi: float) -> str:
    """How wide a door is drawn, in words: a pair of two widths by its two leaves, never by their middle."""
    if o.get("sliding"):
        return f"{len(o['leaves'])} sliding panels of {round(o['drawn_in'])}\""
    wide = sorted((a[1] / ppi for a in o["arcs"]), reverse=True) if o.get("unread") and o.get("arcs") else \
        sorted((lf["len"] / ppi for lf in o["leaves"]), reverse=True)
    if o["n"] == 2 and len(wide) == 2 and wide[0] - wide[1] > UNEVEN_IN:
        return f'a pair of {round(wide[0])}" and {round(wide[1])}" leaves'
    return f"{'a pair of ' if o['n'] == 2 else ''}{round(o['drawn_in'])}\""


#: an elevator's two rows of panels, one behind the other: each panel's length, and how far apart the rows are (inches)
LIFT_PANEL_IN, LIFT_ROWS_IN = (14.0, 28.0), (4.0, 16.0)


def _two_rows(leaves: Sequence[Dict[str, Any]], ppi: float) -> List[List[int]]:
    """AN ELEVATOR'S DOORS: two panels end to end on one line, that part in the middle, and right behind them two more as
    long (the car's own). The panels of each such place, by their index."""
    rows = []                                                   # (the two panels, their middle, along, one's length)
    for i, a in enumerate(leaves):
        if not LIFT_PANEL_IN[0] * ppi <= a["len"] <= LIFT_PANEL_IN[1] * ppi:
            continue
        ux, uy = (a["b"][0] - a["a"][0]) / a["len"], (a["b"][1] - a["a"][1]) / a["len"]
        for j in range(i + 1, len(leaves)):
            b = leaves[j]
            if abs(a["len"] - b["len"]) > 1.0 * ppi or math.dist(a["a"], b["a"]) > 2.2 * a["len"]:
                continue
            on = [_along(p, a["a"], a["b"]) for p in (b["a"], b["b"])]
            lo, hi = min(s for s, _t in on), max(s for s, _t in on)
            if max(abs(t) for _s, t in on) <= 1.0 * ppi and min(abs(lo - a["len"]), abs(hi)) <= 1.5 * ppi:
                mid = tuple(sum(p[k] for p in (a["a"], a["b"], b["a"], b["b"])) / 4 for k in (0, 1))
                rows.append(((i, j), mid, (ux, uy), a["len"]))
    out: List[set] = []
    for m, (one, p, (ux, uy), n) in enumerate(rows):
        for two, q, (vx, vy), k in rows[m + 1:]:
            dx, dy = q[0] - p[0], q[1] - p[1]
            if set(one) & set(two) or abs(n - k) > 2.0 * ppi or abs(ux * vy - uy * vx) > 0.05 \
                    or abs(dx * ux + dy * uy) > 3.0 * ppi \
                    or not LIFT_ROWS_IN[0] * ppi <= abs(dy * ux - dx * uy) <= LIFT_ROWS_IN[1] * ppi:
                continue
            here = {*one, *two}.union(*(g for g in out if g & {*one, *two}))
            out = [g for g in out if not g & here] + [here]
    return [sorted(g) for g in out]


#: openings of more leaves than one that are no plain pair: (how many leaves a tag over each one may name, what is said)
KINDS = {"folding": (1, "a folding door is drawn here: it is one door, and its width is not settled"),
         "uneven": (2, "two leaves of different widths stand in one doorway: it is one opening, and its width is "
                       "not settled"),
         "two ways": (2, "two leaves that open opposite ways stand in one doorway: it is one opening, and its width "
                         "is not settled"),
         "same": (1, "two leaves are drawn over each other in one doorway: it is one door, and its width is not "
                     "settled"),
         "surface": (1, "a door that slides along the face of the wall is drawn here: it is one door, and its width is not "
                        "settled"),
         "pocket": (1, "a door that slides into a pocket in the wall is drawn here: it is one door, and its width is not "
                    "settled"),
         "two rows": (1, "two panels that part in the middle are drawn here with two more behind them, as an elevator's doors "
                         "are, and no shaft is labelled at them: whether it is an elevator's door is not said"),
         "end to end": (2, "two panels are drawn end to end: whether this is one sliding door or two doors is not "
                           "shown")}
SLIDING_WHY = "two sliding panels are drawn here: whether this is a door to count is not said"

#: words that make "ELEVATOR" the name of something beside the shaft
_BY_A_SHAFT = re.compile(r"(?i)LOBBY|HALL|VEST(IBULE|\.)?|MACHINE|M/?C|ROOM|RM|PIT|CONTROL|FOYER")


def _wall_between(p: Point, o: Dict[str, Any], segs, ppi: float) -> bool:
    """A wall (two long parallel faces) lies across the way from the shaft's label to the panels, clear of the panels
    themselves: they are on the far side of it, not in the shaft's own. One line alone is the car or a dimension."""
    q = o["centre"]
    far = math.dist(p, q)
    if far <= 18 * ppi:
        return False
    stop = 1 - 14 * ppi / far                                   # the doorway's own wall and sill
    crossed: List[Tuple[Point, Point]] = []
    for a, b in segs:
        if math.dist(a, b) < 48 * ppi:
            continue
        rx, ry, sx, sy = q[0] - p[0], q[1] - p[1], b[0] - a[0], b[1] - a[1]
        den = rx * sy - ry * sx
        if abs(den) < 1e-9:
            continue
        t = ((a[0] - p[0]) * sy - (a[1] - p[1]) * sx) / den
        u = ((a[0] - p[0]) * ry - (a[1] - p[1]) * rx) / den
        if 0.0 < t < stop and 0.0 <= u <= 1.0:
            n = math.hypot(sx, sy)
            way = (sx / n, sy / n)
            for c, other in crossed:
                if abs(way[0] * other[1] - way[1] * other[0]) < 0.03 \
                        and 2 * ppi <= abs((a[0] - c[0]) * way[1] - (a[1] - c[1]) * way[0]) <= 16 * ppi:
                    return True
            crossed.append((a, way))
    return False


def shaft_labels(boxes: Sequence[Any]) -> List[Point]:
    """Where a shaft is labelled ELEVATOR: the word on its own, or with a number or SHAFT beside it. In a note or a
    legend it stands among other words, and an ELEVATOR LOBBY (or hall, vestibule, machine room) is not the shaft."""
    out = []
    for w in boxes:
        if not re.fullmatch(r"(?i)ELEVATOR", str(w[0]).strip()):
            continue
        x, y = (w[1] + w[3]) / 2, (w[2] + w[4]) / 2
        beside = [str(v[0]).strip() for v in boxes if v is not w and abs((v[2] + v[4]) / 2 - y) < 4
                  and min(abs(v[1] - w[3]), abs(w[1] - v[3])) < 14]
        tall = max(w[4] - w[2], 1.0)
        of_room = any(_BY_A_SHAFT.fullmatch(str(v[0]).strip().strip(".,:")) and v is not w
                      and abs((v[2] + v[4]) / 2 - y) <= 2.5 * tall
                      and max(v[1] - w[3], w[1] - v[3], 0.0) <= 5 * tall for v in boxes)
        if not of_room and all(re.fullmatch(r"(?i)#?\d{1,2}|SHAFT|CAB", t) for t in beside):
            out.append((x, y))
    return out


def _shaft_doors(out: List[Dict[str, Any]], draws, boxes: Sequence[Any], ppi: float, ink=()) -> None:
    """ONE ELEVATOR DOOR AT EACH LABELLED SHAFT, read by the shaft: the sliding panels nearest its label, drawn with
    closed ends or (read only here, beside the label) with none."""
    labels = shaft_labels(boxes)
    reach = ELEVATOR_REACH_IN * ppi
    for o in out:
        o["elevator"], o["shafts"] = False, len(labels)
    lines = _segments(draws) if labels else []
    walls = _segments([d for d in ink if _dark(d.get("colour"))]) if labels else []    # on any layer
    near = sorted((math.dist(o["centre"], p), k, i) for k, p in enumerate(labels) for i, o in enumerate(out)
                  if o["sliding"] and math.dist(o["centre"], p) <= reach and not _wall_between(p, o, walls, ppi))
    done: set = set()
    for _d, k, i in near:
        if k not in done and not out[i]["elevator"]:
            out[i]["elevator"] = True
            done.add(k)
    segs = lines if len(done) < len(labels) else []
    for k, p in enumerate(labels):
        if k in done:
            continue
        here = [(a, b) for a, b in segs if _seg_dist(p, a, b) <= reach]
        panels = find_leaves(here, ppi, capped_only=False)
        pairs = []
        for i, a in enumerate(panels):
            for b in panels[i + 1:]:
                if not _stacked(a, b, 1.1):
                    continue
                g = _opening([a, b], ppi, sliding=True)
                if math.dist(g["centre"], p) <= reach and not _wall_between(p, g, walls, ppi) \
                        and not any(_seg_dist(g["centre"], lf["a"], lf["b"]) < 12 * ppi for o in out if o["elevator"]
                                    for lf in o["leaves"]):
                    pairs.append((math.dist(g["centre"], p), len(pairs), g))
        if pairs:
            g = min(pairs)[2]
            g.update(elevator=True, shafts=len(labels), gaps=[], on_layer=False,
                     why=SLIDING_WHY)
            out.append(g)


def _opening(g: List[Dict[str, Any]], ppi: float, *, sliding: bool = False,
             hinges: Optional[Tuple[Point, Point]] = None, kind: Optional[str] = None) -> Dict[str, Any]:
    pts = [p for lf in g for p in (lf["a"], lf["b"])]
    return {"leaves": g, "n": len(g) if kind is None else KINDS[kind][0], "kind": kind,
            "centre": (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)),
            "box": (min(p[0] for p in pts), min(p[1] for p in pts),
                    max(p[0] for p in pts), max(p[1] for p in pts)),
            "drawn_in": sum(lf["len"] for lf in g) / len(g) / ppi, "width_in": None, "why": None,
            "sliding": sliding, "hinges": hinges}


def _scales(boxes: Sequence[Any]) -> set:
    from lib import plan_scale
    return {round(n.pt_per_in, 4) for n in plan_scale.find_scale_notes(boxes)
            if getattr(n, "pt_per_in", None) and not getattr(n, "nts", False)}


def sheet_scale(boxes: Sequence[Any]) -> Optional[float]:
    """Points per inch, when every scale note printed on the sheet says the same one."""
    got = _scales(boxes)
    return got.pop() if len(got) == 1 else None


def page_scale(page, boxes: Sequence[Any]) -> Optional[float]:
    """Points per inch of the sheet's plans: the one scale it prints (`sheet_scale`), or, on a sheet that prints none, the
    one its own dimensions PROVE (lib.plan_scale.read_sheet, the scale its walls are measured at). A sheet that prints two
    has none, and neither has one with two proven, or with a second drawing half as large as the proven one whose scale is
    not known: a door is never measured by another drawing's scale."""
    if len(_scales(boxes)) != 0:
        return sheet_scale(boxes)
    got = getattr(page, "_proven_ppi", None)
    if got is None:
        got = (_proven_scale(page),)
        try:
            page._proven_ppi = got
        except AttributeError:
            pass
    return got[0]


def _proven_scale(page) -> Optional[float]:
    if not getattr(page, "drawings", None) or not getattr(page, "directed_word_boxes", None) or not getattr(page, "width", None):
        return None
    from lib import plan_scale
    try:
        return plan_scale.proven_ppi(plan_scale.read_sheet(page))
    except Exception:                                  # one more witness: without it the doors stay unmeasured, as they were
        log.warning("the sheet's scale could not be read off its dimensions", exc_info=True)
        return None


def many_scales(boxes: Sequence[Any]) -> bool:
    """The sheet prints more than one scale: its plans are not drawn at one."""
    return len(_scales(boxes)) > 1


def _seg_dist(p: Point, a: Point, b: Point) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    n2 = dx * dx + dy * dy
    t = 0.0 if n2 == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / n2))
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def _opening_dist(o: Dict[str, Any], p: Point) -> float:
    return min([_seg_dist(p, lf["a"], lf["b"]) for lf in o["leaves"]] + [math.dist(p, o["centre"])])

#: a wall ends in a CAP: a short line across the wall (a frame's end counts), this long in inches
CAP_IN = (1.5, 18.0)
#: a face of the wall runs on from the cap, away from the doorway, at least this far (inches)
FACE_IN = 1.5
#: how far past the wall's end its face line may run (a trim, a frame), inches
FACE_PAST_IN = 6.0


class _Walls:
    """Where walls END, on the drawing's own heavy lines: a cap across the wall with a face running on from it away
    from the doorway, or a wall face running across the doorway line (a door hinged in a corner). A line lighter than
    the door leaf is annotation, not wall."""

    def __init__(self, drawings, ppi: float):
        self.ppi = ppi
        self.cells: Dict[Tuple[int, int], List[int]] = defaultdict(list)
        self.segs: List[Tuple[Point, Point, float, float]] = []          # a, b, stroke weight, length
        for d in drawings:
            if plw.is_no_leaf(d.get("layer")):
                continue
            # a wall or a frame painted as a shape of colour is one whatever its line weight; a white shape is a
            # mask behind a label
            painted = d.get("filled") and _coloured(d.get("colour"))
            if not (painted or _dark(d.get("colour"))):
                continue
            w = math.inf if painted else d.get("width") or 0.0
            for a, b in _segments([d]):
                n = math.dist(a, b)
                if n < 1.0 * ppi:
                    continue
                k = len(self.segs)
                self.segs.append((a, b, w, n))
                steps = int(n // 16) + 1
                for c in {(int((a[0] + (b[0] - a[0]) * i / steps) // 32),
                           int((a[1] + (b[1] - a[1]) * i / steps) // 32)) for i in range(steps + 1)}:
                    self.cells[c].append(k)

    def near(self, p: Point, r: float):
        seen: set = set()
        for i in range(int((p[0] - r) // 32), int((p[0] + r) // 32) + 1):
            for j in range(int((p[1] - r) // 32), int((p[1] + r) // 32) + 1):
                for k in self.cells.get((i, j), ()):
                    if k not in seen:
                        seen.add(k)
                        yield self.segs[k]

    def is_dimension(self, a: Point, b: Point) -> bool:
        """The line is a dimension line: a slanted tick is drawn through it at both its ends. (A wall's hatching ends at
        its face, it does not run through it.)"""
        long = math.dist(a, b)
        if long < 1:
            return False
        u = ((b[0] - a[0]) / long, (b[1] - a[1]) / long)

        def ticked(end: Point) -> bool:
            for p, q, _w, n in self.near(end, 8.0 * self.ppi):
                if n > 12.0 * self.ppi or not 0.42 <= abs((q[0] - p[0]) * u[0] + (q[1] - p[1]) * u[1]) / n <= 0.91:
                    continue
                m = ((p[0] + q[0]) / 2 - end[0], (p[1] + q[1]) / 2 - end[1])
                if abs(m[0] * u[1] - m[1] * u[0]) <= 0.15 * n and abs(m[0] * u[0] + m[1] * u[1]) <= 8.0 * self.ppi:
                    return True
            return False
        return ticked(a) and ticked(b)

    def _face(self, end: Point, away: Point, weight: float, leaf: Optional[Dict[str, Any]] = None) -> bool:
        """A line of the wall leaves `end` in the direction `away`. The lines of `leaf` are no wall, and neither is a line
        that runs on the other way too, into the doorway: a threshold's or a sill's, met there by a piece of a drawn swing."""
        ppi = self.ppi
        for a, b, w, n in self.near(end, 2.0 * ppi):
            if w < weight or n < FACE_IN * ppi or abs((b[0] - a[0]) * away[1] - (b[1] - a[1]) * away[0]) > 0.07 * n:
                continue
            if leaf and max(_seg_dist(a, leaf["a"], leaf["b"]), _seg_dist(b, leaf["a"], leaf["b"])) <= 2.2 * ppi:
                continue
            runs = [(p[0] - end[0]) * away[0] + (p[1] - end[1]) * away[1] for p in (a, b)]
            if _seg_dist(end, a, b) <= 1.5 * ppi and max(runs) >= FACE_IN * ppi and min(runs) >= -FACE_PAST_IN * ppi:
                return True
        return False

    def jambs(self, h: Point, u: Point, lo: float, hi: float, away: Point, weight: float,
              leaf: Optional[Dict[str, Any]] = None, but: Sequence[Dict[str, Any]] = ()):
        """[(how far along `u` from `h`, is it a cap)] of the wall ends between `lo` and `hi` points. The lines of the
        leaves `but` are no wall's end."""
        ppi, out = self.ppi, []
        mid = (h[0] + u[0] * (lo + hi) / 2, h[1] + u[1] * (lo + hi) / 2)
        for a, b, w, n in self.near(mid, (hi - lo) / 2 + 20 * ppi):
            if w < weight:
                continue
            dx, dy = (b[0] - a[0]) / n, (b[1] - a[1]) / n
            if abs(dx * u[0] + dy * u[1]) > 0.07:                        # not across the doorway line
                continue
            s = ((a[0] + b[0]) / 2 - h[0]) * u[0] + ((a[1] + b[1]) / 2 - h[1]) * u[1]
            if not lo <= s <= hi:
                continue
            if any(max(_seg_dist(a, x["a"], x["b"]), _seg_dist(b, x["a"], x["b"])) <= 2.2 * ppi for x in but):
                continue
            ta = -(a[0] - h[0]) * u[1] + (a[1] - h[1]) * u[0]
            tb = -(b[0] - h[0]) * u[1] + (b[1] - h[1]) * u[0]
            near_t = 0.0 if min(ta, tb) <= 0 <= max(ta, tb) else min(abs(ta), abs(tb))
            if near_t > 6.0 * ppi:
                continue
            if CAP_IN[0] * ppi <= n <= CAP_IN[1] * ppi and (self._face(a, away, weight, leaf)
                                                                or self._face(b, away, weight, leaf)):
                out.append((s, True, min(ta, tb), max(ta, tb)))
            elif n >= 18.0 * ppi and near_t == 0.0:                      # a wall face across: the door is in a corner
                out.append((s, False, 0.0, 0.0))
        return out

    def runs_across(self, h: Point, u: Point, s0: float, s1: float, thick: Tuple[float, float]) -> bool:
        """Is the wall unbroken between the two ends: a line of it, within its thickness, passing the middle of
        the doorway? A range or a sink stands before such a wall."""
        ppi, mid = self.ppi, (s0 + s1) / 2
        at = (h[0] + u[0] * mid, h[1] + u[1] * mid)
        for a, b, w, n in self.near(at, max(abs(thick[0]), abs(thick[1])) + 3 * ppi):
            if w < math.inf or n < 0.6 * (s1 - s0):
                continue
            if abs((b[0] - a[0]) * u[1] - (b[1] - a[1]) * u[0]) > 0.07 * n:          # not along the doorway
                continue
            sa, sb = (sorted((p[0] - h[0]) * u[0] + (p[1] - h[1]) * u[1] for p in (a, b)))
            t = -(a[0] - h[0]) * u[1] + (a[1] - h[1]) * u[0]
            if sa < mid - 2 * ppi and sb > mid + 2 * ppi and thick[0] - 0.5 * ppi <= t <= thick[1] + 0.5 * ppi:
                return True
        return False

    def directions(self, h: Point, weight: float) -> List[Point]:
        """The ways a doorway could run from a hinge at `h`: across any wall line near it."""
        out: List[Point] = []
        for a, b, w, n in self.near(h, 8.0 * self.ppi):
            if w < weight or _seg_dist(h, a, b) > 8.0 * self.ppi:
                continue
            dx, dy = (b[0] - a[0]) / n, (b[1] - a[1]) / n
            for u in ((-dy, dx), (dy, -dx)):
                # (the line of a leaf a few degrees from square runs near the wall's way, and is not it)
                if not any(u[0] * o[0] + u[1] * o[1] > 0.9998 for o in out):
                    out.append(u)
        return out


def _gap_from(walls: _Walls, h: Point, u: Point, lo: float, hi: float, weight: float,
              but: Sequence[Dict[str, Any]] = ()) -> List[float]:
    """Every clear width (points) from a wall end at the hinge to a wall end along `u`, within [lo, hi]. A frame
    draws two lines at each end, so one doorway has several."""
    ppi = walls.ppi
    near = walls.jambs(h, u, -7.0 * ppi, 4.0 * ppi, (-u[0], -u[1]), weight, but=but)
    if not near:
        return []
    far = walls.jambs(h, u, lo - 4.0 * ppi, hi + 4.0 * ppi, u, weight, but=but)
    return [s1 - s0 for s0, cap0, a0, b0 in near for s1, cap1, a1, b1 in far if (cap0 or cap1) and lo <= s1 - s0 <= hi
            and not walls.runs_across(h, u, s0, s1, (a0, b0) if cap0 else (a1, b1))]


def gaps_of(o: Dict[str, Any], walls: _Walls, weight: float, of_walls: bool = False) -> List[float]:
    """The widths, inches per leaf, of the wall gap one opening's leaves stand in; [] when no wall gap is found.
    `of_walls`: only those between two ends of a wall, none of them the leaf's own line. A single leaf's gap is kept with the
    opening ("way": from the hinge to the other jamb); None where several are found, or its swing says another."""
    ppi, leaves = walls.ppi, o["leaves"]
    but = leaves if of_walls else ()
    length = sum(lf["len"] for lf in leaves) / len(leaves)
    found: List[float] = []
    if len(leaves) == 2 and not o["sliding"]:
        ha, hb = o["hinges"]
        d = math.dist(ha, hb)
        if d:
            u = ((hb[0] - ha[0]) / d, (hb[1] - ha[1]) / d)
            # leaves lying along the doorway line are a window's sashes, not doors standing open
            if any(abs((lf_["b"][0] - lf_["a"][0]) * u[0] + (lf_["b"][1] - lf_["a"][1]) * u[1]) < 0.985 * lf_["len"]
                   for lf_ in leaves):
                found = [g / 2 for g in _gap_from(walls, ha, u, d - 5.0 * ppi, d + 7.0 * ppi, weight, but)]
    else:
        lf, ways = leaves[0], []
        for h, tip in ((lf["a"], lf["b"]), (lf["b"], lf["a"])):
            for u in walls.directions(h, weight):
                cos = (u[0] * (tip[0] - h[0]) + u[1] * (tip[1] - h[1])) / lf["len"]
                least = _least_cos(lf) if lf.get("hinge") in (None, h) else -0.2
                if not o["sliding"] and not least <= cos <= 0.966:          # a leaf 15 to about 100 degrees open, or more
                    continue
                hi = 2.2 * length if o["sliding"] else length + 7.0 * ppi
                got = _gap_from(walls, h, u, 0.85 * length, hi, weight, but)
                found += got
                if got:
                    ways.append((h, (h[0] + u[0] * length, h[1] + u[1] * length)))
        if ways and not of_walls:
            hinge, shut = lf.get("hinge"), lf.get("shut")
            ways = [w for w in ways if (hinge is None or w[0] == hinge) and (shut is None or math.dist(w[1], shut) <= 0.5 * length)]
            o["way"] = ways[0] if ways and all(math.dist(p, q) <= 0.3 * length for w in ways for p, q in zip(w, ways[0])) else None
    return sorted({round(g / ppi, 1) for g in found})


def _wall_angles(walls: _Walls, weight: float) -> List[float]:
    """The directions (degrees, mod 90) the walls of the sheet run in: those holding 5% of the heavy line length."""
    hist: Dict[int, float] = defaultdict(float)
    for a, b, w, n in walls.segs:
        if w >= weight and n >= 12.0 * walls.ppi:
            hist[int(round(math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])))) % 90] += n
    total = sum(hist.values())
    return [k for k, v in hist.items() if v >= 0.05 * total] if total else []


def _runs_as_a_wall(ha: Point, hb: Point, angles: Sequence[float]) -> bool:
    if not angles:
        return True
    deg = math.degrees(math.atan2(hb[1] - ha[1], hb[0] - ha[0])) % 90
    return any(min(abs(deg - k), 90 - abs(deg - k)) <= 8 for k in angles)


def _weight_of(leaf: Dict[str, Any], walls: _Walls) -> float:
    """The stroke weight the leaf itself is drawn in."""
    mid = ((leaf["a"][0] + leaf["b"][0]) / 2, (leaf["a"][1] + leaf["b"][1]) / 2)
    ws = [w for a, b, w, n in walls.near(mid, 4.0)
          if w < math.inf and abs(n - leaf["len"]) <= 1.0 and _seg_dist(mid, a, b) <= THICK_IN[1] * walls.ppi]
    return max(ws) if ws else 0.0


def _walls_of(page, ppi: float) -> _Walls:
    """The page's wall ends, read once a page."""
    kept = getattr(page, "_door_walls", None)
    if kept is None or kept[0] is not page.drawings or kept[1] != ppi:
        kept = (page.drawings, ppi, _Walls(page.drawings, ppi))
        page._door_walls = kept
    return kept[2]


#: the thickest wall a doorway stands in (inches)
WALL_THICK_IN = 14.0
#: how wide one doorway can be, inches
DOORWAY_IN = (14.0, 130.0)
#: two ends of a doorway found from two leaves are the same place within this (inches)
SAME_PLACE_IN = 5.0


def _least_cos(lf: Dict[str, Any]) -> float:
    """How far back over its own wall a leaf may stand: a little past square, or as far as its drawn swing runs."""
    wide = min(180.0, lf.get("open") or 0) if lf.get("hinge") and lf.get("sweep") else 0.0
    return math.cos(math.radians(min(180.0, wide + 10.0))) if wide > 100 else -0.2


def _doorways(lf: Dict[str, Any], walls: _Walls, weight: float) -> List[Tuple[Point, Point]]:
    """The wall gaps a leaf's hinge stands at an end of: (the end at the hinge, the other end), the nearest across."""
    if lf.get("ways") is not None:
        return lf["ways"]
    ppi, out, sweep = walls.ppi, [], lf.get("sweep")
    ends = sorted(((lf["a"], lf["b"]), (lf["b"], lf["a"])), key=lambda e: e[0] != lf.get("hinge"))
    for h, tip in ends[:1] if lf.get("hinge") else ends:
        for u in walls.directions(h, weight):
            if sweep and u[0] * sweep[0] + u[1] * sweep[1] < 0:         # the leaf shuts the other way
                continue
            cos = (u[0] * (tip[0] - h[0]) + u[1] * (tip[1] - h[1])) / lf["len"]
            if not _least_cos(lf) <= cos <= 0.985:
                continue
            back = (-u[0], -u[1])
            but = lf.get("sides") or ()                                 # (the leaf's own lines are no wall's end)
            near = walls.jambs(h, u, -7.0 * ppi, 4.0 * ppi, back, weight, lf, but)
            # a post runs on past the hinge this way: its doorway is the one on the hinge's other side
            if not near or any(cap for _s, cap, _a, _b in walls.jambs(h, u, 4.0 * ppi, 12.0 * ppi, back, weight, lf, but)):
                continue
            far = walls.jambs(h, u, DOORWAY_IN[0] * ppi, DOORWAY_IN[1] * ppi, u, weight, None, but)
            ends_ = [(s1 - s0, s0, s1) for s0, cap0, a0, b0 in near for s1, cap1, a1, b1 in far
                     if (cap0 or cap1) and s1 - s0 >= DOORWAY_IN[0] * ppi
                     and not walls.runs_across(h, u, s0, s1, (a0, b0) if cap0 else (a1, b1))]
            if ends_:
                _w, s0, s1 = min(ends_)
                out.append((abs(s0), (h[0] + u[0] * s0, h[1] + u[1] * s0), (h[0] + u[0] * s1, h[1] + u[1] * s1)))
    # a post between two doorways has an end toward each: the leaf hangs at the one it stands at
    lf["ways"] = [(p, q) for off, p, q in out if off <= min(o[0] for o in out) + 1.5 * ppi]
    return lf["ways"]


def _fits(lf: Dict[str, Any], way: Tuple[Point, Point], ppi: float) -> bool:
    """The doorway is one leaf wide."""
    return 0.85 * lf["len"] <= math.dist(*way) <= lf["len"] + 7.0 * ppi


def _same_doorway(a: Tuple[Point, Point], b: Tuple[Point, Point], ppi: float) -> bool:
    near = SAME_PLACE_IN * ppi + 5.0 * ppi              # either may be found on the wall's other face
    return (math.dist(a[0], b[0]) <= near and math.dist(a[1], b[1]) <= near
            or math.dist(a[0], b[1]) <= near and math.dist(a[1], b[0]) <= near)


def _folded(a: Dict[str, Any], b: Dict[str, Any], ppi: float) -> bool:
    """Two panels hinged to each other at one end, standing at an angle: a folding door."""
    if abs(a["len"] - b["len"]) > 1.5 * ppi:
        return False
    d, p, q = min(((math.dist(p, q), p, q) for p in (a["a"], a["b"]) for q in (b["a"], b["b"])), key=lambda e: e[0])
    # two doors hung on one jamb: a hinge that has a doorway (the marks round a fold can lie as a swing does by chance)
    if d > 3.0 * ppi or any(lf.get("hinge") == at and lf.get("ways") for lf, at in ((a, p), (b, q))):
        return False
    far_a, far_b = max((a["a"], a["b"]), key=lambda e: math.dist(e, p)), max((b["a"], b["b"]), key=lambda e: math.dist(e, q))
    turn = abs(math.degrees((math.atan2(far_a[1] - p[1], far_a[0] - p[0]) - math.atan2(far_b[1] - q[1], far_b[0] - q[0])
                             + math.pi) % (2 * math.pi) - math.pi))
    return 15 <= turn <= 165


def _on_one_post(a: Dict[str, Any], b: Dict[str, Any], own: Sequence[Sequence[Tuple[Point, Point]]], ppi: float) -> bool:
    """The end the two panels share stands at a wall's end with a doorway for each: two doors hung on one post. The
    fold of a folding door stands off the wall."""
    p, q = min(((p, q) for p in (a["a"], a["b"]) for q in (b["a"], b["b"])), key=lambda e: math.dist(*e))
    return all(any(math.dist(w[0], at) <= SAME_PLACE_IN * ppi for w in ways) for at, ways in ((p, own[0]), (q, own[1])))


def _one_opening(left: List[Dict[str, Any]], walls: _Walls, weight: float
                 ) -> Tuple[List[Tuple[List[Dict[str, Any]], str]], List[Dict[str, Any]]]:
    """LEAVES THAT STAND IN ONE DOORWAY ARE ONE OPENING. (the leaves of each such opening with what it is, the rest)."""
    ppi = walls.ppi
    ways = [_doorways(lf, walls, weight) for lf in left]
    root = list(range(len(left)))
    kinds: Dict[Tuple[int, int], str] = {}

    def find(i: int) -> int:
        while root[i] != i:
            i = root[i]
        return i

    def fits(i: int, w: Tuple[Point, Point]) -> bool:
        return _fits(left[i], w, ppi)

    grid: Dict[Tuple[int, int], List[int]] = defaultdict(list)
    cell = 2 * LEAF_IN[1] * ppi
    for i, lf in enumerate(left):
        grid[(int(lf["a"][0] // cell), int(lf["a"][1] // cell))].append(i)
    for i, a in enumerate(left):
        cx, cy = int(a["a"][0] // cell), int(a["a"][1] // cell)
        for j in sorted(k for dx in (-1, 0, 1) for dy in (-1, 0, 1) for k in grid.get((cx + dx, cy + dy), ()) if k > i):
            b = left[j]
            own = [[w for w in ways[k] if fits(k, w)] for k in (i, j)]
            if _folded(a, b, ppi) and not _on_one_post(a, b, own, ppi):
                kinds[(i, j)] = "folding"
                continue
            if all(own) and not all(_same_doorway(v, w, ppi) for v in own[0] for w in own[1]):
                continue                                    # each can have a doorway of its own: two doors
            for wa in ways[i]:
                for wb in ways[j]:
                    if (i, j) in kinds or not _same_doorway(wa, wb, ppi):
                        continue
                    across = math.dist(*wa)
                    if fits(i, wa) and fits(j, wb):
                        kinds[(i, j)] = "same"
                    elif abs(across - a["len"] - b["len"]) <= 7.0 * ppi and math.dist(wa[0], wb[0]) > 0.5 * across:
                        kinds[(i, j)] = "uneven" if abs(a["len"] - b["len"]) > 2.0 else "two ways"
    for i, j in kinds:
        root[find(j)] = find(i)
    # two folding doors that meet in one doorway fold as one
    folds = {find(i) for (i, _j), k in kinds.items() if k == "folding"}
    of = defaultdict(list)
    for i in range(len(left)):
        of[find(i)].append(i)
    for a in sorted(folds):
        for b in sorted(folds):
            if a < b and find(a) != find(b) and any(
                    _same_doorway(wa, wb, ppi) and math.dist(wa[0], wb[0]) > 0.5 * math.dist(*wa)
                    for i in of[a] for j in of[b] for wa in ways[i] for wb in ways[j]):
                root[find(b)] = find(a)
    groups = defaultdict(list)
    for i in range(len(left)):
        groups[find(i)].append(i)
    out, rest = [], []
    for g in groups.values():
        if len(g) == 1:
            rest.append(left[g[0]])
        else:
            said = {k for (i, _j), k in kinds.items() if i in g}
            out.append(([left[i] for i in g], next(k for k in ("folding", "uneven", "two ways", "same") if k in said)))
    return out, rest


def _along(p: Point, a: Point, b: Point) -> Tuple[float, float]:
    """(how far along the line a-b from a, how far off it)."""
    n = math.dist(a, b) or 1.0
    ux, uy = (b[0] - a[0]) / n, (b[1] - a[1]) / n
    return (p[0] - a[0]) * ux + (p[1] - a[1]) * uy, -(p[0] - a[0]) * uy + (p[1] - a[1]) * ux


def _is_threshold(lf: Dict[str, Any], spans: Sequence[Tuple[Point, Point]], ppi: float) -> bool:
    """A strip lying along a doorway, inside the wall gap of a door already read, is that door's threshold."""
    for a, b in spans:
        (sa, ta), (sb, tb) = _along(lf["a"], a, b), _along(lf["b"], a, b)
        if min(sa, sb) >= -3 * ppi and max(sa, sb) <= math.dist(a, b) + 3 * ppi and abs(ta - tb) <= 0.05 * lf["len"] \
                and max(abs(ta), abs(tb)) <= 9 * ppi:
            return True
    return False


#: a frame's piece is as long as the wall is thick (inches, with its two trims), and the wall's end is this near it
FRAME_PIECE_IN, FRAME_OFF_IN = 21.0, 3.0


def _is_frame(lf: Dict[str, Any], walls: _Walls, weight: float) -> bool:
    """A piece of a door's FRAME: it lies across the end of a wall and is only as long as the wall is thick. The wall's
    two faces run away from its two ends, or from the two ends of a cap that stands right behind it. A leaf has a wall
    at its hinge and none at its tip."""
    ppi = walls.ppi
    if lf.get("hinge") or lf["len"] > FRAME_PIECE_IN * ppi:
        return False
    a, b = lf["a"], lf["b"]
    ux, uy = (b[0] - a[0]) / lf["len"], (b[1] - a[1]) / lf["len"]
    mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    ends = [(a, b)]
    for p, q, w, n in walls.near(mid, FRAME_OFF_IN * ppi + 1):
        if w < weight or not -4.0 * ppi <= n - lf["len"] <= 1.0 * ppi \
                or abs((q[0] - p[0]) * uy - (q[1] - p[1]) * ux) > 0.05 * n:
            continue
        m = ((p[0] + q[0]) / 2 - mid[0], (p[1] + q[1]) / 2 - mid[1])
        if abs(m[0] * ux + m[1] * uy) <= 1.6 * ppi and abs(-m[0] * uy + m[1] * ux) <= FRAME_OFF_IN * ppi:
            ends.append((p, q))
    return any(all(walls._face(e, away, weight, lf) for e in pair) for pair in ends
               for away in ((-uy, ux), (uy, -ux)))


def _lines_across(way: Tuple[Point, Point], walls: _Walls, strips: Sequence[Dict[str, Any]] = ()) -> int:
    """How many lines close a doorway from jamb to jamb, in the wall's own thickness. A door's doorway is open but for
    a threshold; a window's is closed by its sill, its frame and its glass."""
    a, b = way
    ppi, d = walls.ppi, math.dist(a, b)
    ux, uy = (b[0] - a[0]) / d, (b[1] - a[1]) / d
    # (between the wall's two faces, where its ends at both jambs show them: a dimension line runs before the wall)
    thick = getattr(walls, "leaf_weight", 0.0)
    caps = [[c for c in walls.jambs(a, (ux, uy), at - 3.0 * ppi, at + 3.0 * ppi, way, thick) if c[1]]
            for at, way in ((0.0, (-ux, -uy)), (d, (ux, uy)))]
    lo, hi = (min(c[2] for e in caps for c in e) - 3.0 * ppi, max(c[3] for e in caps for c in e) + 3.0 * ppi) if all(caps) \
        else (-WALL_THICK_IN * ppi, WALL_THICK_IN * ppi)
    runs: Dict[int, List[Tuple[float, float]]] = defaultdict(list)
    for p, q, _w, n in walls.near(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), d / 2 + 1):
        if abs((q[0] - p[0]) * uy - (q[1] - p[1]) * ux) > 0.03 * n:
            continue
        off = (p[0] - a[0]) * -uy + (p[1] - a[1]) * ux
        sp, sq = sorted((e[0] - a[0]) * ux + (e[1] - a[1]) * uy for e in (p, q))
        if abs(off) > WALL_THICK_IN * ppi or not lo <= off <= hi or sp < -4.0 * ppi or sq > d + 4.0 * ppi:
            continue
        if any(max(_seg_dist(p, s["a"], s["b"]), _seg_dist(q, s["a"], s["b"])) <= 2.2 * ppi for s in strips):
            continue
        runs[round(off / (0.5 * ppi))].append((sp, sq))
    seen: List[int] = []
    for k in sorted(runs):
        done = had = 0.0
        for sp, sq in sorted(runs[k]):
            had += max(min(sq, d) - max(sp, done, 0.0), 0.0)
            done = max(done, sq)
        if had >= 0.88 * d and not (seen and k - seen[-1] <= 1):
            seen.append(k)
    return len(seen)


#: a doorway closed from jamb to jamb by this many lines is a window's
WINDOW_LINES = 3


def is_window_at(way: Tuple[Point, Point], walls: _Walls, strips: Sequence[Dict[str, Any]] = ()) -> bool:
    return _lines_across(way, walls, strips) >= WINDOW_LINES


def _closed_line(lf: Dict[str, Any]) -> Optional[Tuple[Point, Point]]:
    """Where the leaf lies when it is shut, when its swing says so and it stands square to the wall."""
    h, w = lf.get("hinge"), lf.get("sweep")
    return (h, (h[0] + w[0] * lf["len"], h[1] + w[1] * lf["len"])) if h and w else None


def _read_openings(page, boxes: Sequence[Any], ppi: float) -> List[Dict[str, Any]]:
    """The openings drawn with leaves this reader measures, their widths not yet read."""
    layers = set(door_layers(page))
    draws = [d for d in page.drawings if _dark(d.get("colour"))
             and ((d.get("layer") or "") in layers if layers else not plw.is_no_leaf(d.get("layer")))]
    leaves = find_leaves(_segments(draws), ppi)
    ink = _Ink(page.drawings) if leaves else None
    for lf in leaves:
        lf["hinge"] = swing_of(lf, ink, ppi)
    walls = _walls_of(page, ppi)
    long_ = sorted(_weight_of(lf, walls) for lf in leaves if lf["len"] > FRAME_PIECE_IN * ppi)
    frames = [lf for lf in leaves if long_ and _is_frame(lf, walls, 0.95 * long_[len(long_) // 2])]
    leaves = [lf for lf in leaves if not any(lf is f for f in frames)]
    walls.frames, walls.loose = frames, []
    if not leaves:                          # a shaft's panels may still be drawn with open ends
        lifts: List[Dict[str, Any]] = []
        _shaft_doors(lifts, draws, boxes, ppi, page.drawings)
        return lifts
    weights = sorted(_weight_of(lf, walls) for lf in leaves)
    weight = 0.95 * weights[len(weights) // 2]
    walls.leaf_weight = weight
    walls.pockets, walls.panes = [], []
    angles = _wall_angles(walls, weight)
    pairs: List[Tuple[float, int, int]] = []
    halves: List[Dict[str, Any]] = []                       # read as single doors, and perhaps the leaves of a pair
    used: set = set()
    groups: List[Tuple[List[Dict[str, Any]], Dict[str, Any]]] = []
    for g in _two_rows(leaves, ppi):
        used |= set(g)
        groups.append(([leaves[i] for i in g], {"kind": "two rows", "sliding": True}))
    # THE GLASS OF A LEAF is a strip drawn inside the leaf: no second door
    for i, a in enumerate(leaves):
        if a["hinge"] and i not in used:
            used |= (panes := {j for j, b in enumerate(leaves) if j not in used and j != i and b["len"] < a["len"] - 2.0 * ppi
                               and max(_seg_dist(p, a["a"], a["b"]) for p in (b["a"], b["b"])) <= 1.5 * ppi})
            walls.panes += [leaves[j] for j in panes]
    for i, a in enumerate(leaves):
        for j in range(i + 1, len(leaves)):
            # (two panels that lie shut on two tracks and pass each other mirror each other too: they slide)
            if math.dist(a["a"], leaves[j]["a"]) <= 3 * a["len"] and not (_stacked(a, leaves[j]) and _overlap(a, leaves[j])):
                hinges = _facing(a, leaves[j], ppi, angles)
                # with no swing on each to say which end is hinged, the free ends of two doors that open away from each
                # other are also a door's width apart: a wall runs between those, and between no pair's free ends
                if hinges and not (a["hinge"] and leaves[j]["hinge"]) and _parted(a, leaves[j], hinges, walls, weight) \
                        and not (gaps_of({"leaves": [a, leaves[j]], "sliding": False, "hinges": hinges}, walls, weight)
                                 and _only_a_line_between(*hinges, walls, weight)):
                    hinges = None
                if hinges and (_face_each_other(a, leaves[j], hinges, walls, weight)
                               or _two_doors(a, leaves[j], hinges, walls, weight)):
                    if _may_be_one(*hinges, a, leaves[j], walls, weight):
                        halves += [a, leaves[j]]
                    hinges = None
                # (the inner panels of two folding doors that meet in one doorway mirror each other as a pair's leaves do)
                if hinges and all(any(k not in (i, j) and k not in used and not c["hinge"] and _folded(leaves[m], c, ppi)
                                      for k, c in enumerate(leaves)) for m in (i, j) if not leaves[m]["hinge"]) \
                        and not (a["hinge"] or leaves[j]["hinge"]):
                    hinges = None
                if hinges:
                    pairs.append((math.dist(a["a"], leaves[j]["a"]), i, j, hinges))
    for _d, i, j, hinges in sorted(pairs):
        if i not in used and j not in used:
            used |= {i, j}
            groups.append(([leaves[i], leaves[j]], {"hinges": hinges}))
    # THE STRIP IN A DOORWAY is a threshold, not a second leaf. Where no wall gap says which of two is the strip (one
    # stands open, one lies where it shuts), they are one door all the same
    spans = [g[1]["hinges"] for g in groups if "hinges" in g[1]]
    spans += [w for lf in leaves for w in _doorways(lf, walls, weight) if _fits(lf, w, ppi)]
    strips = {i for i, lf in enumerate(leaves) if i not in used and _is_threshold(lf, spans, ppi)}
    for i, a in enumerate(leaves):
        shut = _closed_line(a) if i not in used | strips else None
        if shut:
            strips |= {j for j, b in enumerate(leaves) if j != i and j not in used | strips
                       and math.dist(b["a"], a["hinge"]) <= 2 * b["len"] and _is_threshold(b, [shut], ppi)
                       and not _doorways(b, walls, weight)}
    # A LEAF PART WAY IN ITS POCKET: the pocket is drawn in the wall, a strip as long as the leaf or a little longer that
    # the leaf lies in along part of its length
    for i, a in enumerate(leaves):
        for j, b in enumerate(leaves):
            # (two panels that slide past each other stand alike, each in the other's line: neither is a pocket)
            if i != j and not {i, j} & (used | strips) and not a["hinge"] and not b["hinge"] \
                    and _in_its_pocket(a, b, walls, weight) and not _in_its_pocket(b, a, walls, weight):
                used |= {i, j}
                groups.append(([a], {"kind": "pocket"}))
                walls.pockets.append(b)
    for i, a in enumerate(leaves):
        if i not in used | strips and _half_in_the_wall(a, walls, weight, bool(layers)) \
                and not any(j != i and j not in used and _stacked(a, b) for j, b in enumerate(leaves)):
            used.add(i)
            groups.append(([a], {"kind": "pocket"}))
    slid = []
    for i, a in enumerate(leaves):
        for j in range(i + 1, len(leaves)):
            b = leaves[j]
            if i in used or j in used or (i in strips) != (j in strips) or a["hinge"] and b["hinge"] \
                    or not _stacked(a, b):
                continue
            over = _overlap(a, b)
            ends = max(((p, q) for p in (a["a"], a["b"]) for q in (b["a"], b["b"])), key=lambda e: math.dist(*e))
            # panels that pass each other on two tracks are never two doors facing across a corridor
            if over or not _face_each_other(a, b, ends, walls, weight):
                slid.append((not over, i, j))
    for flat, i, j in sorted(slid):                         # the panels that overlap first
        # A WALL'S TWO BOARDS, one on each of its faces, stand further apart than the two tracks of a sliding door
        if not flat and not layers and i not in used and j not in used and abs(_along(
                ((leaves[j]["a"][0] + leaves[j]["b"][0]) / 2, (leaves[j]["a"][1] + leaves[j]["b"][1]) / 2),
                leaves[i]["a"], leaves[i]["b"])[1]) > TRACKS_IN * ppi:
            used |= {i, j}
        if i not in used and j not in used and i not in strips:
            used |= {i, j}
            groups.append(([leaves[i], leaves[j]], {"sliding": True, "kind": "end to end" if flat else None}))
    used |= strips
    together, rest = _one_opening([lf for i, lf in enumerate(leaves) if i not in used], walls, weight)
    # (a doorway that a door swings in is that door's: a panel by it is a piece of furniture)
    taken = [w for g, _how in groups for lf in g for w in _doorways(lf, walls, weight)]
    taken += [w for lf in rest if lf["hinge"] for w in _doorways(lf, walls, weight)]
    for i, lf in enumerate(rest):
        two = next((k for k in rest[i + 1:] if not any(k is x or lf is x for g, _h in groups for x in g)
                    and _two_on_the_face(lf, k, walls, weight, taken)), None)
        if two is not None:
            groups.append(([lf, two], {"kind": "surface"}))
    rest = [lf for lf in rest if not any(lf is x for g, _h in groups for x in g)]
    face = [lf for lf in rest if _on_the_face(lf, walls, weight, taken)]
    rest = [lf for lf in rest if not any(lf is x for x in face)]
    groups += [([lf], {"kind": "surface"}) for lf in face]
    # A LEAF ALONE is a door off the door layer when a swing is drawn round it, or it stands open in a wall gap
    alone = [lf for lf in rest if layers or lf["hinge"]
             or gaps_of({"leaves": [lf], "sliding": False}, walls, weight)]
    by_words: List[Dict[str, Any]] = []
    # (at the end of a wall drawn as one heavy stroke no opening can be measured, and at another its jambs may not be read: a leaf
    # at a wall's end with its own width printed at it is no nothing, and is named)
    if not layers and (heavy := [(a, b) for a, b, w, n in walls.segs if HEAVY_IN * ppi <= w < math.inf or w >= weight and n >= 12.0 * ppi]):
        from lib import plan_door_sizes as pds
        said = [t for t in pds.sheet_sizes(page, boxes)[0] if t["sure"] and not t.get("room")]
        by_words = [lf for lf in rest if not any(lf is x for x in alone) and any(
            abs(t["width"] - lf["len"] / ppi) <= AGREE_IN and _seg_dist(t["at"], lf["a"], lf["b"]) <= SMEARED_AT * lf["len"] for t in said)
            and any(math.dist(p, e) <= 7.0 * ppi for p in (lf["a"], lf["b"]) for s in heavy for e in s)]
        alone += by_words
    walls.loose = [lf for lf in rest if not any(lf is x for x in alone)]
    groups += [(g, {"kind": k}) for g, k in together] + [([lf], {}) for lf in alone]
    out = [_opening(g, ppi, **how) for g, how in groups]
    for o in out:
        if o["n"] == 1 and any(o["leaves"][0] is lf for lf in halves):
            o["half"] = True
        if o["n"] == 1 and any(o["leaves"][0] is lf for lf in by_words) \
                and not any(HEAVY_IN * ppi <= s[2] < math.inf and math.dist(p, e) <= 7.0 * ppi for lf in o["leaves"] for p in (lf["a"], lf["b"])
                            for s in walls.segs for e in s[:2]):
            o["by_words"] = True
        if o["kind"] is None and not o["sliding"] and o["n"] == 2 \
                and abs(o["leaves"][0]["len"] - o["leaves"][1]["len"]) > UNEVEN_IN * ppi:
            o["kind"] = "uneven"                            # one wide leaf and one narrow: no pair of any one width
        o["gaps"] = gaps_of(o, walls, weight) if o["kind"] is None or o["sliding"] else []
        o["wall_gaps"] = gaps_of(o, walls, weight, True) if o["gaps"] and not o["sliding"] else []
        o["doorways"] = [w for lf in o["leaves"] for w in _doorways(lf, walls, weight)] if not o["sliding"] else []
        if o["kind"] == "folding" and not o["doorways"]:        # (no swing is a folding door's own: any end may be hung)
            o["doorways"] = [w for lf in o["leaves"] for w in _doorways({k: lf[k] for k in ("a", "b", "len")}, walls, weight)]
        o["on_layer"] = bool(layers)
        o["strips"] = [leaves[i] for i in strips] + frames + walls.pockets + walls.panes
        if o["n"] == 2 and o["hinges"] and o["kind"] is None and not o["sliding"]:
            it = _between(o, walls)
            o["line"] = bool(it) and it[0] == "line"
            o["post"] = _two_at_a_post(o, it[1:], walls, weight) if it and it[0] == "post" else None
    _mates(out, rest, walls, weight, ppi)
    _shaft_doors(out, draws, boxes, ppi, page.drawings)
    return sorted(out, key=lambda o: (o["centre"][1], o["centre"][0]))


def in_one_gap(o: Dict[str, Any], p: Dict[str, Any], walls: _Walls, weight: float) -> bool:
    """THE PANELS OF ONE SLIDING DOOR read as two: both lie along one line of the wall with no swing, end to end or nearly,
    and no wall's end and no wall stands between them."""
    ppi = walls.ppi
    if any(x.get("arcs") or x.get("removal") or x.get("elevator") or any(lf.get("hinge") for lf in x["leaves"]) for x in (o, p)):
        return False
    for x, y in ((o, p), (p, o)):                           # (what lies in a folding door's own doorway is a piece of it)
        for a, b in x["doorways"] if x.get("kind") == "folding" else ():
            s, t = _along(((y["box"][0] + y["box"][2]) / 2, (y["box"][1] + y["box"][3]) / 2), a, b)
            if 0.0 <= s <= math.dist(a, b) and abs(t) <= max(lf["len"] for lf in x["leaves"]):
                return True
    long_ = max((x for x in (o, p) if x["sliding"] or x.get("kind") == "pocket"), key=lambda x: x["drawn_in"], default=None)
    if long_ is None:
        return False
    lf = long_["leaves"][0]
    u = ((lf["b"][0] - lf["a"][0]) / lf["len"], (lf["b"][1] - lf["a"][1]) / lf["len"])
    spans = []
    for x in (o, p):
        x0, y0, x1, y1 = x["box"]
        at = [((q[0] - lf["a"][0]) * u[0] + (q[1] - lf["a"][1]) * u[1], -(q[0] - lf["a"][0]) * u[1] + (q[1] - lf["a"][1]) * u[0])
              for q in ([e for g in x["leaves"] for e in (g["a"], g["b"])] if x["sliding"] or x.get("kind") else
                        [(x0, y0), (x1, y0), (x1, y1), (x0, y1)])]
        spans.append((min(s for s, _t in at), max(s for s, _t in at), min(abs(t) for _s, t in at)))
    (a0, a1, ta), (b0, b1, tb) = sorted(spans)
    if max(ta, tb) > 6.0 * ppi or not -3.0 * ppi <= b0 - a1 <= 12.0 * ppi:
        return False
    back = (-u[0], -u[1])
    return not any(walls.jambs(lf["a"], u, a1 - 2 * ppi, b0 + 2 * ppi, way, weight) for way in (u, back))


def _mates(out: Sequence[Dict[str, Any]], alone: Sequence[Dict[str, Any]], walls: _Walls, weight: float, ppi: float) -> None:
    """ONE LEAF READ AS A DOOR OF ITS OWN, and a doorway as wide as it and a leaf of another width together, that leaf
    standing at the doorway's other end: the two may be one door of two widths (`mate`)."""
    for o in out:
        if o["n"] != 1 or o["kind"] is not None or o["sliding"]:
            continue
        a = o["leaves"][0]
        if a.get("hinge") and a.get("sweep") and any(abs(math.dist(*w) - a["len"]) <= AGREE_IN * ppi for w in _doorways(a, walls, weight)):
            continue                                        # it swings shut in a doorway of its own
        for b in alone:
            both = a["len"] + b["len"]
            if b is a or abs(a["len"] - b["len"]) <= UNEVEN_IN * ppi or math.dist(a["a"], b["a"]) > 2 * both:
                continue
            for p, q in [*_doorways(a, walls, weight), *_doorways(b, walls, weight)]:
                if abs(math.dist(p, q) - both) <= 7.0 * ppi and any(
                        min(math.dist(s, e) for e in (a["a"], a["b"])) <= SAME_PLACE_IN * ppi
                        and min(math.dist(t, e) for e in (b["a"], b["b"])) <= SAME_PLACE_IN * ppi for s, t in ((p, q), (q, p))):
                    o["mate"] = True


def openings(page, boxes: Sequence[Any], ppi: float, tags: Sequence[Dict[str, Any]] = ()) -> List[Dict[str, Any]]:
    """Every drawn door opening: {"leaves", "n" (1 or 2), "centre", "box", "drawn_in" (one leaf's length, inches),
    "width_in" (one leaf's printed width, None when unsettled), "why" (None when settled)}. `tags`: the door tags that
    hold a width (each is the width of the door it names only)."""
    kept = getattr(page, "_door_openings", None)
    if kept is None or kept[0] is not page.drawings or kept[1] != ppi:
        kept = (page.drawings, ppi, _read_openings(page, boxes, ppi))
        page._door_openings = kept
    out = [dict(o, leaves=list(o["leaves"]), tags=[]) for o in kept[2]]
    settle_widths(out, boxes, ppi, tags, page)
    return out


# ── the doors drawn in a way no leaf is measured from: their swing says a door is there ───────────────────────

#: a door's swing: this radius (inches), this much of a circle (degrees)
SWING_IN = (17.0, 62.0)
QUARTER = (55.0, 115.0)
#: a swing of a leaf open less than square, or past it, is one only with its leaf drawn as a line
OPEN_LESS = (28.0, 200.0)
#: a leaf open less than that is a door's where the swing closes an opening in a wall
JUST_OPEN = 14.0
#: the longest piece an arc is drawn in (inches), and the widest gap between two dashes of it
PIECE_IN, DASH_IN = 15.0, 6.5
#: a piece that carries an arc on lies this near the circle already followed (inches)
ARC_OFF_IN = 0.25
#: this much of a broken arc is ink, and this many gaps make a line of dashes and dots
INK_SHARE, MANY_GAPS = 0.35, 8
#: the lines of a stair's treads: this far apart (inches)
TREAD_IN = (8.0, 14.5)


def _seen(colour) -> bool:
    """Ink a person sees: anything clearly darker than the paper (a door drawn grey is a door)."""
    if not colour:
        return False
    vals = [c / 255.0 if max(colour) > 1.0 else c for c in colour]
    return sum(vals) / len(vals) < 0.85


def _curve(it) -> List[Point]:
    p0, c1, c2, p3 = it[1], it[2], it[3], it[4]
    return [tuple((1 - t) ** 3 * p0[i] + 3 * (1 - t) ** 2 * t * c1[i] + 3 * (1 - t) * t * t * c2[i] + t ** 3 * p3[i]
                  for i in (0, 1)) for t in (k / 8 for k in range(9))]


def _circle(pts: Sequence[Point]) -> Optional[Tuple[float, float, float, float]]:
    """(x, y, radius, the worst point's distance off it) of the circle through `pts`, or None for a straight run."""
    n = len(pts)
    mx, my = sum([p[0] for p in pts]) / n, sum([p[1] for p in pts]) / n
    off = [(p[0] - mx, p[1] - my) for p in pts]
    suu = svv = suv = su = sv = 0.0
    for a, b in off:                            # (one pass: a dense sheet asks this a hundred thousand times)
        aa, bb = a * a, b * b
        suu += aa
        svv += bb
        suv += a * b
        su += (aa + bb) * a
        sv += (aa + bb) * b
    su, sv = su / 2, sv / 2
    den = suu * svv - suv * suv
    if abs(den) < 1e-6 * max(suu * svv, 1e-9):
        return None
    cx, cy = (su * svv - sv * suv) / den, (sv * suu - su * suv) / den
    r = math.sqrt(cx * cx + cy * cy + (suu + svv) / n)
    return cx + mx, cy + my, r, max([abs(math.hypot(a - cx, b - cy) - r) for a, b in off])


def _turned(c: Point, p: Point, by: float) -> Point:
    """`p` turned about `c` by `by` radians."""
    x, y = p[0] - c[0], p[1] - c[1]
    return (c[0] + x * math.cos(by) - y * math.sin(by), c[1] + x * math.sin(by) + y * math.cos(by))


def _is_dashed_line(gaps: Sequence[float], sweep: float, ink: float) -> bool:
    """The gaps in an arc are those of a dashed line: enough of it is ink, and the gaps are alike, or it is a whole
    door's swing in many dashes and dots. The chips a concrete wall is filled with also lie on circles by chance."""
    gaps = sorted(gaps)
    if not gaps:
        return True
    usual = gaps[len(gaps) // 2] if len(gaps) % 2 else sum(gaps[len(gaps) // 2 - 1:len(gaps) // 2 + 1]) / 2
    alike = sum(abs(g - usual) <= 0.15 * usual for g in gaps)
    return ink >= INK_SHARE and (3 * alike >= 2 * len(gaps) or sweep >= 75.0 and len(gaps) >= MANY_GAPS)


#: a dash of an arc lies along the arc; a stroke this far askew of it (degrees) is a hatch's
OFF_ROUND_DEG = 12.0


def swings(page, ppi: float) -> List[Dict[str, Any]]:
    """Every door swing drawn on the page, on any layer, solid or dashed, in curves or in short lines: [{"hinge",
    "r", "ends" (the two ends of the arc), "sweep" (degrees), "leaf" (the end a line from the hinge runs to, or None),
    "layer"}]. A full circle (a turning space, a table) and an arc of no door's radius are not swings. A leaf drawn
    with two lines (a gate, a stock symbol stretched to size) is a door's by any curve that joins its tip to a point
    a leaf's length from its hinge, whatever the curve's own centre."""
    from lib.plan_openings import is_removal_layer
    lo, hi = SWING_IN[0] * ppi, SWING_IN[1] * ppi
    longest, dash = PIECE_IN * ppi, DASH_IN * ppi
    door_on = set(door_layers(page))
    pieces: List[Tuple[Point, Point, float, float, str]] = []           # ends, direction (degrees), length, layer
    leaf_lines: Dict[Tuple[int, int], List[Tuple[Point, Point]]] = defaultdict(list)
    curves: List[Tuple[Point, Point, Point, str]] = []                  # end, end, middle, layer
    for d in page.drawings:
        layer = d.get("layer") or ""
        if not _seen(d.get("colour")) or plw.is_no_swing(layer) or is_removal_layer(layer):
            continue
        for it in d.get("items") or []:
            if it[0] == "l":
                runs = [(it[1][0], it[1][1]), (it[2][0], it[2][1])]
            elif it[0] == "c":
                runs = _curve(it)
                if 0.4 * lo <= math.dist(runs[0], runs[8]) <= 1.5 * hi:
                    curves.append((runs[0], runs[8], runs[4], layer))
                if math.dist(runs[0], runs[4]) + math.dist(runs[4], runs[8]) < 3.0 * ppi:
                    runs = [runs[0], runs[8]]
            else:
                continue
            for p, q in zip(runs, runs[1:]):
                n = math.dist(p, q)
                if 0.25 * ppi <= n <= longest:
                    pieces.append((p, q, math.degrees(math.atan2(q[1] - p[1], q[0] - p[0])), n, layer))
                if lo - 4 * ppi <= n <= hi + 4 * ppi and it[0] == "l":
                    for e, f in ((p, q), (q, p)):
                        leaf_lines[(int(e[0] // 8), int(e[1] // 8))].append((e, f))
    # by place and by the way the piece runs on from that end, 24 degrees to a slot
    grid: Dict[Tuple[int, int, int], List[Tuple[int, int, float, float]]] = defaultdict(list)
    fine_grid: Dict[Tuple[int, int, int], List[Tuple[int, int, float, float]]] = defaultdict(list)
    wide_grid: Dict[Tuple[int, int, int], List[Tuple[int, int, float, float]]] = defaultdict(list)
    for k, pc in enumerate(pieces):
        for e in (0, 1):
            on = (pc[2] + (180.0 if e else 0.0)) % 360.0
            end = (k, e, pc[e][0], pc[e][1])
            grid[(int(pc[e][0] // 4), int(pc[e][1] // 4), int(on // 24))].append(end)
            fine_grid[(int(pc[e][0]), int(pc[e][1]), int(on // 24))].append(end)
            wide_grid[(int(pc[e][0] // dash), int(pc[e][1] // dash), int(on // 24))].append(end)
    used = bytearray(len(pieces))

    def lines_at(c: Point, tol: float):
        """The lines of a leaf's length that start within `tol` of `c`: (start, other end)."""
        for i in range(int((c[0] - tol) // 8), int((c[0] + tol) // 8) + 1):
            for j in range(int((c[1] - tol) // 8), int((c[1] + tol) // 8) + 1):
                for e, f in leaf_lines.get((i, j), ()):
                    if math.dist(e, c) <= tol:
                        yield e, f

    def beside(e: Point, f: Point, apart: Tuple[float, float]) -> int:
        """How many lines as long as (e, f) run beside it, `apart` (points) from it."""
        n = math.dist(e, f)
        ux, uy = (f[0] - e[0]) / n, (f[1] - e[1]) / n
        got = set()
        for a, b in lines_at(e, apart[1] + 2.0 * ppi):
            off = (a[0] - e[0]) * -uy + (a[1] - e[1]) * ux
            if apart[0] <= abs(off) <= apart[1] and abs((b[0] - f[0]) * -uy + (b[1] - f[1]) * ux - off) <= 0.7 * ppi \
                    and abs(math.dist(a, b) - n) <= 3.0 * ppi:
                got.add(round(off / ppi))
        return len(got)

    def is_leaf(e: Point, f: Point) -> bool:
        """The line is a leaf and not a stair's tread: no line as long runs beside it a tread away."""
        return not beside(e, f, (TREAD_IN[0] * ppi, TREAD_IN[1] * ppi))

    after: Dict[Tuple[int, int, bool], List[Tuple[float, int, int, float]]] = {}

    def follows(k0: int, e0: int, touching: bool) -> List[Tuple[float, int, int, float]]:
        """The pieces that may carry an arc on past the end `e0` of piece `k0`, nearest first: those that touch it, or
        those a dash's gap away. [(cost, piece, its near end, the turn)]"""
        x, y = pieces[k0][e0]
        way = pieces[k0][2] + (0.0 if e0 else 180.0)
        ux, uy = math.cos(math.radians(way)), math.sin(math.radians(way))
        slots = {int(((way + a) % 360.0) // 24) for a in (-32.0, -12.0, 12.0, 32.0)}
        reach, ends_at, cell = (1.0, fine_grid, 1.0) if touching else (dash, wide_grid, dash)
        near, got = reach * reach, []
        for i in range(int((x - reach) // cell), int((x + reach) // cell) + 1):
            for j in range(int((y - reach) // cell), int((y + reach) // cell) + 1):
                for slot in slots:
                    for k, e, px, py in ends_at.get((i, j, slot), ()):
                        dx, dy = px - x, py - y
                        gap = dx * dx + dy * dy
                        if gap > near or k == k0 or gap > 1.0 and dx * ux + dy * uy <= 0.0:
                            continue
                        gap = math.sqrt(gap)
                        turn = (pieces[k][2] + (180.0 if e else 0.0) - way + 180.0) % 360.0 - 180.0
                        if 0.4 <= abs(turn) <= 32.0 and (gap <= 1.0 or dx * ux + dy * uy >= 0.9 * gap):
                            got.append((gap + 0.05 * abs(turn), k, e, turn))
        return sorted(got)

    def onward(k0: int, e0: int, turned: float, skip: set) -> Optional[Tuple[int, int, float]]:
        """The piece an arc runs on in past the end `e0` of piece `k0`: (piece, its near end, the turn)."""
        for touching in (True, False):
            got = after.get((k0, e0, touching))
            if got is None:
                got = after[(k0, e0, touching)] = follows(k0, e0, touching)
            for _cost, k, e, turn in got:
                if not used[k] and k not in skip and turned * turn >= 0:
                    return k, e, turn
        return None

    def dashed(c: Point, end: Point) -> bool:
        """A leaf in dashes runs from `c` to `end`: short pieces along that line, over half of it and near both ends."""
        n = math.dist(c, end)
        ux, uy = (end[0] - c[0]) / n, (end[1] - c[1]) / n
        way, wide = math.degrees(math.atan2(uy, ux)), 2.5 * ppi
        slots = {int(((way + a) % 360.0) // 24) for a in (-5.0, 5.0)}
        cells = {(int((c[0] + ux * t - uy * o) // 4), int((c[1] + uy * t + ux * o) // 4))
                 for t in range(-4, int(n) + 5, 2) for o in (-wide, -wide / 2, 0.0, wide / 2, wide)}
        runs: List[Tuple[float, float]] = []
        for i, j in cells:
            for slot in slots:
                for k, e, px, py in grid.get((i, j, slot), ()):
                    q = pieces[k][1 - e]
                    a, b = (px - c[0]) * ux + (py - c[1]) * uy, (q[0] - c[0]) * ux + (q[1] - c[1]) * uy
                    if pieces[k][3] >= 1.5 * ppi and abs((pieces[k][2] - way + 90.0) % 180.0 - 90.0) <= 5.0 \
                            and all(abs((p[1] - c[1]) * ux - (p[0] - c[0]) * uy) <= wide for p in ((px, py), q)):
                        runs.append((max(min(a, b), 0.0), min(max(a, b), n)))
        done = had = 0.0
        for a, b in sorted(runs):
            had += max(b - max(a, done), 0.0)
            done = max(done, b)
        return bool(runs) and had >= 0.5 * n and min(runs)[0] <= dash + 2 * ppi and done >= n - dash - 2 * ppi

    def points_of(chain) -> List[Point]:
        return [p for k, e in chain for p in (pieces[k][e], pieces[k][1 - e])]

    def fits_a_door(fit) -> bool:
        return fit is not None and lo <= fit[2] <= hi and fit[3] <= max(0.8, 0.02 * fit[2])

    def trimmed(chain):
        """The arc without the pieces at its ends that lie off its circle: a jamb's line goes on where the arc ends,
        and a short arc takes the circle with it."""
        off = max(ARC_OFF_IN * ppi, 0.25)
        for _ in range(4):
            for rest, end in ((chain[1:], chain[0]), (chain[:-1], chain[-1])):
                fit = _circle(points_of(rest)) if len(rest) >= 4 else None
                if fit and fit[3] <= off and lo <= fit[2] <= hi and any(abs(math.dist(p, fit[:2]) - fit[2]) > off for p in points_of([end])):
                    chain = rest
                    break
            else:
                return chain
        return chain

    def on_one_circle(k0: int) -> List[Tuple[int, int]]:
        """The arc through piece `k0`, followed both ways a piece at a time only while the pieces lie on ONE circle: a
        wall's end, a second door's swing or a tile's edge that carries the line on past the arc ends it there."""
        off = max(ARC_OFF_IN * ppi, 0.25)
        chain, skip, open_, turned, fit = [(k0, 0)], {k0}, [True, True], 0.0, None
        while any(open_) and len(chain) < 200:
            for forward in (True, False):
                if not open_[not forward]:
                    continue
                k, e = chain[-1] if forward else chain[0]
                at = 1 - e if forward else e
                step = None
                for touching in (True, False):
                    if (k, at, touching) not in after:
                        after[(k, at, touching)] = follows(k, at, touching)
                    for _cost, k2, e2, turn in after[(k, at, touching)]:
                        way = turn if forward else -turn
                        if used[k2] or k2 in skip or turned * way < 0:
                            continue
                        near, far = pieces[k2][e2], pieces[k2][1 - e2]
                        run = (pieces[k][3] + pieces[k2][3]) / 2 + math.dist(pieces[k][at], near)
                        if not 0.6 * lo <= run / math.radians(abs(turn)) <= 1.5 * hi:
                            continue                                    # it bends as no door's swing does
                        if fit is not None:
                            if any(abs(math.dist(p, fit[:2]) - fit[2]) > off for p in (near, far)):
                                continue
                        elif len(chain) >= 2:
                            more = _circle(points_of(chain) + [near, far])
                            if more is None or more[3] > off:
                                continue
                        step = (k2, e2, way)
                        break
                    if step:
                        break
                if step is None:
                    open_[not forward] = False
                    continue
                k2, e2, way = step
                skip.add(k2)
                turned = turned or way
                if forward:
                    chain.append((k2, e2))
                else:
                    chain.insert(0, (k2, 1 - e2))
                fit = _circle(points_of(chain)) if len(chain) >= 4 else None
        return chain

    out: List[Dict[str, Any]] = []
    for k0, pc in enumerate(pieces):
        # every quarter circle holds a piece that runs askew: walls, tiles and hatches do not start one
        if used[k0] or not (12.0 <= pc[2] % 90.0 <= 41.0 or 49.0 <= pc[2] % 90.0 <= 78.0):
            continue
        chain, skip, turned, total = [(k0, 0)], {k0}, 0.0, 0.0
        for forward in (True, False):
            while len(chain) < 200 and abs(total) < 380:
                k, e = chain[-1] if forward else chain[0]
                got = onward(k, 1 - e if forward else e, turned if forward else -turned, skip)
                if got is None:
                    break
                k2, e2, turn = got
                skip.add(k2)
                total += turn if forward else -turn
                turned = turned or (turn if forward else -turn)
                if forward:
                    chain.append((k2, e2))
                else:
                    chain.insert(0, (k2, 1 - e2))
        if len(chain) < 3 or abs(total) < 0.6 * JUST_OPEN:
            continue
        pts = points_of(chain)
        fit = _circle(pts)
        # (the swings of two doors hung back to back meet in one line that is nearly one circle)
        if not fits_a_door(fit) or abs(total) > QUARTER[1] and fit[3] > max(ARC_OFF_IN * ppi, 0.25):
            chain = on_one_circle(k0) if len(chain) > 3 else []
            if len(chain) < 3:
                continue
            pts, skip = points_of(chain), {k for k, _e in chain}
            fit = _circle(pts)
            if not fits_a_door(fit):
                continue
        elif fit[3] > max(ARC_OFF_IN * ppi, 0.25) and len(chain) > 4:
            # (a frame's side or the dashes of another line carry it on nearly round: the one circle in it is the swing)
            one = on_one_circle(k0)
            on = _circle(points_of(one)) if len(one) >= 4 else None
            if fits_a_door(on) and on[3] <= max(ARC_OFF_IN * ppi, 0.25) \
                    and math.degrees(sum(pieces[k][3] for k, _e in one) / on[2]) >= QUARTER[0]:
                chain = one
        arc = trimmed(chain)
        if len(arc) < len(chain):                       # a wrong piece may have stood in the way of the next dash
            more = on_one_circle(arc[len(arc) // 2][0])
            arc = more if len(more) > len(arc) and fits_a_door(_circle(points_of(more))) else arc
        chain = arc
        pts, skip = points_of(chain), {k for k, _e in chain}
        fit = _circle(pts)
        cx, cy, r, _off = fit
        turn = 0.0
        for p, q in zip(pts, pts[1:]):
            turn += (math.degrees(math.atan2(q[1] - cy, q[0] - cx) - math.atan2(p[1] - cy, p[0] - cx)) + 180) % 360 - 180
        ink = sum(pieces[k][3] for k in skip) / max(r * math.radians(abs(turn)), 1e-6)
        gaps = [g for p, q in zip(pts[1::2], pts[2::2]) if (g := math.dist(p, q)) > 1.0]
        if not _is_dashed_line(gaps, abs(turn), ink):
            continue
        for k in skip:
            used[k] = 1
        ends, c = (pts[0], pts[-1]), (cx, cy)
        drawn_to = None
        near = 4.0 if QUARTER[0] + 20 <= abs(turn) <= QUARTER[1] else 2.0    # a basin's edge comes close to its arc
        for e, f in lines_at(c, near * ppi):
            for end in ends:
                if math.dist(f, end) <= (near + 0.5) * ppi and (drawn_to is None or math.dist(f, end) < drawn_to[0]) \
                        and is_leaf(e, f):
                    drawn_to = (math.dist(f, end), end)
        if drawn_to is None and QUARTER[0] + 20 <= abs(turn) <= QUARTER[1]:
            # a dashed swing may stop one gap short of its leaf
            short = math.copysign(max(gaps, default=0.0) / r, turn)
            drawn_to = next(((0.0, end) for end, on in ((ends[0], -short), (ends[1], short))
                             if dashed(c, end) or on and dashed(c, _turned(c, end, on))), None)
        if not (QUARTER[0] <= abs(turn) <= QUARTER[1] or drawn_to and JUST_OPEN <= abs(turn) <= OPEN_LESS[1]):
            continue
        if ink < 0.9 and len(gaps) < MANY_GAPS and not drawn_to and pieces[k0][4] not in door_on:
            continue                                        # a few pieces with gaps between them and no leaf
        if ink < 0.9 and 0 < len(gaps) < MANY_GAPS and pieces[k0][4] not in door_on and max(
                abs((pieces[k][2] - math.degrees(math.atan2((p[1] + q[1]) / 2 - cy, (p[0] + q[0]) / 2 - cx))) % 180.0 - 90.0)
                for (k, _e), p, q in zip(chain, pts[::2], pts[1::2])) > OFF_ROUND_DEG:
            continue                                        # a hatch's strokes: a dash of an arc runs the way the arc runs
        out.append({"hinge": c, "r": r, "ends": ends, "sweep": abs(turn), "leaf": drawn_to[1] if drawn_to else None,
                    "layer": pieces[k0][4], "pts": pts})
    for p, q, mid, layer in curves:
        for tip, shut in ((p, q), (q, p)):
            for f, h in lines_at(tip, 2.5 * ppi):
                r = math.dist(f, h)
                # the curve bows away from the hinge, and both its ends are a leaf's length from it
                if not lo <= r <= hi or abs(math.dist(h, shut) - r) > 0.08 * r or math.dist(h, mid) < 0.9 * r:
                    continue
                a, b = math.atan2(shut[1] - h[1], shut[0] - h[0]), math.atan2(f[1] - h[1], f[0] - h[0])
                turn = abs((math.degrees(a - b) + 180) % 360 - 180)
                if not OPEN_LESS[0] <= turn <= OPEN_LESS[1] or not beside(f, h, (0.5 * ppi, 3.2 * ppi)) \
                        or not is_leaf(f, h) or any(math.dist(o["hinge"], h) <= 6 * ppi for o in out):
                    continue
                out.append({"hinge": h, "r": r, "ends": (tip, shut), "sweep": turn, "leaf": tip, "layer": layer,
                            "pts": [p, mid, q]})
    return out


def _swing_of_leaf(s: Dict[str, Any], lf: Dict[str, Any], ppi: float) -> Optional[float]:
    """How far the swing's centre is from the leaf's hinge, when the swing can be this leaf's: the leaf runs from the
    swing's centre to the arc. None when it cannot."""
    lo, got = min(math.dist(s["hinge"], e) for e in s["ends"]), None
    for h, tip in ((lf["a"], lf["b"]), (lf["b"], lf["a"])):
        off = math.dist(h, s["hinge"])
        if off > 7.0 * ppi or abs(math.dist(tip, s["hinge"]) - lo) > 7.0 * ppi:
            continue
        a = [math.degrees(math.atan2(e[1] - s["hinge"][1], e[0] - s["hinge"][0])) for e in s["ends"]]
        t = math.degrees(math.atan2(tip[1] - s["hinge"][1], tip[0] - s["hinge"][0]))
        if sum(abs((t - x + 180) % 360 - 180) for x in a) <= s["sweep"] + 36:
            got = off if got is None else min(got, off)
    return got


#: the swings of one leaf are drawn round centres this near each other (inches): the two corners of its thickness
ONE_HINGE_IN = 2.5


def _explained_swings(swings_: Sequence[Dict[str, Any]], found: Sequence[Dict[str, Any]], ppi: float) -> set:
    """The places in `swings_` of the swings some leaf of `found` is drawn for. ONE LEAF, ONE HINGE: of two swings near
    one leaf the one round its own hinge is its swing, and the other is the door's hung on the far side of the post."""
    cell, grid = 2 * SWING_IN[1] * ppi, defaultdict(list)
    for k, s in enumerate(swings_):
        grid[(int(s["hinge"][0] // cell), int(s["hinge"][1] // cell))].append(k)
    out: set = set()
    for o in found:
        for lf in o["leaves"]:
            cx, cy = int(lf["a"][0] // cell), int(lf["a"][1] // cell)
            mine = [(d, k) for i in (-1, 0, 1) for j in (-1, 0, 1) for k in grid.get((cx + i, cy + j), ())
                    if (d := _swing_of_leaf(swings_[k], lf, ppi)) is not None]
            if mine:
                near = min(mine)[0] + ONE_HINGE_IN * ppi
                out |= {k for d, k in mine if d <= near}
    return out


UNREAD_WHY = "its swing is drawn and its leaf could not be measured"


#: two arcs round one centre this far apart (inches) are the two sides of a ramp, a stair or a round thing's edge; a
#: leaf's own two arcs are closer
RINGS_IN = (3.0, 60.0)


def _is_round_thing(s: Dict[str, Any], arcs: Sequence[Dict[str, Any]], walls: _Walls, degrees_at: Sequence[Point],
                    ppi: float) -> bool:
    """A swing in no wall opening that something else explains: an angle's dimension (its degrees are printed in it), a
    ramp or a curved stair (a second arc round the same centre), the winders of a stair (lines from the centre to the
    arc besides the two that close it). A gate or a leaf with nothing but its own two lines is none of these."""
    h, r = s["hinge"], s["r"]
    if any(math.dist(h, p) <= r + 12 * ppi and _in_the_swing(p, h, r + 12 * ppi, *s["ends"]) for p in degrees_at):
        return True
    for t in arcs:
        if t is not s and math.dist(t["hinge"], h) <= 2.5 * ppi and RINGS_IN[0] * ppi <= abs(t["r"] - r) <= RINGS_IN[1] * ppi \
                and _in_the_swing(t["pts"][len(t["pts"]) // 2], h, r + (RINGS_IN[1] + 1) * ppi, *s["ends"]):
            return True
    spokes = set()
    for a, b, _w, n in walls.near(h, 3.0 * ppi):
        for e, f in ((a, b), (b, a)):
            if math.dist(e, h) <= 3.0 * ppi and abs(math.dist(f, h) - r) <= 4.0 * ppi and _in_the_swing(f, h, r + 5 * ppi, *s["ends"]) \
                    and min(math.dist(f, x) for x in s["ends"]) > 0.25 * r:
                spokes.add(round(math.degrees(math.atan2(f[1] - h[1], f[0] - h[0])) / 4))
    return bool(spokes)


def _is_a_quarter(s: Dict[str, Any], walls: _Walls, ppi: float) -> bool:
    """A quarter-round thing in no wall opening: BOTH its straight edges are drawn and nothing else touches it (a chair,
    a north arrow; a gate and a cabinet's door hang on something), or BOTH lie along walls that run on past it (a sink
    or a shower in a room's corner; a door shuts across an opening)."""
    h, r = s["hinge"], s["r"]
    along = [False, False]
    for k, e in enumerate(s["ends"]):
        ux, uy = (e[0] - h[0]) / r, (e[1] - h[1]) / r
        for a, b, _w, n in walls.near(((h[0] + e[0]) / 2, (h[1] + e[1]) / 2), 2.0 * ppi):
            if n < 1.15 * r or abs((b[0] - a[0]) * uy - (b[1] - a[1]) * ux) > 0.03 * n:
                continue
            p, q = sorted((x[0] - h[0]) * ux + (x[1] - h[1]) * uy for x in (a, b))
            if abs((a[0] - h[0]) * -uy + (a[1] - h[1]) * ux) <= 1.5 * ppi and p <= 2.0 * ppi and q >= r + 3.0 * ppi:
                along[k] = True
    if all(along):
        return True
    edges = [False, False]
    for at in (h, *s["ends"]):
        for a, b, _w, n in walls.near(at, 3.0 * ppi):
            if _seg_dist(at, a, b) > 3.0 * ppi:
                continue
            k = next((k for k, e in enumerate(s["ends"]) for p, q in ((a, b), (b, a))
                      if math.dist(p, h) <= 2.0 * ppi and math.dist(q, e) <= 2.0 * ppi), None)
            if k is not None:
                edges[k] = True
            elif not all(abs(math.dist(p, h) - r) <= 1.0 * ppi for p in (a, b)):
                return False                            # (a piece of the arc aside)
    return all(edges)


def _along_treads(s: Dict[str, Any], walls: _Walls, ppi: float) -> bool:
    """One edge of the swing is the first of a stair's treads: three or more lines beside it, one tread apart each. The
    arc is the way round the landing, and what stands there is no leaf."""
    h, r = s["hinge"], s["r"]
    for e in s["ends"]:
        ux, uy = (e[0] - h[0]) / r, (e[1] - h[1]) / r
        for side in (1, -1):
            drawn: Dict[int, float] = defaultdict(float)
            mid = (h[0] + ux * r / 2 - uy * side * 1.5 * TREAD_IN[1] * ppi, h[1] + uy * r / 2 + ux * side * 1.5 * TREAD_IN[1] * ppi)
            # (an arc drawn by hand ends a little off its first tread: the treads' own direction counts)
            beside = [(a, b, n) for a, b, _w, n in walls.near(mid, r)
                      if abs((b[0] - a[0]) * uy - (b[1] - a[1]) * ux) <= 0.12 * n]
            if len(beside) < 3:
                continue
            a, b, n = max(beside, key=lambda x: x[2])
            turned = math.copysign(1.0, (b[0] - a[0]) * ux + (b[1] - a[1]) * uy) / n
            vx, vy = (b[0] - a[0]) * turned, (b[1] - a[1]) * turned
            for a, b, n in beside:
                p, q = sorted((x[0] - h[0]) * vx + (x[1] - h[1]) * vy for x in (a, b))
                off = side * ((h[1] - a[1]) * -vx + (h[0] - a[0]) * vy) / ppi
                if abs((b[0] - a[0]) * vy - (b[1] - a[1]) * vx) > 0.02 * n:
                    continue
                if -4.0 <= off <= 3.4 * TREAD_IN[1]:
                    drawn[round(2 * off)] += max(0.0, min(q, r) - max(p, 0.0))
            # the offsets a line is drawn at, in half inches (another line may run between two treads)
            rows = {k for k in drawn if drawn[k] + drawn.get(k + 1, 0.0) >= 0.45 * r}
            for k in rows:
                for step in range(int(2 * TREAD_IN[0]), int(2 * TREAD_IN[1]) + 1):
                    if k <= 2 * TREAD_IN[1] and all(rows & {k + i * step - 1, k + i * step, k + i * step + 1} for i in (1, 2)):
                        return True
    return False


def unread_doors(page, found: Sequence[Dict[str, Any]], ppi: float, boxes: Sequence[Any] = ()) -> List[Dict[str, Any]]:
    """The doors a swing is drawn for and no leaf of `found` explains, in the shape of an opening with "unread".
    "in_wall": the swing closes an opening in a wall, or is drawn on the doors' own layer; without that it may be a
    gate, or the door of a cabinet or an appliance, and is said to be only that. "window": what is drawn at it is a
    window that opens."""
    kept = getattr(page, "_door_swings", None)
    if kept is None or kept[0] is not page.drawings or kept[1] != ppi:
        kept = (page.drawings, ppi, swings(page, ppi))
        page._door_swings = kept
    walls = _walls_of(page, ppi)
    weight = getattr(walls, "leaf_weight", 0.0)
    left: List[Dict[str, Any]] = []

    def ways_of(s) -> List[Tuple[Point, Point]]:
        """The wall gaps one leaf wide that the swing closes."""
        return [way for e in s["ends"]
                for lf in ({"a": s["hinge"], "b": e, "len": s["r"], "hinge": s["hinge"], "sweep": None},)
                for way in _doorways(lf, walls, weight) if _fits(lf, way, ppi)]
    rims = [(h, lf["len"]) for o in found for lf in o["leaves"] for h in (lf["a"], lf["b"])]

    def known(s) -> bool:
        """All of its ink is the swing of doors that are read (two swings that meet are followed as one)."""
        near = [(h, r) for h, r in rims if math.dist(h, s["hinge"]) <= s["r"] + r]
        return all(any(abs(math.dist(h, p) - r) <= 2.5 * ppi for h, r in near) for p in s["pts"])
    theirs = _explained_swings(kept[2], found, ppi)
    degrees_at = [((w[1] + w[3]) / 2, (w[2] + w[4]) / 2) for w in boxes if re.search(r"\d ?\u00b0", str(w[0]))]
    names = set(door_layers(page))

    def closed_by(way) -> str:
        """Lines run across the doorway from jamb to jamb: a window's are three or more, two are a window's or the two
        edges of a door's threshold."""
        n = _lines_across(way, walls)
        return "window" if n >= WINDOW_LINES else "either" if n == 2 else ""
    for k, s in enumerate(kept[2]):
        if k in theirs or known(s):
            continue
        ways = ways_of(s)
        s = dict(s, ways=ways, in_wall=bool(ways) or s["layer"] in names,
                 across="window" if plw.is_window(s["layer"]) else
                 closed_by(ways[0]) if ways and s["layer"] not in names else "")
        if s["sweep"] < OPEN_LESS[0] and not s["in_wall"]:
            continue
        if s["leaf"] is None and not ways:              # a car, a basin, a turning space: an arc is no door by itself
            continue
        if not s["in_wall"] and (_is_round_thing(s, kept[2], walls, degrees_at, ppi) or _is_a_quarter(s, walls, ppi)):
            continue
        if s["leaf"] is None and s["layer"] not in names and _along_treads(s, walls, ppi):
            continue
        # A LEAF THAT SWINGS BOTH WAYS: the second swing hangs on a read door's hinge, is as long as its leaf and shuts in the
        # same doorway. No second door hangs there
        if any(o["n"] == 1 and not o["sliding"] and o.get("kind") is None and (h := lf.get("hinge")) and abs(lf["len"] - s["r"]) <= 1.5 * ppi
               and math.dist(h, s["hinge"]) <= SAME_PLACE_IN * ppi and any(
                   min(math.dist(e, q) for e in s["ends"]) <= SAME_PLACE_IN * ppi and math.dist(p, s["hinge"]) <= SAME_PLACE_IN * ppi
                   for p, q in o["doorways"]) for o in found for lf in o["leaves"]):
            continue
        # (the two swings of one leaf meet at its closed place, or shut in one doorway)
        twin = next((t for t in left if math.dist(t["hinge"], s["hinge"]) <= (SAME_PLACE_IN if s["ways"] else 2.5) * ppi and abs(t["r"] - s["r"]) <= 4 * ppi
                     and (min(math.dist(p, q) for p in t["ends"] for q in s["ends"]) <= 3 * ppi
                          or abs(t["r"] - s["r"]) <= 1.5 * ppi and any(_same_doorway(v, w, ppi) for v in t["ways"] for w in s["ways"]))), None)
        if twin is not None:                            # drawn twice, or a leaf that swings both ways
            twin["leaf"] = twin["leaf"] or s["leaf"]
            twin["in_wall"] = twin["in_wall"] or s["in_wall"]
            continue
        left.append(dict(s))
    out, used = [], set()

    def leaf_of(s) -> Dict[str, Any]:
        tip = s["leaf"] or s["ends"][0]
        return {"a": s["hinge"], "b": tip, "len": math.dist(s["hinge"], tip), "hinge": s["hinge"], "sweep": None}

    for i, a in enumerate(left):
        if i in used:
            continue
        mate = None
        for j in range(i + 1, len(left)):
            b = left[j]
            if j in used or min(a["r"], b["r"]) < 0.4 * max(a["r"], b["r"]) \
                    or abs(math.dist(a["hinge"], b["hinge"]) - a["r"] - b["r"]) > 6 * ppi:
                continue
            u = b["hinge"][0] - a["hinge"][0], b["hinge"][1] - a["hinge"][1]
            mid = (a["hinge"][0] + u[0] * a["r"] / (a["r"] + b["r"]), a["hinge"][1] + u[1] * a["r"] / (a["r"] + b["r"]))
            if a["ways"] and b["ways"] and not any(_same_doorway(v, w, ppi) for v in a["ways"] for w in b["ways"]):
                continue                                # each closes a doorway of its own
            # both leaves close toward the middle of one doorway, and no wall stands between the hinges
            if all(min(math.dist(e, mid) for e in s["ends"]) <= 7 * ppi for s in (a, b)) \
                    and not _wall_ends_between(a["hinge"], b["hinge"], walls, weight):
                mate = j
                break
        g = [leaf_of(a)] + ([leaf_of(left[mate])] if mate is not None else [])
        used |= {i} | ({mate} if mate is not None else set())
        o = _opening(g, ppi)
        both = [a] + ([left[mate]] if mate is not None else [])
        if mate is not None and not all(s["in_wall"] for s in both):    # the two of them close one opening in a wall
            whole = a["r"] + left[mate]["r"]
            lf = {"a": a["hinge"], "b": (a["hinge"][0] - (left[mate]["hinge"][1] - a["hinge"][1]) * a["r"] / whole,
                                         a["hinge"][1] + (left[mate]["hinge"][0] - a["hinge"][0]) * a["r"] / whole),
                  "len": a["r"], "hinge": a["hinge"], "sweep": None}
            ways = [way for way in _doorways(lf, walls, weight) if 0.85 * whole <= math.dist(*way) <= whole + 7.0 * ppi]
            both = [dict(s, in_wall=s["in_wall"] or bool(ways),
                         across=s["across"] or (closed_by(ways[0]) if ways and s["layer"] not in names else "")) for s in both]
        o.update(unread=True, why=UNREAD_WHY, gaps=[], on_layer=False, tags=[], doorways=[],
                 window=all(s["across"] == "window" for s in both), either=all(s["across"] for s in both), in_wall=any(s["in_wall"] for s in both),
                 arcs=[(s["hinge"], s["r"], s["ends"]) for s in both])
        xs = [p for s in both for p in (s["hinge"], *s["ends"])]
        o["box"] = (min(p[0] for p in xs), min(p[1] for p in xs), max(p[0] for p in xs), max(p[1] for p in xs))
        out.append(o)
    return out


def panels_elsewhere(page, boxes: Sequence[Any], found: Sequence[Dict[str, Any]], ppi: float) -> List[Dict[str, Any]]:
    """SLIDING PANELS ON ANOTHER LAYER: two panels that pass each other in a wall gap, with a door's width printed
    beside them, on a layer the leaves were not looked for on. Window sashes look alike: these are asked, never
    counted."""
    from lib.plan_openings import is_removal_layer
    layers = set(door_layers(page))
    from lib import plan_door_sizes as pds
    texts = [(t["width"], t["at"]) for t in pds.door_sizes(boxes)[0] if t["sure"] and SWING_IN[0] <= t["width"] <= 96]
    if not texts:
        return []
    cells: Dict[Tuple[int, int], List[Tuple[int, Point]]] = defaultdict(list)
    reach = 60.0 * ppi
    for v, p in texts:
        cells[(int(p[0] // reach), int(p[1] // reach))].append((v, p))

    def by_text(p: Point) -> bool:
        i, j = int(p[0] // reach), int(p[1] // reach)
        return any((i + a, j + b) in cells for a in (-1, 0, 1) for b in (-1, 0, 1))
    segs = []
    for d in page.drawings:
        layer = d.get("layer") or ""
        if not _dark(d.get("colour")) or plw.is_no_swing(layer) or is_removal_layer(layer) \
                or (layer in layers if layers else not plw.is_no_leaf(layer)):
            continue
        segs += [(a, b) for a, b in _segments([d]) if math.dist(a, b) <= LEAF_IN[1] * ppi and by_text(a)]
    panels = find_leaves(segs, ppi)
    walls, out = _walls_of(page, ppi), []
    weight = getattr(walls, "leaf_weight", 0.0)
    used: set = set()

    def framed(a, b) -> bool:
        """A frame's post closes the track at an outer end of the panels: a short line across it."""
        ux, uy = (a["b"][0] - a["a"][0]) / a["len"], (a["b"][1] - a["a"][1]) / a["len"]
        run = [((p[0] - a["a"][0]) * ux + (p[1] - a["a"][1]) * uy, p) for p in (a["a"], a["b"], b["a"], b["b"])]
        ends = [min(run)[1], max(run)[1]]
        return any(1.5 * ppi <= math.dist(p, q) <= 12 * ppi and abs((q[0] - p[0]) * ux + (q[1] - p[1]) * uy) <= 0.3 * ppi
                   and abs((p[0] - e[0]) * ux + (p[1] - e[1]) * uy) <= 5.0 * ppi and _seg_dist(e, p, q) <= 5.5 * ppi
                   and abs((p[0] - e[0]) * ux + (p[1] - e[1]) * uy) >= 1.0 * ppi
                   for e in ends for p, q in segs)
    for i, a in enumerate(panels):
        for j in range(i + 1, len(panels)):
            b = panels[j]
            if i in used or j in used or math.dist(a["a"], b["a"]) > 2 * a["len"] or not _stacked(a, b) \
                    or not _overlap(a, b):
                continue
            o = _opening([a, b], ppi, sliding=True)
            span = _along(b["a"], a["a"], a["b"])[0], _along(b["b"], a["a"], a["b"])[0]
            whole = (max(a["len"], *span) - min(0.0, *span)) / ppi
            here = [v for v, p in texts if _opening_dist(o, p) <= 40.0 * ppi
                    and (abs(v - whole) <= 4 or abs(v - a["len"] / ppi) <= 2)]
            if whole < 30.0 or not here or any(_opening_dist(f, o["centre"]) <= 12 * ppi for f in found):
                continue
            o["gaps"] = gaps_of(o, walls, weight)
            if not o["gaps"] and not framed(a, b):
                continue
            used |= {i, j}
            o.update(on_layer=False, tags=[], doorways=[], elsewhere=True, unread=True, why=SLIDING_WHY)
            out.append(o)
    return out


WITH_NO_SWING = "a width is printed at an opening in the wall, and what is drawn there may be its door"


def printed_openings(page, boxes: Sequence[Any], found: Sequence[Dict[str, Any]], ppi: float,
                     tags: Sequence[Dict[str, Any]] = ()) -> List[Dict[str, Any]]:
    """A DOOR'S WIDTH IS PRINTED AT A WALL OPENING THAT WIDE, and no door is read there. When something hangs in the
    opening it is named, never counted: one line as long as the opening that stands open from its end (a leaf with no
    swing), two lines half as long in a V (a folding door), or a leaf that lies shut in it. An opening with nothing in it
    is not called a door. For sheets with no door layer (on one, whatever is drawn on it is accounted for)."""
    from lib import plan_door_sizes as pds
    if door_layers(page):
        return []
    walls = _walls_of(page, ppi)
    weight = getattr(walls, "leaf_weight", 0.0)
    gone = [p for o in found for p in o.get("prints_at") or []]
    texts = [t for t in pds.sheet_sizes(page, boxes)[0]
             if not t.get("room") and SWING_IN[0] <= t["width"] <= LEAF_IN[1] and t["at"] not in gone
             and not any(abs(u["x"] - t["at"][0]) <= 12 and abs(u["y"] - t["at"][1]) <= 8 for u in tags)]

    def free(tip: Point, *own) -> bool:
        return not any(_seg_dist(tip, a, b) <= 0.8 * ppi for a, b, _w, _n in walls.near(tip, 1.0 * ppi)
                       if not any((a, b) == x or (b, a) == x for x in own))

    def ways_from(h: Point, tip: Point, wide: float, sides: Sequence[Tuple[Point, Point]] = ()) -> List[Tuple[Point, Point]]:
        lf = {"a": h, "b": tip, "len": math.dist(h, tip), "hinge": h, "sweep": None, "sides": [{"a": a, "b": b} for a, b in sides]}
        # (between the two pieces of its frame an opening is as wide as its leaf is long, not as its size says)
        return [w for w in _doorways(lf, walls, weight) if -AGREE_IN * ppi <= math.dist(*w) - wide <= 4.0 * ppi
                or -(2 * FRAME_IN + 0.5) * ppi <= math.dist(*w) - wide and abs(math.dist(*w) - lf["len"]) <= AGREE_IN * ppi]
    def other_side(a: Point, b: Point, n: float) -> List[Tuple[Point, Point]]:
        """The second side of a leaf drawn as two lines and what closes it: the lines a leaf's thickness off this one,
        beside it from end to end, and the short ones between the two."""
        out = []
        for p, q, _w, m in walls.near(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), n / 2 + THICK_IN[1] * ppi):
            (sp, tp), (sq, tq) = _along(p, a, b), _along(q, a, b)
            if (p, q) != (a, b) and abs(m - n) <= 1.5 * ppi and abs(tp - tq) <= 0.4 * ppi \
                    and THICK_IN[0] * ppi <= abs(tp) <= THICK_IN[1] * ppi and abs(min(sp, sq)) <= 1.5 * ppi:
                out.append((p, q))
        ends = [e for s in [(a, b), *out] for e in s] if out else []
        return out + [(p, q) for p, q, _w, m in (walls.near(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), n / 2 + 3 * ppi) if out else ())
                      if m <= (THICK_IN[1] + 0.5) * ppi and all(any(math.dist(e, x) <= 0.4 * ppi for x in ends) for e in (p, q))]
    got: List[Tuple[float, int, Tuple[Point, Point], List[Tuple[Point, Point]]]] = []
    for k, t in enumerate(texts):
        wide, at, near_by = t["width"] * ppi, t["at"], []
        segs = [(a, b, n) for a, b, _w, n in walls.near(at, TEXT_REACH * wide) if n <= wide + 1.5 * ppi]
        for a, b, n in segs:
            if n >= wide - 3.5 * ppi:
                # (a leaf drawn as two lines, closed at its end or not, is those lines)
                own = [(a, b), *other_side(a, b, n)]
                for h, tip in ((a, b), (b, a)):
                    if (ways := ways_from(h, tip, wide, own if len(own) > 1 else ())) and free(tip, *own):
                        near_by.append((ways[0], own))
        # two leaves at the two ends of one doorway, as wide together as it is: a pair, or one of two widths
        for a, b, n in segs:
            if n < wide - 3.5 * ppi:
                continue
            own = [(a, b), *other_side(a, b, n)]
            for h, tip in ((a, b), (b, a)):
                lf = {"a": h, "b": tip, "len": n, "hinge": h, "sweep": None, "sides": [{"a": p, "b": q} for p, q in own]}
                for w in _doorways(lf, walls, weight):
                    rest = math.dist(*w) - n
                    if not SWING_IN[0] / 2 * ppi <= rest <= n + 7.0 * ppi or not free(tip, *own):
                        continue
                    mate = next(((c, d) for c, d, _w, m in walls.near(w[1], 6.0 * ppi) if -7.0 * ppi <= m - rest <= 1.0 * ppi
                                 and min(math.dist(c, w[1]), math.dist(d, w[1])) <= 6.0 * ppi and (c, d) not in own
                                 and max(abs(_along(c, *w)[1]), abs(_along(d, *w)[1])) >= 0.3 * m), None)
                    if mate:
                        near_by.append((w, [*own, mate]))
        half = [(a, b, n) for a, b, n in segs if abs(n - wide / 2) <= 2.0 * ppi]
        for i, (a, b, _n) in enumerate(half):
            for c, d, _m in half[i + 1:]:
                for h, top in ((a, b), (b, a)):
                    foot = d if math.dist(top, c) <= 1.5 * ppi else c if math.dist(top, d) <= 1.5 * ppi else None
                    if foot is None or math.dist(h, foot) < 4.0 * ppi:
                        continue
                    for h0, h1 in ((h, foot), (foot, h)):
                        near_by += [(w, [(a, b), (c, d)]) for w in ways_from(h0, top, wide) if _seg_dist(h1, *w) <= 5.0 * ppi]
        for lf in getattr(walls, "loose", ()):
            if abs(lf["len"] - wide) > WIDTH_TOL_IN * ppi or _seg_dist(at, lf["a"], lf["b"]) > TEXT_REACH * wide:
                continue
            u = ((lf["b"][0] - lf["a"][0]) / lf["len"], (lf["b"][1] - lf["a"][1]) / lf["len"])
            here = walls.jambs(lf["a"], u, -4.0 * ppi, 2.0 * ppi, (-u[0], -u[1]), weight, lf)
            there = walls.jambs(lf["a"], u, lf["len"] - 2.0 * ppi, lf["len"] + 4.0 * ppi, u, weight, lf)
            way = (lf["a"], lf["b"])
            if any(x[1] for x in here) and any(x[1] for x in there) and not _lines_across(way, walls, [lf]):
                near_by.append((way, [way]))
        got += [(_seg_dist(at, *w), k, w, own) for w, own in near_by
                if _seg_dist(at, *w) <= max(wide, 0.5 * math.dist(*w)) and _lines_across(w, walls, [{"a": a, "b": b} for a, b in own]) < WINDOW_LINES]
    out: List[Dict[str, Any]] = []
    done: set = set()
    known = [w for o in found for w in o.get("doorways") or []]
    for _d, k, way, own in sorted(got, key=lambda g: g[:3]):
        mid = ((way[0][0] + way[1][0]) / 2, (way[0][1] + way[1][1]) / 2)
        wide = texts[k]["width"]
        if k in done or any(_same_doorway(way, w, ppi) for w in known) \
                or any(math.dist(mid, o["centre"]) <= 0.75 * wide * ppi and not o.get("doorways") for o in found):
            continue
        done.add(k)
        known.append(way)
        o = _opening([{"a": way[0], "b": way[1], "len": math.dist(*way), "hinge": None}], ppi)
        xs = [*way, *(p for s in own for p in s)]
        o.update(unread=True, by_text=True, why=WITH_NO_SWING, gaps=[round(math.dist(*way) / ppi, 1)], on_layer=False,
                 tags=[], doorways=[way], in_wall=True, prints=(1, wide), drawn_in=wide,
                 box=(min(p[0] for p in xs), min(p[1] for p in xs), max(p[0] for p in xs), max(p[1] for p in xs)))
        out.append(o)
    return out


def _agrees(width: float, o: Dict[str, Any]) -> bool:
    """The printed width and what is drawn say the same. The leaf itself within AGREE_IN; or a leaf drawn short by
    its frame's stops with the wall opening within AGREE_IN (or, with no wall opening measured, short by no more
    than the stops). A leaf is never drawn much longer than its door."""
    short = width - o["drawn_in"]
    if abs(short) <= AGREE_IN:
        return True
    if not -AGREE_IN <= short <= WIDTH_TOL_IN:
        return False
    return any(abs(width - g) <= AGREE_IN for g in o["gaps"]) if o["gaps"] else short <= FRAME_IN + 0.5


def _drawn_so(width: float, o: Dict[str, Any]) -> bool:
    """The leaf or its wall opening is drawn this wide, near enough to tell one stock width from the next."""
    return abs(width - o["drawn_in"]) <= DRAWN_SO_IN or _agrees(width, o) and any(abs(width - g) <= DRAWN_SO_IN for g in o["gaps"])


#: a size that could be a room's is a door's only when the door is drawn this near it (inches)
DRAWN_SO_IN = 0.8
#: a length in feet and inches this near a leaf (in leaf lengths) is written at it
SMEARED_AT = 0.7
#: a text about as near to one door as to another (times the nearer distance) may be either's
EITHERS = 1.35
MAY_BE_ANOTHERS = "the width printed near this door may be the one of another door beside it"
TEXT_NOT_READ = "a length is printed at this door and could not be read as its width"
MEASURES_MORE = "the dimension at this door does not end at its clear opening, so it is not the door's width"


def _widths_drawn(o: Dict[str, Any]) -> List[float]:
    """The widths a text at an opening that is no plain door may say: one of its leaves, all of them, or its doorway."""
    ppi = o["leaves"][0]["len"] / o["drawn_in"] if len(o["leaves"]) == 1 else sum(lf["len"] for lf in o["leaves"]) \
        / len(o["leaves"]) / o["drawn_in"]
    each = [lf["len"] / ppi for lf in o["leaves"]]
    return [*each, sum(each), *(math.dist(*w) / ppi for w in o.get("doorways") or [])]


#: a dimension measures the clear opening when it is this near the drawn leaves (inches each), and its ends this near their ends
CLEAR_IN, AT_JAMB_IN = 1.0, 2.5


def _ways_of(o: Dict[str, Any]) -> List[Point]:
    """The directions the door's own doorway may run: from hinge to hinge, as its leaf shuts, or as its doorways do."""
    spans = [o["hinges"]] if o.get("hinges") else []
    spans += [w for lf in o["leaves"] if (w := _closed_line(lf))] + list(o.get("doorways") or [])
    out = [((b[0] - a[0]) / d, (b[1] - a[1]) / d) for a, b in spans if (d := math.dist(a, b)) > 0]
    # (a leaf with no swing stands square to its wall, or aslant at one of the common angles)
    for lf in o["leaves"] if not out else ():
        ux, uy = (lf["b"][0] - lf["a"][0]) / lf["len"], (lf["b"][1] - lf["a"][1]) / lf["len"]
        out += [(ux * math.cos(a) - uy * math.sin(a), ux * math.sin(a) + uy * math.cos(a)) for a in map(math.radians, (90, 45, 135, 30, 150, 60, 120, 0))]
    return out


def _measures_more(page, o: Dict[str, Any], t: Dict[str, Any], ppi: float) -> bool:
    """THE TEXT IS A DIMENSION, AND ITS ENDS DO NOT STAND AT THE DOOR'S CLEAR OPENING: they stand at the outside of its frame, at the
    rough opening, at the ends of its wall. What it measures is then no door's size, however near it comes to one."""
    from lib import plan_door_sizes as pds
    # ((2)18" is said of two leaves: a door's own label, and no dimension)
    drawn = pds.dimension_ends(page, t, ppi, _ways_of(o)) if t.get("box") and t.get("n") is None else []
    if not drawn:
        return False
    one = o["n"] == 2 and abs(t["width"] - o["drawn_in"]) <= CLEAR_IN          # (over one leaf of a pair)
    # (the clear opening: the leaves as drawn, or the narrowest gap they stand in, the frame being in the wider ones)
    clear = [o["drawn_in"], *([min(o["gaps"])] if o.get("gaps") else [])]
    if not one and all(abs(t["width"] - o["n"] * w) > CLEAR_IN * o["n"] for w in clear):
        return True
    at = o.get("hinges") or [lf["hinge"] for lf in o["leaves"] if lf.get("hinge")]

    def off(p: Point, ends) -> float:                       # along the line, from the nearer of its ends
        d = math.dist(*ends)
        u = ((ends[1][0] - ends[0][0]) / d, (ends[1][1] - ends[0][1]) / d)
        return min(abs((p[0] - e[0]) * u[0] + (p[1] - e[1]) * u[1]) for e in ends)
    return bool(at) and all((min if one else max)(off(h, ends) for h in at) > AT_JAMB_IN * ppi for ends in drawn)


def _widths(found: Sequence[Dict[str, Any]], boxes: Sequence[Any], ppi: float,
            tags: Sequence[Dict[str, Any]] = (), page=None) -> None:
    """One printed width to one opening, nearest first (a pair may also carry one width over each leaf, or the width of
    both leaves together); then checked against the drawn leaf and the wall opening. A width inside a door TAG (`tags`)
    names its own door only: it is not also the printed width of a door beside it. A door whose leaf could not be read
    ("unread") competes for the text at it as any other and keeps it from its neighbour; its width is not settled by
    it. A text that is a width in one place and a dimension in the next (3'-0") counts only at a door drawn so wide,
    never where a dimension's line and its ends are drawn along it, and never where such ends stand off the clear opening."""
    from lib import plan_door_sizes as pds
    sizes, blurred = pds.sheet_sizes(page, boxes) if page is not None else pds.door_sizes(boxes)

    def in_a_tag(p: Point) -> bool:
        return any(abs(t["x"] - p[0]) <= 12 and abs(t["y"] - p[1]) <= 8 for t in tags)
    texts = [t for t in sizes if not in_a_tag(t["at"])]
    cell = 2 * LEAF_IN[1] * ppi
    grid: Dict[Tuple[int, int], List[int]] = defaultdict(list)
    for k, t in enumerate(texts):
        grid[(int(t["at"][0] // cell), int(t["at"][1] // cell))].append(k)

    def off(o, p: Point) -> float:
        return min(_seg_dist(p, lf["a"], lf["b"]) for lf in o["leaves"])
    near = []

    def at_pair(o, t) -> float:
        """A text that says TWO leaves stands at the middle of the pair's opening, as far from each leaf as it can be."""
        return min(off(o, t["at"]), _seg_dist(t["at"], *o["hinges"]) if t["n"] == 2 == o["n"] and o.get("hinges") else math.inf)
    more: set = set()                               # the doors at a dimension that measures more than their clear opening
    for i, o in enumerate(found):
        c, here = (int(o["centre"][0] // cell), int(o["centre"][1] // cell)), []
        for k in sorted(k for a in (-1, 0, 1) for b in (-1, 0, 1) for k in grid.get((c[0] + a, c[1] + b), ())):
            if (d := at_pair(o, texts[k])) <= TEXT_REACH * o["leaves"][0]["len"]:
                here.append((d, k))
        for d, k in here:
            t = texts[k]
            says = [(t["n"] or 1, t["width"], (k,))]
            # 5'-10" alone is no two 35" leaves, and 4'-3" no two 25 1/2" ones
            made = (lambda w: t["sure"] or w % 2 == 0 or w in pds.ODD_WIDTHS)
            if o["n"] == 2 and t["n"] is None:
                other = sorted((d2, k2) for d2, k2 in here if k2 != k and texts[k2]["n"] is None
                               and texts[k2]["width"] == t["width"])
                if other:
                    says.append((2, t["width"], (k, other[0][1])))
                says.append((2, t["width"] / 2, (k,)))
            if o.get("kind") and t["n"] is None and any(
                    abs(t["width"] - w) <= WIDTH_TOL_IN for w in _widths_drawn(o)):
                near.append((0, d, i, (k,), 1, t["width"]))         # (it says no more than whose text it is)
                continue
            agree = [x for x in says if x[0] == o["n"] and made(x[1]) and (_drawn_so(x[1], o) if t.get("room") else _agrees(x[1], o))]
            if agree and page is not None and not o.get("unread") and _measures_more(page, o, t, ppi):
                more.add(i)
                continue
            if agree:                       # (a size a room's could be comes after every plain width)
                near.append((0.5 if t.get("room") else 0, d, i, agree[0][2], agree[0][0], agree[0][1]))
            elif t["sure"] and says[0][1] <= LEAF_IN[1]:
                near.append((1, d, i, says[0][2], says[0][0], says[0][1]))
    got: Dict[int, Tuple[int, float]] = {}
    texts_at: Dict[int, Tuple[int, ...]] = {}
    taken: set = set()
    for bad, d, i, keys, n, width in sorted(near):
        if i in got or taken.intersection(keys) or (bad == 1 and d > found[i]["leaves"][0]["len"]):
            continue
        got[i] = (n, int(width) if width == int(width) else width)
        found[i]["prints_at"] = [texts[k]["at"] for k in keys]
        texts_at[i] = keys
        taken.update(keys)
    # TWO TEXTS AT TWO DOORS: a text its nearest door can spare, for it has another of its own, is the other door's
    for bad, d, i, keys, n, width in sorted(near):
        if bad == 1 or i in got or found[i].get("kind"):
            continue
        for j in {j for j in got if taken.intersection(keys) and set(texts_at.get(j, ())) & set(keys)}:
            other = next((e for e in sorted(near) if e[2] == j and e[0] < 1 and not taken.intersection(e[3])
                          and (e[4], e[5]) == (n, width) and not found[j].get("kind")), None)
            if other and texts_at[j] == keys:
                texts_at[j], texts_at[i], got[i] = other[3], keys, (n, int(width) if width == int(width) else width)
                found[j]["prints_at"] = [texts[k]["at"] for k in other[3]]
                found[i]["prints_at"] = [texts[k]["at"] for k in keys]
                taken.update(other[3])
                break
    # A TEXT ABOUT AS NEAR TO A PAIR OF TWO WIDTHS, a folding or a pocket door that has no text settles no plain door
    apart = {i for i in got if not found[i].get("kind") for bad, d, j, keys, _n, _w in near
             if found[j].get("kind") and j not in got and set(keys) & {k for k, t in enumerate(texts)
                                                                       if t["at"] in found[i]["prints_at"]}
             and d <= EITHERS * min(e[1] for e in near if e[2] == i and set(e[3]) & set(keys))}
    smeared: set = set()                            # the doors at a length no form reads: the nearest door to each
    for p, _text in blurred:
        close = min(((off(o, p), i) for i, o in enumerate(found)), default=None)
        if close and not in_a_tag(p) and close[0] <= found[close[1]]["leaves"][0]["len"]:
            smeared.add(close[1])
    for k, t in enumerate(texts):                   # feet and inches right at a door that is not drawn so wide
        if k in taken or t["sure"] or t.get("room") or not SWING_IN[0] <= t["width"] <= LEAF_IN[1]:
            continue
        close = min(((off(o, t["at"]), i) for i, o in enumerate(found)), default=None)
        if close and close[0] <= SMEARED_AT * found[close[1]]["leaves"][0]["len"]:
            smeared.add(close[1])
    for i, o in enumerate(found):
        o["prints"] = got.get(i)
        if o.get("unread"):
            continue
        o["width_in"] = o["prints_height"] = None
        o.pop("unprinted", None)
        if o.get("kind"):
            o["why"] = KINDS[o["kind"]][1]
            continue
        if i not in got:
            if i in more:
                o["why"] = MEASURES_MORE
            elif i in smeared:
                o["why"] = TEXT_NOT_READ
            else:
                o["why"], o["unprinted"] = "no width is printed at this door", True
            continue
        n, width = got[i]
        if n != o["n"]:
            o["why"] = (f"the text at this door says {n} leaf(s) and {o['n']} are drawn")
        elif i in apart:
            o["why"] = MAY_BE_ANOTHERS
        elif not _agrees(width, o):
            o["why"] = (f'the text at this door says {width:g}" and the leaf is drawn about '
                        f'{round(o["drawn_in"])}" wide')
        elif not (o["gaps"] or o["on_layer"]):
            o["why"] = (f'{width:g}" is printed at a leaf and no wall opening is found round it: a cabinet or a '
                        f'shower door is drawn the same way')
        else:
            o["width_in"], o["why"] = width, None
            o["prints_height"] = texts[texts_at[i][0]].get("height")


def settle_widths(found: Sequence[Dict[str, Any]], boxes: Sequence[Any], ppi: float,
                  tags: Sequence[Dict[str, Any]] = (), page=None) -> None:
    """Sets "width_in" and "why" of every opening from the texts printed on the sheet (`_widths`)."""
    _widths([o for o in found if (not o["sliding"] or not o.get("elevator"))
             and (not o.get("unread") or o.get("arcs"))], boxes, ppi, tags, page)
    for o in found:
        if o["sliding"] and not o.get("unread"):
            o["width_in"], o["why"] = None, KINDS[o["kind"]][1] if o.get("kind") else SLIDING_WHY
            o.pop("unprinted", None)


#: the thinnest wall between two rooms (inches): two lines nearer than this are a rod's or a shelf's
WALL_LEAST_IN = 2.5


def wall_between(p: Point, o: Dict[str, Any], walls: _Walls, another: bool = False) -> bool:
    """A wall line stands between the place `p` and the door `o`: across the way to the middle of its leaves AND to the
    middle of its doorway (a label on the far side of a door's own wall still sees the door through its doorway). A wall is
    crossed at its two faces, a wall's thickness apart: one line alone is a closet's rod, a floor's edge or a label's box. A
    line that runs across the whole of the door's own doorway, in the thickness of its wall, is its sill. `another`: only a wall
    that the door does not stand in (the next room's), so what stands at the back of its own wall is not parted from it."""
    ppi, weight = walls.ppi, getattr(walls, "leaf_weight", 0.0)
    at = [*(o.get("hinges") or [lf["hinge"] for lf in o["leaves"] if lf.get("hinge")]), *(q for w in o.get("doorways") or [] for q in w)] \
        or [q for lf in o["leaves"] for q in (lf["a"], lf["b"])]

    def side(u, v, w) -> float:
        return (v[0] - u[0]) * (w[1] - u[1]) - (v[1] - u[1]) * (w[0] - u[0])

    own = [w for w in o.get("doorways") or [] if math.dist(*w) > 0]
    # (a pair whose doorway was not found shuts from hinge to hinge: a line that ends where it does)
    shut = [o["hinges"]] if o.get("hinges") and math.dist(*o["hinges"]) > 0 else []

    def its_sill(a: Point, b: Point) -> bool:
        for w0, w1 in shut:
            wide = math.dist(w0, w1)
            (sa, ta), (sb, tb) = _along(a, w0, w1), _along(b, w0, w1)
            if abs(ta - tb) <= 0.05 * math.dist(a, b) and max(abs(ta), abs(tb)) <= WALL_THICK_IN * ppi \
                    and abs(min(sa, sb)) <= 4.0 * ppi and abs(max(sa, sb) - wide) <= 4.0 * ppi:
                return True
        # (and a single door from its hinge: a line as long as the leaf that the wall goes on from at both ends)
        for lf in o["leaves"] if o["n"] == 1 and not own and not o["sliding"] else ():
            n, h = math.dist(a, b), lf.get("hinge")
            if h and abs(n - lf["len"]) <= 4.0 * ppi:
                (s, t), (_sl, tl) = _along(h, a, b), _along(lf["b"] if h == lf["a"] else lf["a"], a, b)
                u = ((b[0] - a[0]) / n, (b[1] - a[1]) / n)
                if min(abs(s), abs(s - n)) <= 4.0 * ppi and abs(t) <= WALL_THICK_IN * ppi and abs(tl - t) >= 0.4 * lf["len"] \
                        and walls._face(a, (-u[0], -u[1]), weight) and walls._face(b, u, weight):
                    return True
        for w0, w1 in own:
            wide = math.dist(w0, w1)
            (sa, ta), (sb, tb) = _along(a, w0, w1), _along(b, w0, w1)
            if abs(ta - tb) <= 0.05 * math.dist(a, b) and max(abs(ta), abs(tb)) <= WALL_THICK_IN * ppi \
                    and min(sa, sb) <= 0.1 * wide and max(sa, sb) >= 0.9 * wide:
                return True
        return False

    def crossed(q: Point) -> bool:
        d = math.dist(p, q)
        if d < 1:
            return False
        faces: List[Tuple[Point, Point]] = []
        for a, b, w, n in walls.near(((p[0] + q[0]) / 2, (p[1] + q[1]) / 2), d / 2 + 1):
            if w < weight or n < 18.0 * ppi:
                continue
            if any(_seg_dist(a, lf["a"], lf["b"]) < 3 * ppi and _seg_dist(b, lf["a"], lf["b"]) < 3 * ppi
                   for lf in o["leaves"]):
                continue                                # the leaf's own side
            if another and any(abs(_along(h, a, b)[1]) <= WALL_THICK_IN * ppi for h in at):
                continue
            if side(p, q, a) * side(p, q, b) < 0 and side(a, b, p) * side(a, b, q) < 0 and not walls.is_dimension(a, b) and not its_sill(a, b):
                for c, e in faces:
                    (_s, tc), (_r, te) = _along(c, a, b), _along(e, a, b)
                    if abs(tc - te) <= 0.05 * math.dist(c, e) and WALL_LEAST_IN * ppi <= abs(tc) <= WALL_THICK_IN * ppi:
                        return True
                faces.append((a, b))
        return False
    mids = [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in o.get("doorways") or []
            if abs(math.dist(a, b) - o["n"] * o["drawn_in"] * ppi) <= 8 * ppi]
    return crossed(o["centre"]) and all(crossed(m) for m in mids)


def _reach(o: Dict[str, Any], p: Point, ppi: float) -> float:
    """How far `p` is from the opening: its leaves, or its closed place in the wall."""
    more = [_seg_dist(p, h, e) for h, _r, ends in o.get("arcs") or [] for e in ends]
    more += [_seg_dist(p, *way) for way in o.get("doorways") or []          # (a doorway of its own width, not two doors')
             if abs(math.dist(*way) / ppi - o["n"] * o["drawn_in"]) <= WIDTH_TOL_IN + 2 * FRAME_IN]
    return min([_opening_dist(o, p)] + more)


def tag_width(t: Dict[str, Any]) -> Optional[int]:
    """The width a door tag holds, None for a mark."""
    m = _WIDTH.match(str(t["text"]).strip())
    return int(m.group(2)) if m else None


#: a door whose leaves together differ this much (inches) from a width is not a door of that width
OTHER_SIZE_IN = 6.0


def drawn_as(o: Dict[str, Any], width: float) -> bool:
    """The opening is drawn as wide as this: its leaf, its leaves together, or its wall gap."""
    if o.get("unread") and not o.get("arcs") or o.get("kind") or o["sliding"]:
        return True                                     # nothing measured to hold against the width
    return any(abs(v - width) <= WIDTH_TOL_IN for v in (o["drawn_in"], o["n"] * o["drawn_in"])) \
        or any(abs(v - width) <= AGREE_IN for g in o["gaps"] for v in (g, o["n"] * g))


def other_size(o: Dict[str, Any], width: float, ppi: float) -> bool:
    """The door is a folding one, a pocket one or a pair of two widths, and neither its leaves together nor one of them is this wide."""
    if o.get("unread") or o.get("kind") not in ("folding", "uneven", "pocket"):
        return False
    wide = [lf["len"] / ppi for lf in o["leaves"]]
    return not any(abs(v - width) <= OTHER_SIZE_IN / 2 for v in wide) and abs(sum(wide) - width) > OTHER_SIZE_IN


def _both_say(o: Dict[str, Any], t: Dict[str, Any]) -> bool:
    """`t` can be the second half of what the door's one tag begins: a mark and the size of one door."""
    if len(o["tags"]) != 1 or o.get("size_tag"):
        return False
    a, b = tag_width(o["tags"][0]), tag_width(t)
    return (a is None) != (b is None) and drawn_as(o, b if a is None else a)


def _add_size(o: Dict[str, Any], t: Dict[str, Any]) -> None:
    """A MARK AND A WIDTH AT ONE DOOR ARE ONE DOOR, counted by its mark; the width is its size."""
    if tag_width(t) is None:
        o["tags"], t = [t], o["tags"][0]
    o["size_tag"] = t


def claim(found: Sequence[Dict[str, Any]], tags: Sequence[Dict[str, Any]], ppi: float,
          walls: Optional[_Walls] = None, led_: Sequence[Tuple[int, int]] = ()) -> List[Dict[str, Any]]:
    """Give every door tag ({"text", "x", "y"}) its opening, one tag to one opening, nearest first; a PAIR may take a
    second tag of the same text (a mark written over each leaf of one double door), and a door with a mark may take a
    width beside it ("size_tag"). Sets each opening's "tags" and returns the tags no drawn opening is in reach of. A
    MARK never takes a door that prints its own agreeing width when a wall stands between them: that door is counted by
    its width. A tag that holds a width and stands further off (at the end of a leader) is the tag of the door drawn
    that width. A tag left over beside a door whose own tag has another door in reach moves that tag on: two doors
    that face each other across a corridor each have one. `led_`: the tags a leader ties to a door (`led`): they are its
    tags whatever stands nearer, and stay there."""
    done: set = set()
    for o in found:
        o["tags"] = []
        o.pop("size_tag", None)
    for j, i in led_:
        found[i]["tags"] = [tags[j]]
        tags[j]["led"] = True
        done.add(j)
    width = tag_width

    def refused(o, t) -> bool:
        if o["width_in"] is not None and width(t) is not None \
                and all(abs(v - width(t)) > AGREE_IN for v in (o["width_in"], o["n"] * o["width_in"])):
            return True                                     # it prints a width of its own, and another
        behind = walls is not None and o["width_in"] is not None and width(t) is None \
            and wall_between((t["x"], t["y"]), o, walls)
        if behind:
            t["behind_wall"] = True                     # the door in its reach is another room's
        return behind
    near = [(d, j, i) for i, o in enumerate(found) for j, t in enumerate(tags)
            if (d := _reach(o, (t["x"], t["y"]), ppi)) <= TAG_REACH_IN * ppi]
    others: Dict[int, List[Tuple[float, int]]] = defaultdict(list)
    for d, j, i in sorted(near):
        others[j].append((d, i))

    def walled(i: int, t) -> bool:
        return walls is not None and wall_between((t["x"], t["y"]), found[i], walls)

    def elsewhere(o, t) -> bool:
        """The tag already at `o` stands well apart from `t` and has another door as near, with no tag and no width:
        the two tags are two doors'."""
        u = o["tags"][0]
        if u.get("led"):
            return False
        if math.dist((u["x"], u["y"]), (t["x"], t["y"])) <= ONE_LABEL_IN * ppi:
            return False
        mine = next((d for d, i in others[at[id(u)]] if found[i] is o), 0.0)
        return any(d <= 1.5 * mine and not found[i]["tags"] and found[i]["width_in"] is None and not walled(i, u)
                   and (width(u) is None or drawn_as(found[i], width(u))) for d, i in others[at[id(u)]])
    at = {id(t): j for j, t in enumerate(tags)}

    def give(pairs) -> None:
        for d, j, i in sorted(pairs):
            o, t = found[i], tags[j]
            if j not in done and _both_say(o, t) and not walled(i, t) and not elsewhere(o, t) \
                    and not any(d2 < 2 * d and not found[k]["tags"] and (width(t) is None or drawn_as(found[k], width(t)))
                                and found[k]["width_in"] is None for d2, k in others[j] if k != i):
                _add_size(o, t)
                done.add(j)
                continue
            if j in done or (o["tags"] and not (o["n"] == 2 and len(o["tags"]) == 1
                                                and o["tags"][0]["text"] == t["text"])) or refused(o, t):
                continue
            o["tags"].append(t)
            done.add(j)
    give(near)

    def moves_on(j: int, seen: set) -> bool:
        """Tag `j` gets a door in its reach, the tag there moving on to another door in its own."""
        t = tags[j]
        for _d, i in others[j]:
            o = found[i]
            if i in seen or refused(o, t) or walled(i, t) or width(t) is not None and not drawn_as(o, width(t)):
                continue
            seen.add(i)
            if o["tags"] and (len(o["tags"]) > 1 or o.get("size_tag") or o["tags"][0].get("led") or not moves_on(at[id(o["tags"][0])], seen)):
                continue
            o["tags"] = [t]
            done.add(j)
            return True
        return False
    for j, t in enumerate(tags):
        if j not in done and others[j]:
            moves_on(j, set())
    for d, j, i in sorted(near):                            # what is still left at a door that has its other half
        if j not in done and _both_say(found[i], tags[j]) and not walled(i, tags[j]):
            _add_size(found[i], tags[j])
            done.add(j)
    far = [(d, j, i) for j, t in enumerate(tags) if j not in done and (w := width(t)) is not None
           for i, o in enumerate(found) if not o["tags"] and (abs(o["drawn_in"] - w) <= WIDTH_TOL_IN
                                                              or any(abs(g - w) <= AGREE_IN for g in o["gaps"]))
           and (d := _reach(o, (t["x"], t["y"]), ppi)) <= max(TEXT_REACH * o["leaves"][0]["len"], TAG_REACH_IN * ppi)]
    give(far)
    return [t for j, t in enumerate(tags) if j not in done]


def out_of_place(o: Dict[str, Any], ppi: float) -> bool:
    """The door's one tag stands a door's width (36" at least) and a quarter more from its doorway, and past the end of it:
    neither before the doorway nor where the door swings. It may name another door, one that could not be read.
    A tag that a leader ties to the door names that door ("led"), and so does one beside the open leaf itself."""
    if o["n"] != 1 or o["sliding"] or o.get("unread") or len(o["tags"]) != 1 or o["tags"][0].get("led") or o.get("size_tag"):
        return False
    lf, t = o["leaves"][0], o["tags"][0]
    ways = [w for w in o.get("doorways") or [] if _fits(lf, w, ppi)] or [w for w in [_closed_line(lf)] if w]
    if not ways:
        return False
    p, far = (t["x"], t["y"]), 1.25 * max(36.0 * ppi, lf["len"])

    def past(a: Point, b: Point) -> bool:
        n = math.dist(a, b)
        along = ((p[0] - a[0]) * (b[0] - a[0]) + (p[1] - a[1]) * (b[1] - a[1])) / n
        return _seg_dist(p, a, b) > far and not -12.0 * ppi <= along <= n + 12.0 * ppi
    def beside(a: Point) -> bool:                   # (a mark is written beside the open leaf itself as often as at the doorway)
        tip = max((lf["a"], lf["b"]), key=lambda q: math.dist(q, a))
        up = ((p[0] - a[0]) * (tip[0] - a[0]) + (p[1] - a[1]) * (tip[1] - a[1])) / max(math.dist(tip, a), 1e-6)
        return -6.0 * ppi <= up <= lf["len"] + 6.0 * ppi
    return all(past(*w) and not beside(w[0]) for w in ways)

def _doorway(o: Dict[str, Any]) -> Optional[Tuple[Point, Point]]:
    """A single door's own doorway: the gap in the wall it stands in, or else from the hinge to where its swing says that the
    free end stands when it is shut."""
    if o["n"] != 1 or not o.get("leaves"):
        return None
    leaf = o["leaves"][0]
    return o["way"] if "way" in o else (leaf["hinge"], leaf["shut"]) if leaf.get("hinge") and leaf.get("shut") else None


#: a mark and a width are written this close together (inches) when they are two parts of one door's label
ONE_LABEL_IN = 40.0
#: a leader starts this close to its tag's outline (points) and ends this close to its door (inches)
LEADER_PT, LEADER_IN = 7.0, 14.0


def _in_the_swing(p: Point, h: Point, r: float, e: Point, f: Point) -> bool:
    """`p` lies in the quarter a door sweeps: round `h`, no further than `r`, between the ways to `e` and to `f`."""
    def way(q: Point) -> float:
        return math.degrees(math.atan2(q[1] - h[1], q[0] - h[0]))

    def apart(a: float, b: float) -> float:
        return abs((a - b + 180) % 360 - 180)
    return math.dist(p, h) <= r and apart(way(p), way(e)) + apart(way(p), way(f)) <= apart(way(e), way(f)) + 4


def _at_door(o: Dict[str, Any], p: Point, ppi: float) -> float:
    """How far `p` is from the door as a person sees it: 0 inside its swing, else to its leaf or its doorway."""
    for h, r, ends in o.get("arcs") or []:
        if _in_the_swing(p, h, r + 3 * ppi, *ends):
            return 0.0
    got = [_reach(o, p, ppi)]
    for lf in o["leaves"]:
        shut = _closed_line(lf)
        if shut:
            tip = max((lf["a"], lf["b"]), key=lambda e: math.dist(e, shut[0]))
            if _in_the_swing(p, shut[0], lf["len"] + 3 * ppi, tip, shut[1]):
                return 0.0
            got.append(_seg_dist(p, *shut))
    got += [_seg_dist(p, a, b) for a, b in o.get("doorways") or []
            if abs(math.dist(a, b) - o["n"] * o["drawn_in"] * ppi) <= 8 * ppi]
    return min(got)


def _is_one_line(a: Point, b: Point, walls: _Walls, weight: float) -> bool:
    """No line as heavy runs beside it a wall's or a leaf's thickness away: a wall and a leaf have two faces."""
    n, ppi = math.dist(a, b), walls.ppi
    ux, uy = (b[0] - a[0]) / n, (b[1] - a[1]) / n
    for c, d, w, m in walls.near(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), n / 2 + CAP_IN[1] * ppi):
        if w < weight or abs((d[0] - c[0]) * uy - (d[1] - c[1]) * ux) > 0.05 * m:
            continue
        off = abs((c[0] - a[0]) * -uy + (c[1] - a[1]) * ux)
        sc, sd = sorted((q[0] - a[0]) * ux + (q[1] - a[1]) * uy for q in (c, d))
        if 0.5 * ppi <= off <= CAP_IN[1] * ppi and min(sd, n) - max(sc, 0.0) >= 0.5 * n:
            return False
    return True


#: a leader's first line starts this close to its tag's outline (points), and its last ends this close to its door (inches)
STARTS_PT, POINTS_AT_IN = 3.0, 8.0


def learn_weight(page, found: Sequence[Dict[str, Any]], ppi: float) -> None:
    """On a sheet whose leaves are all single lines no leaf's weight was read: a leader is told from a wall by the weight of these."""
    walls = _walls_of(page, ppi)
    its = sorted(w for o in found for lf in o["leaves"] if not getattr(walls, "leaf_weight", 0.0) and (w := _weight_of(lf, walls)) > 0)
    walls.line_weight = 0.95 * its[len(its) // 2] if its else 0.0


def _leader_lines(page, ppi: float):
    """Every line that may be a leader's, and their ends by cell: drawn lighter than a door, or on the tags' own layer,
    or one line alone (a wall and a leaf have two faces). Read once a page."""
    walls = _walls_of(page, ppi)
    weight = getattr(walls, "leaf_weight", 0.0) or getattr(walls, "line_weight", 0.0)
    kept = getattr(page, "_door_leaders", None)
    if kept is None or kept[0] is not page.drawings or kept[1] != (ppi, weight):
        lines: List[Tuple[Point, Point, bool]] = []
        grid: Dict[Tuple[int, int], List[int]] = defaultdict(list)
        for d in page.drawings:
            if not _seen(d.get("colour")) or d.get("filled"):
                continue
            light = (d.get("width") or 0.0) < weight or plw.is_tag(d.get("layer"))
            ways = _segments([d]) + [(_curve(it)[0], _curve(it)[-1]) for it in d.get("items") or [] if it[0] == "c"]
            for a, b in ways:
                if 4 * ppi <= math.dist(a, b) <= 400 * ppi:
                    for e in (a, b):
                        grid[(int(e[0] // 32), int(e[1] // 32))].append(len(lines))
                    lines.append((a, b, light))
        kept = (page.drawings, (ppi, weight), (lines, grid))
        page._door_leaders = kept
    return (*kept[2], walls, weight)


_FEET = re.compile(r"^(\d{1,3})'\s*-?\s*(?:(\d{1,2})(?:\s*(\d)/(\d{1,2}))?\s*\")?$")


def _is_dimension(page, a: Point, b: Point, ppi: float) -> bool:
    """The line is a dimension's: a slanted tick is drawn across it at two places, or the length printed along it is its own.
    (A leader has an arrow at one end, and says no length.)"""
    kept = getattr(page, "_dimension_marks", None)
    if kept is None or kept[0] is not page.drawings:
        ticks: Dict[Tuple[int, int], List[Tuple[Point, Point]]] = defaultdict(list)
        for d in page.drawings:
            for it in d.get("items") or []:
                if it[0] == "l" and 2.0 <= math.dist(it[1], it[2]) <= 14.0:
                    m = ((it[1][0] + it[2][0]) / 2, (it[1][1] + it[2][1]) / 2)
                    ticks[(int(m[0] // 32), int(m[1] // 32))].append((tuple(it[1]), tuple(it[2])))
        from lib import plan_tag_symbols as pts
        said = []
        for w in pts.word_frame(page)[0] or []:
            if m := _FEET.match(str(w[0]).strip()):
                f, i, p, q = (int(x) if x else 0 for x in m.groups())
                said.append((12 * f + i + (p / q if q else 0), ((w[1] + w[3]) / 2, (w[2] + w[4]) / 2)))
        kept = (page.drawings, ticks, said)
        page._dimension_marks = kept
    n = math.dist(a, b)
    ux, uy = (b[0] - a[0]) / n, (b[1] - a[1]) / n
    for v, at in kept[2]:
        s, t = _along(at, a, b)
        if 0.2 * n <= s <= 0.8 * n and abs(t) <= 12.0 and -1.0 <= n / ppi - v <= 16.0:
            return True
    at_: List[float] = []
    for i in range(int((min(a[0], b[0]) - 2) // 32), int((max(a[0], b[0]) + 2) // 32) + 1):
        for j in range(int((min(a[1], b[1]) - 2) // 32), int((max(a[1], b[1]) + 2) // 32) + 1):
            for p, q in kept[1].get((i, j), ()):
                s, t = _along(((p[0] + q[0]) / 2, (p[1] + q[1]) / 2), a, b)
                long = math.dist(p, q)
                if abs(t) <= 0.8 and -2 <= s <= n + 2 and 0.4 <= abs((q[0] - p[0]) * ux + (q[1] - p[1]) * uy) / long <= 0.9:
                    at_.append(s)
    return bool(at_) and max(at_) - min(at_) >= 0.5 * n


def _off_box(t: Dict[str, Any], p: Point) -> float:
    b = t.get("box") or (t["x"] - 14.0, t["y"] - 6.5, t["x"] + 14.0, t["y"] + 6.5)
    return math.hypot(max(b[0] - p[0], 0.0, p[0] - b[2]), max(b[1] - p[1], 0.0, p[1] - b[3]))


def _leaves_tag(page, t: Dict[str, Any], ppi: float) -> List[Tuple[int, Point]]:
    """The lines that start at the tag's outline and run away from it: [(line, its far end)]."""
    lines, grid, walls, weight = _leader_lines(page, ppi)
    b = t.get("box") or (t["x"] - 14.0, t["y"] - 6.5, t["x"] + 14.0, t["y"] + 6.5)
    out = []
    for k in sorted({k for i in range(int((b[0] - 3) // 32), int((b[2] + 3) // 32) + 1)
                     for j in range(int((b[1] - 3) // 32), int((b[3] + 3) // 32) + 1) for k in grid.get((i, j), ())}):
        p, q, light = lines[k]
        for e, f in ((p, q), (q, p)):
            if _off_box(t, e) <= STARTS_PT and _off_box(t, f) >= 4.0 * ppi and math.dist(f, (t["x"], t["y"])) > math.dist(e, (t["x"], t["y"])) \
                    and (light or _is_one_line(p, q, walls, weight)) and not _is_dimension(page, p, q, ppi):
                out.append((k, f))
    return out


def line_ends(page, t: Dict[str, Any], ppi: float, steps: int = 3) -> List[Point]:
    """The far end of every line that starts at the tag's outline, and of every line that goes on from such an end, `steps` lines long."""
    lines, grid, _walls, _weight = _leader_lines(page, ppi)
    at, gone, out = _leaves_tag(page, t, ppi), set(), []
    for _step in range(steps):
        gone |= {k for k, _f in at}
        out += [f for _k, f in at]
        at = [(m, b if math.dist(a, f) <= 1.0 else a) for _k, f in at for m in grid.get((int(f[0] // 32), int(f[1] // 32)), ())
              if m not in gone for a, b in (lines[m][:2],) if min(math.dist(a, f), math.dist(b, f)) <= 1.0]
    return out


def has_leader(page, tags: Sequence[Dict[str, Any]], ppi: float) -> bool:
    return any(_leaves_tag(page, t, ppi) for t in tags)


def led(page, found: Sequence[Dict[str, Any]], tags: Sequence[Dict[str, Any]], ppi: float) -> List[Tuple[int, int]]:
    """A LEADER SAYS WHICH DOOR ITS TAG NAMES, before any distance does: [(place in `tags`, place in `found`)] of the
    tags whose leader, one to three lines end to end, ends at one door and at no other."""
    out: List[Tuple[int, int]] = []
    if not found or not tags:
        return out
    lines, grid, walls, weight = _leader_lines(page, ppi)

    def of_a_door(a: Point, b: Point) -> bool:
        """The line is a door's own: a leaf's, or it lies along one."""
        for o in found:
            ways = [(lf["a"], lf["b"]) for lf in o["leaves"]] + [(h, e) for h, _r, ends in o.get("arcs") or [] for e in ends] \
                + [e for _h, _r, e in o.get("arcs") or []] + list(o.get("doorways") or [])
            if any(_seg_dist(a, *w) <= THICK_IN[1] * ppi and _seg_dist(b, *w) <= THICK_IN[1] * ppi for w in ways):
                return True
            if any(lf.get("hinge") and all(abs(math.dist(p, lf["hinge"]) - lf["len"]) <= 3 * ppi for p in (a, b))
                   for lf in o["leaves"]):
                return True                             # a piece of its swing
        return False
    ends: List[Tuple[float, int, int]] = []
    for j, t in enumerate(tags):
        for k, f in _leaves_tag(page, t, ppi):
            if of_a_door(*lines[k][:2]):
                continue
            gone = {k}
            for _step in range(2):
                on = [(m, b if math.dist(a, f) <= 1.0 else a) for m in grid.get((int(f[0] // 32), int(f[1] // 32)), ())
                      if m not in gone for a, b, light in (lines[m],) if light and min(math.dist(a, f), math.dist(b, f)) <= 1.0
                      and not of_a_door(a, b)]
                if len(on) != 1:
                    break
                gone.add(on[0][0])
                f = on[0][1]
            near = sorted((_at_door(o, f, ppi), i) for i, o in enumerate(found))[:2]
            if near[0][0] <= POINTS_AT_IN * ppi and (len(near) < 2 or near[1][0] > near[0][0] + max(1.0 * ppi, 0.5 * near[0][0])):
                ends.append((near[0][0], j, near[0][1]))
    tied: Dict[int, set] = defaultdict(set)
    for _d, j, i in ends:
        tied[j].add(i)
    had: set = set()
    for _d, j, i in sorted(ends):
        if len(tied[j]) == 1 and i not in had:
            had.add(i)
            tied[j] = set()
            out.append((j, i))
    return out


#: a leader to a wall is no longer than this (inches), and ends this near the wall's face (points)
TO_WALL_IN, ON_WALL_PT = 72.0, 1.5
#: a leader that ends this near a doorway or a leaf (inches) ends on it
ON_IT_IN = 2.0


def _runs_through(e: Point, f: Point, c: Point, found: Sequence[Dict[str, Any]], walls: _Walls, weight: float, ppi: float) -> bool:
    """The line from `e`, which points at `c`, crosses both faces of a wall on its way to `f`, and at no door's leaf or doorway."""
    n = math.dist(e, f)
    if n <= 0 or n > TO_WALL_IN * ppi or abs(_along(c, e, f)[1]) > 2.0:
        return False
    # (a line that ends on a door that stands in the wall is the door's; one that has run out of the wall may end on an open leaf)
    on_door = any(_at_door(o, f, ppi) <= ON_IT_IN * ppi for o in found)
    u = ((f[0] - e[0]) / n, (f[1] - e[1]) / n)
    at = []
    for a, b, w, m in walls.near(((e[0] + f[0]) / 2, (e[1] + f[1]) / 2), n / 2):
        across = ((b[0] - a[0]) * u[1] - (b[1] - a[1]) * u[0])
        if w < weight or m < 18.0 * ppi or abs(across) < 0.87 * m:
            continue
        s = ((a[0] - e[0]) * (b[1] - a[1]) - (a[1] - e[1]) * (b[0] - a[0])) / (u[0] * (b[1] - a[1]) - u[1] * (b[0] - a[0]))
        x = (e[0] + s * u[0], e[1] + s * u[1])
        if -1.0 <= s <= n + ON_WALL_PT and _seg_dist(x, a, b) <= 1.0:
            at.append((s, x))
    return any(WALL_LEAST_IN * ppi <= t - s <= WALL_THICK_IN * ppi and not (on_door and n - t <= 1.5 * ppi) and not any(_at_door(o, x, ppi) <= ON_IT_IN * ppi for o in found)
               for s, x in at for t, _y in at)


def led_to_a_wall(page, found: Sequence[Dict[str, Any]], tags: Sequence[Dict[str, Any]], ppi: float, beside: bool = False) -> List[int]:
    """A LEADER THAT ENDS IN A WALL SAYS THE TAG IS THE WALL'S (its type), not a door's: the places in `tags` of those that stand in
    no doorway and have one line, and one only, that leaves them: it points at the tag's middle, runs from its outline across to a
    wall's face, and ends at no door. `beside` (for tags in an outline that no door's tag has): such a line that ends in the wall right
    beside a door's doorway too, and one of several lines, where it runs in at one face of the wall and out at the other."""
    near = ON_IT_IN if beside else POINTS_AT_IN
    lines, _grid, walls, weight = _leader_lines(page, ppi)
    out = []
    for j, t in enumerate(tags):
        c, off = (t["x"], t["y"]), _leaves_tag(page, t, ppi)
        if not beside and (len(off) != 1 or any(_at_door(o, c, ppi) <= near * ppi for o in found)):
            continue
        if beside and any(_runs_through(e, f, c, found, walls, weight, ppi) for k, f in off
                          for e in (max(lines[k][:2], key=lambda p: math.dist(p, f)),)):
            out.append(j)
            continue
        if len(off) != 1:
            continue
        for k, f in off:
            e = max(lines[k][:2], key=lambda p: math.dist(p, f))
            n = math.dist(e, f)
            u = ((f[0] - e[0]) / n, (f[1] - e[1]) / n)
            if n > TO_WALL_IN * ppi or abs(_along(c, e, f)[1]) > 2.0 or any(_at_door(o, f, ppi) <= near * ppi for o in found):
                continue
            its = [(a, b, w) for a, b, w, m in walls.near(f, WALL_THICK_IN * ppi) if w >= weight and m >= 18.0 * ppi
                   and abs((b[0] - a[0]) * u[0] + (b[1] - a[1]) * u[1]) <= 0.5 * m]
            faces = [(a, b) for a, b, _w in its]
            # (a wall drawn as one stroke as thick as the wall: its face is half the stroke off)
            if any(w >= WALL_LEAST_IN * ppi and abs(_seg_dist(f, a, b) - w / 2) <= ON_WALL_PT for a, b, w in its):
                out.append(j)
                break
            at = [w for w in faces if _seg_dist(f, *w) <= ON_WALL_PT]
            if any(WALL_LEAST_IN * ppi <= abs(_along(f, *w)[1]) <= WALL_THICK_IN * ppi and _seg_dist(f, *w) <= (WALL_THICK_IN + 1) * ppi
                   and abs((w[1][0] - w[0][0]) * (v[1][1] - v[0][1]) - (w[1][1] - w[0][1]) * (v[1][0] - v[0][0])) <= 0.07 * math.dist(*w) * math.dist(*v)
                   for v in at for w in faces):
                out.append(j)
                break
    return out


def on_the_door(o: Dict[str, Any], p: Point, ppi: float) -> bool:
    """`p` stands ON the door: on a leaf, in its swing, or in the square its leaf and its doorway make; for a door that has no swing,
    beside its leaf, no further than a part of its width."""
    if any(_in_the_swing(p, h, r + 3 * ppi, *ends) for h, r, ends in o.get("arcs") or []):
        return True
    for lf in o["leaves"]:
        if _seg_dist(p, lf["a"], lf["b"]) <= (3.0 * ppi if lf.get("hinge") else 0.4 * lf["len"]):
            return True
        shut = _closed_line(lf)
        if shut:
            h = shut[0]
            tip = max((lf["a"], lf["b"]), key=lambda e: math.dist(e, h))
            v, w = ((q[0] - h[0], q[1] - h[1]) for q in (tip, shut[1]))
            x = v[0] * w[1] - v[1] * w[0]
            if abs(x) > 0.1 * math.hypot(*v) * math.hypot(*w):
                s, t = ((p[0] - h[0]) * w[1] - (p[1] - h[1]) * w[0]) / x, (v[0] * (p[1] - h[1]) - v[1] * (p[0] - h[0])) / x
                if -0.05 <= s <= 1.05 and -0.05 <= t <= 1.05:
                    return True
    return False


def follow_leaders(page, found: Sequence[Dict[str, Any]], missed: Sequence[Dict[str, Any]], ppi: float
                   ) -> List[Dict[str, Any]]:
    """The tags of `missed` no leader ties to a door with no tag. A leader is one to three lines end to end, straight
    or curved, from the tag's outline to the door: its leaf, its doorway, or anywhere in its swing."""
    if not missed:
        return []
    walls = _walls_of(page, ppi)
    weight = getattr(walls, "leaf_weight", 0.0)
    # a leader is drawn lighter than a door, or on the tags' own layer, or it is one line alone (a wall has two faces)
    lines: List[Tuple[Point, Point, bool]] = []
    grid: Dict[Tuple[int, int], List[int]] = defaultdict(list)
    for d in page.drawings:
        if not _seen(d.get("colour")):
            continue
        light = (d.get("width") or 0.0) < weight and not d.get("filled") or plw.is_tag(d.get("layer"))
        ways = _segments([d]) + [(_curve(it)[0], _curve(it)[-1]) for it in d.get("items") or [] if it[0] == "c"]
        for a, b in ways:
            if 6 * ppi <= math.dist(a, b) <= 400 * ppi and (light or not d.get("filled")):
                for e in (a, b):
                    grid[(int(e[0] // 32), int(e[1] // 32))].append(len(lines))
                lines.append((a, b, light))
    out = []
    for t in missed:
        at, tied = [((t["x"], t["y"]), 20.0)], None
        gone: set = set()
        for _step in range(3):
            onward = []
            for p, r in at:
                x, y = int(p[0] // 32), int(p[1] // 32)
                for k in sorted({k for i in (-1, 0, 1) for j in (-1, 0, 1) for k in grid.get((x + i, y + j), ())} - gone):
                    a, b, light = lines[k]
                    for e, f in ((a, b), (b, a)):
                        off = max(abs(e[0] - p[0]) - 14.0, 0.0) + max(abs(e[1] - p[1]) - 6.5, 0.0) if r > 5 \
                            else math.dist(e, p)
                        if off <= (LEADER_PT if r > 5 else 1.5) and math.dist(f, p) > r \
                                and (light or _is_one_line(a, b, walls, weight)) and not _is_dimension(page, a, b, ppi):
                            gone.add(k)
                            onward.append((f, 1.0))
            at = onward
            near = sorted((_at_door(o, p, ppi), i) for p, _r in at for i, o in enumerate(found)
                          if not o["tags"] or _both_say(o, t))
            if near and near[0][0] <= LEADER_IN * ppi:
                tied = near[0][1]
                break
            if not at:
                break
        if tied is None:
            out.append(t)
        elif found[tied]["tags"]:
            _add_size(found[tied], t)
        else:
            found[tied]["tags"].append(t)
    return out
