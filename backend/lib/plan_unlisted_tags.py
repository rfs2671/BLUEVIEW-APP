"""A TAG THE DOOR SCHEDULE DOES NOT LIST, COUNTED FROM THE PLANS (operator, 2026-12-21).

Baily 3846: the plans tag a door S18 (2, 7, 7, 10 and 10 on A-101..A-105, and A-105 serves floors 5, 6 and 7: 56 doors),
a tag drawn exactly like the scheduled S36 and S24, but the door schedule (A-402) has no S18. Leaving them out of the
takeoff is not acceptable, and counting them as if the schedule listed them is not honest. The count is its OWN row, and
the schedule's silence is said beside it.

A page's unlisted mark is PROVEN only when ALL of these hold:

  1  the mark has the shape of the schedule's tags on that sheet (the pass's own orphan test: same letters, same shape
     as a proven tag) - never the shape of a wall type or a note;
  2  EVERY place the text layer prints it on the page (a word, or a letter word beside a digit word, not in a note) is
     proven the way a covered tag is (lib.plan_covered_tags): part of the tag outline visible, or its cover named, and
     exactly ONE drawn door of the printed width belongs to it, and no other place claims that door;
  3  a size is printed beside that door, and it is the same size at every place of the page and, in the takeoff, on every
     sheet of the set - one size, or the mark is not counted.

If any one place fails, nothing of the mark is counted on that page and the caller keeps the refusal it has always
written. The schedule is not asked for a size: there is none. The size comes from the drawing, and it is said so.

Pure: reads a page, writes nothing.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

from lib import plan_covered_tags as pcov
from lib import plan_tag_symbols as pts

BASIS = "counted from the plans: each tag proven by its drawn door and the size printed beside it"
#: a printed size is looked for within this many inches of the tag (paper points / scale)
NEAR_IN = 90.0


def prove_page(page, symbols: Sequence[Dict[str, Any]], marks: Sequence[str],
               sizes: Dict[str, Tuple[float, float]], *, boxes=None, cover_of=None) -> Dict[str, Dict[str, Any]]:
    """{mark: {"printed": n, "proven": n, "size": (w, h) | None, "places": [(x, y, box)], "why": str | None}}. A mark
    is counted (`why` is None) only when every printed place is proven and the printed sizes are one size.
    `symbols`: the page's symbols that stand for tags (read ones; used for the outline's size and the doors already
    spent on scheduled tags). `sizes`: the schedule's sizes of the LISTED tags."""
    if boxes is None:
        boxes, _n = pts.word_frame(page)
    out: Dict[str, Dict[str, Any]] = {}
    if not boxes or not marks:
        return {m: {"printed": 0, "proven": 0, "size": None, "places": [], "why": "the page has no readable text"}
                for m in marks}
    ppi = pcov.page_ppi(boxes)
    from lib import plan_doors as PD
    want = {m: [] for m in marks}
    for t, ws in pts.printed_places(page, list(marks), tables=True).items():
        want[t] = list(ws)
    if not ppi:
        return {m: {"printed": len(want[m]), "proven": 0, "size": None, "places": [],
                    "why": "the plan prints no single scale"} for m in marks}
    leaves = PD.leaf_pairs(page.drawings, ppi)
    labels = PD.opening_size_labels(boxes)

    def size_of(_t, x, y):
        """The size of the label printed NEAREST the tag, when no label of another size is anywhere near as close (an
        18" leaf is also the half of a 36" folding door: the neighbouring tag's label must not decide it), and exactly
        one drawn door of that width is near."""
        ds = sorted((math.hypot(lx - x, ly - y), (w, h)) for lx, ly, w, h in labels)
        ds = [(d, sz) for d, sz in ds if d <= NEAR_IN * ppi]
        if not ds:
            return None
        d0, sz0 = ds[0]
        other = next((d for d, sz in ds if sz != sz0), None)
        if other is not None and other < max(2.0 * d0, d0 + 8.0):
            return None
        return sz0 if len(pcov._door_of(leaves, x, y, sz0[0], ppi)[0]) == 1 else None

    res = pcov.prove(page, list(symbols), {m: w for m, w in want.items() if w}, dict(sizes), boxes=boxes, ppi=ppi,
                     cover_of=cover_of, size_of=size_of)
    for m in marks:
        n = len(want[m])
        mine = [s for s in res["symbols"] if s["text"] == m]
        sz = {tuple(s["printed_size"]) for s in mine}
        why = None
        if not n:
            why = "the text layer prints it nowhere on this page"
        elif len(mine) != n:
            bad = [v for (t, _x, _y), v in res["refused"].items() if t == m]
            why = f"{n - len(mine)} of {n} printed places could not be proven ({bad[0] if bad else 'no reason given'})"
        elif len(sz) != 1:
            why = "the printed sizes beside its doors are not one size"
        out[m] = {"printed": n, "proven": len(mine), "size": next(iter(sz)) if len(sz) == 1 and not why else None,
                  "places": [(s["x"], s["y"], tuple(s["box"])) for s in mine] if not why else [], "why": why}
    return out
