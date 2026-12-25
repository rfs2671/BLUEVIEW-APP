"""Door openings read off the drawing itself: a LEAF (a thin closed rectangle as long as the door is wide) with a
SWING (a quarter circle round one of its ends) or a second leaf facing it (a pair), and the width printed beside it.

A door here is what is drawn, not what is tagged. Which drawn door a tag names is settled one tag to one opening
(`claim`); what is left over is a door with no tag. A width is taken from the text at the opening and checked against
the drawn leaf at the sheet's scale; missing or disagreeing, it is asked, never filled in.

Where the drawing has a layer named for doors only that layer is read, and a leaf alone on it is a door. With no such
layer a leaf needs a swing or a facing leaf, because a thin rectangle alone is also a shelf or a mullion."""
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
#: a tag's symbol is no bigger than this round its middle (points)
TAG_SYMBOL_PT = 18.0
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
    the leaf's length (or the opening's, a little more) running ON from the leaf's free end. The leaf is told where its free
    end stands when the door is shut ("shut"), unless something is drawn round the hinge on both its sides (a piece of the
    swing of the next door, hung back to back with it, is no second side)."""
    best = None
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
            for turn, side in hit.items():
                if len(side) * 10 >= SWING_DEG and (best is None or len(side) > best[0]):
                    shut = base + turn * math.radians(min(90, 10 * (max(side) + 1)))
                    best = (len(side), hinge, None if len(hit[-turn]) * 10 >= SWING_DEG and 2 * len(hit[-turn]) > len(side) else
                            (hinge[0] + leaf["len"] * math.cos(shut), hinge[1] + leaf["len"] * math.sin(shut)))
    leaf["shut"] = best[2] if best else None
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


def _two_doorways(a: Dict[str, Any], b: Dict[str, Any], hinges: Tuple[Point, Point], walls: "_Walls", weight: float) -> bool:
    """Each leaf stands in a doorway of its own, and the two do not shut toward each other, or together they stand in none, or both
    doorways run across the line between the hinges: two single doors that face each other over a corridor, or that are hung on
    the two sides of one short pier; or each doorway ends at a jamb of its own on the way to the other one: a pier stands between
    their free ends. (Told only of two leaves with a swing drawn round each: folding panels and lights beside a door have none.)"""
    if not (a["hinge"] and b["hinge"]):
        return False
    own = [{"leaves": [lf], "sliding": False} for lf in (a, b)]
    if not all([gaps_of(o, walls, weight) for o in own]):
        return False
    if _shut_together(a, b, hinges) is False:
        return True
    if not gaps_of({"leaves": [a, b], "sliding": False, "hinges": hinges}, walls, weight):
        return True
    d = math.dist(*hinges)
    ux, uy = (hinges[1][0] - hinges[0][0]) / d, (hinges[1][1] - hinges[0][1]) / d
    if all(_gap_from(walls, h, u, 0.85 * lf["len"], lf["len"] + 7.0 * walls.ppi, weight) for lf, h, u in ((a, hinges[0], (ux, uy)), (b, hinges[1], (-ux, -uy)))):
        return True                                 # each has a jamb of its own before the other's leaf: a true pair's doorway is open there
    return all(o["way"] and abs((o["way"][1][0] - o["way"][0][0]) * ux + (o["way"][1][1] - o["way"][0][1]) * uy) <= 0.3 * math.dist(*o["way"])
               for o in own)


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


def _on_two_tracks(a: Dict[str, Any], b: Dict[str, Any], ppi: float) -> bool:
    """Two leaves with no swing that pass each other a leaf's thickness apart: panels on two tracks. Doors that swing
    into a corridor from its two sides stand clear of each other, or they would hit; the walls at the two ends of a
    closet cross the line of its panels just as a corridor's do."""
    if a["hinge"] or b["hinge"]:
        return False
    ux, uy = (a["b"][0] - a["a"][0]) / a["len"], (a["b"][1] - a["a"][1]) / a["len"]
    at = sorted((p[0] - a["a"][0]) * ux + (p[1] - a["a"][1]) * uy for p in (b["a"], b["b"]))
    mx, my = (b["a"][0] + b["b"][0]) / 2 - a["a"][0], (b["a"][1] + b["b"][1]) / 2 - a["a"][1]
    return min(at[1], a["len"]) - max(at[0], 0.0) >= 1.0 * ppi and THICK_IN[0] * ppi <= abs(mx * uy - my * ux) <= 2 * THICK_IN[1] * ppi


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
                     why="two sliding panels are drawn here: whether this is a door to count is not said")
            out.append(g)


