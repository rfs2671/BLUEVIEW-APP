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

import math
import re
from collections import defaultdict
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np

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
STALL_THICK_IN, STALL_LEN_FT, STALL_MIN = 6.0, 8.0, 6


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
    return {"concrete": sorted(fills), "wall_paints": allfills, "legend_cells": [list(r) for r, _f in col], "rows": len(conc), "legend_rows": len(rows),
            "evidence": f"paint {sorted(fills)} is in all {len(conc)} legend rows that say CONCRETE and in none of the "
                        f"other {len(rest)}"}


# ══════════════════════════════════════════════════════════════════════════
# outlines
# ══════════════════════════════════════════════════════════════════════════

def min_rect(poly: Sequence[Sequence[float]]) -> Dict[str, Any]:
    """The smallest rectangle round an outline: sides (short, long) in points, the long side's angle (0-180),
    its centre, its corners, and the outline's area share of it (1.0 = an exact rectangle)."""
    P = np.array(poly, dtype=float)
    best = None
    for th in np.arange(0.0, 90.0, 0.25):
        c, s = math.cos(math.radians(th)), math.sin(math.radians(th))
        x = P[:, 0] * c + P[:, 1] * s
        y = -P[:, 0] * s + P[:, 1] * c
        a = (x.max() - x.min()) * (y.max() - y.min())
        if best is None or a < best[0] - 1e-9:
            best = (a, th, x.min(), y.min(), x.max(), y.max())
    a, th, x0, y0, x1, y1 = best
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


def _grid(polys: Sequence[Sequence[Sequence[float]]], pad: float = 0.0):
    allp = np.vstack([np.array(p, dtype=float) for p in polys])
    lo, hi = allp.min(0) - pad, allp.max(0) + pad
    xs = np.arange(lo[0], hi[0] + STEP, STEP)
    ys = np.arange(lo[1], hi[1] + STEP, STEP)
    return np.meshgrid(xs, ys)


# ══════════════════════════════════════════════════════════════════════════
# the architect's sheet
# ══════════════════════════════════════════════════════════════════════════

def read_arch(page, ppi: Optional[float] = None, *, doors: bool = True) -> Dict[str, Any]:
    """What the A sheet draws that a structural outline can run into: its concrete bodies (learned paint),
    doors and windows (plan_doors, from the wall paints), parking stall lines, apartment boxes."""
    ppi = ppi or SC.sheet_pt_per_in(page)
    paint = learn_paint(page)
    out: Dict[str, Any] = {"ppi": ppi, "paint": paint, "bodies": [], "doors": [], "windows": [], "stalls": [],
                           "apartments": [], "refused": None}
    if ppi is None:
        out["refused"] = "the sheet prints no single scale: sizes unknown"
        return out
    if not paint["concrete"]:
        out["refused"] = paint.get("why")
        return out
    want = set(paint["concrete"])
    seen = set()
    for d in page.drawings:
        if _fill(d) in want:
            for s in _subpaths(d):
                poly = SC.simplify(s[:-1] if math.dist(s[0], s[-1]) < 0.5 else s)
                if len(poly) < 3:
                    continue
                mr = min_rect(poly)
                key = (round(mr["centre"][0]), round(mr["centre"][1]), round(mr["short"]), round(mr["long"]))
                if key in seen:
                    continue
                seen.add(key)
                out["bodies"].append({"polygon": [[round(x, 2), round(y, 2)] for x, y in poly], "rect": mr,
                                      "short_in": mr["short"] / ppi, "long_in": mr["long"] / ppi})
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
    try:
        boxes = page.directed_word_boxes
    except Exception:
        boxes = []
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
        out["apartments"] = PD.apartment_boxes(boxes)
    return out


_TAG = re.compile(r"^[A-Z]{1,3}-?\d{1,3}[A-Z]?$")


