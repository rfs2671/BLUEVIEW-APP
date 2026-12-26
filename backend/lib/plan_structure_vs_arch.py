"""WHERE THE STRUCTURAL PLAN AND THE ARCHITECT'S PLAN DRAW THE CONCRETE DIFFERENTLY.

A structural column or shear wall that this app placed on an architectural (A) sheet is compared with the
concrete BODY the architect draws at the same place. Every difference is reported as a question for people:
"the two plans differ - ask the engineer and the architect". This module never says which plan is right.

  THE ARCHITECT'S CONCRETE PAINT IS LEARNED FROM THE SHEET'S OWN LEGEND, not taken from a constant. The wall
  legend is a stack of swatch cells with a description beside each. A paint is "concrete" when it is in the
  swatch of EVERY legend row whose description says CONCRETE and in NO row that does not (a stud wall's
  yellow is in rows that are not concrete; the grey is in all of the concrete rows and in no other). A sheet
  with no such legend is not compared, and says so.

  A BODY is one filled outline in that paint, kept as the outline the architect drew (its fill path, never the
  rendered picture): a white label box drawn over it (a parking stall number) hides nothing here.

  THE DIFFERENCES (a member can have several):
    same            sizes and place agree within the limits below
    different size  both sizes, from the drawn outlines, rounded to the inch (larger / smaller on the structural plan)
    turned          the long sides run the other way (not said of a near-square member)
    shifted         the structural outline is not inside the architect's body, by this many inches
    not drawn       the architect draws no concrete body at that place
    architect only  a concrete body the architect draws with no structural member

  THE LIMITS. A difference smaller than the measurement can resolve is "same":
    size   = the structural outline's pen width + the architect's edge width (both outlines are thick lines)
    shift  = the registration's worst anchor residual on that floor (true inches at the sheet's scale) + half
             the size limit
  Both are printed with the result, with their inputs.

  WHAT A DIFFERENCE HITS. The part of the structural outline that lies OUTSIDE the architect's body is where
  the structural plan puts concrete the architect's plan does not. When that part overlaps a door (its clear
  opening, its frame, its swing), a window, a parking stall line or an apartment box, the item says how much.
  Doors and windows are read by lib.plan_doors, read-only, from the A sheet's own drawn wall paints (the
  legend's, again).

Items are shaped to be added to a list a person reads: kind, floors, sheets, a plain sentence, and polygons
in both frames for a picture. Pure of the database; nothing here writes.
"""
from __future__ import annotations

import json
import math
import re
from collections import Counter, defaultdict
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np

from lib import plan_concrete_left_over as LO
from lib import plan_member_fit as MF
from lib import plan_member_ledger as ML
from lib import plan_parts as PARTS
from lib import plan_structural_concrete as SC

KIND = "structure_vs_architect"
NOTE = "the two plans differ: ask the engineer and the architect"
#: the shared registration rule assumes 1/4" = 1'-0" (1.5 pt per inch); its residuals are in that unit
REG_PT_PER_IN = 1.5
#: the architect's body edge is a hairline fill edge: its width (pt) when the page gives none
ARCH_EDGE_PT = 0.24
#: a body must be at least this thick (inches) to count as something the structure could be compared with
BODY_MIN_IN = 8.0
#: how far (inches) from a structural member's centre the architect's body is still looked for
SEARCH_IN = 36.0
#: raster step (points) for areas and overlaps
STEP = 0.5
#: legend swatch cells
SWATCH_W = (30.0, 130.0)
SWATCH_H = (8.0, 70.0)
#: the legend's rows are this close (points) down the sheet; a table elsewhere is another stack
LEGEND_GAP_PT = 160.0
#: a door's frame zone: past each jamb and each side of the wall (inches)
JAMB_IN, FRAME_SIDE_IN = 3.0, 2.0
#: a parking stall line is a bar this thin (inches) and this long (feet), at least this many alike
STALL_THICK_IN, STALL_LEN_FT, STALL_MIN = 6.0, 6.0, 6


# ══════════════════════════════════════════════════════════════════════════
# the legend: which paint is concrete
# ══════════════════════════════════════════════════════════════════════════

def _subpaths(d: dict) -> List[List[Tuple[float, float]]]:
    subs: List[List[Tuple[float, float]]] = []
    cur: List[Tuple[float, float]] = []
    for it in d["items"]:
        if it[0] == "l":
            a, b = tuple(it[1]), tuple(it[2])
            if cur and math.dist(cur[-1], a) > 0.5:
                subs.append(cur)
                cur = []
            if not cur:
                cur = [a]
            cur.append(b)
        else:
            if cur:
                subs.append(cur)
                cur = []
    if cur:
        subs.append(cur)
    return [s for s in subs if len(s) >= 4]


def _fill(d: dict) -> Optional[Tuple[int, int, int]]:
    c = d.get("colour")
    return tuple(int(v) for v in c) if d.get("filled") and c else None


def learn_paint(page) -> Dict[str, Any]:
    """{"concrete": [fill, ...], "rows": n, "evidence": str} from the legend, or {"concrete": [], "why": ...}."""
    cells = []
    for d in page.drawings:
        f = _fill(d)
        r = d["rect"]
        if f and f != (255, 255, 255) and SWATCH_W[0] < r[2] - r[0] < SWATCH_W[1] and SWATCH_H[0] < r[3] - r[1] < SWATCH_H[1]:
            cells.append((r, f))
    if len(cells) < 4:
        return {"concrete": [], "why": "no wall legend (a stack of paint swatches) is drawn on the sheet"}
    # the swatch column: the most cells sharing a left edge (within 8 pt)
    cols = defaultdict(list)
    for r, f in cells:
        cols[round(r[0] / 8.0)].append((r, f))
    col = max(cols.values(), key=len)
    for k, v in cols.items():                                  # a swatch drawn a little inside its cell
        if v is not col and abs(k - round(col[0][0][0] / 8.0)) <= 1:
            col = col + v
    if len({f for _r, f in col}) < 2 or len(col) < 4:
        return {"concrete": [], "why": "the wall legend has too few swatches to tell a paint apart"}
    # rows: swatches whose vertical centres agree within 6 pt
    col.sort(key=lambda rf: (rf[0][1] + rf[0][3]) / 2)
    rows: List[dict] = []
    for r, f in col:
        yc = (r[1] + r[3]) / 2
        if rows and abs(rows[-1]["yc"] - yc) <= 6.0:
            rows[-1]["fills"].add(f)
            rows[-1]["x1"] = max(rows[-1]["x1"], r[2])
        else:
            rows.append({"yc": yc, "fills": {f}, "x1": r[2], "words": []})
    try:
        boxes = page.directed_word_boxes
    except Exception:
        boxes = []
    for t, x0, y0, x1, y1, _dr in boxes:
        yc = (y0 + y1) / 2
        best = min(rows, key=lambda row: abs(row["yc"] - yc))
        if abs(best["yc"] - yc) <= 26.0 and best["x1"] + 2 <= x0 <= best["x1"] + 260:
            best["words"].append(str(t).upper())
    rows = [row for row in rows if row["words"]]              # a swatch with no description beside it is not a legend row
    # the legend is the vertically contiguous stack (no gap over LEGEND_GAP_PT) that holds the CONCRETE rows
    stacks: List[List[dict]] = []
    for row in rows:
        if stacks and row["yc"] - stacks[-1][-1]["yc"] <= LEGEND_GAP_PT:
            stacks[-1].append(row)
        else:
            stacks.append([row])
    if stacks:
        rows = max(stacks, key=lambda st: sum(any(w.startswith("CONCRETE") for w in r["words"]) for r in st))
    conc = [row for row in rows if any(w.startswith("CONCRETE") for w in row["words"])]
    rest = [row for row in rows if row not in conc]
    if not conc:
        return {"concrete": [], "why": "no legend row describes a concrete wall"}
    fills = set.intersection(*[row["fills"] for row in conc])
    for row in rest:
        fills -= row["fills"]
    if not fills:
        return {"concrete": [], "why": "no paint is in every concrete legend row and in no other row"}
    allfills = sorted(set().union(*[row["fills"] for row in rows]))
    block = any(re.match(r"(CMU|C\.M\.U|BLOCK|MASONRY|BRICK)", re.sub(r"^\W+", "", w)) for row in conc for w in row["words"])
    return {"concrete": sorted(fills), **({"block": True} if block else {}), "wall_paints": allfills, "legend_cells": [list(r) for r, _f in col], "rows": len(conc), "legend_rows": len(rows),
            "evidence": f"paint {sorted(fills)} is in all {len(conc)} legend rows that say CONCRETE and in none of the "
                        f"other {len(rest)}"}


# ══════════════════════════════════════════════════════════════════════════
# outlines
# ══════════════════════════════════════════════════════════════════════════

_ANGLES = np.arange(0.0, 90.0, 0.25)
_COS, _SIN = np.cos(np.radians(_ANGLES))[None, :], np.sin(np.radians(_ANGLES))[None, :]


def min_rect(poly: Sequence[Sequence[float]]) -> Dict[str, Any]:
    """The smallest rectangle round an outline: sides (short, long) in points, the long side's angle (0-180),
    its centre, its corners, and the outline's area share of it (1.0 = an exact rectangle)."""
    P = np.array(poly, dtype=float)
    x, y = P[:, :1] * _COS + P[:, 1:2] * _SIN, -P[:, :1] * _SIN + P[:, 1:2] * _COS
    lo_x, lo_y, hi_x, hi_y = x.min(0), y.min(0), x.max(0), y.max(0)
    a = (hi_x - lo_x) * (hi_y - lo_y)
    k = int(np.argmax(a <= a.min() + 1e-6))                    # the first of the angles that are as good
    th, x0, y0, x1, y1 = float(_ANGLES[k]), float(lo_x[k]), float(lo_y[k]), float(hi_x[k]), float(hi_y[k])
    w, h = x1 - x0, y1 - y0
    corners = SC._rot([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], th, inv=True)
    long_ang = th if w >= h else th + 90.0
    cx, cy = SC._rot([((x0 + x1) / 2, (y0 + y1) / 2)], th, inv=True)[0]
    return {"short": min(w, h), "long": max(w, h), "angle": long_ang % 180.0, "centre": (cx, cy),
            "corners": [(float(a_), float(b_)) for a_, b_ in corners],
            "fill_share": float(SC.area([tuple(p) for p in P])) / max(w * h, 1e-9)}


def _angle_gap(a: float, b: float) -> float:
    d = abs(a - b) % 180.0
    return min(d, 180.0 - d)


def _mask(poly, X: np.ndarray, Y: np.ndarray) -> np.ndarray:
    pts = np.stack([X.ravel(), Y.ravel()], 1)
    return SC.inside([tuple(p) for p in poly], pts).reshape(X.shape)


def _grid(polys: Sequence[Sequence[Sequence[float]]], pad: float = 0.0, only: Sequence[Sequence[Sequence[float]]] = ()):
    """The points of a raster over `polys`; with `only`, no more of the same raster than lies round those outlines (a wall round a whole building beside
    one column would else make it as big as the building)."""
    allp = np.vstack([np.array(p, dtype=float) for p in polys])
    lo, hi = allp.min(0) - pad, allp.max(0) + pad
    axes = [np.arange(lo[k], hi[k] + STEP, STEP) for k in (0, 1)]
    if only:
        part = np.vstack([np.array(p, dtype=float) for p in only])
        axes = [v[(v >= part[:, k].min() - pad - 2 * STEP) & (v <= part[:, k].max() + pad + 2 * STEP)] for k, v in enumerate(axes)]
    return np.meshgrid(*axes)


# ══════════════════════════════════════════════════════════════════════════
# the architect's sheet
# ══════════════════════════════════════════════════════════════════════════

def shared_paint(archs: Sequence[dict]) -> Optional[Dict[str, Any]]:
    """The concrete paint of a set, from the sheets whose OWN legend proves it: the fills every one of them calls concrete. None when
    no sheet proves one, or when two sheets disagree (one plan's concrete is another's stud wall: no paint can be lent)."""
    own = [a["paint"] for a in archs if a.get("paint", {}).get("concrete") and not a["paint"].get("lent")]
    if not own:
        return None
    fills = set.intersection(*[set(map(tuple, p["concrete"])) for p in own])
    other = set().union(*[set(map(tuple, p.get("wall_paints", []))) - set(map(tuple, p["concrete"])) for p in own])
    fills -= other
    if not fills:
        return None
    return {"concrete": sorted(fills), "wall_paints": sorted(other | fills), "legend_cells": [], "lent": True, "sheets": len(own), **({"block": True} if any(p.get("block") for p in own) else {}),
            "evidence": f"paint {sorted(fills)} is concrete in the legend of {len(own)} other plan{'s' if len(own) != 1 else ''} of this set"}


def paint_covers(arch: dict, members: Sequence[dict]) -> Tuple[int, int]:
    """(members the sheet's concrete bodies cover for the greater part, members there are): whether a paint lent by another sheet is
    really what THIS sheet paints the structural walls and columns with."""
    n = 0
    for m in members:
        X, Y = _grid([m["polygon_a"]])
        inM = _mask(m["polygon_a"], X, Y)
        got = np.zeros(X.shape, dtype=bool)
        for b in arch["bodies"]:
            if _bbox_hit(m["polygon_a"], b["polygon"]):
                got |= _mask(b["polygon"], X, Y)
        n += float((inM & got).sum()) > 0.5 * max(float(inM.sum()), 1.0)
    return n, len(members)


#: a fill is what the sheet paints concrete with, without a legend that says so, when it lies under this share of the structural columns and walls
#: (and at least this many of them), and this share of what it paints on that part of the plan is at them
PAINT_MIN, PAINT_SHARE, PAINT_AT_THEM = 6, 0.8, 0.5
LEGEND_PAGES = 4
NO_PAINT = "no legend shows which fill is concrete, and no one fill matches the structural columns and walls"


def paint_by_members(page, members: Sequence[dict], ppi: float) -> Optional[Dict[str, Any]]:
    """The one fill of a sheet that lies under nearly all the structural columns and walls placed on it and little else, as a paint. None when no
    fill does: it is then not known what the sheet draws as concrete."""
    if len(members) < PAINT_MIN:
        return None
    boxes = [_ring_box(m["polygon_a"]) for m in members]
    hit: Dict[Tuple[int, int, int], set] = defaultdict(set)
    for d in page.drawings:
        f = _fill(d)
        if not f or min(f) >= 250:
            continue
        r = d["rect"]
        for n, b in enumerate(boxes):
            if n not in hit[f] and r[0] <= (b[0] + b[2]) / 2 <= r[2] and r[1] <= (b[1] + b[3]) / 2 <= r[3] or (r[0] < b[2] and b[0] < r[2] and r[1] < b[3] and b[1] < r[3]):
                hit[f].add(n)
    x0, y0, x1, y1 = min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)
    best = None
    for f, ns in sorted(hit.items()):
        if len(ns) < PAINT_SHARE * len(members):
            continue
        bodies = [b for b in _bodies(page, {f}, ppi) if x0 <= b["rect"]["centre"][0] <= x1 and y0 <= b["rect"]["centre"][1] <= y1]
        n, of = paint_covers({"bodies": bodies}, members)
        if n < PAINT_MIN or n < PAINT_SHARE * of:
            continue
        total = at = 0.0
        for b in bodies:
            a = float(SC.area([tuple(p) for p in b["polygon"]]))
            total += a
            at += a * _share_at(b["polygon"], members, 12.0 * ppi)
        if total and at / total >= PAINT_AT_THEM and (best is None or (n, at / total) > best[:2]):
            best = (n, at / total, f, of)
    if best is None:
        return None
    n, _s, f, of = best
    return {"concrete": [f], "wall_paints": [f], "legend_cells": [], "lent": True, "by_members": True,
            "evidence": f"no legend says it, but the fill {f} lies under {n} of the {of} structural columns and walls and under little else"}


def _ring_box(p) -> Tuple[float, float, float, float]:
    return min(q[0] for q in p), min(q[1] for q in p), max(q[0] for q in p), max(q[1] for q in p)


def _share_at(poly, members: Sequence[dict], pad: float) -> float:
    """How much of an outline lies within `pad` of a structural member."""
    X, Y = _grid([poly])
    if X.size > 400000:                                              # a fill over the whole sheet is no column
        return 0.0
    inB = _mask(poly, X, Y)
    near = np.zeros(X.shape, dtype=bool)
    for m in members:
        b = _ring_box(m["polygon_a"])
        near |= (X >= b[0] - pad) & (X <= b[2] + pad) & (Y >= b[1] - pad) & (Y <= b[3] + pad)
    return float((inB & near).sum()) / max(float(inB.sum()), 1.0)


def legend_pages(index_rows: Sequence[dict]) -> List[dict]:
    """The architect's sheets of the set that carry a legend, a few."""
    from lib.plan_sheet_kind import may_carry_a_legend
    out = [p for p in index_rows if str(p.get("sheet_number") or "").strip().upper().startswith("A") and may_carry_a_legend(p.get("sheet_title"))]
    return out[:LEGEND_PAGES]


def read_doors_only(page, ppi: float) -> Dict[str, Any]:
    """The swung doors of a sheet whose concrete paint nothing proves: its door leaves, each standing on a filled wall piece of any paint
    and closing on another. No concrete body, window or plain gap is told from this, so nothing else is compared there."""
    from lib import plan_doors as PD
    rects = []
    for d in page.drawings:
        f = _fill(d)
        if f and f != (255, 255, 255):
            for s in _subpaths(d):
                a = np.array(s)
                x0, y0, x1, y1 = float(a[:, 0].min()), float(a[:, 1].min()), float(a[:, 0].max()), float(a[:, 1].max())
                if WALL_THICK_IN[0] * ppi <= min(x1 - x0, y1 - y0) <= WALL_THICK_IN[1] * ppi and SC.area(s) >= 0.9 * (x1 - x0) * (y1 - y0):
                    rects.append((x0, y0, x1, y1))
    try:
        boxes = page.directed_word_boxes
    except Exception:
        boxes = []
    got = PD.find_doors(page.drawings, rects, ppi, PD.opening_size_labels(boxes))
    return {"ppi": ppi, "paint": {"concrete": []}, "bodies": [], "doors": [dict(d, _tag=_door_tag(d, boxes, PD)) for d in got.get("doors", []) if d.get("arc")],
            "windows": [], "stalls": [], "apartments": [], "refused": None, "doors_only": True, "lines": _text_lines(boxes), "rooms": room_labels(boxes)}


def doors_in_walls(core: Sequence[dict], arch: dict, ppi: float) -> Dict[str, Any]:
    """A core against the architect's doors alone: a difference only where a door's whole opening lies in ONE structural wall, along it."""
    polys = [[tuple(p) for p in w["polygon_a"]] for w in core]
    X, Y = _grid(polys, pad=2.0)
    ex = np.zeros(X.shape, dtype=bool)
    for d in arch["doors"]:
        op, _fr, _sw = _door_geometry(d, ppi)
        c = np.mean(np.array(op), axis=0)
        way = math.degrees(math.atan2(op[1][1] - op[0][1], op[1][0] - op[0][0])) % 180.0
        for p in polys:
            mr = min_rect(p)
            if not _in_poly(mr["corners"], tuple(c)) or _angle_gap(way, mr["angle"]) > 10.0:
                continue
            inD = _mask(op, X, Y)
            inP = _mask(p, X, Y)
            along = np.array([math.cos(math.radians(way)), math.sin(math.radians(way))])
            t = (X[inD & inP] - c[0]) * along[0] + (Y[inD & inP] - c[1]) * along[1]
            if len(t) and (t.max() - t.min() + STEP) >= 0.95 * abs(float(d["a1"]) - float(d["a0"])):
                ex |= inD & inP
    out: Dict[str, Any] = {"thickness_in": round(max(min_rect(p)["short"] for p in polys) / ppi, 1), "struct_in": [_in(min_rect(polys[0])["short"], ppi)],
                           "stretches": [], "near_polygons": [], "hits": [], "covered": None, "differences": ["absent_in_architect"] if ex.any() else ["same"]}
    if ex.any():
        out["_excess_mask"] = (X, Y, ex)
    return out


#: a strip thinner than this (inches) is no wall or column by itself: a piece of a bigger fill
PIECE_THIN_IN = 4.0


def _same_outline(p, q) -> bool:
    """The same outline drawn twice (a hair apart): what the two share is nearly all of both. Two pieces of one rectangle can have ONE bounding
    rectangle (the two triangles a fill is cut into), so the rectangle alone never says it."""
    a, b = MF.whole(p), MF.whole(q)
    return a.symmetric_difference(b).area <= 0.05 * max(a.area, b.area, 1e-9)


def _slice_of(thin, body, ppi: float) -> bool:
    """Whether a thin piece beside a whole body can be a slice of the same fill: a triangle always, a strip only when the two together are one rectangle."""
    if len(thin) == 3:
        return True
    a, b = MF.whole(thin), MF.whole(body)
    return a.union(b).minimum_rotated_rectangle.area <= 1.02 * (a.area + b.area) + 0.5 * ppi * ppi


def join_pieces(polys: Sequence[Sequence[Sequence[float]]], ppi: float) -> List[List[Tuple[float, float]]]:
    """The outlines of ONE fill as the reader sees them: a fill cut into triangles or thin strips that share edges is one outline again. Two whole
    outlines that only touch (a column against a wall) stay two."""
    import shapely
    from shapely.geometry import Polygon
    from shapely.ops import unary_union
    from shapely.strtree import STRtree
    polys = [[tuple(map(float, q)) for q in p] for p in polys]
    whole: List[Any] = []
    for p in polys:
        whole.append(MF.whole(p))
    piece = [len(p) == 3 or min_rect(p)["short"] < PIECE_THIN_IN * ppi for p in polys]
    if not any(piece):
        return polys
    up = list(range(len(polys)))

    def root(i):
        while up[i] != i:
            up[i] = up[up[i]]
            i = up[i]
        return i
    tree = STRtree(whole)
    fat = [g.buffer(0.15, quad_segs=2) if not g.is_empty else g for g in whole]
    sides: Dict[int, Tuple[Any, np.ndarray]] = {}

    def runs_along(i, j) -> bool:
        """Whether one side of outline i, longer than a point, lies on outline j for the greater part."""
        if i not in sides:
            ends = [(a, b) for a, b in zip(polys[i], polys[i][1:] + polys[i][:1]) if math.dist(a, b) > 1.0]
            sides[i] = (shapely.linestrings(np.array(ends, dtype=float)) if ends else np.zeros(0, dtype=object), np.array([math.dist(a, b) for a, b in ends]))
        lines, long = sides[i]
        return bool(len(long)) and bool((shapely.length(shapely.intersection(lines, fat[j])) >= 0.6 * long).any())
    for i, is_piece in enumerate(piece):
        if not is_piece or whole[i].is_empty:
            continue
        for j in tree.query(fat[i]):
            j = int(j)
            if j == i or root(i) == root(j) or whole[j].is_empty:
                continue
            # a line drawn along a whole body (a finish, the edge of a wall that runs on past it) is no slice of its fill: a slice ends where the body does
            if piece[i] != piece[j] and not _slice_of(polys[i] if is_piece else polys[j], polys[j] if is_piece else polys[i], ppi):
                continue
            # they share an edge, not a corner: along one side of the piece, for the greater part of the shorter of the two sides
            if runs_along(i, j) or runs_along(j, i):
                up[root(i)] = root(j)
    groups: Dict[int, List[int]] = defaultdict(list)
    for i in range(len(polys)):
        groups[root(i)].append(i)
    out: List[List[Tuple[float, float]]] = []
    for ids in groups.values():
        if len(ids) == 1:
            out.append(polys[ids[0]])
            continue
        g = unary_union([fat[i] for i in ids]).buffer(-0.15, quad_segs=2)
        for part in (g.geoms if hasattr(g, "geoms") else [g]):
            if not part.is_empty and part.interiors and part.area < 0.97 * Polygon(part.exterior).area:
                out += [polys[i] for i in ids]             # a ring of strips round a room is no solid body: its pieces stay as drawn
                break
            if not part.is_empty:
                out.append(SC.simplify([(float(x), float(y)) for x, y in part.exterior.coords[:-1]]))
    return out


def _with_holes(polys: List[list], ppi: float) -> List[list]:
    """The outlines of ONE filled path, the rooms in them left out: an outline that lies in another one and runs the other way round is paper, not paint
    (the fill rule of every PDF writer). Most paths have one outline."""
    if len(polys) < 2:
        return polys
    from shapely.geometry import Polygon
    area = [0.5 * sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(p, [*p[1:], p[0]])) for p in polys]
    shapes = [Polygon(p) for p in polys]
    rooms: Dict[int, List[list]] = defaultdict(list)
    for i, p in enumerate(polys):
        if not shapes[i].is_valid or shapes[i].buffer(-MF.ROOM_IN / 2.0 * ppi).is_empty:
            continue
        around = [j for j in range(len(polys)) if j != i and abs(area[j]) > abs(area[i]) and shapes[j].is_valid and shapes[j].buffer(0.05).contains(shapes[i])]
        j = min(around, key=lambda k: abs(area[k]), default=None)
        if j is not None and (area[i] > 0) != (area[j] > 0) and shapes[j].exterior.distance(shapes[i].exterior) > 0.05:
            rooms[j].append(i)
    paper = {i for r in rooms.values() for i in r}
    return [MF.with_rooms(p, [polys[i] for i in rooms[k]]) if k in rooms else p for k, p in enumerate(polys) if k not in paper]


def _bodies(page, want, ppi: float) -> List[dict]:
    """The filled outlines of the paints in `want`, each once, the pieces of a cut fill joined and the ticks, lines, leaders and letters that touch
    them taken off (lib.plan_member_fit). What is thin all over stays as it is drawn, marked "thin": it is never a column or a wall."""
    raw = []
    for d in page.drawings:
        if _fill(d) in want:
            raw += _with_holes([poly for s in _subpaths(d) for poly in [SC.simplify(s[:-1] if math.dist(s[0], s[-1]) < 0.5 else s)] if len(poly) >= 3], ppi)
    out: List[dict] = []
    seen: Dict[tuple, List[Any]] = defaultdict(list)
    for drawn in join_pieces(raw, ppi):
        got = MF.bodies_of([drawn], ppi)
        for poly in got or [drawn]:
            mr = min_rect(poly)
            key = (round(mr["centre"][0]), round(mr["centre"][1]), round(mr["short"]), round(mr["long"]))
            if any(_same_outline(poly, q) for q in seen[key]):
                continue
            seen[key].append(poly)
            out.append({"polygon": [[round(x, 2), round(y, 2)] for x, y in poly], "rect": mr, "short_in": mr["short"] / ppi, "long_in": mr["long"] / ppi,
                        **({} if got else {"thin": True})})
    return out


