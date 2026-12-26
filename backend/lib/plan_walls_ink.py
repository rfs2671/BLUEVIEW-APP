"""Walls read from the architect's WALL PAINT (unlayered sets that paint their wall bodies).

Baily 3846 prints no layers, but its architect fills every wall body: framed walls in one colour, concrete in a grey
with stipple, and the legend on the sheet's left edge draws each wall type's section in the same paint beside the
type's tag and thickness. So the drawing itself says what is wall.

  1. LEARN THE PAINT (learn_paint). The fills inside the legend's wall samples, matched with the thickness printed on
     each type's row. Nothing is hard-coded: a colour is the wall BODY when the plan's own shapes in it are thick (a
     finish layer, the 5/8 in gypsum band, is thin), CONCRETE when its sample carries stipple. A sheet whose legend has
     no painted samples, or whose plan does not use them, is not read here: it returns None and everything stays as it
     was.
  2. TRACE (trace_bodies). Every body-paint shape is cut into the rectangles it is made of, in the frame of its own
     edges (so a wall drawn off the axes is a wall, not a box), and a crossing wall owns a corner. Bodies that continue
     one another are one wall; the finish layers on the faces count for thickness.
  3. ACCOUNT (account). Every bit of body paint inside the plan is owned: by a wall, furring, a column, a window's
     part, or listed as a leftover with its place, size and reason.

Pure of the database and of R2. Nothing here writes.
"""
from __future__ import annotations

import itertools
import math
import re
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

#: a fill drawn in white (or the page's own colour) is no paint
WHITE = (255, 255, 255)
#: a colour is a wall BODY when the median short side of its shapes on the plan is at least this many inches
#: (the gypsum band is 5/8 in; the thinnest legend wall is 4 in)
BODY_MEDIAN_IN = 1.5
#: a legend sample sits left of its tag; a fill within this many points of the tag's row is that row's
SAMPLE_ROW_PT = 22.0
#: stipple marks a sample must hold for its fill to be CONCRETE
STIPPLE_MARKS = 12
#: vertices closer than this snap together (points); also the gap two touching faces may have
SNAP_PT = 0.2
#: a run goes on past another where it stands out of it by this share of that one's thickness (a reveal is no wall)
PAST_SHARE = 0.25
#: edges within this many degrees of the frame's two directions are "square"
SQUARE_DEG = 1.5
#: a body shape under this many square points is a speck of paint (no wall, no leftover)
MIN_AREA_PT2 = 0.05
#: A BAND WITH A RAGGED END: a shape with an edge off its frame (a wall drawn off the axes whose end is cut along the faces of a
#: square body it butts - a column, a square wall) is read as its straight CORE when the whole shape lies between the core's two
#: face lines (within BAND_FACE_PT), the core is at least BAND_MIN_RATIO thicknesses long and holds BAND_SHARE of the shape's
#: paint; the paint beyond the core's ends is the wall's own ragged end and carries it on by its area over the thickness
BAND_FACE_PT = 0.6
BAND_MIN_RATIO = 3.0
BAND_SHARE = 0.6
#: ... along the core its faces stay within this of straight (points), and its thickness within this share of the core's
BAND_STRAIGHT_PT = 0.3
BAND_THICK_SHARE = 0.04


def _subpaths(d) -> List[List[Tuple[float, float]]]:
    """The closed subpaths (point lists) of one drawing: a break is an item that does not start where the last ended."""
    subs: List[List[Tuple[float, float]]] = []
    cur: List[Tuple[float, float]] = []
    for it in d["items"]:
        a, b = it[1], it[-1]
        if cur and math.dist(cur[-1], a) > 0.05:
            subs.append(cur)
            cur = []
        if not cur:
            cur.append((float(a[0]), float(a[1])))
        if it[0] == "c":
            # a curve is read by its control polygon's chord ends (walls are not curved; a round column is not a wall)
            cur.append((float(it[2][0]), float(it[2][1])))
            cur.append((float(it[3][0]), float(it[3][1])))
        cur.append((float(b[0]), float(b[1])))
    if cur:
        subs.append(cur)
    return [s for s in subs if len(s) >= 3]


def fill_shapes(page, bbox: Sequence[float]) -> List[Dict[str, Any]]:
    """Every filled path of `page` inside `bbox` as shapely polygons: [{colour, poly, rect}]. EVEN-ODD: a subpath inside
    another subpath of the same path is a hole (the path's fill rule is not kept by the page reader; a hole is what both
    rules give for the nested outlines a drawing program writes). A path that is also stroked reports its stroke colour,
    so its fill is unknown and it is not read."""
    from shapely.geometry import Polygon
    out: List[Dict[str, Any]] = []
    x0, y0, x1, y1 = bbox
    for z, d in enumerate(page.drawings):
        c = d.get("colour")
        if not d.get("filled") or d.get("width") is not None or not c or len(c) != 3:
            continue
        r = d["rect"]
        if r[2] < x0 or r[0] > x1 or r[3] < y0 or r[1] > y1:
            continue
        polys = []
        for s in _subpaths(d):
            p = Polygon(s)
            if not p.is_valid:
                p = p.buffer(0)
            if p.is_empty or p.area < MIN_AREA_PT2:
                continue
            polys.append(p)
        if not polys:
            continue
        polys.sort(key=lambda p: -p.area)
        shells: List[Any] = []
        for p in polys:
            holder = None
            for sh in shells:
                if sh.contains(p.representative_point()):
                    holder = sh
                    break
            if holder is None:
                shells.append(p)
            else:
                shells[shells.index(holder)] = holder.difference(p)
        for sh in shells:
            geoms = list(sh.geoms) if sh.geom_type == "MultiPolygon" else [sh]
            for g in geoms:
                if not g.is_empty and g.area >= MIN_AREA_PT2:
                    out.append({"colour": tuple(int(v) for v in c), "poly": g, "rect": g.bounds, "z": z})
    return out


def _short_side_in(poly, ppi: float) -> float:
    r = poly.minimum_rotated_rectangle
    if r.geom_type != "Polygon":
        return 0.0
    xs = list(r.exterior.coords)
    return min(math.dist(xs[0], xs[1]), math.dist(xs[1], xs[2])) / ppi


def _marks_in(marks: np.ndarray, r: Sequence[float]) -> int:
    if not len(marks):
        return 0
    return int(((marks[:, 0] >= r[0]) & (marks[:, 0] <= r[2]) & (marks[:, 1] >= r[1]) & (marks[:, 1] <= r[3])).sum())


def _stippled(poly, marks: np.ndarray) -> bool:
    """True when at least STIPPLE_MARKS stipple marks lie inside the shape's own area, 0.8 pt in from its edge (a gypsum
    band is dashed along its own line, which is not stipple; a furring frame around concrete does not own the concrete's marks)."""
    import shapely
    if not len(marks):
        return False
    inner = poly.buffer(-0.8)
    if inner.is_empty:
        return False
    x0, y0, x1, y1 = inner.bounds
    sel = marks[(marks[:, 0] >= x0) & (marks[:, 0] <= x1) & (marks[:, 1] >= y0) & (marks[:, 1] <= y1)]
    if len(sel) < STIPPLE_MARKS:
        return False
    return int(shapely.contains_xy(inner, sel[:, 0], sel[:, 1]).sum()) >= STIPPLE_MARKS


def legend_samples(legend: Dict[str, Any], shapes: Sequence[Dict[str, Any]], marks: np.ndarray) -> List[Dict[str, Any]]:
    """One sample per legend row: [{tag, thickness_in, x, y, layers: [(colour, top, bottom)], stipple: {colour}}]. A
    sample is the paint left of the row's tag word and on its row (the section the architect drew). A colour is
    STIPPLED in a sample when its own shape holds at least STIPPLE_MARKS of the sheet's stipple marks."""
    rows = list(legend.get("rows") or [])
    out = []
    ys = sorted(r["y"] for r in rows)
    for row in rows:
        x, y = row["x"], row["y"]
        gaps = [abs(y - o) for o in ys if abs(y - o) > 1.0]
        half = min(SAMPLE_ROW_PT, (min(gaps) / 2 if gaps else SAMPLE_ROW_PT))
        layers, stip = [], set()
        for s in shapes:
            r = s["rect"]
            if s["colour"] == WHITE:
                continue
            cy = (r[1] + r[3]) / 2
            if r[2] > x - 4 or r[0] < x - 140 or abs(cy - y) > half:
                continue
            layers.append((s["colour"], r[1], r[3], r[0], r[2]))
            # (marks well INSIDE the shape: a gypsum band is dashed along its own line, which is not stipple)
            if _stippled(s["poly"], marks):
                stip.add(s["colour"])
        if layers:
            out.append({"x": x, "y": y, "layers": layers, "stipple": stip, "tag": row["tag"],
                        "thickness_in": row["thickness_in"]})
    return out


def stipple_marks(page) -> np.ndarray:
    """Centres of the tiny black unfilled marks that draw concrete's stipple."""
    pts = [((d["rect"][0] + d["rect"][2]) / 2, (d["rect"][1] + d["rect"][3]) / 2)
           for d in page.drawings
           if d.get("colour") == (0, 0, 0) and not d.get("filled") and len(d["items"]) <= 3
           and d["rect"][2] - d["rect"][0] < 5 and d["rect"][3] - d["rect"][1] < 5]
    return np.array(pts, dtype=float).reshape(-1, 2)


def _thickness_pt(poly) -> float:
    """2 * area / perimeter: the thickness of a strip, and of a frame (a ring) of strips - not its outer size."""
    per = poly.length
    return 2.0 * poly.area / per if per > 0 else 0.0


#: a body this many times as long as it is thick has a wall's form
FORM_RATIO = 3.0


def wall_form_bodies(polys: Sequence[Any], ppi: float, thick_max_in: float) -> List[Any]:
    """The bodies (touching shapes of one paint taken together) that have a WALL'S FORM: a wall's thickness (2 area /
    perimeter, so a ring of walls, whole or cut, has its walls' thickness and not its outer size) and long for it."""
    from shapely.ops import unary_union
    if not polys:
        return []
    u = unary_union([p.buffer(0.05) for p in polys])
    out = []
    for g in (list(u.geoms) if hasattr(u, "geoms") else [u]):
        if g.is_empty or g.length <= 0:
            continue
        # a strip L x T has half its perimeter h = L + T and area a = L T: its two sides are the roots
        h, a = g.length / 2.0, g.area
        root = math.sqrt(max(0.0, h * h - 4.0 * a))
        long_, thick = (h + root) / 2.0, (h - root) / 2.0
        if BODY_MEDIAN_IN <= thick / ppi <= thick_max_in and long_ >= FORM_RATIO * thick:
            out.append(g)
    return out


def has_wall_form(polys: Sequence[Any], ppi: float, thick_max_in: float) -> bool:
    return bool(wall_form_bodies(polys, ppi, thick_max_in))


#: the thinnest limit on a finish layer's thickness (see learn_paint)
FINISH_FLOOR_IN = 3.0


def learn_paint(page, legend: Dict[str, Any], plan_boxes: Sequence[Sequence[float]], ppi: float,
                shapes: Optional[Sequence[Dict[str, Any]]] = None) -> Optional[Dict[str, Any]]:
    """The set's wall paint, read from the legend's samples: {"core": {colour}, "concrete": {colour}, "finish": {colour},
    "samples": [...], "scale": legend points per inch} or None.

    CORE: the colour that is the thickest layer of a legend sample (the stud or masonry body - a framed wall's
    yellow, a concrete wall's grey); a stippled colour is CONCRETE. FINISH: every other colour the samples use (the 5/8 in
    gypsum bands, the stucco layers). None when the sheet has no painted legend samples or the plan never uses a core
    colour: its walls are not painted and nothing here applies."""
    if not (legend.get("rows") and plan_boxes):
        return None
    whole = [0.0, 0.0, float(page.width), float(page.height)]
    allsh = list(shapes) if shapes is not None else fill_shapes(page, whole)
    marks = stipple_marks(page)
    samples = legend_samples(legend, allsh, marks)
    samples = [sm for sm in samples if sm["layers"]]
    if not samples:
        return None
    by_shape = {}
    for s in allsh:
        by_shape.setdefault(s["colour"], []).append(s)
    core, concrete = set(), set()
    scales = []
    for sm in samples:
        best = None
        for (c, top, bot, x0, x1) in sm["layers"]:
            shp = next((s for s in allsh if s["colour"] == c and abs(s["rect"][1] - top) < 1e-6 and abs(s["rect"][3] - bot) < 1e-6
                        and abs(s["rect"][0] - x0) < 1e-6), None)
            t = _thickness_pt(shp["poly"]) if shp else bot - top
            if best is None or t > best[0]:
                best = (t, c)
        if best:
            core.add(best[1])
        concrete |= sm["stipple"]
        tops = [l[1] for l in sm["layers"]]
        bots = [l[2] for l in sm["layers"]]
        if sm.get("thickness_in"):
            scales.append((max(bots) - min(tops)) / sm["thickness_in"])
    core |= concrete
    inplan = [s for s in allsh if any(b[0] <= (s["rect"][0] + s["rect"][2]) / 2 <= b[2] and b[1] <= (s["rect"][1] + s["rect"][3]) / 2 <= b[3] for b in plan_boxes)]
    used = {s["colour"] for s in inplan}
    # WALL PAINT IS KNOWN BY ITS FORM, NEVER BY HOW MANY SHAPES DRAW IT (2026-12-24): one ring of concrete round the whole
    # building is one shape, and four separate walls are four. A legend's wall colour is wall paint where a body of it on the
    # plan is a wall's (has_wall_form), or carries the concrete's own dots; many shapes of it that are none are still read
    swatch_ = _swatch_box(legend)
    on_plan = [s for s in inplan if not (swatch_ and swatch_[0] <= (s["rect"][0] + s["rect"][2]) / 2 <= swatch_[2]
                                         and swatch_[1] <= (s["rect"][1] + s["rect"][3]) / 2 <= swatch_[3])]
    tmax_ = max([float(r["thickness_in"]) for r in legend["rows"] if r.get("thickness_in")] + [THICK_MAX_IN]) + 2.0
    core = {c for c in core if sum(1 for s in inplan if s["colour"] == c) >= 5
            or (c in concrete and any(s["colour"] == c and _stippled(s["poly"], marks) for s in on_plan))
            or has_wall_form([s["poly"] for s in on_plan if s["colour"] == c], ppi, tmax_)}
    if not core:
        return None
    colours = {l[0] for sm in samples for l in sm["layers"]} & used
    # A wall type drawn WITHOUT paint between two painted skins (Baily's 10 in chase: yellow skin, white core, yellow skin)
    # is read off its sample: the sample's core-coloured layers fall in two clusters with a gap of unpainted section between.
    chases = []
    for sm in samples:
        cl = sorted((l[1], l[2]) for l in sm["layers"] if l[0] in core and l[0] not in concrete)
        if len(cl) >= 2:
            gaps = [b[0] - a[1] for a, b in zip(cl, cl[1:])]
            tot = max(l[2] for l in sm["layers"]) - min(l[1] for l in sm["layers"])
            if gaps and max(gaps) >= 0.2 * tot and sm.get("thickness_in"):
                scale_ = (max(l[2] for l in sm["layers"]) - min(l[1] for l in sm["layers"])) / sm["thickness_in"]
                first = [l for l in sm["layers"] if l[0] in core and l[0] not in concrete]
                top_ = min(l[1] for l in sm["layers"])
                skin = (min(l[2] for l in first) - top_) / scale_ if scale_ else 0.0
                chases.append({"tag": sm["tag"], "thickness_in": sm["thickness_in"], "gap_pt": max(gaps),
                               "skin_in": round(skin, 2), "scale": scale_})
    scale_ = float(np.median(scales)) if scales else None
    # how thick a finish layer of each colour is drawn in the legend (median of its samples): a body of that colour more than
    # twice as thick (and over FINISH_FLOOR_IN) is no layer of a wall (a drop soffit's grey, a shaft): it is not added to a wall
    finish_max = {}
    if scale_:
        for c in colours - core:
            ts = [(l[2] - l[1]) / scale_ for sm in samples for l in sm["layers"] if l[0] == c]
            if ts:
                finish_max[c] = max(2.0 * float(np.median(ts)), FINISH_FLOOR_IN)
    return {"core": core, "concrete": concrete & core, "finish": colours - core, "samples": samples,
            "scale": scale_, "chases": chases, "finish_max_in": finish_max}


# -- cutting a shape into the rectangles it is made of -----------------------

def _frame_angle(poly) -> Optional[float]:
    """The turn (degrees, in [-45, 45)) that puts the shape's longest edge on an axis, or None when the shape is not
    square in that frame (an edge more than SQUARE_DEG off both directions, apart from short bevels)."""
    ring = list(poly.exterior.coords)
    edges = []
    for a, b in zip(ring[:-1], ring[1:]):
        L = math.dist(a, b)
        if L > 1e-6:
            edges.append((L, math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))))
    if not edges:
        return None
    L0, a0 = max(edges)
    th = ((a0 + 45.0) % 90.0) - 45.0
    tot = sum(L for L, _a in edges)
    bad = 0.0
    for L, a in edges:
        off = abs(((a - th + 45.0) % 90.0) - 45.0)
        if off > SQUARE_DEG:
            bad += L
    if bad > 0.08 * tot:
        return None
    return th


def _off_frame(poly) -> Tuple[Optional[float], float]:
    """(the turn that puts the shape's longest edge on an axis, the length of its edges more than SQUARE_DEG off that frame)."""
    ring = list(poly.exterior.coords)
    edges = []
    for a, b in zip(ring[:-1], ring[1:]):
        L = math.dist(a, b)
        if L > 1e-6:
            edges.append((L, math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))))
    if not edges:
        return None, 0.0
    _L0, a0 = max(edges)
    th = ((a0 + 45.0) % 90.0) - 45.0
    bad = sum(L for L, a in edges if abs(((a - th + 45.0) % 90.0) - 45.0) > SQUARE_DEG)
    return th, bad


def band_core(poly) -> Optional[Tuple[float, Tuple[str, float, float, float, float], List[Any]]]:
    """A BAND WITH A RAGGED END (see BAND_FACE_PT): (turn, (axis, x0, y0, x1, y1) in the turned frame as cut_rectangles gives
    them, [] - the ragged ends are the wall's own: see below) - or None when the shape is square in its frame
    (nothing off the frame: cut_rectangles reads it) or is no band (a triangle, a fan, an arc, an L or a T: the shape leaves
    the core's face lines).
    The core is exact: the shape's cross-section is linear between its vertices, so it is tested at the ends of every
    stretch between two vertex positions along the band; the core is the longest run of stretches where the cross-section is
    one piece of the band's thickness between straight faces."""
    from shapely.geometry import LineString, Polygon
    th, bad = _off_frame(poly)
    if th is None or bad <= 0.0:
        return None
    P = Polygon(_rot(list(poly.exterior.coords), th), [_rot(list(h.coords), th) for h in poly.interiors])
    if not P.is_valid:
        P = P.buffer(0)
    if P.is_empty or P.geom_type != "Polygon" or P.interiors:
        return None
    # along: the longest edge's direction in the turned frame
    ring = list(P.exterior.coords)
    L0, k0 = max((math.dist(a, b), k) for k, (a, b) in enumerate(zip(ring[:-1], ring[1:])))
    a, b = ring[k0], ring[k0 + 1]
    along_x = abs(b[0] - a[0]) >= abs(b[1] - a[1])
    if not along_x:                                # read it with x along the band, swap back at the end
        P = Polygon([(y, x) for x, y in P.exterior.coords])
    xs = sorted({round(x, 6) for x, _y in P.exterior.coords})
    if len(xs) < 2:
        return None
    _x0, y_lo, _x1, y_hi = P.bounds

    def cut(x):
        g = P.intersection(LineString([(x, y_lo - 1.0), (x, y_hi + 1.0)]))
        if g.is_empty or g.geom_type != "LineString":
            return None
        ys = [c[1] for c in g.coords]
        return min(ys), max(ys)

    eps = 1e-3
    spans = []                                     # (x0, x1, cut just inside x0, cut just inside x1)
    for x0, x1 in zip(xs[:-1], xs[1:]):
        if x1 - x0 <= 2 * eps:
            continue
        spans.append((x0, x1, cut(x0 + eps), cut(x1 - eps)))
    if not spans:
        return None
    ref = max(spans, key=lambda sp: sp[1] - sp[0])
    if ref[2] is None:
        return None
    m = cut((ref[0] + ref[1]) / 2)
    if m is None:
        return None
    lo_r, hi_r = m
    t = hi_r - lo_r
    if t <= 0:
        return None

    def good(sp):
        for c in (sp[2], sp[3]):
            if c is None or abs(c[0] - lo_r) > BAND_STRAIGHT_PT or abs(c[1] - hi_r) > BAND_STRAIGHT_PT \
                    or abs((c[1] - c[0]) - t) > max(BAND_STRAIGHT_PT, BAND_THICK_SHARE * t):
                return False
        return True

    k = spans.index(ref)
    i0 = i1 = k
    while i0 > 0 and good(spans[i0 - 1]) and spans[i0 - 1][1] >= spans[i0][0] - 1e-6:
        i0 -= 1
    while i1 < len(spans) - 1 and good(spans[i1 + 1]) and spans[i1 + 1][0] <= spans[i1][1] + 1e-6:
        i1 += 1
    if not good(spans[k]):
        return None
    cx0, cx1 = spans[i0][0], spans[i1][1]
    n_lo = max(c for sp in spans[i0:i1 + 1] for c in (sp[2][0], sp[3][0]))
    n_hi = min(c for sp in spans[i0:i1 + 1] for c in (sp[2][1], sp[3][1]))
    if n_hi <= n_lo:
        return None
    # the whole shape lies between the core's face lines: a band with ragged ends (not an L, a T, a fan or a triangle)
    if y_lo < n_lo - BAND_FACE_PT or y_hi > n_hi + BAND_FACE_PT:
        return None
    if cx1 - cx0 < BAND_MIN_RATIO * (n_hi - n_lo) or (cx1 - cx0) * (n_hi - n_lo) < BAND_SHARE * P.area:
        return None
    # THE RAGGED ENDS are this wall's own paint (they lie between its face lines): each end is carried on by the paint beyond
    # it divided by the band's thickness - the wall's centre-line length to the faces it butts (half a bevel, all of a notch
    # strip's area), neither the full-thickness core alone nor the far corner of the ragged end
    t_core = n_hi - n_lo
    lo_paint = P.intersection(Polygon([(xs[0] - 1.0, y_lo - 1.0), (cx0, y_lo - 1.0), (cx0, y_hi + 1.0), (xs[0] - 1.0, y_hi + 1.0)])).area
    hi_paint = P.intersection(Polygon([(cx1, y_lo - 1.0), (xs[-1] + 1.0, y_lo - 1.0), (xs[-1] + 1.0, y_hi + 1.0), (cx1, y_hi + 1.0)])).area
    cx0 -= lo_paint / t_core
    cx1 += hi_paint / t_core
    if along_x:
        rect = ("h", cx0, n_lo, cx1, n_hi)
    else:
        rect = ("v", n_lo, cx0, n_hi, cx1)
    return th, rect, []


def _rot(pts, th_deg: float, back: bool = False):
    th = math.radians(-th_deg if not back else th_deg)
    co, si = math.cos(th), math.sin(th)
    return [(x * co - y * si, x * si + y * co) for x, y in pts]


def _snap(vals: Sequence[float], tol: float) -> List[float]:
    out: List[float] = []
    for v in sorted(vals):
        if out and v - out[-1] <= tol:
            continue
        out.append(v)
    return out


