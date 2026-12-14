"""A door symbol no tag names (rulings 137 and 152): what the drawing PRINTS
about it, and the one schedule type it can be bound to, if exactly one.

The glyph pass leaves a door symbol with no tag beside it UNREAD, and an
unread symbol refuses its family's floor and building figures
(lib.plan_openings, "A SYMBOL NO TAG NAMES"). This module reads only what the
symbol itself draws - the leaf's swing arc and the open leaf - and matches it against the door schedule's PRINTED sizes:

  * the leaf's length is read in feet only on a viewport whose scale is
    VERIFIED (lib.plan_scale: a printed scale note the sheet's own dimensions
    back). A sheet with no printed scale (the gas-change roof) gives no feet:
    every type stays a candidate.
  * a schedule type has a printed width only where its panel prints a
    "SIZE <w> X <h>" cell. A type with no such cell cannot be EXCLUDED.
  * a symbol binds to a type only when that type is the ONLY candidate. Two
    or more candidates, or none, leave it unbound and LISTED, with the reason
    and everything read (width, swing, hinge side).

Nothing is inherited from another sheet, and no tag is guessed. Pure: no
database, no model.
"""
from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

#: a drawn leaf is compared with a printed width. MEASURED on 588 Boyland's
#: tagged 3'-0" doors (A, B, E on the owner's A-100.00): the arc radius reads
#: 36, 34 and 32 in, so a leaf may read this far under, and 1 in over, the
#: printed width.
LEAF_BELOW_IN = 5.0
LEAF_ABOVE_IN = 1.0
#: an arc is a quarter circle when its two extents agree within this share
ARC_SQUARE = 0.06

_FT_IN = re.compile(r"""(\d+)\s*'\s*-?\s*(\d+(?:\.\d+)?)?\s*"?""")
_SIZE = re.compile(r"""^\s*(\d+\s*'\s*-?\s*\d*(?:\.\d+)?\s*"?)\s*[Xx]\s*(\d+\s*'\s*-?\s*\d*(?:\.\d+)?\s*"?)\s*$""")


def feet_inches(text: str) -> Optional[float]:
    """3'-0" -> 36.0 (inches); None when it is not a feet-and-inches figure."""
    m = _FT_IN.fullmatch((text or "").strip())
    if not m:
        return None
    return int(m.group(1)) * 12.0 + float(m.group(2) or 0.0)


def schedule_widths(schedule: Dict[str, Any], tags: Sequence[str]) -> Dict[str, Optional[float]]:
    """{tag: printed width in inches, or None} for an ELEVATION-STYLE door
    schedule (a panel per type, headed "NUMBER <tag>", the panel's cells in
    the two columns of its head). Only a cell pair "SIZE" / "<w> X <h>" in a
    panel's own columns is a printed width; anything else is None."""
    cols = schedule.get("columns") or []
    heads = [(c.get("header") if isinstance(c, dict) else c) for c in cols]
    panel_col: Dict[str, int] = {}
    for i, h in enumerate(heads):
        m = re.match(r"^\s*(?:NUMBER\s+([A-Z]{1,2}\d{0,2})|([A-Z]{1,2}\d{0,2})\s+NUMBER)\s*$",
                     str(h or "").upper())
        if m:
            panel_col[m.group(1) or m.group(2)] = i
    out: Dict[str, Optional[float]] = {t: None for t in tags}
    for tag, i in panel_col.items():
        if tag not in out:
            continue
        found = set()
        for row in schedule.get("rows") or []:
            row = list(row or [])
            if i + 1 < len(row) and str(row[i]).strip().upper() == "SIZE":
                m = _SIZE.match(str(row[i + 1]))
                w = feet_inches(m.group(1)) if m else None
                if w is not None:
                    found.add(w)
        if len(found) == 1:
            out[tag] = found.pop()
    return out


def read_symbol(objs: Sequence[Dict[str, Any]], box: Sequence[float]) -> Optional[Dict[str, Any]]:
    """What the symbol in `box` draws: the leaf's swing-arc radius (the leaf's
    length), the hinge corner, the side the leaf swings to and the end of the
    closed leaf (page directions, y down the page = south). `objs` are the
    page's door objects ({"points": [(x, y), ...]}). None unless the box holds
    exactly one quarter-circle arc and exactly one thin open-leaf rectangle
    ending on it."""
    pad = 3.0
    inside = []
    for o in objs:
        pts = o.get("points") or []
        if not pts:
            continue
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        if (min(xs) >= box[0] - pad and max(xs) <= box[2] + pad
                and min(ys) >= box[1] - pad and max(ys) <= box[3] + pad):
            inside.append((min(xs), min(ys), max(xs), max(ys), pts))
    arcs = [b for b in inside if len(b[4]) == 4]
    rects = [b for b in inside if len(b[4]) == 5]
    if len(arcs) != 1:
        return None
    x0, y0, x1, y1, pts = arcs[0]
    dx, dy = x1 - x0, y1 - y0
    if max(dx, dy) <= 0 or abs(dx - dy) / max(dx, dy) > ARC_SQUARE:
        return None
    radius = (dx + dy) / 2.0
    p0, p3 = pts[0], pts[3]
    corners = [(p0[0], p3[1]), (p3[0], p0[1])]
    thin = [b for b in rects if min(b[2] - b[0], b[3] - b[1]) < 0.25 * radius
            and max(b[2] - b[0], b[3] - b[1]) > 0.8 * radius]
    if len(thin) != 1:
        return None
    t = thin[0]

    def gap(c):
        return math.hypot(max(t[0] - c[0], 0, c[0] - t[2]), max(t[1] - c[1], 0, c[1] - t[3]))

    g = [gap(c) for c in corners]
    if min(g) > 6.0 or abs(g[0] - g[1]) < 1.0:
        return None
    k = 0 if g[0] < g[1] else 1
    hinge, tip, closed = corners[k], (p0 if k == 0 else p3), (p3 if k == 0 else p0)
    swing = ("east" if tip[0] > hinge[0] else "west") if abs(tip[0] - hinge[0]) > abs(tip[1] - hinge[1]) \
        else ("south" if tip[1] > hinge[1] else "north")
    along = ("east" if closed[0] > hinge[0] else "west") if abs(closed[0] - hinge[0]) > abs(closed[1] - hinge[1]) \
        else ("south" if closed[1] > hinge[1] else "north")
    return {"leaf_radius_pt": round(radius, 2), "hinge_at": [round(hinge[0], 1), round(hinge[1], 1)],
            "swing_toward": swing, "closed_leaf_runs": along}


def candidates(read: Optional[Dict[str, Any]], pt_per_in: Optional[float],
               widths: Dict[str, Optional[float]]) -> Tuple[List[str], str]:
    """(types still possible, why). An unreadable symbol or an unverified
    scale leaves every type possible; a type with no printed width is never
    excluded."""
    allt = sorted(widths)
    if read is None:
        return allt, "the symbol does not draw one leaf and its swing arc"
    if not pt_per_in:
        return allt, "no printed scale on this viewport: the leaf cannot be read in feet"
    leaf_in = read["leaf_radius_pt"] / pt_per_in
    keep = [t for t in allt if widths[t] is None
            or -LEAF_BELOW_IN <= leaf_in - widths[t] <= LEAF_ABOVE_IN]
    return keep, f"leaf {leaf_in:.1f} in against the schedule's printed widths"


def unique_type(read, pt_per_in, widths) -> Tuple[Optional[str], List[str], str]:
    """(the type, candidates, why): the type only when exactly one remains."""
    keep, why = candidates(read, pt_per_in, widths)
    return (keep[0] if len(keep) == 1 else None), keep, why