def read_arch(page, ppi: Optional[float] = None, *, doors: bool = True, paint: Optional[dict] = None) -> Dict[str, Any]:
    """What the A sheet draws that a structural outline can run into: its concrete bodies (learned paint),
    doors and windows (plan_doors, from the wall paints), parking stall lines, apartment boxes. `paint` is one proven on another
    plan of the set (shared_paint), for a sheet with no legend of its own."""
    ppi = ppi or SC.sheet_pt_per_in(page)
    paint = paint or learn_paint(page)
    out: Dict[str, Any] = {"ppi": ppi, "paint": paint, "bodies": [], "doors": [], "windows": [], "stalls": [],
                           "apartments": [], "refused": None}
    if ppi is None:
        out["refused"] = "the sheet prints no single scale: sizes unknown"
        return out
    if not paint["concrete"]:
        out["refused"] = paint.get("why")
        return out
    out["bodies"] = _bodies(page, set(paint["concrete"]), ppi)
    try:
        boxes = page.directed_word_boxes
    except Exception:
        boxes = []
    out["bodies"] = _drop_chart_cells(out["bodies"], paint.get("legend_cells", []), boxes)
    # stall lines: thin long bars of one paint (not a wall paint), several alike
    walls = set(paint.get("wall_paints", []))
    bars = defaultdict(list)
    for d in page.drawings:
        f = _fill(d)
        if f and f not in walls and f != (255, 255, 255) and max(f) - min(f) >= 80:
            r = d["rect"]
            w, h = r[2] - r[0], r[3] - r[1]
            if min(w, h) / ppi <= STALL_THICK_IN and max(w, h) / ppi >= STALL_LEN_FT * 12:
                bars[f].append([[r[0], r[1]], [r[2], r[1]], [r[2], r[3]], [r[0], r[3]]])
    for f, v in bars.items():
        if len(v) >= STALL_MIN:
            out["stalls"] += [{"polygon": p, "paint": list(f)} for p in v]
    out["stall_numbers"] = []
    out["stall_cells"] = _stall_cells(page, out["stalls"], boxes, ppi, out["stall_numbers"])
    out["lines"] = _text_lines(boxes)
    out["rooms"] = room_labels(boxes)
    out["dots"] = _small_marks(page.drawings)
    if doors:
        from lib import plan_doors as PD
        rects = []
        for d in page.drawings:
            if _fill(d) in walls:
                for s in _subpaths(d):
                    a = np.array(s)
                    rects.append((float(a[:, 0].min()), float(a[:, 1].min()), float(a[:, 0].max()), float(a[:, 1].max())))
        got = PD.find_doors(page.drawings, rects, ppi, PD.opening_size_labels(boxes))
        out["doors"] = [dict(d, _tag=_door_tag(d, boxes, PD)) for d in got.get("doors", [])] \
            + [dict(d, kind="opening") for d in got.get("openings", [])]
        out["windows"] = got.get("windows", [])
        tags = [b for b in boxes if re.fullmatch(r"[A-Z]{1,3}\d{1,2}[A-Z]?", str(b[0])) and len(b) >= 6]
        out["door_labels"] = []
        for cx, cy, w_, h_ in PD.opening_size_labels(boxes):
            t = [b for b in tags if math.hypot((b[1] + b[3]) / 2 - cx, (b[2] + b[4]) / 2 - cy) <= 30.0]
            t.sort(key=lambda b: math.hypot((b[1] + b[3]) / 2 - cx, (b[2] + b[4]) / 2 - cy))
            out["door_labels"].append({"cx": cx, "cy": cy, "w_in": w_, "h_in": h_, "tag": str(t[0][0]) if t else None})
        out["apartments"] = PD.apartment_boxes(boxes)
    return out


def _small_marks(drawings: Iterable[dict]) -> np.ndarray:
    """The middle of every mark of a dotted pattern (the sand and stone of drawn concrete) on a sheet."""
    got = [((x0 + x1) / 2, (y0 + y1) / 2) for d in drawings or () for x0, y0, x1, y1 in [d["rect"]] if max(x1 - x0, y1 - y0) <= SC.SPECKLE_MAX_PT]
    return np.array(got, dtype=float).reshape(-1, 2)


#: a dotted pattern fills a stretch: at least this many marks, no gap along it longer than a reader of the structural plans allows, over half its width
DOTS_MIN, DOTS_WIDE = 6, 0.4
#: a pattern whose marks stand to their neighbours always the same way (the filling of a light wall) is no concrete: the sand and stone of concrete lie anyhow
DOTS_ALIKE = 0.3
#: a dotted wall is measured by where its marks end across it: at least this many marks, and this much of the structural wall (inches) without one
BAND_MARKS, BAND_BARE_IN, BAND_GAP_IN = 40, 3.0, 2.0


def dotted(poly: Sequence[Sequence[float]], dots: Optional[np.ndarray], ppi: float) -> bool:
    """Whether the architect fills this stretch from end to end with a dotted pattern: concrete drawn in another way than the fill his legend shows
    (a curb, a retaining wall). Nothing then says that he draws no concrete there. A dashed line has no width, and lettering does not reach from end to end."""
    if dots is None or not len(dots):
        return False
    P = [tuple(p) for p in poly]
    r = min_rect(P)
    a = math.radians(r["angle"])
    u, v = np.array([math.cos(a), math.sin(a)]), np.array([-math.sin(a), math.cos(a)])
    d = dots - np.array(r["centre"])
    L, T = r["long"], r["short"]
    along, across = d @ u, d @ v
    ok = (np.abs(along) <= L / 2) & (np.abs(across) <= T / 2)
    if int(ok.sum()) < DOTS_MIN:
        return False
    s = np.sort(np.concatenate([[-L / 2], along[ok], [L / 2]]))
    return float(np.diff(s).max()) <= SC.SPECKLE_LINK_IN * ppi and float(np.ptp(across[ok])) >= DOTS_WIDE * T and not _regular(np.stack([along[ok], across[ok]], 1))


def _regular(at: np.ndarray) -> bool:
    """Whether marks stand to their nearest neighbour in one and the same way again and again."""
    from scipy.spatial import cKDTree
    at = np.unique(np.round(at, 2), axis=0)
    if len(at) < DOTS_MIN:
        return True
    _d, i = cKDTree(at).query(at, k=2)
    v = np.round((at[i[:, 1]] - at) * 4).astype(int)
    v[(v[:, 0] < 0) | ((v[:, 0] == 0) & (v[:, 1] < 0))] *= -1
    return int(np.unique(v, axis=0, return_counts=True)[1].max()) >= max(4, DOTS_ALIKE * len(at))


def _dotted_band(poly: Sequence[Sequence[float]], dots: np.ndarray, ppi: float) -> Optional[Tuple[float, float, list]]:
    """Across a structural wall the architect draws dotted: from where to where his marks reach (inches from its middle), and that band as an outline.
    The marks may go on beyond the structural wall; a gap ends them."""
    r = min_rect([tuple(p) for p in poly])
    a = math.radians(r["angle"])
    u, v = np.array([math.cos(a), math.sin(a)]), np.array([-math.sin(a), math.cos(a)])
    d = dots - np.array(r["centre"])
    T = r["short"]
    s = np.sort((d @ v)[(np.abs(d @ u) <= r["long"] / 2) & (np.abs(d @ v) <= 1.5 * T)])
    parts = [p for p in np.split(s, np.where(np.diff(s) > BAND_GAP_IN * ppi)[0] + 1) if len(p) >= BAND_MARKS and p[0] < T / 2 and p[-1] > -T / 2]
    if len(parts) != 1:
        return None
    lo, hi = float(parts[0][0]), float(parts[0][-1])
    c, h = np.array(r["centre"]), r["long"] / 2
    return lo / ppi, hi / ppi, [[round(float(x), 2) for x in c + u * p + v * q] for p, q in ((-h, lo), (h, lo), (h, hi), (-h, hi))]


def _not_bare(c: dict, member: dict, dots: Optional[np.ndarray], ppi: float, lim: dict) -> dict:
    """`c` (compare_member, compare_wall) without the claim that the architect draws no concrete where he draws it dotted. A wall whose dotted part ends
    well inside the structural one is drawn thinner there, and by how much is said; for the rest nothing is claimed."""
    d = c.get("differences") or []
    if "not_drawn" in d and dotted(member["polygon_a"], dots, ppi):
        T = min_rect([tuple(p) for p in member["polygon_a"]])["short"] / ppi
        band = _dotted_band(member["polygon_a"], dots, ppi) if member.get("element") == "shear_wall" else None
        if band and max(T / 2 - band[1], band[0] + T / 2) >= BAND_BARE_IN and T - (band[1] - band[0]) > max(BAND_BARE_IN, lim["size_in"] + 0.5):
            return dict(c, differences=["thickness"], arch_in=[int(round(band[1] - band[0])), None], bare_in=0.0, covered=1.0, near_polygons=[band[2]])
        return dict(c, differences=["inside"], dotted=True, hits=[])
    if "partly" in d:
        ms = min_rect([tuple(p) for p in member["polygon_a"]])
        a = math.radians(ms["angle"])
        u = (math.cos(a), math.sin(a))
        spans = [(p, q) for p, q in c.get("_bare") or () if (q - p) >= 3.0]
        at = lambda p, q: dict(ms, centre=(ms["centre"][0] + u[0] * (p + q) / 2 * ppi, ms["centre"][1] + u[1] * (p + q) / 2 * ppi), long=(q - p) * ppi)      # noqa: E731
        # a few marks fill a stretch shorter than the wall is thick by chance: that end is still said to be bare, as measured
        if spans and all((q - p) * ppi >= ms["short"] and dotted(_expanded(at(p, q), 0.0), dots, ppi) for p, q in spans):
            left = [x for x in d if x not in ("partly", "same", "inside")]
            return dict(c, differences=left or ["inside"], dotted=True)
    return c


def room_labels(boxes: Sequence[tuple]) -> List[Dict[str, Any]]:
    """Room labels the plan prints as a name over an area figure ("CORRIDOR" over "122SF"): the SF word, and the
    words in the line just above it. [{"name", "sf", "cx", "cy"}]. A name with no area figure under it is not a
    room label, so notes are never taken for names."""
    ws = [b for b in boxes if len(b) >= 6 and b[5] == "ltr"]
    out = []
    for sf in ws:
        m = re.fullmatch(r"(\d{1,5})\s?SF", str(sf[0]))
        if not m:
            continue
        cx = (sf[1] + sf[3]) / 2
        above = [w for w in ws if re.fullmatch(r"[A-Z][A-Z/&'.-]{2,}", str(w[0])) and 0 < sf[2] - w[4] + 6 < 24 and sf[2] - w[2] > 4
                 and abs((w[1] + w[3]) / 2 - cx) < 90]
        if not above:
            continue
        top = max(w[4] for w in above)
        line = sorted([w for w in above if top - w[4] < 3], key=lambda w: w[1])
        out.append({"name": " ".join(str(w[0]) for w in line), "sf": int(m.group(1)), "cx": cx, "cy": (sf[2] + sf[4]) / 2})
    return out


def _text_lines(boxes: Sequence[tuple]) -> List[Dict[str, Any]]:
    """Short printed text lines (one to three words, letters only) with their centres: what a place can be
    called by. Long notes are not names."""
    ws = sorted([b for b in boxes if len(b) >= 6 and b[5] == "ltr" and re.fullmatch(r"[A-Za-z][A-Za-z/&'.-]{2,}", str(b[0]))],
                key=lambda b: (round(b[2] / 3), b[1]))
    lines, cur = [], []
    for b in ws:
        if cur and abs(cur[-1][2] - b[2]) < 3 and b[1] - cur[-1][3] < 8:
            cur.append(b)
        else:
            if cur:
                lines.append(cur)
            cur = [b]
    if cur:
        lines.append(cur)
    out = []
    geo = [(min(w[1] for w in ln), sum(w[2] for w in ln) / len(ln)) for ln in lines]
    for k, ln in enumerate(lines):
        if len(ln) > 3:
            continue
        x0, y0 = geo[k]
        if any(j != k and abs(geo[j][0] - x0) < 6 and 6.0 <= abs(geo[j][1] - y0) <= 16.0 for j in range(len(lines))):
            continue                              # a line of a stack of notes, not a name
        out.append({"text": " ".join(str(w[0]) for w in ln), "cx": sum((w[1] + w[3]) / 2 for w in ln) / len(ln),
                    "cy": sum((w[2] + w[4]) / 2 for w in ln) / len(ln)})
    return out


def _stall_cells(page, bars: Sequence[dict], boxes: Sequence[tuple], ppi: float, sink: Optional[list] = None) -> List[Dict[str, Any]]:
    """A parking stall is the space between two neighbouring stall lines of one run. Lines of one run share
    their rows (they overlap in length, whatever their lengths), a bar drawn twice or in two pieces counts once,
    and the number is the digit word printed inside the cell (a small coloured box round it, or print taller than
    a dimension figure). The width is centre to centre of the two lines."""
    vert = []
    for b in bars:
        a = np.array(b["polygon"], dtype=float)
        x0, y0, x1, y1 = a[:, 0].min(), a[:, 1].min(), a[:, 0].max(), a[:, 1].max()
        if y1 - y0 > 3 * (x1 - x0):
            vert.append([x0, y0, x1, y1])
    boxes_small = []
    for d in page.drawings:
        r = d["rect"]
        c = d.get("colour")
        if (not d.get("filled")) and c and max(c) - min(c) >= 60 and 4 <= r[2] - r[0] <= 16 and 10 <= r[3] - r[1] <= 30:
            boxes_small.append(r)

    def in_box(w):
        cx, cy = (w[1] + w[3]) / 2, (w[2] + w[4]) / 2
        return any(r[0] <= cx <= r[2] and r[1] <= cy <= r[3] for r in boxes_small)
    nums = [(str(w[0]), (w[1] + w[3]) / 2, (w[2] + w[4]) / 2) for w in boxes
            if re.fullmatch(r"\d{1,2}", str(w[0])) and len(w) >= 6 and w[5] == "ltr" and (in_box(w) or 12.0 <= w[4] - w[2] <= 20.0)]
    if sink is not None:
        sink.extend(nums)
    runs: List[List[list]] = []
    for v in sorted(vert, key=lambda v: v[1]):
        for run in runs:
            lo, hi = min(b[1] for b in run), max(b[3] for b in run)
            ov = min(hi, v[3]) - max(lo, v[1])
            if ov >= 0.5 * min(hi - lo, v[3] - v[1]):
                run.append(v)
                break
        else:
            runs.append([v])
    cells = []
    for run in runs:
        run.sort(key=lambda v: (v[0] + v[2]) / 2)
        merged: List[list] = []
        for v in run:
            if merged and (v[0] + v[2]) / 2 - (merged[-1][0] + merged[-1][2]) / 2 < 8.0:
                m = merged[-1]
                m[0], m[1], m[2], m[3] = min(m[0], v[0]), min(m[1], v[1]), max(m[2], v[2]), max(m[3], v[3])
            else:
                merged.append(list(v))
        for a, b in zip(merged, merged[1:]):
            ca, cb = (a[0] + a[2]) / 2, (b[0] + b[2]) / 2
            if 6 * 12 * ppi <= cb - ca <= 12 * 12 * ppi:
                y0, y1 = min(a[1], b[1]), max(a[3], b[3])
                rect = [[a[2], y0], [b[0], y0], [b[0], y1], [a[2], y1]]
                num = [n for n in nums if a[2] <= n[1] <= b[0] and y0 <= n[2] <= y1]
                cells.append({"polygon": rect, "number": num[0][0] if len(num) == 1 else None, "width_in": (cb - ca) / ppi,
                              "line_x": [ca, cb], "y": [y0, y1]})
    return cells


COLUMN_MAX_LONG_IN = 48.0
ROUND_IN_PARKING = "A round column is counted here with its diameter as both sides."


def parking_outline(polygon, attrs: Optional[dict]) -> List[List[float]]:
    """A column's outline as the parking check measures it: its own, and for a round column the square with its diameter
    as both sides (its full width stands across the space)."""
    if (attrs or {}).get("shape") != "round":
        return [list(p) for p in polygon]
    a = np.array(polygon, dtype=float)
    x, y = (a[:, 0].min() + a[:, 0].max()) / 2, (a[:, 1].min() + a[:, 1].max()) / 2
    r = max(a[:, 0].max() - a[:, 0].min(), a[:, 1].max() - a[:, 1].min()) / 2
    return [[round(float(x - r), 2), round(float(y - r), 2)], [round(float(x + r), 2), round(float(y - r), 2)],
            [round(float(x + r), 2), round(float(y + r), 2)], [round(float(x - r), 2), round(float(y + r), 2)]]


def parking_spaces(arch: dict, struct_polys: Sequence[Sequence[Sequence[float]]], ppi: float, min_loss_in: float = 2.0) -> List[Dict[str, Any]]:
    """For each parking space (between two stall lines) how much room the columns leave, the architect's against
    the structural plan's.
      on a line   the CLEAR WIDTH between the columns that stand on the space's two lines: the width (line centre
                  to line centre) less what the column on each line takes into it, at the row where the two take
                  the most. A column already on the line takes room on the architect's plan too: what matters is
                  the extra the structural plan takes and the clear width that is left.
      inside      a column standing inside the space (not on a line): its width across the space, architect's
                  against structural.
    Only columns count (a concrete body longer than 4 ft is a wall or a slab edge, not a column).
    [{"number", "width_in", "arch_clear_in", "struct_clear_in", "loss_in", "where": "line"|"inside", "polygon"}]
    for the spaces where the structure takes at least `min_loss_in` more."""
    cols_a = [b["polygon"] for b in arch.get("bodies", []) if b["long_in"] <= COLUMN_MAX_LONG_IN]
    out = []
    reach = 40.0 * ppi
    for c in arch.get("stall_cells", []):
        xa, xb = c["line_x"]
        y0, y1 = c["y"]
        y0, y1 = y0 - 3.0 * ppi, y1 + 3.0 * ppi                  # a column at the very end of the two lines stands on them, a hair more or less
        ys = np.arange(y0, y1 + 1.0, 1.0)

        def measure(polys):
            left, right = np.zeros(len(ys)), np.zeros(len(ys))
            inner = np.zeros(len(ys))
            for poly in polys:
                a = np.array(poly, dtype=float)
                if a[:, 1].max() < y0 or a[:, 1].min() > y1 or a[:, 0].max() < xa - reach or a[:, 0].min() > xb + reach:
                    continue
                cx = (a[:, 0].min() + a[:, 0].max()) / 2
                for k, y in enumerate(ys):
                    ex = _row_cross(a, y)
                    if not ex:
                        continue
                    if abs(cx - xa) <= reach:
                        left[k] = max(left[k], max(ex[1], xa) - xa)
                    elif abs(cx - xb) <= reach:
                        right[k] = max(right[k], xb - min(ex[0], xb))
                    elif xa < cx < xb:
                        inner[k] = max(inner[k], ex[1] - ex[0])
            # two columns whose ends pass each other by a hair, or miss by one, stand across from each other all the same
            n = int(round(3.0 * ppi))
            left, right = (np.array([v[max(0, k - n):k + n + 1].max() for k in range(len(v))]) if len(v) else v for v in (left, right))
            return float(xb - xa) / ppi - float((left + right).max()) / ppi, float(inner.max()) / ppi
        ac, ai = measure(cols_a)
        sc, si = measure(struct_polys)
        w = float(xb - xa) / ppi
        line_loss, in_loss = ac - sc, si - ai
        if max(line_loss, in_loss) < min_loss_in:
            continue
        where = "line" if line_loss >= in_loss else "inside"
        out.append({"number": c["number"], "width_in": round(c["width_in"], 1),
                    "arch_clear_in": round(ac if where == "line" else w - ai, 1),
                    "struct_clear_in": round(sc if where == "line" else w - si, 1),
                    "loss_in": round(max(line_loss, in_loss), 1), "where": where, "polygon": c["polygon"]})
    return out


def _row_cross(a: np.ndarray, y: float) -> Optional[Tuple[float, float]]:
    """The x extent of a convex-ish polygon `a` on the row y (min and max edge crossing), or None."""
    xs = []
    n = len(a)
    for i in range(n):
        p, q = a[i], a[(i + 1) % n]
        if (p[1] - y) * (q[1] - y) <= 0 and p[1] != q[1]:
            xs.append(p[0] + (y - p[1]) * (q[0] - p[0]) / (q[1] - p[1]))
        elif p[1] == q[1] == y:
            xs += [p[0], q[0]]
    return (min(xs), max(xs)) if xs else None


_TAG = re.compile(r"^[A-Z]{1,3}-?\d{1,3}[A-Z]?$")


def _drop_chart_cells(bodies: List[dict], legend_cells: Sequence[Sequence[float]], boxes: Sequence[tuple] = ()) -> List[dict]:
    """A legend swatch and a chart's filled cells are not drawn concrete: a body that IS a legend swatch, and a table cell - a plain rectangle
    with a word of three or more letters standing on it, in a row or a column of at least three like cells side by side. A word in the room a
    core goes round stands on no concrete, and a word on one wall makes no table: both stay (a body with a word on it says so, "word")."""
    words = [b for b in boxes if len(b) >= 5 and re.search(r"[A-Za-z]{3}", str(b[0]))]
    keep = []
    mids = np.array([((w[1] + w[3]) / 2, (w[2] + w[4]) / 2) for w in words], dtype=float).reshape(-1, 2)
    on = [bool(SC.inside([tuple(p) for p in b["polygon"]], _within(mids, b["polygon"])).any()) for b in bodies]
    cells = _table_cells(bodies, on)
    for n, b in enumerate(bodies):
        a = np.array(b["polygon"], dtype=float)
        x0, y0, x1, y1 = a[:, 0].min(), a[:, 1].min(), a[:, 0].max(), a[:, 1].max()
        if any(abs(x0 - c[0]) < 3 and abs(y0 - c[1]) < 3 and abs(x1 - c[2]) < 3 and abs(y1 - c[3]) < 3 for c in legend_cells):
            continue
        if n in cells:
            continue
        keep.append(dict(b, word=True) if on[n] else b)
    return keep


def _table_cells(bodies: Sequence[dict], on: Sequence[bool]) -> set:
    """The numbers of the bodies that are cells of a filled table."""
    box = {}
    for n, b in enumerate(bodies):
        a = np.array(b["polygon"], dtype=float)
        x0, y0, x1, y1 = a[:, 0].min(), a[:, 1].min(), a[:, 0].max(), a[:, 1].max()
        if len(b["polygon"]) <= 5 and SC.area([tuple(p) for p in b["polygon"]]) >= 0.97 * max((x1 - x0) * (y1 - y0), 1e-9):
            box[n] = (x0, y0, x1, y1)
    out: set = set()
    for lo, hi, a, b_ in ((0, 2, 1, 3), (1, 3, 0, 2)):                # cells beside each other, then cells over each other
        lines: Dict[Tuple[int, int], List[int]] = defaultdict(list)
        for n, r in box.items():
            lines[(round(r[a] / 1.5), round(r[b_] / 1.5))].append(n)
        for ns in lines.values():
            ns.sort(key=lambda n: box[n][lo])
            run: List[int] = []
            for n in ns + [None]:
                if n is not None and run and -1.0 <= box[n][lo] - box[run[-1]][hi] <= 3.0:
                    run.append(n)
                    continue
                if len(run) >= 3 and 2 * sum(on[i] for i in run) > len(run):
                    out.update(run)
                run = [n] if n is not None else []
    return out


def _door_tag(d: dict, boxes, PD) -> Dict[str, Any]:
    fr, back = PD._frame_fns(d.get("frame_deg", 0.0))
    ax = d["axis"]
    a_mid = (d["a0"] + d["a1"]) / 2
    cx, cy = back((a_mid, d["c"]) if ax == "h" else (d["c"], a_mid))
    tag, exit_ = None, False
    for t, x0, y0, x1, y1, _dr in boxes:
        m = math.hypot((x0 + x1) / 2 - cx, (y0 + y1) / 2 - cy)
        s = str(t).upper()
        if m <= 60.0 and _TAG.match(s) and not re.match(r"^\d", s) and tag is None:
            tag = s
        if m <= 90.0 and s == "EXIT":
            exit_ = True
    return {"tag": tag, "exit": exit_}


def _door_geometry(d: dict, ppi: float):
    """(opening rect, frame zone rect, swing sector) of one door or window, as polygons in page points."""
    from lib import plan_doors as PD
    _fr, back = PD._frame_fns(d.get("frame_deg", 0.0))
    ax = d["axis"]
    a0, a1, c = float(d["a0"]), float(d["a1"]), float(d["c"])
    t = max(float(d.get("t") or 0.0), 4.0 * ppi)

    def box(x0, x1, y0, y1):
        pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        if ax == "v":
            pts = [(q[1], q[0]) for q in pts]
        return [tuple(map(float, back(q))) for q in pts]
    opening = box(a0, a1, c - t / 2, c + t / 2)
    frame = box(a0 - JAMB_IN * ppi, a1 + JAMB_IN * ppi, c - t / 2 - FRAME_SIDE_IN * ppi, c + t / 2 + FRAME_SIDE_IN * ppi)
    swing = None
    if d.get("hinge") in ("a0", "a1") and d.get("swing_side") in (-1, 1) and d.get("kind") != "opening":
        rad = float(d.get("leaf_in") or d.get("width_in") or 0.0) * ppi
        h0 = a0 if d["hinge"] == "a0" else a1
        away = 1.0 if d["hinge"] == "a0" else -1.0
        pts = []
        for k in range(0, 19):
            th = math.radians(90.0 * k / 18.0)
            along = h0 + away * rad * math.cos(th)
            off = c + d["swing_side"] * rad * math.sin(th)
            pts.append((along, off) if ax == "h" else (off, along))
        pts = [(h0, c) if ax == "h" else (c, h0)] + pts
        swing = [tuple(map(float, back(q))) for q in pts]
    return opening, frame, swing


# ══════════════════════════════════════════════════════════════════════════
# limits
# ══════════════════════════════════════════════════════════════════════════

