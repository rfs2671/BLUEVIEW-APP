"""THE ARCHITECT'S CONCRETE THAT NO STRUCTURAL MEMBER ACCOUNTS FOR: the other half of the comparison.

lib.plan_structure_vs_arch walks along the structural columns and walls and asks whether the architect's concrete covers them. Here it is asked the other
way round, so that no concrete is lost: from all the concrete the architect draws on a floor, what the structural plan draws there is taken away, and what
a member's own difference already explains (his column where HE stands it, his wall as thick as HE draws it). Whatever is left is named, each piece once:

    runs on     his wall goes on past the end of the structural one, in line with it
    closes      his wall runs through where the structural plan leaves an opening between two walls
    thicker     his wall is thicker there, over part of its length
    column      a piece of the size and shape of a column, cast against other concrete or by itself
    wall        more wall: a return, the front of a core, a pier, a wall by itself
    mass        wider than any column or wall: a slab, a footing, a fill over a whole room

Shapes only (shapely), in points of the architect's sheet; sizes out in inches. Pure: no page, no database, no words for the reader."""
from __future__ import annotations

import math
from typing import Any, Dict, List, Sequence, Tuple

import numpy as np

from lib import plan_member_fit as MF

#: what is left has to be this wide (inches) beyond the line-up error of the sheet: less is a slanted edge, a finish or a rounding
LEFT_MIN_IN = 3.0
#: a piece that touches no structural member is looked at when it is this thick and this long (inches): less is a line or a letter
ALONE_THICK_IN, ALONE_LONG_IN = 4.0, 8.0
#: it touches a member when it comes this near to it (inches)
TOUCH_IN = 1.5
#: the size and shape of a column (inches; share of its rectangle that is filled; long side over short side)
COLUMN_IN, COLUMN_FILL, COLUMN_SLIM = (8.0, 48.0), 0.8, 2.6
#: a column at the end of a wall is at least this wide (inches)
END_COLUMN_IN = 16.0
#: a wall is at most this thick (inches)
WALL_MOST_IN = 48.0
#: pieces no farther from each other than this are one place (inches): the two jambs of one doorway
ONE_PLACE_IN = 60.0


def _poly(p):
    return MF.whole([tuple(map(float, q[:2])) for q in p])


def _grow(g, by: float):
    return g.buffer(by, join_style=2, mitre_limit=2.0)


def _rect(g) -> Tuple[float, float, float, Tuple[float, float]]:
    """(short, long, angle of the long side in degrees, centre) of the smallest rectangle round a shape."""
    r = g.minimum_rotated_rectangle
    if r.geom_type != "Polygon":
        x0, y0, x1, y1 = g.bounds
        return min(x1 - x0, y1 - y0), max(x1 - x0, y1 - y0), 0.0 if x1 - x0 >= y1 - y0 else 90.0, ((x0 + x1) / 2, (y0 + y1) / 2)
    c = list(r.exterior.coords)
    a, b = math.dist(c[0], c[1]), math.dist(c[1], c[2])
    p, q = (c[0], c[1]) if a >= b else (c[1], c[2])
    return min(a, b), max(a, b), math.degrees(math.atan2(q[1] - p[1], q[0] - p[0])) % 180.0, (r.centroid.x, r.centroid.y)


def _run_of(g, ppi: float) -> Tuple[float, float]:
    """(thickness, length along it) of a shape that is walls all over, whatever way they turn: from its area and its outline."""
    half, area = g.length / 2.0 / ppi, g.area / ppi / ppi
    d = half * half / 4.0 - area
    if d <= 0:                                                        # as wide as it is long
        s = math.sqrt(area)
        return s, s
    t = half / 2.0 - math.sqrt(d)
    return t, area / max(t, 1e-9)


def like_a_wall(poly: Sequence[Sequence[float]], ppi: float) -> bool:
    """Whether an outline is nowhere wider than a wall or a column can be."""
    g = _poly(poly)
    return not g.is_empty and _grow(g, -WALL_MOST_IN / 2.0 * ppi).is_empty


def _in_frame(g, centre, angle: float, ppi: float) -> Tuple[float, float, float, float]:
    """(from, to along; from, to across) of a shape in the frame of a wall, inches from the wall's middle."""
    P = np.vstack([np.array(q.exterior.coords) for q in MF._parts(g)]) if MF._parts(g) else np.zeros((1, 2))
    d = (P - np.array(centre)) / ppi
    a = math.radians(angle)
    u, v = d @ np.array([math.cos(a), math.sin(a)]), d @ np.array([-math.sin(a), math.cos(a)])
    return float(u.min()), float(u.max()), float(v.min()), float(v.max())