def _drop_chart_cells(bodies: List[dict], legend_cells: Sequence[Sequence[float]], boxes: Sequence[tuple] = ()) -> List[dict]:
    """A legend swatch and a chart's filled cells are not drawn concrete: a body that IS a legend swatch, and a
    body with a word of three or more letters printed inside it (a table cell; a stall number is digits)."""
    words = [b for b in boxes if len(b) >= 5 and re.search(r"[A-Za-z]{3}", str(b[0]))]
    keep = []
    for b in bodies:
        a = np.array(b["polygon"], dtype=float)
        x0, y0, x1, y1 = a[:, 0].min(), a[:, 1].min(), a[:, 0].max(), a[:, 1].max()
        if any(abs(x0 - c[0]) < 3 and abs(y0 - c[1]) < 3 and abs(x1 - c[2]) < 3 and abs(y1 - c[3]) < 3 for c in legend_cells):
            continue
        if any(x0 <= (w[1] + w[3]) / 2 <= x1 and y0 <= (w[2] + w[4]) / 2 <= y1 for w in words):
            continue
        keep.append(b)
    return keep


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


def compare_member(member: dict, bodies: Sequence[dict], lim: dict, ppi: float) -> Dict[str, Any]:
    """The difference between one structural member and the architect's concrete around it.

    The structural outline is laid over the UNION of the architect's concrete bodies (a column is often drawn
    as a stub under a wall strip, a wall in pieces round its doors); what of the outline the union does not
    cover is where the structural plan puts concrete the architect's plan does not. A column the architect draws
    as its own rectangle is also compared rectangle to rectangle (size, turn, shift)."""
    P = [tuple(p) for p in member["polygon_a"]]
    ms = min_rect(P)
    wall = member["element"] == "shear_wall"
    out: Dict[str, Any] = {"differences": [], "struct_in": [_in(ms["short"], ppi), _in(ms["long"], ppi)], "arch_in": None,
                           "shift_in": None, "hits": []}
    near = _near_bodies(P, bodies, ppi, SEARCH_IN if not wall else 12.0)
    near = [b for b in near if b["short_in"] >= BODY_MIN_IN or b["long_in"] >= 3 * BODY_MIN_IN]
    out["near_polygons"] = [b["polygon"] for b in near]
    X, Y = _grid([P] + [b["polygon"] for b in near], pad=1.0)
    inS = _mask(P, X, Y)
    U = _union_mask(near, X, Y) if near else np.zeros(X.shape, dtype=bool)
    unit = STEP * STEP / ppi / ppi
    s_area = float(inS.sum()) * unit
    cover = float((inS & U).sum()) * unit / max(s_area, 1e-9)
    out["covered"] = round(cover, 2)
    rect_near = [b for b in near if b["rect"]["fill_share"] >= 0.9 and b["short_in"] >= BODY_MIN_IN
                 and math.hypot(ms["centre"][0] - b["rect"]["centre"][0], ms["centre"][1] - b["rect"]["centre"][1]) / ppi <= SEARCH_IN]
    if cover < 0.2 and not (rect_near and not wall):
        out["differences"] = ["not_drawn"]
        out["_excess_mask"] = (X, Y, inS)
        out["struct_outside_sqin"] = round(s_area, 1)
        return out
    tol = lim["size_in"]
    ex = inS & ~U
    out["struct_outside_sqin"] = round(float(ex.sum()) * unit, 1)
    band = (2 * (ms["short"] + ms["long"]) / ppi) * tol / 2.0
    diffs: List[str] = []
    if wall:
        # in the wall's own frame: along (u) and across (v)
        c, sn = math.cos(math.radians(ms["angle"])), math.sin(math.radians(ms["angle"]))
        u = (X - ms["centre"][0]) * c + (Y - ms["centre"][1]) * sn
        v = -(X - ms["centre"][0]) * sn + (Y - ms["centre"][1]) * c
        half_l, half_t = ms["long"] / 2, ms["short"] / 2
        step_u = STEP
        us = np.arange(-half_l - 60 * ppi, half_l + 60 * ppi, step_u)
        cov_u = np.zeros(len(us), bool)
        strip = np.abs(v) <= half_t + tol * ppi
        idx = np.clip(((u - us[0]) / step_u).astype(int), 0, len(us) - 1)
        np.logical_or.at(cov_u, idx[U & strip], True)
        in_s = (us >= -half_l) & (us <= half_l)
        runs = _runs(cov_u)
        mine = [r for r in runs if any(in_s[r[0]:r[1]])]
        if mine:
            lo, hi = min(r[0] for r in mine), max(r[1] for r in mine)
            arch_len = (us[hi - 1] + step_u - us[lo]) / ppi
            out["arch_in"] = [_in(min(ms["short"], ms["long"]), ppi), int(round(arch_len))]
            out["arch_len_in"] = round(arch_len, 1)
        # what of the structural wall's own length the architect's concrete does not cover: an end, or a gap inside
        idx_s = np.where(in_s)[0]
        unc = _runs(~cov_u[idx_s[0]:idx_s[-1] + 1])
        n_s = idx_s[-1] - idx_s[0] + 1
        ends, gaps = [], []
        for a0_, b0_ in unc:
            ln = (b0_ - a0_) * step_u / ppi
            if ln <= tol:
                continue
            (ends if (a0_ == 0 or b0_ == n_s) else gaps).append(ln)
        if ends:
            diffs.append("larger")
            out["uncovered_ends_in"] = [round(e, 1) for e in ends]
        if gaps:
            diffs.append("gap")
            out["gaps_in"] = [round(g, 1) for g in gaps]
        thick = []
        for uu in np.linspace(-half_l * 0.6, half_l * 0.6, 7):
            col_mask = U & strip & (np.abs(u - uu) < 1.0)
            if col_mask.any():
                thick.append((v[col_mask].max() - v[col_mask].min()) / ppi)
        if thick:
            tt = float(np.median(thick))
            out["arch_thickness_in"] = round(tt, 1)
            if abs(tt - ms["short"] / ppi) > tol + 0.5 and tt < ms["short"] / ppi + 2 * tol - 0.5:
                diffs.append("thickness")
    else:
        body = None
        best = 1e9
        for b in rect_near:
            d = math.hypot(ms["centre"][0] - b["rect"]["centre"][0], ms["centre"][1] - b["rect"]["centre"][1])
            if d < best:
                best, body = d, b
        arch_extra = 0.0
        if body is not None:
            mb = body["rect"]
            out["arch_in"] = [_in(mb["short"], ppi), _in(mb["long"], ppi)]
            inB = _mask(body["polygon"], X, Y)
            arch_extra = float((inB & ~inS).sum()) * unit
            dc = math.hypot(ms["centre"][0] - mb["centre"][0], ms["centre"][1] - mb["centre"][1]) / ppi
            out["shift_in"] = round(dc, 1)
            ds, dl = (ms["short"] - mb["short"]) / ppi, (ms["long"] - mb["long"]) / ppi
            real = float(ex.sum()) * unit > band or arch_extra > band
            if real:
                if abs(ds) > tol or abs(dl) > tol:
                    # both sides at least as big = larger; both at most as big = smaller; one each = a different size
                    diffs.append("larger" if ds >= -tol and dl >= -tol else "smaller" if ds <= tol and dl <= tol
                                 else "different_size")
                square = ms["long"] / ms["short"] < 1.2 and mb["long"] / mb["short"] < 1.2
                if (not square and 60.0 <= _angle_gap(ms["angle"], mb["angle"]) <= 120.0
                        and mb["long"] / mb["short"] > 1.2):
                    diffs.append("turned")
                if dc > lim["shift_in"] + max(abs(ds), abs(dl)) / 2.0:
                    diffs.append("shifted")
        elif float(ex.sum()) * unit > max(band, 0.08 * s_area):
            diffs.append("larger")                            # drawn joined into a wall strip: coverage only
            out["arch_joined"] = True
    out["differences"] = diffs or ["same"]
    if float(ex.sum()) * unit > band or "gap" in diffs:
        out["_excess_mask"] = (X, Y, ex)
    return out


