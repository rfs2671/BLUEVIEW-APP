"""WHICH WAY A STAIR GOES UP, FROM WHAT THE PLAN PRINTS BESIDE IT. Pure: rows and lines in, a direction or None out.

A floor plan writes the word at the foot of the travel: "UP" stands where a person on THIS floor steps onto the stair to
the floor above, "DN" where they step onto the stair to the floor below; the arrow runs from the word along the stair. So

    the stair from floor A up to floor B  goes up FROM the end where A's plan prints UP,
                                          and up TO the end where B's plan prints DN

DN on A's plan and UP on B's plan speak of other storeys and are not used here.

PROVEN means one of
  the place of the word   it stands off, or in the last END_PART of, one end of its flight, and within the flight's width
  the arrow               an arrowhead lies on the flight and points along it (its own shape says which way), and every
                          arrowhead on that flight points the same way
and no other word or arrow on either plan says the opposite. A word in the middle of a flight with no arrow, a word at its
side, or two that disagree prove nothing: None, and the walk says that the way up was not read.
"""
from __future__ import annotations

import math
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

#: a word this far along the flight from an end (a part of the run) stands at that end
END_PART = 0.2
#: and no farther off that end than this part of the flight's width (a landing), nor off its side than SIDE_PART
OFF_PART = 1.6
SIDE_PART = 0.25
#: an arrowhead that points along a flight: the cosine of the angle between them
ALONG = 0.96


def read_heads(drawings: Iterable[dict]) -> List[Tuple[float, float, float, float]]:
    """(x, y, dx, dy) of every arrowhead: a small three-cornered path longer than it is wide. (dx, dy) is where it points: from the
    middle of its short side to the corner opposite. A triangle with no one short side points nowhere and is left out."""
    out = []
    for d in drawings:
        its = d.get("items") or []
        if not (3 <= len(its) <= 4) or any(i[0] != "l" for i in its):
            continue
        x0, y0, x1, y1 = d["rect"]
        if max(x1 - x0, y1 - y0) > 16.0 or max(x1 - x0, y1 - y0) < 1.5:
            continue
        pts = sorted({(round(p[0], 1), round(p[1], 1)) for i in its for p in (i[1], i[2])})
        if len(pts) != 3:
            continue
        sides = sorted((math.dist(pts[a], pts[b]), 3 - a - b) for a, b in ((0, 1), (0, 2), (1, 2)))
        base, tip = sides[0][0], pts[sides[0][1]]
        if base < 0.4 or base > 0.8 * sides[1][0] or abs(sides[1][0] - sides[2][0]) > 0.15 * sides[2][0]:
            continue
        q = [p for p in pts if p != tip]
        mx, my = (q[0][0] + q[1][0]) / 2.0, (q[0][1] + q[1][1]) / 2.0
        ln = math.hypot(tip[0] - mx, tip[1] - my)
        out.append(((mx + tip[0]) / 2.0, (my + tip[1]) / 2.0, (tip[0] - mx) / ln, (tip[1] - my) / ln))
    return out


def travel(flight: Dict[str, Any], heads: Sequence[tuple]) -> Optional[List[int]]:
    """[dx, dy] the one way every arrowhead on a flight points along it, or None. The flight as plan_stairs.find_flights gives it."""
    x0, y0, x1, y1 = flight["rect"]
    run = (1, 0) if flight["axis"] == "v" else (0, 1)          # tread lines that stand are climbed along x
    slack = 0.1 * ((x1 - x0) * run[0] + (y1 - y0) * run[1])
    ways = set()
    for x, y, dx, dy in heads:
        if not (x0 - slack * run[0] <= x <= x1 + slack * run[0] and y0 - slack * run[1] <= y <= y1 + slack * run[1]):
            continue
        c = dx * run[0] + dy * run[1]
        if abs(c) >= ALONG:
            ways.add(1 if c > 0 else -1)
    if len(ways) != 1:
        return None
    k = ways.pop()
    return [run[0] * k, run[1] * k]


def say_travel(stairs: Sequence[dict], heads: Sequence[tuple]) -> None:
    """Writes `travel` on every UP or DN whose flight's arrowheads say it. A flight with both words has an arrow for each, and which arrow
    is whose is not read: the place of the words is all it says."""
    for s in stairs:
        flights = s.get("flights") or []
        own: Dict[int, List[dict]] = {}
        for lb in s.get("directions") or []:
            if flights:
                own.setdefault(min(range(len(flights)), key=lambda i: _off(flights[i]["rect"], lb["x"], lb["y"])), []).append(lb)
        for k, words in own.items():
            t = travel(flights[k], heads) if len({lb["direction"] for lb in words}) == 1 else None
            for lb in words:
                if t:
                    lb["travel"] = t


def placed(labels: Sequence[dict], dx: float, dy: float) -> List[dict]:
    """The words of a row moved with its outline onto the building."""
    return [dict(lb, x=lb["x"] - dx, y=lb["y"] - dy) for lb in labels or [] if lb.get("x") is not None and lb.get("y") is not None]