def _sections(own: np.ndarray, xs: Sequence[float], ys: Sequence[float]) -> List[Tuple[str, float, float, float, float]]:
    """A WALL THAT GETS THINNER ALONG ITS LINE IS CUT ACROSS, NEVER ALONG (2026-12-24): the rectangles of the bodies whose
    thickness steps - at each place the thickness is face to face across the whole painted body, and a stretch of one
    thickness is one rectangle. Only a step that lasts is a change of thickness: every stretch of the body is at least as
    long as it is thick. A body with a shorter one (a pilaster, a nib, a notch) is left to the cut by strips."""
    out: List[Tuple[str, float, float, float, float]] = []
    for kind in (1, 2):
        g = own == kind if kind == 2 else (own == kind).T        # rows run along the wall, columns across it
        al, ac = (ys, xs) if kind == 2 else (xs, ys)
        secs: List[List[int]] = []                                # [along0, along1, across0, across1)
        for j in range(g.shape[0]):
            i = 0
            while i < g.shape[1]:
                if not g[j, i]:
                    i += 1
                    continue
                i1 = i
                while i1 < g.shape[1] and g[j, i1]:
                    i1 += 1
                prev = next((s for s in secs if s[1] == j and s[2] == i and s[3] == i1), None)
                if prev:
                    prev[1] = j + 1
                else:
                    secs.append([j, j + 1, i, i1])
                i = i1
        # the sections of one body: each meets the next over part of its thickness
        left = list(range(len(secs)))
        while left:
            body, grow = [left.pop(0)], True
            while grow:
                grow = False
                for k in list(left):
                    s = secs[k]
                    if any((s[0] == secs[b][1] or s[1] == secs[b][0]) and min(s[3], secs[b][3]) > max(s[2], secs[b][2]) for b in body):
                        body.append(k)
                        left.remove(k)
                        grow = True
            if len(body) < 2:
                continue
            ends = sorted((secs[k][0], secs[k][1]) for k in body)
            if any(a[1] != b[0] for a, b in zip(ends, ends[1:])):
                continue                                          # it branches: not one line
            if any(al[secs[k][1]] - al[secs[k][0]] < ac[secs[k][3]] - ac[secs[k][2]] for k in body):
                continue
            for k in body:
                a0, a1, c0, c1 = al[secs[k][0]], al[secs[k][1]], ac[secs[k][2]], ac[secs[k][3]]
                out.append(("v", c0, a0, c1, a1) if kind == 2 else ("h", a0, c0, a1, c1))
    return out


def _band_through(ins: np.ndarray, lo: Sequence[float], j0: int, j1: int, i: int, own: Optional[Tuple[float, float]] = None) -> Optional[Tuple[float, float]]:
    """The thickness (as two coordinates) of the run that goes through column `i` of the grid from row j0 to j1: across it,
    row by row, the narrowest stretch of paint that lasts at least as long as it is thick. `own`: the crossing run's band,
    whose rows are left out; then what is left may be short (a pier between two windows)."""
    al, ac = lo
    got: Dict[Tuple[float, float], float] = defaultdict(float)
    for j in range(j0, j1 + 1):
        if own is not None and own[0] - SNAP_PT <= al[j] and al[j + 1] <= own[1] + SNAP_PT:
            continue
        a = b = i
        while a > 0 and ins[j, a - 1]:
            a -= 1
        while b < ins.shape[1] - 1 and ins[j, b + 1]:
            b += 1
        got[(ac[a], ac[b + 1])] += al[j + 1] - al[j]
    fit = [k for k, ln in got.items() if own is not None or ln >= k[1] - k[0]]
    return min(fit, key=lambda k: (k[1] - k[0], k)) if fit else None


def _passes(ins: np.ndarray, xs, ys, j: int, i: int, h: Tuple[int, int], v: Tuple[int, int]) -> int:
    """A WALL THAT ONLY ABUTS ANOTHER STOPS AT ITS FACE, HOWEVER SHORT ITS WINDOWS CUT THAT ONE (2026-12-24): at the cell
    (j, i) where a run along x (columns h) meets one along y (rows v), 1 when the first goes on past the second on both
    sides and the second does not go on past the first, 2 the other way round, 0 when both do or neither (a cross, a corner)."""
    bv = _band_through(ins, (ys, xs), v[0], v[1], i)
    bh = _band_through(ins.T, (xs, ys), h[0], h[1], j)
    bv = bv or (_band_through(ins, (ys, xs), v[0], v[1], i, bh) if bh else None)
    bh = bh or (_band_through(ins.T, (xs, ys), h[0], h[1], j, bv) if bv else None)
    if not bv or not bh:
        return 0

    def past(lo, hi, band):
        far = max(PAST_SHARE * (band[1] - band[0]), 2 * SNAP_PT)
        return band[0] - lo >= far and hi - band[1] >= far
    ph, pv = past(xs[h[0]], xs[h[1] + 1], bv), past(ys[v[0]], ys[v[1] + 1], bh)
    return 1 if ph and not pv else 2 if pv and not ph else 0


def cut_rectangles(poly) -> Optional[Tuple[float, List[Tuple[str, float, float, float, float]]]]:
    """(turn, [(axis, u0, n0, u1, n1)]) in the frame turned by `turn` degrees: the rectangles `poly` is made of, or None
    when the shape is not square. A cell grid on every vertex coordinate; each cell goes to the wall that goes on past the
    other on both sides of it (_passes), else to the longer run: so a wall owns the square another wall ends against.
    Cells of one owner merge into rectangles; `axis` is the owner's direction (the run is along x for "h")."""
    th = _frame_angle(poly)
    if th is None:
        return None
    from shapely.geometry import Polygon, box
    shell = _rot(list(poly.exterior.coords), th)
    holes = [_rot(list(h.coords), th) for h in poly.interiors]
    P = Polygon(shell, holes)
    if not P.is_valid:
        P = P.buffer(0)
    if P.is_empty or P.geom_type != "Polygon":
        return th, []
    xs = _snap([p[0] for p in P.exterior.coords] + [p[0] for h in P.interiors for p in h.coords], SNAP_PT)
    ys = _snap([p[1] for p in P.exterior.coords] + [p[1] for h in P.interiors for p in h.coords], SNAP_PT)
    nx, ny = len(xs) - 1, len(ys) - 1
    if nx < 1 or ny < 1:
        return th, []
    ins = np.zeros((ny, nx), bool)
    for j in range(ny):
        for i in range(nx):
            cx, cy = (xs[i] + xs[i + 1]) / 2, (ys[j] + ys[j + 1]) / 2
            ins[j, i] = P.contains(box(xs[i] + 1e-6, ys[j] + 1e-6, xs[i + 1] - 1e-6, ys[j + 1] - 1e-6)) or P.intersection(
                box(xs[i], ys[j], xs[i + 1], ys[j + 1])).area >= 0.9 * (xs[i + 1] - xs[i]) * (ys[j + 1] - ys[j])
    wx = np.diff(xs)
    wy = np.diff(ys)
    own = np.zeros((ny, nx), np.int8)            # 1 = along x ("h"), 2 = along y ("v")
    for j in range(ny):
        for i in range(nx):
            if not ins[j, i]:
                continue
            i0 = i
            while i0 > 0 and ins[j, i0 - 1]:
                i0 -= 1
            i1 = i
            while i1 < nx - 1 and ins[j, i1 + 1]:
                i1 += 1
            j0 = j
            while j0 > 0 and ins[j0 - 1, i]:
                j0 -= 1
            j1 = j
            while j1 < ny - 1 and ins[j1 + 1, i]:
                j1 += 1
            Lh, Lv = wx[i0:i1 + 1].sum(), wy[j0:j1 + 1].sum()
            goes_on = _passes(ins, xs, ys, j, i, (i0, i1), (j0, j1))
            if goes_on:
                own[j, i] = goes_on
                continue
            # the LONGER run through the cell owns it (a crossing wall owns the corner it crosses; in an L the longer arm
            # does); equal runs: the one with cells on both sides (through), then the horizontal
            if abs(Lh - Lv) > 1e-6:
                own[j, i] = 1 if Lh > Lv else 2
            else:
                thr_h, thr_v = (i0 < i and i < i1), (j0 < j and j < j1)
                own[j, i] = 2 if (thr_v and not thr_h) else 1
    rects: List[Tuple[str, float, float, float, float]] = _sections(own, xs, ys)
    done = own == 0
    for r_ in rects:
        i0, i1 = xs.index(r_[1]), xs.index(r_[3])
        j0, j1 = ys.index(r_[2]), ys.index(r_[4])
        done[j0:j1, i0:i1] = True
    for kind in (1, 2):
        # grow rectangles of owner `kind`: first along the run, then across with identical extent
        for j in range(ny):
            for i in range(nx):
                if own[j, i] != kind or done[j, i]:
                    continue
                if kind == 1:
                    i1 = i
                    while i1 + 1 < nx and own[j, i1 + 1] == 1 and not done[j, i1 + 1]:
                        i1 += 1
                    j1 = j
                    while j1 + 1 < ny and all(own[j1 + 1, k] == 1 and not done[j1 + 1, k] for k in range(i, i1 + 1)):
                        j1 += 1
                    # (a run that is wider than the next row's: only identical extents merge; the rest stay rows)
                else:
                    j1 = j
                    while j1 + 1 < ny and own[j1 + 1, i] == 2 and not done[j1 + 1, i]:
                        j1 += 1
                    i1 = i
                    while i1 + 1 < nx and all(own[k, i1 + 1] == 2 and not done[k, i1 + 1] for k in range(j, j1 + 1)):
                        i1 += 1
                done[j:j1 + 1, i:i1 + 1] = True
                rects.append(("h" if kind == 1 else "v", xs[i], ys[j], xs[i1 + 1], ys[j1 + 1]))
    return th, rects


# -- the bodies ---------------------------------------------------------------

#: a wall direction within this many degrees of an axis is ON the axis (the drawing program's rounding)
AXIS_SNAP_DEG = 0.25
#: two bodies continue one another when their faces agree within this many points and they touch or overlap along the wall
JOIN_FACE_PT = 0.6
JOIN_GAP_PT = 0.6
#: a finish layer lies on a wall's face when its near face is within this many points of the wall's face
LAYER_GAP_PT = 0.5
#: ... and it counts for the wall where it covers at least this share of the wall's length
LAYER_SHARE = 0.3
#: ... up to this many layers each side
LAYER_MAX = 3
#: a legend thickness matches a measured one within this many inches
THICK_MATCH_IN = 0.75
#: a concrete body whose long side is under this many inches is a column / pier, never wall length
COLUMN_MAX_IN = 36.0
#: a body this many thicknesses long or longer is a wall run; a shorter squat concrete block is a pier up to PIER_MAX_IN
WALL_RATIO = 3.0
PIER_MAX_IN = 60.0
#: furring is paint of the framed colour lying on a concrete body's face, no thicker than this
FURRING_MAX_IN = 5.0


def _ang_of(th: float, ax: str) -> float:
    a = (th + (90.0 if ax == "v" else 0.0)) % 180.0
    for t in (0.0, 90.0, 180.0):
        if abs(a - t) < AXIS_SNAP_DEG:
            return 0.0 if t in (0.0, 180.0) else 90.0
    return a


def _corners(th: float, u0, n0, u1, n1):
    return _rot([(u0, n0), (u1, n0), (u1, n1), (u0, n1)], th, back=True)


def _proj(quad, ang: float):
    """(u0, u1, n0, n1): `quad` in the frame whose +u runs along direction `ang` (degrees); n across."""
    if ang in (0.0, 90.0):
        xs = [p[0] for p in quad]
        ys = [p[1] for p in quad]
        return (min(xs), max(xs), min(ys), max(ys)) if ang == 0.0 else (min(ys), max(ys), min(xs), max(xs))
    co, si = math.cos(math.radians(ang)), math.sin(math.radians(ang))
    us = [x * co + y * si for x, y in quad]
    ns = [-x * si + y * co for x, y in quad]
    return min(us), max(us), min(ns), max(ns)


def _unproj(ang: float, u0, u1, n0, n1):
    if ang == 0.0:
        return [(u0, n0), (u1, n0), (u1, n1), (u0, n1)]
    if ang == 90.0:
        return [(n0, u0), (n0, u1), (n1, u1), (n1, u0)]
    co, si = math.cos(math.radians(ang)), math.sin(math.radians(ang))
    return [(u * co - n * si, u * si + n * co) for u, n in ((u0, n0), (u1, n0), (u1, n1), (u0, n1))]


