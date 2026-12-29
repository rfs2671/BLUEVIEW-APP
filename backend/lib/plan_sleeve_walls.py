"""THE ARCHITECT'S WALLS AND DOORS BESIDE A SUGGESTED HOLE (lib.plan_sleeve_spread): a pipe that the plan draws in a wall goes up in that wall, and one drawn in
a shaft goes up in that shaft. A suggested place in a door opening, out of its wall, in a wall the plan draws it clear of, or past a wall is not offered.

    of_pages(wall_rows, door_rows)      {page id: Page} of what the reading kept (plan_walls rows, plan_model3d.RECORD_DOORS rows)
    in_the_way(old, new, page, ppi)     why the new place is not offered; None when nothing of the architect's plan speaks against it

The new place is held against the DRAWN one on the same sheet, so the error of the line-up is in both and what is compared is the step between them. A page whose
walls were not read has no Page: its suggestion says that the walls were not held against.

Pure: rows in, a reason out."""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union

#: the share of a pipe that may come out of its wall, or into one, before the step counts as that: rounded edges of the drawing
SHARE = 0.05
#: a pipe with this share of it in the walls is drawn in a wall
IN_WALL = 0.5
#: a distance that shrinks by no more than this is rounding (inches)
ROUNDING_IN = 0.01
#: half the width of a pipe whose size and hole are both without a round measure (a square opening): its middle is what is looked at (inches)
LEAST_IN = 0.5
_WORD = {"doors": "a door opening", "openings": "an opening in a wall", "windows": "a window"}


class Page:
    """The walls and the openings of one architect's plan."""

    def __init__(self, walls: Sequence[Polygon], gaps: Sequence[Tuple[str, Polygon]]):
        self.walls, self.gaps = unary_union(list(walls)), list(gaps)


def _solid(p: dict) -> List[Polygon]:
    """The outlines of one wall row; a slanted wall is its own outline, not the box about it."""
    if p.get("quads"):
        return [Polygon(q) for q in p["quads"]]
    boxes = p.get("pieces") or ([p["rect"]] if p.get("rect") else [])
    return [Polygon([(x0, y0), (x1, y0), (x1, y1), (x0, y1)]) for x0, y0, x1, y1 in (b[:4] for b in boxes)]


def of_pages(wall_rows: Any, door_rows: Any) -> Dict[str, Page]:
    from lib.plan_structure_vs_arch import _door_geometry
    walls: Dict[str, List[Polygon]] = {}
    gaps: Dict[str, List[Tuple[str, Polygon]]] = {}
    for r in wall_rows or ():
        p = r.get("payload") or {}
        if p.get("kind") == "wall":
            walls.setdefault(str(r.get("page_id")), []).extend(q for q in _solid(p) if q.is_valid and q.area > 0)
    for r in door_rows or ():
        ppi = float(r.get("pt_per_ft") or 0.0) / 12.0
        for kind, word in _WORD.items() if ppi else ():
            for d in r.get(kind) or ():
                if isinstance(d, dict) and not any(d.get(k) is None for k in ("axis", "a0", "a1", "c")):
                    gaps.setdefault(str(r.get("page_id")), []).append((word, Polygon(_door_geometry(dict(d, kind="opening"), ppi)[0])))
    return {k: Page(v, gaps.get(k, ())) for k, v in walls.items() if v}


def _pipe(h: Any, ppi: float) -> Polygon:
    """The pipe itself, not its hole: a hole wider than its wall is no pipe out of it."""
    d = (h.row.get("pipe_size") or {}).get("inches")
    known = [r for r in (float(d) / 2 if d else 0.0, float(h.r or 0.0)) if r > 0]
    return Point(h.at).buffer((min(known) if known else LEAST_IN) * ppi)


def in_the_way(old: Any, new: Any, page: Optional[Page], ppi: float) -> Optional[str]:
    if page is None or float(np.hypot(*(np.array(new.at) - np.array(old.at)))) <= ROUNDING_IN * ppi:
        return None
    way = LineString([old.at, new.at])
    for word, q in page.gaps:
        gap, was = Point(new.at).distance(q) / ppi - new.r, Point(old.at).distance(q) / ppi - old.r
        if gap <= 0 or gap <= new.tol and gap < was - ROUNDING_IN:
            return f"sleeve {new.no} would stand in {word} on the architect's plan or at its edge"
        if way.intersects(q):
            return f"sleeve {new.no} would stand on the other side of {word} on the architect's plan"
    was, now = (p.intersection(page.walls).area / p.area for p in (_pipe(old, ppi), _pipe(new, ppi)))
    if was >= IN_WALL:
        if now < was - SHARE:
            return f"sleeve {new.no} would come out of its wall as that was read on the architect's plan"
        if way.difference(page.walls.buffer(ROUNDING_IN * ppi)).length > ROUNDING_IN * ppi and way.length > 0 and page.walls.covers(Point(old.at)):
            return f"sleeve {new.no} would stand past the end of the wall the architect's plan draws it in"
        return None
    if now > was + SHARE:
        return f"sleeve {new.no} would come into a wall of the architect's plan that it is drawn clear of"
    if not page.walls.covers(Point(old.at)) and way.intersects(page.walls):
        return f"sleeve {new.no} would stand on the other side of a wall of the architect's plan"
    return None


def words(held: bool) -> str:
    """What the notes of a sheet with moved holes say of it."""
    if held:
        return ("They were also held against the walls, doors and windows read on the architect's plan. A wall that was not read there, and the reinforcing, were not looked at: "
                "see that each pipe still goes up in its wall.")
    return "They were not held against the architect's walls or the reinforcing: see that each pipe still goes up in its wall."