# ══════════════════════════════════════════════════════════════════════════
# what a difference hits
# ══════════════════════════════════════════════════════════════════════════

def hits_of(cmp_: dict, arch: dict, ppi: float) -> List[Dict[str, Any]]:
    """Doors, windows, stall lines and apartment boxes the structural excess overlaps."""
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
            # how much of the clear opening's width the excess crosses (along the door's axis)
            ax_idx = 1 if d["axis"] == "v" else 0           # an axis-aligned door; a turned frame uses its bbox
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


_RANK = {"exit door": 0, "door": 1, "opening": 1, "window": 2, "room": 3, "parking stall line": 4}


def _rank(hits: Sequence[dict]) -> int:
    return min([_RANK.get(h["what"], 5) for h in hits] or [5])


# ══════════════════════════════════════════════════════════════════════════
# words
# ══════════════════════════════════════════════════════════════════════════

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


def _sentence(item: dict) -> str:
    ele = {"column": "column", "shear_wall": "shear wall"}.get(item["element"], "concrete body")
    fl = _floors_text(item["floors"])
    d = item["differences"]
    s_in, a_in = item.get("struct_in"), item.get("arch_in")
    where = item["where"]
    bits = []
    if d == ["not_drawn"]:
        bits.append(f"the structural plan has a {s_in[0]}x{s_in[1]} in {ele}; the architect's plan draws no concrete there")
    elif d == ["architect_only"]:
        bits.append(f"the architect's plan draws a {a_in[0]}x{a_in[1]} in concrete body; the structural plan has no column or shear wall there")
    else:
        if a_in:
            bits.append(f"the structural plan draws {s_in[0]}x{s_in[1]} in, the architect's plan {a_in[0]}x{a_in[1]} in")
        else:
            bits.append(f"the structural plan draws {s_in[0]}x{s_in[1]} in; the architect draws the concrete there joined into a "
                        f"wall strip and it does not cover all of it")
        extra = []
        wall = item["element"] == "shear_wall"
        if "larger" in d:
            extra.append("longer on the structural plan" if wall else "larger on the structural plan")
        if "smaller" in d:
            extra.append("shorter on the structural plan" if wall else "smaller on the structural plan")
        if "different_size" in d:
            extra.append("a different size, longer one way and shorter the other")
        if item.get("uncovered_ends_in"):
            extra.append("the architect's concrete stops " + ", ".join(f"{e:g} in" for e in item["uncovered_ends_in"]) + " short of its end")
        if "thickness" in d:
            extra.append(f"architect's thickness about {item['arch_thickness_in']:g} in")
        if "gap" in d:
            extra.append("the architect leaves a gap of " + ", ".join(f"{g:g} in" for g in item["gaps_in"]) + " in it")
        if "turned" in d:
            extra.append("turned (its long side runs the other way)")
        if "shifted" in d:
            extra.append(f"shifted {item['shift_in']:g} in")
        if extra:
            bits[0] += " (" + ", ".join(extra) + ")"
    hit = item["hits"]
    if hit:
        h0 = hit[0]
        if h0["what"] in ("exit door", "door", "opening", "window"):
            nm = h0["what"] if h0["label"] in (None, h0["what"]) else f"{h0['what']} {h0['label']}"
            txt = f"where the structural outline goes past the architect's body it reaches the {nm}"
            if h0.get("clear_opening_overlap_in"):
                txt += f": {h0['clear_opening_overlap_in']:g} in of its {h0['width_in']:g} in clear opening"
            if h0.get("frame_overlap_sqin"):
                txt += f", {h0['frame_overlap_sqin']:g} sq in of its frame zone"
            if h0.get("swing_overlap_sqin"):
                txt += f", {h0['swing_overlap_sqin']:g} sq in of its swing"
            bits.append(txt)
        elif h0["what"] == "room":
            bits.append(f"it reaches into room {h0['label'] or ''}".strip())
        else:
            bits.append("it reaches a parking stall line")
    return f"{ele.capitalize()} {where}, {fl}: " + "; ".join(bits) + f". {NOTE[0].upper() + NOTE[1:]}."