def limits(reg: Optional[dict], ppi: float, struct_pen_pt: float = 1.02) -> Dict[str, Any]:
    """The smallest difference reported, in inches, and what it is made of."""
    pen_s = struct_pen_pt / ppi
    pen_a = ARCH_EDGE_PT / ppi
    size_tol = pen_s + pen_a
    reg_max = None
    if reg and reg.get("max_in") is not None:
        reg_max = float(reg["max_in"]) * REG_PT_PER_IN / ppi
    elif reg and reg.get("rms_in") is not None:
        reg_max = 2.0 * float(reg["rms_in"]) * REG_PT_PER_IN / ppi
    shift_tol = (reg_max if reg_max is not None else 0.0) + size_tol / 2.0
    return {"size_in": round(size_tol, 2), "shift_in": round(shift_tol, 2), "registration_worst_in": None if reg_max is None else round(reg_max, 2),
            "structural_pen_in": round(pen_s, 2), "architect_edge_in": round(pen_a, 2),
            "basis": "size = structural pen width + architect edge width; shift = the floor's worst registration "
                     "residual (true inches at the sheet's scale) + half the size limit"}


# ══════════════════════════════════════════════════════════════════════════
# one member against the bodies
# ══════════════════════════════════════════════════════════════════════════

def _in(v: float, ppi: float) -> int:
    return int(round(v / ppi))


def _centre(poly) -> Tuple[float, float]:
    a = np.array(poly, dtype=float)
    return float(a[:, 0].mean()), float(a[:, 1].mean())


def _overlap_area(p, q) -> float:
    X, Y = _grid([p, q])
    return float((_mask(p, X, Y) & _mask(q, X, Y)).sum()) * STEP * STEP


def _expanded(mr: dict, pad: float) -> List[Tuple[float, float]]:
    """A member's smallest rectangle grown by `pad` points on every side."""
    c, sn = math.cos(math.radians(mr["angle"])), math.sin(math.radians(mr["angle"]))
    hl, hs = mr["long"] / 2 + pad, mr["short"] / 2 + pad
    cx, cy = mr["centre"]
    return [(cx + a * c - b * sn, cy + a * sn + b * c) for a, b in ((-hl, -hs), (hl, -hs), (hl, hs), (-hl, hs))]


def _bbox_hit(p, q) -> bool:
    a, b = np.array(p, dtype=float), np.array(q, dtype=float)
    return not (a[:, 0].max() < b[:, 0].min() or a[:, 0].min() > b[:, 0].max()
                or a[:, 1].max() < b[:, 1].min() or a[:, 1].min() > b[:, 1].max())


def _near_bodies(P, bodies: Sequence[dict], ppi: float, pad_in: float) -> List[dict]:
    a = np.array(P, dtype=float)
    lo, hi = a.min(0) - pad_in * ppi, a.max(0) + pad_in * ppi
    out = []
    for b in bodies:
        bp = np.array(b["polygon"], dtype=float)
        if bp[:, 0].max() < lo[0] or bp[:, 0].min() > hi[0] or bp[:, 1].max() < lo[1] or bp[:, 1].min() > hi[1]:
            continue
        out.append(b)
    return out


def _union_mask(bodies: Sequence[dict], X, Y) -> np.ndarray:
    m = np.zeros(X.shape, dtype=bool)
    for b in bodies:
        m |= _mask(b["polygon"], X, Y)
    return m


def _runs(flags: np.ndarray) -> List[Tuple[int, int]]:
    out, st = [], None
    for i, f in enumerate(flags):
        if f and st is None:
            st = i
        if not f and st is not None:
            out.append((st, i))
            st = None
    if st is not None:
        out.append((st, len(flags)))
    return out


def _bits_inside(P, bodies: Sequence[dict], pad: float) -> List[dict]:
    """The pieces of concrete, however small, that lie inside an outline: at least 80% of each, and together more than a twentieth of it."""
    from shapely.geometry import Polygon
    from shapely.ops import unary_union
    outline = Polygon(P).buffer(0)
    wide = outline.buffer(max(pad, 0.1))
    bits, seen = [], []
    for b in bodies:
        if not _bbox_hit(P, b["polygon"]):
            continue
        g = Polygon(b["polygon"]).buffer(0)
        if g.area > 0 and g.intersection(wide).area >= 0.8 * g.area:
            bits.append(b)
            seen.append(g.intersection(outline))
    return bits if bits and unary_union(seen).area >= 0.05 * outline.area else []


def own_body(member: dict, bodies: Sequence[dict], ppi: float) -> Optional[dict]:
    """The body of a column's size and shape that stands nearest to a structural column, drawn as an outline of its own. None when there is none."""
    ms = min_rect(member["polygon_a"])
    best, cost = None, 1e9
    for b in bodies:
        mb = b["rect"]
        d = math.dist(ms["centre"], mb["centre"]) / ppi
        if b.get("thin") or mb["fill_share"] < 0.9 or b["short_in"] < BODY_MIN_IN or d > SEARCH_IN or b["long_in"] > max(COLUMN_MAX_LONG_IN, 1.5 * ms["long"] / ppi):
            continue
        c = d + (abs(ms["short"] - mb["short"]) + abs(ms["long"] - mb["long"])) / ppi / 4.0
        if c < cost:
            best, cost = b, c
    return best


def own_bodies(columns: Sequence[dict], walls: Sequence[dict], bodies: Sequence[dict], ppi: float) -> Dict[int, Optional[dict]]:
    """Which body is which column's, for all the columns of a sheet at once: one body is one column. The nearest pairs first; a body that is a
    piece of a structural wall is no column's."""
    of_walls = {id(b) for b in bodies if b["long_in"] <= 2 * COLUMN_MAX_LONG_IN and _covered_by(b["polygon"], [w["polygon_a"] for w in walls]) > 0.6}
    pairs = []
    for n, m in enumerate(columns):
        ms = min_rect(m["polygon_a"])
        near = [b for b in _near_bodies(m["polygon_a"], bodies, ppi, SEARCH_IN) if id(b) not in of_walls]
        while near:
            b = own_body(m, near, ppi)
            if b is None:
                break
            near = [q for q in near if q is not b]
            if max(abs(ms["short"] - b["rect"]["short"]), abs(ms["long"] - b["rect"]["long"])) > 2.0 * ppi and _covered_by(b["polygon"], [m["polygon_a"]]) < 0.1:
                continue                                                  # another size and another place: nothing says it is this column
            d = math.dist(ms["centre"], b["rect"]["centre"]) / ppi
            pairs.append((d + (abs(ms["short"] - b["rect"]["short"]) + abs(ms["long"] - b["rect"]["long"])) / ppi / 4.0, n, id(b), b))
    out: Dict[int, Optional[dict]] = {n: None for n in range(len(columns))}
    used = set()
    for _c, n, k, b in sorted(pairs, key=lambda p: p[:2]):
        if out[n] is None and k not in used:
            out[n] = b
            used.add(k)
    return out


def _from_wall(poly, away: Sequence[float], walls: Sequence[Sequence[Sequence[float]]], ppi: float) -> Optional[Dict[str, float]]:
    """The clear distance of a moved column from the nearest wall both plans draw in one place, on each plan (inches). None when no such wall
    stands across the way it moved."""
    P, off = np.array(poly, dtype=float), math.hypot(*away)
    best = None
    for w in walls:
        mr = min_rect(w)
        a = math.radians(mr["angle"])
        n, t = np.array([-math.sin(a), math.cos(a)]), np.array([math.cos(a), math.sin(a)])
        W = np.array(w, dtype=float)
        by = float(np.dot(away, n))
        if mr["long"] < 2 * mr["short"] or abs(by) < 0.7 * off or (P @ t).max() < (W @ t).min() or (P @ t).min() > (W @ t).max():
            continue
        side = 1.0 if (P @ n).mean() > (W @ n).mean() else -1.0
        gap = float((P @ n).min() - (W @ n).max() if side > 0 else (W @ n).min() - (P @ n).max()) / ppi
        if 0.0 < gap <= 180.0 and gap - side * by > 0 and (best is None or gap < best["structural_in"]):
            best = {"structural_in": round(gap, 1), "architect_in": round(gap - side * by, 1)}
    return best


def _covered_by(poly, others: Sequence[Sequence[Sequence[float]]]) -> float:
    """How much of an outline lies in the others together."""
    from shapely.geometry import Polygon
    from shapely.ops import unary_union
    hit = [Polygon(o).buffer(0) for o in others if _bbox_hit(poly, o)]
    g = Polygon(poly).buffer(0)
    return g.intersection(unary_union(hit)).area / max(g.area, 1e-9) if hit else 0.0


def compare_member(member: dict, bodies: Sequence[dict], lim: dict, ppi: float, own: Any = "look", others: Sequence[Sequence[Sequence[float]]] = ()) -> Dict[str, Any]:
    """The difference between one structural column and the architect's concrete around it.

    A column the architect draws as its own rectangle (`own`, picked for the whole sheet by own_bodies) is compared rectangle to rectangle: size,
    turn, place. One he draws against or into a wall is looked for on the faces that show (lib.plan_member_fit). A column no such rectangle is
    found for is measured by how far it stands out of his concrete; one that lies wholly in it, in a wall that hides where it ends, is "inside": its
    place is not proven, and that is said. `others`: the other structural members of the sheet."""
    P = [tuple(p) for p in member["polygon_a"]]
    ms = min_rect(P)
    out: Dict[str, Any] = {"differences": [], "struct_in": [_in(ms["short"], ppi), _in(ms["long"], ppi)], "arch_in": None,
                           "shift_in": None, "hits": []}
    near = _near_bodies(P, bodies, ppi, SEARCH_IN)
    near = [b for b in near if not b.get("thin") and (b["short_in"] >= BODY_MIN_IN or b["long_in"] >= 3 * BODY_MIN_IN)]
    out["near_polygons"] = [b["polygon"] for b in near]
    X, Y = _grid([P] + [b["polygon"] for b in near], pad=1.0, only=[P])
    inS = _mask(P, X, Y)
    U = _union_mask(near, X, Y) if near else np.zeros(X.shape, dtype=bool)
    unit = STEP * STEP / ppi / ppi
    s_area = float(inS.sum()) * unit
    cover = float((inS & U).sum()) * unit / max(s_area, 1e-9)
    out["covered"] = round(cover, 2)
    if own == "look":
        own = own_body(member, near, ppi)
    tol = lim["size_in"]
    sl, ss = ms["long"] / ppi, ms["short"] / ppi
    solid = MF.solid([b["polygon"] for b in near], ppi) if near else None
    seen = face = None
    if own is not None and cover >= 0.9 and _a_piece_of(own["rect"], ms, tol * ppi):
        own = None                                               # the rest of it is drawn in other pieces, or is the wall it is cast with: measured on the faces of them all
    if near and own is not None and tol * ppi < max(abs(ms["short"] - own["rect"]["short"]), abs(ms["long"] - own["rect"]["long"])) <= FACE_LINE_IN * ppi:
        there = MF.fit(ms["centre"], ms["angle"], sl, ss, solid, ppi, tol, SEARCH_IN, others)
        if there is not None and not there["turned"] and _fit_gap(there, sl, ss) <= tol:
            own = None                                           # this very column, with a line or a finish on one of its faces
    if near and own is None:
        face = MF.sides(ms["centre"], ms["angle"], sl, ss, solid, ppi, others)
        seen = MF.fit(ms["centre"], ms["angle"], sl, ss, solid, ppi, tol, SEARCH_IN, others)
        seen = _measured_there(seen, sl, ss, ms["angle"], solid, ppi, others)
    bare = cover < 0.2 and own is None and seen is None
    if cover < 0.9:
        bits = _bits_inside(P, bodies, lim["size_in"] * ppi)
        whole = False
        if len(bits) > 1:                                            # the ends that show are the ends of this very column
            m_ = min_rect([q for b in bits for q in b["polygon"]])
            whole = (abs(m_["short"] - ms["short"]) <= tol * ppi and abs(m_["long"] - ms["long"]) <= tol * ppi
                     and math.dist(m_["centre"], ms["centre"]) <= lim["shift_in"] * ppi)
        if bits and (whole or bare):                                 # another symbol is drawn over the architect's column: what shows of it is no "not drawn"
            out["near_polygons"] = [b["polygon"] for b in bits]
            out["differences"] = ["same"] if whole else ["joined"]
            out["part_drawn"] = True
            return out
    if bare:
        out["differences"] = ["not_drawn"]
        out["_excess_mask"] = (X, Y, inS)
        out["struct_outside_sqin"] = round(s_area, 1)
        return out
    ex = inS & ~U
    out["struct_outside_sqin"] = round(float(ex.sum()) * unit, 1)
    band = (2 * (ms["short"] + ms["long"]) / ppi) * tol / 2.0
    diffs: List[str] = []
    real = float(ex.sum()) * unit > band
    if own is not None:
        mb = own["rect"]
        out["arch_in"] = [_in(mb["short"], ppi), _in(mb["long"], ppi)]
        out["near_polygons"] = [own["polygon"]]
        off = [(ms["centre"][k] - mb["centre"][k]) / ppi for k in (0, 1)]
        dc = math.hypot(*off)
        out["shift_in"] = round(dc, 1)
        ds, dl = (ms["short"] - mb["short"]) / ppi, (ms["long"] - mb["long"]) / ppi
        square = ms["long"] / ms["short"] < 1.2 or mb["long"] / mb["short"] < 1.2        # a square has no long side to turn
        turn = _turn_of(ms, mb)
        # turned: the ends stand further out than the line-up error can explain
        turned = not square and turn > 3.0 and math.sin(math.radians(turn)) * min(ms["long"], mb["long"]) / 2 / ppi > lim["shift_in"]
        if turned:
            out["turn_deg"] = int(round(turn))
        out["apart"] = off
        _name_differences(diffs, ds, dl, tol, turned, dc, lim["shift_in"])       # two rectangles: every one of these is measured, however little is uncovered
        out["_away"] = off
        out["_his"] = [own["polygon"]]
    else:
        ends, wide = ([face[a + w] if face else None for w in "-+"] for a in "uv")            # how far his concrete goes past (or stops short of) each face
        shown = tuple(any(v is not None for v in q) for q in (ends, wide))
        reach = MF.stands_out(ms["centre"], ms["angle"], sl, ss, solid, ppi)
        out_of_it = real and reach["share"] > 0.02 and reach["out_in"] > lim["shift_in"]
        there = _better_there(seen, ends, wide, sl, ss, tol)
        # his concrete holds the column whole and goes on past one face: a bigger column, or one of this size that stands on beside a wall
        either = there and cover >= 0.97
        # faces that show on one side only leave the other way open: a column of this very size found by at least three faces settles both ways
        elsewhere = seen is not None and not seen["turned"] and not either and any(v is None for v in (*ends, *wide)) and seen["faces"] >= 3 \
            and _fit_gap(seen, sl, ss) <= tol and seen["off_in"] > lim["shift_in"]
        if cover >= 0.5 and all(shown) and (either or not there) and not elsewhere:
            _by_the_faces(out, diffs, ends, wide, sl, ss, tol, lim["shift_in"], ms["angle"], either)
            if diffs:                                                # his column as his faces show it: from each of them to the one across from it
                q = [v or 0.0 for v in (*ends, *wide)]
                out["_his"] = [_box_at(ms["centre"], ms["angle"], -sl / 2 - q[0], sl / 2 + q[1], -ss / 2 - q[2], ss / 2 + q[3], ppi)]
        elif seen is not None and (out_of_it or not all(shown) or cover >= 0.5) and (
                seen["off_in"] > lim["shift_in"] or seen["turned"] or _fit_gap(seen, sl, ss) > tol):
            a_long, a_short = seen["long_in"] or sl, seen["short_in"] or ss
            out["arch_in"] = [int(round(min(a_long, a_short))), int(round(max(a_long, a_short)))]
            out["shift_in"] = round(seen["off_in"], 1)
            out["near_polygons"] = [[[round(float(x), 2), round(float(y), 2)] for x, y in seen["polygon"]]]
            out["_away"] = [-seen["dx"], -seen["dy"]]
            out["by_faces"] = seen["faces"]
            at = (ms["centre"][0] + seen["dx"] * ppi, ms["centre"][1] + seen["dy"] * ppi)
            out["_his"] = [seen["polygon"], _box_at(at, ms["angle"] + (90.0 if seen["turned"] else 0.0), -a_long / 2, a_long / 2, -a_short / 2, a_short / 2, ppi)]
            if seen["turned"]:
                out["turn_deg"] = 90
            _name_differences(diffs, ss - a_short, sl - a_long, tol, seen["turned"], seen["off_in"], lim["shift_in"])
        elif out_of_it:
            diffs.append("stands_out")
            out["out_in"] = round(reach["out_in"], 1)
            out["_away"] = [reach["dx"], reach["dy"]]
            out["uncovered_pct"] = round(100.0 * reach["share"])
        elif not all(shown):
            diffs.append("inside")                               # all of it is concrete on the architect's plan; where it ends there does not show
            out["shows"] = ["along"] * shown[0] + ["across"] * shown[1]
    out["differences"] = diffs or ["same"]
    if not diffs and own is None and face and any(v is None for v in face.values()):
        out["side_hidden"] = True                                # alike on the sides that show
    if out.get("_away") and diffs:
        out["way"] = MF.side_words(*out["_away"])
    if diffs != ["inside"] and float(ex.sum()) * unit > band:
        out["_excess_mask"] = (X, Y, ex)
    return out


def _a_piece_of(his: dict, ms: dict, tol: float) -> bool:
    """Whether an outline of the architect's is only a piece of the column: shorter or narrower than it, and on no side bigger. (One that is bigger is
    his column, of another size.)"""
    ds, dl = his["short"] - ms["short"], his["long"] - ms["long"]
    if his["short"] > 0.9 * his["long"] or _turn_of(his, ms) > 45.0:                   # a stub as wide as it is long, or lying across: either way round
        ds, dl = min((ds, dl), (his["long"] - ms["short"], his["short"] - ms["long"]), key=lambda q: max(q))
    return max(ds, dl) <= tol and min(ds, dl) < -tol


#: a line, a tick or a finish drawn ON a face of the concrete is up to this thick (inches) and cannot be told from it: a size read from the faces that
#: show in a longer piece of concrete is another size only when it differs by more
FACE_LINE_IN = 1.8


def _measured_there(seen: Optional[dict], sl: float, ss: float, angle: float, solid, ppi: float, others) -> Optional[dict]:
    """A column found in another place, with the sides it has THERE: the place was found with the structural size, and his may be another."""
    if seen is None:
        return None
    P = seen["polygon"]
    lu, lv = math.dist(P[0], P[1]) / ppi, math.dist(P[1], P[2]) / ppi
    f = MF.sides(_centre(P), angle, lu, lv, solid, ppi, others)
    got = dict(seen)
    a, b = ("short_in", "long_in") if seen["turned"] else ("long_in", "short_in")
    for k, lo, hi, size in ((a, f["u-"], f["u+"], lu), (b, f["v-"], f["v+"], lv)):
        if lo is not None and hi is not None:
            if abs(lo + hi) <= FACE_LINE_IN:                       # a line or a finish on one face: no other size, and the faces that fit stay the place
                continue
            got[k] = size + lo + hi
            by = (hi - lo) / 2.0
            t = math.radians(angle + (0.0 if k == a else 90.0))
            got["dx"], got["dy"] = got["dx"] + by * math.cos(t), got["dy"] + by * math.sin(t)
    got["off_in"] = math.hypot(got["dx"], got["dy"])
    return got


def _better_there(seen: Optional[dict], ends, wide, sl: float, ss: float, tol: float) -> bool:
    """Whether a rectangle of the column's own size, measured on all its faces in another place, explains the concrete better than another size here."""
    here = max([abs(q[0] + q[1]) for q in (ends, wide) if q[0] is not None and q[1] is not None] or [0.0])
    return seen is not None and not seen["turned"] and here > tol and _fit_gap(seen, sl, ss) <= min(tol, here - 1.0)


def _by_the_faces(out: Dict[str, Any], diffs: List[str], ends: Sequence[Optional[float]], wide: Sequence[Optional[float]], sl: float, ss: float, tol: float, shift_tol: float, angle: float, either: bool = False) -> None:
    """A column that lies in the architect's concrete, told from the faces that show there: at least one along it and one across it. Two opposite
    faces give the size he draws and how far his stands from the structural one; one face alone, only how far that face stands apart. `either`: a
    bigger column and one in another place explain the concrete alike, so only the face that stands apart is told."""
    both = [q[0] is not None and q[1] is not None and not (either and abs(q[0] + q[1]) > tol) for q in (ends, wide)]
    size = [n + q[0] + q[1] if b else n for n, q, b in zip((sl, ss), (ends, wide), both)]
    mid = [(q[1] - q[0]) / 2.0 if b else 0.0 for q, b in zip((ends, wide), both)]
    a = math.radians(angle)
    way = lambda u, v: [u * math.cos(a) - v * math.sin(a), u * math.sin(a) + v * math.cos(a)]              # noqa: E731
    tol = max(tol, FACE_LINE_IN)
    turned = all(both) and sl / max(ss, 1e-6) >= 1.2 and size[1] > size[0] and abs(size[0] - ss) <= 2 * tol and abs(size[1] - sl) <= 2 * tol
    off = math.hypot(*mid)
    if all(both):
        out["apart"] = [-x for x in way(*mid)]
    if turned:
        out["turn_deg"] = 90
        _name_differences(diffs, ss - min(size), sl - max(size), tol, True, off, shift_tol)
    else:
        _name_differences(diffs, ss - size[1], sl - size[0], tol, False, off, shift_tol)
    if diffs:
        out["arch_in"] = [int(math.floor(min(size) + 0.5)), int(math.floor(max(size) + 0.5))]
        out["shift_in"], out["_away"] = round(off, 1), [-x for x in way(*mid)]
        out["by_faces"] = sum(v is not None for v in (*ends, *wide))
    one = [((-1.0 if i == 0 else 1.0), k, q[i]) for k, (q, b) in enumerate(zip((ends, wide), both)) if not b for i in (0, 1) if q[i] is not None and abs(q[i]) > shift_tol]
    if one:
        s, k, d = max(one, key=lambda q: abs(q[2]))
        w = way(*((s, 0.0) if k == 0 else (0.0, s)))
        out["one_face"] = {"in": round(abs(d), 1), "past": d > 0, "way": MF.side_words(*w)}
        if not diffs:
            diffs.append("one_face")
            out["way"] = out["one_face"]["way"]


def _box_at(centre: Tuple[float, float], angle: float, u0: float, u1: float, v0: float, v1: float, ppi: float) -> List[List[float]]:
    """A rectangle in the frame of a member (inches along and across it, from its middle), on the sheet."""
    fr = MF._Frame(centre, angle, ppi)
    return [list(fr.back(u, v)) for u, v in ((u0, v0), (u1, v0), (u1, v1), (u0, v1))]


#: a wall is looked for this far to each side of where the structural plan draws it (inches)
WALL_REACH_IN = 30.0


def _not_his(run: dict, theirs, half: float) -> dict:
    """One run of wall_faces with the faces that belong to ANOTHER structural member taken for not showing: the concrete past this wall is that one's."""
    from shapely.geometry import box
    out = dict(run)
    for k, sign in (("lo", -1.0), ("hi", 1.0)):
        v = run[k]
        if v is None or sign * v <= 1.0:
            continue
        a, b = sorted((sign * half, sign * half + v))
        strip = box(run["from"], a, run["to"], b)
        if strip.area > 0 and theirs.intersection(strip).area >= 0.6 * strip.area:
            out[k] = None
    return out


WALL_MOST_IN = LO.WALL_MOST_IN


def compare_wall(member: dict, bodies: Sequence[dict], lim: dict, ppi: float, others: Sequence[Sequence[Sequence[float]]] = ()) -> Dict[str, Any]:
    """The difference between one piece of structural wall and the architect's concrete along it: how far it stands from his, how thick his is, and
    over how much of its length he draws none (lib.plan_member_fit.wall_faces). A door through it, or a part he leaves out, is also told of the
    whole core by compare_core."""
    P = [tuple(p) for p in member["polygon_a"]]
    ms = min_rect(P)
    L, T = ms["long"] / ppi, ms["short"] / ppi
    near = [b for b in _near_bodies(P, bodies, ppi, WALL_REACH_IN + 2.0) if not b.get("thin")]
    out: Dict[str, Any] = {"differences": [], "struct_in": [_in(ms["short"], ppi), _in(ms["long"], ppi)], "arch_in": None, "shift_in": None, "hits": [],
                           "near_polygons": [b["polygon"] for b in near]}
    if not near:
        out.update(differences=["not_drawn"], covered=0.0)
        return out
    f = MF.wall_faces(ms["centre"], ms["angle"], L, T, MF.solid([b["polygon"] for b in near], ppi), ppi, lim["shift_in"], WALL_REACH_IN)
    fr = MF._Frame(ms["centre"], ms["angle"], ppi)
    if others:
        from shapely.ops import unary_union
        theirs = unary_union([MF.whole([tuple(q) for q in fr.to(o)]) for o in others if len(o) >= 3])
        f["runs"] = [_not_his(r, theirs, T / 2) for r in f["runs"]]
    tol, thick_tol = lim["shift_in"], lim["size_in"] + 0.5
    even: float = 0.0
    moved, thick, moved_at, thick_at, hidden = [], [], [], [], 0.0
    strip = lambda r: _box_at(ms["centre"], ms["angle"], r["from"], r["to"], -T / 2 + r["lo"], T / 2 + r["hi"], ppi)                                  # noqa: E731
    bare = [b - a for a, b in f["bare"]]
    ends = {-L / 2, L / 2}
    bare_in = sum(b - a for a, b in f["bare"] if b - a > tol or not ({round(a, 3), round(b, 3)} & {round(e, 3) for e in ends}))
    for r in f["runs"]:
        n, lo, hi = r["to"] - r["from"], r["lo"], r["hi"]
        on = [abs(v) <= tol for v in (lo, hi) if v is not None]
        apart = lo is not None and hi is not None and (lo >= T or hi <= -T)            # the concrete there does not even touch the wall's own place
        if apart and abs(hi - lo) > thick_tol:
            bare_in += n
            bare.append(n)
        elif lo is not None and hi is not None and abs(hi - lo) <= thick_tol:
            if abs(lo + hi) / 2 > tol:
                moved.append((n, (lo + hi) / 2))
                moved_at.append(r)
            else:
                even += n
        elif lo is not None and hi is not None and any(on) and -0.6 * T <= hi - lo <= 0.8 * T:
            thick.append((n, T + hi - lo))
            thick_at.append(r)
        elif lo is not None and hi is not None and not any(on) and -0.6 * T <= hi - lo <= 0.8 * T and (hi < 0 or lo > 0 or hi < lo):
            thick.append((n, T + hi - lo))
            thick_at.append(r)
        elif lo is not None and hi is not None and hi > lo and T + hi - lo <= WALL_MOST_IN and _as_long(f["runs"], r) >= 1.5 * (T + hi - lo):
            thick_at.append(r)
            thick.append((n, T + hi - lo))                         # both faces show, farther apart than the wall's own, and run on as the faces of a wall do
        elif any(on):
            even += n                                              # one face agrees; the other is lost in more concrete
        else:
            hidden += n
    least = max(min(T, 0.5 * L), 6.0)
    m_, t_ = sum(n for n, _v in moved), sum(n for n, _v in thick)
    out["bare_in"], out["covered"], out["_bare"] = round(bare_in, 1), round(1.0 - bare_in / L, 2), f["bare"]
    diffs = out["differences"]
    if bare_in >= 0.85 * L:
        diffs.append("not_drawn")
        return out
    out["_his"] = []
    if m_ >= max(least, 0.25 * L):
        off = _mid_of(moved)
        diffs.append("shifted")
        out["_his"] += [strip(r) for r in moved_at]
        out["shift_in"], out["_away"] = round(abs(off), 1), [-off * f["way"][0], -off * f["way"][1]]
        out["over_in"] = round(m_)
    if t_ >= max(2 * least, 0.4 * L):
        diffs.append("thickness")
        out["arch_in"] = [int(round(_mid_of(thick))), None]
        out["thick_over_in"] = round(t_)
        out["_his"] += [strip(r) for r in thick_at]
        if out["arch_in"][0] == out["struct_in"][0]:
            diffs.pop()
    if bare_in > max(tol, 1.5) and bare_in >= 3.0:
        diffs.append("partly")
    if not diffs:
        diffs.append("same" if even >= max(0.3 * L, min(least, L / 2)) else "inside")
    if out.get("_away"):
        out["way"] = MF.side_words(*out["_away"])
    return out


