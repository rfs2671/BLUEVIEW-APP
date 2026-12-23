"""A structural mark printed on a plan with no member of its own is an unread member, never nothing.

A plan prints a mark (CB-8, SW-1A, B-3, C-12) beside every member it means. `census` takes every mark-shaped read of a plan,
keeps the families that are shown to be member marks (one of the family is tied to a member that was read, or the family is in a
schedule of the set: no list of prefixes), and says which marks are tied and which are not. An untied mark is a member the reader
did not read, named in the coverage."""
from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

#: a mark stands this close to the member it names (from the middle of the lettering to the member's outline)
TIE_IN = 30.0

_MARK = re.compile(r"^([A-Z]{1,3})\s*-?\s*0*(\d{1,3})([A-Z]?)$")


def parse_mark(text: str) -> Optional[Tuple[str, str]]:
    """("CB", "CB-8") for a mark-shaped text ("CB-08", "CB 8"), else None."""
    m = _MARK.match(str(text or "").strip().upper())
    if not m or m.group(2) == "0":
        return None
    return m.group(1), f"{m.group(1)}-{int(m.group(2))}{m.group(3)}"


def _dist_to(poly: Sequence[Sequence[float]], x: float, y: float) -> float:
    pts = list(poly)
    inside, best = False, float("inf")
    for (ax, ay), (bx, by) in zip(pts, pts[1:] + pts[:1]):
        if (ay > y) != (by > y) and x < ax + (y - ay) * (bx - ax) / (by - ay):
            inside = not inside
        dx, dy = bx - ax, by - ay
        t = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy or 1.0)))
        best = min(best, math.hypot(ax + t * dx - x, ay + t * dy - y))
    return 0.0 if inside else best


def census(marks: Sequence[dict], elements: Sequence[dict], ppi: Optional[float], scheduled: Sequence[str] = ()) -> Dict[str, Any]:
    """{"printed", "tied": [...], "untied": [...]}. `marks` are {"text", "x", "y"} in the elements' own page points;
    `scheduled` are marks the set's schedules list. A member answers to one mark: the nearest marks take the members first."""
    found: List[dict] = []
    for m in marks:
        p = parse_mark(m.get("text"))
        if not p or any(f["mark"] == p[1] and math.hypot(f["x"] - m["x"], f["y"] - m["y"]) < 6.0 for f in found):
            continue
        found.append({"family": p[0], "mark": p[1], "x": float(m["x"]), "y": float(m["y"])})
    reach = TIE_IN * ppi if ppi else 0.0
    pairs = sorted((_dist_to(e["polygon"], f["x"], f["y"]), i, j)
                   for i, f in enumerate(found) for j, e in enumerate(elements) if e.get("element") != "slab_opening")
    tied_marks, taken = set(), set()
    for d, i, j in pairs:
        if d <= reach and i not in tied_marks and j not in taken:
            tied_marks.add(i)
            taken.add(j)
    families = {found[i]["family"] for i in tied_marks}
    families |= {p[0] for p in (parse_mark(s) for s in scheduled) if p}
    kept = [(i, f) for i, f in enumerate(found) if f["family"] in families]
    return {"printed": len(kept), "tied": [f for i, f in kept if i in tied_marks],
            "untied": [f for i, f in kept if i not in tied_marks]}