# ══════════════════════════════════════════════════════════════════════════
# the check
# ══════════════════════════════════════════════════════════════════════════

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


def check(result: dict, open_page: Callable[[dict], Any], *, arch_cache: Optional[dict] = None) -> Dict[str, Any]:
    """Every structural column and shear wall of `result` (plan_structural.run_track's output) against the
    architect's concrete. `open_page(page_ref)` is a PlanPage for an A sheet's page ref. Returns
    {"applicable", "items", "summary", "not_checked", "limits", "all": [per member...]}."""
    rows = [r for r in result.get("rows", []) if r.get("element") in ("column", "shear_wall")
            and r.get("polygon_a") and r.get("placement") == "placed"
            and (r.get("attrs") or {}).get("drawn_as") == "at_level"]
    out: Dict[str, Any] = {"applicable": applicable(result.get("rows", [])), "items": [], "summary": [], "not_checked": [],
                           "limits": {}, "members": []}
    if not out["applicable"]:
        out["not_checked"].append({"why": "the structure of this set is not cast-in-place concrete (steel studs): "
                                          "there are no concrete columns or shear walls to compare with the architect's concrete"})
        return out
    regs = _pair_regs(result.get("summary"))
    by_page: Dict[Tuple[str, str], List[dict]] = defaultdict(list)
    for r in rows:
        by_page[(r["a_sheet"]["page_id"], r["a_sheet"].get("sheet_number"))].append(r)
    arch_cache = arch_cache if arch_cache is not None else {}
    findings: List[dict] = []
    for (pid, sheet), rs in sorted(by_page.items(), key=lambda kv: str(kv[0][1])):
        if pid not in arch_cache:
            pg = open_page(rs[0]["a_sheet"])
            try:
                arch_cache[pid] = read_arch(pg, member_ppi(rs))
            finally:
                try:
                    pg.close()
                except Exception:
                    pass
        arch = arch_cache[pid]
        if arch.get("refused"):
            out["not_checked"].append({"sheet": sheet, "levels": sorted({r["level"] for r in rs}), "why": arch["refused"]})
            continue
        ppi = arch["ppi"]
        # one comparison per distinct outline: a typical plan's rows repeat on each floor it names
        uniq: Dict[str, dict] = {}
        for r in rs:
            key = repr(r["polygon_a"]) + r["element"]
            uniq.setdefault(key, {"row": r, "levels": []})["levels"].append(r["level"])
        members = [dict(u["row"], levels=u["levels"]) for u in uniq.values()]
        lv0 = members[0]["levels"][0]
        lim = limits(regs.get(lv0), ppi)
        out["limits"][sheet] = lim
        cols = [m for m in members if m["element"] == "column"]
        walls = [m for m in members if m["element"] == "shear_wall"]
        zones = []
        for kind_members in (cols, walls):
            for m in kind_members:
                c = compare_member(m, arch["bodies"], lim, ppi)
                c["hits"] = hits_of(c, arch, ppi) if "same" not in c["differences"] else []
                findings.append({"member": m, "body": None, "cmp": c, "sheet": sheet, "ppi": ppi, "lim": lim})
                mr = min_rect(m["polygon_a"])
                zones.append(_expanded(mr, (SEARCH_IN if m["element"] == "column" else 12.0) * ppi))
        # the architect's bodies no structural member is near: the reverse
        for b in arch["bodies"]:
            if b["short_in"] < BODY_MIN_IN or b["long_in"] > 700.0:
                continue
            X, Y = _grid([b["polygon"]])
            inB = _mask(b["polygon"], X, Y)
            near_z = np.zeros(X.shape, dtype=bool)
            for z in zones:
                if _bbox_hit(z, b["polygon"]):
                    near_z |= _mask(z, X, Y)
            if float((inB & near_z).sum()) / max(float(inB.sum()), 1.0) >= 0.3:
                continue
            findings.append({"member": None, "body": b, "cmp": {"differences": ["architect_only"], "struct_in": None,
                                                              "arch_in": [_in(b["rect"]["short"], ppi), _in(b["rect"]["long"], ppi)],
                                                              "shift_in": None, "hits": []},
                             "sheet": sheet, "ppi": ppi, "lim": lim, "levels": sorted({r["level"] for r in rs})})
    return _items(out, findings)


