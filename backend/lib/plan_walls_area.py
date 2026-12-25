"""EVERY CORNER SQUARE COUNTS EXACTLY ONCE - an instrument over a floor's counted walls (ruled 2026-12-23).

The walls of a floor are counted right at their corners when the sum over them of (length x thickness) is the area of
their union, the squares where two walls meet included. Each counted wall is the box [from_pt, to_pt] along its axis
by the band it is drawn in, its openings inside it on both sides of the sum. A square where two
perpendicular walls meet - the crossing of their bands, where the end of one reaches the other's band - belongs to the
walls' union. A square in no wall makes the sum short ("missing"); a stretch in two walls makes it long ("double").

Read-only: it reads walls, it changes nothing.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Sequence

from shapely.geometry import box
from shapely.ops import unary_union

#: an end reaches another wall's band when it is within this of the band
REACH_IN = 1.0


def _band(w, ppi):
    """The band the wall is DRAWN in (its pieces' faces across it), else center_pt +/- thick_in / 2: the identity is of
    lengths - a legend thickness wider than the drawing would read as overlap at every butt."""
    ps = w.get("pieces") or ()
    if ps:
        lo = min(min(p[1], p[3]) if w["axis"] == "h" else min(p[0], p[2]) for p in ps)
        hi = max(max(p[1], p[3]) if w["axis"] == "h" else max(p[0], p[2]) for p in ps)
        return lo, hi
    half = float(w["thick_in"]) * ppi / 2.0
    return float(w["center_pt"]) - half, float(w["center_pt"]) + half


def _box(w: Dict[str, Any], ppi: float):
    s, e = _band(w, ppi)
    a, b = float(w["from_pt"]), float(w["to_pt"])
    return box(a, s, b, e) if w["axis"] == "h" else box(s, a, e, b)


def corner_squares(walls: Sequence[Dict[str, Any]], ppi: float) -> List[Any]:
    """The square where every two perpendicular walls meet: each one's span reaches the other's band."""
    r = REACH_IN * ppi
    hs = [w for w in walls if w["axis"] == "h"]
    vs = [w for w in walls if w["axis"] == "v"]
    out = []
    for h in hs:
        hy0, hy1 = _band(h, ppi)
        for v in vs:
            vx0, vx1 = _band(v, ppi)
            if (h["from_pt"] - r <= vx1 and vx0 <= h["to_pt"] + r and v["from_pt"] - r <= hy1 and hy0 <= v["to_pt"] + r):
                out.append(box(vx0, hy0, vx1, hy1))
    return out


def identity(walls: Iterable[Dict[str, Any]], ppi: float) -> Dict[str, Any]:
    """{"sum_sf", "union_sf", "ratio", "missing_sf", "double_sf"} over counted walls with from_pt / to_pt / center_pt."""
    ws = [w for w in walls if w.get("from_pt") is not None and w.get("status") != "not_counted"]
    if not ws:
        return {"walls": 0, "sum_sf": 0.0, "union_sf": 0.0, "ratio": None, "missing_sf": 0.0, "double_sf": 0.0}
    sf = 144.0 * ppi * ppi
    boxes = [_box(w, ppi) for w in ws]
    counted = unary_union(boxes)
    squares = unary_union(corner_squares(ws, ppi)) if len(ws) > 1 else None
    union = counted.union(squares) if squares is not None and not squares.is_empty else counted
    # the sum is of the lengths counted (lf, and the openings inside the wall's box), never of the boxes drawn
    total = sum((float(w["lf"]) + float(w.get("opening_lf") or 0)) * 12 * ppi * (_band(w, ppi)[1] - _band(w, ppi)[0])
                for w in ws)
    return {"walls": len(ws), "sum_sf": round(total / sf, 2), "union_sf": round(union.area / sf, 2),
            "ratio": round(total / union.area, 4) if union.area else None,
            "missing_sf": round((union.area - counted.area) / sf, 2),
            "double_sf": round((total - counted.area) / sf, 2)}


def doubles(walls: Iterable[Dict[str, Any]], ppi: float, min_sf: float = 0.25) -> List[Dict[str, Any]]:
    """Every two counted walls whose boxes share more than min_sf: the stretch counted twice, named by both."""
    ws = [w for w in walls if w.get("from_pt") is not None and w.get("status") != "not_counted"]
    bs = [_box(w, ppi) for w in ws]
    sf = 144.0 * ppi * ppi
    out = []
    for i in range(len(ws)):
        for j in range(i + 1, len(ws)):
            if not bs[i].intersects(bs[j]):
                continue
            a = bs[i].intersection(bs[j]).area / sf
            if a > min_sf:
                out.append({"sf": round(a, 2), "walls": [(w["axis"], w.get("type"), w["lf"], w["thick_in"],
                                                           [round(z, 1) for z in _box(w, ppi).bounds]) for w in (ws[i], ws[j])],
                            "at": [round(z, 1) for z in bs[i].intersection(bs[j]).bounds]})
    return sorted(out, key=lambda d: -d["sf"])


#: A ROW'S LENGTH IS ITS DRAWN BOX (2026-12-23): a wall row's gross (lf + opening_lf) may differ from the length of its
#: drawn box (`rect`, along its axis) only by what the corner-square rule explains (corner_lf added, corner_trim_lf taken)
BOX_TOL_FT = 0.05


def box_gap_ft(payload: Dict[str, Any], ppi: float) -> float:
    """gross - drawn box - corner squares, in feet, of one wall row's payload (0.0 when nothing is unexplained)."""
    x0, y0, x1, y1 = payload["rect"]
    box = ((x1 - x0) if payload.get("axis") == "h" else (y1 - y0)) / ppi / 12
    gross = float(payload.get("lf") or 0) + float(payload.get("opening_lf") or 0)
    d = gross - box
    if d < 0:
        # a corner trim explains a row SHORTER than its box, up to its feet
        # (and what stands between two stretches of it and is no opening of its own: `gap_lf`, lib.plan_wall_gate)
        return min(0.0, d + float(payload.get("corner_trim_lf") or 0) + float(payload.get("gap_lf") or 0))
    # a corner square explains a row LONGER than its box, up to its feet; a square that is one of the row's own drawn
    # pieces lies inside the box and explains nothing - it is no offence either (the row is its box)
    return max(0.0, d - float(payload.get("corner_lf") or 0))


def box_offenders(rows: Iterable[Dict[str, Any]], ppi_of) -> List[Dict[str, Any]]:
    """Every wall row whose length its drawn box and the corner-square rule do not explain (BOX_TOL_FT). `ppi_of(row)` is
    the row's points per inch (None: not checked)."""
    out = []
    for r in rows:
        p = r.get("payload") or {}
        if p.get("kind") != "wall" or not p.get("rect") or p.get("lf") is None:
            continue
        ppi = ppi_of(r)
        if not ppi:
            continue
        d = box_gap_ft(p, ppi)
        if abs(d) > BOX_TOL_FT:
            out.append({"ft": round(d, 2), "page_id": r.get("page_id"), "axis": p.get("axis"), "status": r.get("status"),
                        "type": p.get("wall_type"), "lf": p.get("lf"), "opening_lf": p.get("opening_lf"),
                        "corner_lf": p.get("corner_lf"), "rect": [round(z, 1) for z in p["rect"]]})
    return sorted(out, key=lambda o: -abs(o["ft"]))