def _as_long(runs: Sequence[dict], r: dict) -> float:
    """How much of a wall's length the two faces of a run show in the same two places."""
    return sum(q["to"] - q["from"] for q in runs if q["lo"] is not None and q["hi"] is not None and abs(q["lo"] - r["lo"]) <= 1.0 and abs(q["hi"] - r["hi"]) <= 1.0)


def _turn_of(a: dict, b: dict) -> float:
    """The angle between the long sides of two rectangles, 0 to 90 degrees (min_rect's angle is its long side's)."""
    d = abs(a["angle"] - b["angle"]) % 180.0
    return min(d, 180.0 - d)


def _mid_of(runs: Sequence[Tuple[float, float]]) -> float:
    """The value in the middle of a wall's length, by length."""
    left = sum(n for n, _v in runs) / 2
    for n, v in sorted(runs, key=lambda r: r[1]):
        left -= n
        if left <= 1e-9:
            return float(v)
    return float(runs[-1][1])


def _fit_gap(seen: dict, long_in: float, short_in: float) -> float:
    """How much the sides that show differ from the structural column's (inches)."""
    return max(abs((seen["long_in"] if seen["long_in"] is not None else long_in) - long_in), abs((seen["short_in"] if seen["short_in"] is not None else short_in) - short_in))


def _name_differences(diffs: List[str], ds: float, dl: float, tol: float, turned: bool, off: float, shift_tol: float) -> None:
    """The words for one column: ds, dl how much longer its sides are than the architect's (inches), `off` how far the middles stand apart."""
    if abs(ds) > tol or abs(dl) > tol:
        # both sides at least as big = larger; both at most as big = smaller; one each = a different size
        diffs.append("larger" if ds >= -tol and dl >= -tol else "smaller" if ds <= tol and dl <= tol else "different_size")
    if turned:
        diffs.append("turned")
    if off > shift_tol + math.hypot(ds, dl) / 2.0:                      # one side kept and the other moved out: the middle moves by half of that, in each direction
        diffs.append("shifted")


# ══════════════════════════════════════════════════════════════════════════
# what a difference reaches
# ══════════════════════════════════════════════════════════════════════════

def hits_of(cmp_: dict, arch: dict, ppi: float) -> List[Dict[str, Any]]:
    """Doors, windows, parking stalls, stall lines and apartment boxes the structural excess overlaps."""
    mask = cmp_.get("_excess_mask")
    if mask is None:
        return []
    X, Y, ex = mask
    if not ex.any():
        return []
    unit = STEP * STEP / ppi / ppi
    res: List[Dict[str, Any]] = []
    for kind, items in (("door", arch["doors"]), ("window", arch["windows"])):
        for d in items:
            op, fr, sw = _door_geometry(d, ppi)
            m_open = _mask(op, X, Y) & ex
            m_frame = _mask(fr, X, Y) & ex
            m_swing = (_mask(sw, X, Y) & ex) if sw else None
            if not (m_open.any() or m_frame.any() or (m_swing is not None and m_swing.any())):
                continue
            width_in = abs(float(d["a1"]) - float(d["a0"])) / ppi
            coords = (Y if d["axis"] == "v" else X)[m_open] if m_open.any() else np.array([])
            blocked_in = (float(coords.max() - coords.min()) + STEP) / ppi if len(coords) else 0.0
            tag = d.get("_tag") or {}
            label = tag.get("tag") or ("opening" if d.get("kind") == "opening" else kind)
            res.append({"what": "exit door" if tag.get("exit") else ("opening" if d.get("kind") == "opening" else kind),
                        "label": label, "width_in": round(width_in, 1),
                        "clear_opening_overlap_in": round(min(blocked_in, width_in), 1),
                        "frame_overlap_sqin": round(float(m_frame.sum()) * unit, 1),
                        "swing_overlap_sqin": None if m_swing is None else round(float(m_swing.sum()) * unit, 1),
                        "polygon": [list(map(float, q)) for q in fr]})
    stalled = False
    for c in arch.get("stall_cells", []):
        mk = _mask(c["polygon"], X, Y) & ex
        if mk.sum() * unit < 4.0:
            continue
        stalled = True
        xs, ys = X[mk], Y[mk]
        res.append({"what": "parking stall", "label": c["number"], "stall_width_in": round(c["width_in"], 1),
                    "takes_width_in": round((float(xs.max() - xs.min()) + STEP) / ppi, 1),
                    "takes_depth_in": round((float(ys.max() - ys.min()) + STEP) / ppi, 1),
                    "overlap_sqin": round(float(mk.sum()) * unit, 1), "polygon": c["polygon"]})
    if not stalled:
        for s in arch["stalls"]:
            mk = _mask(s["polygon"], X, Y) & ex
            if mk.any():
                res.append({"what": "parking stall line", "label": None, "overlap_sqin": round(float(mk.sum()) * unit, 1),
                            "polygon": s["polygon"]})
    for a in arch["apartments"]:
        box = [(a["x0"], a["y0"]), (a["x1"], a["y0"]), (a["x1"], a["y1"]), (a["x0"], a["y1"])]
        mk = _mask(box, X, Y) & ex
        if mk.any():
            res.append({"what": "room", "label": a.get("name"), "overlap_sqin": round(float(mk.sum()) * unit, 1),
                        "polygon": [list(map(float, q)) for q in box]})
    return res


_RANK = {"exit door": 0, "door": 1, "opening": 1, "window": 2, "room": 3, "parking stall": 4, "parking stall line": 4}


def _rank(hits: Sequence[dict]) -> int:
    return min([_RANK.get(h["what"], 5) for h in hits] or [5])


# ══════════════════════════════════════════════════════════════════════════
# a core: the union of its walls against the union of the architect's concrete
# ══════════════════════════════════════════════════════════════════════════

def _clusters_of_walls(members: Sequence[dict], pad_pt: float) -> List[List[dict]]:
    groups: List[List[dict]] = []
    for m in members:
        mine = [g for g in groups if any(_bbox_hit(_pad(m["polygon_a"], pad_pt), o["polygon_a"]) for o in g)]
        merged = [m]
        for g in mine:
            merged += g
            groups.remove(g)
        groups.append(merged)
    return groups


#: the columns of a sheet prove its line-up themselves when at least this many, and this share, of those measured on all four faces stand within
#: this of one another (inches); what the members of one sheet are then measured against, and never finer than this
PROVE_MIN, PROVE_SHARE, PROVE_IN, SHIFT_LEAST_IN = 6, 0.6, 1.0, 1.25


def proven_limits(lim: dict, cmps: Sequence[dict]) -> dict:
    """`lim`, with the place told as finely as the sheet's own columns prove. The line-up error of a sheet is its worst corner, or what one long wall
    drawn in another place left open; when nearly all the columns stand on the architect's to within a fraction of that, the two drawings DO line
    up that well, and a member farther off is not hidden in an error that is not there."""
    D = np.array([c["apart"] for c in cmps if c.get("apart")], dtype=float).reshape(-1, 2)
    if len(D) < PROVE_MIN:
        return lim
    mid = np.median(D, axis=0)
    r = np.hypot(*(D - mid).T)
    on = r <= PROVE_IN
    if on.sum() < max(PROVE_MIN, PROVE_SHARE * len(D)):
        return lim
    spread = 2.0 * float(np.sqrt((r[on] ** 2).mean())) + float(np.hypot(*mid))
    fine = max(SHIFT_LEAST_IN, lim["size_in"], spread + lim["size_in"] / 2.0)
    if fine > lim["shift_in"] - 0.15:
        return lim
    return dict(lim, shift_in=round(fine, 2), line_up_in=lim["shift_in"], proven_by=int(on.sum()),
                basis=lim["basis"] + f"; {int(on.sum())} of {len(D)} columns stand on the architect's to within {spread:.2f} in, so the place is told as finely as that")


def _pad(poly, pad):
    a = np.array(poly, dtype=float)
    lo, hi = a.min(0) - pad, a.max(0) + pad
    return [(lo[0], lo[1]), (hi[0], lo[1]), (hi[0], hi[1]), (lo[0], hi[1])]


def _within(pts: np.ndarray, poly) -> np.ndarray:
    """The points of `pts` in the outline's own box: no other can lie in it."""
    a = np.array(poly, dtype=float)
    lo, hi = a.min(0), a.max(0)
    return pts[(pts[:, 0] >= lo[0]) & (pts[:, 0] <= hi[0]) & (pts[:, 1] >= lo[1]) & (pts[:, 1] <= hi[1])]


def _in_poly(poly, pt) -> bool:
    return bool(SC.inside([tuple(p) for p in poly], np.array([pt], dtype=float))[0])


def _components(mask: np.ndarray) -> List[np.ndarray]:
    from scipy import ndimage
    lab, n = ndimage.label(mask)
    return [lab == i for i in range(1, n + 1)]


#: a gap may be this much shorter than the door printed beside it (the frame laps the concrete)
LABEL_SHORT_IN = 4.0


def _give_labels(stretches: List[dict], near: List[List[dict]]) -> None:
    """Each printed size goes to the ONE gap it fits best: a 20 in gap beside a 36 in door is not that door. A gap holds several sizes
    only while they fit in it side by side. A size tagged W... is a window."""
    left = [s["long_in"] + LABEL_SHORT_IN for s in stretches]
    pairs = sorted(((abs(stretches[i]["long_in"] - min(l["w_in"], l["h_in"])), i, k) for i, ls in enumerate(near) for k, l in enumerate(ls)))
    used = set()
    for _d, i, k in pairs:
        l = near[i][k]
        if id(l) in used or min(l["w_in"], l["h_in"]) > left[i]:
            continue
        used.add(id(l))
        left[i] -= min(l["w_in"], l["h_in"])
        stretches[i]["window_labels" if str(l["tag"] or "").upper().startswith("W") else "door_labels"].append(
            {"tag": l["tag"], "size_in": [int(l["w_in"]), int(l["h_in"])]})


def compare_core(walls: Sequence[dict], bodies: Sequence[dict], lim: dict, ppi: float, labels: Sequence[dict] = (), dots: Optional[np.ndarray] = None) -> Dict[str, Any]:
    """One connected set of structural walls (a stair or elevator core) against the architect's concrete there.
    A difference is reported only where real structural concrete is absent from the architect's plan over more than the
    thickness of a wall (and more than the registration sliver): the union of the limbs against the union of
    the bodies, so a corner owned by a different piece on each plan is not a difference. What only the ARCHITECT draws
    there is told by itself, with everything else he draws and the structural plan does not (_his_alone)."""
    from scipy import ndimage
    polys = [[tuple(p) for p in w["polygon_a"]] for w in walls]
    thick = max(min_rect(p)["short"] for p in polys) / ppi
    near: List[dict] = []
    for b in bodies:
        if any(_bbox_hit(_pad(p, 6.0 * ppi), b["polygon"]) for p in polys):
            near.append(b)
    X, Y = _grid(polys + [b["polygon"] for b in near], pad=2.0, only=polys)
    S = np.zeros(X.shape, dtype=bool)
    for p in polys:
        S |= _mask(p, X, Y)
    U = _union_mask(near, X, Y) if near else np.zeros(X.shape, dtype=bool)
    unit = STEP * STEP / ppi / ppi
    r = max(1, int(round(0.25 * thick * ppi / STEP)))      # an absent stretch must be half a wall thick to count
    st = np.ones((2 * r + 1, 2 * r + 1), dtype=bool)
    out: Dict[str, Any] = {"thickness_in": round(thick, 1), "struct_in": [_in(min_rect(p)["short"], ppi) for p in polys[:1]] + [], "stretches": [],
                           "near_polygons": [b["polygon"] for b in near], "hits": []}
    union_ex = np.zeros(X.shape, dtype=bool)
    near_labels: List[List[dict]] = []
    for side in ("structural_only",):
        diff = ndimage.binary_opening(S & ~U, structure=st)
        for comp in _components(diff):
            pts = np.stack([X[comp], Y[comp]], 1)
            mr = min_rect(pts)
            long_in, short_in = mr["long"] / ppi, mr["short"] / ppi
            if long_in <= thick or short_in <= lim["shift_in"]:
                continue
            if dotted(_expanded(mr, 0.0), dots, ppi):
                continue                                             # he draws it dotted: his concrete there is named as not compared (_not_bare)
            doors_in = [l for l in labels if _in_poly(_expanded(mr, 30.0), (l["cx"], l["cy"]))]
            near_labels.append(doors_in)
            out["stretches"].append({"side": side, "long_in": round(long_in, 1), "short_in": round(short_in, 1),
                                     "door_labels": [], "window_labels": [],
                                     "centre": [round(float(pts[:, 0].mean()), 1), round(float(pts[:, 1].mean()), 1)],
                                     "area_sqin": round(float(comp.sum()) * unit, 1)})
            union_ex |= comp
    _give_labels(out["stretches"], near_labels)
    out["covered"] = round(float((S & U).sum() / max(S.sum(), 1)), 2)
    out["differences"] = ["absent_in_architect"] if out["stretches"] else ["same"]
    if union_ex.any():
        out["_excess_mask"] = (X, Y, union_ex)
    out["struct_outside_sqin"] = round(float((S & ~U).sum()) * unit, 1)
    return out


# ══════════════════════════════════════════════════════════════════════════
# wall marks and the engineer's own notes (the structural set's printed words)
# ══════════════════════════════════════════════════════════════════════════

_MARK = re.compile(r"^(SW-?\d{1,2}[A-Z])[,.;]?$")
_SECTION_PT_PER_IN = None


def read_wall_sections(page, pt_per_in: Optional[float] = None) -> List[Dict[str, Any]]:
    """The shear-wall sections a structural sheet draws (S-402): each stroked rectilinear outline split into
    its limbs, [{"limbs": [(length_in, thickness_in), ...], "marks": [...], "box"}]. The marks are the real-text
    marks printed in the section's own heading (inside or just under its box); lengths come from the drawn
    outline at the section's printed scale (`pt_per_in`, from the page's "1/2\" = 1'-0\"" when not given). A sheet
    with no section outline gives []."""
    ppi = pt_per_in or SC.sheet_pt_per_in(page)
    if not ppi:
        return []
    boxes = [b for b in page.directed_word_boxes if len(b) >= 6]
    marks = [(m.group(1).replace("SW", "SW-") if "-" not in m.group(1) else m.group(1), (b[1] + b[3]) / 2, (b[2] + b[4]) / 2)
             for b in boxes for m in [_MARK.match(str(b[0]))] if m]
    out = []
    for d in page.drawings:
        if d.get("filled") or not d.get("colour") or max(d["colour"]) > 60:
            continue
        for sub in _subpaths(d):
            pts = SC.simplify(sub[:-1] if math.dist(sub[0], sub[-1]) < 0.5 else sub)
            if len(pts) < 4:
                continue
            th = SC.rect_angle(pts)
            if th is None:
                continue
            try:
                limbs = SC.split_rectilinear(pts, th)
            except Exception:
                continue
            if not limbs:
                continue
            sized = sorted([(max(l[2] - l[0], l[3] - l[1]) / ppi, min(l[2] - l[0], l[3] - l[1]) / ppi) for l in limbs], reverse=True)
            if not sized or sized[0][0] < 48 or sized[-1][1] > 30 or sized[-1][1] < 6:
                continue
            a = np.array(pts)
            x0, y0, x1, y1 = a[:, 0].min(), a[:, 1].min(), a[:, 0].max(), a[:, 1].max()
            mk = sorted({m[0] for m in marks if x0 - 10 <= m[1] <= x1 + 10 and y0 - 10 <= m[2] <= y1 + 60})
            if mk:
                out.append({"limbs": [(round(l, 1), round(t, 1)) for l, t in sized], "marks": mk, "box": [x0, y0, x1, y1]})
    return out


def core_marks(walls: Sequence[dict], sections: Sequence[dict], ppi: float, tol_in: float = 3.5) -> Optional[Dict[str, Any]]:
    """The section marks of a core, when proven: the core's walls (length, thickness) are the limbs of ONE drawn
    section, limb for limb within `tol_in`. The marks are then the marks printed for that section. Which limb
    carries which mark is not read (the marks beside the limbs are stroke lettering), so the answer is the set."""
    mine = sorted([(max(min_rect(w["polygon_a"])["long"], 0) / ppi, min_rect(w["polygon_a"])["short"] / ppi) for w in walls], reverse=True)
    hit = []
    for sec in sections:
        lm = sec["limbs"]
        # a section outline's limbs can include the corner a limb shares: compare by the walls' lengths
        # allowing a limb to be one thickness longer
        if len(lm) != len(mine):
            continue
        if all(abs(a[1] - b[1]) <= tol_in and (abs(a[0] - b[0]) <= tol_in or abs(a[0] - b[0] - b[1]) <= tol_in)
               for a, b in zip(mine, lm)):
            hit.append(sec)
    if len(hit) == 1:
        sh = hit[0].get("sheet")
        return {"marks": hit[0]["marks"], "limbs": hit[0]["limbs"], "sheet": sh,
                "basis": f"the core's walls match the limbs of one {sh or 'structural'} section"}
    return None


_NOTE_WORDS = [re.compile(r"OPENINGS?", re.I), re.compile(r"(APPROV|SHOP DRAWING|VERIFY|ENGINEER)", re.I)]


#: a note longer than this many words is a page of rules: only its sentence about openings is quoted
_NOTE_LONG = 60
_NOTE_CLOSES = re.compile(r"^\W*(?:FILL|SEAL|PATCH|FIRE ?STOP|CLOSE|GROUT|CAULK|PACK)\b", re.I)


def _about_openings(body: str) -> Optional[str]:
    """The note as it is quoted: whole when it is short and says both words; of a long one only the sentences that say both, and none that is about
    filling an opening up. None when nothing of it is about approving an opening."""
    if not all(rx.search(body) for rx in _NOTE_WORDS):
        return None
    if len(body.split()) <= _NOTE_LONG:
        return body
    said = [s.strip() for s in re.split(r"(?<=[A-Za-z)\]][.;])\s+(?=\S)", body) if all(rx.search(s) for rx in _NOTE_WORDS) and not _NOTE_CLOSES.match(s) and len(s.split()) <= _NOTE_LONG]
    return " ... ".join(said[:2]) or None


def find_opening_notes(pages: Sequence[dict], open_page: Callable[[dict], Any], index_rows: Sequence[dict] = ()) -> List[Dict[str, Any]]:
    """Notes the engineer prints about openings in shear walls, found by their WORDS in each page's text layer:
    a printed line (with its continuation lines) that names openings and an approval, shop drawing or
    verification. [{"sheet", "note", "text"}]. Notes drawn as stroke lettering have no words to find and are not
    found: nothing is read from the picture and nothing is guessed."""
    out = []
    for ref in pages:
        pg = open_page(ref)
        try:
            ws = [b for b in pg.directed_word_boxes if len(b) >= 6 and b[5] == "ltr"]
        finally:
            try:
                pg.close()
            except Exception:
                pass
        ws.sort(key=lambda b: (round(b[2] / 4), b[1]))
        lines, cur = [], []
        for b in ws:
            if cur and abs(cur[-1][2] - b[2]) < 3:
                cur.append(b)
            else:
                if cur:
                    lines.append(cur)
                cur = [b]
        if cur:
            lines.append(cur)
        txt = [(" ".join(str(w[0]) for w in ln), min(w[1] for w in ln), ln[0][2]) for ln in lines]
        for k, (t, x0, y0) in enumerate(txt):
            m = re.match(r"^(\d{1,2})[.)]\s+(.*)", t)
            if not m:
                continue
            body = m.group(2)
            j = k + 1
            while j < len(txt) and abs(txt[j][1] - x0) < 40 and 0 < txt[j][2] - txt[j - 1][2] < 16 and not re.match(r"^\d{1,2}[.)]\s", txt[j][0]):
                body += " " + txt[j][0]
                j += 1
            body = _about_openings(body.strip())
            if body:
                out.append({"sheet": ref.get("sheet_number"), "note": m.group(1), "text": body, "source": "printed text of the sheet"})
    # second source, after the text layer: the notes the app stored when it read the sheet's picture at indexing
    # ("N. text" lines in the page-index row's notes). Only where the same sheet and number gave nothing above.
    have = {(str(o["sheet"]), o["note"]) for o in out}
    for row in index_rows:
        raw = row.get("notes")
        if not raw or not isinstance(raw, str):
            continue
        for part in re.split(r"\n(?=\d{1,2}\.)", raw):
            m = re.match(r"^(\d{1,2})\.+\s*(.*)$", part.strip(), re.S)
            if not m:
                continue
            body = _about_openings(" ".join(m.group(2).split()))
            key = (str(row.get("sheet_number")), m.group(1))
            if key in have or not body:
                continue
            have.add(key)
            out.append({"sheet": row.get("sheet_number"), "note": m.group(1), "text": body, "source": "read from the picture of the sheet"})
    return out


def approval_note(notes: Sequence[dict]) -> Optional[dict]:
    """The note that says an opening needs the engineer's approval: number and text both present, and the text names
    the engineer and an approval. S-402 note 2 (verify with the shop drawings) does not qualify. Callable by any lane
    (S-401 note 3 also bears on sleeves through beams)."""
    ok = [n for n in notes if n.get("note") and n.get("text") and all(w in str(n["text"]).upper() for w in ("ENGINEER", "APPROV", "OPENING"))]
    ok.sort(key=lambda n: "SHOP DRAWING" not in str(n["text"]).upper())
    return ok[0] if ok else None


# ══════════════════════════════════════════════════════════════════════════
# words
# ══════════════════════════════════════════════════════════════════════════

def _ordinal(level: str) -> str:
    return _floor_name(level)


def member_ppi(rows: Sequence[dict]) -> Optional[float]:
    """Points per real inch on the A sheet, from the members themselves: each outline's drawn sides over the
    inches the structural plan gave them (a sheet prints several scales; the plan's own is the members')."""
    vals = []
    for r in rows:
        a = r.get("attrs") or {}
        if r.get("polygon_a") and a.get("thickness_in") and a.get("length_in"):
            mr = min_rect(r["polygon_a"])
            vals.append(mr["short"] / float(a["thickness_in"]))
            vals.append(mr["long"] / float(a["length_in"]))
    if len(vals) < 4:
        return None
    v = float(np.median(vals))
    return v if sum(abs(x - v) / v < 0.03 for x in vals) >= 0.8 * len(vals) else None


def applicable(rows: Sequence[dict]) -> bool:
    return any((r.get("attrs") or {}).get("material") == "concrete" for r in rows)


def _pair_regs(summary: dict) -> Dict[str, dict]:
    out = {}
    for p in (summary or {}).get("pairs", []):
        for lv in (p.get("levels") or [p.get("level")]):
            out[lv] = p.get("registration") or {}
    return out



def _floor_name(level: str) -> str:
    m = re.match(r"^FLOOR_(\d+)$", level)
    if m:
        n = int(m.group(1))
        return {1: "1st", 2: "2nd", 3: "3rd"}.get(n, f"{n}th") + " floor"
    return "roof" if level == "ROOF" else level.lower()


def _floors_text(levels: Sequence[str]) -> str:
    ls = sorted(levels, key=lambda v: (0, int(v.split("_")[1])) if v.startswith("FLOOR_") else (1, 0))
    nums = [int(v.split("_")[1]) for v in ls if v.startswith("FLOOR_")]
    rest = [v for v in ls if not v.startswith("FLOOR_")]
    parts = []
    if nums:
        if len(nums) == 1:
            parts.append(_floor_name(f"FLOOR_{nums[0]}"))
        elif nums == list(range(nums[0], nums[-1] + 1)):
            parts.append(f"floors {nums[0]} to {nums[-1]}")
        else:
            parts.append("floors " + ", ".join(str(n) for n in nums))
    parts += [_floor_name(v) for v in rest]
    return " and ".join(parts)


PLACE_NONE = "marked on the picture"


def _between_numbers(arch: dict, poly) -> Optional[Tuple[str, str]]:
    """The two printed stall numbers either side of a stall line: the nearest number to its left and to its right
    on rows the line spans."""
    a = np.array(poly, dtype=float)
    lx, y0, y1 = float(a[:, 0].mean()), float(a[:, 1].min()), float(a[:, 1].max())
    left = [n for n in arch.get("stall_numbers", []) if n[1] < lx and y0 <= n[2] <= y1 and lx - n[1] < 300]
    right = [n for n in arch.get("stall_numbers", []) if n[1] > lx and y0 <= n[2] <= y1 and n[1] - lx < 300]
    if not left or not right:
        return None
    return max(left, key=lambda n: n[1])[0], min(right, key=lambda n: n[1])[0]