def _run_of(rect: Sequence[float], treads: Sequence[Sequence[float]]) -> Optional[Tuple[int, int]]:
    """(1, 0) for a flight climbed along x, (0, 1) along y: across the tread lines that lie in it."""
    x = y = 0
    for ax, ay, bx, by in treads or []:
        cx, cy = (ax + bx) / 2.0, (ay + by) / 2.0
        if rect[0] - 1.0 <= cx <= rect[2] + 1.0 and rect[1] - 1.0 <= cy <= rect[3] + 1.0:
            if abs(bx - ax) >= abs(by - ay):
                y += 1
            else:
                x += 1
    return None if x == y else (1, 0) if x > y else (0, 1)


def _off(rect: Sequence[float], x: float, y: float) -> float:
    return math.hypot(max(rect[0] - x, 0.0, x - rect[2]), max(rect[1] - y, 0.0, y - rect[3]))


def way_of(label: dict, rects: Sequence[Sequence[float]], treads: Sequence[Sequence[float]]) -> Any:
    """How the travel of one UP or DN runs on the flight nearest to it: (flight number, dx, dy) along the way the word sends a person,
    None when nothing says it, False when the word's place and the arrow say opposite things."""
    if not rects:
        return None
    k = min(range(len(rects)), key=lambda i: _off(rects[i], label["x"], label["y"]))
    r = rects[k]
    run = _run_of(r, treads)
    if run is None:
        return None
    a, b, at = (r[0], r[2], label["x"]) if run[0] else (r[1], r[3], label["y"])
    lo, hi, side = (r[1], r[3], label["y"]) if run[0] else (r[0], r[2], label["x"])
    wide = hi - lo
    end = None
    if b > a and wide > 0 and lo - SIDE_PART * wide <= side <= hi + SIDE_PART * wide:
        t = (at - a) / (b - a)
        if t <= END_PART and a - at <= OFF_PART * wide:
            end = 1                                      # it stands at the low end: the way leads up the axis
        elif t >= 1.0 - END_PART and at - b <= OFF_PART * wide:
            end = -1
    tr = label.get("travel")
    head = None
    if tr:
        c = tr[0] * run[0] + tr[1] * run[1]
        head = 1 if c > 0 else -1 if c < 0 else None
    if end is not None and head is not None and end != head:
        return False
    way = end if end is not None else head
    return None if way is None else (k, run[0] * way, run[1] * way)


def goes_up(lower: Dict[str, Any], upper: Dict[str, Any]) -> Dict[str, Any]:
    """The stair between two floors: {"up": [{"x", "y", "dx", "dy", "end", "sheet", "word"}], "why": str}. `lower` and `upper` are the readings of
    it on the two plans: {"outline": rects, "treads", "labels", "sheet"}. "end" 0: the flight is the first one, it starts at the lower floor
    (UP stands there); 1: it is the last one and ends at the upper floor (DN stands there). "up" is empty when no word proves it."""
    said: List[dict] = []
    for c, want in ((lower, "up"), (upper, "down")):
        rects = c.get("outline") or []
        for lb in c.get("labels") or []:
            if lb.get("direction") != want:
                continue
            w = way_of(lb, rects, c.get("treads") or [])
            if w is None:
                continue
            if w is False:
                return {"up": [], "why": f"the word {lb.get('text')} on {c.get('sheet')} and the arrow beside it say opposite ways"}
            k, dx, dy = w
            r = rects[k]
            s = 1 if want == "up" else -1
            # halfway along the flight, on the word's own side of it (one outline may hold two flights side by side)
            x, y = ((r[0] + r[2]) / 2.0, min(max(lb["y"], r[1]), r[3])) if dx else (min(max(lb["x"], r[0]), r[2]), (r[1] + r[3]) / 2.0)
            said.append({"x": x, "y": y, "end": 0 if want == "up" else 1, "dx": dx * s, "dy": dy * s, "sheet": c.get("sheet"), "word": lb.get("text")})
    for i, p in enumerate(said):
        for q in said[:i]:
            near = math.hypot(p["x"] - q["x"], p["y"] - q["y"])
            if p["dx"] * q["dx"] + p["dy"] * q["dy"] < -0.5 and _same_flight(p, q, lower, upper, near):
                return {"up": [], "why": f"the words on {q['sheet']} and {p['sheet']} say opposite ways for one flight"}
    if not said:
        return {"up": [], "why": "no UP or DN on the two plans says which way this stair goes up"}
    return {"up": said, "why": "; ".join(sorted({f"{p['word']} on {p['sheet']}" for p in said}))}


def _same_flight(p: dict, q: dict, lower: Dict[str, Any], upper: Dict[str, Any], near: float) -> bool:
    """Whether two words speak of one flight: the middle of one's flight lies in an outline that holds the other's too."""
    if near < 1e-6:
        return True
    return any(r[0] - 1.0 <= p["x"] <= r[2] + 1.0 and r[1] - 1.0 <= p["y"] <= r[3] + 1.0
               and r[0] - 1.0 <= q["x"] <= r[2] + 1.0 and r[1] - 1.0 <= q["y"] <= r[3] + 1.0
               for c in (lower, upper) for r in c.get("outline") or [])