def _kind(g, touching: Sequence[dict], ppi: float, tol_in: float) -> Dict[str, Any]:
    """What a piece is to the structural walls it touches."""
    short, long_, _a, _c = _rect(g)
    short, long_ = short / ppi, long_ / ppi
    fill = g.area / ppi / ppi / max(short * long_, 1e-9)
    out: Dict[str, Any] = {"kind": "wall"}
    line = []
    for w in (m for m in touching if m["element"] != "column"):
        s, l_, a, c = _rect(w["shape"])
        T, L = s / ppi, l_ / ppi
        if L < 1.2 * T:
            continue
        u0, u1, v0, v1 = _in_frame(g, c, a, ppi)
        if v0 >= -T / 2 - tol_in and v1 <= T / 2 + tol_in and fill >= 0.8 and (u0 >= L / 2 - 2 * tol_in or u1 <= -L / 2 + 2 * tol_in):
            past = u1 - L / 2 if u0 >= L / 2 - 2 * tol_in else -L / 2 - u0
            line.append((past, 1 if u0 > 0 else -1, w, a))
        elif fill >= 0.8 and u0 >= -L / 2 - tol_in and u1 <= L / 2 + tol_in and (v0 >= T / 2 - tol_in or v1 <= -T / 2 + tol_in):
            by = v1 - T / 2 if v0 >= T / 2 - tol_in else -T / 2 - v0
            if u1 - u0 >= 1.5 * (T + by) and T + by <= WALL_MOST_IN and "by_in" not in out:
                out.update(kind="thicker", by_in=by, over_in=u1 - u0, member=w)
    if len(line) >= 2 and any(abs(p[0] - q[0]) <= 3 * tol_in and p[2] is not q[2] and _facing(p[2]["shape"], q[2]["shape"], g) for i, p in enumerate(line) for q in line[i + 1:]):
        return {"kind": "closes", "over_in": long_ if long_ / max(short, 1e-9) >= 1.0 else short}
    if line:
        past, _way, w, _a2 = max(line, key=lambda q: q[2]["shape"].area)
        return {"kind": "runs on", "over_in": past, "member": w}
    if out["kind"] == "thicker":
        return out
    t, _run = _run_of(g, ppi)
    if COLUMN_IN[0] <= short and long_ <= COLUMN_IN[1] and fill >= COLUMN_FILL and long_ <= COLUMN_SLIM * short:
        # a short piece as thick as the wall it is cast with is more of that wall: a return, the wall beside a door
        thick = [_rect(w["shape"])[0] / ppi for w in touching if w["element"] != "column"]
        as_thick = any(abs(short - T) <= max(tol_in, 1.0) for T in thick) and long_ >= 1.2 * short or any(0.66 * T <= short <= 1.35 * T for T in thick) and long_ >= 1.5 * short
        return {"kind": "wall" if as_thick else "column"}
    return {"kind": "mass"} if t > WALL_MOST_IN else out


def _columns_on(g, ppi: float) -> List[Any]:
    """The bodies of the size and shape of a column that stand out of a longer wall and are one piece of concrete with it: what is left of the piece
    where a square wider than the wall still fits, without the wall itself that runs past or through there."""
    from shapely.ops import unary_union
    t, run = _run_of(g, ppi)
    if t > WALL_MOST_IN or run < 3.0 * t:
        return []
    r = (t / 2.0 + 1.5) * ppi
    out = []
    for blob in MF._parts(_grow(_grow(g, -r), r).intersection(g)):
        x0, y0, x1, y1 = blob.bounds
        far = math.hypot(x1 - x0, y1 - y0) + 2.0 * t * ppi
        lines = []
        for stub in MF._parts(g.difference(_grow(blob, 0.05 * ppi)).intersection(_grow(blob, 2.0 * t * ppi))):
            s, l_, a, c = _rect(stub)                                # the wall as it leaves the body, and its line on through the body
            if stub.distance(blob) > 0.5 * ppi or l_ < 1.2 * s:
                continue
            dx, dy = math.cos(math.radians(a)), math.sin(math.radians(a))
            lines.append(_poly([(c[0] + u * dx - v * dy, c[1] + u * dy + v * dx) for u, v in ((-far, -s / 2), (far, -s / 2), (far, s / 2), (-far, s / 2))]))
        past = [b for b in MF._parts(blob.difference(unary_union(lines))) if b.area >= (3.0 * ppi) ** 2] if lines else []
        if past:                                                     # on one side of the wall, or on both sides of it with the wall between
            body = past[0] if len(past) == 1 else unary_union(past).minimum_rotated_rectangle.intersection(g)
            # at the end of a wall a step in it is no column: there it has to be as wide as one, not only as wide as the wall
            out += [b for b in MF._parts(body) if _column_shaped(b, ppi) and (len(lines) > 1 or _rect(b)[0] >= max(END_COLUMN_IN, 1.6 * t) * ppi)]
    return out


def _column_shaped(g, ppi: float) -> bool:
    short, long_, _a, _c = _rect(g)
    return COLUMN_IN[0] <= short / ppi and long_ / ppi <= COLUMN_IN[1] and g.area >= COLUMN_FILL * short * long_ and long_ <= COLUMN_SLIM * short


def _facing(p, q, g) -> bool:
    """Whether a piece lies between two others."""
    c, a, b = g.centroid, p.centroid, q.centroid
    return (a.x - c.x) * (b.x - c.x) + (a.y - c.y) * (b.y - c.y) < 0