def place_of(arch: dict, centre: Tuple[float, float], hits: Sequence[dict]) -> str:
    """Where it is, in words the sheet itself prints: a door tag, a stall number, or a room label (a name over its area figure). Never an
    apartment: the nearest apartment number is as often the neighbour's, and no wall is looked at here. When none is proven, "marked on the picture"."""
    d = next((h for h in hits if h["what"] in ("exit door", "door", "opening")), None)
    if d:
        return f"by {d['what']} {d['label']}".replace("opening opening", "opening")
    ln = next((h for h in hits if h["what"] == "parking stall line"), None)
    if ln and not any(h["what"] == "parking stall" for h in hits):
        between = _between_numbers(arch, ln["polygon"])
        if between:
            return f"on the parking line between spaces {between[0]} and {between[1]}"
    st = [h["label"] for h in hits if h["what"] == "parking stall" and h["label"]]
    if st:
        return "at parking space" + ("s " if len(st) > 1 else " ") + " and ".join(st)
    rd = min(((math.hypot(r["cx"] - centre[0], r["cy"] - centre[1]), r) for r in arch.get("rooms", [])), default=None, key=lambda x: x[0])
    if rd and rd[0] <= 110.0:
        r = rd[1]
        return f"by {r['name']} ({r['sf']} SF)"
    return PLACE_NONE


def _place_on_every_sheet(found: Sequence[dict], top: dict) -> str:
    """The place of a member that differs on SEVERAL architect's plans. A door tag or a room name of one sheet may be another door or
    another room on the next (the door tagged FE2 on the roof is not the FE2 of floor 1), so a name is used for all floors only when
    every sheet has it at this spot; otherwise the place says on which floor it is read."""
    one = place_of(top["arch"], top["centre"], top["cmp"].get("hits", []))
    if len({f["sheet"] for f in found}) < 2:
        return one
    rooms = [place_of(f["arch"], f["centre"], []) for f in found]
    names = {re.sub(r" \([\d.,]+ SF\)$", "", r) for r in rooms}
    if len(names) == 1 and PLACE_NONE not in names:
        return rooms[0] if len(set(rooms)) == 1 else names.pop()
    full = [place_of(f["arch"], f["centre"], f["cmp"].get("hits", [])) for f in found]
    if len(set(full)) == 1 and not any(h["what"] in ("exit door", "door", "opening") for f in found for h in f["cmp"].get("hits", [])) or one == PLACE_NONE:
        return one
    return f"{one} on the {_floor_name(sorted(top['floors'], key=_lv_key)[0])}"


def _openings_at(found: Sequence[dict]) -> List[dict]:
    """The architect's openings that a core's item was made from, each where it lies on his page: the stretches without his concrete with a
    door or a window size beside them, and the doors and windows he draws there. `told`: a door or an opening, which the item names."""
    out = []
    for f in found:
        pid = str((f["members"][0].get("a_sheet") or {}).get("page_id") or "")
        for x in f["cmp"].get("stretches") or []:
            if x["side"] != "structural_only" or not (x.get("door_labels") or x.get("window_labels")):
                continue
            for w in f["members"]:                                   # it lies along the wall its middle stands in
                if _in_poly(w["polygon_a"], tuple(x["centre"])):
                    a, half = math.radians(min_rect(w["polygon_a"])["angle"]), x["long_in"] * f["ppi"] / 2
                    out.append({"page_id": pid, "at": list(x["centre"]), "to": [half * math.cos(a), half * math.sin(a)],
                                "kind": "doors" if x.get("door_labels") else "windows", "told": bool(x.get("door_labels"))})
        for h in f["cmp"].get("hits") or []:
            if h["what"] in ("exit door", "door", "opening", "window") and h.get("polygon"):
                mr = min_rect(h["polygon"])
                a = math.radians(mr["angle"])
                out.append({"page_id": pid, "at": list(_centre(h["polygon"])), "to": [mr["long"] / 2 * math.cos(a), mr["long"] / 2 * math.sin(a)],
                            "kind": "windows" if h["what"] == "window" else "doors", "told": h["what"] != "window"})
    return out


def _by_floor(found: Sequence[dict]) -> Optional[str]:
    """"1st floor: 2 doors F2 (A-101); roof: 2 doors FE2 and 2 windows W0 (A-106)" when a core differs on several architect's plans."""
    if len({f["sheet"] for f in found}) < 2:
        return None
    out = []
    for f in sorted(found, key=lambda f: _lv_key(sorted(f["floors"], key=_lv_key)[0])):
        n: Dict[Tuple[str, str], int] = defaultdict(int)
        for x in f["cmp"].get("stretches") or []:
            if x["side"] == "structural_only":
                for what in ("door", "window"):
                    for d in x.get(what + "_labels", []):
                        n[(what, str(d["tag"] or ""))] += 1
        if not n:
            for h in f["cmp"].get("hits") or []:
                if h["what"] in ("exit door", "door", "opening"):
                    n[("opening" if h["what"] == "opening" else "door", "" if h["label"] in (None, "door", "opening") else str(h["label"]))] += 1
        said = " and ".join(f"{k} {what}{'s' if k > 1 else ''}{' ' + tag if tag else ''}" for (what, tag), k in sorted(n.items())) or "walls that differ"
        out.append(f"{_floors_text(f['floors'])}: {said} ({re.sub(r'[.]00$', '', str(f['sheet']))})")
    return "; ".join(out)


def _where(floors_text: str, place: str) -> str:
    return f"{floors_text} ({place})" if place == PLACE_NONE else f"{floors_text}, {place}"


def _fmt(sz) -> str:
    return f"{sz[0]}x{sz[1]}" if sz else "no concrete"


def _reach_text(h: dict) -> str:
    if h["what"] in ("exit door", "door", "opening", "window"):
        nm = h["what"] if h["label"] in (None, h["what"]) else f"{h['what']} {h['label']}"
        if h.get("clear_opening_overlap_in"):
            return (f"The structural outline would stand about {h['clear_opening_overlap_in']:g} in into the clear opening of "
                    f"the {nm} ({h['width_in']:g} in wide)"
                    + (f" and {h['frame_overlap_sqin']:g} sq in into its frame zone" if h.get("frame_overlap_sqin") else "")
                    + (f", {h['swing_overlap_sqin']:g} sq in into its swing" if h.get("swing_overlap_sqin") else ""))
        return f"The structural outline reaches the {nm}'s frame zone ({h.get('frame_overlap_sqin') or 0:g} sq in)"
    if h["what"] == "room":
        return f"It reaches into apartment {h['label']}"
    if h["what"] == "parking stall":
        return (f"It takes about {h['takes_width_in']:g} in of the width of stall {h['label'] or ''} ({h['stall_width_in']:g} in wide), "
                f"{h['takes_depth_in']:g} in deep").replace("stall  (", "a stall (")
    return "It reaches a parking stall line"


#: the differences that say a member stands in another place
MOVED = {"shifted", "stands_out", "turned", "one_face"}
_PRIMARY = ["not_drawn", "turned", "shifted", "stands_out", "one_face", "different_size", "larger", "smaller", "joined", "inside"]


def _primary(diffs: Sequence[str]) -> str:
    for p in _PRIMARY:
        if p in diffs:
            return p
    return diffs[0]


ASK = "The two plans differ: ask the engineer and the architect."


def _inches(v) -> str:
    return f"{round(v):g}"


def _size_phrase(it: dict) -> str:
    return f"{_fmt(it['struct_in'])} against {_fmt(it['arch_in']) if it['arch_in'] else 'a body drawn only in part'}"


def _see(s_, a_) -> str:
    """What a person sees going from the structural column to the architect's: "14 inches thinner and 2 inches
    longer". Sizes are short x long in inches."""
    ds, dl = a_[0] - s_[0], a_[1] - s_[1]
    parts = []
    if abs(ds) >= 1:
        parts.append(f"{_inches(abs(ds))} inch{'es' if round(abs(ds)) != 1 else ''} {'thicker' if ds > 0 else 'thinner'}")
    if abs(dl) >= 1:
        parts.append(f"{_inches(abs(dl))} inch{'es' if round(abs(dl)) != 1 else ''} {'longer' if dl > 0 else 'shorter'}")
    return " and ".join(parts) or "the same size"


def _col_first(it: dict) -> str:
    """The first-level sentence of one column item."""
    d = it["differences"]
    where = _where(_floors_text(it["floors"]).capitalize(), it["place"])
    s_, a_ = it["struct_in"], it["arch_in"]
    if "not_drawn" in d:
        return f"{where}: the structural plan draws a {_fmt(s_)} column; the architect draws no concrete there. {ASK}"
    if d == ["joined"]:
        return (f"{where}: a {_fmt(s_)} column of which the architect's plan shows only pieces of concrete (another symbol may be drawn over it): "
                f"it is not compared. Check on site if its size matters.")
    if "turned" in d:
        t = it.get("turn_deg") or 90
        way_ = "turned a quarter turn" if t >= 85 else f"turned about {5 * round(t / 5) if t > 7 else t} degrees"
        far = (it["shift_in"] or 0) > it["limits"]["shift_in"]
        return (f"{where}: drawn {_fmt(s_)}, {way_}" + (f", and about {_n_in(it['shift_in'])} away" if far else "") + f" from where the architect draws it ({_fmt(a_)}). {ASK}")
    if "stands_out" in d and not a_:
        return (f"{where}: a {_fmt(s_)} column that reaches about {_n_in(it.get('out_in'))} out of the concrete the architect draws there"
                f"{', ' + it['way'] + ' on the drawing' if it.get('way') else ''}. {ASK}")
    if "one_face" in d and not a_ and it.get("one_face"):
        o = it["one_face"]
        said = (f"the architect's concrete goes on about {_n_in(o['in'])} past one face of this {_fmt(s_)} column" if o["past"] else
                f"one face of this {_fmt(s_)} column stands about {_n_in(o['in'])} outside the concrete the architect draws there")
        return f"{where}: {said}{', ' + o['way'] + ' on the drawing' if o.get('way') else ''}, so he draws it another size or in another place. {ASK}"
    if "shifted" in d:
        size = f" ({_fmt(a_)})" if s_ == a_ or "shifted" == d[0] else f" ({_fmt(a_)} there)"
        return (f"{where}: a {_fmt(s_)} column that stands about {_n_in(it['shift_in'] or 0)} from where the architect "
                f"draws it{size}{_moved_words(it)}. {ASK}")
    door = next((h for h in it["hits"] if h["what"] in ("exit door", "door", "opening", "window")), None)
    extra = ""
    if door and door.get("clear_opening_overlap_in"):
        nm = door["what"] if door["label"] in (None, door["what"]) else f"{door['what']} {door['label']}"
        extra = f" The bigger column would stand about {_inches(door['clear_opening_overlap_in'])} inches into the {nm} opening."
    return f"{where}: the structural plan draws a {_fmt(s_)} column; the architect draws it {_see(s_, a_)}.{extra} {ASK}" if a_ else f"{where}: {_size_phrase(it)}.{extra} {ASK}"


def _n_in(v) -> str:
    """Inches in words: to the half inch while it is small, so that 2.5 is not said as 2."""
    n = math.floor(float(v or 0) * 2 + 0.5) / 2 if (v or 0) < 6 else math.floor(float(v) + 0.5)
    return f"{n:g} inch{'' if n == 1 else 'es'}"


def _ft_in(v: float) -> str:
    n = int(round(v))
    return f"{n // 12} ft {n % 12} in" if n >= 12 else f"{n} in"


def _moved_words(it: dict) -> str:
    """", to the right on the drawing: 8 ft 10 in from the wall on the structural plan, 8 ft 1 in on the architect's"."""
    w = it.get("from_wall")
    out = f", {it['way']} on the drawing" if it.get("way") else ""
    if w:
        out += (f": about {_ft_in(w['structural_in'])} from the wall beside it on the structural plan and about {_ft_in(w['architect_in'])} on the architect's")
    return out


def _wall_first(it: dict) -> str:
    where = _where(_floors_text(it["floors"]).capitalize(), it["place"])
    d, (thick, long_) = it["differences"], it["struct_in"]
    size = f"{thick} in thick, {_ft_in(long_)} long" if "thickness" not in d else f"{_ft_in(long_)} long"
    if "not_drawn" in d:
        return f"{where}: the structural plan draws a concrete wall ({size}); the architect draws no concrete there. {ASK}"
    said = []
    if "shifted" in d:
        part = f" over {_ft_in(it['over_in'])} of its length" if it.get("over_in") and it["over_in"] < 0.8 * long_ else ""
        said.append(f"stands about {_n_in(it['shift_in'])} from where the architect draws it{part}{', ' + it['way'] + ' on the drawing' if it.get('way') else ''}")
    if "thickness" in d and it.get("arch_in"):
        said.append(f"is drawn {thick} in thick on the structural plan and about {it['arch_in'][0]} in on the architect's")
    if "partly" in d:
        said.append(f"has no concrete on the architect's plan along about {_ft_in(it.get('bare_in') or 0)} of its length")
    return f"{where}: a concrete wall ({size}) {', and '.join(said)}. {ASK}"


def _wall_detail(it: dict) -> List[str]:
    out = []
    for f in it.get("per_floor", []):
        t = f"{_floors_text(f['floors']).capitalize()}: structural {f['struct_in'][0]} in thick"
        t += f", architect about {f['arch_in'][0]} in" if f.get("arch_in") else ""
        t += f", {f['shift_in']:g} in apart{' (' + f['way'] + ')' if f.get('way') else ''}" if f.get("shift_in") else ""
        t += f", no concrete on the architect's plan along {f['bare_in']:g} in of its {f['struct_in'][1]} in" if (f.get("bare_in") or 0) >= 1 else ""
        out.append(t + (", the same" if "same" in f["differences"] else ""))
    return out + [f"limits: thickness {it['limits']['size_in']:g} in, place {it['limits']['shift_in']:g} in"]


#: one floor's result of a column in plain words
_STATE_WORDS = {"same": "the same", "larger": "bigger on the structural plan", "smaller": "smaller on the structural plan", "different_size": "another size", "turned": "turned",
                "shifted": "in another place", "not_drawn": "not drawn by the architect", "joined": "only pieces of it show on the architect's plan",
                "stands_out": "it reaches out of the architect's concrete", "one_face": "one face in another place", "inside": "in the architect's concrete, which hides where it ends"}


def _col_detail(it: dict) -> List[str]:
    out = [f"{_floors_text(pf['floors']).capitalize()}: structural {_fmt(pf['struct_in'])}"
           + (f", architect {_fmt(pf['arch_in'])}" if pf["arch_in"] else ", architect no concrete" if "not_drawn" in pf["differences"] else "")
           + (f", {pf['shift_in']:g} in apart" + (f" ({pf['way']})" if pf.get("way") else "") if pf.get("shift_in") else "")
           + (f", {pf['one_face']['in']:g} in ({pf['one_face']['way']})" if pf.get("one_face") and not pf["arch_in"] else "")
           + (f", {pf['out_in']:g} in" + (f" ({pf['way']})" if pf.get("way") else "") if pf.get("out_in") else "")
           + f": {', '.join(_STATE_WORDS.get(d, d) for d in pf['differences'])}"
           for pf in it.get("per_floor", [])]
    for h in it["hits"]:
        if h["what"] in ("exit door", "door", "opening", "window"):
            out.append(f"{h['what']} {h['label']}: {h['width_in']:g} in wide; the structural outline overlaps "
                       f"{h.get('clear_opening_overlap_in') or 0:g} in of the clear opening, {h.get('frame_overlap_sqin') or 0:g} sq in of the "
                       f"frame zone, {h.get('swing_overlap_sqin') or 0:g} sq in of the swing")
        elif h["what"] == "room":
            out.append(f"reaches into apartment {h['label']} ({h['overlap_sqin']:g} sq in)")
        elif h["what"] == "parking stall":
            out.append(f"parking space {h['label'] or '(number not read)'}: takes {h['takes_width_in']:g} in of its {h['stall_width_in']:g} in "
                       f"width, {h['takes_depth_in']:g} in deep")
        else:
            out.append("reaches a parking stall line")
    out.append(f"limits: size {it['limits']['size_in']:g} in, shift {it['limits']['shift_in']:g} in")
    return out


def _core_first(it: dict) -> str:
    where = _where(_floors_text(it["floors"]).capitalize(), it["place"])
    st = [x for x in it["stretches"] if x["side"] == "structural_only"]
    doors = [d for x in st for d in x.get("door_labels", [])]
    marks = it.get("marks")
    msh = (marks or {}).get("sheet") or "the structural section sheet"
    walls = (f"the concrete walls of the core marked {', '.join(marks['marks'][:-1])} and {marks['marks'][-1]} on {msh}"
             if marks and len(marks["marks"]) > 1 else (f"the concrete wall {marks['marks'][0]} ({msh})" if marks else "concrete shear walls"))
    if doors:
        sizes = {(d["size_in"][0], d["size_in"][1]) for d in doors}
        tags = sorted({d["tag"] for d in doors if d["tag"]})
        n = len(doors)
        num = {1: "a", 2: "two", 3: "three"}.get(n, str(n))
        sz = f"{list(sizes)[0][0]} x {list(sizes)[0][1]}" if len(sizes) == 1 else "different-size"
        tg = f" ({', '.join(tags)})" if tags else ""
        wins = [w for x in st for w in x.get("window_labels", [])]
        wt = sorted({w["tag"] for w in wins if w["tag"]})
        wd = f" and {'a window' if len(wins) == 1 else str(len(wins)) + ' windows'}{' (' + ', '.join(wt) + ')' if wt else ''}" if wins else ""
        s1 = (f"{where}: the architect draws {num} {sz} door{'s' if n > 1 else ''}{tg}{wd} through {walls}"
              f"{' (' + it['by_floor'].replace('(', '').replace(')', '') + ')' if it.get('by_floor') else ''}. The structural plan draws {'both walls' if n == 2 and not wins else 'them'} solid.")
    elif [h for h in it.get("hits") or [] if h["what"] in ("exit door", "door", "opening")]:
        dh = [h for h in it["hits"] if h["what"] in ("exit door", "door", "opening")]
        tags = sorted({str(h["label"]) for h in dh if h.get("label") and h["label"] not in ("door", "opening")})
        kind_ = "opening" if all(h["what"] == "opening" for h in dh) else "door"
        s1 = (f"{where}: the architect draws {'a' if len(dh) == 1 else len(dh)} {kind_}{'s' if len(dh) > 1 else ''}"
              f"{' (' + ', '.join(tags) + ')' if tags else ''} through {walls}. The structural plan draws {'them' if len(dh) > 1 else 'it'} solid.")
    else:
        s1 = (f"{where}: the structural plan draws {walls} where the architect's concrete stops, over "
              + " and ".join(f"{_inches(x['long_in'])} in" for x in st) + " of their length.")
    note = it.get("note_text")
    s2 = (f" The engineer must approve these openings before the walls are poured ({note['sheet']} note {note['note']})."
          if note and (doors or [h for h in it.get("hits") or [] if h["what"] in ("exit door", "door", "opening")]) else "")
    return f"{s1}{s2} {ASK}"


def _core_detail(it: dict) -> List[str]:
    out = [it["by_floor"]] if it.get("by_floor") else []
    for x in it["stretches"]:
        dl = "; ".join(f"door {d['tag'] or '(no tag)'} {d['size_in'][0]}\"x{d['size_in'][1]}\"" for d in x.get("door_labels", []))
        dl = "; ".join(([dl] if dl else []) + [f"window {d['tag']} {d['size_in'][0]}\"x{d['size_in'][1]}\"" for d in x.get("window_labels", [])])
        out.append(("structural concrete with none on the architect's plan: " if x["side"] == "structural_only"
                    else "architect's concrete with none on the structural plan: ") + f"{x['long_in']:g} x {x['short_in']:g} in"
                   + (f" ({dl})" if dl else ""))
    out.append(f"wall thickness {it['thickness_in']:g} in")
    if it.get("marks"):
        out.append(f"marks {', '.join(it['marks']['marks'])}: {it['marks']['basis']}; limbs {it['marks']['limbs']}; which limb carries which "
                   f"mark is not read")
    for n in it.get("notes", []):
        out.append(f"{n['sheet']} note {n['note']}: {n['text']} ({n.get('source', 'printed text of the sheet')})")
    if not it.get("notes"):
        out.append("no engineer's note about openings in shear walls was found as printed words in the set")
    return out


def _group_first(it: dict) -> str:
    n = len(it["members"])
    if it["place"] == "parking":
        stalls = [h for m in it["members"] for h in m["hits"] if h["what"] == "parking stall"]
        nums = sorted({h["label"] for h in stalls if h["label"]}, key=lambda v: int(v))
        takes = [h["takes_width_in"] for h in stalls if h["label"]]
        spaces = ", ".join(nums[:-1]) + f" and {nums[-1]}" if len(nums) > 1 else (nums[0] if nums else "")
        tail = (f" They take {_inches(min(takes))} to {_inches(max(takes))} inches from parking space{'s' if len(nums) > 1 else ''} {spaces}."
                if nums else " They stand on stall lines.")
        return f"{_floors_text(it['floors']).capitalize()}: {n} parking columns are bigger on the structural plan.{tail} {ASK}"
    if it["kind_text"] == "larger":
        per = defaultdict(int)
        for m in it["members"]:
            for f in m["floors"][:1]:
                per[f] += 1
        fl = ", ".join(f"{c} on the {_floor_name(f)}" for f, c in sorted(per.items(), key=lambda kv: _lv_key(kv[0])))
        sizes = Counter((tuple(m["struct_in"] or ()), tuple(m["arch_in"] or ())) for m in it["members"])
        said = [f"{c} of them {_fmt(s_)} in against the architect's {_fmt(a_)} in" for (s_, a_), c in sorted(sizes.items(), key=lambda kv: -kv[1]) if s_ and a_]
        if len(said) == 1 and sum(sizes.values()) == next(iter(sizes.values())):
            said = [re.sub(r"^\d+ of them ", "", said[0])]
        more = f"; {len(said) - 3} more sizes are in the details" if len(said) > 3 else ""
        return f"{n} more columns are bigger on the structural plan ({fl})" + (": " + ", ".join(said[:3]) + more if said else "") + f". {ASK}"
    shifts = sorted({round(m["shift_in"]) for m in it["members"] if m.get("shift_in")})
    sh = " and ".join(str(x) for x in shifts)
    return f"{n} columns stand {sh} inches from where the architect draws them ({_floors_text(it['floors'])}). {ASK}"


def _group_detail(it: dict) -> List[str]:
    out = []
    for m in it["members"]:
        t = f"{_floors_text(m['floors']).capitalize()}, {m['place']}: structural {_fmt(m['struct_in'])}, architect {_fmt(m['arch_in']) if m['arch_in'] else 'drawn only in part'}"
        if m.get("shift_in"):
            t += f", {m['shift_in']:g} in apart"
        for h in m["hits"]:
            if h["what"] == "parking stall":
                t += f"; parking space {h['label'] or '(number not read: the sheet prints none in that space)'}: takes {h['takes_width_in']:g} in of its {h['stall_width_in']:g} in width, {h['takes_depth_in']:g} in deep"
        out.append(t)
    return out


# ══════════════════════════════════════════════════════════════════════════
# the check
# ══════════════════════════════════════════════════════════════════════════

CLUSTER_PT = 8.0
#: a filled bar this thick can be a wall a door stands in (inches)
WALL_THICK_IN = (3.0, 20.0)
#: a paint lent by another plan is this sheet's concrete only when it covers at least this many, and this share, of the placed members
LENT_MIN, LENT_SHARE = 3, 0.6


def check(result: dict, open_page: Callable[[dict], Any], **kw: Any) -> Dict[str, Any]:
    """Every structural column and shear wall of `result` (plan_structural.run_track's output) against the
    architect's concrete. `open_page(page_ref)` is a PlanPage for an A sheet's page ref.

    out["ledger"] holds one entry for every column and wall of every floor the structural plans draw (lib.plan_member_ledger), whatever became
    of it; out["ledger_missing"] the sheets with a member nothing accounts for, which are then not called compared."""
    ledger: Dict[int, dict] = {}
    only: List[dict] = []
    out = _check(result, open_page, ledger, only, **kw)
    return close_ledger(out, result.get("rows") or [], ledger, only)


NO_OUTLINE = "the architect's plan draws no outline of a column or wall where they stand, and no legend shows which of its fills is concrete"
DRAWN_NEAR = "the architect's plan draws a shape of that kind only in another place, turned or of another size, and no legend shows which of its fills is concrete"
#: a side of a member is drawn when lines run along this share of it, this near and this straight along it (inches, degrees)
OUTLINE_SHARE, OUTLINE_NEAR_IN, OUTLINE_ALONG_DEG = 0.6, 1.5, 8.0


#: how near the architect has to draw something for his plan to be a plan of that place at all (inches)
HIS_PLAN_NEAR_IN = 480.0


def _no_outline_there(drawings: Sequence[dict], rows: Sequence[dict], ppi: float, near_in: float = OUTLINE_NEAR_IN, on_his_plan: bool = False) -> List[dict]:
    """The structural columns and walls the architect draws no outline of within `near_in`: asked where nothing says which of his fills is concrete. That
    he draws nothing there is a truer word to the reader than that his fills could not be told apart. `on_his_plan`: only where he draws something near."""
    segs, painted = [], []
    for d in drawings or ():
        if on_his_plan and d.get("filled") and d.get("colour") and max(d["colour"]) < PAPER:
            painted.append(d)
        for it in d.get("items") or ():
            if it[0] == "l":
                segs.append((*it[1], *it[2]))
            elif it[0] == "re":
                x0, y0, x1, y1 = it[1]
                segs += [(x0, y0, x1, y0), (x1, y0, x1, y1), (x1, y1, x0, y1), (x0, y1, x0, y0)]
    S = np.array(segs, dtype=float).reshape(-1, 4)
    near, step, out = near_in * ppi, 1.0 * ppi, []
    lo, hi = np.minimum(S[:, :2], S[:, 2:]), np.maximum(S[:, :2], S[:, 2:])
    for r in rows:
        P = np.array(r["polygon_a"], dtype=float)
        if on_his_plan and _in_a_fill(painted, P):                   # a mass that may be his concrete, and hides where the member ends
            continue
        if on_his_plan and not ((lo <= P.max(0) + HIS_PLAN_NEAR_IN * ppi) & (hi >= P.min(0) - HIS_PLAN_NEAR_IN * ppi)).all(1).any():
            continue
        T = S[((lo <= P.max(0) + near) & (hi >= P.min(0) - near)).all(1)]
        d = T[:, 2:] - T[:, :2]
        n = np.hypot(d[:, 0], d[:, 1])
        T, d, n = T[n > step], d[n > step], n[n > step]
        sides = []
        for a, b in zip(P, np.roll(P, -1, axis=0)):
            length = float(np.hypot(*(b - a)))
            if length < step:
                continue
            u = (b - a) / length
            k = max(int(length / step), 2)
            at = a + np.outer((np.arange(k) + 0.5) / k * length, u)
            along = np.abs(d @ u) >= n * math.cos(math.radians(OUTLINE_ALONG_DEG))
            if not along.any():
                sides.append((length, 0.0))
                continue
            A, e, m = T[along, :2], d[along], n[along]
            t = np.clip(((at[:, None] - A[None]) * e[None]).sum(-1) / (m * m), 0.0, 1.0)
            sides.append((length, float((np.hypot(*np.moveaxis(at[:, None] - (A[None] + t[..., None] * e[None]), -1, 0)).min(1) <= near).mean())))
        # a column with fewer than three of its sides drawn is no outline of a column: the two that are may be the faces of the wall it stands in
        long_ = max((q[0] for q in sides), default=0.0)
        need, of = (3, sides) if r.get("element") == "column" else (2, [q for q in sides if q[0] >= 0.5 * long_])
        if on_his_plan and r.get("element") == "column" and len(sides) == 4 and any(min(sides[k][1], sides[k + 2][1]) >= OUTLINE_SHARE for k in (0, 1)):
            continue                                                 # both faces along a wall of its own thickness: it may stand in that wall
        if sides and sum(share >= OUTLINE_SHARE for _l, share in of) < need:
            out.append(r)
    return out


