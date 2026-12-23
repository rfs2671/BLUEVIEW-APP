"""What became of every shape the concrete reader did not read (`settle_skips`). Pure: the reader's own rows in, no drawing,
no database, no clash input - the clash check and the takeoff read the same answer."""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Sequence

SAME, INSIDE, OUTSIDE, THIN, BIG, UNREAD = ("same_as_member", "inside_member", "outside_drawing", "too_thin", "too_big", "unread")
#: what the reader has SHOWN to be something else than a member: a note symbol, the end of a wall drawn below
NOTE, WALL_END = "note_symbol", "wall_end"
CLASSES = (SAME, INSIDE, OUTSIDE, THIN, BIG, NOTE, WALL_END, UNREAD)
#: the reader's `what` for them
SHOWN = {"note symbol": NOTE, "end of a hatched wall": WALL_END}
#: a shape with a side shorter than this is no member (a line, a strip); one with a side longer than LONG_IN is no column
THIN_IN = 6.0
LONG_IN = 60.0
#: a skipped shape and a member are the same concrete when the members cover this much of it
COVERED_SHARE = 0.8
TOL_PT = 1.5
GRID = 16


def _box(poly: Sequence[Sequence[float]]) -> List[float]:
    xs, ys = [p[0] for p in poly], [p[1] for p in poly]
    return [min(xs), min(ys), max(xs), max(ys)]


def _in_poly(x: float, y: float, poly) -> bool:
    hit = False
    n = len(poly)
    for i in range(n):
        ax, ay = poly[i]
        bx, by = poly[(i + 1) % n]
        if (ay > y) != (by > y) and x < ax + (y - ay) * (bx - ax) / (by - ay):
            hit = not hit
    return hit


def _near_edge(x: float, y: float, poly, tol: float) -> bool:
    n = len(poly)
    for i in range(n):
        ax, ay = poly[i]
        dx, dy = poly[(i + 1) % n][0] - ax, poly[(i + 1) % n][1] - ay
        t = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / max(dx * dx + dy * dy, 1e-9)))
        if (ax + t * dx - x) ** 2 + (ay + t * dy - y) ** 2 <= tol * tol:
            return True
    return False


def skip_shape(skip: Dict[str, Any]) -> Optional[List[List[float]]]:
    """The outline of one skipped entry: its drawn shape when the reader kept it, else its box."""
    if skip.get("shape"):
        return skip["shape"]
    b = skip.get("box")
    if not b:
        return None
    return [[b[0], b[1]], [b[2], b[1]], [b[2], b[3]], [b[0], b[3]]]


def _samples(shape) -> List[tuple]:
    x0, y0, x1, y1 = _box(shape)
    pts = [(x0 + (x1 - x0) * (i + 0.5) / GRID, y0 + (y1 - y0) * (j + 0.5) / GRID) for i in range(GRID) for j in range(GRID)]
    return [p for p in pts if _in_poly(p[0], p[1], shape)] or [((x0 + x1) / 2, (y0 + y1) / 2)]


def _iou(a, b) -> float:
    w = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    h = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    both = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - w * h
    return w * h / both if both > 0 else 0.0


def _class_of(skip: Dict[str, Any], solid: List[tuple], beams: List[List[float]], viewport) -> str:
    if skip.get("what") in SHOWN:
        return SHOWN[skip["what"]]
    shape = skip_shape(skip)
    if shape is None:
        return UNREAD
    box = _box(shape)
    near = [(p, b) for p, b in solid if not (b[2] < box[0] - TOL_PT or b[0] > box[2] + TOL_PT
                                             or b[3] < box[1] - TOL_PT or b[1] > box[3] + TOL_PT)]
    if any(_iou(box, b) >= COVERED_SHARE for _p, b in near) or any(_iou(box, b) >= COVERED_SHARE for b in beams):
        return SAME
    if any(all(_in_poly(x, y, p) or _near_edge(x, y, p, TOL_PT) for x, y in shape) for p, _b in near):
        return INSIDE
    if near:
        pts = _samples(shape)
        if sum(1 for x, y in pts if any(_in_poly(x, y, p) for p, _b in near)) >= COVERED_SHARE * len(pts):
            return SAME
    if viewport:
        cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        if not (viewport[0] <= cx <= viewport[2] and viewport[1] <= cy <= viewport[3]):
            return OUTSIDE
    size = skip.get("size_in")
    if size:
        if min(size) < THIN_IN:
            return THIN
        if max(size) > LONG_IN:
            return BIG
    return UNREAD


def settle_skips(members: Iterable[Dict[str, Any]], skips: Iterable[Dict[str, Any]],
                 viewport: Optional[Sequence[float]] = None) -> List[Dict[str, Any]]:
    """Every skipped entry, in order, with its one `class`:

      same_as_member    the members cover it (it is concrete already read; partly covered is NOT the same)
      inside_member     it stands wholly inside one member
      outside_drawing   its centre is off the drawing area (`viewport` [x0, y0, x1, y1]: the title strip is off it)
      too_thin          a side under THIN_IN inches
      too_big           a side over LONG_IN inches
      unread            anything else, and anything whose size or place is not known

    `members` are the reader's elements ({"element", "polygon"}) in the same coordinates as the skips. A beam accounts
    for a skip only when it is that very shape: a beam's polygon never swallows what is drawn inside it."""
    solid, beams = [], []
    for m in members:
        p = m.get("polygon")
        if not p:
            continue
        if m.get("element") == "beam":
            beams.append(_box(p))
        else:
            solid.append((p, _box(p)))
    return [dict(k, **{"class": _class_of(k, solid, beams, viewport)}) for k in skips]


__all__ = ["settle_skips", "skip_shape", "CLASSES", "SAME", "INSIDE", "OUTSIDE", "THIN", "BIG", "NOTE", "WALL_END", "UNREAD", "THIN_IN", "LONG_IN"]
