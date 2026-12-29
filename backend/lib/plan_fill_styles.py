"""FILLS THE APP CANNOT NAME, PER STYLE. A column- or wall-shaped area filled with hatching, open strokes or solid black that
is not the concrete texture is never silent and never listed piece by piece: it is grouped by the way it is drawn, each style
gets one line per sheet and one question per set, and whatever crosses one of its areas is listed to check on site.
Drawing symbols are told by their form (a filled arrow in or on a circle, an arrowhead, the section line through a section
mark) and are never concrete."""
from __future__ import annotations

import hashlib
import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

#: parallel strokes that make a hatching
MIN_STROKES = 6
#: strokes whose middles are this close belong to one area
LINK_IN = 10.0
MIN_SIDE_IN, COLUMN_MAX_IN, COLUMN_ASPECT, WALL_THICK_IN = 4.0, 48.0, 4.0, 30.0
HAIR_PT = 0.2
#: a stroke this short is a mark of its own, not a line across the area
SHORT_PT = 4.0
#: an edge this long in one stroke is a solid edge, not a dash
SOLID_EDGE_PT = 24.0

QUESTION = "What is this hatching?"
BUTTONS = {"concrete": "Concrete", "below": "A wall below this floor", "existing": "Brick or existing",
           "none": "Not a structure"}


def shaped(w_in: float, h_in: float) -> bool:
    """A column or a wall could be this size."""
    long_, thin = max(w_in, h_in), min(w_in, h_in)
    if thin < MIN_SIDE_IN:
        return False
    return (long_ <= COLUMN_MAX_IN and long_ / thin <= COLUMN_ASPECT) or (long_ / thin >= COLUMN_ASPECT and thin <= WALL_THICK_IN)


def _vertices(items) -> List[Tuple[float, float]]:
    out: List[Tuple[float, float]] = []
    for it in items:
        for p in (it[1], it[-1]) if it[0] in ("l", "c") else ():
            if not any(math.dist(p, q) < 0.6 for q in out):
                out.append((float(p[0]), float(p[1])))
    return out


def symbols(page) -> Tuple[List[Tuple[float, float, float, bool]], Any]:
    """(circles as (x, y, r, has a filled shape in or on it), a test `is_symbol(drawing)` for a dark filled path)."""
    from lib import plan_structural_concrete as SC
    curves, dark = [], []
    for d in page.drawings:
        x0, y0, x1, y1 = d["rect"]
        w, h = x1 - x0, y1 - y0
        if not d.get("filled") and 8.0 <= w <= 80.0 and abs(w - h) <= 0.15 * w and sum(1 for i in d["items"] if i[0] == "c") >= 2:
            curves.append(((x0 + x1) / 2, (y0 + y1) / 2, w / 2))
        if d.get("filled") and SC._lum(d.get("colour")) <= SC.DARK_MAX:
            dark.append(((x0 + x1) / 2, (y0 + y1) / 2))
    circles = [(x, y, r, any(math.hypot(a - x, b - y) <= 1.8 * r for a, b in dark)) for x, y, r in curves]

    def is_symbol(d) -> bool:
        x0, y0, x1, y1 = d["rect"]
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        v = _vertices(d["items"])
        if len(v) == 3:                                        # an arrowhead: no column or wall is a triangle
            return True
        rect = len(v) == 4 and all(min(abs(a - x0), abs(a - x1)) <= 0.6 and min(abs(b - y0), abs(b - y1)) <= 0.6 for a, b in v)
        for x, y, r, marked in circles:
            if math.hypot(cx - x, cy - y) <= 1.8 * r:          # in or on a circle: a north arrow, a section mark
                return True
            # an arrow or a thick dash on the section line that runs from the mark: never a solid block
            if marked and r >= 10.0 and (not rect or min(x1 - x0, y1 - y0) <= 6.0) \
                    and (x0 - 24.0 <= x <= x1 + 24.0 or y0 - 24.0 <= y <= y1 + 24.0):
                return True
        return False
    return circles, is_symbol


def _strokes(page) -> np.ndarray:
    """(x0, y0, x1, y1, angle 0..180, is grey) of every slanted hairline drawn on its own."""
    from lib import plan_structural_concrete as SC
    out = []
    for d in page.drawings:
        w, lum = d.get("width"), SC._lum(d.get("colour"))
        grey = SC.HATCH_LUM[0] <= lum <= SC.HATCH_LUM[1]
        if d.get("filled") or not w or w > HAIR_PT or not (lum <= SC.DARK_MAX or grey):
            continue
        items = d["items"]
        if len(items) >= 3 and items[0][0] == "l" and math.dist(items[0][1], items[-1][-1]) <= 0.5:
            continue                                           # a closed speck: the concrete texture's own
        for it in items:
            if it[0] != "l":
                continue
            (ax, ay), (bx, by) = it[1], it[2]
            if math.hypot(bx - ax, by - ay) < 1.0:
                continue
            th = math.degrees(math.atan2(by - ay, bx - ax)) % 180.0
            if 15.0 <= th <= 75.0 or 105.0 <= th <= 165.0:
                out.append((ax, ay, bx, by, th, float(grey)))
    return np.array(out, dtype=float).reshape(-1, 6)