#: a fill lighter than this in every colour is paper; a member covered by one fill over this share of it may be hidden in it
PAPER, IN_A_FILL = 250, 0.95


#: an outline whose two sizes are within this share of a member's own is one of its kind; for the thickness of a wall less is allowed, since a light wall
#: beside it is no concrete wall. A column is looked for this far from its place, a wall this far to its side
LIKE_SIZE, LIKE_THICK, LIKE_COLUMN_IN, LIKE_WALL_IN = 0.6, 0.75, 30.0, 12.0
#: past its own place only a shape of its very sizes is taken for the column: a closet or a pier may have about the size of one
SAME_SIZE = 0.9


def _drawn_near(drawings: Sequence[dict], rows: Sequence[dict], every: Sequence[dict], ppi: float) -> List[dict]:
    """Those of `rows` the architect does draw, only not where the structural plan does: a shape of a column's kind close by that belongs to no other
    member of `every` (moved, turned or of another size), or two faces of such a wall. To say that he shows no column there would be untrue. The sides of
    one shape are drawn in one kind of line: a dimension line and the face of a wall make none."""
    segs, kinds = [], {}
    for d in drawings or ():
        pen = kinds.setdefault((d.get("layer"), bool(d.get("filled")), str(d.get("width")), str(d.get("colour"))), len(kinds))
        for it in d.get("items") or ():
            if it[0] == "l":
                segs.append((*it[1], *it[2], pen))
            elif it[0] == "re":
                x0, y0, x1, y1 = it[1]
                segs += [(x0, y0, x1, y0, pen), (x1, y0, x1, y1, pen), (x1, y1, x0, y1, pen), (x0, y1, x0, y0, pen)]
    S = np.array(segs, dtype=float).reshape(-1, 5)
    S, pens = S[:, :4], S[:, 4]
    lo, hi, mids = np.minimum(S[:, :2], S[:, 2:]), np.maximum(S[:, :2], S[:, 2:]), {}
    for r in every:
        P = np.array(r["polygon_a"], dtype=float)
        mids[json.dumps(r["polygon_a"])] = (P.min(0) + P.max(0)) / 2
    out = []
    for r in rows:
        P = np.array(r["polygon_a"], dtype=float)
        E = np.roll(P, -1, axis=0) - P
        n = np.hypot(E[:, 0], E[:, 1])
        u = E[int(n.argmax())] / max(float(n.max()), 1e-9)
        R, wall = np.array([u, (-u[1], u[0])]), r["element"] != "column"          # the member's own directions: along its longer side, and across
        size, mid = np.ptp(P @ R.T, axis=0) / ppi, (P.min(0) + P.max(0)) / 2
        reach = (max(size) + LIKE_COLUMN_IN) * ppi
        by = ((lo <= P.max(0) + reach) & (hi >= P.min(0) - reach)).all(1)
        own, ways = [m for k, m in mids.items() if k != json.dumps(r["polygon_a"])], [(R, False)]
        if not wall:                                                   # a column may be drawn in its place turned by any angle: so are the lines he draws over it
            on = ((lo <= P.max(0)) & (hi >= P.min(0))).all(1)
            v = S[on, 2:] - S[on, :2]
            v, base = v[np.hypot(v[:, 0], v[:, 1]) >= LIKE_SIZE * min(size) * ppi], math.atan2(u[1], u[0])
            t = np.unique(np.round((np.degrees(np.arctan2(v[:, 1], v[:, 0]) - base) % 90.0) * 2) / 2)
            for w in np.radians(t[(t > 3.0) & (t < 87.0)][:24]) + base:
                ways.append((np.array([(math.cos(w), math.sin(w)), (-math.sin(w), math.cos(w))]), True))
        if any(_drawn_along(np.concatenate([S[by, :2] @ W.T, S[by, 2:] @ W.T], axis=1), pens[by], tuple(size), W @ mid, [W @ m for m in own], ppi, wall, turned) for W, turned in ways):
            out.append(r)
    return out


def _drawn_along(T: np.ndarray, pen: np.ndarray, size: Tuple[float, float], c: np.ndarray, own: Sequence[np.ndarray], ppi: float, wall: bool, turned: bool) -> bool:
    """_drawn_near for one member and one pair of directions; `T`: the architect's lines, in those directions."""
    a, b = size
    d = np.abs(T[:, 2:] - T[:, :2])
    lines = {k: np.unique(np.round(np.column_stack([(T[m, 1 - k] + T[m, 3 - k]) / 2, np.minimum(T[m, k], T[m, 2 + k]), np.maximum(T[m, k], T[m, 2 + k]), pen[m]]), 2), axis=0)
             for k in (0, 1) for m in [(d[:, 1 - k] <= 0.05 * d[:, k]) & (d[:, k] >= 3.0 * ppi)]}              # (where it lies, from, to, its kind of line) of the lines along k
    if wall:
        f = lines[0][np.minimum(lines[0][:, 2], c[0] + a * ppi / 2) - np.maximum(lines[0][:, 1], c[0] - a * ppi / 2) >= 0.5 * a * ppi]
        gap, mid = np.abs(f[:, None, 0] - f[None, :, 0]) / ppi, (f[:, None, 0] + f[None, :, 0]) / 2
        return bool(((f[:, None, 3] == f[None, :, 3]) & (gap >= LIKE_THICK * b) & (gap <= b / LIKE_THICK) & (np.abs(mid - c[1]) <= LIKE_WALL_IN * ppi)).any())
    return any(_closed_like(lines[k], lines[1 - k], size, ppi, k, c, own, turned) for k in (0, 1))


def _closed_like(faces: np.ndarray, ends: np.ndarray, size: Tuple[float, float], ppi: float, k: int, c: np.ndarray, own: Sequence[np.ndarray],
                 turned: bool = False) -> bool:
    """Whether two faces and an end between them draw a shape of about this size, either way round, near `c`, that stands on no other member's place:
    one of its very sizes, or one that covers part of the member's own place; turned at an angle, only one that stands about in that place."""
    like = lambda x, y, by: any(by * p <= x <= p / by and by * q <= y <= q / by for p, q in (size, size[::-1]))     # noqa: E731
    near, least = 1.5 * ppi, LIKE_SIZE * min(size) * ppi
    faces = faces[faces[:, 2] - faces[:, 1] >= least]
    for i, f in enumerate(faces):
        for g in faces[i + 1:]:
            wide = (g[0] - f[0]) / ppi
            if wide > max(size) / LIKE_SIZE:
                break                                                  # they are in order of where they lie
            if wide < LIKE_SIZE * min(size) or f[3] != g[3]:
                continue
            for end in ends[ends[:, 3] == f[3]]:
                if end[1] > f[0] + near or end[2] < g[0] - near:
                    continue                                           # it does not close the two
                for near_end, far_end, way in ((1, 2, 1), (2, 1, -1)):
                    if min(abs(f[near_end] - end[0]), abs(g[near_end] - end[0])) > near:
                        continue
                    long_ = min((f[far_end] - end[0]) * way, (g[far_end] - end[0]) * way) / ppi
                    if not like(long_, wide, LIKE_SIZE):
                        continue
                    at = np.array([end[0] + way * long_ * ppi / 2, (f[0] + g[0]) / 2][::1 if k == 0 else -1])
                    over = np.array([long_, wide][::1 if k == 0 else -1]) / 2 + np.array(size) / 2 - np.abs(at - c) / ppi
                    there = math.dist(at, c) <= max(size) * ppi / 2 if turned else over.min() > 2.0
                    if (there or not turned and like(long_, wide, SAME_SIZE) and math.dist(at, c) <= LIKE_COLUMN_IN * ppi) and all(math.dist(at, o) > math.dist(at, c) for o in own):
                        return True
    return False


def _in_a_fill(painted: Sequence[dict], P: np.ndarray) -> bool:
    """Whether one filled shape of the architect's covers the member as good as whole."""
    from shapely.geometry import Polygon
    p, (x0, y0), (x1, y1) = Polygon(P), P.min(0), P.max(0)
    for d in painted:
        a, b, c, e = d["rect"]
        if min(c, x1) - max(a, x0) < 0.9 * (x1 - x0) or min(e, y1) - max(b, y0) < 0.9 * (y1 - y0):
            continue
        rings: List[List[tuple]] = []                               # each closed line of the path; one inside another is paper (a frame round the sheet)
        for it in d["items"]:
            if it[0] == "re":
                q = it[1]
                rings.append([(q[0], q[1]), (q[2], q[1]), (q[2], q[3]), (q[0], q[3])])
            elif it[0] in ("l", "c"):
                if not rings or rings[-1][-1] != tuple(it[1]):
                    rings.append([tuple(it[1])])
                rings[-1].append(tuple(it[-1]))
        shape = Polygon()
        for ring in rings:
            if len(ring) >= 3:
                shape = shape.symmetric_difference(Polygon(ring).buffer(0))
        if p.intersection(shape).area >= IN_A_FILL * p.area:
            return True
    return False


def close_ledger(out: Dict[str, Any], rows: Sequence[dict], ledger: Dict[int, dict], only: Sequence[dict] = (), why: Optional[str] = None) -> Dict[str, Any]:
    """The members the comparison did not reach, each with its reason: its drawing not lined up, not poured concrete, round, or on a sheet that
    could not be compared. One that has no reason is a fault of the comparison, and says so."""
    from lib import plan_structural as T
    given, sheets = why, {}
    out.setdefault("not_checked", [])
    for n in out["not_checked"]:
        if n.get("sheet") and not n.get("count"):
            sheets.setdefault(str(n["sheet"]), str(n.get("why") or ""))
    missing = set()
    drawn = ML.drawn(rows)
    for r in ML.missing(drawn, ledger):
        at = r.get("attrs") or {}
        sheet = str((r.get("a_sheet") or {}).get("sheet_number"))
        do = ML.ON_SITE
        if at.get("material") != "concrete":
            why, do = (("the structure is framed in steel studs, and only poured concrete is compared here" if T.material_of([r]) == T.STEEL_STUDS else
                        "what it is made of could not be told"), "Compare the two plans by eye before framing.")
        elif r.get("placement") != "placed" or not r.get("polygon_a"):
            why = PARTS.whose_words(r.get("refused")) or "the structural drawing could not be lined up with the architect's plan with enough certainty"
        elif at.get("shape") == "round":
            why = "a round column is not compared with the architect's concrete"
        elif sheet in sheets or given:
            why, do = given or sheets[sheet], "Compare the two plans by eye at each of them before the forms are set."
        else:
            why = ML.LEFT_OUT
            missing.add(sheet)
        ledger[ML.key(r)] = ML.entry(r, ML.UNTOLD, reason=why, do=do)
    out["ledger"] = [ledger[ML.key(r)] for r in drawn] + list(only)
    out["ledger_missing"] = sorted(missing)
    for sheet in sorted(missing):
        n = sum(1 for e in out["ledger"] if e["reason"] == ML.LEFT_OUT and e["a_sheet"] == re.sub(r"\.00$", "", sheet))
        out["not_checked"].append({"sheet": sheet, "count": n, "why": ML.LEFT_OUT, "levels": sorted({e["level"] for e in out["ledger"] if e["reason"] == ML.LEFT_OUT}, key=_lv_key)})
    groups: Dict[Tuple[str, str], List[dict]] = defaultdict(list)
    for e in out["ledger"]:
        if e["state"] == ML.UNTOLD and e["reason"] in (ML.INSIDE, ML.HIDDEN_WALL, ML.DOTTED):
            groups[(e["a_sheet"], e["reason"])].append(e)
    for (sheet, why), es in sorted(groups.items()):
        out["not_checked"].append({"sheet": sheet, "count": len(es), "why": why, "do": es[0]["do"], "levels": sorted({e["level"] for e in es}, key=_lv_key),
                                   "members": [e["polygon_a"] for e in es], "of": es[0]["element"]})
    return out


def _check(result: dict, open_page: Callable[[dict], Any], ledger: Dict[int, dict], only: List[dict], *, arch_cache: Optional[dict] = None,
           sections_page: Optional[dict] = None, sections_pages: Sequence[dict] = (), notes_pages: Sequence[dict] = (), notes: Optional[List[dict]] = None,
           index_rows: Sequence[dict] = ()) -> Dict[str, Any]:
    rows = [r for r in result.get("rows", []) if r.get("element") in ("column", "shear_wall")
            and r.get("polygon_a") and r.get("placement") == "placed"
            and (r.get("attrs") or {}).get("drawn_as") == "at_level"]
    # the track-wide switch (applicable) says some sheet is concrete; each ROW decides for itself: a cold-formed steel wall of the same
    # track is not a concrete member and is never compared with the architect's concrete paint
    not_concrete = [r for r in rows if (r.get("attrs") or {}).get("material") != "concrete"]
    rows = [r for r in rows if (r.get("attrs") or {}).get("material") == "concrete"]
    out: Dict[str, Any] = {"applicable": applicable(result.get("rows", [])), "items": [], "summary": [], "not_checked": [],
                           "limits": {}, "members": [], "not_on_framing": []}
    if not out["applicable"]:
        from lib import plan_structural as T
        studs = T.material_of(result.get("rows", [])) == T.STEEL_STUDS
        out["not_checked"].append({"why": (("the structure of this set is not cast-in-place concrete (steel studs): there are no concrete "
                                            "columns or shear walls to compare with the architect's concrete") if studs else
                                           "what the columns and walls are made of could not be told, so they were not compared with the architect's concrete") if not_concrete else
                                          ("no cast-in-place concrete column or shear wall was read from the structural plans, so nothing was "
                                           "compared with the architect's concrete")})
        return out
    if not_concrete:
        from lib import plan_structural as T
        out["not_checked"].append({"why": ("these framing members are not cast-in-place concrete (steel studs), so there is no concrete to compare with the "
                                           "architect's concrete") if T.material_of(not_concrete) == T.STEEL_STUDS else
                                          "what these framing members are made of could not be told, so they were not compared with the architect's concrete", "count": len(not_concrete),
                                   "levels": sorted({r["level"] for r in not_concrete}, key=_lv_key)})
    # a ROUND column is not compared: the comparison reads and measures rectangles only, and an architect's circle it does
    # not read would be reported as concrete the architect does not draw
    round_ = [r for r in rows if (r.get("attrs") or {}).get("shape") == "round"]
    if round_:
        rows = [r for r in rows if (r.get("attrs") or {}).get("shape") != "round"]
        out["not_checked"].append({"why": "a round column is not compared with the architect's concrete (the comparison measures "
                                          "rectangles only); in the parking check it counts with its diameter as both sides", "count": len(round_), "levels": sorted({r["level"] for r in round_}, key=_lv_key)})
    regs = _pair_regs(result.get("summary"))
    by_page: Dict[Tuple[str, str], List[dict]] = defaultdict(list)
    for r in rows:
        by_page[(r["a_sheet"]["page_id"], r["a_sheet"].get("sheet_number"))].append(r)
    round_by_page: Dict[Tuple[str, str], List[dict]] = defaultdict(list)
    for r in round_:
        if r.get("element") == "column":
            key_ = (r["a_sheet"]["page_id"], r["a_sheet"].get("sheet_number"))
            round_by_page[key_].append(r)
            by_page.setdefault(key_, [])
    # A TYPICAL PLAN WITH A FRAMING SHEET PER FLOOR: each sheet is compared by itself, for its own floors
    for key_ in list(by_page):
        by_s: Dict[str, Tuple[List[dict], List[dict]]] = defaultdict(lambda: ([], []))
        for kind_, group in enumerate((by_page[key_], round_by_page.get(key_, []))):
            for r in group:
                by_s[str((r.get("s_sheet") or {}).get("page_id") or (r.get("s_sheet") or {}).get("sheet_number"))][kind_].append(r)
        floors_ = [{r["level"] for r in rs_ + ro_} for rs_, ro_ in by_s.values()]
        if len(by_s) > 1 and sum(map(len, floors_)) == len(set().union(*floors_)):
            for n_, (rs_, ro_) in by_s.items():
                by_page[key_ + (n_,)], round_by_page[key_ + (n_,)] = rs_, ro_
            by_page.pop(key_)
    arch_cache = arch_cache if arch_cache is not None else {}
    legends: Optional[List[dict]] = None
    alone: List[dict] = []
    everywhere: Dict[str, List[dict]] = defaultdict(list)            # every member of the framing, whatever it is made of and however it is drawn
    for r in result.get("rows", []):
        if r.get("element") in ML.COLUMNS + ML.WALLS and r.get("polygon_a"):
            everywhere[str((r.get("a_sheet") or {}).get("page_id"))].append(r)
    findings: List[dict] = []
    titles = {str(p.get("page_id")): p.get("sheet_title") for p in index_rows}

    def _title(ref):
        return (ref or {}).get("sheet_title") or titles.get(str((ref or {}).get("page_id")))
    # a sheet with no wall legend of its own waits until the others are read: their legends may prove the paint it uses
    work = [(k, v, False) for k, v in sorted(by_page.items(), key=lambda kv: str(kv[0][1:]))]
    for key_, rs, again in work:
        pid, sheet = key_[:2]
        # THE ONE PLAN RULE (plan_sheet_kind): only a whole-floor plan made for the floor is compared; a partial, demolition or
        # other-purpose sheet says nothing about the places it does not show, so no "the architect draws no concrete body here" item
        from lib import plan_sheet_kind as _K
        bad = None
        rounds = round_by_page.get(key_, [])
        every = rs + rounds
        for ref in (every[0]["a_sheet"], every[0].get("s_sheet")):
            n, t = (ref or {}).get("sheet_number"), _title(ref)
            bad = bad or _K.not_whole_why(n, t) or _K.other_purpose_why(n, t)
        if bad:
            out["not_checked"].append({"sheet": sheet, "levels": sorted({r["level"] for r in every}), "why": bad})
            continue
        ck = (pid, member_ppi(rs or rounds))        # the read depends on the page AND the scale its members fix: two sheets on one page may differ
        if ck not in arch_cache:
            pg = open_page(every[0]["a_sheet"])
            try:
                arch_cache[ck] = read_arch(pg, ck[1])
            finally:
                try:
                    pg.close()
                except Exception:
                    pass
        arch = arch_cache[ck]
        if arch.get("refused") and not again and arch.get("ppi") is not None:
            work.append((key_, rs, True))
            continue
        if arch.get("refused") and again:
            if legends is None:                                      # a legend sheet of its own, read once and only when a plan needs it
                legends = []
                for ref in legend_pages(index_rows):
                    try:
                        pg = open_page(ref)
                    except Exception:
                        continue
                    try:
                        p_ = learn_paint(pg)
                    finally:
                        try:
                            pg.close()
                        except Exception:
                            pass
                    if p_.get("concrete"):
                        legends.append({"paint": p_})
            one = {json.dumps([lv_, r["polygon_a"]]): r for r in rs for lv_ in [r["element"]]}
            for lent in (shared_paint(list(arch_cache.values())), shared_paint(legends), "members"):
                if lent is None or ck[1] is None:
                    continue
                pg = open_page(every[0]["a_sheet"])
                try:
                    if lent == "members":
                        lent = paint_by_members(pg, list(one.values()), ck[1])
                        if lent is None:
                            arch = dict(arch, refused=NO_PAINT)
                            continue
                    got = read_arch(pg, ck[1], paint=lent)
                finally:
                    try:
                        pg.close()
                    except Exception:
                        pass
                n, of = paint_covers(got, rs)
                if n >= LENT_MIN and n >= LENT_SHARE * of:
                    if not lent.get("by_members"):
                        got["paint"]["evidence"] += f", and covers {n} of the {of} structural walls and columns on {sheet}"
                    arch = arch_cache[ck] = got
                    out.setdefault("paint_lent", []).append({"sheet": sheet, "levels": sorted({r["level"] for r in every}), "why": got["paint"]["evidence"]})
                    break
        if arch.get("refused"):
            why = arch["refused"]
            walls_ = [r for r in rs if r["element"] == "shear_wall"]
            if again and walls_:
                pg = open_page(every[0]["a_sheet"])
                try:
                    arch = read_doors_only(pg, ck[1] or arch.get("ppi"))
                finally:
                    try:
                        pg.close()
                    except Exception:
                        pass
                if arch["doors"]:
                    why += "; only the doors the app could read there were compared with the concrete walls, not the walls and columns"
                    lim = limits(regs.get(walls_[0]["level"]), arch["ppi"])
                    uniq_: Dict[str, dict] = {}
                    for r in walls_:
                        uniq_.setdefault(repr(r["polygon_a"]), {"row": r, "levels": []})["levels"].append(r["level"])
                    for core in _clusters_of_walls([dict(u["row"], levels=u["levels"]) for u in uniq_.values()], 6.0 * arch["ppi"]):
                        c = doors_in_walls(core, arch, arch["ppi"])
                        if c["differences"] == ["same"]:
                            continue                      # no door in it proves nothing about the wall
                        c["hits"] = [h for h in hits_of(c, arch, arch["ppi"]) if h["what"] in ("exit door", "door") and h["clear_opening_overlap_in"] >= 0.9 * h["width_in"]]
                        findings.append({"kind": "core", "members": core, "cmp": c, "sheet": sheet, "ppi": arch["ppi"], "lim": lim, "arch": arch,
                                         "floors": sorted({lv for w in core for lv in w["levels"]}, key=_lv_key),
                                         "centre": tuple(np.mean([_centre(w["polygon_a"]) for w in core], axis=0))})
            if again and rs and (ck[1] or arch.get("ppi")):          # a floor of round columns only has nothing here to look for
                pg = open_page(every[0]["a_sheet"])
                ppi = ck[1] or arch["ppi"]
                lim = limits(regs.get(rs[0]["level"]), ppi)
                try:
                    bare_ = _no_outline_there(pg.drawings, rs, ppi)
                    # a DIFFERENCE between the plans, whatever his fills mean: past all the drawings can be off, he draws no column or wall of that shape. His
                    # roof is seen from above, and shows no wall that ends under it
                    moved_ = _drawn_near(pg.drawings, bare_, rs, ppi)
                    gone_ = [r for r in _no_outline_there(pg.drawings, bare_, ppi, max(OUTLINE_NEAR_IN, lim["shift_in"] + lim["size_in"]), True) if r["level"] != "ROOF"]
                finally:
                    try:
                        pg.close()
                    except Exception:
                        pass
                listed_ = [r for r in gone_ if any(r is m for m in moved_)]     # he draws one like it: in the list, but not as missing
                bare_, gone_ = ([r for r in q if not any(r is m for m in moved_)] for q in (bare_, gone_))
                for r in rs:
                    none_ = NO_OUTLINE if any(r is b for b in bare_) else DRAWN_NEAR if any(r is m for m in moved_) else None
                    ledger[ML.key(r)] = ML.entry(r, ML.UNTOLD, reason=none_ or why, do=ML.ASK if none_ else "Compare the two plans by eye at each of them before the forms are set.")
                for r in gone_:
                    ledger[ML.key(r)] = ML.entry(r, ML.NONE, reason=ML.NOT_SHOWN, do=ML.ASK)
                if gone_ or listed_:
                    out.setdefault("not_shown", []).append({"rows": gone_ + listed_, "moved": listed_, "of": rs, "sheet": sheet, "ppi": ppi, "lim": lim, "a_sheet": every[0]["a_sheet"]})
                bare_ = [r for r in bare_ if not any(r is g for g in gone_)]
                if gone_:
                    why += "; what the architect's plan does not show at all is in the list"
                for those, what_ in ((bare_, "draws no outline of a column or wall where"), (moved_, "draws a shape of that kind only in another place, turned or of another size where")):
                    one_ = {(r["element"], json.dumps(r["polygon_a"])) for r in those}
                    if one_:
                        said_ = ML.how_many([{"element": "column" if e == "column" else "wall"} for e, _p in one_])
                        why += f"; the architect's plan {what_} {said_} of the structural plan stand{'s' if len(one_) == 1 else ''}"
            out["not_checked"].append({"sheet": sheet, "levels": sorted({r["level"] for r in every}), "why": why})
            continue
        ppi = arch["ppi"]
        uniq: Dict[str, dict] = {}
        round_uniq: Dict[str, dict] = {}
        for r in rounds:
            round_uniq.setdefault(repr(r["polygon_a"]), {"row": r, "levels": []})["levels"].append(r["level"])
        for r in rs:
            u_ = uniq.setdefault(repr(r["polygon_a"]) + r["element"], {"row": r, "levels": [], "rows": []})
            u_["levels"].append(r["level"])
            u_["rows"].append(r)
        members = [dict(u["row"], levels=u["levels"], _rows=u["rows"]) for u in uniq.values()]
        first = members or [dict(u["row"], levels=u["levels"]) for u in round_uniq.values()]
        lim = limits(regs.get(first[0]["levels"][0]), ppi)
        out["limits"][sheet] = lim
        if arch.get("stall_cells"):
            squares = [parking_outline(u["row"]["polygon_a"], u["row"].get("attrs")) for u in round_uniq.values()]
            sp = parking_spaces(arch, [m["polygon_a"] for m in members if m["element"] == "column"] + squares, ppi)
            out.setdefault("parking", []).append({"sheet": sheet, "a_sheet": every[0]["a_sheet"], "floors": sorted({r["level"] for r in every}, key=_lv_key),
                                                  "round_columns": len(squares),
                                                  "spaces": sp, "cells": [{"number": c["number"], "polygon": c["polygon"]} for c in arch["stall_cells"]],
                                                  "arch_polygons": [b["polygon"] for b in arch["bodies"] if b["long_in"] <= COLUMN_MAX_LONG_IN],
                                                  "struct_polygons": [m["polygon_a"] for m in members if m["element"] == "column"] + squares})
        columns = [m for m in members if m["element"] == "column"]
        walls = [m for m in members if m["element"] == "shear_wall"]
        theirs = own_bodies(columns, walls, arch["bodies"], ppi)
        beside = [[o["polygon_a"] for o in members if o is not m and _bbox_hit(_pad(m["polygon_a"], SEARCH_IN * ppi), o["polygon_a"])] for m in columns]
        first_ = [compare_member(m, arch["bodies"], lim, ppi, theirs[n_], beside[n_]) for n_, m in enumerate(columns)]
        fine = proven_limits(lim, first_)
        if fine is not lim:
            lim = out["limits"][sheet] = fine
            first_ = [compare_member(m, arch["bodies"], lim, ppi, theirs[n_], beside[n_]) for n_, m in enumerate(columns)]
        first_ = [_not_bare(c, m, arch.get("dots"), ppi, lim) for m, c in zip(columns, first_)]
        around = lambda w: [o["polygon_a"] for o in members if o is not w and _bbox_hit(_pad(w["polygon_a"], (WALL_REACH_IN + 2.0) * ppi), o["polygon_a"])]        # noqa: E731
        done = [(w, _not_bare(compare_wall(w, arch["bodies"], lim, ppi, around(w)), w, arch.get("dots"), ppi, lim)) for w in walls]
        for w, c in done:
            for r in w["_rows"]:
                ledger[ML.key(r)] = ML.of_member(r, c)
            findings.append({"kind": "wall", "member": w, "cmp": c, "sheet": sheet, "ppi": ppi, "lim": lim, "arch": arch, "floors": list(w["levels"]),
                             "centre": _centre(w["polygon_a"])})
        sure = [w["polygon_a"] for w, c in done if c["differences"] == ["same"]]
        for n_, m in enumerate(columns):
            c = first_[n_]
            if "shifted" in c["differences"]:
                c["from_wall"] = _from_wall(m["polygon_a"], c["_away"], sure, ppi)
            for r in m["_rows"]:
                ledger[ML.key(r)] = ML.of_member(r, c)
            c["hits"] = hits_of(c, arch, ppi) if not {"same", "inside"} & set(c["differences"]) else []
            findings.append({"kind": "column", "member": m, "cmp": c, "sheet": sheet, "ppi": ppi, "lim": lim, "arch": arch,
                             "floors": list(m["levels"]), "centre": _centre(m["polygon_a"])})
        by_levels: Dict[tuple, List[dict]] = defaultdict(list)
        for w in walls:
            by_levels[tuple(sorted(w["levels"]))].append(w)
        for lv, ws in by_levels.items():
            for core in _clusters_of_walls(ws, 6.0 * ppi):
                c = compare_core(core, arch["bodies"], lim, ppi, arch.get("door_labels", []), arch.get("dots"))
                c["hits"] = hits_of(c, arch, ppi) if "same" not in c["differences"] else []
                cen = tuple(np.mean([_centre(w["polygon_a"]) for w in core], axis=0))
                findings.append({"kind": "core", "members": core, "cmp": c, "sheet": sheet, "ppi": ppi, "lim": lim, "arch": arch,
                                 "floors": list(lv), "centre": cen})
                for w in core:                                       # a stretch of it he does not draw is told of the core: the wall it lies in is not drawn alike
                    for x in c.get("stretches") or []:
                        for r in w["_rows"] if _in_poly(w["polygon_a"], tuple(x["centre"])) else ():
                            e = ledger.get(ML.key(r))
                            if e is not None and e["state"] == ML.SAME:
                                ledger[ML.key(r)] = ML.entry(r, ML.SIZE, reason=f"the architect draws none of it over about {_ft_in(x['long_in'])}", do=ML.ASK)
        his = _his_alone(arch, every, [(m, c) for m, c in [*zip(columns, first_), *done]], everywhere.get(str(pid), []), lim, ppi, _unread_there(result.get("summary"), pid, every))
        for h in his:
            h.update(sheet=sheet, a_sheet=every[0]["a_sheet"], s_sheet=every[0].get("s_sheet") or {}, lim=lim, arch=arch, ppi=ppi)
            if h["why"]:
                continue
            only += [ML.of_body(p, h["a_sheet"], h["s_sheet"], lv, element="column" if h["what"] == "column" else "wall") for lv in h["floors"]
                     for p in h["pieces"] if p["kind"] not in ("runs on", "thicker")]
            for p in h["pieces"]:                                    # the wall he draws longer or thicker is not drawn alike
                for r in (p.get("member") or {}).get("_rows") or ():
                    e = ledger.get(ML.key(r))
                    if e is not None and e["state"] == ML.SAME and r["level"] in h["floors"]:
                        ledger[ML.key(r)] = ML.entry(r, ML.SIZE, reason=f"the architect draws it {'longer' if p['kind'] == 'runs on' else 'thicker'} by about {_ft_in(p['over_in'] if p['kind'] == 'runs on' else p['by_in'])}", do=ML.ASK)
        alone += [h for h in his if not h["why"]]
        for why in dict.fromkeys(h["why"] for h in his if h["why"]):
            hs = [h for h in his if h["why"] == why]
            out["not_on_framing"].append({"sheet": sheet, "why": why, "floors": sorted({lv for h in hs for lv in h["floors"]}, key=_lv_key), "count": len({repr(h["pieces"][0]["polygon"]) for h in hs}),
                                          "thickness_in": [round(min(p["thick_in"] for h in hs for p in h["pieces"])), round(max(p["thick_in"] for h in hs for p in h["pieces"]))]})
    sections: List[dict] = []
    seen_pages = set()
    for sp in ([sections_page] if sections_page is not None else []) + list(sections_pages or []):
        pkey = (str(sp.get("page_id")), str(sp.get("file_id") or sp.get("file_name")), str(sp.get("page_number")))
        if pkey in seen_pages:                 # a page once (an index row may carry no page id: the file and page tell it apart)
            continue
        seen_pages.add(pkey)
        pg = open_page(sp)
        try:
            sheet_ = re.sub(r"\.00$", "", str(sp.get("sheet_number") or "")) or None
            sections += [dict(x, sheet=sheet_) for x in read_wall_sections(pg)]
        finally:
            try:
                pg.close()
            except Exception:
                pass
    found = list(notes) if notes is not None else find_opening_notes(notes_pages, open_page, index_rows)
    out["engineer_notes"] = found
    out["wall_sections"] = [{"marks": x["marks"], "limbs": x["limbs"]} for x in sections]
    return _items(out, findings, sections, found, alone)