def _items(out: Dict[str, Any], findings: List[dict]) -> Dict[str, Any]:
    groups: Dict[tuple, dict] = {}
    for f in findings:
        c = f["cmp"]
        m = f["member"]
        if m is not None:
            pc = SC._centroid(m["polygon_s"])
            key = ("m", m["element"], round(pc[0] / 3), round(pc[1] / 3), tuple(c["differences"]),
                   tuple(c["struct_in"] or ()), tuple(c["arch_in"] or ()),
                   round((c.get("shift_in") or 0.0) / 2.0), f["sheet"] if "same" in c["differences"] else None)
            levels = m["levels"]
        else:
            bc = f["body"]["rect"]["centre"]
            key = ("b", round(bc[0] / 3), round(bc[1] / 3), tuple(c["arch_in"]))
            levels = f["levels"]
        g = groups.setdefault(key, {"f": f, "floors": []})
        g["floors"] += list(levels)
    members = []
    items = []
    for key, g in groups.items():
        f, c, m = g["f"], g["f"]["cmp"], g["f"]["member"]
        floors = sorted(set(g["floors"]), key=lambda v: (0, int(v.split("_")[1])) if v.startswith("FLOOR_") else (1, 0))
        element = m["element"] if m else "column" if f["body"]["rect"]["fill_share"] >= 0.9 and f["body"]["long_in"] <= 48 else "wall"
        ppi = f["ppi"]
        pa = m["polygon_a"] if m else None
        ctr = _centre(pa) if pa else f["body"]["rect"]["centre"]
        where = f"at A-sheet position ({ctr[0]:.0f}, {ctr[1]:.0f}) pt"
        rec = {"element": element, "floors": floors, "differences": c["differences"], "struct_in": c.get("struct_in"),
               "arch_in": c.get("arch_in"), "shift_in": c.get("shift_in"), "hits": c.get("hits", []), "where": where,
               "struct_outside_sqin": c.get("struct_outside_sqin")}
        members.append(dict(rec, sheet=f["sheet"], polygon_a=pa, polygon_s=m["polygon_s"] if m else None,
                            near_polygons=c.get("near_polygons"), covered=c.get("covered")))
        if c["differences"] == ["same"]:
            continue
        sheets = {"architectural": f["sheet"]}
        if m:
            sheets["structural"] = m["s_sheet"].get("sheet_number")
        item = {"kind": KIND, "element": element, "floors": floors, "differences": c["differences"],
                "sheets": sheets, "struct_in": c.get("struct_in"), "arch_in": c.get("arch_in"),
                "shift_in": c.get("shift_in"), "arch_thickness_in": c.get("arch_thickness_in"), "gaps_in": c.get("gaps_in"), "uncovered_ends_in": c.get("uncovered_ends_in"),
                "covered": c.get("covered"), "where": where, "hits": [{k: v for k, v in h.items() if k != "polygon"} for h in c.get("hits", [])],
                "rank": _rank(c.get("hits", [])),
                "polygons": {"structural_a": pa, "structural_s": m["polygon_s"] if m else None,
                             "architect_a": ([f["body"]["polygon"]] if f["body"] else c.get("near_polygons")),
                             "hits_a": [h["polygon"] for h in c.get("hits", []) if h.get("polygon")]},
                "limits": f["lim"], "note": NOTE}
        item["sentence"] = _sentence(item)
        items.append(item)
    items.sort(key=lambda it: (it["rank"], 0 if it["differences"] != ["architect_only"] else 1,
                               it["floors"][0] if it["floors"] else "", it["where"]))
    out["items"] = items
    out["members"] = members
    out["summary"] = summarize(members)
    return out


