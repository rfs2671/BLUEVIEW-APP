"""THE SHAFTS A FLOOR PLAN NAMES AND CLOSES: an elevator's hoistway and a trash chute.

A shaft is proven on one sheet by two things together: the plan writes what it is (ELEVATOR, CHUTE) inside it, and walls stand on all four sides of that
word, close round it and of a shaft's size. A door leaves a gap in one side; the other three are walls from end to end. A lobby, a machine room or an open
corner is none. Two elevators in one hoistway are one shaft. What is cut out of a slab for it is decided where the floors are put on one another
(lib.plan_model3d_structure): a slab is open only where the floor under it and the floor on it both draw the shaft."""
from __future__ import annotations

import re
from typing import Any, Dict, List, Sequence, Tuple

ELEVATOR, CHUTE = "elevator", "trash chute"
_NAMES = ((re.compile(r"^(?:ELEVATORS?|ELEV\.?|HOISTWAY)$", re.I), ELEVATOR), (re.compile(r"^CHUTE$", re.I), CHUTE))
#: a word beside or under the name that makes it the name of something else
_NOT = re.compile(r"^(?:LOBBY|LOBBIES|MACHINE|MACH\.?|ROOM|RM\.?|CONTROL|VESTIBULE|VEST\.?|PIT|BULKHEAD|ACCESS|DOORS?|SECTION|DETAILS?|PLAN|FOR|INTAKE|PUMP|SUMP|EQUIPMENT)$", re.I)
#: the least and the greatest side of a shaft, and its greatest ground (ft, sq ft)
SIZE = {ELEVATOR: (4.5, 32.0, 420.0), CHUTE: (1.25, 6.0, 30.0)}
#: a door in the open side: no gap is wider (ft); the walls of that side together, and of each of the others
DOOR_FT, FRONT, SIDE = {ELEVATOR: 6.0, CHUTE: 2.5}, 0.4, 0.85
#: where two walls meet, the corner itself is often in neither of them: this much of a side may be open all the same (ft)
JOINT_FT = 0.5
#: two faces of a wall are on one line within this (ft)
SAME_FT = 0.2

Box = Tuple[float, float, float, float]


def names(words: Sequence[Sequence[Any]]) -> List[Tuple[str, float, float]]:
    """[(what, x, y)] of the words of a page that name a shaft. `words`: (text, x0, y0, x1, y1, ...)."""
    out = []
    for w in words:
        text = str(w[0]).strip(" #:,-\"'")
        what = next((n for rx, n in _NAMES if rx.match(text)), None)
        if what is None:
            continue
        x0, y0, x1, y1 = (float(v) for v in w[1:5])
        tall = max(min(x1 - x0, y1 - y0), 1e-6)
        near = [o for o in words if o is not w and _NOT.match(str(o[0]).strip(" #:,-\"'")) and float(o[1]) < x1 + 1.5 * tall and float(o[3]) > x0 - 1.5 * tall
                and float(o[2]) < y1 + 1.5 * tall and float(o[4]) > y0 - 1.5 * tall]
        if not near:
            out.append((what, (x0 + x1) / 2.0, (y0 + y1) / 2.0))
    return out


def _covered(runs: Sequence[Tuple[float, float]], a: float, b: float) -> Tuple[float, float]:
    """(how much of a..b the runs cover, the widest gap they leave)."""
    got, gap, at = 0.0, 0.0, a
    for p, q in sorted(runs):
        p, q = max(p, a), min(q, b)
        if q <= at or q <= p:
            continue
        gap = max(gap, p - at)
        got += q - max(p, at)
        at = q
    return got, max(gap, b - at)