def _cluster(findings: List[dict]) -> List[List[dict]]:
    groups: List[List[dict]] = []
    for f in findings:
        for g in groups:
            g0 = g[0]
            if g0["kind"] == f["kind"] and math.hypot(g0["centre"][0] - f["centre"][0], g0["centre"][1] - f["centre"][1]) <= (
                    CLUSTER_PT if f["kind"] == "column" else 2 * CLUSTER_PT):
                g.append(f)
                break
        else:
            groups.append([f])
    return groups


def _small_apart(g: List[dict]) -> List[List[dict]]:
    """The floors of one column where the plans differ by a little in its size only, apart from the floors where it is more than that: a small
    note never widens the floors of a place that matters."""
    def small(f):
        c = f["cmp"]
        s_, a_ = c.get("struct_in"), c.get("arch_in")
        return (f["kind"] == "column" and bool({"larger", "smaller", "different_size"} & set(c["differences"])) and not MOVED & set(c["differences"])
                and bool(s_ and a_) and max(abs(s_[0] - a_[0]), abs(s_[1] - a_[1])) < MINOR_IN and not c.get("hits"))
    few = [small(f) for f in g]
    rest = [f for f, s in zip(g, few) if not s]
    return [rest, [f for f, s in zip(g, few) if s]] if any(few) and any(not {"same", "inside"} & set(f["cmp"]["differences"]) for f in rest) else [g]


def _say_each(item: dict, bad: Sequence[dict], weight: Callable[[dict], Any], first: Callable[[dict], str]) -> None:
    """The sentence of a column or a wall over its floors. What is not the same on all of them is said floor by floor: a sentence of one floor
    never stands for another."""
    kinds: List[List[dict]] = []
    for f in sorted(bad, key=weight, reverse=True):
        c = f["cmp"]
        for g in kinds:
            o = g[0]["cmp"]
            if o["differences"] == c["differences"] and o.get("arch_in") == c.get("arch_in") and o.get("struct_in") == c.get("struct_in") and all(
                    abs(float(o.get(k) or 0) - float(c.get(k) or 0)) <= 1.0 for k in ("shift_in", "out_in", "bare_in")):
                g.append(f)
                break
        else:
            kinds.append([f])
    item["sentence"] = first(item)
    if len(kinds) < 2:
        return
    said = []
    for g in kinds:
        c = g[0]["cmp"]
        floors = sorted({lv for f in g for lv in f["floors"]}, key=_lv_key)
        one = dict(item, floors=floors, hits=c.get("hits") or [], **{k: c.get(k) for k in ("struct_in", "arch_in", "shift_in", "way", "from_wall", "turn_deg", "out_in", "one_face", "bare_in", "over_in")},
                   differences=[d for d in c["differences"] if d != "inside"])
        body = first(one).split(": ", 1)[-1].replace(" " + ASK, "")
        said.append((floors, f"{_floors_text(floors)[:1].upper() + _floors_text(floors)[1:]}: {body}"))
    said.sort(key=lambda q: _lv_key(q[0][0]))
    item["said"] = " ".join(t for _f, t in said)
    item["sentence"] = f"{_where(_floors_text(item['floors']).capitalize(), item['place'])}: {item['said']} {ASK}"


def _lv_key(v):
    return (0, int(v.split("_")[1])) if v.startswith("FLOOR_") else (1, 0)


def _box_of(polys, pad: float = 40.0, cap: float = 900.0) -> List[float]:
    pts = np.vstack([np.array(p, dtype=float).reshape(-1, 2) for p in polys])
    lo, hi = pts.min(0) - pad, pts.max(0) + pad
    return [round(float(lo[0]), 1), round(float(lo[1]), 1), round(float(hi[0]), 1), round(float(hi[1]), 1)]


def _picture(sheet_ref: dict, floors: Sequence[str], structural_a, architect_a, hits_a) -> Dict[str, Any]:
    """What a picture needs to draw this item on the A sheet: the page, the box (A-sheet points) and the
    polygons (structural outline in red, the architect's concrete, what it reaches). No image is made here."""
    sp = [structural_a] if structural_a and not isinstance(structural_a[0][0], (list, tuple)) else list(structural_a or [])
    allp = sp + [p for p in (architect_a or [])][:12]
    return {"a_sheet": {k: sheet_ref.get(k) for k in ("page_id", "file_id", "page_number", "sheet_number")},
            "floors": list(floors), "box": _box_of(sp or allp), "polygons": {"structural_a": sp, "architect_a": list(architect_a or []),
                                                                             "hits_a": list(hits_a or [])}}


MINOR_IN = 4.0


def _band(spaces: List[dict]) -> str:
    big = [q for q in spaces if q["loss_in"] >= 6.0]
    small = [q for q in spaces if q["loss_in"] < 6.0]
    def nums(v):
        n = sorted({q["number"] for q in v if q["number"]}, key=lambda x: int(x))
        return (", ".join(n[:-1]) + f" and {n[-1]}") if len(n) > 1 else (n[0] if n else "")
    parts = []
    if big and nums(big):
        parts.append(f"space{'s' if len({q['number'] for q in big if q['number']}) > 1 else ''} {nums(big)} lose{'' if len({q['number'] for q in big if q['number']}) > 1 else 's'} "
                     f"about {_inches(sum(q['loss_in'] for q in big) / len(big))} inches of width between columns")
    if small and nums(small):
        lo, hi = min(q["loss_in"] for q in small), max(q["loss_in"] for q in small)
        rng = _inches(lo) if round(lo) == round(hi) else f"{_inches(lo)} to {_inches(hi)}"
        parts.append(f"space{'s' if len({q['number'] for q in small if q['number']}) > 1 else ''} {nums(small)} lose{'' if len({q['number'] for q in small if q['number']}) > 1 else 's'} "
                     f"{'about ' if round(lo) == round(hi) else ''}{rng} inches")
    return ", and ".join(parts)


def _parking_item(pk: dict, cols: List[dict]) -> dict:
    sp = pk["spaces"]
    unread = [q for q in sp if not q["number"]]
    line = [q for q in sp if q["where"] == "line"]
    inside = [q for q in sp if q["where"] == "inside"]
    first = f"{_floors_text(pk['floors']).capitalize()} parking: " + (_band(line) or "")
    ins = sorted({q["number"] for q in inside if q["number"]}, key=lambda x: int(x))
    if ins:
        lo, hi = min(q["loss_in"] for q in inside), max(q["loss_in"] for q in inside)
        ph = (f"the column standing inside space{'s' if len(ins) > 1 else ''} {' and '.join(ins) if len(ins) < 3 else ', '.join(ins[:-1]) + ' and ' + ins[-1]} "
              f"is about {_inches(lo) if round(lo) == round(hi) else _inches(lo) + ' to ' + _inches(hi)} inches wider")
        first += (", and " if line else "") + ph
    on_line = [c for c in cols if not any(h["what"] == "parking stall" for h in c["hits"])]
    if on_line:
        pl = sorted({c["place"].replace("on the parking line ", "") for c in on_line})
        first += (", and " if (line or ins) else "") + ("a bigger column stands " if len(on_line) == 1 else "bigger columns stand ") + \
            " and ".join("on the parking line " + x if not x.startswith("between") else "on the parking line " + x for x in pl) + \
            " (the width left there is not measured: that space is not a standard one)"
    first += ", because the structural columns are bigger."
    if unread:
        first += f" {len(unread)} more space{'s' if len(unread) > 1 else ''} lose{'' if len(unread) > 1 else 's'} width but the number printed there could not be read."
    first += f" {ASK}"
    first = first.replace("  ", " ")
    rows = sorted(sp, key=lambda q: (q["polygon"][0][1], q["polygon"][0][0]))
    detail = [f"space {q['number'] or '(number not read)'}: architect {'clear width between columns' if q['where'] == 'line' else 'width left beside the column'} "
              f"{q['arch_clear_in']:g} in, structural {q['struct_clear_in']:g} in, {q['loss_in']:g} in less "
              f"({'columns on the lines of the space' if q['where'] == 'line' else 'a column inside the space'}; the space is {q['width_in']:g} in between its lines)"
              for q in rows]
    for c in cols:
        detail.append(f"column {_where(_floors_text(c['floors']).capitalize(), c['place'])}: structural {_fmt(c['struct_in'])}, architect "
                      f"{_fmt(c['arch_in']) if c['arch_in'] else 'drawn only in part'}")
    if pk.get("round_columns"):
        detail.append(ROUND_IN_PARKING)
    allp = [list(map(list, q["polygon"])) for q in sp]
    polys = pk["struct_polygons"]
    box = _box_of(allp, pad=30.0) if allp else _box_of(polys[:1])
    pic = {"a_sheet": {k: pk["a_sheet"].get(k) for k in ("page_id", "file_id", "page_number", "sheet_number")}, "floors": pk["floors"], "box": box,
           "polygons": {"structural_a": polys, "architect_a": pk["arch_polygons"], "hits_a": allp}}
    return {"kind": KIND, "element": "parking", "floors": pk["floors"], "differences": ["larger"], "sheets": {"architectural": pk["sheet"]},
            "place": "parking", "spaces": rows, "rank": 4, "note": NOTE, "sentence": first, "detail": detail, "picture": pic, "pictures": [pic],
            "polygons": pic["polygons"], "limits": {}, "hits": []}


def _hull(pts: Sequence[Sequence[float]], pad: float) -> List[Tuple[float, float]]:
    from shapely.geometry import MultiPoint
    return [tuple(q) for q in MultiPoint([tuple(p[:2]) for p in pts]).convex_hull.buffer(pad).exterior.coords]


#: a column only the architect draws, outside the structural columns: at most this far from them, in line with at least this many, and of their size to within this
OUT_FT, IN_LINE_MIN, IN_LINE_IN, LIKE_THEM_IN = 40.0, 2, 12.0, 6.0


def _in_line(b: dict, columns: Sequence[dict], hull: Sequence[Tuple[float, float]], ppi: float) -> bool:
    """Whether a body outside the structural plan's columns and walls is one more column of the building: a corner column, or a row at its end, that the
    structural plan leaves out stands by that very fact outside what it draws. It is in line with columns the plan does draw, of their size, a bay away."""
    from shapely.geometry import Point, Polygon
    mb, uniq = b["rect"], {repr(c["polygon_a"]): c for c in columns}
    if Polygon(hull).distance(Point(*mb["centre"])) / ppi > OUT_FT * 12.0:
        return False
    a = math.radians(mb["angle"])
    axes = np.array([[math.cos(a), math.sin(a)], [-math.sin(a), math.cos(a)]])
    rects = [min_rect(c["polygon_a"]) for c in uniq.values()]
    if not any(abs(r["short"] - mb["short"]) <= LIKE_THEM_IN * ppi and abs(r["long"] - mb["long"]) <= LIKE_THEM_IN * ppi for r in rects):
        return False
    D = np.abs((np.array([r["centre"] for r in rects]) - np.array(mb["centre"])) @ axes.T) / ppi
    return bool((D <= IN_LINE_IN).sum(0).max() >= IN_LINE_MIN)


#: what the reader of the structural plans could not take for a column or a wall (its own words): there nothing says that plan draws none
_NOT_READ = ("concrete outline", "closed outline", "open outline", "shear_wall drawn as")
UNREAD_THERE = "the structural plan draws something there that the app could not read as a column or a wall"
ON_THE_FLOOR_BELOW = "the structural plan draws a column or a wall there only as standing on the floor below"
OUTSIDE = "no structural column or wall stands round that place on the structural plan"
FEW_THERE = "the structural plan draws too few columns there to tell what belongs to the structure"
MAY_BE_BLOCK = "the architect's legend uses one fill for concrete and for block walls"
TOO_WIDE = "no column or wall is as wide as that"
NO_SUCH_SHAPE = "a column or a wall that stands by itself has another size or shape"
PAINT_NOT_PROVEN = "no legend proves that this fill is concrete where no structural column or wall stands"


def _unread_there(summary: Optional[dict], pid: str, rows: Sequence[dict]) -> Dict[str, List[list]]:
    """{floor: outlines on the architect's sheet of what the structural sheet draws there and the app could not read as concrete}. The structural sheet is
    laid on the architect's by the members themselves, whose outlines are kept in both."""
    out: Dict[str, List[list]] = defaultdict(list)
    for pair in (summary or {}).get("pairs") or []:
        if str((pair.get("a_sheet") or {}).get("page_id")) != str(pid):
            continue
        s_pid = str((pair.get("s_sheet") or {}).get("page_id"))
        mine = [r for r in rows if str((r.get("s_sheet") or {}).get("page_id")) == s_pid and r.get("polygon_s") and len(r["polygon_s"]) == len(r["polygon_a"])]
        polys = [q for u in pair.get("unread_areas") or [] for q in (u.get("polys") or [u.get("poly") or _box_ring(u.get("box"))])]
        polys += [k.get("shape") or _box_ring(k.get("box")) for k in pair.get("skipped") or [] if str(k.get("what") or "").startswith(_NOT_READ)]
        polys = [q for q in polys if q and len(q) >= 3]
        if not mine or not polys:
            continue
        S, A = (np.array([q[:2] for r in mine for q in r[k]], dtype=float) for k in ("polygon_s", "polygon_a"))
        M = np.linalg.lstsq(np.c_[S, np.ones(len(S))], A, rcond=None)[0]
        ppi = member_ppi(mine)
        laid = [(np.c_[np.array([p[:2] for p in q], dtype=float), np.ones(len(q))] @ M).tolist() for q in polys]
        laid = [q for q in laid if ppi is None or LO.like_a_wall(q, ppi)]                # the edge of the floor, a shaft or a room is no wall it may have been
        for lv in pair.get("levels") or [pair.get("level")]:
            out[str(lv)] += laid
    return out


def _box_ring(b) -> list:
    return [[b[0], b[1]], [b[2], b[1]], [b[2], b[3]], [b[0], b[3]]] if b and len(b) == 4 else []


def _his_alone(arch: dict, rows: Sequence[dict], compared: Sequence[Tuple[dict, dict]], here: Sequence[dict], lim: dict, ppi: float,
               unread: Dict[str, List[list]]) -> List[dict]:
    """The architect's concrete the structural plan does not account for (lib.plan_concrete_left_over), floor by floor: [{"what": "column" | "wall",
    "pieces", "floors", "centre", "why"}]. `why` None: a difference between the two plans, told. Else it is named as not compared, for that reason.
    `here`: every member of the framing on this sheet, whatever it is made of."""
    placed = [r for r in here if r.get("placement") == "placed"]
    cols = [r for r in placed if r["element"] in ML.COLUMNS]
    hull = _hull([q for r in here for q in r["polygon_a"]], 12.0 * ppi) if len({repr(r["polygon_a"]) for r in cols}) >= PAINT_MIN - 2 else None
    around = _hull([q for r in here for q in r["polygon_a"]], 12.0 * ppi) if here else []
    # a filled heading or a box of notes beside the plan is no concrete
    bodies = [b for b in arch["bodies"] if not (b.get("word") and here and not _in_poly(around, tuple(b["rect"]["centre"])))]
    tol = max(lim["shift_in"], lim["size_in"])
    of = {(m["element"], repr(m["polygon_a"])): m for m, _c in compared}
    by: Dict[Tuple[tuple, int], List[str]] = defaultdict(list)
    for lv in sorted({r["level"] for r in rows}, key=_lv_key):
        by[(tuple(sorted({(r["element"], repr(r["polygon_a"]), (r.get("attrs") or {}).get("drawn_as") in (None, "at_level")) for r in placed if r["level"] == lv})), len(unread.get(lv) or ()))].append(lv)
    out: List[dict] = []
    for _k, floors in by.items():
        lv = floors[0]
        one = {(r["element"], repr(r["polygon_a"]), (r.get("attrs") or {}).get("drawn_as") in (None, "at_level")): r for r in placed if r["level"] == lv}
        mine = [of.get(k[:2]) or r for k, r in one.items() if k[2]]
        below = [r["polygon_a"] for k, r in one.items() if not k[2]]
        claims = [p for m, c in compared if lv in m["levels"] for p in c.get("_his") or ()]
        claims += [_expanded(min_rect(r["polygon_a"]), ROUND_ROOM_IN * ppi) for r in mine if (r.get("attrs") or {}).get("shape") == "round"]      # named as not compared by itself
        dim = list(unread.get(lv) or [])
        got = LO.left_over(bodies, mine, ppi, tol, claims, dim + below)
        told: List[dict] = []
        for p in got:
            why = _why_not_told(p, arch, bodies, hull, cols, ppi) if not p["unread"] else (ON_THE_FLOOR_BELOW if _covered_by(p["polygon"], [_pad(q, 1.0) for q in below]) >= 0.5 else UNREAD_THERE)
            if why:
                out.append({"what": p["kind"], "pieces": [p], "floors": floors, "centre": tuple(p["centre"]), "why": why})
            else:
                told.append(p)
        for ps in [[p] for p in told if p["kind"] == "column"] + LO.places([p for p in told if p["kind"] != "column"], ppi):
            c = np.average([p["centre"] for p in ps], axis=0, weights=[p["shape"].area for p in ps])
            out.append({"what": "column" if ps[0]["kind"] == "column" else "wall", "pieces": ps, "floors": floors, "centre": (float(c[0]), float(c[1])), "why": None})
    return out


#: a round column is not compared: what the architect draws within this of it (inches) is that column
ROUND_ROOM_IN = 8.0
#: a wall by itself: at most this thick (inches), at least this long, and so many times as long as it is thick,
#: and no thinner than the last (a lighter wall is no concrete)
WALL_ALONE_IN, WALL_ALONE_LONG_IN, WALL_ALONE_SLIM, THIN_WALL_IN = 24.0, 36.0, 3.0, 5.4


def _why_not_told(p: dict, arch: dict, bodies: Sequence[dict], hull, cols: Sequence[dict], ppi: float) -> Optional[str]:
    """Why a piece of concrete only the architect draws is no difference to tell, None when it is one. One that is cast against concrete both plans draw
    always is; one that stands by itself is when it has the shape of a column or a wall and stands among the structural columns."""
    if p["kind"] == "mass":
        return TOO_WIDE
    if arch["paint"].get("block") and not any(m["element"] in ML.WALLS for m in p["touches"]) and (p["kind"] != "column" or p.get("in_wall")):
        return MAY_BE_BLOCK
    if p["touches"]:
        return None
    if hull is None:
        return FEW_THERE
    inside = _in_poly(hull, tuple(p["centre"]))
    if not inside and not (p["kind"] == "column" and _in_line({"rect": min_rect(p["polygon"])}, cols, hull, ppi)):
        return OUTSIDE
    if any(b.get("word") and _covered_by(p["polygon"], [b["polygon"]]) >= 0.5 for b in bodies):
        return NO_SUCH_SHAPE
    if p["kind"] == "column":
        return None
    t = p["thick_in"]
    if not THIN_WALL_IN <= t <= WALL_ALONE_IN or p["run_in"] < max(WALL_ALONE_LONG_IN, WALL_ALONE_SLIM * t) or not p["shape"].buffer(-0.65 * t * ppi).is_empty:
        return NO_SUCH_SHAPE
    return PAINT_NOT_PROVEN if arch["paint"].get("by_members") else None


def _alone_words(ps: Sequence[dict], s_no: str, block: bool = False) -> str:
    """What only the architect draws at one place, in plain words, one sentence for each kind of it."""
    on = f"the structural plan{' ' + s_no if s_no else ''}"
    said = []
    for kind in ("runs on", "closes", "thicker", "column", "wall"):
        got = [p for p in ps if p["kind"] == kind]
        if not got:
            continue
        far = _and(list(dict.fromkeys(_ft_in(p.get("over_in") or 0) for p in got)))
        if kind == "runs on":
            said.append(f"The architect draws this concrete wall about {far} longer than {on}.")
        elif kind == "closes":
            said.append(f"The architect draws solid concrete across {'an opening' if len(got) == 1 else 'openings'} about {far} wide that {on} leaves here.")
        elif kind == "thicker":
            said.append("The architect draws this concrete wall about " + _and([f"{_n_in(p['by_in'])} thicker over about {_ft_in(p['over_in'])}" for p in got]) + f" than {on}.")
        elif kind == "column":
            said.append(f"The architect draws a {_fmt([round(got[0]['short_in']), round(got[0]['long_in'])])} in column here. The app read no column or wall there on {on}.")
        else:
            t = sorted({round(p["thick_in"]) for p in got})
            run = _ft_in(sum(p["run_in"] for p in got))
            thick = f"{t[0]}" if len(t) == 1 else f"{t[0]} to {t[-1]}"
            said.append((f"The architect draws a concrete wall here, about {thick} in thick and {run} long" if len(got) == 1 else
                         f"The architect draws {len(got)} pieces of concrete wall here, about {thick} in thick and {run} long in all")
                        + f". The app read no concrete there on {on}." + (" His legend uses the same fill for block walls, so ask which it is." if block else ""))
    return " ".join(said)


