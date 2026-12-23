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
#: a swing must cover this much of the circle (degrees) to be a swing
SWING_DEG = 40
#: how far a width's text may stand from its leaf, in leaf lengths
TEXT_REACH = 1.6
#: how far a tag may stand from the opening it names (inches)
TAG_REACH_IN = 60.0
_DOOR_LAYER = re.compile(r"(?i)(?:^|[^A-Z])DOORS?(?![A-Z])")
_NOT_LEAF_LAYER = re.compile(r"(?i)IDEN|TAG|TEXT|DEMO|DIM|HATCH|SCHED|NOTE")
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


def find_leaves(segs: Sequence[Tuple[Point, Point]], ppi: float) -> List[Dict[str, Any]]:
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
    grid = defaultdict(list)
    for k, (a, b, n) in enumerate(longs):
        grid[(int((a[0] + b[0]) // 24), int((a[1] + b[1]) // 24))].append(k)
    out: List[Dict[str, Any]] = []
    for k, (a, b, n) in enumerate(longs):
        cx, cy = int((a[0] + b[0]) // 24), int((a[1] + b[1]) // 24)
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
                    if abs((c[0] - a[0]) * ux + (c[1] - a[1]) * uy) > 1.0 or not (capped(a, c) and capped(b, d)):
                        continue
                    leaf = {"a": ((a[0] + c[0]) / 2, (a[1] + c[1]) / 2), "b": ((b[0] + d[0]) / 2, (b[1] + d[1]) / 2),
                            "len": (n + n2) / 2}
                    if not any(math.dist(leaf["a"], o["a"]) < 4 and math.dist(leaf["b"], o["b"]) < 4 for o in out):
                        out.append(leaf)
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
    the leaf's length (or the opening's, a little more) running ON from the leaf's free end."""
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
            for side in hit.values():
                if len(side) * 10 >= SWING_DEG and (best is None or len(side) > best[0]):
                    best = (len(side), hinge)
    return best[1] if best else None


def _facing(a: Dict[str, Any], b: Dict[str, Any], ppi: float) -> bool:
    """Two leaves of one opening: hinged the sum of their lengths apart, each reaching toward the other's hinge,
    both on one side of the opening."""
    if abs(a["len"] - b["len"]) > 2.0:
        return False
    for ha, ta in ((a["a"], a["b"]), (a["b"], a["a"])):
        for hb, tb in ((b["a"], b["b"]), (b["b"], b["a"])):
            span = math.dist(ha, hb)
            # two swung leaves may stand a frame further apart than two bare ones can be trusted to
            if abs(span - (a["len"] + b["len"])) > (5.0 if a.get("hinge") and b.get("hinge") else 3.0) * ppi:
                continue
            ux, uy = (hb[0] - ha[0]) / span, (hb[1] - ha[1]) / span
            along_a = (ta[0] - ha[0]) * ux + (ta[1] - ha[1]) * uy
            along_b = -((tb[0] - hb[0]) * ux + (tb[1] - hb[1]) * uy)
            side_a = -(ta[0] - ha[0]) * uy + (ta[1] - ha[1]) * ux
            side_b = -(tb[0] - hb[0]) * uy + (tb[1] - hb[1]) * ux
            if (along_a >= -1 and along_b >= -1 and abs(along_a - along_b) <= 0.25 * a["len"]
                    and abs(side_a - side_b) <= 0.25 * a["len"]):
                return True
    return False


def _stacked(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    """Two leaves lying side by side along one line: sliding panels."""
    if abs(a["len"] - b["len"]) > 2.0:
        return False
    ux, uy = (a["b"][0] - a["a"][0]) / a["len"], (a["b"][1] - a["a"][1]) / a["len"]
    if abs((b["b"][0] - b["a"][0]) * uy - (b["b"][1] - b["a"][1]) * ux) > 1.0:
        return False
    mx = (b["a"][0] + b["b"][0] - a["a"][0] - a["b"][0]) / 2
    my = (b["a"][1] + b["b"][1] - a["a"][1] - a["b"][1]) / 2
    return abs(mx * uy - my * ux) <= 8.0 and abs(mx * ux + my * uy) <= a["len"]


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


def openings(page, boxes: Sequence[Any], ppi: float) -> List[Dict[str, Any]]:
    """Every drawn door opening: {"leaves", "n" (1 or 2), "centre", "box", "drawn_in" (one leaf's length, inches),
    "width_in" (one leaf's printed width, None when unsettled), "why" (None when settled)}."""
    layers = set(door_layers(page))
    draws = [d for d in page.drawings if _dark(d.get("colour"))
             and ((d.get("layer") or "") in layers if layers else not _NOT_LEAF_LAYER.search(d.get("layer") or ""))]
    leaves = find_leaves(_segments(draws), ppi)
    if not leaves:
        return []
    ink = _Ink(page.drawings)
    for lf in leaves:
        lf["hinge"] = swing_of(lf, ink, ppi)
    pairs: List[Tuple[float, int, int]] = []
    for i, a in enumerate(leaves):
        for j in range(i + 1, len(leaves)):
            if math.dist(a["a"], leaves[j]["a"]) <= 3 * a["len"] and _facing(a, leaves[j], ppi):
                pairs.append((math.dist(a["a"], leaves[j]["a"]), i, j))
    used: set = set()
    groups: List[List[Dict[str, Any]]] = []
    slid: set = set()
    for _d, i, j in sorted(pairs):
        if i not in used and j not in used:
            used |= {i, j}
            groups.append([leaves[i], leaves[j]])
    for i, a in enumerate(leaves):
        for j in range(i + 1, len(leaves)):
            if i not in used and j not in used and not (a["hinge"] and leaves[j]["hinge"]) \
                    and _stacked(a, leaves[j]):
                used |= {i, j}
                slid.add(len(groups))
                groups.append([a, leaves[j]])
    groups += [[lf] for i, lf in enumerate(leaves) if i not in used and (layers or lf["hinge"])]
    out = []
    for k, g in enumerate(groups):
        pts = [p for lf in g for p in (lf["a"], lf["b"])]
        out.append({"leaves": g, "n": len(g),
                    "centre": (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)),
                    "box": (min(p[0] for p in pts), min(p[1] for p in pts),
                            max(p[0] for p in pts), max(p[1] for p in pts)),
                    "drawn_in": sum(lf["len"] for lf in g) / len(g) / ppi, "width_in": None, "why": None,
                    "sliding": k in slid})
    _widths(out, boxes, ppi)
    for o in out:
        if o["sliding"]:
            o["width_in"], o["why"] = None, "two sliding panels are drawn here: whether this is a door to count is not said"
    return sorted(out, key=lambda o: (o["centre"][1], o["centre"][0]))


def _widths(found: Sequence[Dict[str, Any]], boxes: Sequence[Any], ppi: float) -> None:
    """One printed width to one opening, nearest first; then checked against the drawn leaf."""
    texts = []
    for w in boxes:
        m = _WIDTH.match(str(w[0]).strip())
        if m:
            texts.append((int(m.group(1) or 1), int(m.group(2)), ((w[1] + w[3]) / 2, (w[2] + w[4]) / 2)))
    near = []
    for i, o in enumerate(found):
        for k, (n, width, p) in enumerate(texts):
            d = min(_seg_dist(p, lf["a"], lf["b"]) for lf in o["leaves"])
            if d <= TEXT_REACH * o["leaves"][0]["len"]:
                agrees = n == o["n"] and abs(width - o["drawn_in"]) <= WIDTH_TOL_IN
                near.append((0 if agrees else 1, d, i, k))
    got: Dict[int, int] = {}
    taken: set = set()
    for bad, d, i, k in sorted(near):
        if i in got or k in taken or (bad and d > found[i]["leaves"][0]["len"]):
            continue
        got[i] = k
        taken.add(k)
    for i, o in enumerate(found):
        if i not in got:
            o["why"] = "no width is printed at this door"
            continue
        n, width, _p = texts[got[i]]
        if n != o["n"]:
            o["why"] = (f"the text at this door says {n} leaf(s) and {o['n']} are drawn")
        elif abs(width - o["drawn_in"]) > WIDTH_TOL_IN:
            o["why"] = (f'the text at this door says {width}" and the leaf is drawn about '
                        f'{round(o["drawn_in"])}" wide')
        else:
            o["width_in"] = width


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
    return [t for j, t in enumerate(tags) if j not in done]