def _inside(pts: np.ndarray, poly: Sequence[Sequence[float]], tol: float) -> np.ndarray:
    P = np.asarray(poly, dtype=float)
    hit = np.zeros(len(pts), dtype=bool)
    near = np.zeros(len(pts), dtype=bool)
    x, y = pts[:, 0], pts[:, 1]
    for (ax, ay), (bx, by) in zip(P, np.roll(P, -1, axis=0)):
        cross = (ay > y) != (by > y)
        with np.errstate(divide="ignore", invalid="ignore"):
            hit ^= cross & (x < ax + (y - ay) * (bx - ax) / (by - ay if by != ay else 1e-9))
        dx, dy = bx - ax, by - ay
        t = np.clip(((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy or 1e-9), 0, 1)
        near |= np.hypot(ax + t * dx - x, ay + t * dy - y) <= tol
    return hit | near


def _area(poly, ppi: float, style: str, n: int) -> dict:
    P = np.asarray(poly, dtype=float)
    box = [round(float(v), 1) for v in (*P.min(axis=0), *P.max(axis=0))]
    return {"box": box, "size_in": [round((box[2] - box[0]) / ppi), round((box[3] - box[1]) / ppi)], "cells": [box],
            "poly": [[round(float(x), 2), round(float(y), 2)] for x, y in poly], "pieces": n, "style": style}


def tone_and_step(S: np.ndarray) -> Dict[str, Any]:
    """How dark the hatch lines are, and how far apart: {"tone": "grey" | "black", "step_pt"}. Two hatchings that differ in either
    are two styles (lib.plan_hatch_meaning), whatever their edges."""
    th = S[:, 4]
    families = [np.sum(np.minimum(np.abs(th - a), 180 - np.abs(th - a)) <= 4.0) for a in th]
    first = float(th[int(np.argmax(families))])
    own = S[np.minimum(np.abs(th - first), 180 - np.abs(th - first)) <= 4.0]
    r = math.radians(first)
    at = np.sort(-(own[:, 0] + own[:, 2]) / 2 * math.sin(r) + (own[:, 1] + own[:, 3]) / 2 * math.cos(r))
    gaps = np.diff(at)
    gaps = gaps[gaps > 0.3]                          # (a line drawn in two strokes, or twice)
    return {"tone": "grey" if float(np.median(S[:, 5])) >= 0.5 else "black", "step_pt": round(float(np.median(gaps)), 1) if len(gaps) else None}


def fill_areas(page, ppi: Optional[float], members: Sequence[dict], listed: Sequence[dict], segs: np.ndarray,
               min_rect, edge: float) -> List[dict]:
    """[area] with "style". `members` are the elements read, `listed` the unread concrete areas already named."""
    if not ppi:
        return []
    from scipy.spatial import cKDTree
    covered = [m["polygon"] for m in members if m.get("polygon")] \
        + [[[b[0], b[1]], [b[2], b[1]], [b[2], b[3]], [b[0], b[3]]] for a in listed for b in [a["box"]]]
    out: List[dict] = []
    S = _strokes(page)
    if len(S):
        mid = np.stack([(S[:, 0] + S[:, 2]) / 2, (S[:, 1] + S[:, 3]) / 2], 1)
        keep = mid[:, 0] < edge
        for poly in covered:
            keep &= ~_inside(mid, poly, 2.0)
        S, mid = S[keep], mid[keep]
    if len(S) >= MIN_STROKES:
        parent = list(range(len(S)))

        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i
        for i, j in cKDTree(mid).query_pairs(LINK_IN * ppi):
            parent[find(i)] = find(j)
        groups: Dict[int, List[int]] = {}
        for i in range(len(S)):
            groups.setdefault(find(i), []).append(i)
        long_ = segs[np.hypot(segs[:, 2] - segs[:, 0], segs[:, 3] - segs[:, 1]) >= SOLID_EDGE_PT] if len(segs) else segs
        for g in groups.values():
            if len(g) < MIN_STROKES:
                continue
            th = S[g, 4]
            families = [np.sum(np.minimum(np.abs(th - a), 180 - np.abs(th - a)) <= 4.0) for a in th]
            first = float(th[int(np.argmax(families))])
            off = np.minimum(np.abs(th - first), 180 - np.abs(th - first))
            if max(families) < MIN_STROKES:
                continue                                       # slanted lines of all angles: not a hatching
            cross = np.sum(np.abs(off - 90) <= 12.0) >= MIN_STROKES // 2
            P = np.vstack([S[g][:, :2], S[g][:, 2:4]])
            poly, _th = min_rect(P)
            a, b = math.dist(poly[0], poly[1]) / ppi, math.dist(poly[1], poly[2]) / ppi
            if not shaped(a, b):
                continue
            if np.median(np.hypot(S[g, 2] - S[g, 0], S[g, 3] - S[g, 1])) < SHORT_PT:
                style = "open strokes"
            elif cross:
                style = "cross-hatching"
            else:
                on = 0
                for i in range(4):
                    p, q = np.array(poly[i]), np.array(poly[(i + 1) % 4])
                    n = max(int(np.linalg.norm(q - p) / 2.0), 2)
                    pts = p + np.linspace(0.05, 0.95, n)[:, None] * (q - p)
                    near = np.zeros(n, dtype=bool)
                    for ax, ay, bx, by in long_:
                        near |= _inside(pts, [[ax, ay], [bx, by]], 1.5)
                    on += bool(near.mean() >= 0.7)
                style = "diagonal hatching with solid edges" if on >= 3 else "diagonal hatching with dashed edges"
            out.append(dict(_area(poly, ppi, style, len(g)), **tone_and_step(S[g])))
    from lib import plan_structural_concrete as SC
    _circles, is_symbol = symbols(page)
    for d in page.drawings:
        if not d.get("filled") or SC._lum(d.get("colour")) > SC.DARK_MAX or len(d["items"]) > 12:
            continue
        x0, y0, x1, y1 = d["rect"]
        c = np.array([[(x0 + x1) / 2, (y0 + y1) / 2]])
        if c[0, 0] >= edge or not shaped((x1 - x0) / ppi, (y1 - y0) / ppi) or is_symbol(d) \
                or any(_inside(c, poly, 2.0)[0] for poly in covered):
            continue
        out.append(_area([[x0, y0], [x1, y0], [x1, y1], [x0, y1]], ppi, "solid black fill", 1))
    return out


def drawn(areas: Sequence[dict], seen: Sequence[Any]) -> List[dict]:
    """Without the "solid black" shapes that are annotation (letters, arrowheads, the pointer of a section mark, a dot on a
    bar): `seen` is everything lib.plan_unread takes for a drawn thing on this sheet."""
    from shapely import Polygon, STRtree
    tree = STRtree(list(seen)) if len(seen) else None
    out = []
    for a in areas:
        if a.get("style") == "solid black fill":
            g = Polygon(a["poly"]).buffer(0)
            if tree is None or sum(seen[i].intersection(g).area for i in tree.query(g)) < 0.3 * g.area:
                continue
        out.append(a)
    return out


# ── the line per sheet, the question per style, and what an answer does ──

def line(sheet: str, style: str, n: int) -> str:
    return f"{sheet}: {style} ({n} area{'s' if n != 1 else ''}) was not checked as concrete"


def apply_answers(areas: Sequence[dict], answers: Optional[Dict[str, str]]) -> List[dict]:
    """A style a person said is concrete is unread concrete like any other; one said to be something else is left out;
    one not answered stays as it is."""
    out = []
    for a in areas:
        said = (answers or {}).get(a.get("style"))
        if said == "concrete":
            out.append({k: v for k, v in a.items() if k != "style"})
        elif said not in ("below", "existing", "none"):
            out.append(a)
    return out


def questions(skips: Sequence[dict]) -> List[dict]:
    """ONE question per style per set of drawings, from the plan pairs' areas."""
    by: Dict[Tuple[Any, str], Dict[str, Any]] = {}
    for pr in skips or ():
        sheet = str((pr.get("s_sheet") or {}).get("sheet_number") or "").replace(".00", "")
        for a in pr.get("areas") or []:
            if not a.get("style"):
                continue
            q = by.setdefault((pr.get("track"), a["style"]), {})
            q.setdefault(sheet, {"sheet": sheet, "page_id": (pr.get("s_sheet") or {}).get("page_id"),
                                 "rect": a["box"], "boxes": []})["boxes"].append(a["box"])
    out = []
    for i, ((track, style), sheets) in enumerate(sorted(by.items(), key=lambda kv: (str(kv[0][0]), kv[0][1])), 1):
        out.append({"kind": "fill_style", "id": hashlib.sha1(f"{track}|{style}".encode()).hexdigest()[:20],
                    "track": track, "style": style, "question": QUESTION, "title": f"the {style}", "buttons": dict(BUTTONS),
                    "number": i, "of": len(by), "sheets": sorted(sheets), "places": [sheets[s] for s in sorted(sheets)]})
    return out


__all__ = ["drawn", "fill_areas", "symbols", "shaped", "questions", "apply_answers", "line", "QUESTION", "BUTTONS"]