def _and(xs: Sequence[str]) -> str:
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


def _architect_only(alone: Sequence[dict]) -> List[dict]:
    """One item for each place where only the architect draws concrete, over its floors."""
    items = []
    for what in ("column", "wall"):
        for g in _same_places([h for h in alone if h["what"] == what]):
            top = max(g, key=lambda h: sum(p["shape"].area for p in h["pieces"]) / h["ppi"] ** 2)
            floors = sorted({lv for h in g for lv in h["floors"]}, key=_lv_key)
            polys = [p["polygon"] for p in top["pieces"]]
            block = bool(top["arch"]["paint"].get("block"))
            sheets = list(dict.fromkeys(h["sheet"] for h in sorted(g, key=lambda h: _lv_key(h["floors"][0]))))
            s_no = {re.sub(r"\.00$", "", str((h["s_sheet"] or {}).get("sheet_number") or "")) for h in g}
            said = _alone_words(top["pieces"], s_no.pop() if len(s_no) == 1 else "", block)
            kinds: Dict[str, List[str]] = defaultdict(list)
            for h in sorted(g, key=lambda h: _lv_key(h["floors"][0])):
                kinds[_alone_words(h["pieces"], "", block)] += h["floors"]
            by_floor = None
            if len(kinds) > 1 and not _nearly_alike(g):
                by_floor = " ".join(f"{_floors_text(sorted(fl, key=_lv_key))[:1].upper() + _floors_text(sorted(fl, key=_lv_key))[1:]}: {w}" for w, fl in kinds.items())
            touch = [m for p in top["pieces"] for m in p["touches"]]
            over_in = sum(p.get("over_in") or p["run_in"] for p in top["pieces"])
            item = {"kind": KIND, "element": "architect_" + what, "floors": floors, "differences": ["architect_only"], "struct_in": None,
                    "arch_in": [round(top["pieces"][0]["short_in"]), round(top["pieces"][0]["long_in"])] if what == "column" else None, "shift_in": None, "over_in": round(over_in),
                    "kinds": sorted({p["kind"] for p in top["pieces"]}), "sheets": {"architectural": top["sheet"], "structural": (top["s_sheet"] or {}).get("sheet_number")}, "sheets_all": sheets,
                    "place": place_of(top["arch"], top["centre"], []), "hits": [], "rank": 5, "per_floor": [], "limits": top["lim"], "note": NOTE, "said": by_floor or said,
                    "polygons": {"structural_a": [m["polygon_a"] for m in touch], "architect_a": polys, "hits_a": []}, "wall_marks": _marks_of(touch),
                    "pictures": [_picture(top["a_sheet"], floors, [m["polygon_a"] for m in touch], polys, [])], "_a_sheet": top["a_sheet"], "sentence": f"{by_floor or said} {ASK}",
                    "detail": [f"{_floors_text(h['floors'])}: " + ", ".join(f"{_fmt([round(p['short_in']), round(p['long_in'])])} in" if p["kind"] == "column" else
                                                                            f"{_n_in(p['thick_in'])} thick and {_ft_in(p['run_in'])} long" for p in h["pieces"]) + f" on {h['sheet']}" for h in g]}
            item["pictures"][0]["box"] = _box_of(polys)
            items.append(item)
    return items


def _not_shown(found: Sequence[dict]) -> List[dict]:
    """One item for the columns and walls of a floor that the architect draws no outline of, where his concrete could not be told from his other walls;
    floors on which the same ones are missing are one item."""
    def shapes(h):
        q = sorted({((r["element"] != "column") + 2 * any(r is m for m in h["moved"]), json.dumps(r["polygon_a"])) for r in h["rows"]})
        P = [np.array(json.loads(p), dtype=float) for _w, p in q]
        at = np.array(sorted([(w, *np.round((p.min(0) + p.max(0)) / 2, 1), *np.round(p.max(0) - p.min(0), 1)) for (w, _j), p in zip(q, P)]), dtype=float)
        return at, [p.tolist() for p in P], sum(1 for w, _p in q if not w % 2), sum(1 for w, _p in q if w % 2)

    from scipy.spatial import cKDTree

    def moved_by(g, h):
        """How far the other sheet holds the same building, by all the members of the two floors: None where they do not show it."""
        a, b = (np.array([(np.min(p, 0) + np.max(p, 0)) / 2 for p in {json.dumps(r["polygon_a"]): r["polygon_a"] for r in x["of"]}.values()]) for x in (g, h))
        d = (a[:, None] - b[None]).reshape(-1, 2)
        tree = cKDTree(d)
        votes = tree.query_ball_point(d, 1.5 * g["ppi"], return_length=True)
        best = d[tree.query_ball_point(d[int(votes.argmax())], 1.5 * g["ppi"])].mean(0)
        far = np.hypot(*(d - best).T) > 6.0 * g["ppi"]
        if np.hypot(*best) > 1.5 * g["ppi"] and far.any() and votes[far].max() > 0.7 * votes.max():
            return None                                              # an even grid fits a bay further too
        return best if votes.max() >= max(2, 0.6 * min(len(a), len(b))) else None

    def alike(g, h):
        a, b, ppi = g["_s"][0], h["_s"][0], h["ppi"]
        if a.shape != b.shape or (a[:, 0] != b[:, 0]).any() or np.abs(a[:, 3:] - b[:, 3:]).max() > 2.0 * ppi:
            return False
        by = moved_by(g, h)
        return by is not None and bool(np.abs(a[:, 1:3] - b[:, 1:3] - by).max() <= 3.0 * ppi)
    groups: List[List[dict]] = []
    for h in sorted(found, key=lambda h: _lv_key(h["rows"][0]["level"])):
        h = dict(h, _s=shapes(h))
        g = next((g for g in groups if alike(g[0], h)), None)
        g.append(h) if g else groups.append([h])
    items = []
    for g in groups:
        top, (_places, polys, cols, walls) = g[0], g[0]["_s"]
        floors = sorted({r["level"] for h in g for r in h["rows"]}, key=_lv_key)
        s_no_ = lambda v: re.sub(r"\.00$", "", str(v or ""))      # noqa: E731
        s_no, a_no = (list(dict.fromkeys(s_no_(v) for v in vs)) for vs in
                      ([(r.get("s_sheet") or {}).get("sheet_number") for h in g for r in h["rows"]], [h["sheet"] for h in g]))
        of = {(r["element"], json.dumps(r["polygon_a"])) for r in top["of"]}
        rest = ML.how_many([{"element": "column" if e == "column" else "wall"} for e, p in of if p not in {json.dumps(r["polygon_a"]) for r in top["rows"]}])
        one = cols + walls == 1
        s_, a_ = f"{_and(s_no)} draw{'s' if len(s_no) == 1 else ''}", _and(a_no)
        none, moved = ([r for r in top["rows"] if any(r is m for m in top["moved"]) is w] for w in (False, True))
        first = " ".join(([f"{s_} {_members_said(none)} where {a_} show{'s' if len(a_no) == 1 else ''} no column or wall of that shape."] if none else [])
                         + ([f"{s_} {_members_said(moved)} where {a_} draw{'s' if len(a_no) == 1 else ''} a shape of that kind only a little aside, turned or of another size, and no legend says what it is."] if moved else []))
        detail = [f"{_floors_text(sorted({r['level'] for r in h['rows']}, key=_lv_key))}: " + ", ".join(
            f"{'column' if r['element'] == 'column' else 'wall'}" + (f" {r.get('tag') or (r.get('attrs') or {}).get('wall_mark')}" if r.get("tag") or (r.get("attrs") or {}).get("wall_mark") else "") + f" {_size_said(r, h['ppi'])}"
            for r in {json.dumps(r["polygon_a"]): r for r in h["rows"]}.values()) + f" ({s_no_(h['sheet'])})" for h in g]
        pic = _picture(top["a_sheet"], floors, polys, [], [])
        items.append({"kind": KIND, "element": "not_shown", "floors": floors, "differences": ["not_shown"], "struct_in": None, "arch_in": None, "shift_in": None, "count": [cols, walls],
                      "sheets": {"architectural": top["sheet"], "structural": (top["rows"][0].get("s_sheet") or {}).get("sheet_number")}, "sheets_all": list(dict.fromkeys(h["sheet"] for h in g)),
                      "place": "", "hits": [], "rank": 3, "per_floor": [], "limits": top["lim"], "note": NOTE, "said": first, "one": one, "rest": rest,
                      "polygons": {"structural_a": polys, "architect_a": [], "hits_a": []}, "pictures": [pic], "_a_sheet": top["a_sheet"], "sentence": f"{first} {ASK}", "detail": detail})
    return items


def _members_said(rows: Sequence[dict]) -> str:
    """"2 columns (C5 and C9) and a concrete wall": each once however many floors it stands on, by name where all of a few have one."""
    of = {json.dumps(r["polygon_a"]): r for r in rows}.values()
    parts = []
    for one, many, those, names in (("a column", "columns", [r for r in of if r["element"] == "column"], lambda q: sorted({str(r["tag"]) for r in q if r.get("tag")}, key=lambda t: (len(t), t))),
                                    ("a concrete wall", "concrete walls", [r for r in of if r["element"] != "column"], _marks_of)):
        if those:
            n = names(those)
            parts.append((one if len(those) == 1 else f"{len(those)} {many}") + (f" ({_and(n)})" if len(n) == len(those) <= 6 else ""))
    return _and(parts)


def _size_said(r: dict, ppi: float) -> str:
    P = np.array(r["polygon_a"], dtype=float)
    a, b = sorted(np.round((P.max(0) - P.min(0)) / ppi).astype(int).tolist())
    return f"{a}x{b} in" if r["element"] == "column" else f"{a} in thick and {_ft_in(b)} long"


def _marks_of(walls: Iterable[dict]) -> List[str]:
    """The marks the structural plan prints at these walls (plan_structural_concrete.wall_marks)."""
    return sorted({str(w["attrs"]["wall_mark"]) for w in walls if (w.get("attrs") or {}).get("wall_mark")}, key=lambda t: (len(t), t))


def _nearly_alike(g: Sequence[dict]) -> bool:
    """Whether the floors of one place show the same pieces of the same size, to within an inch or two of reading."""
    def of(h):
        return sorted((p["kind"], p.get("over_in") or p["run_in"], p.get("by_in") or p["thick_in"]) for p in h["pieces"])
    a = [of(h) for h in g]
    return all(len(b) == len(a[0]) and all(x[0] == y[0] and abs(x[1] - y[1]) <= max(2.0, 0.03 * x[1]) and abs(x[2] - y[2]) <= 1.0 for x, y in zip(a[0], b)) for b in a[1:])


def _same_places(alone: Sequence[dict]) -> List[List[dict]]:
    """The same place on several floors: its concrete lies where it lies on the floor before."""
    groups: List[List[dict]] = []
    for h in alone:
        shapes = [p["shape"] for p in h["pieces"]]
        for g in groups:
            if any(a.intersects(b) and a.intersection(b).area >= 0.3 * min(a.area, b.area) for a in shapes for q in g for b in (p["shape"] for p in q["pieces"])):
                g.append(h)
                break
        else:
            groups.append([h])
    return groups


def _items(out: Dict[str, Any], findings: List[dict], sections: Sequence[dict] = (), notes: Sequence[dict] = (), alone: Sequence[dict] = ()) -> Dict[str, Any]:
    items: List[dict] = _architect_only(alone) + _not_shown(out.pop("not_shown", None) or [])
    members: List[dict] = []
    said_core = {repr(w["polygon_a"]) for f in findings if f["kind"] == "core" and "same" not in f["cmp"]["differences"] for w in f["members"]}
    for g in [part for g in _cluster(findings) for part in _small_apart(g)]:
        per_floor = []
        for f in g:
            c = f["cmp"]
            per_floor.append({"floors": sorted(f["floors"], key=_lv_key), "sheet": f["sheet"], "differences": c["differences"],
                              "struct_in": c.get("struct_in"), "arch_in": c.get("arch_in"), "shift_in": c.get("shift_in"), "way": c.get("way"), "out_in": c.get("out_in"), "one_face": c.get("one_face"),
                              "bare_in": c.get("bare_in"), "covered": c.get("covered"), "stretches": c.get("stretches")})
            if f["kind"] == "wall":
                continue                                             # each wall is in the ledger; here the core it belongs to is
            members.append({"element": "column" if f["kind"] == "column" else "shear_wall", "floors": sorted(f["floors"], key=_lv_key),
                            "differences": c["differences"], "struct_in": c.get("struct_in"), "arch_in": c.get("arch_in"),
                            "shift_in": c.get("shift_in"), "covered": c.get("covered"), "centre": f["centre"],
                            "hits": c.get("hits", []), "sheet": f["sheet"],
                            "polygon_a": f["member"]["polygon_a"] if f["kind"] == "column" else None})
        bad = [f for f in g if not {"same", "inside"} & set(f["cmp"]["differences"])]
        if g[0]["kind"] == "wall":                            # what the core it belongs to says already (a door through it, a part left out) is not said twice
            bad = [f for f in bad if not set(f["cmp"]["differences"]) <= {"partly", "not_drawn"} or repr(f["member"]["polygon_a"]) not in said_core]
        if not bad:
            continue

        def weight(f):
            c = f["cmp"]
            return (-_rank(c.get("hits", [])), c.get("shift_in") or c.get("out_in") or (c.get("one_face") or {}).get("in") or 0.0, -(c.get("covered") or 1.0))
        top = max(bad, key=weight)
        c = top["cmp"]
        floors = sorted({lv for f in bad for lv in f["floors"]}, key=_lv_key)
        diffs = list(dict.fromkeys(x for f in bad for x in f["cmp"]["differences"]))
        hits = []
        for f in sorted(bad, key=lambda f: _rank(f["cmp"].get("hits", []))):
            for h in f["cmp"].get("hits", []):
                if not any(h["what"] == o["what"] and h["label"] == o["label"] for o in hits):
                    hits.append(h)
        hits.sort(key=lambda h: _RANK.get(h["what"], 5))
        differ = [f for f in bad if f["cmp"]["differences"] != ["same"]]
        place = _place_on_every_sheet(differ, top)
        sheets = {"architectural": top["sheet"]}
        if top["kind"] == "column":
            m0 = top["member"]
            sheets["structural"] = m0["s_sheet"].get("sheet_number")
            item = {"kind": KIND, "element": "column", "floors": floors, "differences": diffs, "sheets": sheets,
                    "struct_in": c.get("struct_in"), "arch_in": c.get("arch_in"),
                    "shift_in": max((f["cmp"].get("shift_in") or 0.0) for f in bad) or None, "place": place,
                    "hits": hits, "rank": _rank(hits) + 1, "per_floor": per_floor, "limits": top["lim"], "note": NOTE,
                    "polygons": {"structural_a": m0["polygon_a"], "structural_s": m0["polygon_s"], "architect_a": c.get("near_polygons"),
                                 "hits_a": [h["polygon"] for h in hits if h.get("polygon")]}}
            item["pictures"] = [_picture(m0["a_sheet"], floors, m0["polygon_a"], c.get("near_polygons"), item["polygons"]["hits_a"])]
            if any(f["cmp"].get("part_drawn") for f in bad):
                item["part_drawn"] = True
            item.update({k: c[k] for k in ("way", "from_wall", "turn_deg", "out_in", "one_face") if c.get(k)}, mark=m0.get("tag"))
            _say_each(item, bad, weight, _col_first)
            item["detail"] = _col_detail(item)
            item["_a_sheet"] = m0["a_sheet"]
        elif top["kind"] == "wall":
            m0 = top["member"]
            sheets["structural"] = m0["s_sheet"].get("sheet_number")
            item = {"kind": KIND, "element": "wall", "floors": floors, "differences": [d for d in diffs if d != "inside"], "sheets": sheets, "struct_in": c["struct_in"], "arch_in": c.get("arch_in"),
                    "shift_in": max((f["cmp"].get("shift_in") or 0.0) for f in bad) or None, "bare_in": c.get("bare_in"), "over_in": c.get("over_in"), "way": c.get("way"),
                    "place": place, "hits": [], "rank": 6, "per_floor": per_floor, "limits": top["lim"], "note": NOTE,
                    "polygons": {"structural_a": m0["polygon_a"], "structural_s": m0["polygon_s"], "architect_a": c.get("near_polygons"), "hits_a": []}}
            item["pictures"] = [_picture(m0["a_sheet"], floors, m0["polygon_a"], c.get("near_polygons"), [])]
            marks = _marks_of(f["member"] for f in bad)
            item["mark"] = marks[0] if len(marks) == 1 else None
            _say_each(item, bad, weight, _wall_first)
            item["detail"], item["_a_sheet"] = _wall_detail(item), m0["a_sheet"]
        else:
            st = [s_ for f in bad for s_ in f["cmp"].get("stretches", [])]
            core = top["members"]
            by_ = {str((w.get("s_sheet") or {}).get("sheet_number") or "") for f in bad for w in f["members"]} - {""}
            if len(by_) == 1:
                sheets["structural"] = min(by_)
            mk = core_marks(core, sections, top["ppi"]) if sections else None
            doors_found = any(x.get("door_labels") for x in st if x["side"] == "structural_only")
            item = {"kind": KIND, "element": "shear_wall_core", "floors": floors, "differences": diffs, "sheets": sheets,
                    "thickness_in": c.get("thickness_in"), "stretches": st, "place": place, "marks": mk, "notes": list(notes),
                    "note_text": approval_note(notes),
                    "hits": hits, "rank": -1 if (doors_found or any(h["what"] in ("exit door", "door", "opening") for h in hits)) else 3, "per_floor": per_floor, "limits": top["lim"], "note": NOTE,
                    "polygons": {"structural_a": [w["polygon_a"] for w in core], "structural_s": [w["polygon_s"] for w in core],
                                 "architect_a": c.get("near_polygons"), "hits_a": [h["polygon"] for h in hits if h.get("polygon")]}}
            item["wall_marks"] = _marks_of(w for f in bad for w in f["members"])
            item["pictures"] = [_picture(core[0]["a_sheet"], floors, [w["polygon_a"] for w in core], c.get("near_polygons"), [])]
            item["by_floor"], item["openings_at"] = _by_floor(differ), _openings_at(differ)
            item["sheets_all"] = list(dict.fromkeys(f["sheet"] for f in sorted(differ, key=lambda f: _lv_key(sorted(f["floors"], key=_lv_key)[0]))))
            item["sentence"] = _core_first(item)
            item["detail"] = _core_detail(item)
            item["_a_sheet"] = core[0]["a_sheet"]
        items.append(item)

    def make_group(grp, place, kind_text):
        gi = {"kind": KIND, "element": "column_group", "floors": sorted({f for p in grp for f in p["floors"]}, key=_lv_key),
              "differences": list(dict.fromkeys(d for p in grp for d in p["differences"])),
              "sheets": grp[0]["sheets"], "place": place, "kind_text": kind_text, "rank": min(p["rank"] for p in grp), "note": NOTE,
              "members": sorted([{"struct_in": p["struct_in"], "arch_in": p["arch_in"], "floors": p["floors"],
                                  "differences": p["differences"], "shift_in": p.get("shift_in"), "place": p["place"],
                                  "hits": [h for h in p["hits"] if h["what"] == "parking stall"] or p["hits"],
                                  "per_floor": p["per_floor"], "picture": p["pictures"][0]} for p in grp],
                                key=lambda m: (m["picture"]["box"][1], m["picture"]["box"][0])),
              "limits": grp[0]["limits"]}
        gi["pictures"] = [m["picture"] for m in gi["members"]]
        allp = [q for m in gi["members"] for q in m["picture"]["polygons"]["structural_a"]]
        gi["picture"] = {"a_sheet": gi["pictures"][0]["a_sheet"], "floors": gi["floors"], "box": _box_of(allp, pad=30.0),
                         "polygons": {"structural_a": allp, "architect_a": [], "hits_a": []}}
        gi["polygons"] = {"structural_a": allp}
        gi["sentence"] = _group_first(gi)
        gi["detail"] = _group_detail(gi)
        return gi
    def size_gap(i):
        s_, a_ = i["struct_in"], i["arch_in"]
        g = max(abs(s_[0] - a_[0]), abs(s_[1] - a_[1])) if s_ and a_ else 99.0
        return max(g, i.get("shift_in") or 0.0)
    # a column in another place is never a small note, however little it is: past the line-up error, it is where the two plans disagree
    minor = [i for i in items if i["element"] == "column" and not MOVED & set(i["differences"]) and (size_gap(i) < MINOR_IN or i["differences"] == ["joined"])
             and not any(h["what"] in ("exit door", "door", "opening", "window", "parking stall", "parking stall line") for h in i["hits"])]
    items = [i for i in items if i not in minor]
    out["minor"] = [{"sentence": _col_first(i), "floors": i["floors"], "picture": i["pictures"][0], "detail": _col_detail(i), "mark": i.get("mark")} for i in minor]
    cols = [i for i in items if i["element"] == "column"]
    # only a column whose WORST hit is a parking stall or stall line becomes part of the parking item (always rank 4, no door evidence):
    # a column that also reaches an exit door, a door, an opening, a window or a room keeps its own item and its rank, never downgraded
    park_cols = [i for i in cols if i["hits"] and any(h["what"] in ("parking stall", "parking stall line") for h in i["hits"])
                 and _rank(i["hits"]) >= _RANK["parking stall"]]
    claimed: List[dict] = []
    for pk in out.get("parking", []):
        # only the columns of THIS parking entry's sheet and floors: a column on another sheet's parking line (or on a floor this entry
        # does not cover) is described by its own sheet's entry, or keeps its own item when no entry covers its floors
        mine = [c for c in park_cols if c not in claimed and c["pictures"][0]["a_sheet"].get("page_id") == pk["a_sheet"].get("page_id")
                and set(c["floors"]) <= set(pk["floors"])]
        if not pk["spaces"] and not [c for c in mine if not any(h["what"] == "parking stall" for h in c["hits"])]:
            continue
        claimed.extend(mine)
        items = [i for i in items if i not in mine]
        it = _parking_item(pk, mine)
        items.append(it)
    rest = defaultdict(list)
    for i in items:
        if i["element"] == "column" and i["rank"] >= 6:
            k = _primary(i["differences"])
            if k == "larger":                              # one in another place keeps its own words and picture: the list lays them in one line
                # a group is drawn on ONE page: columns of different architectural pages never share a group (and so never a picture)
                rest[(k, str((i["pictures"][0]["a_sheet"] or {}).get("page_id")))].append(i)
    for (k, _pid), grp in rest.items():
        if len(grp) >= 2:
            items = [i for i in items if i not in grp]
            gk = make_group(grp, "", k)
            gk["rank"] = 6
            items.append(gk)
    for nf in out.get("not_on_framing", []):
        out["not_checked"].append({"sheet": nf["sheet"], "levels": sorted(nf["floors"], key=_lv_key), "count": nf["count"], "extra": True, "why": nf["why"]})
    for i in items:
        if "picture" not in i:
            i["picture"] = i["pictures"][0]
    items.sort(key=lambda it: (it["rank"], _lv_key(it["floors"][0]), it["picture"]["box"][1], it["picture"]["box"][0]))
    out["items"] = items
    out["members"] = members
    out["summary"] = summarize(members, out.get("not_on_framing", []), out.get("minor", []))
    return out


def summarize(members: Sequence[dict], not_on_framing: Sequence[dict] = (), minor: Sequence[dict] = ()) -> List[str]:
    """One sentence per floor and kind of difference. Each column counts once, under its main difference, so the
    counts add up to the columns that differ."""
    cnt: Dict[Tuple[str, str, str], int] = defaultdict(int)
    for m in members:
        if m["differences"] == ["same"]:
            continue
        key = _primary(m["differences"]) if m["element"] == "column" else "core"
        for lv in m["floors"]:
            cnt[(lv, m["element"], key)] += 1
    word = {"larger": "larger on the structural plan", "smaller": "smaller on the structural plan",
            "turned": "turned (the long side runs the other way)", "shifted": "shifted",
            "stands_out": "drawn reaching out of the architect's concrete", "one_face": "drawn with one face in another place than the architect's", "inside": "drawn by the architect inside a longer piece of concrete (place not proven)",
            "different_size": "a different size on the two plans", "not_drawn": "not drawn by the architect",
            "joined": "drawn by the architect only in part (not compared)",
            "core": "differ from the architect's concrete"}
    out = []
    for (lv, el, d), n in sorted(cnt.items(), key=lambda kv: (_lv_key(kv[0][0]), kv[0][1], kv[0][2])):
        noun = "column" if el == "column" else "shear-wall core"
        verb = ("is " if n == 1 else "are ") + word[d] if d != "core" else ("differs" if n == 1 else "differ") + " from the architect's concrete"
        out.append(f"{n} {noun}{'' if n == 1 else 's'} on the {_floor_name(lv)} {verb}. {NOTE[0].upper() + NOTE[1:]}.")
    for nf in not_on_framing:
        for lv in nf["floors"]:
            lo, hi = nf["thickness_in"]
            n = nf["count"]
            out.append(f"Behind the detail: {n} concrete bod{'y' if n == 1 else 'ies'} "
                       f"({lo if lo == hi else f'{lo} to {hi}'} in thick) {'is' if n == 1 else 'are'} drawn on the architect's "
                       f"{_floor_name(lv)} plan and {'is' if n == 1 else 'are'} not on the framing plan as columns or shear walls; "
                       f"this is not counted as a disagreement.")
    for m in minor:
        out.append(("Behind the detail, not compared: " if "not compared" in m["sentence"] else
                    "Behind the detail, under 4 inches and away from doors, wall openings and parking: ") + m["sentence"])
    return out


__all__ = ["KIND", "learn_paint", "read_arch", "limits", "compare_member", "compare_core", "hits_of", "check", "summarize",
           "applicable", "min_rect", "place_of", "read_wall_sections", "core_marks", "find_opening_notes", "approval_note", "parking_spaces", "room_labels"]
