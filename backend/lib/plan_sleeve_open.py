"""WHERE A FRAMING PLAN CROSSES THE FLOOR OUT: two lines from corner to corner of an upright rectangle say there is no slab in it (open to below, a stair,
a shaft). `crossed(page, ppi)` reads them; `said(...)` is the sentence for a sleeve that stands in one, or in the strip between two, where a hole in the
slab may have no slab to stand in. It is a doubt and never moves or drops a sleeve: the engineer's own opening is another thing (`slab_opening` rows)."""
from __future__ import annotations

import math
from collections import defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

#: the least side of a crossed area, real inches (a crossed box smaller than this is a column, a duct or a mark)
LEAST_IN = 24.0
#: how far the two diagonals' middles and lengths may differ (points)
OFF_PT = 2.0
#: a strip between two crossed areas is open floor too when each of them comes this near to the pipe (inches): a partition or a beam between them, no slab
STRIP_IN = 12.0

Rect = Tuple[float, float, float, float]


def crossed(page, ppi: Optional[float]) -> List[List[float]]:
    """[[x0, y0, x1, y1]] in the sheet's points."""
    if not ppi:
        return []
    least, lines = LEAST_IN * float(ppi), []
    for d in page.drawings:
        if d.get("filled"):
            continue
        for it in d["items"]:
            if it[0] == "l" and abs(it[1][0] - it[2][0]) >= least and abs(it[1][1] - it[2][1]) >= least:
                lines.append((*it[1], *it[2]))
    by: Dict[Tuple[int, int], List[int]] = defaultdict(list)
    mid = [((a + c) / 2, (b + e) / 2) for a, b, c, e in lines]
    for k, (x, y) in enumerate(mid):
        by[(int(x // OFF_PT), int(y // OFF_PT))].append(k)
    box = lambda v: (min(v[0], v[2]), min(v[1], v[3]), max(v[0], v[2]), max(v[1], v[3]))
    out: List[Rect] = []
    for k, (x, y) in enumerate(mid):
        rise = (lines[k][2] - lines[k][0]) * (lines[k][3] - lines[k][1])
        for i in (-1, 0, 1):
            for j in (-1, 0, 1):
                for n in by.get((int(x // OFF_PT) + i, int(y // OFF_PT) + j), ()):
                    if n <= k or rise * (lines[n][2] - lines[n][0]) * (lines[n][3] - lines[n][1]) >= 0:
                        continue
                    a, b = box(lines[k]), box(lines[n])
                    if max(abs(p - q) for p, q in zip(a, b)) <= OFF_PT and not any(max(abs(p - q) for p, q in zip(a, o)) <= OFF_PT for o in out):
                        out.append(a)
    return [[round(float(v), 2) for v in r] for r in sorted(out)]


def said(at: Sequence[float], areas: Sequence[Sequence[float]], sheet: str, ppi: float) -> Optional[str]:
    """`at` and `areas` ([x0, y0, x1, y1]) on one page."""
    x, y = at
    if any(a <= x <= c and b <= y <= d for a, b, c, d in areas):
        return f"{sheet} crosses the floor out as open where it stands: there may be no slab here to form a hole in"
    reach = STRIP_IN * ppi
    level = [(a, c) for a, b, c, d in areas if b <= y <= d]
    upright = [(b, d) for a, b, c, d in areas if a <= x <= c]
    for v, spans in ((x, level), (y, upright)):
        if any(0 <= v - hi <= reach for _lo, hi in spans) and any(0 <= lo - v <= reach for lo, _hi in spans):
            return f"{sheet} crosses the floor out as open on both sides of it: there may be no slab here to form a hole in"
    return None


__all__ = ["crossed", "said"]
