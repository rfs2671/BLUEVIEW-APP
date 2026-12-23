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

import math
import re
from collections import defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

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
#: how far a width's text may stand from its leaf, in leaf lengths
TEXT_REACH = 1.6
#: how far a tag may stand from the opening it names (inches)
TAG_REACH_IN = 60.0
#: how far the word ELEVATOR may stand from the sliding panels it names (inches)
ELEVATOR_REACH_IN = 96.0
_DOOR_LAYER = re.compile(r"(?i)(?:^|[^A-Z])DOORS?(?![A-Z])")
_NOT_LEAF_LAYER = re.compile(r"(?i)IDEN|TAG|TEXT|DEMO|DIM|HATCH|SCHED|NOTE|GLAZ|WINDOW")
_WIDTH = re.compile(r"""^(?:\((\d)\))?\s*(\d{1,2})\s*(?:"|”|″)$""")

Point = Tuple[float, float]


def door_layers(page) -> List[str]:
    return sorted({d.get("layer") or "" for d in page.drawings
                   if _DOOR_LAYER.search(d.get("layer") or "") and not _NOT_LEAF_LAYER.search(d.get("layer") or "")})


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
                            "len": (n + n2) / 2}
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
    the leaf's length (or the opening's, a little more) running ON from the leaf's free end. The leaf also gets
    "sweep": the way its free end moves to close, None when it swings both ways or no swing is drawn."""
    best = None
    leaf["sweep"] = None
    for hinge, tip in ((leaf["a"], leaf["b"]), (leaf["b"], leaf["a"])):
        base = math.atan2(tip[1] - hinge[1], tip[0] - hinge[0])
        for grow in (0.0, 1.0, 2.0, 3.0, 4.0):
            r = leaf["len"] + grow * ppi
            hit = {1: set(), -1: set()}
            for x, y, ux, uy in ink.near(hinge[0], hinge[1], r + 2):
                vx, vy = x - hinge[0], y - hinge[1]
                dist = math.hypot(vx, vy)
                if abs(dist - r) > 1.2 or abs(vx * ux + vy * uy) > 0.3 * dist:
                    continue
                turn = math.degrees((math.atan2(vy, vx) - base + math.pi) % (2 * math.pi) - math.pi)
                if 3 <= abs(turn) <= 100:
                    hit[1 if turn > 0 else -1].add(int(abs(turn) // 10))
            for way, side in hit.items():
                if len(side) * 10 >= SWING_DEG and (best is None or len(side) > best[0]):
                    both = len(hit[-way]) * 10 >= SWING_DEG
                    ux, uy = math.cos(base), math.sin(base)
                    best = (len(side), hinge, None if both else (-uy * way, ux * way))
    if best:
        leaf["sweep"] = best[2]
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


def _wall_ends_between(ha: Point, hb: Point, walls: "_Walls", weight: float) -> bool:
    """A PAIR'S DOORWAY IS OPEN FROM HINGE TO HINGE. True when a wall end stands between the two hinges in the very
    wall whose ends the doorway's own jambs are, or a long wall crosses there: two doorways, two doors."""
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
    if _wall_ends_between(ha, hb, walls, weight):
        return True
    own = [[w for w in _doorways(lf, walls, weight) if _fits(lf, w, walls.ppi)] for lf in (a, b)]
    if all(own) and not any(_same_doorway(v, w, walls.ppi) for v in own[0] for w in own[1]):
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
    return lo < a["len"] - 1 and hi > 1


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