def cut_shapes(shapes: Sequence[Dict[str, Any]], colours: Sequence[Tuple[int, int, int]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """(rects, odd): every shape of `colours` cut into rectangles. A rect: {colour, ang, quad, u0, u1, n0, n1, area, src}.
    `odd`: shapes that are not square in any frame ({colour, poly}): listed, never guessed at."""
    rects, odd = [], []
    want = set(colours)
    for k, s in enumerate(shapes):
        if s["colour"] not in want:
            continue
        core = band_core(s["poly"])
        if core is not None:
            # a band whose end is cut along a square neighbour's faces: one wall, its ends carried on by their paint
            th, (ax, u0, n0, u1, n1), rest = core
            q = _corners(th, u0, n0, u1, n1)
            ang = _ang_of(th, ax)
            pu0, pu1, pn0, pn1 = _proj(q, ang)
            rects.append({"colour": s["colour"], "ang": ang, "quad": q, "u0": pu0, "u1": pu1, "n0": pn0, "n1": pn1,
                          "area": (u1 - u0) * (n1 - n0), "src": k})
            odd += [{"colour": s["colour"], "poly": g} for g in rest]
            continue
        got = cut_rectangles(s["poly"])
        if got is None:
            odd.append({"colour": s["colour"], "poly": s["poly"]})
            continue
        th, rs = got
        for ax, u0, n0, u1, n1 in rs:
            q = _corners(th, u0, n0, u1, n1)
            ang = _ang_of(th, ax)
            if (u1 - u0) * (n1 - n0) < MIN_AREA_PT2:
                continue
            pu0, pu1, pn0, pn1 = _proj(q, ang)
            rects.append({"colour": s["colour"], "ang": ang, "quad": q, "u0": pu0, "u1": pu1, "n0": pn0, "n1": pn1,
                          "area": (u1 - u0) * (n1 - n0), "src": k})
    return rects, odd


def join_bodies(rects: Sequence[Dict[str, Any]]) -> List[List[int]]:
    """Index groups of bodies that continue one another: same direction (within AXIS_SNAP_DEG for the axes, 0.5 degree
    otherwise), same colour, both faces within JOIN_FACE_PT, and touching or overlapping along the wall."""
    n = len(rects)
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    order = sorted(range(n), key=lambda i: (rects[i]["colour"], round(rects[i]["ang"], 0), rects[i]["n0"]))
    by: Dict[Tuple[Any, int], List[int]] = defaultdict(list)
    for i in range(n):
        by[(rects[i]["colour"], int(round(rects[i]["ang"])) % 180)].append(i)
    for (_c, _a), ids in by.items():
        ids.sort(key=lambda i: rects[i]["n0"])
        for x, i in enumerate(ids):
            ri = rects[i]
            for j in ids[x + 1:]:
                rj = rects[j]
                if rj["n0"] - ri["n0"] > JOIN_FACE_PT:
                    break
                if abs(ri["ang"] - rj["ang"]) > 0.5 and not (ri["ang"] in (0.0, 90.0) and rj["ang"] == ri["ang"]):
                    continue
                if abs(ri["n1"] - rj["n1"]) > JOIN_FACE_PT:
                    continue
                if min(ri["u1"], rj["u1"]) - max(ri["u0"], rj["u0"]) >= -JOIN_GAP_PT:
                    parent[find(i)] = find(j)
    groups: Dict[int, List[int]] = defaultdict(list)
    for i in range(n):
        groups[find(i)].append(i)
    return list(groups.values())


# -- the walls ---------------------------------------------------------------

def _union_len(iv: Sequence[Tuple[float, float]]) -> float:
    tot, cur = 0.0, None
    for a, b in sorted(iv):
        if cur is None or a > cur[1]:
            if cur:
                tot += cur[1] - cur[0]
            cur = [a, b]
        else:
            cur[1] = max(cur[1], b)
    if cur:
        tot += cur[1] - cur[0]
    return tot


def _swatch_box(legend: Dict[str, Any]) -> Optional[Tuple[float, float, float, float]]:
    rows = legend.get("rows") or []
    if not rows:
        return None
    return (min(r["x"] for r in rows) - 160.0, min(r["y"] for r in rows) - 40.0,
            max(r["x"] for r in rows) - 4.0, max(r["y"] for r in rows) + 40.0)


def _face_layers(piece: Dict[str, Any], finish: Dict[int, List[Dict[str, Any]]]) -> Tuple[float, float, List[Tuple[float, float, Any]]]:
    """(layer thickness on the low face, on the high face, [(u0, u1, colour)] of the layers used): the finish layers lying
    face to face with this body, outward, up to LAYER_MAX each side, each covering LAYER_SHARE of the body's length."""
    ang = int(round(piece["ang"])) % 180
    cands = [r for k in (ang - 1, ang, ang + 1) for r in finish.get(k % 180, ())
             if abs(r["ang"] - piece["ang"]) <= 0.5 or (r["ang"] == piece["ang"])]
    L = piece["u1"] - piece["u0"]
    out = []
    used = []
    for side in (0, 1):
        edge = piece["n0"] if side == 0 else piece["n1"]
        tot = 0.0
        for _k in range(LAYER_MAX):
            best = None
            for r in cands:
                near = r["n1"] if side == 0 else r["n0"]
                if abs(near - edge) > LAYER_GAP_PT:
                    continue
                ov = min(piece["u1"], r["u1"]) - max(piece["u0"], r["u0"])
                if ov >= LAYER_SHARE * L and (best is None or ov > best[0]):
                    best = (ov, r)
            if best is None:
                break
            r = best[1]
            th = r["n1"] - r["n0"]
            tot += th
            edge = r["n0"] if side == 0 else r["n1"]
            used.append((r["u0"], r["u1"], r["colour"]))
            cands = [c for c in cands if c is not r]
        out.append(tot)
    return out[0], out[1], used


def _under_concrete(shapes: Sequence[Dict[str, Any]], concrete: Sequence[Tuple[int, int, int]]) -> List[Dict[str, Any]]:
    """A concrete body is drawn OVER whatever lies under it: paint of another body drawn before it (the framed wall's yellow
    running on beneath an opaque concrete stretch) is hidden there and is not seen, so the concrete owns the ground. Each
    non-concrete shape loses the area of the stippled concrete shapes drawn after it that overlap it."""
    from shapely.ops import unary_union
    from shapely.strtree import STRtree
    conc = [s for s in shapes if s["colour"] in concrete]
    if not conc:
        return list(shapes)
    tree = STRtree([c["poly"] for c in conc])
    out: List[Dict[str, Any]] = []
    for s in shapes:
        if s["colour"] in concrete:
            out.append(s)
            continue
        over = [conc[i]["poly"] for i in tree.query(s["poly"]) if conc[i].get("z", 0) > s.get("z", 0) and conc[i]["poly"].intersects(s["poly"])]
        if not over:
            out.append(s)
            continue
        rest = s["poly"].difference(unary_union(over))
        geoms = list(rest.geoms) if rest.geom_type in ("MultiPolygon", "GeometryCollection") else [rest]
        for g in geoms:
            if g.geom_type == "Polygon" and not g.is_empty and g.area >= MIN_AREA_PT2:
                out.append(dict(s, poly=g, rect=g.bounds))
    return out


#: a piece beside a stippled body shows that body's hatch when it holds at least this share of the body's marks per area
HATCH_SHARE = 0.5


def _inner_marks(poly, marks: np.ndarray) -> Tuple[int, float]:
    """(stipple marks inside the shape 0.8 pt in from its edge, that inner area)."""
    import shapely
    inner = poly.buffer(-0.8)
    if inner.is_empty or not len(marks):
        return 0, (0.0 if inner.is_empty else inner.area)
    return int(shapely.contains_xy(inner, marks[:, 0], marks[:, 1]).sum()), inner.area


#: a small piece shows the hatch on its own only with at least this many dots (a stray mark or two is none)
DOTS_MIN = 3


def _rects_of(poly) -> List[Tuple[float, float, float, float, float]]:
    """(angle, u0, u1, n0, n1) of every rectangle a body is made of, each along its own run."""
    got = cut_rectangles(poly)
    if got is None:
        return []
    th, rs = got
    out = []
    for ax, u0, n0, u1, n1 in rs:
        ang = _ang_of(th, ax)
        out.append((ang,) + tuple(_proj(_corners(th, u0, n0, u1, n1), ang)))
    return out


def _in_line(poly, band: Tuple[float, float, float, float, float], ppi: float):
    """The piece as a rectangle along the band's wall when it carries that wall on past an opening: square to it, between the
    same two faces, and no farther along than a rule may reach past an opening (LINE_GAP_IN). Else None."""
    ang, u0, u1, n0, n1 = band
    a0, a1, b0, b1 = _proj(list(poly.exterior.coords)[:-1], ang)
    tol = max(0.5, 0.5 * ppi)
    if abs(b0 - n0) > tol or abs(b1 - n1) > tol or max(a0 - u1, u0 - a1) > LINE_GAP_IN * ppi:
        return None
    if poly.area < 0.95 * (a1 - a0) * (b1 - b0):
        return None
    return ang, a0, a1, b0, b1


def along_their_wall(rects: List[Dict[str, Any]], ppi: float) -> List[Dict[str, Any]]:
    """A PIER SHORTER THAN ITS WALL IS THICK IS READ ALONG ITS WALL (2026-12-24): a rectangle drawn across, no longer than
    another wall of its colour is thick and standing between that wall's two faces in its line (_in_line), is that wall's
    pier between two openings, not a wall across it as thick as the pier is wide. A piece that a wall of its own direction
    goes on from at either end is that wall's and is left as it is."""
    from shapely.geometry import Polygon
    out = []
    for r in rects:
        t, L = r["n1"] - r["n0"], r["u1"] - r["u0"]
        best = None
        if L < 2.0 * t:
            for b in rects:
                if (b is r or b["colour"] != r["colour"] or abs(abs(b["ang"] - r["ang"]) - 90.0) > 0.5
                        or b["u1"] - b["u0"] < 2.0 * (b["n1"] - b["n0"]) or t > L + 0.5):
                    continue
                got = _in_line(Polygon(r["quad"]), (b["ang"], b["u0"], b["u1"], b["n0"], b["n1"]), ppi)
                if got and (best is None or b["u1"] - b["u0"] > best[0]):
                    best = (b["u1"] - b["u0"], got)
        if best and not any(o is not r and o["colour"] == r["colour"] and abs(o["ang"] - r["ang"]) <= 0.5
                            and min(o["n1"], r["n1"]) - max(o["n0"], r["n0"]) >= 0.5 * t
                            and (abs(o["u0"] - r["u1"]) <= LAYER_GAP_PT or abs(o["u1"] - r["u0"]) <= LAYER_GAP_PT) for o in rects):
            ang, u0, u1, n0, n1 = best[1]
            r = dict(r, ang=ang, u0=u0, u1=u1, n0=n0, n1=n1)
        out.append(r)
    return out


def _too_small_for_the_hatch(shapes: Sequence[Dict[str, Any]], concrete: Sequence[Tuple[int, int, int]],
                             marks: np.ndarray, ppi: float) -> List[Dict[str, Any]]:
    """The shapes that are wall paint by their fill: every shape of a non-concrete colour; a concrete-coloured shape that
    carries the stipple (_stippled); and a concrete-coloured shape that touches a stippled body of its own colour (a jamb's
    return filled as a piece of its own) and either is TOO SMALL TO SHOW THE HATCH (at that body's own density of marks it
    would hold fewer than STIPPLE_MARKS) or SHOWS IT (its own marks are at least HATCH_SHARE of that body's density): it
    takes the kind of the body it belongs to. The same holds for a piece that touches none and STANDS IN LINE with one, as
    thick as it, past an opening (2026-12-24: the pier between two doors, _in_line), and for a small piece that shows its own
    dots as close together as the drawing's hatched bodies do: how many dots a piece holds says how big it is, never what it
    is. A concrete-coloured shape that is none of these (a table's header cell), or is big enough to show the hatch and does
    not, is not wall paint."""
    from shapely.strtree import STRtree
    conc = set(concrete)
    keep, doubt, hatched = [], [], []
    for s in shapes:
        if s["colour"] not in conc:
            keep.append(s)
        elif _stippled(s["poly"], marks):
            keep.append(s)
            hatched.append(s)
        else:
            doubt.append(s)
    if not doubt or not hatched:
        return keep
    tree = STRtree([h["poly"] for h in hatched])
    dens: Dict[int, float] = {}
    took = set()
    for s in doubt:
        n_in, a_in = _inner_marks(s["poly"], marks)
        for k in tree.query(s["poly"].buffer(LAYER_GAP_PT)):
            h = hatched[k]
            if h["colour"] != s["colour"] or h["poly"].distance(s["poly"]) > LAYER_GAP_PT:
                continue
            if k not in dens:
                n_h, a_h = _inner_marks(h["poly"], marks)
                dens[k] = n_h / a_h if a_h > 0 else 0.0
            if dens[k] * a_in < STIPPLE_MARKS or n_in >= HATCH_SHARE * dens[k] * a_in:
                took.add(id(s))
                break
    own = set()
    if len(took) < len(doubt):
        mine = [(_inner_marks(h["poly"], marks), h) for h in hatched]
        typical = float(np.median([n / a for (n, a), _h in mine if a > 0] or [0.0]))
        bands = [(h["colour"], r, n / a) for (n, a), h in mine if a > 0 for r in _rects_of(h["poly"])]
        left = [s for s in doubt if id(s) not in took]
        for s in left:
            n_in, a_in = _inner_marks(s["poly"], marks)
            if n_in >= DOTS_MIN and n_in >= HATCH_SHARE * typical * a_in:
                own.add(id(s))
        grow = True
        while grow:                       # (a pier in line with a pier in line with the wall)
            grow = False
            for s in left:
                if id(s) in took or id(s) in own:
                    continue
                n_in, a_in = _inner_marks(s["poly"], marks)
                for col, r, d in bands:
                    got = _in_line(s["poly"], r, ppi) if col == s["colour"] else None
                    if got and (d * a_in < STIPPLE_MARKS or n_in >= HATCH_SHARE * d * a_in):
                        took.add(id(s))
                        bands.append((col, got, d))
                        grow = True
                        break
    kept = {id(s) for s in keep} | own
    return [dict(s, hatch_of_neighbour=True) if id(s) in took else s for s in shapes if id(s) in kept or id(s) in took]


def trace(page, bbox: Sequence[float], ppi: float, paint: Dict[str, Any], shapes: Sequence[Dict[str, Any]],
          legend: Dict[str, Any], viewport: str = "") -> Dict[str, Any]:
    """Every body of wall paint inside `bbox` as walls: {"walls", "furring", "columns", "leftovers", "paint_pt2",
    "owned_pt2", "finish_pt2", "chases"}. See the module note. `walls` are plan_walls-shaped dicts (status UNTYPED here:
    the caller attaches tags and the legend's types and marks the walls in doubt)."""
    swatch = _swatch_box(legend)
    inside = []
    for s in shapes:
        r = s["rect"]
        cx, cy = (r[0] + r[2]) / 2, (r[1] + r[3]) / 2
        if not (bbox[0] <= cx <= bbox[2] and bbox[1] <= cy <= bbox[3]):
            continue
        if swatch and swatch[0] <= cx <= swatch[2] and swatch[1] <= cy <= swatch[3]:
            continue
        inside.append(s)
    # (a concrete colour is wall paint only where it carries the stipple: the same grey fills a table's header cells)
    marks = stipple_marks(page)
    every = inside
    inside = _too_small_for_the_hatch(inside, paint["concrete"], marks, ppi)
    # ... and what is left out that has a wall's form is named with its feet, wherever it stands, never dropped (2026-12-24)
    kept_ = {id(s["poly"]) for s in inside}
    undotted = []
    for c_ in sorted(paint["concrete"]):
        for g in wall_form_bodies([s["poly"] for s in every if s["colour"] == c_ and id(s["poly"]) not in kept_], ppi, THICK_MAX_IN + 2.0):
            undotted.append({"poly": g, "colour": c_})
    inside = _under_concrete(inside, paint["concrete"])
    core = sorted(paint["core"])
    finish = sorted(paint["finish"])
    crects, odd = cut_shapes(inside, core)
    crects = along_their_wall(crects, ppi)
    frects, _fodd = cut_shapes(inside, finish)
    fmax = paint.get("finish_max_in") or {}
    frects = [r for r in frects if (r["n1"] - r["n0"]) <= fmax.get(r["colour"], 1e9) * ppi]
    fby: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
    for r in frects:
        fby[int(round(r["ang"])) % 180].append(r)
    groups = join_bodies(crects)
    concrete_c = paint["concrete"]
    runs = []
    for g in groups:
        rs = [crects[i] for i in g]
        ang = rs[0]["ang"]
        # the run's faces: the thickness-weighted mean of its pieces' (they agree within JOIN_FACE_PT)
        n0 = float(np.mean([r["n0"] for r in rs]))
        n1 = float(np.mean([r["n1"] for r in rs]))
        pieces = []
        for r in rs:
            l0, l1, used = _face_layers(r, fby)
            pieces.append({"u0": r["u0"], "u1": r["u1"], "n0": r["n0"], "n1": r["n1"], "l0": l0, "l1": l1, "layers": used,
                           "area": r["area"]})
        runs.append({"ang": ang, "colour": rs[0]["colour"], "concrete": rs[0]["colour"] in concrete_c, "n0": n0, "n1": n1,
                     "pieces": pieces, "area": sum(r["area"] for r in rs),
                     # (paint kept only because the hatched body it touches is concrete: _too_small_for_the_hatch)
                     "borrowed_hatch": all(inside[r["src"]].get("hatch_of_neighbour") for r in rs),
                     "u0": min(r["u0"] for r in rs), "u1": max(r["u1"] for r in rs)})
    # A framed strip thinner than SLIVER_IN against, or inside, a thicker framed body is a LAYER of that body's section (the
    # exterior wall's 0.5 in strip, a drawn edge), never a wall of its own: its thickness goes to the body it lies on.
    slivers = [r for r in runs if not r["concrete"] and _is_sliver(r, runs, ppi)]
    if slivers:
        sl_ids = {id(r) for r in slivers}
        runs = [r for r in runs if id(r) not in sl_ids]
        for r in slivers:
            for p_ in r["pieces"]:
                fby[int(round(r["ang"])) % 180].append({"ang": r["ang"], "colour": r["colour"], "u0": p_["u0"], "u1": p_["u1"],
                                                        "n0": p_["n0"], "n1": p_["n1"], "area": p_["area"]})
        for r in runs:
            for p_ in r["pieces"]:
                l0, l1, used = _face_layers({"ang": r["ang"], "u0": p_["u0"], "u1": p_["u1"], "n0": p_["n0"], "n1": p_["n1"]}, fby)
                p_["l0"], p_["l1"], p_["layers"] = l0, l1, used
    return {"runs": runs, "odd": odd, "undotted": undotted, "crects": crects, "frects": frects, "inside": inside, "slivers": slivers}


# -- classify the runs --------------------------------------------------------

def _run_thick_pt(run) -> Tuple[float, float]:
    """(body thickness, thickness with finish layers) in points, length-weighted."""
    ps = run["pieces"]
    tot = sum(p["u1"] - p["u0"] for p in ps) or 1.0
    body = sum((p["n1"] - p["n0"]) * (p["u1"] - p["u0"]) for p in ps) / tot
    full = sum((p["n1"] - p["n0"] + p["l0"] + p["l1"]) * (p["u1"] - p["u0"]) for p in ps) / tot
    return body, full


def _poly_of(run, piece, with_layers: bool = True):
    from shapely.geometry import Polygon
    n0 = piece["n0"] - (piece["l0"] if with_layers else 0.0)
    n1 = piece["n1"] + (piece["l1"] if with_layers else 0.0)
    return Polygon(_unproj(run["ang"], piece["u0"], piece["u1"], n0, n1))


def _lies_on(a_run, a_piece, b_run, b_piece) -> bool:
    """True when `a_piece` lies face to face on `b_piece` (same direction, a face of one on a face of the other, and the
    pieces overlap along at least LAYER_SHARE of a's length)."""
    if abs(a_run["ang"] - b_run["ang"]) > 0.5:
        return False
    ov = min(a_piece["u1"], b_piece["u1"]) - max(a_piece["u0"], b_piece["u0"])
    if ov < LAYER_SHARE * (a_piece["u1"] - a_piece["u0"]):
        return False
    return (abs(a_piece["n0"] - b_piece["n1"]) <= LAYER_GAP_PT or abs(a_piece["n1"] - b_piece["n0"]) <= LAYER_GAP_PT)


#: BOARD ON A COLUMN (ruling 2026-12-22): a strip on a column's face is board - the column's wrap - only when it is at least
#: this thick at the drawing's verified scale. The thinnest gypsum board sold is 1/2 in (1/4 in and 3/8 in are bending and
#: patch boards, never a column wrap); a thinner strip on a face is a window or railing frame's edge, a jamb shim or a pen
#: line: neither wrap nor wall. It is counted on the column ("K short pieces on faces not read as board").
BOARD_MIN_IN = 0.5
#: what the measured thickness of a painted strip may fall short of its drawn thickness: a fill is vector geometry,
#: measured exactly up to the file's coordinate rounding - no pen width enters it (the outline pen is a stroke, not fill)
BOARD_TOL_PT = 0.05
#: ... and at most this thick (ruling 2026-12-22: two layers of 5/8 in board). A thicker piece on a column's face is framing
#: or fill (studs, a filler at a window jamb): not wrap, and it COVERS that stretch of the face, so the stretch is not exposed
#: either. It is MEASURED and goes to exactly one place (face_pieces_of): part of a counted wall, furring, or refused.
BOARD_MAX_IN = 1.25

#: WHAT BECOMES OF A PIECE ON A COLUMN'S FACE (ruling 2026-12-22, corrected: NO SILENT UNDERCOUNT): every painted piece lying
#: along a column's face ends as exactly one of these (face_pieces_of), and their lengths add up to the painted length.
FACE_WRAP = "board wrap"                 # board 1/2 in to 1-1/4 in: the column's wrap (sheetrock)
FACE_SHORT = "short piece"               # thinner than any board: out of the quantities, its length printed beside its count
FACE_WALL = "part of a counted wall"     # a wall's own paint, or a piece that continues a counted wall's line
FACE_FURRING = "furring"                 # thicker than board, no wall's: "Furring on columns, type not shown"
FACE_REFUSED = "refused"                 # its thickness or length cannot be measured, or it is not accounted: named
# (ruling 2026-12-22, P1-2) it continues the lines of walls of DIFFERENT types: neither gets it; its own line in the takeoff
FACE_UNPROVEN = "wall beside a column, type not proven"
FACE_OUTCOMES = (FACE_WRAP, FACE_SHORT, FACE_WALL, FACE_FURRING, FACE_REFUSED, FACE_UNPROVEN)
#: two walls are the SAME TYPE for a piece they both continue when they are the same kind, have the same type (or neither has
#: one) and measure the same thickness to this (inches)
SAME_TYPE_THICK_IN = 0.25


def is_board(r: Dict[str, Any], ppi: float) -> bool:
    """A framed run thick enough to be board (BOARD_MIN_IN at the scale, less BOARD_TOL_PT)."""
    return _run_thick_pt(r)[0] >= BOARD_MIN_IN * ppi - BOARD_TOL_PT


def is_thicker_than_board(r: Dict[str, Any], ppi: float) -> bool:
    """A framed run thicker than any board wrap (BOARD_MAX_IN at the scale, plus BOARD_TOL_PT)."""
    return _run_thick_pt(r)[0] > BOARD_MAX_IN * ppi + BOARD_TOL_PT


def _on_a_column_face(r: Dict[str, Any], c: Dict[str, Any], ppi: float) -> bool:
    """Board run `r` lies on ANY face of column body `c` (review of #1134, 2026-12-22): it runs along that face (within
    0.5 degree of the face's own direction - a column's end faces run square to its long sides), touches it from outside
    (within LAYER_GAP_PT), overlaps it along at least LAYER_SHARE of the board's length, and does not run on past either
    corner by more than a furring's thickness. The column's frame and the board's are the faces' frame, nothing else."""
    u0, u1, n0, n1 = column_body(c)
    cq = _unproj(c["ang"], u0, u1, n0, n1)
    rq = [q for p in r["pieces"] for q in _unproj(r["ang"], p["u0"], p["u1"], p["n0"], p["n1"])]
    reach = FURRING_MAX_IN * ppi
    for turn in (0.0, 90.0):
        fa = (c["ang"] + turn) % 180.0
        d = abs((r["ang"] - fa + 90.0) % 180.0 - 90.0)
        if d > 0.5:
            continue
        cu0, cu1, cn0, cn1 = _proj(cq, fa)
        ru0, ru1, rn0, rn1 = _proj(rq, fa)
        if not (abs(rn0 - cn1) <= LAYER_GAP_PT or abs(rn1 - cn0) <= LAYER_GAP_PT):
            continue
        if min(ru1, cu1) - max(ru0, cu0) < LAYER_SHARE * (ru1 - ru0):
            continue
        if ru0 >= cu0 - reach and ru1 <= cu1 + reach:
            return True
    return False


#: a painted strip thinner than this (framed) / this (concrete) lying against, or inside, another painted body of its family
#: is a SLIVER of that body's paint (a drawn edge of the wall's own shape), not a wall and not a column
SLIVER_IN = 2.0
SLIVER_CONCRETE_IN = 3.0


def _beside(a, b) -> bool:
    """Run `a` lies against or inside run `b`: the same direction, across-faces within LAYER_GAP_PT of touching or overlapping,
    and at least half of a's length alongside b."""
    if abs(a["ang"] - b["ang"]) > 0.5:
        return False
    if a["n1"] < b["n0"] - LAYER_GAP_PT or a["n0"] > b["n1"] + LAYER_GAP_PT:
        return False
    ov = min(a["u1"], b["u1"]) - max(a["u0"], b["u0"])
    return ov >= 0.5 * (a["u1"] - a["u0"])


def _is_sliver(r, runs, ppi: float) -> bool:
    body, full = _run_thick_pt(r)
    lim = SLIVER_CONCRETE_IN if r["concrete"] else SLIVER_IN
    if body / ppi >= lim:
        return False
    # (the other body has to be a real one: thicker than the sliver, of the same family)
    for o in runs:
        if o is r or o["concrete"] != r["concrete"]:
            continue
        if _run_thick_pt(o)[0] <= body:
            continue
        if _beside(r, o):
            return True
    return False


def _stack_layers(runs: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """LAYERS OF ONE BODY, ONE RULE FOR EVERY KIND: two runs of one family (concrete with concrete, framed with framed) and
    one direction whose faces TOUCH (within LAYER_GAP_PT), that lie face to face along at least half the shorter one, and
    whose two ends each agree (within the pair's total thickness) are one body: one
    run of the summed thickness from the first end to the last. A 10 in concrete wall filled as 6.9 in + 3.1 in, a jamb
    stub drawn as two 3 in strips: each is ONE wall. No legend thickness is asked and no total is required, a stub's too.
    A column beside a wall (its ends far from the wall's), a strip that runs on past the other (_stack_strips decides those)
    and two bodies with a drawn gap between them are never joined here."""
    out = list(runs)
    merged_any = True
    while merged_any:
        merged_any = False
        for i, a in enumerate(out):
            for j, b in enumerate(out):
                if i == j or a["concrete"] != b["concrete"] or abs(a["ang"] - b["ang"]) > 0.5 or abs(a["n1"] - b["n0"]) > LAYER_GAP_PT:
                    continue
                T_ = (b["n1"] - a["n0"])
                short = min(a["u1"] - a["u0"], b["u1"] - b["u0"])
                if abs(a["u0"] - b["u0"]) > T_ or abs(a["u1"] - b["u1"]) > T_:
                    continue
                if min(a["u1"], b["u1"]) - max(a["u0"], b["u0"]) < 0.5 * short:
                    continue
                u0, u1 = min(a["u0"], b["u0"]), max(a["u1"], b["u1"])
                pa = min(a["pieces"], key=lambda p_: p_["u0"])
                pb = min(b["pieces"], key=lambda p_: p_["u0"])
                merged = {"ang": a["ang"], "colour": a["colour"], "concrete": a["concrete"], "n0": a["n0"], "n1": b["n1"],
                          "pieces": [{"u0": u0, "u1": u1, "n0": a["n0"], "n1": b["n1"],
                                      "l0": max(p_["l0"] for p_ in a["pieces"]), "l1": max(p_["l1"] for p_ in b["pieces"]),
                                      "layers": pa["layers"] + pb["layers"], "area": a["area"] + b["area"]}],
                          "area": a["area"] + b["area"], "u0": u0, "u1": u1,
                          "layers_of_one_body": a.get("layers_of_one_body", 1) + b.get("layers_of_one_body", 1)}
                out = [x for k, x in enumerate(out) if k not in (i, j)] + [merged]
                merged_any = True
                break
            if merged_any:
                break
    return out


def _leader_tag_in(run: Dict[str, Any], tags: Sequence[Dict[str, Any]], legend: Optional[Dict[str, Any]],
                   paint: Optional[Dict[str, Any]] = None) -> Optional[str]:
    """The text of a WALL-TYPE tag of the legend, of a type the legend paints as CONCRETE, whose leader ENDS INSIDE this
    body (its own paint, finish layers not counted), else None. A leader that stops short of it, crosses it and goes on, a
    tag the legend does not list, or a FRAMED type's tag (a leader to the framed wall that runs into the column, landing
    on the column: Baily's W1 and P2 tags) is not."""
    from shapely.geometry import Point
    known = {norm_tag_text(k) for k in ((legend or {}).get("by_tag") or {})}
    conc = {norm_tag_text(p_["tag"]) for p_ in sample_patterns(paint) if p_["kind"] == "concrete"} if paint else set()
    known &= conc
    if not known:
        return None
    polys = [_poly_of(run, p, with_layers=False) for p in run["pieces"]]
    for t in tags:
        if norm_tag_text(t.get("text")) not in known:
            continue
        # every leader of the tag (a tag with several leaders, walls_its_leaders_reach)
        for ld in ([t["leader"]] if t.get("leader") else []) + list(t.get("others") or []):
            end = Point(float(ld[2]), float(ld[3]))
            if any(pg.covers(end) for pg in polys):
                return norm_tag_text(t.get("text"))
    return None


def _return_of(c: Dict[str, Any], walls: Sequence[Dict[str, Any]], ppi: float) -> Optional[Dict[str, Any]]:
    """A RETURN: a short concrete body lying on a concrete wall's face, flush with that wall's END, as wide along the wall as
    the wall is thick and standing off the face no farther than the wall is thick, is the wall turning the corner (a jamb's
    return), not a column. -> the return as a run of its own running ACROSS the wall (its length is how far it stands off
    the wall's face; its thickness is the wall's), or None. A body that stands off farther (a 12 x 24 in body at the end of
    a 12 in wall) may as well be a column set at the wall's end: it stays a column, and the column line shows it."""
    pts = [q for p in c["pieces"] for q in _unproj(c["ang"], p["u0"], p["u1"], p["n0"], p["n1"])]
    for w in walls:
        if w.get("return_of") is not None:
            continue
        d = (c["ang"] - w["ang"]) % 90.0
        if min(d, 90.0 - d) > 0.5:
            continue
        u0, u1, n0, n1 = _proj(pts, w["ang"])
        if abs((u1 - u0) - (w["n1"] - w["n0"])) > THICK_MATCH_IN * ppi:
            continue
        if not (abs(n1 - w["n0"]) <= LAYER_GAP_PT or abs(n0 - w["n1"]) <= LAYER_GAP_PT):
            continue
        if (n1 - n0) > (w["n1"] - w["n0"]) + THICK_MATCH_IN * ppi:
            continue
        if not (abs(u0 - w["u0"]) <= LAYER_GAP_PT or abs(u1 - w["u1"]) <= LAYER_GAP_PT):
            continue
        ang = 90.0 if w["ang"] == 0.0 else 0.0 if w["ang"] == 90.0 else (w["ang"] + 90.0) % 180.0
        pu0, pu1, pn0, pn1 = _proj(pts, ang)
        return {"ang": ang, "colour": c["colour"], "concrete": True, "n0": pn0, "n1": pn1, "u0": pu0, "u1": pu1,
                "pieces": [{"u0": pu0, "u1": pu1, "n0": pn0, "n1": pn1, "l0": 0.0, "l1": 0.0, "layers": [], "area": c["area"]}],
                "area": c["area"], "return_of": w}
    return None


def _continue_wall(c: Dict[str, Any], walls: Sequence[Dict[str, Any]]) -> bool:
    """A short concrete body flush with BOTH faces of a concrete wall and touching its end continues that wall (a square
    filled as a piece of its own at the wall's end: its cut may have turned it either way, so join_bodies did not join it).
    The wall is lengthened by it, in place. -> True when it did."""
    pts = [q for p in c["pieces"] for q in _unproj(c["ang"], p["u0"], p["u1"], p["n0"], p["n1"])]
    for w in walls:
        if w.get("return_of") is not None:
            continue
        d = (c["ang"] - w["ang"]) % 90.0
        if min(d, 90.0 - d) > 0.5:
            continue
        u0, u1, n0, n1 = _proj(pts, w["ang"])
        if abs(n0 - w["n0"]) > JOIN_FACE_PT or abs(n1 - w["n1"]) > JOIN_FACE_PT:
            continue
        if not (abs(u0 - w["u1"]) <= JOIN_GAP_PT or abs(u1 - w["u0"]) <= JOIN_GAP_PT):
            continue
        w["pieces"].append({"u0": u0, "u1": u1, "n0": w["n0"], "n1": w["n1"], "l0": 0.0, "l1": 0.0, "layers": [],
                            "area": c["area"]})
        w["u0"], w["u1"] = min(w["u0"], u0), max(w["u1"], u1)
        w["area"] = w["area"] + c["area"]
        return True
    return False


#: two column bodies that touch are ONE column when together they fill at least this share of the rectangle holding both
COLUMN_FILL = 0.9


def _square_to(a: float, b: float) -> bool:
    """Two directions that agree or are square to each other (within 0.5 degree)."""
    d = (a - b) % 90.0
    return min(d, 90.0 - d) <= 0.5


def _reframe(p: Dict[str, Any], ang_from: float, ang_to: float) -> Dict[str, Any]:
    """A piece of a run at `ang_from` in the frame of `ang_to`; its finish layers are dropped when the frame turns."""
    if abs(ang_from - ang_to) <= 0.5:
        return dict(p)
    u0, u1, n0, n1 = _proj(_unproj(ang_from, p["u0"], p["u1"], p["n0"], p["n1"]), ang_to)
    return dict(p, u0=u0, u1=u1, n0=n0, n1=n1, l0=0.0, l1=0.0)


def _one_column(cols: List[Dict[str, Any]], ppi: float) -> List[Dict[str, Any]]:
    """A COLUMN FILLED AS TWO BODIES IS ONE COLUMN: two column bodies, square to one another, that touch or overlap and that
    together fill COLUMN_FILL of the rectangle holding both (in the bigger one's frame), that rectangle still column-sized
    (its long side under COLUMN_MAX_IN), are one column, sized by that rectangle. A 12 x 24 in column filled as a 12 x 14.5
    and a 9.5 x 10 end to end is one 12 x 24.5 column; a 3.8 x 7.4 fill lying inside a column's corner is that column's
    paint. A short body beside a column that leaves much of the rectangle empty (an L of two bodies) is not joined."""
    from shapely.geometry import Polygon
    out = list(cols)
    merged_any = True
    while merged_any:
        merged_any = False
        for i in range(len(out)):
            for j in range(len(out)):
                a, b = out[i], out[j]
                if i == j or not _square_to(a["ang"], b["ang"]) or a["area"] < b["area"]:
                    continue
                pa, pb = Polygon(_unproj(a["ang"], *column_body(a))), Polygon(_unproj(b["ang"], *column_body(b)))
                if pa.distance(pb) > JOIN_GAP_PT:
                    continue
                pieces = list(a["pieces"]) + [_reframe(p, b["ang"], a["ang"]) for p in b["pieces"]]
                u0, u1 = min(p["u0"] for p in pieces), max(p["u1"] for p in pieces)
                n0, n1 = min(p["n0"] for p in pieces), max(p["n1"] for p in pieces)
                if max(u1 - u0, n1 - n0) / ppi >= COLUMN_MAX_IN:
                    continue
                if pa.union(pb).area < COLUMN_FILL * (u1 - u0) * (n1 - n0):
                    continue
                m = dict(a, pieces=pieces, u0=u0, u1=u1, n0=n0, n1=n1, area=a["area"] + b["area"],
                         bodies_of_one_column=a.get("bodies_of_one_column", 1) + b.get("bodies_of_one_column", 1))
                out = [x for k, x in enumerate(out) if k not in (i, j)] + [m]
                merged_any = True
                break
            if merged_any:
                break
    return out


def classify(tr: Dict[str, Any], paint: Dict[str, Any], ppi: float, tags: Sequence[Dict[str, Any]] = (),
             legend: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Sort the runs: {"walls": [run], "furring": [run], "columns": [run], "chases": [(run, run)], "fields": [run],
    "wraps": [run]}.
    COLUMN: a concrete body shorter than COLUMN_MAX_IN, or squat (under WALL_RATIO thicknesses) up to PIER_MAX_IN - unless
    the leader of a tag of a CONCRETE wall type ENDS INSIDE it (a short concrete wall the architect tagged), or it is a RETURN of a
    concrete wall (_return_of). FURRING: a framed body no thicker than FURRING_MAX_IN lying face to face on a concrete body
    and running on past it if that body is a column; board on a column's face that does NOT run on past the column is the
    column's WRAP (on the column's line, not a furring wall). CHASE: two thin framed bodies, parallel, overlapping, whose
    outer faces are a chase type's thickness apart (the unpainted section between them is the chase)."""
    runs = _stack_layers(tr["runs"])
    cols, conc, fields, framed = [], [], [], []
    slivers = list(tr.get("slivers", ()))
    for r in runs:
        if r["concrete"] and (_is_sliver(r, runs, ppi) or (r.get("borrowed_hatch") and _run_thick_pt(r)[0] / ppi < SLIVER_CONCRETE_IN)):
            # (a thin piece that is concrete only by the hatched body it touches is an edge of that body's paint, never a
            # column of its own)
            slivers.append(r)
            continue
        body, full = _run_thick_pt(r)
        L_in = (r["u1"] - r["u0"]) / ppi
        t_in = body / ppi
        if r["concrete"]:
            if (L_in < COLUMN_MAX_IN or (L_in < WALL_RATIO * t_in and L_in <= PIER_MAX_IN)) and min(t_in, L_in) < SLIVER_CONCRETE_IN:
                # a short concrete piece thinner than any concrete wall (either way round: a cut can leave a piece's short
                # side along its run): an edge of some body's paint, never a column
                slivers.append(r)
            elif L_in < COLUMN_MAX_IN or (L_in < WALL_RATIO * t_in and L_in <= PIER_MAX_IN):
                cols.append(r)
            elif L_in < WALL_RATIO * t_in:
                fields.append(r)
            else:
                conc.append(r)
        else:
            framed.append(r)
    # a short concrete body a concrete wall type's tag leader ends inside is a WALL the architect tagged
    keep = []
    for c in cols:
        t_ = _leader_tag_in(c, tags, legend, paint) if tags else None
        if t_:
            c["tagged_wall"] = t_
            conc.append(c)
        else:
            keep.append(c)
    # a short concrete body that is a concrete wall's return is that wall turning the corner
    cols = []
    for c in keep:
        if _continue_wall(c, conc):
            continue
        ret = _return_of(c, conc, ppi)
        if ret is not None:
            conc.append(ret)
        else:
            cols.append(c)
    cols = _one_column(cols, ppi)
    # furring, and a column's wrap
    furring, rest, wraps, face_strips, face_framed = [], [], [], [], []
    cc = conc + cols
    col_ids = {id(c) for c in cols}
    for r in framed:
        body, _full = _run_thick_pt(r)
        on = None
        if body / ppi <= FURRING_MAX_IN:
            # board on any face of a column, at that face's angle, is its wrap (an end face runs square to the long sides)
            on = next((c for c in cols if _on_a_column_face(r, c, ppi)), None)
            if on is None:
                for c in cc:
                    if any(_lies_on(r, p, c, q) for p in r["pieces"] for q in c["pieces"]):
                        on = c
                        break
        if on is not None and id(on) in col_ids and (_on_a_column_face(r, on, ppi) or (
                r["u0"] >= on["u0"] - FURRING_MAX_IN * ppi and r["u1"] <= on["u1"] + FURRING_MAX_IN * ppi)) \
                and not is_board(r, ppi):
            # a strip on a column's face thinner than any board: neither wrap nor wall, counted on the column
            r["face_strip_of"] = on
            on.setdefault("face_strips", []).append(r)
            face_strips.append(r)
        elif on is not None and id(on) in col_ids and (_on_a_column_face(r, on, ppi) or (
                r["u0"] >= on["u0"] - FURRING_MAX_IN * ppi and r["u1"] <= on["u1"] + FURRING_MAX_IN * ppi)) \
                and is_thicker_than_board(r, ppi):
            # framing or fill on a column's face, thicker than any board: not wrap, not wall; it covers the face there
            r["face_framed_of"] = on
            on.setdefault("face_framed", []).append(r)
            face_framed.append(r)
        elif on is not None and id(on) in col_ids and (_on_a_column_face(r, on, ppi) or (
                r["u0"] >= on["u0"] - FURRING_MAX_IN * ppi and r["u1"] <= on["u1"] + FURRING_MAX_IN * ppi)):
            # board on a column face that does not run on past the column (its corner wraps by no more than a furring's
            # thickness): the column's wrap
            r["wrap_of"] = on
            on.setdefault("wraps", []).append(r)
            wraps.append(r)
        elif on is not None:
            r["furring_of"] = on
            furring.append(r)
        else:
            rest.append(r)
    # chases: every pair of thin framed skins that face one another across a chase's thickness is a chase over their OVERLAP.
    # A skin may face several (a crossing wall cuts one skin into runs, the other skin runs on), so every pair counts; what
    # stays of a skin outside all of its overlaps is kept as a skin of its own (a tail), never dropped.
    chases, used = [], set()
    cover: Dict[int, List[Tuple[float, float]]] = defaultdict(list)
    ch = paint.get("chases") or []
    if ch:
        for i, a in enumerate(rest):
            if a["concrete"] or _run_thick_pt(a)[1] / ppi > 3.5:
                continue
            for j in range(i + 1, len(rest)):
                b = rest[j]
                if b["concrete"] or abs(a["ang"] - b["ang"]) > 0.5 or _run_thick_pt(b)[1] / ppi > 3.5:
                    continue
                lo = min(a["n0"], b["n0"])
                hi = max(a["n1"], b["n1"])
                ov0, ov1 = max(a["u0"], b["u0"]), min(a["u1"], b["u1"])
                ov = ov1 - ov0
                if ov <= 0 or ov < 0.5 * min(a["u1"] - a["u0"], b["u1"] - b["u0"]):
                    continue
                outer = (hi - lo) / ppi
                # finish layers outside count as part of the chase's section
                outer_full = outer + (a["pieces"][0]["l0"] if a["n0"] <= b["n0"] else b["pieces"][0]["l0"]) / ppi \
                    + (a["pieces"][0]["l1"] if a["n1"] >= b["n1"] else b["pieces"][0]["l1"]) / ppi
                if any(abs(outer_full - c["thickness_in"]) <= CHASE_OUTER_IN for c in ch):
                    chases.append((a, b))
                    used.update((i, j))
                    cover[i].append((ov0, ov1))
                    cover[j].append((ov0, ov1))
    tails, absorbed = [], []
    for k in sorted(used):
        r = rest[k]
        iv = sorted(cover[k])
        lo_ = r["u0"]
        gaps = []
        for a0, a1 in iv:
            if a0 - lo_ > 0.5:
                gaps.append((lo_, a0))
            lo_ = max(lo_, a1)
        if r["u1"] - lo_ > 0.5:
            gaps.append((lo_, r["u1"]))
        for g0, g1 in gaps:
            if (g1 - g0) / ppi <= CHASE_TAIL_IN:
                # a corner (the cross wall's body, a fixture wall) hides this much of the other skin: the chase runs on under
                # it and the bit is no wall of its own: it adds no length
                absorbed.append(dict(r, u0=g0, u1=g1))
                continue
            t_ = dict(r)
            t_["pieces"] = [dict(p_, u0=max(p_["u0"], g0), u1=min(p_["u1"], g1)) for p_ in r["pieces"]
                            if min(p_["u1"], g1) - max(p_["u0"], g0) > 0.5]
            if t_["pieces"]:
                t_["u0"], t_["u1"] = g0, g1
                t_["tail_of_chase"] = True
                tails.append(t_)
    walls = [r for k, r in enumerate(rest) if k not in used] + tails
    walls = _stack_strips(walls, paint, ppi)
    return {"walls": walls, "furring": furring, "columns": cols, "chases": chases, "fields": fields, "concrete": conc,
            "slivers": slivers, "chase_tails": absorbed, "wraps": wraps, "face_strips": face_strips,
            "face_framed": face_framed, "framed_runs": framed, "rest_runs": rest}


def _stack_strips(walls: List[Dict[str, Any]], paint: Dict[str, Any], ppi: float) -> List[Dict[str, Any]]:
    """An outside wall is drawn as strips of framed paint lying face to face (Baily's 12 in wall: an 8.5 in body and a 3.5 in
    strip). Two framed strips whose faces touch, along nearly the same length, are ONE wall when together they are a
    thickness of 10 in or more that the legend draws and neither is. The overlap is the wall; a tail of the longer strip
    stays a wall of its own."""
    legend_t = [sm["thickness_in"] for sm in paint["samples"] if sm.get("thickness_in")]
    out = list(walls)
    done = True
    while done:
        done = False
        for i, a in enumerate(out):
            for j, b in enumerate(out):
                if i == j or abs(a["ang"] - b["ang"]) > 0.5 or abs(a["n1"] - b["n0"]) > LAYER_GAP_PT or a["concrete"] or b["concrete"]:
                    continue
                ov0, ov1 = max(a["u0"], b["u0"]), min(a["u1"], b["u1"])
                La, Lb = a["u1"] - a["u0"], b["u1"] - b["u0"]
                if ov1 - ov0 < 0.9 * min(La, Lb):
                    continue
                ta, tb = _run_thick_pt(a)[1], _run_thick_pt(b)[1]
                tot = (ta + tb) / ppi
                if tot < 10.0 or not any(abs(tot - x) <= THICK_MATCH_IN for x in legend_t):
                    continue
                # (two strips whose faces TOUCH and whose total is a thickness the legend draws are one wall over their overlap, whatever
                # thickness each has: a body stepped at an opening or a column gives strips that are each a legend thickness by chance.
                # Two walls with a drawn gap between them never reach here: LAYER_GAP_PT above.)
                pa = a["pieces"][0]
                pb = b["pieces"][0]
                merged = {"ang": a["ang"], "colour": a["colour"], "concrete": False, "n0": a["n0"], "n1": b["n1"],
                          "pieces": [{"u0": ov0, "u1": ov1, "n0": a["n0"], "n1": b["n1"], "l0": pa["l0"], "l1": pb["l1"],
                                      "layers": pa["layers"] + pb["layers"], "area": 0.0}],
                          "area": a["area"] + b["area"], "u0": ov0, "u1": ov1}
                rest_ = [x for k, x in enumerate(out) if k not in (i, j)]
                for r_ in (a, b):
                    for lo, hi in ((r_["u0"], ov0), (ov1, r_["u1"])):
                        if hi - lo > 0.5:
                            t_ = dict(r_)
                            t_["pieces"] = [dict(p_, u0=max(p_["u0"], lo), u1=min(p_["u1"], hi)) for p_ in r_["pieces"] if min(p_["u1"], hi) - max(p_["u0"], lo) > 0.5]
                            if t_["pieces"]:
                                t_["u0"], t_["u1"] = lo, hi
                                rest_.append(t_)
                out = rest_ + [merged]
                done = True
                break
            if done:
                break
    return out


# -- wall rows ----------------------------------------------------------------

#: a wall end meets something when another body (a wall, a column, furring) lies within this many points beyond it
END_REACH_PT = 2.5
#: a chase skin faces another painted body within this many inches
CHASE_REACH_IN = 16.0
#: the legend's chase and the chase drawn differ by this much at most (the skins are drawn a little thicker than the sample's)
CHASE_OUTER_IN = 2.0
#: a bit of a chase skin left beyond the overlap of the pair, no longer than this, is hidden by the corner it ends at
CHASE_TAIL_IN = 12.0
#: ... or when a printed door / window size label stands within this many inches of it (an opening's jamb)
OPENING_REACH_IN = 66.0


def _face_pieces(run) -> List[Tuple[float, float, float, float]]:
    return [(p["u0"], p["u1"], p["n0"] - p["l0"], p["n1"] + p["l1"]) for p in run["pieces"]]


def _row(kind: str, ang: float, faces: Sequence[Tuple[float, float, float, float]], ppi: float, viewport: str,
         thick_in: float, **extra) -> Dict[str, Any]:
    """One plan_walls-shaped wall dict from pieces given as (u0, u1, n0, n1) in the frame of direction `ang`."""
    from lib.plan_walls import UNTYPED
    rects, quads = [], []
    for u0, u1, n0, n1 in faces:
        q = _unproj(ang, u0, u1, n0, n1)
        xs, ys = [p[0] for p in q], [p[1] for p in q]
        rects.append([round(min(xs), 1), round(min(ys), 1), round(max(xs), 1), round(max(ys), 1)])
        quads.append([[round(x, 1), round(y, 1)] for x, y in q])
    skew = ang not in (0.0, 90.0)
    ax = "h" if ang == 0.0 else "v" if ang == 90.0 else ("v" if (max(r[3] - r[1] for r in rects) > max(r[2] - r[0] for r in rects)) else "h")
    lf = round(_union_len([(f[0], f[1]) for f in faces]) / ppi / 12, 2)
    along = [(r[1], r[3]) if ax == "v" else (r[0], r[2]) for r in rects]
    across = [(r[0] + r[2]) / 2 if ax == "v" else (r[1] + r[3]) / 2 for r in rects]
    w = {"axis": ax, "center_pt": round(sum(across) / len(across), 1), "from_pt": round(min(a for a, _b in along), 1),
         "to_pt": round(max(b for _a, b in along), 1), "thick_in": round(thick_in, 2), "pieces": rects,
         "drawn_lf": lf, "joint_lf": 0.0, "opening_lf": 0.0, "lf": lf, "tags": [], "viewport": viewport,
         "status": UNTYPED, "type": None, "why": "no wall-type tag reaches this wall", "kind": kind}
    if skew:
        w["quads"] = quads
        w["skew_deg"] = round(ang, 2)
    w.update(extra)
    return w


def sample_patterns(paint: Dict[str, Any]) -> List[Dict[str, Any]]:
    """[{tag, thickness_in, kind, furring, finish}] one per legend row: the pattern of its section. kind: concrete (a
    stippled colour), chase (a sample the chase rule found), else framed; furring: concrete with a framed core layer on
    it; finish: the finish colours it uses besides the commonest (the plain gypsum band)."""
    core, concrete = paint["core"], paint["concrete"]
    cnt: Dict[Any, int] = defaultdict(int)
    for sm in paint["samples"]:
        for c in {l[0] for l in sm["layers"]} - core:
            cnt[c] += 1
    plain = max(cnt, key=lambda c: cnt[c]) if cnt else None
    chase_rows = {(c["tag"], c["thickness_in"]) for c in paint.get("chases") or []}
    out = []
    for sm in paint["samples"]:
        cols = {l[0] for l in sm["layers"]}
        kind = "concrete" if cols & concrete else "chase" if (sm["tag"], sm["thickness_in"]) in chase_rows else "framed"
        out.append({"tag": sm["tag"], "thickness_in": sm["thickness_in"], "kind": kind,
                    "furring": bool(cols & concrete and cols & (core - concrete)),
                    "finish": frozenset(cols - core - ({plain} if plain else set()))})
    return out


def legend_type(patterns: Sequence[Dict[str, Any]], kind: str, furring: bool, finish: frozenset, thick_in: float) -> Tuple[Optional[str], str]:
    """(tag, why) when exactly one legend type has this paint pattern at this thickness; (None, why) otherwise."""
    cand = {p["tag"] for p in patterns
            if p["kind"] == kind and p["furring"] == furring and p["finish"] == finish
            and abs(p["thickness_in"] - thick_in) <= THICK_MATCH_IN}
    if len(cand) == 1:
        return next(iter(cand)), "its paint and thickness are drawn for this one type in the legend"
    if not cand:
        return None, "no legend type is drawn with this paint at this thickness"
    return None, "the legend draws " + ", ".join(sorted(cand)) + " with this same paint at this thickness"


def legend_type_loose(patterns: Sequence[Dict[str, Any]], kind: str, furring: bool, thick_in: float,
                      legend_rows: Optional[int] = None) -> Optional[str]:
    """The tag of the ONE legend type of this kind and thickness, whatever its finish layers (a wall drawn without the
    sample's stucco layer is still the legend's only 12 inch framed wall), or None when there are none or several.
    GUARD: "the only one" is only true when the whole legend was read. `legend_rows` is how many rows the legend has; when
    fewer of them gave a painted sample with a thickness (a row we could not read may be a second type of this very
    thickness), nothing is said."""
    if any(p.get("thickness_in") is None for p in patterns):
        return None
    if legend_rows is not None and len(patterns) < legend_rows:
        return None
    cand = {p["tag"] for p in patterns if p["kind"] == kind and p["furring"] == furring and abs(p["thickness_in"] - thick_in) <= THICK_MATCH_IN}
    return next(iter(cand)) if len(cand) == 1 else None


def type_from_unattached_tags(w: Dict[str, Any], mkind: str, thick_in: float, inferred: Optional[str], beside: Sequence[Dict[str, Any]],
                              walls_beside: Sequence[Tuple[float, float, int]], pats: Sequence[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """What the diamonds that reach no wall (no leader drawn, the diamond touches none) standing within TAG_NEAR_PT of this wall
    say about its type. `beside` are those tags, `walls_beside[k]` = (x, y, how many walls the k-th stands beside).
    - exactly one such tag, standing beside THIS wall only, whose legend row is this kind and thickness: it is the wall's own tag
      (type_by "tag beside the wall") - never one whose leader is drawn and ends on no wall (2026-12-25: it points elsewhere);
    - otherwise a tag of ANOTHER type than the one the legend / thickness / line would give: no inferred type is given;
    - else None (nothing changes)."""
    from lib.plan_walls import TYPED, UNTYPED
    fits = [u for u, (_x, _y, n) in zip(beside, walls_beside) if n == 1 and not u.get("drawn_leader") and any(
        p_["tag"] == norm_tag_text(u["text"]) and p_["kind"] == mkind and abs(p_["thickness_in"] - thick_in) <= THICK_MATCH_IN for p_ in pats)]
    if len(beside) == 1 and len(fits) == 1:
        u = fits[0]
        t = norm_tag_text(u["text"])
        return {"status": TYPED, "type": t, "why": "", "type_by": "tag beside the wall", "tags": [], "tag_beside": [u["text"], u["x"], u["y"]],
                "type_note": (f"type read from the {u['text']} tag standing beside this wall (its leader is not drawn): the legend gives "
                              f"{u['text']} as a {mkind} wall of this thickness, and no other wall stands beside that tag")}
    other = sorted({norm_tag_text(u["text"]) for u in beside if norm_tag_text(u["text"]) != inferred})
    if inferred and other:
        led = "ends on no wall" if any(u.get("drawn_leader") for u in beside if norm_tag_text(u["text"]) in other) else "is not drawn"
        return {"status": UNTYPED, "type": None, "why": "", "unattached_near": other, "type_by": None,
                "type_note": (f"a {' and '.join(other)} tag stands next to this wall but its leader {led}: type not chosen "
                              f"(the legend would give {inferred})")}
    return None


#: a leader must END within this of the wall's body for the tag to be "tagged on the wall" (points)
LEADER_END_PT = 1.5


def leader_not_on_wall(leader: Sequence[float], poly: Any) -> Optional[str]:
    """None when the leader (start, end) ends on the wall's body (within LEADER_END_PT) and does not just run along the wall's own
    face; else why it is not a leader TO this wall: it ends farther away (it crosses the wall and goes on), or it lies along the
    wall's face (a wall edge that starts at the diamond's corner)."""
    from shapely.geometry import LineString, Point
    px, py, qx, qy = [float(v) for v in leader]
    d = poly.distance(Point(qx, qy))
    if d > LEADER_END_PT:
        return f"its leader ends {d:.1f} points from the wall it crosses"
    ln = LineString([(px, py), (qx, qy)])
    if ln.length > 4.0 and poly.buffer(LEADER_END_PT).intersection(ln).length > 0.8 * ln.length:
        # most of the line lies within a point or two of the wall: it runs along the wall's face (a wall edge that starts at the
        # diamond's corner); a leader meets the wall only at its end
        return "its leader runs along the wall's own face"
    return None


def walls_its_leaders_reach(tag: Dict[str, Any], polys: Sequence[Any]) -> Tuple[List[int], str]:
    """A TAG WITH SEVERAL LEADERS NAMES EVERY WALL A LEADER ENDS IN OR CROSSES (ruled 2026-12-23): each leader is attached
    on its own (_attach, and a leader that only runs along a wall's face or ends past it is not one to that wall,
    leader_not_on_wall); the tag names each distinct wall reached, two leaders into one wall once. A leader that reaches
    nothing or several walls says nothing while another names one. -> (the walls, in index order; how) or ([], the first
    leader's reason). Independent of the order the leaders are drawn in."""
    lds = ([tag["leader"]] if tag.get("leader") else []) + list(tag.get("others") or [])
    if not lds:
        i, how = _attach(tag, polys)
        return ([i] if i is not None else []), how
    named, first = set(), None
    for ld in lds:
        i, how = _attach(dict(tag, leader=ld, end=(ld[2], ld[3])), polys)
        if i is None and how == "its leader reaches no wall":
            # ... it turns (lib.plan_walls_unlayered.elbow): the first of its further strokes that reaches a wall
            for more in (tag.get("elbows") or {}).get(tuple(ld), ()):
                i, how = _attach(dict(tag, leader=more, end=(more[2], more[3])), polys)
                if how != "its leader reaches no wall":
                    ld = more
                    break
        if i is not None:
            bad = leader_not_on_wall(ld, polys[i])
            if bad:
                i, how = None, bad            # it may still be "tag beside the wall", never "tagged on the wall"
        if first is None:
            first = how
        if i is not None:
            named.add(i)
    return sorted(named), (first if not named else "leader ends in it")


def _attach(tag: Dict[str, Any], polys: Sequence[Any]) -> Tuple[Optional[int], str]:
    """(index of the wall the tag names, how) or (None, why not): a leader ends in the wall's body or crosses it; no
    leader, the diamond touches it. Any direction (a skewed wall too)."""
    from shapely.geometry import LineString, box
    if tag.get("leader"):
        px, py, qx, qy = tag["leader"]
        from shapely.geometry import Point
        end = Point(qx, qy).buffer(1.0)
        hits = [i for i, p in enumerate(polys) if p.intersects(end)]
        if len(hits) == 1:
            return hits[0], "leader ends in it"
        if len(hits) > 1:
            return None, f"its leader ends in {len(hits)} walls"
        ln = LineString([(px, py), (qx, qy)])
        hits = [i for i, p in enumerate(polys) if p.intersects(ln)]
        if len(hits) == 1:
            return hits[0], "leader crosses it"
        return None, (f"its leader reaches {len(hits)} walls" if hits else "its leader reaches no wall")
    x0, y0, x1, y1 = tag["box"]
    b = box(x0, y0, x1, y1)
    hits = [i for i, p in enumerate(polys) if p.intersects(b)]
    if len(hits) == 1:
        return hits[0], "diamond on it"
    return None, f"no leader, and the diamond touches {len(hits)} walls"


#: the doorway of a wall reaches at most this far (inches) from the wall's end to a leader's end drawn in it
DOORWAY_IN = 48.0


def walls_of_its_doorway(leaders: Sequence[Sequence[float]], ents: Sequence[tuple], polys: Sequence[Any], want: Optional[Sequence[float]],
                         ppi: float, labels: Sequence[Tuple[float, float, float]]) -> List[int]:
    """A LEADER THAT ENDS IN THE DOORWAY OF A WALL ends on no wall, and types none (2026-12-25: either side may be another type);
    the walls it stands between are said, with the reason. Its end lies between the wall's two faces carried
    on past the wall's end, at the jamb or in an opening whose door or window label is printed there, with nothing else drawn
    between. One line of framed wall, as thick as the tag's type, standing on BOTH sides of the opening: its two stretches. [] for
    anything less (a pier with no wall past the opening is no doorway's wall)."""
    from shapely.geometry import LineString
    got: Dict[int, float] = {}
    for ld in leaders if want else ():
        x, y = float(ld[2]), float(ld[3])
        for i, (kind, r, t_in) in enumerate(ents):
            if kind != "partition" or not any(abs(t_in - w) <= THICK_SNAP_IN + 0.25 for w in want):
                continue
            u, _u, n, _n = _proj([(x, y)], r["ang"])
            f = _face_pieces(r)
            u0, u1, n0, n1 = min(q[0] for q in f), max(q[1] for q in f), min(q[2] for q in f), max(q[3] for q in f)
            off = max(u0 - u, u - u1)
            if not (n0 <= n <= n1) or not 0 < off <= DOORWAY_IN * ppi:
                continue
            if off > END_REACH_PT and not any(math.hypot(lx - x, ly - y) <= max(DOORWAY_IN / 2, wid / 2) * ppi for lx, ly, wid in labels):
                continue
            end = u0 if u < u0 else u1
            (ax, ay), _b, (bx, by), _d = _unproj(r["ang"], end, u, (n0 + n1) / 2, (n0 + n1) / 2)
            way = LineString([(ax, ay), (bx, by)])
            if any(k != i and p.intersects(way) for k, p in enumerate(polys)):
                continue
            got[i] = u - u0
    line = {(round(ents[i][1]["ang"], 1), round(sum(sum(q[2:4]) / 2 for q in _face_pieces(ents[i][1])) / len(ents[i][1]["pieces"]) / 2)) for i in got}
    return sorted(got) if len(got) == 2 and min(got.values()) < 0 < max(got.values()) and len(line) == 1 else []


#: a closing line lies this near the end of the body, across at least this share of its thickness
CAP_NEAR_PT = 1.5
CAP_SHARE = 0.8


def stroked_edges(page, bbox: Sequence[float]) -> np.ndarray:
    """Every straight stroked segment of the page inside `bbox`, longer than 1.5 pt: (N, 4) x0, y0, x1, y1."""
    out = []
    x0, y0, x1, y1 = bbox
    for d in page.drawings:
        if d.get("width") is None:
            continue
        r = d["rect"]
        if r[2] < x0 or r[0] > x1 or r[3] < y0 or r[1] > y1:
            continue
        for it in d["items"]:
            if it[0] == "l":
                a, b = it[1], it[2]
                if math.hypot(b[0] - a[0], b[1] - a[1]) >= 1.5:
                    out.append((a[0], a[1], b[0], b[1]))
    return np.array(out, dtype=float).reshape(-1, 4)


def _closed_end(edges: np.ndarray, ang: float, u: float, n0: float, n1: float) -> bool:
    """A body's end is CLOSED when a drawn line runs across it: perpendicular to the wall, within CAP_NEAR_PT of the end,
    covering CAP_SHARE of the thickness. (An end cut off by something drawn over it has no such line.)"""
    if not len(edges):
        return False
    if ang == 90.0:                       # (the vertical frame: along = y, across = x, as _unproj has it)
        ua, na, ub, nb = edges[:, 1], edges[:, 0], edges[:, 3], edges[:, 2]
    else:
        co, si = math.cos(math.radians(ang)), math.sin(math.radians(ang))
        ua = edges[:, 0] * co + edges[:, 1] * si
        na = -edges[:, 0] * si + edges[:, 1] * co
        ub = edges[:, 2] * co + edges[:, 3] * si
        nb = -edges[:, 2] * si + edges[:, 3] * co
    ok = (np.abs(ua - u) <= CAP_NEAR_PT) & (np.abs(ub - u) <= CAP_NEAR_PT)
    if not ok.any():
        return False
    lo = np.minimum(na, nb)[ok]
    hi = np.maximum(na, nb)[ok]
    cover = np.clip(np.minimum(hi, n1 + 0.6) - np.maximum(lo, n0 - 0.6), 0, None)
    return float(cover.max(initial=0.0)) >= CAP_SHARE * (n1 - n0)


def wall_rows(cl: Dict[str, Any], paint: Dict[str, Any], legend: Dict[str, Any], ppi: float, viewport: str,
              tags: Sequence[Dict[str, Any]], opening_labels: Sequence[Tuple[float, float, float]],
              legend_in: Sequence[float], edges: Optional[np.ndarray] = None,
              odd_polys: Sequence[Any] = ()) -> Dict[str, Any]:
    """Rows for every classified run -> {"walls": [...], "columns": [rect], "unattached": [...], "leftovers": [...]}.
    A wall is PROVEN by its paint (status typed / untyped, proof_by says so); one whose thickness the legend does not know,
    or one end of which meets nothing and no opening, is UNPROVEN, with the place and the reason."""
    from lib.plan_walls import TYPED, UNTYPED, AMBIGUOUS
    from shapely.ops import unary_union
    from shapely.strtree import STRtree
    from shapely.geometry import Polygon
    pats = sample_patterns(paint)
    for row_ in legend.get("rows") or []:          # each legend row says its swatch's fill (lib.plan_walls.wall_rows)
        kinds = {p_["kind"] == "concrete" for p_ in pats
                 if p_["tag"] == row_["tag"] and p_["thickness_in"] == row_["thickness_in"]}
        if len(kinds) == 1:
            row_["fill"] = "concrete" if kinds.pop() else "framed"
    ents = []                      # (row dict, run, polygons)
    for r in cl["walls"]:
        body, full = _run_thick_pt(r)
        ents.append(("partition", r, full / ppi))
    for r in cl["concrete"]:
        body, full = _run_thick_pt(r)
        ents.append(("concrete", r, body / ppi))
    for r in cl["furring"]:
        body, full = _run_thick_pt(r)
        ents.append(("furring", r, full / ppi))
    rows, polys_of, runs_of = [], [], []
    for kind, r, t_in in ents:
        faces = _face_pieces(r)
        w = _row(kind, r["ang"], faces, ppi, viewport, t_in)
        rows.append(w)
        runs_of.append(r)
        polys_of.append([Polygon(_unproj(r["ang"], *f[:2], f[2], f[3])) for f in faces])
    for a, b in cl["chases"]:
        faces = []
        for r in (a, b):
            faces += _face_pieces(r)
        lo = min(f[2] for f in faces)
        hi = max(f[3] for f in faces)
        u0 = min(f[0] for f in faces)
        u1 = max(f[1] for f in faces)
        ov0, ov1 = max(a["u0"], b["u0"]), min(a["u1"], b["u1"])
        full = [(ov0, ov1, lo, hi)]
        w = _row("chase", a["ang"], full, ppi, viewport, (hi - lo) / ppi)
        if a["ang"] in (0.0, 90.0):                          # its two skins as painted: one may run on past the other (plan_wall_gate)
            w["skins"] = [[float(z) for z in (_unproj(a["ang"], *f)[0] + _unproj(a["ang"], *f)[2])] for r in (a, b) for f in _face_pieces(r)]
        rows.append(w)
        runs_of.append(a)
        polys_of.append([Polygon(_unproj(a["ang"], ov0, ov1, lo, hi))])
        ents.append(("chase", a, (hi - lo) / ppi))
    # furring belongs to a wall
    for w, (kind, r, _t) in zip(rows, ents):
        w["furring_of"] = None
    idx_of_run = {id(r): i for i, r in enumerate(runs_of)}
    for i, (kind, r, _t) in enumerate(ents[:len(rows)]):
        if kind == "furring":
            j = idx_of_run.get(id(r.get("furring_of")))
            rows[i]["furring_of"] = j
    # thickness the legend knows / type
    allpoly = [unary_union(p) for p in polys_of]
    unattached = []
    tagged: Dict[int, List[str]] = defaultdict(list)
    tag_thick = set()              # walls whose tag names a legend thickness that the wall measures about
    by_tag_ = legend.get("by_tag") or {}
    for t in tags:
        # A TAG WITH SEVERAL LEADERS NAMES EVERY WALL A LEADER REACHES (walls_its_leaders_reach, ruled 2026-12-23)
        named, how = walls_its_leaders_reach(t, allpoly)
        # A GUESS NEVER BEATS A TAG: every wall any of its leaders ends in, crosses or touches is told so
        # (enforce_inference_rules takes back a type a guess gave it)
        lds_ = ([t["leader"]] if t.get("leader") else []) + list(t.get("others") or [])
        lds_ += [s_ for ld in lds_ for s_ in (t.get("elbows") or {}).get(tuple(ld), ())]
        reached_: List[int] = []
        if lds_:
            from shapely.geometry import LineString
            segs_ = [LineString([(float(ld[0]), float(ld[1])), (float(ld[2]), float(ld[3]))]) for ld in lds_]
            sb_ = [sg.bounds for sg in segs_]
            for j, pg_ in enumerate(allpoly):
                b_ = pg_.bounds
                if any(b_[0] - LEADER_END_PT <= q[2] and q[0] <= b_[2] + LEADER_END_PT and b_[1] - LEADER_END_PT <= q[3]
                       and q[1] <= b_[3] + LEADER_END_PT for q in sb_) \
                        and any(pg_.distance(sg) <= LEADER_END_PT for sg in segs_):
                    reached_.append(j)

        def said_(t=t, reached_=reached_):
            # what this tag is to each wall a leader reaches, once its own walls are settled
            mine_ = {j for j in named if t["text"] in tagged.get(j, [])}
            st_ = ("unknown" if by_tag_ and norm_tag_text(t["text"]) not in by_tag_ and t["text"] not in by_tag_ else
                   "unattached" if not mine_ else None)
            for j in reached_:
                rows[j].setdefault("tag_leaders", []).append(
                    (norm_tag_text(t["text"]), st_ or ("names it" if j in mine_ else "other")))
        if not named and lds_:
            for i in walls_of_its_doorway(lds_, ents, allpoly, (legend.get("by_tag") or {}).get(t["text"]), ppi, opening_labels):
                how = "its leader ends in an opening of a wall, on no wall: it types neither side"
                rows[i].setdefault("_doorway", []).append(norm_tag_text(t["text"]))
        if not named:
            unattached.append({"text": t["text"], "x": round(t["x"], 1), "y": round(t["y"], 1), "why": how,
                               "box": [round(v, 1) for v in (t.get("box") or ())], **({"drawn_leader": True} if lds_ else {})})
            said_()
            continue
        for i in named:
            want = (legend.get("by_tag") or {}).get(t["text"])
            got = rows[i]["thick_in"]
            if rows[i]["kind"] == "furring":
                # A GUESS NEVER BEATS A TAG: furring the legend lists as a type of its own, as thick as this, is that type
                if want and any(abs(got - w_) <= THICK_SNAP_IN for w_ in want):
                    tagged[i].append(t["text"])
                continue
            tol_ = CHASE_OUTER_IN if rows[i]["kind"] == "chase" else THICK_SNAP_IN + 0.25
            if want and not any(abs(got - w_) <= tol_ for w_ in want):
                # (a concrete wall's legend thickness may be with its furring)
                fur = sum(rows[k]["thick_in"] for k, rr in enumerate(rows) if rr.get("furring_of") == i)
                if not any(abs(got + fur - w_) <= tol_ for w_ in want):
                    # A TAG THAT REACHES THE WALL STAYS ON IT (2026-12-24): a leader that ends in a wall drawn in another
                    # thickness than the legend gives its type is said on the wall - "tagged X, drawn N" - and nothing is
                    # chosen for it, from the tag, its paint, its thickness or the wall its line goes on to
                    kinds = sorted({p_["kind"] for p_ in pats if p_["tag"] == t["text"]}) or ["framed"]
                    kd = ("concrete" if "concrete" in kinds else kinds[0]) if rows[i]["kind"] == "concrete" else (
                        next((x for x in kinds if x != "concrete"), "concrete"))
                    rows[i]["tag_conflict"] = {"tag": norm_tag_text(t["text"]), "legend_in": sorted(want), "legend_kind": kd,
                                               "measured_in": round(got, 1), "wall_kind": rows[i]["kind"]}
                    rows[i]["tag_note"] = conflict_words(rows[i]["tag_conflict"])
                    continue
            tagged[i].append(t["text"])
            if want:
                tag_thick.add(i)
        said_()
    # an end meets something
    allp = []
    meta = []
    for i, ps in enumerate(polys_of):
        for k, p in enumerate(ps):
            allp.append(p)
            meta.append(i)
    for c in (cl["columns"] + cl["fields"] + list(cl.get("wraps", ())) + list(cl.get("face_strips", ()))
              + list(cl.get("face_framed", ()))):
        for p in _face_pieces(c):
            allp.append(Polygon(_unproj(c["ang"], p[0], p[1], p[2], p[3])))
            meta.append(-1)
    for i, (kind, _r, _t) in enumerate(ents):   # (a chase is its two skins: an end meets a skin where the other one has stopped)
        if kind == "chase":
            for skin in cl["chases"][i - (len(ents) - len(cl["chases"]))]:
                for p in _face_pieces(skin):
                    allp.append(Polygon(_unproj(skin["ang"], *p)))
                    meta.append(-1)
    for q in odd_polys:                  # (paint no wall reads - a chamfer, a triangle - is still something the end meets)
        allp.append(q)
        meta.append(-1)
    tree = STRtree(allp)
    # end test on the wall as a whole (its extremes along the wall)
    for i, (kind, r, t_in) in enumerate(ents):
        w = rows[i]
        if kind in ("furring",):
            continue
        faces = [(f.get("u0"),) for f in []]
        fp = polys_of[i]
        us = []
        for f in (_face_pieces(r) if kind != "chase" else []):
            us.append(f)
        if kind == "chase":
            continue
        u_lo = min(f[0] for f in us)
        u_hi = max(f[1] for f in us)
        n_lo = min(f[2] for f in us)
        n_hi = max(f[3] for f in us)
        free = []
        for end, u in (("start", u_lo), ("end", u_hi)):
            sl = [f for f in us if abs((f[0] if end == "start" else f[1]) - u) < 1e-6]
            n0 = min(f[2] for f in sl)
            n1 = max(f[3] for f in sl)
            probe = Polygon(_unproj(r["ang"], u - END_REACH_PT if end == "start" else u - 0.3,
                                    u + 0.3 if end == "start" else u + END_REACH_PT, n0 - 0.6, n1 + 0.6))
            hit = False
            for j in tree.query(probe):
                if meta[j] == i:
                    continue
                if allp[j].intersects(probe):
                    hit = True
                    break
            if hit:
                continue
            if edges is not None and _closed_end(edges, r["ang"], u, n0, n1):
                continue                 # the end is drawn closed: a line across the whole thickness
            cx, cy = probe.centroid.x, probe.centroid.y
            if any(math.hypot(lx - cx, ly - cy) <= OPENING_REACH_IN * ppi + max(0.0, wid * ppi / 2) for lx, ly, wid in opening_labels):
                continue
            free.append((end, round(cx, 1), round(cy, 1)))
        w["free_ends"] = free
    # TAGS THAT REACH NO WALL (no leader drawn, the diamond touches none): which walls each stands beside. A type is never
    # INFERRED for a wall such a tag of another type stands beside; and when the tag stands beside ONE wall only and the
    # legend row it names is that wall's kind and thickness, it is taken as that wall's own tag, said so.
    from shapely.geometry import Point
    loose_tags = [u for u in unattached if is_wall_type_symbol(u, legend)]
    tag_walls: Dict[int, List[Tuple[float, int]]] = {}
    for j, u in enumerate(loose_tags):
        pt = Point(u["x"], u["y"])
        ds = sorted((allpoly[k].distance(pt), k) for k in range(len(rows)) if rows[k]["kind"] != "furring")
        # a tag stands beside the wall it is NEAREST to (and any other within NEAREST_TIE_PT of that): a tag across a room, with
        # other walls closer to it, belongs to one of those
        tag_walls[j] = walls_a_tag_stands_beside(ds)
    near_free: Dict[int, List[int]] = defaultdict(list)
    for j, lst in tag_walls.items():
        for _d, k in lst:
            near_free[k].append(j)
    # fill each row's type / doubt
    for i, (kind, r, t_in) in enumerate(ents):
        w = rows[i]
        fur_in = sum(rows[k]["thick_in"] for k, rr in enumerate(rows) if rr.get("furring_of") == i)
        known = any(abs(t_in - x) <= THICK_MATCH_IN for x in legend_in) or (fur_in and any(abs(t_in + fur_in - x) <= THICK_MATCH_IN for x in legend_in))
        if not known and rows[i]["kind"] == "chase" and any(abs(t_in - c["thickness_in"]) <= CHASE_OUTER_IN for c in paint.get("chases") or []):
            known = True
        if not known and i in tag_thick:
            # the tag's own word names the thickness (attached only when the wall measures about that)
            known = True
            w["thick_by"] = "tag"
        if not known and kind == "partition" and paint.get("chases"):
            # a chase skin: the legend draws the chase as two skins of this thickness round an unpainted core; the skin
            # stands within CHASE_REACH_IN of a painted body that faces it (the other skin, or the wall it is built against)
            sk = [c["skin_in"] for c in paint["chases"]]
            if any(abs(t_in - x) <= 1.0 for x in sk):
                fp = polys_of[i]
                r_ = r
                probe = unary_union([Polygon(_unproj(r_["ang"], pc["u0"], pc["u1"], pc["n0"] - CHASE_REACH_IN * ppi, pc["n1"] + CHASE_REACH_IN * ppi))
                                     for pc in r_["pieces"]])
                for j in tree.query(probe):
                    if meta[j] != i and meta[j] >= 0 and rows[meta[j]]["kind"] != "furring" and allp[j].intersects(probe):
                        known = True
                        w["skin"] = True
                        break
        # (a wall whose tag is of another thickness is asked by that tag: nothing about it waits on its thickness)
        w["thick_known"] = bool(known) or bool(w.get("tag_conflict"))
        w["legend_thick_in"] = None
        used_f = frozenset(c for p in r["pieces"] for _u0, _u1, c in p["layers"]) - frozenset([None])
        # how it is painted: what two walls of one type have in common (rival_types)
        w["paint_look"] = [kind, bool(fur_in), sorted(list(c) for c in used_f - frozenset(_plain(paint)))]
        # the legend entries this wall could be by its thickness: never one the legend paints as another kind of body
        kinds_of = defaultdict(set)
        for p_ in pats:
            kinds_of[p_["tag"]].add(p_["kind"])
        w["type_options"] = [{"tag": q_["tag"], "says": q_.get("describes") or q_.get("text") or ""} for q_ in legend.get("rows") or []
                             if abs(q_["thickness_in"] - w["thick_in"]) <= THICK_MATCH_IN
                             and (not kinds_of.get(q_["tag"]) or (kind if kind != "partition" else "framed") in kinds_of[q_["tag"]])]
        ts = sorted(set(tagged.get(i, [])))
        if kind == "furring" and ts:
            w["status"], w["type"], w["why"], w["tags"] = ((TYPED, ts[0], "") if len(ts) == 1 else
                                                          (AMBIGUOUS, None, "tags of different types: " + ", ".join(ts))) + (ts,)
            w["type_by"] = "tag" if len(ts) == 1 else None
            w["type_note"] = "furring painted on a concrete wall"
            continue
        if kind == "furring":
            w["status"], w["type"], w["why"], w["type_by"] = TYPED, "furring", "", "paint"
            w["type_note"] = "furring painted on a concrete wall: its own kind, not a partition"
            continue
        if (len(ts) == 1 and kind == "concrete" and any(p_["tag"] == ts[0] for p_ in pats)
                and not any(p_["tag"] == ts[0] and p_["kind"] == "concrete" for p_ in pats)):
            # A TAG THAT POINTS AT A CONCRETE WALL names a framed type (the legend draws no concrete wall under that tag): the
            # leader may only have landed on it. Said so, and no type is chosen.
            w["status"], w["type"], w["why"] = UNTYPED, None, ""
            w["tags"] = ts
            w["tag_conflict"] = {"tag": ts[0], "legend_in": sorted({p_["thickness_in"] for p_ in pats if p_["tag"] == ts[0]}),
                                 "legend_kind": "framed", "measured_in": round(t_in, 1)}
            w["type_note"] = conflict_words(w["tag_conflict"])
        elif ts and w.get("tag_conflict"):
            ts = sorted(set(ts) | {w["tag_conflict"]["tag"]})
            w["status"], w["type"], w["why"], w["tags"] = AMBIGUOUS, None, "tags of different types: " + ", ".join(ts), ts
            w.pop("tag_conflict")
        elif len(ts) == 1:
            w["status"], w["type"], w["why"] = TYPED, ts[0], ""
            w["tags"] = ts
            w["type_by"] = "tag"
        elif len(ts) > 1:
            w["status"], w["type"], w["why"], w["tags"] = AMBIGUOUS, None, "tags of different types: " + ", ".join(ts), ts
        elif w.get("tag_conflict"):
            # THE DRAWINGS DISAGREE: a tag's leader lands on this concrete wall and the legend draws that tag as another kind or
            # thickness. Neither the tag nor the paint is believed over the other: no type is chosen (it is asked, or the note says
            # ask the architect).
            w["status"], w["type"], w["why"] = UNTYPED, None, ""
            w["tags"] = []
        else:
            plain = {l for l in used_f}
            finish = frozenset(c for c in used_f) - frozenset(_plain(paint))
            tag, why = legend_type(pats, kind if kind != "partition" else "framed", bool(fur_in), finish, t_in + fur_in)
            loose = legend_type_loose(pats, kind if kind != "partition" else "framed", bool(fur_in), t_in + fur_in,
                                     legend_rows=len(legend.get("rows") or [])) if not tag and w["thick_known"] and kind != "concrete" else None
            beside = [loose_tags[j] for j in near_free.get(i, [])]
            upd = type_from_unattached_tags(w, kind if kind != "partition" else "framed", t_in + fur_in, tag or loose, beside,
                                            [(u["x"], u["y"], len(tag_walls[j])) for j, u in zip(near_free.get(i, []), beside)], pats) \
                if beside and kind != "furring" else None
            if upd:
                w.update(upd)
            elif beside and not (tag or loose):
                w["unattached_near"] = sorted({norm_tag_text(u["text"]) for u in beside})
                w["type_why"] = why
            elif tag:
                w["status"], w["type"], w["why"], w["type_by"] = TYPED, tag, "", "legend"
                w["type_note"] = "type read from the legend: " + why
                w["tags"] = []
            elif loose:
                w["status"], w["type"], w["why"], w["type_by"] = TYPED, loose, "", "legend thickness"
                w["type_note"] = (f"type read from the legend by thickness only: the only {kind if kind != 'partition' else 'framed'} wall of "
                                  f"{t_in + fur_in:.0f} inches in the legend is {loose} (its finish layers are not the sample's); not tagged on this wall")
                w["tags"] = []
            else:
                w["type_why"] = why
        door_ = w.pop("_doorway", None)
        if door_ and w["status"] == UNTYPED and w["why"].startswith("no wall-type tag reaches"):
            w["why"] = (f"the leader of a {' and of a '.join(sorted(set(door_)))} tag ends in the opening beside this wall, on no wall: "
                        "type not chosen")
        if w.get("tag_note"):
            w["type_note"] = (w["type_note"] + "; " if w.get("type_note") else "") + w["tag_note"]
    # (a tag that types the wall it stands beside names a wall: it is on no list of tags that name none)
    took = {tuple(w["tag_beside"]) for w in rows if w.get("tag_beside")}
    unattached = [u for u in unattached if (u["text"], u["x"], u["y"]) not in took]
    return {"rows": rows, "ents": ents, "unattached": unattached, "polys": polys_of}


def _plain(paint: Dict[str, Any]):
    cnt: Dict[Any, int] = defaultdict(int)
    for sm in paint["samples"]:
        for c in {l[0] for l in sm["layers"]} - paint["core"]:
            cnt[c] += 1
    return [max(cnt, key=lambda c: cnt[c])] if cnt else []


THICK_SNAP_IN = 0.75


# -- the whole drawing --------------------------------------------------------

#: a wall shorter than this (inches) is a STUB (a jamb's return, a piece between windows): its thickness is the jamb
#: detail's, not a wall type's, so a legend thickness is not asked of it; its paint, its place and its ends are
STUB_MAX_IN = 24.0
#: a leftover this small (longest side, inches) is a rounding of the drawing program and does not stop a place being complete
SPECK_IN = 1.0
#: a leftover touching a wall (within this) and no longer than this is a corner piece of that wall
LEFTOVER_TOUCH_PT = 1.0
LEFTOVER_CORNER_IN = 48.0
#: a leftover piece thinner than this (inches) is a skin's edge, no wall
ODD_PIECE_IN = 2.0
#: a body thicker than this (the thickest wall of the legend + a few inches) is not read as a wall of an odd thickness
THICK_MAX_IN = 14.0
PROOF_BY = "the architect's wall shading"


def read_viewport(page, bbox: Sequence[float], ppi: float, legend: Dict[str, Any], boxes: Sequence[tuple],
                  tags: Sequence[Dict[str, Any]], viewport: str, legend_in: Sequence[float],
                  shapes: Optional[Sequence[Dict[str, Any]]] = None) -> Optional[Dict[str, Any]]:
    """The painted reading of one drawing, or None when the sheet's walls are not painted (no legend samples with paint,
    or a plan that does not use the core colour): then nothing here applies and the caller keeps its own reading.

    -> {"walls", "columns", "unattached", "leftovers", "paint", "account", "furring"} - see trace / classify / wall_rows."""
    from lib import plan_walls_rooms as rooms
    allsh = list(shapes) if shapes is not None else fill_shapes(page, [0.0, 0.0, float(page.width), float(page.height)])
    paint = learn_paint(page, legend, [bbox], ppi, allsh)
    if paint is None:
        return None
    tr = trace(page, bbox, ppi, paint, allsh, legend, viewport)
    if not tr["runs"]:
        return None
    cl = classify(tr, paint, ppi, tags, legend)
    odd_polys = [o["poly"] for o in tr["odd"]]
    res = wall_rows(cl, paint, legend, ppi, viewport, tags, rooms.opening_labels(boxes), legend_in,
                    edges=stroked_edges(page, bbox), odd_polys=odd_polys)
    rows = res["rows"]
    for w in rows:
        w["proof_by"] = PROOF_BY
        w["proof_share"] = 1.0
        w["stub"] = w["kind"] != "furring" and w["lf"] * 12.0 < STUB_MAX_IN
        w["thick_cap"] = max(legend_in) + 2.0 if legend_in else THICK_MAX_IN
    # leftovers: paint that no wall, column, furring or chase owns, each with place, size and reason
    left = []
    absorbed = []
    rounds = []
    for o in tr["odd"]:
        if o["colour"] in paint["concrete"] and is_round_column(o["poly"], ppi):
            rounds.append(o["poly"])         # a round or many-sided concrete body: a column row, never a leftover
            continue
        x0, y0, x1, y1 = o["poly"].bounds
        # a triangle or chamfer where a skewed wall meets a straight one, touching a wall and no longer than a few feet, is the
        # CORNER of that wall: it is given to it and adds no length (said in `absorbed`)
        nb = [k for k, ps in enumerate(res["polys"]) for q in ps if rows[k]["kind"] != "furring" and q.distance(o["poly"]) <= LEFTOVER_TOUCH_PT]
        if not nb:
            from shapely.geometry import Polygon as _Poly
            for c in cl["columns"]:
                if any(_Poly(_unproj(c["ang"], *p[:2], p[2], p[3])).distance(o["poly"]) <= LEFTOVER_TOUCH_PT for p in _face_pieces(c)):
                    nb = [-1]
                    break
        if nb and max(x1 - x0, y1 - y0) / ppi <= LEFTOVER_CORNER_IN:
            absorbed.append({"rect": [round(x0, 1), round(y0, 1), round(x1, 1), round(y1, 1)], "viewport": viewport,
                             "area_pt2": round(o["poly"].area, 2), "size_in": [round((x1 - x0) / ppi, 1), round((y1 - y0) / ppi, 1)],
                             "wall_ids": sorted(set(nb)),
                             "why": "a corner piece where walls of different directions meet: given to the neighbouring wall's corner, no length counted"})
            continue
        left.append({"rect": [round(x0, 1), round(y0, 1), round(x1, 1), round(y1, 1)], "viewport": viewport,
                     "area_pt2": round(o["poly"].area, 2), "size_in": [round((x1 - x0) / ppi, 1), round((y1 - y0) / ppi, 1)],
                     "reason": "wall paint whose edges are not square to one direction (a curve or a diagonal): not read as a wall"})
    for f in cl["fields"]:
        for p in _face_pieces(f):
            q = _unproj(f["ang"], *p)
            xs, ys = [a for a, _b in q], [b for _a, b in q]
            left.append({"rect": [round(min(xs), 1), round(min(ys), 1), round(max(xs), 1), round(max(ys), 1)], "viewport": viewport,
                         "area_pt2": round((p[1] - p[0]) * (p[3] - p[2]), 2),
                         "size_in": [round((p[1] - p[0]) / ppi, 1), round((p[3] - p[2]) / ppi, 1)],
                         "reason": "a concrete block too big for a pier and too squat for a wall"})
    from shapely.geometry import Polygon as _P
    cover_all = [q for ps in res["polys"] for q in ps]
    bodies = [(c, _P(_unproj(c["ang"], *column_body(c)))) for c in cl["columns"]]
    cover_all += [_P(_unproj(f["ang"], *p[:2], p[2], p[3])) for f in cl["fields"] for p in _face_pieces(f)]
    wall_runs = cl["walls"] + cl["concrete"] + [s_ for pair in cl["chases"] for s_ in pair] + cl["fields"]
    printed = printed_column_sizes(boxes)
    fp = face_pieces_of(cl, res, ppi)
    cols = []
    for c, poly in bodies:
        q = _unproj(c["ang"], *column_body(c))
        xs, ys = [a for a, _b in q], [b for _a, b in q]
        others = cover_all + [g for c2, g in bodies if c2 is not c] + [
            _P(_unproj(r["ang"], *p[:2], p[2], p[3])) for r in c.get("face_framed", ()) for p in _face_pieces(r)]
        wraps = [_P(_unproj(r["ang"], *p[:2], p[2], p[3])) for r in c.get("wraps", ()) for p in _face_pieces(r)]
        faces = column_faces(c, others, wraps, ppi)
        cols.append({"rect": [round(min(xs), 1), round(min(ys), 1), round(max(xs), 1), round(max(ys), 1)], "viewport": viewport,
                     "why": "a concrete body too short to be a wall run: a column or pier, not wall length",
                     "extent": [round(float(v), 1) for v in bbox], **faces, **stands(c, wall_runs, ppi),
                     "face_strips": len(c.get("face_strips", ())), "face_framed": len(c.get("face_framed", ())),
                     **fp[id(c)], "printed_size": printed_size_of(faces["size_in"], printed)})
    not_measured = []
    # A PIECE OF WALL THAT ONLY A COLUMN TOUCHES is no wall's corner (2026-12-25): named with its feet
    alone_ = [a_ for a_ in absorbed if a_["wall_ids"] == [-1] and min(a_["size_in"]) >= ODD_PIECE_IN]
    if alone_:
        for a_ in alone_:
            a_["why"] = "a piece painted as wall that only a column touches: named, not measured"
        not_measured.append({"what": "piece against a column", "why": "painted as wall between a column and an opening, its end cut at an angle by the "
                             "column: not read as a wall, in no figure", "lf": round(sum(max(a_["size_in"]) for a_ in alone_) / 12.0, 2), "n": len(alone_),
                             "places": [a_["rect"] for a_ in alone_], "viewport": viewport})
    for u_ in tr["undotted"]:
        b_ = u_["poly"].bounds
        like = ", ".join(sorted({sm["tag"] for sm in paint["samples"] if any(l[0] == u_["colour"] for l in sm["layers"])}))
        th_ = (u_["poly"].length / 2 - math.sqrt(max(0.0, (u_["poly"].length / 2) ** 2 - 4 * u_["poly"].area))) / 2
        why_ = f"painted like the legend's {like or 'concrete wall'} without its dots: not read as a wall"
        not_measured.append({"what": "painted, not read", "why": why_, "lf": round(u_["poly"].area / th_ / ppi / 12, 2), "n": 1,
                             "places": [[round(float(v), 1) for v in b_]], "viewport": viewport})
        for un in res["unattached"]:
            t_ = next((t for t in tags if t["text"] == un["text"] and round(t["x"], 1) == un["x"] and round(t["y"], 1) == un["y"]), None)
            for ld in ([t_["leader"]] if t_ and t_.get("leader") else []) + list((t_ or {}).get("others") or []):
                from shapely.geometry import Point
                if u_["poly"].distance(Point(float(ld[2]), float(ld[3]))) <= LEADER_END_PT:
                    un["why"] = f"the wall it reaches is {why_}"
    # A CONCRETE BOX IN LINE WITH A WALL OF ITS THICKNESS, WITH A WALL ON ITS OTHER SIDE TOO, is a pier of that wall or a column: which, nobody has
    # drawn, so its feet are in no figure and are named (2026-12-24; the layered reader says the same)
    lines_ = [(c_["ang"], p_["u0"], p_["u1"], p_["n0"], p_["n1"]) for c_ in cl["concrete"] for p_ in c_["pieces"]]
    boxes_ = []
    for _c, g_ in bodies:
        sides = set()
        for b_ in lines_:
            got_ = _in_line(g_, b_, ppi)
            if got_ and (got_[1] >= b_[2] - 0.5 or got_[2] <= b_[1] + 0.5):
                sides.add(got_[1] >= b_[2] - 0.5)
                along_, box_ = got_[2] - got_[1], got_
        if len(sides) == 1:
            # ... or a wall of its own thickness on one side of it and the wall it ends against on the other
            u_ = (box_[2], box_[2] + LAYER_GAP_PT) if True in sides else (box_[1] - LAYER_GAP_PT, box_[1])
            end_ = _P(_unproj(box_[0], u_[0], u_[1], box_[3] + 0.5, box_[4] - 0.5))
            if any(_P(_unproj(c_["ang"], p_["u0"], p_["u1"], p_["n0"], p_["n1"])).intersects(end_)
                   for c_ in cl["concrete"] for p_ in c_["pieces"]):
                sides = {True, False}
        if len(sides) == 2:
            boxes_.append((g_, along_ / ppi / 12.0))
    if boxes_:
        not_measured.append({"what": "box in line with a wall", "why": "a concrete box as thick as the wall it is in line with, between that wall and the next, too "
                             "short to be a wall run: a pier of that wall or a column, not in any figure",
                             "lf": round(sum(f_ for _g, f_ in boxes_), 2), "n": len(boxes_),
                             "places": [[round(float(v), 1) for v in g_.bounds] for g_, _f in boxes_], "viewport": viewport})
    cols += round_columns(rounds, cover_all + [g for _c, g in bodies], ppi, viewport, bbox)
    return {"walls": rows, "columns": cols, "unattached": res["unattached"], "leftovers": left, "paint": paint, "tr": tr,
            "cl": cl, "corner_pieces": absorbed, "not_measured": not_measured}


#: A ROUND OR MANY-SIDED CONCRETE BODY (ruling 2026-12-22, P1-6, the architect's half): concrete paint (the stipple proves
#: it) whose outline no rectangle cuts - a circle, an octagon - that is CONVEX (its area at least ROUND_CONVEX of its hull's),
#: COMPACT (4 pi A / P^2 at least ROUND_COMPACT: a square is 0.785, an octagon 0.948, a circle 1; a triangle or a sliver of a
#: corner is under 0.61), about as wide as long (ROUND_ASPECT) and no side over COLUMN_SIDE_MAX_IN, with at least five
#: corners. It is a column row like any other: lib.plan_column_proof matches it to the structural plan or names it. A
#: shape outside these limits stays a leftover, named.
SHAPE_ROUND = "round or many-sided"
ROUND_CONVEX = 0.97
ROUND_COMPACT = 0.75
ROUND_ASPECT = 1.5
ROUND_SIDE_MAX_IN = 60.0


def is_round_column(poly, ppi: float) -> bool:
    try:
        if poly.is_empty or not poly.is_valid or poly.geom_type != "Polygon" or poly.area <= 0:
            return False
        if len(poly.exterior.coords) - 1 < 5:
            return False
        if poly.area < ROUND_CONVEX * poly.convex_hull.area:
            return False
        if 4.0 * math.pi * poly.area / (poly.length ** 2) < ROUND_COMPACT:
            return False
        c = list(poly.minimum_rotated_rectangle.exterior.coords)
        a, b = sorted((math.dist(c[0], c[1]), math.dist(c[1], c[2])))
        return a > 0 and b / a <= ROUND_ASPECT and b / ppi <= ROUND_SIDE_MAX_IN
    except Exception:
        return False


def round_columns(polys, cover: Sequence[Any], ppi: float, viewport: str, bbox: Sequence[float]) -> List[Dict[str, Any]]:
    """Column rows for round or many-sided concrete bodies: size = the sides of the smallest rectangle round it, perimeter
    = its own outline, exposed = the outline less what walls or other bodies lie on (within FACE_REACH_PT); stands free
    when nothing touches it, else out of what it touches."""
    from shapely.ops import unary_union
    out = []
    near_all = unary_union([g.buffer(FACE_REACH_PT) for g in cover]) if cover else None
    for g in polys:
        mr = list(g.minimum_rotated_rectangle.exterior.coords)[:4]
        a, b = sorted((math.dist(mr[0], mr[1]), math.dist(mr[1], mr[2])))
        per = g.length
        buried = g.exterior.intersection(near_all).length if near_all is not None else 0.0
        x0, y0, x1, y1 = g.bounds
        free = buried <= 0.05
        out.append({"rect": [round(x0, 1), round(y0, 1), round(x1, 1), round(y1, 1)], "viewport": viewport,
                    "why": "a round or many-sided concrete body: a column or pier, not wall length",
                    "extent": [round(float(v), 1) for v in bbox], "material": "concrete",
                    "size_in": [round(a / ppi, 2), round(b / ppi, 2)], "perimeter_in": round(per / ppi, 2),
                    "exposed_in": round((per - buried) / ppi, 2), "wrapped_in": 0.0, "faces": [],
                    "quad": [[round(x, 2), round(y, 2)] for x, y in mr], "shape": SHAPE_ROUND,
                    "stands": STANDS_FREE if free else STANDS_OUT,
                    "stands_why": ("it touches no wall" if free else "a round body touching a wall or another body: it "
                                   "stands out of what it touches"),
                    "face_strips": 0, "face_framed": 0, "face_pieces": [],
                    "face_account": {"painted_in": 0.0, "by": {}, "pieces": 0, "unaccounted": 0}, "printed_size": None})
    return out


#: a wall, furring or other body this near a column's face (points) buries that stretch of the face
FACE_REACH_PT = 0.8


def column_body(c: Dict[str, Any]) -> Tuple[float, float, float, float]:
    """(u0, u1, n0, n1): the column's own concrete, in its frame (finish layers are not the column)."""
    return (min(p["u0"] for p in c["pieces"]), max(p["u1"] for p in c["pieces"]),
            min(p["n0"] for p in c["pieces"]), max(p["n1"] for p in c["pieces"]))


def column_faces(c: Dict[str, Any], cover: Sequence[Any], wraps: Sequence[Any], ppi: float) -> Dict[str, Any]:
    """A column's size and faces, in inches: {"material", "size_in": [short, long], "perimeter_in", "exposed_in",
    "wrapped_in", "faces": [{"length_in", "exposed_in", "wrapped_in"}], "quad"}. A stretch of a face is BURIED where a
    wall, furring or another body lies on it (within FACE_REACH_PT): measured along the face, each body by its own extent
    there, so a wall running into the column buries only the width it meets and the rest of that face is EXPOSED. A stretch
    of an exposed face that board lies on (the column's wrap, classify) is WRAPPED."""
    import shapely
    from shapely.geometry import LineString
    u0, u1, n0, n1 = column_body(c)
    quad = _unproj(c["ang"], u0, u1, n0, n1)
    faces = []
    for k in range(4):
        a, b = quad[k], quad[(k + 1) % 4]
        L = math.dist(a, b)
        if L <= 0:
            continue
        ex, ey = (b[0] - a[0]) / L, (b[1] - a[1]) / L
        edge = LineString([a, b])
        strip = edge.buffer(FACE_REACH_PT, cap_style=2)

        def spans(polys):
            out = []
            for g in polys:
                if g.distance(edge) > FACE_REACH_PT:
                    continue
                x = g.intersection(strip)
                if x.is_empty:
                    continue
                ts = [(px - a[0]) * ex + (py - a[1]) * ey for px, py in shapely.get_coordinates(x)]
                lo, hi = max(0.0, min(ts)), min(L, max(ts))
                if hi - lo > 0.05:
                    out.append((lo, hi))
            return out
        cov = spans(cover)
        buried = _union_len(cov)
        wrapped = _union_len(cov + spans(wraps)) - buried
        faces.append({"length_in": round(L / ppi, 2), "exposed_in": round((L - buried) / ppi, 2), "wrapped_in": round(wrapped / ppi, 2)})
    a_in, b_in = (u1 - u0) / ppi, (n1 - n0) / ppi
    return {"material": "concrete", "size_in": [round(min(a_in, b_in), 2), round(max(a_in, b_in), 2)],
            "perimeter_in": round(sum(f["length_in"] for f in faces), 2),
            "exposed_in": round(sum(f["exposed_in"] for f in faces), 2),
            "wrapped_in": round(sum(f["wrapped_in"] for f in faces), 2), "faces": faces,
            "quad": [[round(x, 2), round(y, 2)] for x, y in quad]}


# -- every piece on a column's face, accounted (ruling 2026-12-22, corrected) ------------------------------------------

def _len_in(r: Dict[str, Any], ppi: float) -> float:
    """A run's painted length along itself, inches (its pieces' spans, overlaps once)."""
    return _union_len([(p["u0"], p["u1"]) for p in r["pieces"]]) / ppi


def _continues(r: Dict[str, Any], w: Dict[str, Any], ppi: float) -> Optional[float]:
    """Run `r` CONTINUES the line of wall run `w`: the same direction, in line with it (their bodies overlap across by at least
    half r's thickness) and r's end within END_REACH_PT of a piece of w's (the wall-end reach of this module), or lying in it.
    -> the inches of r NOT already inside w's own length (0 when w's length holds all of it), or None."""
    if abs((w["ang"] - r["ang"] + 90.0) % 180.0 - 90.0) > 0.5:
        return None
    rn0, rn1 = min(p["n0"] for p in r["pieces"]), max(p["n1"] for p in r["pieces"])
    hit, w_iv = False, []
    for p in w["pieces"]:
        q = _reframe(p, w["ang"], r["ang"])
        if min(q["n1"], rn1) - max(q["n0"], rn0) < 0.5 * (rn1 - rn0):
            continue
        w_iv.append((q["u0"], q["u1"]))
        if max(q["u0"] - r["u1"], r["u0"] - q["u1"]) <= END_REACH_PT:
            hit = True
    if not hit:
        return None
    r_iv = [(p["u0"], p["u1"]) for p in r["pieces"]]
    a = _union_len(r_iv)
    inside = a + _union_len(w_iv) - _union_len(r_iv + w_iv)
    return max(0.0, a - inside) / ppi


def _room_board_in(r: Dict[str, Any], c: Dict[str, Any], ppi: float) -> float:
    """Inches of run `r` (on column `c`'s face) with board drawn on its ROOM side - the side away from the column."""
    _cu0, _cu1, cn0, cn1 = _proj(_unproj(c["ang"], *column_body(c)), r["ang"])
    cn = (cn0 + cn1) / 2.0
    iv = []
    for p in r["pieces"]:
        side = p["l0"] if cn > (p["n0"] + p["n1"]) / 2.0 else p["l1"]
        if side > 1e-6:
            iv.append((p["u0"], p["u1"]))
    return _union_len(iv) / ppi


def framed_face_outcome(r: Dict[str, Any], c: Dict[str, Any], walls: Sequence[Tuple[int, Dict[str, Any]]],
                        ppi: float) -> Dict[str, Any]:
    """WHERE A PIECE THICKER THAN BOARD ON A COLUMN'S FACE GOES (ruling 2026-12-22, corrected), exactly one place:
    FACE_WALL when it continues the line of a counted FRAMED wall of its own fill (`walls`: (row index, run), never
    concrete) - "walls" lists every one it continues; how much length it adds, and to which wall, is settled for the whole
    line at once (face_pieces_of: the union of the pieces, less what the walls cover); else FACE_FURRING, with the inches
    of board drawn on its room side; FACE_REFUSED, by name, when its thickness or length cannot be measured.
    -> {"outcome", "length_in", "thick_in", "board_in", "why", "walls", "carried_in"}"""
    t_in = _run_thick_pt(r)[0] / ppi
    L_in = _len_in(r, ppi)
    bad = [w_ for w_, v in (("thickness", t_in), ("length", L_in)) if not (math.isfinite(v) and v > 0.0)]
    out = {"length_in": round(L_in, 2) if math.isfinite(L_in) else 0.0,
           "thick_in": round(t_in, 2) if math.isfinite(t_in) else 0.0, "board_in": 0.0, "walls": [], "carried_in": 0.0}
    if bad:
        return {**out, "outcome": FACE_REFUSED, "length_in": out["length_in"] if "length" not in bad else 0.0,
                "why": f"its {' and '.join(bad)} could not be measured"}
    hit = sorted({i for i, w in walls if w.get("colour") == r.get("colour") and _continues(r, w, ppi) is not None})
    if hit:
        return {**out, "outcome": FACE_WALL, "walls": hit,
                "why": "it continues the line of a counted wall: its length goes with that wall"}
    return {**out, "outcome": FACE_FURRING, "board_in": round(_room_board_in(r, c, ppi), 2),
            "why": f"framing {t_in:.2f} in thick on the column's face, thicker than board and no wall's"}


def _same_type(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    """Two wall rows are the same type for a piece both continue: same kind, same type (or neither typed), same thickness."""
    ta = a.get("type") if a.get("status") == "typed" else None
    tb = b.get("type") if b.get("status") == "typed" else None
    return (a.get("kind") == b.get("kind") and ta == tb
            and abs(float(a.get("thick_in") or 0.0) - float(b.get("thick_in") or 0.0)) <= SAME_TYPE_THICK_IN)


def _carry_lines(pieces: Sequence[Tuple[Dict[str, Any], Dict[str, Any]]], rows: Sequence[Dict[str, Any]],
                 runs: Dict[int, Dict[str, Any]], ppi: float) -> Tuple[Dict[int, float], Dict[int, Tuple[str, float, str]]]:
    """THE LENGTH ALONG A COLUMN IS AN INTERVAL UNION (ruling 2026-12-22, P1-1/P1-2). `pieces`: (run, outcome) of every piece
    that continues a wall (FACE_WALL, outcome["walls"]). Pieces and the walls they continue form LINES (connected through
    any wall or piece they share). For each line: when every wall of it is the same type, the length it adds is the union
    of its pieces projected on the line's axis, less what the line's walls already cover, carried by ONE wall of the line
    (the longest; ties by place) - pieces in front of and behind one column add the stretch once; when its walls are of
    different types neither gets it: the pieces are FACE_UNPROVEN, the union length named. Order-free: lines, unions and
    the choice of wall never depend on list order.
    -> ({wall row index: inches carried}, {id(piece run): (outcome, inches of the line's added length it holds, why)})"""
    parent: Dict[Any, Any] = {}

    def find(x):
        while parent.setdefault(x, x) != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for r, o in pieces:
        for i in o["walls"]:
            parent[find(("p", id(r)))] = find(("w", i))
    lines: Dict[Any, Dict[str, list]] = defaultdict(lambda: {"p": [], "w": set()})
    for r, o in pieces:
        k = find(("p", id(r)))
        lines[k]["p"].append(r)
        lines[k]["w"].update(o["walls"])
    carried: Dict[int, float] = defaultdict(float)
    share: Dict[int, Tuple[str, float, str]] = {}
    for ln in lines.values():
        ws = sorted(ln["w"])
        ps = sorted(ln["p"], key=lambda r: (round(r["u0"], 1), round(r["n0"], 1), round(r["ang"], 1)))
        ang = runs[ws[0]]["ang"]
        p_iv = [(q["u0"], q["u1"]) for r in ps for q in (_reframe(x, r["ang"], ang) for x in r["pieces"])]
        w_iv = [(q["u0"], q["u1"]) for i in ws for q in (_reframe(x, runs[i]["ang"], ang) for x in runs[i]["pieces"])]
        P = _union_len(p_iv)
        same = all(_same_type(rows[a], rows[b]) for a, b in itertools.combinations(ws, 2))
        if same:
            added = max(0.0, _union_len(p_iv + w_iv) - _union_len(w_iv)) / ppi
            rep = min(ws, key=lambda i: (-_len_in(runs[i], ppi), round(float(rows[i].get("thick_in") or 0.0), 2),
                                         tuple(round(v, 1) for v in sorted(_centre_of(runs[i])))))
            carried[rep] += added
            why = "it continues the line of a counted wall: its length goes with that wall, once"
            outcome = FACE_WALL
        else:
            added = P / ppi
            kinds = sorted({(rows[i].get("type") if rows[i].get("status") == "typed" else None) or
                            f"{float(rows[i].get('thick_in') or 0.0):g} in {rows[i].get('kind')}" for i in ws})
            why = (f"it continues the lines of walls of different types ({', '.join(kinds)}): neither is proven to run on along "
                   f"the column, so neither gets it")
            outcome = FACE_UNPROVEN
        tot = sum(_len_in(r, ppi) for r in ps) or 1.0
        for r in ps:
            share[id(r)] = (outcome, round(added * _len_in(r, ppi) / tot, 2), why)
    return carried, share


def _centre_of(r: Dict[str, Any]) -> Tuple[float, float]:
    q = [p for f in _face_pieces(r) for p in _unproj(r["ang"], *f)]
    return (sum(x for x, _y in q) / len(q), sum(y for _x, y in q) / len(q))


def _along_a_face(r: Dict[str, Any], c: Dict[str, Any], body_poly, ppi: float) -> bool:
    """Run `r` lies ALONG a face of column `c`: square to the column, running the way one of its faces runs, touching it
    (within FACE_REACH_PT) and alongside it (their spans that way overlap). A wall running INTO the column is not."""
    from shapely.geometry import Polygon
    quad = _unproj(c["ang"], *column_body(c))
    for turn in (0.0, 90.0):
        fa = (c["ang"] + turn) % 180.0
        if abs((r["ang"] - fa + 90.0) % 180.0 - 90.0) > 0.5:
            continue
        qs = [_unproj(r["ang"], *f) for f in _face_pieces(r)]
        if min(Polygon(q).distance(body_poly) for q in qs) > FACE_REACH_PT:
            return False
        cu0, cu1, _n0, _n1 = _proj(quad, fa)
        ru0, ru1, _m0, _m1 = _proj([p for q in qs for p in q], fa)
        return min(ru1, cu1) - max(ru0, cu0) > 0.5
    return False


def face_pieces_of(cl: Dict[str, Any], res: Dict[str, Any], ppi: float) -> Dict[int, Dict[str, Any]]:
    """EVERY PIECE ON A COLUMN'S FACE, ACCOUNTED (ruling 2026-12-22, corrected: NO SILENT UNDERCOUNT). For each column of
    `cl` (classify), by id: {"face_pieces": [its own pieces: {"outcome", "length_in", "thick_in", "board_in", "at", "why",
    "carried_in"}], "face_account": {"painted_in", "by": {outcome: inches}, "pieces", "unaccounted"}}.
    The census is every framed run that is the column's own piece (wrap, short piece, framing) or that lies along one of its
    faces (_along_a_face); each must be in EXACTLY ONE of classify's lists (wraps, short pieces, framing on faces, furring
    rows, walls) - one that is in none or in two is FACE_REFUSED and counted as `unaccounted`. A piece of framing on a face
    goes to framed_face_outcome; one that continues a counted wall adds its length to that wall's row as
    `lf_on_column_faces` (feet; the wall's own measured `lf` is never changed). The parts add up to the painted length."""
    from shapely.geometry import Polygon
    rows, ents = res["rows"], res["ents"]
    # the FRAMED walls a piece can carry on (ruling 2026-12-22, P1-2: never concrete): partitions, furring rows, chase skins
    walls = [(i, r) for i, (kind, r, _t) in enumerate(ents[:len(rows)]) if kind in ("partition", "furring")]
    chase_row = {id(r): i for i, (kind, r, _t) in enumerate(ents[:len(rows)]) if kind == "chase"}
    for a, b in cl.get("chases", ()):
        if id(a) in chase_row:
            walls += [(chase_row[id(a)], a), (chase_row[id(a)], b)]
    runs = {}
    for i, r in walls:
        runs.setdefault(i, r)
    lists = [{id(r) for r in cl.get(k, ())} for k in ("wraps", "face_strips", "face_framed", "furring", "rest_runs")]
    framed_out: Dict[int, Dict[str, Any]] = {}
    on_walls = []
    for c in cl["columns"]:
        for r in c.get("face_framed", ()):
            o = framed_face_outcome(r, c, walls, ppi)
            framed_out[id(r)] = o
            if o["outcome"] == FACE_WALL:
                on_walls.append((r, o))
    carried, share = _carry_lines(on_walls, rows, runs, ppi)
    for rid, (outcome, inches, why) in share.items():
        framed_out[rid].update(outcome=outcome, carried_in=inches if outcome == FACE_WALL else 0.0, why=why,
                               **({"unproven_in": inches} if outcome == FACE_UNPROVEN else {}))
    for i, inches in carried.items():
        if inches > 0:
            rows[i]["lf_on_column_faces"] = round(inches / 12.0, 2)
    out: Dict[int, Dict[str, Any]] = {}
    for c in cl["columns"]:
        body_poly = Polygon(_unproj(c["ang"], *column_body(c)))
        bx0, by0, bx1, by1 = body_poly.bounds
        own = list(c.get("wraps", ())) + list(c.get("face_strips", ())) + list(c.get("face_framed", ()))
        census = {id(r): r for r in own}
        for r in cl.get("framed_runs", ()):
            if id(r) in census:
                continue
            q = [p for f in _face_pieces(r) for p in _unproj(r["ang"], *f)]
            if (min(x for x, _y in q) > bx1 + FACE_REACH_PT or max(x for x, _y in q) < bx0 - FACE_REACH_PT or
                    min(y for _x, y in q) > by1 + FACE_REACH_PT or max(y for _x, y in q) < by0 - FACE_REACH_PT):
                continue
            if _along_a_face(r, c, body_poly, ppi):
                census[id(r)] = r
        own_ids = {id(r) for r in own}
        by: Dict[str, float] = defaultdict(float)
        pieces, unacc = [], 0
        for rid, r in census.items():
            L = _len_in(r, ppi)
            L = L if math.isfinite(L) else 0.0
            m = [k for k, ids in enumerate(lists) if rid in ids]
            o = {"length_in": round(L, 2), "thick_in": round(_run_thick_pt(r)[0] / ppi, 2), "board_in": 0.0, "why": "",
                 "carried_in": 0.0}
            if len(m) != 1:
                unacc += 1
                o.update(outcome=FACE_REFUSED, why=("not accounted: in none of wrap, short piece, framing, furring or wall"
                                                    if not m else f"not accounted: in {len(m)} places at once"))
            elif m[0] == 0:
                o.update(outcome=FACE_WRAP, why="board 1/2 in to 1-1/4 in on the face: the column's wrap")
            elif m[0] == 1:
                o.update(outcome=FACE_SHORT, why="thinner than any board: a frame's edge or a shim, neither wrap nor wall")
            elif m[0] == 2:
                f = framed_out.get(rid) or framed_face_outcome(r, c, walls, ppi)
                o.update({k: f[k] for k in ("outcome", "length_in", "thick_in", "board_in", "why", "carried_in")})
                if f.get("unproven_in") is not None:
                    o["unproven_in"] = f["unproven_in"]
            else:
                o.update(outcome=FACE_WALL, why="a counted wall's own paint (a wall or furring row)")
            by[o["outcome"]] += o["length_in"]
            if rid in own_ids:
                xs = [p[0] for f in _face_pieces(r) for p in _unproj(r["ang"], *f)]
                ys = [p[1] for f in _face_pieces(r) for p in _unproj(r["ang"], *f)]
                pieces.append({**o, "at": [round((min(xs) + max(xs)) / 2.0, 1), round((min(ys) + max(ys)) / 2.0, 1)]})
        out[id(c)] = {"face_pieces": pieces,
                      "face_account": {"painted_in": round(sum(by.values()), 2),
                                       "by": {k: round(v, 2) for k, v in by.items()}, "pieces": len(census),
                                       "unaccounted": unacc}}
    return out


#: WHERE A CONCRETE BODY STANDS AGAINST THE WALLS IT TOUCHES (ruling 2026-12-22, A): a column stands free, or touches walls
#: only where they are narrower than it - it stands out past a face of every wall body it meets. A body whose two sides both lie
#: within a wall body's two faces (to JOIN_FACE_PT, the faces-agree tolerance of this module) is that wall's end or a piece of
#: it, never a column, whatever else is said of it. The wall's BODY: board and finish layers on it are not the wall (a 12 in
#: column set in the line of a 10 in stud wall sheathed to 14 in stands out of the wall: Baily p17's west wall).
STANDS_FREE, STANDS_OUT, STANDS_IN_WALL = "free", "stands out of the walls it touches", "within a wall's thickness"


def stands(c: Dict[str, Any], wall_runs: Sequence[Dict[str, Any]], ppi: float) -> Dict[str, Any]:
    """{"stands": STANDS_FREE | STANDS_OUT | STANDS_IN_WALL, "stands_why": str}: the column body `c` against every wall
    (framed, concrete, chase skin, concrete field: never furring or board) within FACE_REACH_PT of it, finish layers counted
    for the touch. For each one touching, the body is measured across that wall's BODY (in the wall's own frame): both sides
    within its two faces is IN the wall; past either face stands OUT of it."""
    from shapely.geometry import Polygon
    quad = _unproj(c["ang"], *column_body(c))
    body = Polygon(quad)
    touching, inside = 0, []
    for r in wall_runs:
        for p, f in zip(r["pieces"], _face_pieces(r)):
            if Polygon(_unproj(r["ang"], *f)).distance(body) > FACE_REACH_PT:
                continue
            touching += 1
            _u0, _u1, bn0, bn1 = _proj(quad, r["ang"])
            if bn0 >= p["n0"] - JOIN_FACE_PT and bn1 <= p["n1"] + JOIN_FACE_PT:
                inside.append((p["n1"] - p["n0"]) / ppi)
    if inside:
        return {"stands": STANDS_IN_WALL,
                "stands_why": f"it lies within the {max(inside):.1f} in thickness of a wall it touches: that wall's end or a "
                              f"piece of it, not a column"}
    if not touching:
        return {"stands": STANDS_FREE, "stands_why": "it touches no wall"}
    return {"stands": STANDS_OUT, "stands_why": f"it stands out past the faces of the {touching} wall bod{'y' if touching == 1 else 'ies'} it touches"}


# -- a column size printed on the drawing (ruling 2026-12-22, A ii) -----------------------------------------------------
#: one size figure: inches (12, 12", 12 IN), or feet and inches (1'-0", 1' 6"). The whole figure must read; nothing is guessed.
_FIG = r"""(?:(\d{1,2})\s*'\s*-?\s*(\d{1,2}(?:\.\d+)?)\s*(?:"|IN\b\.?)?|(\d{1,2}(?:\.\d+)?)\s*(?:"|IN\b\.?)?)"""
_BY = r"\s*[X\u00d7]\s*"
#: the column words: COLUMN, COLUMNS, COL., COLS, with an optional material word before (CONC., CONCRETE, C.I.P., R.C.)
_COLW = r"(?:(?:CONC(?:RETE)?\.?|C\.?I\.?P\.?|R\.?C\.?|REINF(?:ORCED)?\.?)\s+)?COL(?:UMN)?S?\b\.?"
_SIZE_COL = re.compile(_FIG + _BY + _FIG + r"\s*" + _COLW)
_COL_SIZE = re.compile(_COLW + r"\s*(?:SIZE\s*)?[:=\-]?\s*" + _FIG + _BY + _FIG)
#: a line that names any of these is about something else, never a column size
_NOT_COLUMN = re.compile(r"\b(DOOR|WINDOW|OPENING|OPNG|LOUVER|LOUVRE|DUCT|SLEEVE|GRILLE|DIFFUSER|FOOTING|FTG|PANEL|TILE)S?\b")
#: a printed size matches a measured one within this many inches on each side
PRINTED_MATCH_IN = THICK_MATCH_IN


def _fig_in(ft, inch, plain) -> float:
    return float(ft) * 12.0 + float(inch) if ft is not None else float(plain)


def _lines(boxes: Sequence[tuple]) -> List[str]:
    """The page's words as printed lines: words of one direction whose centre lines agree within LINE_BAND_PT and whose gap
    along the line is at most LINE_GAP_EM text heights, in reading order."""
    by: Dict[str, List[Tuple[float, float, float, float, str]]] = defaultdict(list)
    for b in boxes:
        t, x0, y0, x1, y1, d = b[:6]
        if d in ("ltr", "rtl"):
            a0, a1 = (x0, x1) if d == "ltr" else (-x1, -x0)
            by[d].append(((y0 + y1) / 2.0, a0, a1, abs(y1 - y0), str(t)))
        else:
            a0, a1 = (-y1, -y0) if d == "btt" else (y0, y1)
            by[d].append(((x0 + x1) / 2.0, a0, a1, abs(x1 - x0), str(t)))
    out = []
    for d, ws in by.items():
        ws.sort()
        bands: List[List[Tuple[float, float, float, float, str]]] = []
        for w in ws:
            if bands and abs(bands[-1][-1][0] - w[0]) <= LINE_BAND_PT:
                bands[-1].append(w)
            else:
                bands.append([w])
        for band in bands:
            band.sort(key=lambda w: w[1])
            cur = [band[0]]
            for w in band[1:]:
                if w[1] - cur[-1][2] > LINE_GAP_EM * max(w[3], cur[-1][3], 1.0):
                    out.append(" ".join(x[4] for x in cur))
                    cur = []
                cur.append(w)
            out.append(" ".join(x[4] for x in cur))
    return out


#: words of one printed line: centre lines within this (pt), gaps within this many text heights
LINE_BAND_PT = 3.0
LINE_GAP_EM = 1.5


def printed_column_sizes(boxes: Sequence[tuple]) -> List[Dict[str, Any]]:
    """Every column size printed on the page: [{"text", "size_in": [short, long]}]. A size is a column size only where the
    line prints it beside a column word ("12" x 24" CONC. COLUMN", "COLUMN SIZE: 12x24") and names no door, window, opening,
    duct or the like. A door's "36" x 84"" is never one."""
    out = []
    for line in _lines(boxes):
        u = line.upper().replace("\u201d", '"').replace("\u2019", "'").replace("''", '"')
        if _NOT_COLUMN.search(u):
            continue
        for rx in (_SIZE_COL, _COL_SIZE):
            for m in rx.finditer(u):
                g = m.groups()
                a, b = _fig_in(g[0], g[1], g[2]), _fig_in(g[3], g[4], g[5])
                if a > 0 and b > 0:
                    out.append({"text": m.group(0).strip(), "size_in": sorted([a, b])})
    return out


def printed_size_of(size_in: Sequence[float], printed: Sequence[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """The printed column size this body's measured size is (each side within PRINTED_MATCH_IN), or None."""
    a, b = sorted(float(v) for v in size_in)
    for p in printed:
        if abs(p["size_in"][0] - a) <= PRINTED_MATCH_IN and abs(p["size_in"][1] - b) <= PRINTED_MATCH_IN:
            return {"text": p["text"], "size_in": p["size_in"]}
    return None


def finalize(rows: List[Dict[str, Any]], leftovers: List[Dict[str, Any]], ppi: float) -> List[Dict[str, Any]]:
    """Mark the walls in DOUBT unproven (status UNPROVEN, `measured_status` / `measured_type` keep what was read) and add a
    row for every leftover that is bigger than a speck. A wall is in doubt when its thickness is no legend thickness (a stub
    is not asked), or when an end of it meets nothing - no wall, column, furring, window or door opening. Window
    walls (status window) are the window's. Returns the rows."""
    from lib.plan_walls import UNTYPED
    UNPROVEN = "unproven"
    for w in rows:
        if w["status"] == "window" or w["kind"] == "furring" and False:
            continue
        why = []
        if w["kind"] != "furring" and not w.get("thick_known") and not w.get("stub"):
            note = f"thickness drawn {w['thick_in']:.1f} inches, no such type in the legend"
            if w["thick_in"] > w.get("thick_cap", THICK_MAX_IN):
                # (thicker than any wall the legend draws: not read as one wall of an odd thickness)
                why.append(f"it is drawn {w['thick_in']:g}\" thick, thicker than any wall in the legend")
            else:
                # one painted body with its ends clear: its LENGTH is proven; only its TYPE is not shown
                w["thick_note"] = note
                w["thick_unlisted"] = True
        if w["kind"] == "partition" and w.get("skin") and not w.get("stub") and not w.get("tags"):
            # a chase skin that faces no other skin and is no furring: it belongs to no chase
            why.append(f"a {w['thick_in']:.2f} inch chase-skin thickness drawn as a wall of its own: no skin faces it across a chase's thickness and no concrete lies under it")
        if w.get("free_ends") and not w.get("stub"):
            why.append("an end of it meets no wall, column, window or door opening")
        if why:
            w["measured_status"], w["measured_type"] = w["status"], w.get("type")
            w["status"] = UNPROVEN
            w["why"] = "; ".join(why)
            w["proof_by"] = None
            w["proof_share"] = 0.0
    for lf in leftovers:
        if max(lf["size_in"]) <= SPECK_IN:
            continue
        r = lf["rect"]
        rows.append({"axis": "h" if r[2] - r[0] >= r[3] - r[1] else "v", "center_pt": round((r[1] + r[3]) / 2, 1),
                     "from_pt": r[0], "to_pt": r[2], "thick_in": round(min(lf["size_in"]), 2), "pieces": [r],
                     "drawn_lf": round(max(lf["size_in"]) / 12.0, 2), "joint_lf": 0.0, "opening_lf": 0.0,
                     "lf": round(max(lf["size_in"]) / 12.0, 2), "tags": [], "viewport": lf["viewport"],
                     "status": UNPROVEN, "type": None, "why": lf["reason"], "kind": "leftover", "thick_known": False,
                     "proof_by": None, "proof_share": 0.0, "stub": False})
    return rows


def accounting(read: Dict[str, Any], rows: Sequence[Dict[str, Any]], ppi: float) -> Dict[str, Any]:
    """What became of the wall paint: total core-paint area on the plan, the share lying under the FINAL walls' faces
    (geometry, not bookkeeping), the leftovers."""
    from shapely.geometry import Polygon
    from shapely.ops import unary_union
    tr = read["tr"]
    # (what is painted like a wall and was not read as one is wall paint too: it is in the account, under no wall)
    not_read = [u_["poly"] for u_ in tr.get("undotted") or ()]
    paint_polys = list(not_read)
    cores = read["paint"]["core"]
    for s in tr["inside"]:
        if s["colour"] in cores:
            paint_polys.append(s["poly"])
    total = sum(p.area for p in paint_polys)
    quads = []
    for w in rows:
        if w.get("kind") == "leftover":
            continue
        for k, r in enumerate(w["pieces"]):
            q = (w.get("quads") or [None] * len(w["pieces"]))[k]
            quads.append(Polygon(q) if q else Polygon([(r[0], r[1]), (r[2], r[1]), (r[2], r[3]), (r[0], r[3])]))
    for c in read["columns"]:
        r = c["rect"]
        quads.append(Polygon(c["quad"]) if c.get("quad") else Polygon([(r[0], r[1]), (r[2], r[1]), (r[2], r[3]), (r[0], r[3])]))
    for wr in (list(read["cl"].get("wraps", ())) + list(read["cl"].get("face_strips", ()))
               + list(read["cl"].get("face_framed", ()))):
        for f in _face_pieces(wr):
            quads.append(Polygon(_unproj(wr["ang"], *f[:2], f[2], f[3])))
    for sl in read["cl"].get("slivers", ()):
        for f in _face_pieces(sl):
            quads.append(Polygon(_unproj(sl["ang"], *f[:2], f[2], f[3])))
    for cp in read.get("corner_pieces", ()):
        r = cp["rect"]
        quads.append(Polygon([(r[0], r[1]), (r[2], r[1]), (r[2], r[3]), (r[0], r[3])]))
    cover = unary_union([q.buffer(0.4) for q in quads]) if quads else None
    under = 0.0
    if cover is not None:
        for p in paint_polys:
            under += p.intersection(cover).area
    left = read["leftovers"]
    big = [l for l in left if max(l["size_in"]) > SPECK_IN]
    return {"paint_pt2": round(total, 1), "under_walls_pt2": round(under, 1),
            "share": round(under / total, 4) if total else 1.0,
            "slivers": len(read["cl"].get("slivers", ())), "corner_pieces": len(read.get("corner_pieces", ())),
            "leftovers": len(left), "leftovers_over_speck": len(big),
            "leftover_pt2": round(sum(l["area_pt2"] for l in left), 2),
            "not_read_pt2": round(sum(p.area for p in not_read), 2)}


# -- the type, from what the drawing itself says --------------------------------

#: a gap along one line that a door, window or crossing wall can make between pieces of the SAME wall
LINE_GAP_IN = 120.0
#: the same wall on another floor: the plan repeats to within this many points of position, a few hundredths of a foot of
#: length and a few tenths of an inch of thickness
FLOOR_POS_PT = 3.5
FLOOR_LEN_FT = 0.3
FLOOR_THICK_IN = 0.3


def _eligible(w: Dict[str, Any], stubs: bool = False) -> bool:
    """`stubs`: a short piece too (its thickness may be a jamb detail's: only where the rule asks it of the wall's own line)."""
    return (w.get("proof_by") == PROOF_BY and w.get("kind") in ("partition", "concrete", "chase") and not w.get("quads")
            and w.get("status") in ("typed", "untyped") and (stubs or not w.get("stub")) and not w.get("tag_conflict") and not w.get("no_guess")
            and not (w.get("unattached_near") and w.get("type_by") != "tag"))


def _by_drawing(w: Dict[str, Any]) -> bool:
    """A type the DRAWING names for this wall itself: a tag that reaches it, or one of the rules below from such a tag."""
    return bool(w.get("type")) and w.get("type_by") in ("tag", "same line", "other floor")


#: does a wall of ANOTHER kind or thickness standing on the line between two pieces stop the same-line rule? It does by
#: the rule's own words ("nothing else stands on the line between them"); measured on Baily it changes the type of
#: a few walls per floor, so it is held OFF until the lead rules on it after the sealed measurement (the tests turn it on).
SAME_LINE_CHECKS_BETWEEN = False


def _near(w: Dict[str, Any], x: float, y: float) -> bool:
    for q in w.get("pieces") or []:
        if math.hypot(max(q[0] - x, 0.0, x - q[2]), max(q[1] - y, 0.0, y - q[3])) <= TAG_NEAR_PT:
            return True
    return False


def _blocked(walls: Sequence[Dict[str, Any]], a: Dict[str, Any], c: Dict[str, Any], b: Dict[str, Any], ppi: float) -> bool:
    """True when ANOTHER wall of the same direction stands ON the line, in the gap between pieces `c` and `b`, and is not one
    of the line's own pieces (another thickness or kind): the line is then interrupted by a different wall, not by a door.
    (A wall that meets the line from the side, a T, does not interrupt it.)"""
    g0, g1 = (c["to_pt"], b["from_pt"]) if c["to_pt"] <= b["from_pt"] else (b["to_pt"], c["from_pt"])
    for o in walls:
        if o is a or o is b or o is c or o.get("status") == "window" or o.get("axis") != a["axis"]:
            continue
        if o.get("kind") == a["kind"] and abs(o["thick_in"] - a["thick_in"]) <= 0.5:
            continue                                  # one of the line's own pieces: the tags decide those
        if abs(o["center_pt"] - a["center_pt"]) > max(o["thick_in"], a["thick_in"]) / 2.0 * ppi:
            continue
        if min(o["to_pt"], g1) - max(o["from_pt"], g0) > 0.5:
            return True
    return False


def touching_overlap_ft(walls: Sequence[Dict[str, Any]], ppi: float) -> float:
    """Feet where two walls of the same kind and direction lie SIDE BY SIDE with their long faces touching (within
    LAYER_GAP_PT) and overlap along their length: such a stretch is one wall, and counting both is a double count. A drawn gap
    between two walls (a real double wall) is more than LAYER_GAP_PT and is not counted. Furring and windows are left out."""
    ws = [w for w in walls if w.get("status") != "window" and w.get("axis") in ("h", "v") and not w.get("quads")
          and w.get("kind") != "furring" and w.get("proof_by") == PROOF_BY]
    tot = 0.0
    for i, a in enumerate(ws):
        for b in ws[i + 1:]:
            if a["axis"] != b["axis"] or a["kind"] != b["kind"]:
                continue
            a0, a1 = a["center_pt"] - a["thick_in"] * ppi / 2, a["center_pt"] + a["thick_in"] * ppi / 2
            b0, b1 = b["center_pt"] - b["thick_in"] * ppi / 2, b["center_pt"] + b["thick_in"] * ppi / 2
            if min(abs(a1 - b0), abs(b1 - a0)) > LAYER_GAP_PT:
                continue
            ov = min(a["to_pt"], b["to_pt"]) - max(a["from_pt"], b["from_pt"])
            if ov > 1.0:
                tot += ov / ppi / 12.0
    return round(tot, 2)


INFERRED_BY = ("legend", "legend thickness", "same line", "other floor", "room rule")


#: a tag stands beside the wall it is nearest to, and any other wall no more than this much farther (points)
NEAREST_TIE_PT = 6.0


def walls_a_tag_stands_beside(ds: Sequence[Tuple[float, int]]) -> List[Tuple[float, int]]:
    """`ds`: (distance, wall) of every wall, nearest first. The walls a tag with no leader stands beside: the nearest, if within
    TAG_NEAR_PT, and any other within NEAREST_TIE_PT of it."""
    if not ds or ds[0][0] > TAG_NEAR_PT:
        return []
    return [(d, k) for d, k in ds if d <= TAG_NEAR_PT and d <= ds[0][0] + NEAREST_TIE_PT]


_WALL_TAG_WORD = re.compile(r"^(?:[WPSC]|CMU|FW)\d{1,2}[A-Z]?$")


def is_wall_type_symbol(u: Dict[str, Any], legend: Dict[str, Any]) -> bool:
    """Only a tag drawn in the legend's WALL TYPE symbol (the square-ish diamond, of a type the legend lists) is a wall tag. A
    window or door mark (an elongated hexagon, a mark with no diamond), a room number, a grid bubble or a callout is not."""
    # (the plan may tag a type the legend does not print - P1G, W3 - so the test is the word and the SHAPE, not the legend's list)
    if not _WALL_TAG_WORD.match(norm_tag_text(u.get("text"))) and norm_tag_text(u.get("text")) not in ((legend or {}).get("by_tag") or {}):
        return False
    b = u.get("box") or ()
    if len(b) == 4:
        w, h = b[2] - b[0], b[3] - b[1]
        if w <= 0 or h <= 0 or max(w, h) > 40.0 or max(w, h) / min(w, h) > 1.8:
            return False
    return True


def conflict_words(c: Dict[str, Any]) -> str:
    """A tag whose leader lands on a wall that the legend draws as another kind or thickness: the drawings disagree."""
    leg = "/".join(f"{x:g}" for x in c.get("legend_in") or []) or "?"
    if c.get("wall_kind") and (c["wall_kind"] != "concrete" or c.get("legend_kind") == "concrete"):
        return (f"tagged {c['tag']}, drawn {c['measured_in']:g} inches thick; the legend gives {c['tag']} as {leg} inches: "
                f"type not chosen")
    return (f"tag {c['tag']} points at this concrete wall, but the legend gives {c['tag']} as a {leg} inch {c.get('legend_kind') or 'framed'} wall "
            f"and this wall is {c['measured_in']:g} inch concrete: type not chosen, ask the architect")


def norm_tag_text(text: str) -> str:
    t = re.sub(r"\s+", "", str(text or "").upper())
    return re.sub(r"^([A-Z]+)-(\d)", r"\1\2", t)


#: a name printed for OUTSIDE space is not a room: a face that looks onto it is the building's outer face
OUTSIDE_SPACE = re.compile(r"\b(PARKING\s+LOT|LOT|YARD|COURT|COURTYARD|BALCONY|TERRACE|PATIO|GARDEN|LIGHT\s*WELL|AIR\s*SHAFT|"
                           r"OUTDOOR|SIDEWALK|STREET|ALLEY|DECK)\b", re.I)
#: a room name found farther than this from the face (points; 15 ft at 1.125 pt/in = 203) is not what the face looks onto: it is a name
#: across a gap between wings, seen through a window opening
FAR_LABEL_PT = 203.0


def _is_room_side(side: Sequence[Any], q: Sequence[float]) -> bool:
    if not side or not isinstance(side[0], str) or not side[0].strip():
        return False
    if OUTSIDE_SPACE.search(side[0]):
        return False
    if len(side) >= 3 and q is not None:
        d = math.hypot(max(q[0] - side[1], 0.0, side[1] - q[2]), max(q[1] - side[2], 0.0, side[2] - q[3]))
        if d > FAR_LABEL_PT:
            return False
    return True


def rooms_both_sides(w: Dict[str, Any]) -> bool:
    """True when a long face of the wall looks onto a named room on each of its two sides (an inside wall)."""
    if any(any(oa) for oa in w.get("open_air") or []):
        return False                              # a face onto the open air: an outside wall
    for lk, q in zip(w.get("looks") or [], w.get("pieces") or []):
        if len(lk) >= 2 and all(_is_room_side(side, q) for side in lk[:2]):
            if tuple(lk[0][:3]) != tuple(lk[1][:3]):      # (the SAME label found on both faces is one room, not two)
                return True
    return False


def enforce_inference_rules(walls: Sequence[Dict[str, Any]], legend: Dict[str, Any]) -> List[Dict[str, Any]]:
    """A type the drawing did not TAG on this wall is never an outside wall's when rooms are on both sides of it: a type whose
    legend words say EXT. / STUCCO (and not INTERIOR) is an outside wall's. Such an inferred type is taken back (the wall is
    left untyped, with the reason). Run after every step that infers a type. -> [{rect, type, by, lf}] the types taken back."""
    ext = {r["tag"] for r in (legend or {}).get("rows") or [] if r.get("exterior")}
    back = []
    for w in walls:
        # A GUESS NEVER BEATS A TAG (ruled 2026-12-23): a type this wall's own tag did not give is taken back when a leader
        # of a tag that names no wall, that the legend does not define, or of another type reaches it
        # (furring is a kind, not a type a tag gives: a leader to the wall behind it crosses it)
        if w.get("type") and w.get("type") != "furring" and w.get("type_by") not in (None, "tag") \
                and w.get("status") == "typed":
            bad = sorted({(t, st) for t, st in w.get("tag_leaders") or ()
                          if st in ("unattached", "unknown") or t != w["type"]})
            if bad:
                t, st = bad[0]
                back.append({"rect": [round(v, 1) for v in w["pieces"][0]], "type": w["type"], "by": w["type_by"],
                             "lf": round(w["lf"], 2)})
                w["type_note"] = (f"type not chosen: tag {t}'s leader reaches this wall, and it is not settled which wall it "
                                  f"names" if st == "unattached" else
                                  f"type not chosen: tag {t}'s leader reaches this wall, and the legend does not define {t}"
                                  if st == "unknown" else
                                  f"type not chosen: tag {t}'s leader reaches this wall, so it is not typed {w['type']} by "
                                  f"{w['type_by']}")
                w["status"], w["type"], w["type_by"], w["why"] = "untyped", None, None, ""
                continue
        if w.get("type") in ext and w.get("type_by") in INFERRED_BY and w.get("proof_by") == PROOF_BY and rooms_both_sides(w):
            back.append({"rect": [round(v, 1) for v in w["pieces"][0]], "type": w["type"], "by": w["type_by"], "lf": round(w["lf"], 2)})
            w["type_note"] = (f"type not chosen: {w['type']} is an outside wall in the legend (its words say EXT. or STUCCO), and this wall has a "
                              "named room on each side")
            w["status"], w["type"], w["type_by"], w["why"] = "untyped", None, None, ""
    return back


#: a type is not carried along a line onto a wall that a tag of ANOTHER type stands this near (a closet's own tag)
TAG_NEAR_PT = 60.0


GUESSED_BY = ("legend", "legend thickness")


def rival_types(walls: Sequence[Dict[str, Any]], w: Dict[str, Any]) -> List[str]:
    """The types TAGGED on `walls` that are painted and as thick as `w`: what "the legend's only type of this paint and
    thickness" has to be the only one of. A tagged type the legend does not print takes the thickness of the wall its tag
    settles on."""
    look = w.get("paint_look")
    return sorted({o["type"] for o in walls if o.get("type_by") == "tag" and o.get("status") == "typed" and o.get("type")
                   and o.get("kind") == w.get("kind") and abs(o["thick_in"] - w["thick_in"]) <= THICK_MATCH_IN
                   and (w.get("type_by") == "legend thickness" or look is None or o.get("paint_look") == look)})


def guess_among_the_tagged(floors: Sequence[Sequence[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    """THE LEGEND'S ONLY TYPE OF A PAINT AND THICKNESS IS A GUESS ONLY WHILE NO TAG ON ANY PLAN NAMES ANOTHER (2026-12-24):
    counted over the legend's entries AND every type tagged on the plans. Where two types share the paint and the thickness
    the guess is off on every floor and the walls are "type P2 or P3" (type_options). -> what was taken back."""
    every = [w for fl in floors for w in fl]
    back = []
    for w in every:
        if w.get("status") != "typed" or w.get("type_by") not in GUESSED_BY:
            continue
        r = [t for t in rival_types(every, w) if t != w["type"]]
        if not r:
            continue
        opts = list(w.get("type_options") or [])
        if not any(o["tag"] == w["type"] for o in opts):
            opts.insert(0, {"tag": w["type"], "says": ""})
        w["type_options"] = opts + [{"tag": t, "says": ""} for t in r if not any(o["tag"] == t for o in opts)]
        back.append({"rect": [round(v, 1) for v in w["pieces"][0]], "type": w["type"], "by": w["type_by"], "lf": round(w["lf"], 2)})
        w["type_note"] = (f"type not chosen: {w['type']} or {' or '.join(r)}: the plans tag walls painted and as thick as this one "
                          f"{' and '.join(r)}, so it is not {w['type']} by its look")
        w["status"], w["type"], w["type_by"], w["why"] = "untyped", None, None, ""
    return back


def hold_back_guesses(walls: Sequence[Dict[str, Any]], ppi: float) -> int:
    """NO GUESS TYPES A WALL ITS OWN TAG DOES NOT FIT, NOR THE WALL ITS LINE GOES ON TO (2026-12-24): from every wall whose tag
    is of another thickness (tag_conflict), along its line past the openings, each wall with no tag of its own is left with no
    type and marked "no_guess" (the tag): not by its paint, its thickness, its line, its room or another floor."""
    n = 0
    for a in walls:
        if not a.get("tag_conflict") or a.get("quads") or a.get("axis") not in ("h", "v"):
            continue
        chain, grow = [a], True
        while grow:
            grow = False
            for b in walls:
                if any(b is c for c in chain) or b.get("axis") != a["axis"] or b.get("quads") or b.get("kind") != a.get("kind"):
                    continue
                if abs(b["center_pt"] - a["center_pt"]) > 1.0 or abs(b["thick_in"] - a["thick_in"]) > 0.5:
                    continue
                if min(max(b["from_pt"] - c["to_pt"], c["from_pt"] - b["to_pt"]) for c in chain) <= LINE_GAP_IN * ppi:
                    chain.append(b)
                    grow = True
        tag = a["tag_conflict"]["tag"]
        for b in chain[1:]:
            if b.get("tag_conflict") or b.get("type_by") == "tag" or b.get("status") not in ("typed", "untyped"):
                continue
            b["no_guess"] = tag
            b["status"], b["type"], b["type_by"], b["why"] = "untyped", None, None, ""
            if b.get("type_options") and not any(norm_tag_text(o["tag"]) == tag for o in b["type_options"]):
                b["type_options"] = list(b["type_options"]) + [{"tag": tag, "says": "tagged on the wall this one goes on from"}]
            b["type_note"] = (f"type not chosen: it goes on the line of a wall tagged {tag} that is drawn in another thickness than "
                              f"the legend's {tag}")
            n += 1
    return n


def _furring_runs(walls: Sequence[Dict[str, Any]], ppi: float) -> None:
    """ONE FURRING, ONE TAG (2026-12-24): furring that goes on with the same two faces past the walls that meet it is one piece of
    work: a stretch with no tag, beside one tagged across nothing but such a wall, is of its type. Two tags: neither."""
    fur = [w for w in walls if w.get("kind") == "furring" and not w.get("quads") and w.get("axis") in ("h", "v") and w.get("pieces")]
    band = lambda w: (w["center_pt"] - w["thick_in"] * ppi / 2, w["center_pt"] + w["thick_in"] * ppi / 2)          # noqa: E731

    def met(a, b) -> bool:
        lo, hi = (a, b) if a["from_pt"] <= b["from_pt"] else (b, a)
        g0, g1 = lo["to_pt"], hi["from_pt"]
        if abs(a["center_pt"] - b["center_pt"]) > 0.3 or abs(a["thick_in"] - b["thick_in"]) > 0.25 or a["axis"] != b["axis"]:
            return False
        s0, s1 = band(a)
        return g1 - g0 <= 1.0 or any(
            w["axis"] != a["axis"] and band(w)[0] <= g0 + 1.0 and band(w)[1] >= g1 - 1.0 and w["from_pt"] <= s1 + 1.0 and w["to_pt"] >= s0 - 1.0
            for w in walls if w.get("axis") in ("h", "v") and not w.get("quads") and w.get("from_pt") is not None)
    left = list(fur)
    while left:
        run = [left.pop()]
        while True:
            more = [w for w in left if any(met(w, r) for r in run)]
            if not more:
                break
            run += more
            left = [w for w in left if not any(w is m for m in more)]
        tags = {str(t) for w in run for t in w.get("tags") or []}
        if len(tags) != 1:
            continue
        t = next(iter(tags))
        for w in run:
            if not w.get("tags"):
                w.update(type=t, type_by="same line", type_note=f"type read from the same furring, tagged {t} past the wall that meets it")


def infer_same_line(walls: Sequence[Dict[str, Any]], ppi: float, near_tags: Optional[Sequence[Tuple[str, float, float]]] = None,
                    legend_in: Optional[Dict[str, Sequence[float]]] = None) -> int:
    """A wall with no tag of its own that runs on through the SAME LINE as a tagged wall - same direction, same centre line,
    same thickness, same kind, pieces apart by no more than a door or window (LINE_GAP_IN), nothing else between them on the
    line - is that wall: it takes its type. Two different tags on one such chain: nothing is taken. A pier shorter than
    STUB_MAX_IN between two openings of that line is of it as well, and its tag is the line's (2026-12-24). A wall drawn
    exactly as thick as another type of the legend (`legend_in`) is that wall's line, not this one's. -> how many typed."""
    from lib.plan_walls import another_type
    one_in = {t: th[0] for t, th in (legend_in or {}).items() if len(th) == 1}
    _furring_runs(walls, ppi)
    hold_back_guesses(walls, ppi)
    items = [w for w in walls if _eligible(w, stubs=True) and w["axis"] in ("h", "v")]
    done = 0
    used = set()
    for a in items:
        if id(a) in used:
            continue
        chain = [a]
        used.add(id(a))
        grow = True
        while grow:
            grow = False
            for b in items:
                if id(b) in used or b["axis"] != a["axis"] or b["kind"] != a["kind"]:
                    continue
                if abs(b["center_pt"] - a["center_pt"]) > 1.0 or abs(b["thick_in"] - a["thick_in"]) > 0.5:
                    continue
                gaps = [(max(b["from_pt"] - c["to_pt"], c["from_pt"] - b["to_pt"]), c) for c in chain]
                gap, near = min(gaps, key=lambda t: t[0])
                if gap <= LINE_GAP_IN * ppi and not (SAME_LINE_CHECKS_BETWEEN and gap > 0 and _blocked(walls, a, near, b, ppi)):
                    chain.append(b)
                    used.add(id(b))
                    grow = True
        tags = {c["type"] for c in chain if c.get("type_by") == "tag"}
        if len(tags) != 1:
            continue
        t = next(iter(tags))
        n = sum(1 for c in chain if c.get("type_by") == "tag")
        own = [float(c["thick_in"]) for c in chain if c.get("type_by") == "tag"]
        for c in chain:
            if c.get("type_by") != "tag" and all(another_type(float(c["thick_in"]), x, one_in, 1.0) for x in own):
                continue
            # (a tag on this very line, across a door, ranks above what the legend would give by its look)
            if c.get("type") == t or (c.get("type") and c.get("type_by") not in GUESSED_BY) or c["status"] not in ("untyped", "typed"):
                continue
            if any(tt != t and _near(c, tx, ty) for tt, tx, ty in (near_tags or ())):
                c["status"], c["type"], c["type_by"] = "untyped", None, None
                c["type_note"] = f"type not chosen: a tag of another type stands within {TAG_NEAR_PT:.0f} points of this wall"
                continue
            c["status"], c["type"], c["why"], c["type_by"] = "typed", t, "", "same line"
            c["type_note"] = (f"type read from the same wall line, not tagged on this wall: the same {c['thick_in']:.0f} inch wall "
                              f"runs on through this line from {n} piece(s) tagged {t}; nothing else stands on the line between them")
            done += 1
    return done


def _legend_map(legend: Optional[Dict[str, Any]]) -> Optional[Dict[str, Tuple[float, ...]]]:
    """{tag: sorted thicknesses} of a legend, or None when it was not read at all."""
    rows = (legend or {}).get("rows")
    if not rows:
        return None
    out: Dict[str, set] = defaultdict(set)
    for r in rows:
        if r.get("thickness_in") is None:
            return None                              # a row with no thickness: the legend was not fully read
        out[r["tag"]].add(round(float(r["thickness_in"]), 1))
    return {k: tuple(sorted(v)) for k, v in out.items()}


def infer_across_floors(floors: Sequence[Sequence[Dict[str, Any]]], legends: Optional[Sequence[Optional[Dict[str, Any]]]] = None,
                        labels: Optional[Sequence[str]] = None) -> Tuple[int, List[Dict[str, Any]]]:
    """A wall with no type whose twin on another floor (same kind and direction, same place to FLOOR_POS_PT, same length and
    thickness) is typed by the drawing takes that type; twins of different types: nothing is taken and the case is listed.
    -> (how many typed, [conflicts])."""
    pool = [[w for w in fl if _eligible(w)] for fl in floors]
    maps = [_legend_map(lg) for lg in (legends or [None] * len(floors))]
    done, conflicts = 0, []
    for i, fl in enumerate(pool):
        for w in fl:
            if w.get("type"):
                continue
            twins = []
            for j, other in enumerate(pool):
                if j == i:
                    continue
                # GUARD: a tag means the same wall only when both floors print the same legend (a P2 that is 4 in on one sheet and
                # 6 in on another is two walls); a legend that was not read, or that differs at all, takes nothing
                if maps[i] is None or maps[j] is None or maps[i] != maps[j]:
                    continue
                best = None
                for x in other:
                    if not _by_drawing(x) or x["axis"] != w["axis"] or x["kind"] != w["kind"]:
                        continue
                    if (abs(x["center_pt"] - w["center_pt"]) <= FLOOR_POS_PT and abs(x["from_pt"] - w["from_pt"]) <= FLOOR_POS_PT
                            and abs(x["to_pt"] - w["to_pt"]) <= FLOOR_POS_PT and abs(x["thick_in"] - w["thick_in"]) <= FLOOR_THICK_IN
                            and abs(x["lf"] - w["lf"]) <= FLOOR_LEN_FT):
                        d = abs(x["center_pt"] - w["center_pt"]) + abs(x["from_pt"] - w["from_pt"])
                        if best is None or d < best[0]:
                            best = (d, x, j)
                if best:
                    twins.append(best)
            types = {t[1]["type"] for t in twins}
            if len(types) == 1:
                t = next(iter(types))
                w["status"], w["type"], w["why"], w["type_by"] = "typed", t, "", "other floor"
                names = [(labels[tw[2]] if labels and labels[tw[2]] else "another floor") for tw in twins]
                w["type_note"] = (f"type read from the same wall on the {' and the '.join(names)}, not tagged on this floor: "
                                  f"it is tagged {t} there (same place, length and thickness; both floors print the same legend)")
                done += 1
            elif len(types) > 1:
                conflicts.append({"rect": [round(v, 1) for v in w["pieces"][0]], "types": sorted(types)})
    return done, conflicts


def by_thickness(walls: Sequence[Dict[str, Any]], legend: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Feet of wall by thickness for the walls whose TYPE is not shown (status untyped), each with the legend entries of that
    thickness quoted: what the takeoff can say without a type ("4 inch partitions, type P2 or P3: 180 ft")."""
    rows = legend.get("rows") or []
    buckets: Dict[Tuple[str, float], List[float]] = {}
    for w in walls:
        if w.get("status") != "untyped" or w.get("proof_by") != PROOF_BY:
            continue
        t = round(w["thick_in"] * 2) / 2.0
        k = (w["kind"], t)
        from lib.plan_walls import wall_lf
        buckets.setdefault(k, []).append(wall_lf(w))       # THE wall's length: with what it carries from column faces
    out = []
    for (kind, t), lfs in sorted(buckets.items(), key=lambda kv: (kv[0][0], kv[0][1])):
        opts = {o["tag"] for w in walls if w.get("status") == "untyped" and w.get("kind") == kind
                and round(w["thick_in"] * 2) / 2.0 == t for o in w.get("type_options") or []}
        cands = [r for r in rows if abs(r["thickness_in"] - t) <= THICK_MATCH_IN and (not opts or r["tag"] in opts)]
        out.append({"kind": kind, "thickness_in": t, "lf": round(sum(lfs), 1), "pieces": len(lfs),
                    "legend": [{"tag": r["tag"], "says": r.get("text", "")} for r in cands]})
    return out


#: a room NAME is a rule for the type only when at least this many walls the drawing TAGGED stand beside it and every one of
#: them has the same type
ROOM_RULE_MIN = 3


def _room_names(w: Dict[str, Any]) -> set:
    out = set()
    for lk in w.get("looks") or []:
        for side in lk:
            if side and isinstance(side[0], str) and side[0].strip():
                out.add(re.sub(r"[#\d\s]+$", "", side[0].strip().upper()))
    return out


def infer_by_room(floors: Sequence[Sequence[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    """MEASURED from the drawing's own tags, never assumed: for each room name, the types of the TAGGED partitions that stand
    beside a room of that name, over every floor. A name with at least ROOM_RULE_MIN tagged walls, all of one type, is a rule
    of this set (Baily: every tagged wall beside STAIRS is P1B): an untyped partition of the same thickness beside that name
    takes the type, said so with the count. Names that disagree among themselves on a wall, or whose tagged walls differ,
    type nothing. -> [{"room", "type", "n", "typed"}] the rules found."""
    tagged: Dict[str, Counter] = defaultdict(Counter)
    thick: Dict[str, List[float]] = defaultdict(list)
    for fl in floors:
        for w in fl:
            if w.get("kind") == "partition" and w.get("type_by") == "tag" and w.get("proof_by") == PROOF_BY:
                for n in _room_names(w):
                    tagged[n][w["type"]] += 1
                    thick[n].append(w["thick_in"])
    rules = {n: (next(iter(c)), sum(c.values())) for n, c in tagged.items() if len(c) == 1 and sum(c.values()) >= ROOM_RULE_MIN}
    found = []
    typed = Counter()
    for fl in floors:
        for w in fl:
            if not _eligible(w) or w.get("type") or w.get("kind") != "partition":
                continue
            hit = {rules[n][0]: n for n in _room_names(w) if n in rules and abs(w["thick_in"] - float(np.median(thick[n]))) <= THICK_MATCH_IN}
            if len(hit) != 1:
                continue
            t, n = next(iter(hit.items()))
            w["status"], w["type"], w["why"], w["type_by"] = "typed", t, "", "room rule"
            w["type_note"] = (f"type read by a rule measured on this set, not tagged on this wall: every one of the {rules[n][1]} walls the "
                              f"drawing tags beside a room named {n} is {t}; this {w['thick_in']:.0f} inch wall stands beside one")
            typed[n] += 1
    for n, (t, k) in sorted(rules.items()):
        found.append({"room": n, "type": t, "n": k, "typed": typed[n]})
    return found