def _apart_from(g, dim, half: float) -> List[Tuple[Any, bool]]:
    """A piece and whether the structural drawing shows something unread there: all of it goes with the unread place unless the greater part lies clear."""
    if dim.is_empty or not g.intersects(dim):
        return [(g, False)]
    clear = [q for q in MF._parts(g.difference(dim)) if not _grow(q, -half).is_empty]
    big = max(clear, key=lambda q: q.area, default=None)
    if big is None or big.area < 0.6 * g.area:
        return [(g, True)]
    return [(big, False)] + [(q, True) for q in MF._parts(g.difference(_grow(big, 0.05))) if not _grow(q, -half).is_empty]


def left_over(bodies: Sequence[dict], members: Sequence[dict], ppi: float, tol_in: float, claims: Sequence[Sequence[Sequence[float]]] = (),
              unread: Sequence[Sequence[Sequence[float]]] = ()) -> List[Dict[str, Any]]:
    """The architect's concrete (`bodies`: {"polygon", "thin"}) that is left when the structural `members` ({"element", "polygon_a"}), each a line-up error
    (`tol_in`) wider than drawn, and the places his own members were measured at (`claims`) are taken off it. `unread`: places where the structural
    drawing shows something that could not be read; what is left there is kept apart ("unread"), because nothing says the structural plan draws none.

    [{"kind", "shape", "polygon" (its outline), "short_in", "long_in", "thick_in", "run_in" (as walls: thickness and length in all), "centre", "touches"
    (the members it touches), "unread", ...}], the biggest first."""
    from shapely.ops import unary_union
    his = MF.solid([b["polygon"] for b in bodies if not b.get("thin")], ppi)
    if his.is_empty:
        return []
    own = [dict(m, shape=_poly(m["polygon_a"])) for m in members if len(m.get("polygon_a") or ()) >= 3]
    own = [m for m in own if not m["shape"].is_empty]
    raw = unary_union([m["shape"] for m in own] + [_poly(c) for c in claims if len(c) >= 3])
    tol = tol_in * ppi
    rest = his.difference(_grow(raw, tol)) if not raw.is_empty else his
    known = his.difference(raw) if not raw.is_empty else his          # the same without the line-up error: what a piece measures
    dim = unary_union([_grow(_poly(p), tol + 1.0 * ppi) for p in unread if len(p) >= 3])
    out: List[Dict[str, Any]] = []
    whole: List[Tuple[Any, bool, bool]] = []
    half = LEFT_MIN_IN / 2.0 * ppi
    nick = tol / 2.0 + 0.05 * ppi                                    # the hair of paint along a member that stands a little off is no part of a piece
    for core in MF._parts(_grow(rest, -half)):
        g = unary_union(MF._parts(_grow(core, half + 0.05 * ppi).buffer(1.5 * tol).intersection(known)))
        g = max(MF._parts(_grow(_grow(g, -nick), nick).intersection(g)), key=lambda q: q.area, default=None)
        if g is None:
            continue
        for g, blind in _apart_from(g, dim, half):
            g = MF.whole([tuple(q) for q in g.simplify(0.1 * ppi).exterior.coords[:-1]]) if not g.interiors else g
            cols = _columns_on(g, ppi)
            if cols:                                                 # beside the column a hair of the wall may be left: narrower than anything that is told
                g = unary_union([q for q in MF._parts(g.difference(unary_union(cols))) if not _grow(q, -0.95 * half).is_empty])
            whole.append((g, blind, False))
            whole += [(c, blind, True) for c in cols]
    for g, blind, is_column in whole:
        for g in MF._parts(g):
            touching = [m for m in own if m["shape"].distance(g) <= TOUCH_IN * ppi]
            short, long_, _a, c = _rect(g)
            short, long_ = short / ppi, long_ / ppi
            thick, run = _run_of(g, ppi)
            if not touching and (min(short, thick) < ALONE_THICK_IN - 0.1 or long_ < ALONE_LONG_IN):
                continue                                             # a line, a letter
            ring = MF._parts(g)[0].exterior.coords[:-1] if MF._parts(g) else []
            out.append({**({"kind": "column"} if is_column else _kind(g, touching, ppi, tol_in)), "shape": g, "polygon": [[round(float(x), 2), round(float(y), 2)] for x, y in ring], "short_in": short, "long_in": long_,
                        "thick_in": thick, "run_in": run, "centre": c, "touches": touching, "unread": blind, "in_wall": is_column, "fill": g.area / ppi / ppi / max(short * long_, 1e-9)})
    return sorted(out, key=lambda p: -p["shape"].area)


def places(pieces: Sequence[dict], ppi: float) -> List[List[dict]]:
    """The pieces that stand together, one list for each place."""
    groups: List[List[dict]] = []
    for p in pieces:
        near = [g for g in groups if any(o["shape"].distance(p["shape"]) <= ONE_PLACE_IN * ppi for o in g)]
        one = [p]
        for g in near:
            one = g + one
            groups.remove(g)
        groups.append(one)
    return groups


__all__ = ["left_over", "places", "like_a_wall", "LEFT_MIN_IN"]