def summarize(members: Sequence[dict]) -> List[str]:
    """One sentence per floor and kind of difference, e.g. '14 columns on the 1st floor are larger on the
    structural plan'. Counted from every member (a typical plan counts on each floor it names)."""
    cnt: Dict[Tuple[str, str, str], int] = defaultdict(int)
    for m in members:
        for lv in m["floors"]:
            for d in m["differences"]:
                if d != "same":
                    cnt[(lv, m["element"], d)] += 1
    word = {"larger": "are larger on the structural plan", "smaller": "are smaller on the structural plan",
            "turned": "are turned (the long side runs the other way)", "shifted": "are shifted",
            "not_drawn": "are not drawn by the architect", "gap": "have a gap in the architect's concrete",
            "thickness": "are drawn a different thickness", "different_size": "are a different size on the two plans",
            "architect_only": "are drawn by the architect with no structural member"}
    wall_word = {"larger": "are longer on the structural plan", "smaller": "are shorter on the structural plan"}
    out = []
    for (lv, el, d), n in sorted(cnt.items(), key=lambda kv: (kv[0][0] != "ROOF", kv[0][0].zfill(8), kv[0][1], kv[0][2])):
        noun = {"column": "column", "shear_wall": "shear wall"}.get(el, "concrete body")
        noun = noun + ("" if n == 1 else ("ies" if noun.endswith("y") else "s")) if noun != "concrete body" else "concrete bod" + ("y" if n == 1 else "ies")
        txt = (wall_word if el == "shear_wall" else {}).get(d, word[d])
        verb = txt.replace("are ", "is ", 1).replace("have ", "has ", 1) if n == 1 else txt
        out.append(f"{n} {noun} on the {_floor_name(lv)} {verb}. {NOTE[0].upper() + NOTE[1:]}.")
    return out


__all__ = ["KIND", "learn_paint", "read_arch", "limits", "compare_member", "match_bodies", "hits_of", "check",
           "summarize", "applicable", "min_rect"]
