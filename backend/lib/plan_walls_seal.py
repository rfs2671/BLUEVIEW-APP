"""Evidence that a wall line continues across a gap, for the room-area test only.

A drawn door, a cased opening and a drawn window each stand in a gap between two
wall ends that are in line. plan_doors reads them from the drawing (leaf, hinge,
swing, sash lines) - evidence the wall line runs on through the gap. The room a
wall bounds is measured with those gaps closed.

  A SEAL IS A BRIDGE FOR THE AREA TEST AND NOTHING ELSE. It adds no wall length,
  makes no wall row, and proves no wall itself: a wall is proven only if the
  rooms it borders, closed this way, still measure their PRINTED areas to 2%.
  A gap with nothing drawn in it (an open kitchen, a corridor mouth) is not
  sealed here. Pure of the database and of R2.
"""
from __future__ import annotations

from typing import Any, Dict, List, Sequence, Tuple

#: a seal is never wider than this (inches): a gap wider than any door or window is not one
SEAL_MAX_IN = 130.0
#: what is sealed: windows only. A doorway is already bridged where two wall ends face it, and sealing doors too turned 3 matched rooms on 4-7 FLOOR into disagreeing ones (measured)
SEAL_KINDS = ("window",)


def _snap(item: Dict[str, Any], rects: Sequence[Sequence[float]]) -> None:
    """Lay the seal on the line of the wall it closes: the wall pieces whose ends stand at the gap's two ends, in
    line with it, give the line and the thickness (a window's own frame line lies off the wall's centre)."""
    ax = item["axis"]
    best = None
    for r in rects:
        wide = (r[2] - r[0]) >= (r[3] - r[1])
        if (ax == "h") != wide:
            continue
        lo, hi, c0, c1 = (r[0], r[2], r[1], r[3]) if ax == "h" else (r[1], r[3], r[0], r[2])
        t = c1 - c0
        if abs((c0 + c1) / 2 - item["c"]) > max(2.0 * t, 20.0):
            continue
        if min(abs(hi - item["a0"]), abs(lo - item["a1"])) <= 4.0:
            d = abs((c0 + c1) / 2 - item["c"])
            if best is None or d < best[0]:
                best = (d, (c0 + c1) / 2, t)
    if best is not None:
        item["c"], item["t"] = best[1], best[2]


def _seg(item: Dict[str, Any]):
    a0, a1, c, t = float(item["a0"]), float(item["a1"]), float(item["c"]), float(item["t"])
    return (((a0, c), (a1, c), t) if item["axis"] == "h" else ((c, a0), (c, a1), t))


def _find(drawings, wall_rects, ppi, labels):
    from lib import plan_doors as PD
    return PD.find_doors(drawings, wall_rects, ppi, labels, None)


def seal_segments(drawings: Sequence[dict], wall_rects: Sequence[Sequence[float]], ppi: float,
                  labels: Sequence[tuple] = ()) -> Dict[str, Any]:
    """{"segments": [((x0,y0),(x1,y1),width_pt)], "items": [{kind, axis, c, a0, a1, width_in}]}.
    Only doors, openings and windows found in the PAGE'S OWN axes (a skewed wing is left to its own frame)."""
    try:
        got = _find(drawings, wall_rects, ppi, labels)
    except Exception:           # a page plan_doors cannot read is simply not sealed
        return {"segments": [], "items": []}
    items: List[Dict[str, Any]] = []
    for kind, key in (("door", "doors"), ("opening", "openings"), ("window", "windows")):
        if kind not in SEAL_KINDS:
            continue
        for d in got.get(key) or []:
            if d.get("frame_deg", 0.0):
                continue
            if not all(k in d for k in ("axis", "c", "a0", "a1", "t")):
                continue
            width_in = abs(float(d["a1"]) - float(d["a0"])) / ppi
            if width_in > SEAL_MAX_IN or width_in <= 0:
                continue
            items.append({"kind": kind, "axis": d["axis"], "c": float(d["c"]), "a0": float(d["a0"]),
                          "a1": float(d["a1"]), "t": float(d["t"]), "width_in": round(width_in, 1)})
    for i in items:
        _snap(i, wall_rects)
    return {"segments": [_seg(i) for i in items], "items": items}