#: openings of more leaves than one that are no plain pair: (how many leaves a tag over each one may name, what is said)
KINDS = {"folding": (1, "a folding door is drawn here: it is one door, and its width is not settled"),
         "uneven": (2, "two leaves of different widths stand in one doorway: it is one opening, and its width is "
                       "not settled"),
         "two ways": (2, "two leaves that open opposite ways stand in one doorway: it is one opening, and its width "
                         "is not settled"),
         "same": (1, "two leaves are drawn over each other in one doorway: it is one door, and its width is not "
                     "settled"),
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


def sheet_scale(boxes: Sequence[Any]) -> Optional[float]:
    """Points per inch, when every scale note printed on the sheet says the same one."""
    from lib import plan_scale
    got = {round(n.pt_per_in, 4) for n in plan_scale.find_scale_notes(boxes)
           if getattr(n, "pt_per_in", None) and not getattr(n, "nts", False)}
    return got.pop() if len(got) == 1 else None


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


class _Walls:
    """Where walls END, on the drawing's own heavy lines: a cap across the wall with a face running on from it away
    from the doorway, or a wall face running across the doorway line (a door hinged in a corner). A line lighter than
    the door leaf is annotation, not wall."""

    def __init__(self, drawings, ppi: float):
        self.ppi = ppi
        self.cells: Dict[Tuple[int, int], List[int]] = defaultdict(list)
        self.segs: List[Tuple[Point, Point, float, float]] = []          # a, b, stroke weight, length
        for d in drawings:
            if _NOT_LEAF_LAYER.search(d.get("layer") or ""):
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

    def _face(self, end: Point, away: Point, weight: float, leaf: Optional[Dict[str, Any]] = None) -> bool:
        """A line of the wall leaves `end` in the direction `away`. The lines of `leaf` are no wall."""
        ppi = self.ppi
        for a, b, w, n in self.near(end, 2.0 * ppi):
            if w < weight or n < FACE_IN * ppi or abs((b[0] - a[0]) * away[1] - (b[1] - a[1]) * away[0]) > 0.07 * n:
                continue
            if leaf and max(_seg_dist(a, leaf["a"], leaf["b"]), _seg_dist(b, leaf["a"], leaf["b"])) <= 2.2 * ppi:
                continue
            if _seg_dist(end, a, b) <= 1.5 * ppi \
                    and max((p[0] - end[0]) * away[0] + (p[1] - end[1]) * away[1] for p in (a, b)) >= FACE_IN * ppi:
                return True
        return False

    def jambs(self, h: Point, u: Point, lo: float, hi: float, away: Point, weight: float,
              leaf: Optional[Dict[str, Any]] = None):
        """[(how far along `u` from `h`, is it a cap)] of the wall ends between `lo` and `hi` points."""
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
                if not any(u[0] * o[0] + u[1] * o[1] > 0.995 for o in out):
                    out.append(u)
        return out


def _gap_from(walls: _Walls, h: Point, u: Point, lo: float, hi: float, weight: float) -> List[float]:
    """Every clear width (points) from a wall end at the hinge to a wall end along `u`, within [lo, hi]. A frame
    draws two lines at each end, so one doorway has several."""
    ppi = walls.ppi
    near = walls.jambs(h, u, -7.0 * ppi, 4.0 * ppi, (-u[0], -u[1]), weight)
    if not near:
        return []
    far = walls.jambs(h, u, lo - 4.0 * ppi, hi + 4.0 * ppi, u, weight)
    return [s1 - s0 for s0, cap0, a0, b0 in near for s1, cap1, a1, b1 in far if (cap0 or cap1) and lo <= s1 - s0 <= hi
            and not walls.runs_across(h, u, s0, s1, (a0, b0) if cap0 else (a1, b1))]


def gaps_of(o: Dict[str, Any], walls: _Walls, weight: float) -> List[float]:
    """The widths, inches per leaf, of the wall gap one opening's leaves stand in; [] when no wall gap is found."""
    ppi, leaves = walls.ppi, o["leaves"]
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
                found = [g / 2 for g in _gap_from(walls, ha, u, d - 5.0 * ppi, d + 7.0 * ppi, weight)]
    else:
        lf = leaves[0]
        for h, tip in ((lf["a"], lf["b"]), (lf["b"], lf["a"])):
            for u in walls.directions(h, weight):
                cos = (u[0] * (tip[0] - h[0]) + u[1] * (tip[1] - h[1])) / lf["len"]
                if not o["sliding"] and not -0.2 <= cos <= 0.966:           # a leaf 15 to about 100 degrees open
                    continue
                hi = 2.2 * length if o["sliding"] else length + 7.0 * ppi
                found += _gap_from(walls, h, u, 0.85 * length, hi, weight)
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


#: how wide one doorway can be, inches
DOORWAY_IN = (14.0, 130.0)
#: two ends of a doorway found from two leaves are the same place within this (inches)
SAME_PLACE_IN = 5.0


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
            if not -0.2 <= cos <= 0.985:
                continue
            back = (-u[0], -u[1])
            near = walls.jambs(h, u, -7.0 * ppi, 4.0 * ppi, back, weight, lf)
            # a post runs on past the hinge this way: its doorway is the one on the hinge's other side
            if not near or any(cap for _s, cap, _a, _b in walls.jambs(h, u, 4.0 * ppi, 12.0 * ppi, back, weight, lf)):
                continue
            far = walls.jambs(h, u, DOORWAY_IN[0] * ppi, DOORWAY_IN[1] * ppi, u, weight)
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
    if d > 3.0 * ppi or a.get("hinge") == p or b.get("hinge") == q:        # two doors hung on one jamb
        return False
    far_a, far_b = max((a["a"], a["b"]), key=lambda e: math.dist(e, p)), max((b["a"], b["b"]), key=lambda e: math.dist(e, q))
    turn = abs(math.degrees((math.atan2(far_a[1] - p[1], far_a[0] - p[0]) - math.atan2(far_b[1] - q[1], far_b[0] - q[0])
                             + math.pi) % (2 * math.pi) - math.pi))
    return 15 <= turn <= 165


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
            if all(own) and not all(_same_doorway(v, w, ppi) for v in own[0] for w in own[1]):
                continue                                    # each can have a doorway of its own: two doors
            if _folded(a, b, ppi):
                kinds[(i, j)] = "folding"
                continue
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


def _closed_line(lf: Dict[str, Any]) -> Optional[Tuple[Point, Point]]:
    """Where the leaf lies when it is shut, when its swing says so and it stands square to the wall."""
    h, w = lf.get("hinge"), lf.get("sweep")
    return (h, (h[0] + w[0] * lf["len"], h[1] + w[1] * lf["len"])) if h and w else None


def _read_openings(page, boxes: Sequence[Any], ppi: float) -> List[Dict[str, Any]]:
    """The openings drawn with leaves this reader measures, their widths not yet read."""
    layers = set(door_layers(page))
    draws = [d for d in page.drawings if _dark(d.get("colour"))
             and ((d.get("layer") or "") in layers if layers else not _NOT_LEAF_LAYER.search(d.get("layer") or ""))]
    leaves = find_leaves(_segments(draws), ppi)
    if not leaves:                          # a shaft's panels may still be drawn with open ends
        lifts: List[Dict[str, Any]] = []
        _shaft_doors(lifts, draws, boxes, ppi, page.drawings)
        return lifts
    ink = _Ink(page.drawings)
    for lf in leaves:
        lf["hinge"] = swing_of(lf, ink, ppi)
    walls = _walls_of(page, ppi)
    weights = sorted(_weight_of(lf, walls) for lf in leaves)
    weight = 0.95 * weights[len(weights) // 2]
    walls.leaf_weight = weight
    angles = _wall_angles(walls, weight)
    pairs: List[Tuple[float, int, int]] = []
    for i, a in enumerate(leaves):
        for j in range(i + 1, len(leaves)):
            if math.dist(a["a"], leaves[j]["a"]) <= 3 * a["len"]:
                hinges = _facing(a, leaves[j], ppi, angles)
                # with no swing on each to say which end is hinged, the free ends of two doors that open away from each
                # other are also a door's width apart: a wall runs between those, and between no pair's free ends
                if hinges and not (a["hinge"] and leaves[j]["hinge"]) and _parted(a, leaves[j], hinges, walls, weight):
                    hinges = None
                if hinges and (_face_each_other(a, leaves[j], hinges, walls, weight)
                               or _two_doors(a, leaves[j], hinges, walls, weight)):
                    hinges = None
                if hinges:
                    pairs.append((math.dist(a["a"], leaves[j]["a"]), i, j, hinges))
    used: set = set()
    groups: List[Tuple[List[Dict[str, Any]], Dict[str, Any]]] = []
    for _d, i, j, hinges in sorted(pairs):
        if i not in used and j not in used:
            used |= {i, j}
            groups.append(([leaves[i], leaves[j]], {"hinges": hinges}))
    # THE STRIP IN A DOORWAY is a threshold, not a second leaf. Where no wall gap says which of two is the strip (one
    # stands open, one lies where it shuts), they are one door all the same
    spans = [g[1]["hinges"] for g in groups]
    spans += [w for lf in leaves for w in _doorways(lf, walls, weight) if _fits(lf, w, ppi)]
    strips = {i for i, lf in enumerate(leaves) if i not in used and _is_threshold(lf, spans, ppi)}
    for i, a in enumerate(leaves):
        shut = _closed_line(a) if i not in used | strips else None
        if shut:
            strips |= {j for j, b in enumerate(leaves) if j != i and j not in used | strips
                       and math.dist(b["a"], a["hinge"]) <= 2 * b["len"] and _is_threshold(b, [shut], ppi)
                       and not _doorways(b, walls, weight)}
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
        if i not in used and j not in used and i not in strips:
            used |= {i, j}
            groups.append(([leaves[i], leaves[j]], {"sliding": True, "kind": "end to end" if flat else None}))
    used |= strips
    together, rest = _one_opening([lf for i, lf in enumerate(leaves) if i not in used], walls, weight)
    # A LEAF ALONE is a door off the door layer when a swing is drawn round it, or it stands open in a wall gap
    alone = [lf for lf in rest if layers or lf["hinge"]
             or gaps_of({"leaves": [lf], "sliding": False}, walls, weight)]
    groups += [(g, {"kind": k}) for g, k in together] + [([lf], {}) for lf in alone]
    out = [_opening(g, ppi, **how) for g, how in groups]
    for o in out:
        o["gaps"] = gaps_of(o, walls, weight) if o["kind"] is None or o["sliding"] else []
        o["doorways"] = [w for lf in o["leaves"] for w in _doorways(lf, walls, weight)] if not o["sliding"] else []
        o["on_layer"] = bool(layers)
        o["strips"] = [leaves[i] for i in strips]
    _shaft_doors(out, draws, boxes, ppi, page.drawings)
    return sorted(out, key=lambda o: (o["centre"][1], o["centre"][0]))


def openings(page, boxes: Sequence[Any], ppi: float, tags: Sequence[Dict[str, Any]] = ()) -> List[Dict[str, Any]]:
    """Every drawn door opening: {"leaves", "n" (1 or 2), "centre", "box", "drawn_in" (one leaf's length, inches),
    "width_in" (one leaf's printed width, None when unsettled), "why" (None when settled)}. `tags`: the door tags that
    hold a width (each is the width of the door it names only)."""
    kept = getattr(page, "_door_openings", None)
    if kept is None or kept[0] is not page.drawings or kept[1] != ppi:
        kept = (page.drawings, ppi, _read_openings(page, boxes, ppi))
        page._door_openings = kept
    out = [dict(o, leaves=list(o["leaves"]), tags=[]) for o in kept[2]]
    _widths([o for o in out if not o["sliding"] or not o.get("elevator")], boxes, ppi, tags)
    for o in out:
        if o["sliding"]:
            o["width_in"], o["why"] = None, KINDS[o["kind"]][1] if o.get("kind") else SLIDING_WHY
            o.pop("unprinted", None)
    return out


# ── the doors drawn in a way no leaf is measured from: their swing says a door is there ───────────────────────

#: a door's swing: this radius (inches), this much of a circle (degrees)
SWING_IN = (17.0, 62.0)
QUARTER = (55.0, 115.0)
#: a swing of a leaf open less than square, or past it, is one only with its leaf drawn as a line
OPEN_LESS = (28.0, 200.0)
#: the longest piece an arc is drawn in (inches), and the widest gap between two dashes of it
PIECE_IN, DASH_IN = 15.0, 6.5
#: this much of a broken arc is ink, and this many gaps make a line of dashes and dots
INK_SHARE, MANY_GAPS = 0.35, 8
_NO_SWING_LAYER = re.compile(r"(?i)IDEN|TAG|TEXT|DEMO|DIM|HATCH|SCHED|NOTE|PLUMB|FIXT|SANIT|FURN|EQPM|EQUIP|APPL|TITLE")
#: the lines of a stair's treads: this far apart (inches)
TREAD_IN = (8.0, 14.5)
_WINDOW_LAYER = re.compile(r"(?i)GLAZ|WINDOW")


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
    mx, my = sum(p[0] for p in pts) / n, sum(p[1] for p in pts) / n
    u, v = [p[0] - mx for p in pts], [p[1] - my for p in pts]
    suu, svv, suv = sum(a * a for a in u), sum(b * b for b in v), sum(a * b for a, b in zip(u, v))
    r2 = [a * a + b * b for a, b in zip(u, v)]
    su, sv = sum(r * a for r, a in zip(r2, u)) / 2, sum(r * b for r, b in zip(r2, v)) / 2
    den = suu * svv - suv * suv
    if abs(den) < 1e-6 * max(suu * svv, 1e-9):
        return None
    cx, cy = (su * svv - sv * suv) / den, (sv * suu - su * suv) / den
    r = math.sqrt(cx * cx + cy * cy + (suu + svv) / n)
    return cx + mx, cy + my, r, max(abs(math.hypot(a - cx, b - cy) - r) for a, b in zip(u, v))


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
        if not _seen(d.get("colour")) or _NO_SWING_LAYER.search(layer) or is_removal_layer(layer):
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
        if len(chain) < 3 or abs(total) < 0.6 * OPEN_LESS[0]:
            continue
        pts = [p for k, e in chain for p in (pieces[k][e], pieces[k][1 - e])]
        fit = _circle(pts)
        if fit is None or not lo <= fit[2] <= hi or fit[3] > max(0.8, 0.02 * fit[2]):
            continue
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
        if not (QUARTER[0] <= abs(turn) <= QUARTER[1] or drawn_to and OPEN_LESS[0] <= abs(turn) <= OPEN_LESS[1]):
            continue
        if ink < 0.9 and len(gaps) < MANY_GAPS and not drawn_to and pieces[k0][4] not in door_on:
            continue                                        # a few pieces with gaps between them and no leaf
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


def _explained(s: Dict[str, Any], o: Dict[str, Any], ppi: float) -> bool:
    """The swing is that of a leaf of the opening `o`: the leaf runs from the swing's centre to the arc."""
    lo = min(math.dist(s["hinge"], e) for e in s["ends"])
    for lf in o["leaves"]:
        for h, tip in ((lf["a"], lf["b"]), (lf["b"], lf["a"])):
            if math.dist(h, s["hinge"]) > 7.0 * ppi or abs(math.dist(tip, s["hinge"]) - lo) > 7.0 * ppi:
                continue
            a = [math.degrees(math.atan2(e[1] - s["hinge"][1], e[0] - s["hinge"][0])) for e in s["ends"]]
            t = math.degrees(math.atan2(tip[1] - s["hinge"][1], tip[0] - s["hinge"][0]))
            if sum(abs((t - x + 180) % 360 - 180) for x in a) <= s["sweep"] + 36:
                return True
    return False


UNREAD_WHY = "its swing is drawn and its leaf could not be measured"


def unread_doors(page, found: Sequence[Dict[str, Any]], ppi: float) -> List[Dict[str, Any]]:
    """The doors a swing is drawn for and no leaf of `found` explains, in the shape of an opening with "unread"."""
    kept = getattr(page, "_door_swings", None)
    if kept is None or kept[0] is not page.drawings or kept[1] != ppi:
        kept = (page.drawings, ppi, swings(page, ppi))
        page._door_swings = kept
    walls = _walls_of(page, ppi)
    weight = getattr(walls, "leaf_weight", 0.0)
    left: List[Dict[str, Any]] = []

    def in_a_wall(s) -> bool:
        """The swing closes a wall gap one leaf wide."""
        return any(_fits(lf, way, ppi) for e in s["ends"]
                   for lf in ({"a": s["hinge"], "b": e, "len": s["r"], "hinge": s["hinge"], "sweep": None},)
                   for way in _doorways(lf, walls, weight))
    rims = [(h, lf["len"]) for o in found for lf in o["leaves"] for h in (lf["a"], lf["b"])]

    def known(s) -> bool:
        """All of its ink is the swing of doors that are read (two swings that meet are followed as one)."""
        near = [(h, r) for h, r in rims if math.dist(h, s["hinge"]) <= s["r"] + r]
        return all(any(abs(math.dist(h, p) - r) <= 2.5 * ppi for h, r in near) for p in s["pts"])
    for s in kept[2]:
        if any(_explained(s, o, ppi) for o in found) or known(s):
            continue
        if s["leaf"] is None and not in_a_wall(s):      # a car, a basin, a turning space: an arc is no door by itself
            continue
        twin = next((t for t in left if math.dist(t["hinge"], s["hinge"]) <= 2.5 * ppi and abs(t["r"] - s["r"]) <= 4 * ppi
                     and min(math.dist(p, q) for p in t["ends"] for q in s["ends"]) <= 3 * ppi), None)
        if twin is not None:                            # drawn twice, or a leaf that swings both ways
            twin["leaf"] = twin["leaf"] or s["leaf"]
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
            # both leaves close toward the middle of one doorway, and no wall stands between the hinges
            if all(min(math.dist(e, mid) for e in s["ends"]) <= 7 * ppi for s in (a, b)) \
                    and not _wall_ends_between(a["hinge"], b["hinge"], walls, weight):
                mate = j
                break
        g = [leaf_of(a)] + ([leaf_of(left[mate])] if mate is not None else [])
        used |= {i} | ({mate} if mate is not None else set())
        o = _opening(g, ppi)
        both = [a] + ([left[mate]] if mate is not None else [])
        o.update(unread=True, why=UNREAD_WHY, gaps=[], on_layer=False, tags=[], doorways=[],
                 window=all(bool(_WINDOW_LAYER.search(s["layer"])) for s in both),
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
    texts = []
    for w in boxes:
        m = _WIDTH.match(str(w[0]).strip())
        if m and SWING_IN[0] <= int(m.group(2)) <= 96 and not _another_word_follows(w, boxes):
            texts.append((int(m.group(2)), ((w[1] + w[3]) / 2, (w[2] + w[4]) / 2)))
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
        if not _dark(d.get("colour")) or _NO_SWING_LAYER.search(layer) or is_removal_layer(layer) \
                or (layer in layers if layers else not _NOT_LEAF_LAYER.search(layer)):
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


def _agrees(width: int, o: Dict[str, Any]) -> bool:
    """The printed width and what is drawn say the same. The leaf itself within AGREE_IN; or a leaf drawn short by
    its frame's stops with the wall opening within AGREE_IN (or, with no wall opening measured, short by no more
    than the stops). A leaf is never drawn much longer than its door."""
    short = width - o["drawn_in"]
    if abs(short) <= AGREE_IN:
        return True
    if not -AGREE_IN <= short <= WIDTH_TOL_IN:
        return False
    return any(abs(width - g) <= AGREE_IN for g in o["gaps"]) if o["gaps"] else short <= FRAME_IN + 0.5


#: words beside a printed length that keep it a door's width; any other word makes it a clearance or a dimension
_OF_A_DOOR = re.compile(r"(?i)DOORS?|DR\.?|LEAF|LEAVES|WIDE|W|PAIR|PR\.?|X|\u00d7")


def _another_word_follows(w, boxes: Sequence[Any]) -> bool:
    """A printed length that another word carries on (48" MIN. CLEAR SPACE) is no door's width."""
    tall = max(min(w[3] - w[1], w[4] - w[2]), 1.0)
    up = len(w) > 5 and str(w[5]) in ("ttb", "btt")
    for v in boxes:
        if v is w or not re.match(r"[A-Za-z]", str(v[0]).strip()):
            continue
        if up:
            gap = v[2] - w[4] if str(w[5]) == "ttb" else w[2] - v[4]
            on_line = abs((v[1] + v[3]) - (w[1] + w[3])) / 2 <= 0.35 * tall
        else:
            gap, on_line = v[1] - w[3], abs((v[2] + v[4]) - (w[2] + w[4])) / 2 <= 0.35 * tall
        if on_line and -0.2 * tall <= gap <= 0.7 * tall and not _OF_A_DOOR.fullmatch(str(v[0]).strip()):
            return True
    return False


def _widths(found: Sequence[Dict[str, Any]], boxes: Sequence[Any], ppi: float,
            tags: Sequence[Dict[str, Any]] = ()) -> None:
    """One printed width to one opening, nearest first (a pair may also carry one width over each leaf); then
    checked against the drawn leaf and the wall opening. A width inside a door TAG (`tags`) names its own door only:
    it is not also the printed width of a door beside it."""
    texts = []
    for w in boxes:
        m = _WIDTH.match(str(w[0]).strip())
        if m and LEAF_IN[0] <= int(m.group(2)) <= LEAF_IN[1]:           # 4" is a wall's thickness, not a door
            x, y = (w[1] + w[3]) / 2, (w[2] + w[4]) / 2
            if any(abs(t["x"] - x) <= 12 and abs(t["y"] - y) <= 8 for t in tags) or _another_word_follows(w, boxes):
                continue
            texts.append((int(m.group(1) or 1), int(m.group(2)), (x, y)))
    near = []
    for i, o in enumerate(found):
        here = []
        for k, (n, width, p) in enumerate(texts):
            d = min(_seg_dist(p, lf["a"], lf["b"]) for lf in o["leaves"])
            if d <= TEXT_REACH * o["leaves"][0]["len"]:
                here.append((d, k, n, width))
        for d, k, n, width in here:
            keys = (k,)
            if n == 1 and o["n"] == 2:
                other = sorted((d2, k2) for d2, k2, n2, w2 in here if k2 != k and n2 == 1 and w2 == width)
                if other:
                    n, keys = 2, (k, other[0][1])
            agrees = n == o["n"] and _agrees(width, o)
            near.append((0 if agrees else 1, d, i, keys, n, width))
    got: Dict[int, Tuple[int, int]] = {}
    taken: set = set()
    for bad, d, i, keys, n, width in sorted(near):
        if i in got or taken.intersection(keys) or (bad and d > found[i]["leaves"][0]["len"]):
            continue
        got[i] = (n, width)
        taken.update(keys)
    for i, o in enumerate(found):
        if o.get("kind"):
            o["why"] = KINDS[o["kind"]][1]
            continue
        if i not in got:
            o["why"], o["unprinted"] = "no width is printed at this door", True
            continue
        n, width = got[i]
        if n != o["n"]:
            o["why"] = (f"the text at this door says {n} leaf(s) and {o['n']} are drawn")
        elif not _agrees(width, o):
            o["why"] = (f'the text at this door says {width}" and the leaf is drawn about '
                        f'{round(o["drawn_in"])}" wide')
        elif not (o["gaps"] or o["on_layer"]):
            o["why"] = (f'{width}" is printed at a leaf and no wall opening is found round it: a cabinet or a '
                        f'shower door is drawn the same way')
        else:
            o["width_in"] = width


def wall_between(p: Point, o: Dict[str, Any], walls: _Walls) -> bool:
    """A wall line stands between the place `p` and the door `o`: across the way to the middle of its leaves AND to the
    middle of its doorway (a label on the far side of a door's own wall still sees the door through its doorway)."""
    ppi, weight = walls.ppi, getattr(walls, "leaf_weight", 0.0)

    def side(u, v, w) -> float:
        return (v[0] - u[0]) * (w[1] - u[1]) - (v[1] - u[1]) * (w[0] - u[0])

    def crossed(q: Point) -> bool:
        d = math.dist(p, q)
        if d < 1:
            return False
        for a, b, w, n in walls.near(((p[0] + q[0]) / 2, (p[1] + q[1]) / 2), d / 2 + 1):
            if w < weight or n < 18.0 * ppi:
                continue
            if any(_seg_dist(a, lf["a"], lf["b"]) < 3 * ppi and _seg_dist(b, lf["a"], lf["b"]) < 3 * ppi
                   for lf in o["leaves"]):
                continue                                # the leaf's own side
            if side(p, q, a) * side(p, q, b) < 0 and side(a, b, p) * side(a, b, q) < 0:
                return True
        return False
    mids = [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in o.get("doorways") or []
            if abs(math.dist(a, b) - o["n"] * o["drawn_in"] * ppi) <= 8 * ppi]
    return crossed(o["centre"]) and all(crossed(m) for m in mids)


def _reach(o: Dict[str, Any], p: Point) -> float:
    """How far `p` is from the opening: its leaves, or for a door known by its swing also its closed place."""
    more = [_seg_dist(p, h, e) for h, _r, ends in o.get("arcs") or [] for e in ends]
    return min([_opening_dist(o, p)] + more)


def claim(found: Sequence[Dict[str, Any]], tags: Sequence[Dict[str, Any]], ppi: float,
          walls: Optional[_Walls] = None) -> List[Dict[str, Any]]:
    """Give every door tag ({"text", "x", "y"}) its opening, one tag to one opening, nearest first; a PAIR may take a
    second tag of the same text (a mark written over each leaf of one double door). Sets each opening's "tags" and
    returns the tags no drawn opening is in reach of. A MARK never takes a door that prints its own agreeing width when
    a wall stands between them: that door is counted by its width. A tag that holds a width and stands further off (at
    the end of a leader) is the tag of the door drawn that width."""
    for o in found:
        o["tags"] = []

    def width(t) -> Optional[int]:
        m = _WIDTH.match(str(t["text"]).strip())
        return int(m.group(2)) if m else None

    def refused(o, t) -> bool:
        behind = walls is not None and o["width_in"] is not None and width(t) is None \
            and wall_between((t["x"], t["y"]), o, walls)
        if behind:
            t["behind_wall"] = True                     # the door in its reach is another room's
        return behind
    done: set = set()

    def give(pairs) -> None:
        for _d, j, i in sorted(pairs):
            o, t = found[i], tags[j]
            if j in done or (o["tags"] and not (o["n"] == 2 and len(o["tags"]) == 1
                                                and o["tags"][0]["text"] == t["text"])) or refused(o, t):
                continue
            o["tags"].append(t)
            done.add(j)
    give([(d, j, i) for i, o in enumerate(found) for j, t in enumerate(tags)
          if (d := _reach(o, (t["x"], t["y"]))) <= TAG_REACH_IN * ppi])
    far = [(d, j, i) for j, t in enumerate(tags) if j not in done and (w := width(t)) is not None
           for i, o in enumerate(found) if not o["tags"] and (abs(o["drawn_in"] - w) <= WIDTH_TOL_IN
                                                              or any(abs(g - w) <= AGREE_IN for g in o["gaps"]))
           and (d := _reach(o, (t["x"], t["y"]))) <= max(TEXT_REACH * o["leaves"][0]["len"], TAG_REACH_IN * ppi)]
    give(far)
    return [t for j, t in enumerate(tags) if j not in done]


#: a leader starts this close to its tag's outline (points) and ends this close to its door (inches)
LEADER_PT, LEADER_IN = 7.0, 14.0
_TAG_LAYER = re.compile(r"(?i)IDEN|TAG|LEADER")


def follow_leaders(page, found: Sequence[Dict[str, Any]], missed: Sequence[Dict[str, Any]], ppi: float
                   ) -> List[Dict[str, Any]]:
    """The tags of `missed` no leader ties to a door with no tag. A leader is one to three lines end to end, from the
    tag's outline to the door."""
    if not missed:
        return []
    weight = getattr(_walls_of(page, ppi), "leaf_weight", 0.0)
    # a leader is drawn lighter than a door, or on the tags' own layer; a heavier line is a wall
    lines = [(a, b) for d in page.drawings if _seen(d.get("colour"))
             and ((d.get("width") or 0.0) < weight and not d.get("filled") or _TAG_LAYER.search(d.get("layer") or ""))
             for a, b in _segments([d]) if 6 * ppi <= math.dist(a, b) <= 400 * ppi]
    out = []
    for t in missed:
        at, tied = [((t["x"], t["y"]), 20.0)], None
        gone: set = set()
        for _step in range(3):
            onward = []
            for p, r in at:
                for k, (a, b) in enumerate(lines):
                    if k in gone:
                        continue
                    for e, f in ((a, b), (b, a)):
                        off = max(abs(e[0] - p[0]) - 14.0, 0.0) + max(abs(e[1] - p[1]) - 6.5, 0.0) if r > 5 \
                            else math.dist(e, p)
                        if off <= (LEADER_PT if r > 5 else 1.5) and math.dist(f, p) > r:
                            gone.add(k)
                            onward.append((f, 1.0))
            at = onward
            near = sorted((_reach(o, p), i) for p, _r in at for i, o in enumerate(found) if not o["tags"])
            if near and near[0][0] <= LEADER_IN * ppi:
                tied = near[0][1]
                break
            if not at:
                break
        if tied is None:
            out.append(t)
        else:
            found[tied]["tags"].append(t)
    return out