def closed_box(what: str, x: float, y: float, walls: Sequence[Box], ppf: float) -> Any:
    """The smallest box round a point that walls close on all four sides, or None. The walls are (x0, y0, x1, y1), upright and level."""
    least, most, ground = (SIZE[what][0] * ppf, SIZE[what][1] * ppf, SIZE[what][2] * ppf * ppf)
    near = [(min(a, c), min(b, d), max(a, c), max(b, d)) for a, b, c, d in walls]
    near = [w for w in near if w[0] < x + most and w[2] > x - most and w[1] < y + most and w[3] > y - most]
    if any(w[0] < x < w[2] and w[1] < y < w[3] for w in near):
        return None
    same = SAME_FT * ppf
    # no wall stands inside the box, so it ends at the latest where the first wall is met on each of the four ways from the word
    ends = [max([w[2] for w in near if w[2] <= x and w[1] < y < w[3]], default=x - most), min([w[0] for w in near if w[0] >= x and w[1] < y < w[3]], default=x + most),
            max([w[3] for w in near if w[3] <= y and w[0] < x < w[2]], default=y - most), min([w[1] for w in near if w[1] >= y and w[0] < x < w[2]], default=y + most)]

    def faces(k: int, a: float, b: float) -> List[float]:
        """The faces of walls that look at the word and stand no further than the first wall, one for each line."""
        out: List[float] = []
        for v in sorted({w[k] for w in near if a - 1e-6 <= w[k] <= b + 1e-6}, key=lambda v: abs(v - (x if k in (0, 2) else y))):
            if all(abs(v - o) > same / 2 for o in out):
                out.append(v)
        return out

    def side(k: int, v: float, a: float, b: float) -> Tuple[float, float]:
        """(the share of the side of the box at `v`, from a to b, that walls with a face on it cover; the widest gap). `k`: which edge of a wall looks into the box."""
        o = 1 if k in (0, 2) else 0
        got, gap = _covered(by_face[(k, v)], a, b) if (k, v) in by_face else _covered(by_face.setdefault((k, v), [(w[o], w[o + 2]) for w in near if abs(w[k] - v) <= same]), a, b)
        return 1.0 if b - a - got <= JOINT_FT * ppf else got / (b - a), gap
    by_face: Dict[Tuple[int, float], List[Tuple[float, float]]] = {}
    left, right, up, down = faces(2, ends[0], x), faces(0, x, ends[1]), faces(3, ends[2], y), faces(1, y, ends[3])
    door = DOOR_FT[what] * ppf
    best = None
    for x0 in left:
        for x1 in right:
            if not least <= x1 - x0 <= most:
                continue
            shut = lambda k, vs: [(v, got) for v in vs for got, gap in (side(k, v, x0, x1),) if got >= FRONT and gap <= door]          # noqa: E731
            tops, floors = shut(3, up), shut(1, down)
            for y0, top in tops:
                for y1, low in floors:
                    size = (x1 - x0) * (y1 - y0)
                    if not least <= y1 - y0 <= most or size > ground or best and size >= best[0]:
                        continue
                    (l_, g0), (r_, g1) = side(2, x0, y0, y1), side(0, x1, y0, y1)
                    part = sorted((top, low, l_, r_))
                    if part[0] < FRONT or part[1] < SIDE or max(g0, g1) > door:
                        continue
                    # a wall that stands in it cuts it in two (a car's own rail or a thin divider is no wall of the plan)
                    if any(min(w[2], x1) - max(w[0], x0) > same and min(w[3], y1) - max(w[1], y0) > same for w in near):
                        continue
                    best = (size, (x0, y0, x1, y1))
    return best[1] if best else None


def shafts(words: Sequence[Sequence[Any]], walls: Sequence[Box], ppf: float) -> List[Dict[str, Any]]:
    """[{"what", "box"}] of one page, in its own points."""
    out: List[Dict[str, Any]] = []
    for what, x, y in names(words):
        box = closed_box(what, x, y, walls, ppf)
        if box and not any(o["what"] == what and _alike(o["box"], box) > 0.5 for o in out):
            out.append({"what": what, "box": [round(v, 2) for v in box]})
    return out


def _alike(a: Sequence[float], b: Sequence[float]) -> float:
    """How much of the smaller of two boxes lies in the other."""
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    least = min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1]))
    return w * h / least if w > 0 and h > 0 and least > 0 else 0.0


alike = _alike