def _opening(g: List[Dict[str, Any]], ppi: float, *, sliding: bool = False,
             hinges: Optional[Tuple[Point, Point]] = None) -> Dict[str, Any]:
    pts = [p for lf in g for p in (lf["a"], lf["b"])]
    return {"leaves": g, "n": len(g),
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

    def _face(self, end: Point, away: Point, weight: float) -> bool:
        """A line of the wall leaves `end` in the direction `away`."""
        ppi = self.ppi
        for a, b, w, n in self.near(end, 2.0 * ppi):
            if w < weight or n < FACE_IN * ppi or abs((b[0] - a[0]) * away[1] - (b[1] - a[1]) * away[0]) > 0.07 * n:
                continue
            if _seg_dist(end, a, b) <= 1.5 * ppi \
                    and max((p[0] - end[0]) * away[0] + (p[1] - end[1]) * away[1] for p in (a, b)) >= FACE_IN * ppi:
                return True
        return False

    def jambs(self, h: Point, u: Point, lo: float, hi: float, away: Point, weight: float):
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
            if CAP_IN[0] * ppi <= n <= CAP_IN[1] * ppi and (self._face(a, away, weight) or self._face(b, away, weight)):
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
    """The widths, inches per leaf, of the wall gap one opening's leaves stand in; [] when no wall gap is found. A single leaf's
    gap is kept with the opening ("way": from the hinge to the other jamb); None where several are found, or its swing says another."""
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
        lf, ways = leaves[0], []
        for h, tip in ((lf["a"], lf["b"]), (lf["b"], lf["a"])):
            for u in walls.directions(h, weight):
                cos = (u[0] * (tip[0] - h[0]) + u[1] * (tip[1] - h[1])) / lf["len"]
                if not o["sliding"] and not -0.2 <= cos <= 0.966:           # a leaf 15 to about 100 degrees open
                    continue
                hi = 2.2 * length if o["sliding"] else length + 7.0 * ppi
                got = _gap_from(walls, h, u, 0.85 * length, hi, weight)
                found += got
                if got:
                    ways.append((h, (h[0] + u[0] * length, h[1] + u[1] * length)))
        if ways:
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


def openings(page, boxes: Sequence[Any], ppi: float) -> List[Dict[str, Any]]:
    """Every drawn door opening: {"leaves", "n" (1 or 2), "centre", "box", "drawn_in" (one leaf's length, inches),
    "width_in" (one leaf's printed width, None when unsettled), "why" (None when settled)}."""
    layers = set(door_layers(page))
    draws = [d for d in page.drawings if _dark(d.get("colour"))
             and ((d.get("layer") or "") in layers if layers else not _NOT_LEAF_LAYER.search(d.get("layer") or ""))]
    leaves = find_leaves(_segments(draws), ppi)
    if not leaves:                          # a shaft's panels may still be drawn with open ends
        lifts: List[Dict[str, Any]] = []
        _shaft_doors(lifts, draws, boxes, ppi, page.drawings)
        for o in lifts:
            o["tags"] = []
        return lifts
    ink = _Ink(page.drawings)
    for lf in leaves:
        lf["hinge"] = swing_of(lf, ink, ppi)
    walls = _Walls(page.drawings, ppi)
    weights = sorted(_weight_of(lf, walls) for lf in leaves)
    weight = 0.95 * weights[len(weights) // 2]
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
                if hinges and (_face_each_other(a, leaves[j], hinges, walls, weight) or _two_doorways(a, leaves[j], hinges, walls, weight)):
                    hinges = None
                if hinges:
                    pairs.append((math.dist(a["a"], leaves[j]["a"]), i, j, hinges))
    used: set = set()
    groups: List[List[Dict[str, Any]]] = []
    slid: set = set()
    hinged: Dict[int, Tuple[Point, Point]] = {}
    for _d, i, j, hinges in sorted(pairs):
        if i not in used and j not in used:
            used |= {i, j}
            hinged[len(groups)] = hinges
            groups.append([leaves[i], leaves[j]])
    for i, a in enumerate(leaves):
        for j in range(i + 1, len(leaves)):
            if i not in used and j not in used and not (a["hinge"] and leaves[j]["hinge"]) \
                    and _stacked(a, leaves[j]) and (_on_two_tracks(a, leaves[j], ppi) or not _face_each_other(
                        a, leaves[j], max(((p, q) for p in (a["a"], a["b"]) for q in (leaves[j]["a"], leaves[j]["b"])),
                                          key=lambda e: math.dist(*e)), walls, weight)):
                used |= {i, j}
                slid.add(len(groups))
                groups.append([a, leaves[j]])
    # A LEAF ALONE is a door off the door layer when a swing is drawn round it, or it stands open in a wall gap
    groups += [[lf] for i, lf in enumerate(leaves) if i not in used
               and (layers or lf["hinge"] or gaps_of({"leaves": [lf], "sliding": False}, walls, weight))]
    out = [_opening(g, ppi, sliding=k in slid, hinges=hinged.get(k)) for k, g in enumerate(groups)]
    for o in out:
        o["gaps"] = gaps_of(o, walls, weight)
        o["on_layer"] = bool(layers)
    _widths(out, boxes, ppi)
    for o in out:
        if o["sliding"]:
            o["width_in"], o["why"] = None, "two sliding panels are drawn here: whether this is a door to count is not said"
    _shaft_doors(out, draws, boxes, ppi, page.drawings)
    return sorted(out, key=lambda o: (o["centre"][1], o["centre"][0]))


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


def _widths(found: Sequence[Dict[str, Any]], boxes: Sequence[Any], ppi: float) -> None:
    """One printed width to one opening, nearest first (a pair may also carry one width over each leaf); then
    checked against the drawn leaf and the wall opening."""
    texts = []
    for w in boxes:
        m = _WIDTH.match(str(w[0]).strip())
        if m and LEAF_IN[0] <= int(m.group(2)) <= LEAF_IN[1]:           # 4" is a wall's thickness, not a door
            texts.append((int(m.group(1) or 1), int(m.group(2)), ((w[1] + w[3]) / 2, (w[2] + w[4]) / 2)))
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


def out_of_place(o: Dict[str, Any], ppi: float, drawings: Sequence[Dict[str, Any]] = ()) -> bool:
    """The one tag in reach of the door stands a door's width (36" at least) and a quarter more from its doorway, and past
    the end of it: neither before the doorway nor where the door swings. It may name another door, one that could not be read.
    A tag beside the open leaf itself, or tied to it by a leader, names that door."""
    way = _doorway(o) if len(o["tags"]) == 1 else None
    if not way:
        return False
    (x, y), (x1, y1), t = way[0], way[1], o["tags"][0]
    n = math.dist(*way)
    along = ((t["x"] - x) * (x1 - x) + (t["y"] - y) * (y1 - y)) / n
    if _doorway_dist(o, t) <= 1.25 * max(36.0 * ppi, o["leaves"][0]["len"]) or -12.0 * ppi <= along <= n + 12.0 * ppi:
        return False
    lf = o["leaves"][0]
    tip = max((lf["a"], lf["b"]), key=lambda p: math.dist(p, way[0]))
    up = ((t["x"] - x) * (tip[0] - x) + (t["y"] - y) * (tip[1] - y)) / max(math.dist(tip, way[0]), 1e-6)
    return up > lf["len"] + 6.0 * ppi and not _led((t["x"], t["y"]), lf, ppi, drawings)


def _led(p: Point, lf: Dict[str, Any], ppi: float, drawings: Sequence[Dict[str, Any]]) -> bool:
    """A leader, in one piece or with an elbow, runs from a tag's symbol to the leaf: never along it, as a wall beside it does."""
    ux, uy = (lf["b"][0] - lf["a"][0]) / lf["len"], (lf["b"][1] - lf["a"][1]) / lf["len"]
    runs = [(a, b) for c, d in _segments(drawings) for a, b in ((c, d), (d, c)) if math.dist(a, b) > 2.0]
    first = [(a, b) for a, b in runs if math.dist(a, p) <= TAG_SYMBOL_PT < math.dist(b, p)]
    return any(_seg_dist(b, lf["a"], lf["b"]) <= 4.0 * ppi and abs((b[0] - a[0]) * uy - (b[1] - a[1]) * ux) > 0.25 * math.dist(a, b)
               for a, b in first + [(c, d) for c, d in runs if any(math.dist(c, e) <= 0.5 for _a, e in first)])


def _doorway(o: Dict[str, Any]) -> Optional[Tuple[Point, Point]]:
    """A single door's own doorway: the gap in the wall it stands in, or else from the hinge to where its swing says that the
    free end stands when it is shut."""
    leaf = o["leaves"][0]
    return None if o["n"] != 1 else o["way"] if "way" in o else (leaf["hinge"], leaf["shut"]) if leaf.get("hinge") and leaf.get("shut") else None


def _doorway_dist(o: Dict[str, Any], t: Dict[str, Any]) -> float:
    return _seg_dist((t["x"], t["y"]), *_doorway(o))


def _uncross(found: Sequence[Dict[str, Any]], loose: List[Dict[str, Any]]) -> None:
    """Doors across a hall: a leaf that stands open into the hall comes nearer to another door's tag than that door's own leaf,
    which opens away from it. Where two tags or more are each nearer to the other one's DOORWAY, they change doors, all of
    them for a nearer one. A tag left without a door is one of them: its own door was taken."""
    singles = [o for o in found if len(o["tags"]) < 2 and _doorway(o)]
    for a in [o for o in singles if o["tags"]] if loose else ():
        s = a["tags"][0]
        own = min(loose, key=lambda t: _doorway_dist(a, t))
        to = min((o for o in singles if not o["tags"]), key=lambda o: _doorway_dist(o, s), default=None)
        if own["text"] != s["text"] and to and _doorway_dist(a, own) < _doorway_dist(a, s) > _doorway_dist(to, s):
            a["tags"], to["tags"] = [own], [s]
            loose[:] = [t for t in loose if t is not own]
            if not loose:
                break
    held = [(o, o["tags"][0]) for o in singles if o["tags"]]
    while held:                                     # each tag wants the nearest doorway: a ring of them is changed at once
        wants = [min(range(len(held)), key=lambda k: (_doorway_dist(held[k][0], t), k != i)) for i, (_o, t) in enumerate(held)]
        k = 0
        for _ in held:
            k = wants[k]
        ring = [k]
        while wants[ring[-1]] != k:
            ring.append(wants[ring[-1]])
        for i in ring:
            held[wants[i]][0]["tags"] = [held[i][1]]
        held = [h for i, h in enumerate(held) if i not in ring]


def claim(found: Sequence[Dict[str, Any]], tags: Sequence[Dict[str, Any]], ppi: float) -> List[Dict[str, Any]]:
    """Give every door tag ({"text", "x", "y"}) its opening, one tag to one opening, nearest first; a PAIR may take a
    second tag of the same text (a mark written over each leaf of one double door). Sets each opening's "tags" and
    returns the tags no drawn opening is in reach of."""
    for o in found:
        o["tags"] = []
    pairs = sorted((_opening_dist(o, (t["x"], t["y"])), j, i) for i, o in enumerate(found) for j, t in enumerate(tags)
                   if _opening_dist(o, (t["x"], t["y"])) <= TAG_REACH_IN * ppi)
    done: set = set()
    for _d, j, i in pairs:
        o, t = found[i], tags[j]
        if j in done or (o["tags"] and not (o["n"] == 2 and len(o["tags"]) == 1 and o["tags"][0]["text"] == t["text"])):
            continue
        o["tags"].append(t)
        done.add(j)
    loose = [t for j, t in enumerate(tags) if j not in done]
    _uncross(found, loose)
    return loose
