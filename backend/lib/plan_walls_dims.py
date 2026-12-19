"""Printed dimensions as a second oracle for walls on a layerless drawing.

A dimension string is drawn tick - text - tick along a line. When the two ticks
that bracket a printed length are, at the drawing's scale, that length apart
(within DIM_TOL), the string AGREES with the drawing: its two tick positions
are positions the sheet itself vouches for. (Baily 3846: 940 of 988 blue
strings agree within 1.5%; plan_scale.measure_dimension reads them wrongly
there, so this reads the ticks itself.)

A wall run is proven by dimensions when a chain of agreeing strings, joined
tick to tick, begins and ends where the run does. A wall face standing on an
agreeing tick has its position proven (counted, not used alone: it says
nothing of length).
"""

from __future__ import annotations

import math
from collections import defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

DIM_TOL = 0.015            # a string agrees when its ticks are within 1.5% of the printed length
BLUE = (0, 64, 128)
BLUE_BAND = 14
TICK_MIN, TICK_MAX = 2.0, 6.0
LINE_REACH_PT = 14.0        # the text sits this close to its dimension line
JOIN_PT = 1.2               # chained strings share a tick within this
END_TOL_IN = 1.5            # a chain's ends meet the run's within this (inches of paper at the scale)
PERP_MAX_PT = 260.0         # the string lies this near the run it proves


def _is_blue(c) -> bool:
    return bool(c) and abs(c[0] - BLUE[0]) <= BLUE_BAND and abs(c[1] - BLUE[1]) <= BLUE_BAND \
        and abs(c[2] - BLUE[2]) <= BLUE_BAND


def read_ticks(page, bbox: Sequence[float]) -> np.ndarray:
    """Tick centres (x, y): the point two short blue diagonal strokes share."""
    pts = defaultdict(int)
    xyz = {}
    for d in page.drawings:
        if not _is_blue(d.get("colour")) or d.get("filled"):
            continue
        for it in d["items"]:
            if it[0] != "l":
                continue
            (x1, y1), (x2, y2) = it[1], it[2]
            dx, dy = abs(x2 - x1), abs(y2 - y1)
            if TICK_MIN * 0.5 <= max(dx, dy) <= TICK_MAX and abs(dx - dy) < 0.2 * max(dx, dy) and dx > 1 and dy > 1:
                for p in ((x1, y1), (x2, y2)):
                    k = (round(p[0], 1), round(p[1], 1))
                    pts[k] += 1
                    xyz[k] = p
    c = [xyz[k] for k, n in pts.items() if n >= 2
         and bbox[0] <= xyz[k][0] <= bbox[2] and bbox[1] <= xyz[k][1] <= bbox[3]]
    return np.array(c, dtype=float).reshape(-1, 2)


def read_dimensions(page, boxes: Sequence[tuple], ppi: float, bbox: Sequence[float]) -> Dict[str, Any]:
    """{"dims": [{axis, line, a, b, inches, ratio, agrees, text}], "ticks": N}.
    axis "h": the string runs along x at y = line, a < b the tick x's."""
    from lib import plan_dimensions as pdim
    ticks = read_ticks(page, bbox)
    dims: List[Dict[str, Any]] = []
    if not len(ticks):
        return {"dims": dims, "ticks": 0}
    for b in boxes:
        t = b[0]
        if not any(ch in t for ch in "'\"") or not (bbox[0] <= (b[1] + b[3]) / 2 <= bbox[2]
                                                    and bbox[1] <= (b[2] + b[4]) / 2 <= bbox[3]):
            continue
        f = pdim.find(t)
        if len(f) != 1 or len(f[0].dims) != 1 or f[0].dims[0].unit != "in" or f[0].text.strip() != t.strip():
            continue
        inches = float(f[0].dims[0].value)
        if inches <= 0:
            continue
        horiz = b[5] == "ltr"
        x0, y0, x1, y1 = b[1], b[2], b[3], b[4]
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        if horiz:
            near = ticks[(np.abs(ticks[:, 1] - cy) <= LINE_REACH_PT) & (ticks[:, 0] > x0 - 400) & (ticks[:, 0] < x1 + 400)]
            lines = np.unique(np.round(near[:, 1], 0))
        else:
            near = ticks[(np.abs(ticks[:, 0] - cx) <= LINE_REACH_PT) & (ticks[:, 1] > y0 - 400) & (ticks[:, 1] < y1 + 400)]
            lines = np.unique(np.round(near[:, 0], 0))
        best = None
        for ln in lines:
            on = near[np.abs(near[:, 1 if horiz else 0] - ln) <= 1.0]
            along = np.sort(on[:, 0 if horiz else 1])
            lo = along[along <= (x0 if horiz else y0) + 0.5]
            hi = along[along >= (x1 if horiz else y1) - 0.5]
            if not len(lo) or not len(hi):
                continue
            a, c = float(lo[-1]), float(hi[0])           # the NEAREST tick each side of the text
            ratio = (c - a) / (inches * ppi)
            cand = (abs(ratio - 1.0), abs(ln - (cy if horiz else cx)), a, c, float(ln), ratio)
            if best is None or cand[:2] < best[:2]:
                best = cand
        if best is None:
            continue
        _, _, a, c, ln, ratio = best
        dims.append({"axis": "h" if horiz else "v", "line": ln, "a": a, "b": c, "inches": inches,
                     "ratio": round(ratio, 4), "agrees": abs(ratio - 1.0) <= DIM_TOL, "text": t})
    return {"dims": dims, "ticks": int(len(ticks))}


def chain_proves(dims: Sequence[Dict[str, Any]], axis: str, c: float, s: float, e: float, ppi: float
                 ) -> Optional[List[str]]:
    """The texts of agreeing strings, joined tick to tick, that begin at `s` and
    end at `e` (both within END_TOL_IN of paper at the scale) along a run on
    the line `c` of `axis`; None when no chain does."""
    tol = END_TOL_IN * ppi
    cand = [d for d in dims if d["agrees"] and d["axis"] == axis and abs(d["line"] - c) <= PERP_MAX_PT
            and d["a"] >= s - tol and d["b"] <= e + tol]
    if not cand:
        return None
    start = [d for d in cand if abs(d["a"] - s) <= tol]
    seen = set()
    for d0 in start:
        path, cur = [d0], d0
        guard = 0
        while abs(cur["b"] - e) > tol and guard < 12:
            guard += 1
            nxt = [d for d in cand if abs(d["a"] - cur["b"]) <= JOIN_PT and abs(d["line"] - cur["line"]) <= 1.5
                   and d["b"] > cur["b"] + 0.5]
            if not nxt:
                break
            cur = nxt[0]
            path.append(cur)
        if abs(cur["b"] - e) <= tol:
            return [d["text"] for d in path]
    return None


def on_tick(ticks: np.ndarray, axis: str, coord: float, tol_pt: float = 1.0) -> bool:
    """True when a tick of an agreeing string lies at `coord` along `axis`."""
    if not len(ticks):
        return False
    col = 0 if axis == "h" else 1
    return bool((np.abs(ticks[:, col] - coord) <= tol_pt).any())
