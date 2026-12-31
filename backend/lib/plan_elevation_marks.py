"""THE ELEVATIONS AS THE SECOND DRAWING OF A DOOR, WINDOW OR LOUVER COUNT (ruling 2026-12-31).

A count read from the plans alone is "at least". An exterior elevation draws the same openings again, each with its mark, so it can
say the same number, or another one. This module reads the marks of the elevation sheets and puts each beside the plan's tag at the
same place of the building:

  THE FLOOR of a mark on an elevation is the band of its height. The bands come from the printed levels (3RD FLOOR over EL. 43.54')
  and only when their heights on the sheet lie on one straight line against their printed elevations.

  THE FACADE is not taken from its name. An elevation is laid along each side of the plans, the way somebody standing outside sees
  it, at the scale both drawings have; the one place where the same marks fall on each other floor by floor is its place. A place
  that another one nearly equals proves nothing, and that elevation says nothing.

  THE SAME NUMBER is said only when every tag of that mark on the floor's plan has its own mark on an elevation and no such mark is
  left over on any of them (`settled`). Otherwise the count stays "at least" and says what the elevations show (`short`).

  A CONTRADICTION (`findings`) is a place where both drawings are proven on both sides of it and the two say different things: a
  mark the plan does not have, a mark the elevation does not have, or two marks at one opening. It is listed once per kind and
  wall with its floors. Which of the two is right is the architect's to say, never the app's. It is listed only where all of these hold
  (`_not_proven`, ruling 2026-12-31): the two numbers of the floor differ; one elevation covers that wall, or all that do say the same;
  the opening on the plan lies in the outer wall's own line, as those beside it do; no tag of that mark is left unmatched at that place
  along the wall, however deep; the floors of the elevation are printed, or no other floor would fit as well. Two elevations of one wall
  that differ are said to, without the plan.

  An elevation is compared with the plans of ITS OWN FILE only: another issue of the drawings is another building.

Anything that is not proven is left out in silence: a wrong contradiction is worse than none. Pure functions, no database, no paid
calls."""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

#: where the comparison stands on a sheet's health item, the kind of a contradiction
FACTS, KIND = "elevations_say", "drawings_disagree_elevation"
#: a mark this near a floor line (feet) may be of either floor
EDGE_FT = 1.25
#: a tag stands beside its opening, on the plan and on the elevation: two marks of one opening are this near along the wall (feet)
REACH_FT = 3.5
#: ... and this near once the elevation's own place is proven, each tag being given to one mark (a tag led off to the side)
PAIR_FT = 5.0
#: a tag this far behind another that is half as far beside it is in a wall that faces another way (feet)
CORNER_FT = 20.0
#: a tag this near the line of the wall (feet) is in that wall; the stretch between two proven places is no longer than this
WALL_FT, STRETCH_FT = 4.0, 40.0
#: a proven place this near along the wall (feet) stands over or under the one beside it
OVER_FT = 1.5
#: the place of an elevation along the plans: at least so many tags fall on each other, on so much of the elevation, and every other
#: place holds at most this share of them
FIT_MARKS, FIT_SHARE, FIT_RIVAL = 4, 0.7, 0.85
SIDES = ("bottom", "top", "right", "left")
#: openings whose lines are this near (feet) lie in one wall; the lines found at one tag are one wall's when no farther apart than this
LINE_FT, WALL_THICK_FT = 0.6, 1.5

_TITLE = re.compile(r"\bELEVATIONS?\b", re.I)
_NOT_TITLE = re.compile(r"\b(?:INTERIOR|DETAILS?|SECTIONS?|KITCHEN|BATH\w*|LOBBY|STAIRS?|ELEVATOR|DOOR|WINDOW|MILLWORK|FRAMING|RAILINGS?|FENCE|EXIST\w*|DEMO\w*|CALL-?OUT|ENLARGED|PARTIAL)\b", re.I)
_USE = re.compile(r"^(?:COM|COMM|COMMERCIAL|RESID|RES|RESIDENTIAL|RETAIL|PARKING|GARAGE|LOBBY|STORE|C\.F|COMMUNITY FACILITY)\.?\s+(?=\S)")
_CUT = re.compile(r"^(\d{1,2}(?:ST|ND|RD|TH))\s+FL\.?$")


def is_elevation(page: Dict[str, Any]) -> bool:
    t = str(page.get("sheet_title") or "")
    return bool(_TITLE.search(t)) and not _NOT_TITLE.search(t) and str(page.get("discipline") or "AR").upper()[:1] == "A"


def _flat(mark: Any) -> str:
    """D2, D-2 and D 2 are one mark"""
    return re.sub(r"[\s\-.]", "", str(mark or "")).upper()


# ── the floors of an elevation ─────────────────────────────────────────────

def _storey(name: str) -> Optional[str]:
    """The floor a level's name says, as a plan's title says it ("3", "roof", "cellar"), or None."""
    from lib import plan_named_levels as pnl
    n = re.sub(r"\s+", " ", str(name or "")).strip().upper()
    token = pnl.floor_of(n) or pnl.floor_of(_USE.sub("", n))
    if token is None:
        return None
    m = re.fullmatch(r"FLOOR_(\d+)", token)
    return m.group(1) if m else {"GROUND": "1"}.get(token, token.lower())


def _rank(storey: str) -> float:
    return float(storey) if storey.isdigit() else {"sub_cellar": -2, "cellar": -1, "basement": -1, "roof": 1000, "bulkhead": 1001}.get(storey, math.nan)


def level_marks(boxes: Sequence[tuple], feet: Optional[Dict[str, float]] = None) -> List[Tuple[str, Optional[float], float, float]]:
    """[(storey, elevation in feet, x, y)] of every floor name printed; a name printed with no elevation has the one the other
    elevations of the file print (`feet`), or None."""
    from lib import plan_named_levels as pnl
    from lib.plan_scale import text_lines
    names, elevs, out = [], [], []
    for ln in text_lines(boxes):
        got, b = pnl.read_mark(ln["text"]), ln["bbox"]
        if got and got[0]:
            s = _storey(got[0])
            if s:
                out.append((s, float(got[1][0]), (b[0] + b[2]) / 2, (b[1] + b[3]) / 2))
        elif got:
            elevs.append((float(got[1][0]), b))
        elif _storey(ln["text"]):
            names.append((_storey(ln["text"]), b))
    for s, b in names:
        near = [(pnl._apart(b, e), ft) for ft, e in elevs]
        near = sorted((d, ft) for d, ft in near if d is not None)
        # (two figures under one name, above the sea and above the ground: which of them the sheet is drawn by is told by all its floors)
        for ft in {ft for d, ft in near if d[0] == near[0][0][0] and d[1] <= near[0][0][1] + 1.0}:
            out.append((s, ft, (b[0] + b[2]) / 2, (b[1] + b[3]) / 2))
        if not near:
            out.append((s, (feet or {}).get(s), (b[0] + b[2]) / 2, (b[1] + b[3]) / 2))
    return out


def floors_of(boxes: Sequence[tuple], feet: Optional[Dict[str, float]] = None) -> Optional[Dict[str, Any]]:
    """{"ppf": points a foot, "lines": [(y, storey)] from the ground up, "feet": {storey: elevation}} when the printed levels prove it, else None: three floors or
    more, each printed where its elevation says."""
    named = [m for m in level_marks(boxes, feet) if not math.isnan(_rank(m[0]))]
    marks = [m for m in named if m[1] is not None]
    best: List[Tuple[str, float, float, float]] = []
    line = (0.0, 0.0)
    for i, a in enumerate(marks):
        for b in marks[i + 1:]:
            if abs(b[1] - a[1]) < 6:
                continue
            k = (a[3] - b[3]) / (b[1] - a[1])                   # points a foot: up the sheet is up the building
            if not 2 <= k <= 80:
                continue
            on = [m for m in marks if abs(a[3] - k * (m[1] - a[1]) - m[3]) <= max(1.5, 0.25 * k)]
            if len({m[0] for m in on}) > len({m[0] for m in best}) or len(on) > len(best) and len({m[0] for m in on}) == len({m[0] for m in best}):
                best, line = on, (k, a[3] + k * a[1])
    if len({m[0] for m in best}) < 3:
        return None
    k, zero = line
    at: Dict[str, float] = {}
    for s, ft, _x, _y in best:
        at[s] = min(at.get(s, ft), ft)
    order = sorted(at, key=_rank)
    if any(at[lo] >= at[hi] for lo, hi in zip(order, order[1:])):
        return None
    main = dict(at)
    for s, ft, x, y in named:
        if s in main:                                          # a first floor may have several levels: its lowest
            if ft is not None and abs(ft - main[s]) < 6:
                at[s] = min(at[s], ft)
            continue
        if ft is None and any(abs(x - m[2]) < 2 * k for m in best):       # printed with no elevation, in the column of the others: its height
            ft = (zero - y) / k
        if ft is not None and all((ft - main[o]) * (_rank(s) - _rank(o)) > 0 for o in main):
            at[s] = min(at.get(s, ft), ft)
    order = sorted(at.items(), key=lambda e: _rank(e[0]))
    if any(lo[1] >= hi[1] for lo, hi in zip(order, order[1:])):
        return None
    return {"ppf": k, "lines": [(zero - k * ft, s) for s, ft in order], "feet": at}


def storey_at(floors: Dict[str, Any], y: float) -> Optional[str]:
    """The floor a mark at this height stands on; None when it is not proven."""
    lines, k = floors["lines"], floors["ppf"]
    if any(abs(y - ly) < EDGE_FT * k for ly, _s in lines):
        return None
    i = max((j for j, (ly, _s) in enumerate(lines) if ly > y), default=None)
    if i is None:
        # below the lowest level it names: the floor under it, when that is a numbered one and no taller than a floor is
        ly, s = lines[0]
        return str(int(s) - 1) if s.isdigit() and int(s) > 1 and y - ly < 24 * k else None
    s = lines[i][1]
    if s in ("roof", "bulkhead"):
        return "roof"
    if i + 1 == len(lines):                                    # above the highest level it names, which is no roof
        return None
    (ly, _), (hy, above) = lines[i], lines[i + 1]
    if above.isdigit() and s.isdigit() and int(above) != int(s) + 1 or s == "cellar" and above != "1" or ly - hy > 24 * k:
        return None                                            # a floor between them whose level is not read
    return s


# ── an elevation along the plans ───────────────────────────────────────────

def _along(side: str, x: float, y: float, k: float) -> float:
    """How far along the wall a place on the plan stands for somebody outside who faces it, in points of the elevation (left to right)."""
    return {"bottom": x, "top": -x, "right": -y, "left": y}[side] * k


def _deep(side: str, x: float, y: float) -> float:
    """how far behind the sheet's edge on that side (smaller is nearer to who looks), in points of the plan"""
    return {"bottom": -y, "top": y, "right": -x, "left": x}[side]


def _seen_from(side: str, plan: Dict[str, Any]) -> Tuple[List[int], set]:
    """Which of a plan's tags an elevation from this side may show: those of the nearer half of the building (by themselves as well), and
    those farther back that no other tag stands before (a wall over a setback). A tag well behind one that stands beside it is round the
    corner, in a wall that faces another way."""
    marks, k = plan["marks"], plan["ppf"]
    deep = [_deep(side, q["x"], q["y"]) for q in marks]
    if not deep:
        return [], set()
    half, along = (min(deep) + max(deep)) / 2 + k, [_along(side, q["x"], q["y"], 1.0) for q in marks]

    def hidden(i, by, beside):
        return any(deep[j] < deep[i] - by * k and abs(along[j] - along[i]) < beside * k for j in range(len(marks)))
    near = {i for i, d in enumerate(deep) if d <= half and not hidden(i, CORNER_FT, CORNER_FT / 2)}
    return [i for i, d in enumerate(deep) if i in near or d > half and not hidden(i, 2 * REACH_FT, REACH_FT)], near


def _matched(us: Sequence[float], ts: Sequence[float], c: float, tol: float) -> int:
    """how many of the two rows of places stand on each other, one to one (both sorted)"""
    i = j = n = 0
    while i < len(us) and j < len(ts):
        d = us[i] - ts[j] - c
        if abs(d) <= tol:
            n, i, j = n + 1, i + 1, j + 1
        elif d > 0:
            j += 1
        else:
            i += 1
    return n


def _fit(marks: Sequence[Dict[str, Any]], plans: Sequence[Dict[str, Any]], ppf: float, taken: Sequence[str] = ()) -> Optional[Dict[str, Any]]:
    """The side of the plans these marks of one elevation stand along, and where: {"side", "c", "n", "rival"}, or None when nothing
    of it falls on the plans. Whether that proves anything is `_proven`."""
    rows: Dict[Tuple[str, str], List[float]] = defaultdict(list)
    for m in marks:
        rows[(m["storey"], m["flat"])].append(m["x"])
    tol, tries = REACH_FT * ppf, []                            # (how many fall on each other, how many of them on the nearer half, side, c)
    for side in SIDES:
        if side in taken:
            continue
        pairs, close = [], []
        for p in plans:
            seen, near = _seen_from(side, p)
            for only, into in ((set(seen), pairs), (near, close)):
                by: Dict[str, List[float]] = defaultdict(list)
                for i in only:
                    q = p["marks"][i]
                    by[q["flat"]].append(_along(side, q["x"], q["y"], ppf / p["ppf"]))
                for f in p["floors"]:
                    into += [(sorted(us), sorted(by[flat])) for (s, flat), us in rows.items() if s == f and by.get(flat)]
        for v in sorted({round((u - t) / (0.5 * ppf)) for us, ts in pairs for u in us for t in ts}):
            tries.append((*(sum(_matched(us, ts, v * 0.5 * ppf, tol) for us, ts in ps) for ps in (pairs, close)), side, v * 0.5 * ppf))
    if not tries:
        return None
    top = max(t[:2] for t in tries)
    first = next(t for t in tries if t[:2] == top)
    run = [t[3] for t in tries if t[:2] == top and t[2] == first[2] and abs(t[3] - first[3]) <= 2 * tol]
    mid = _middle(marks, plans, ppf, first[2], sum(run) / len(run))
    # (another elevation on the same sheet stands somewhere else on it: only a place that would take these same marks is a rival; and an
    # elevation of the nearer walls is not rivalled by walls that face away from it)
    ends = {side: _span(side, plans, ppf) for side in SIDES}
    lo, hi = (e + mid for e in ends[first[2]])
    which = 1 if 2 * top[1] > top[0] else 0

    def same(s, c):
        a, b = ends[s][0] + c, ends[s][1] + c
        return min(hi, b) - max(lo, a) > 0.5 * min(hi - lo, b - a)
    return {"side": first[2], "c": mid, "n": top[0],
            "rival": max((t[which] for t in tries if (t[2] != first[2] or abs(t[3] - mid) > 1.5 * tol) and same(t[2], t[3])), default=0)}


def _middle(marks: Sequence[Dict[str, Any]], plans: Sequence[Dict[str, Any]], ppf: float, side: str, c: float) -> float:
    """The place an elevation was found at, moved to where its marks fall on their tags as well on one side as on the other."""
    for _ in range(4):
        off = []
        for p in plans:
            seen = [p["marks"][i] for i in _seen_from(side, p)[0]]
            for m in marks:
                if m["storey"] in p["floors"]:
                    ds = [m["x"] - _along(side, q["x"], q["y"], ppf / p["ppf"]) for q in seen if q["flat"] == m["flat"]]
                    d = min(ds, key=lambda v: abs(v - c), default=None)
                    if d is not None and abs(d - c) <= 1.5 * REACH_FT * ppf:
                        off.append(d)
        if not off:
            break
        off.sort()
        was, c = c, (off[(len(off) - 1) // 2] + off[len(off) // 2]) / 2
        if abs(c - was) < 0.05 * ppf:
            break
    return c


def _span(side: str, plans: Sequence[Dict[str, Any]], ppf: float) -> Tuple[float, float]:
    """from where to where along an elevation the building stands, as the plans' own tags have it (with room for a tag beside its opening)"""
    ts = [_along(side, q["x"], q["y"], ppf / p["ppf"]) for p in plans for q in p.get("all") or p["marks"]]
    return min(ts) - 2 * REACH_FT * ppf, max(ts) + 2 * REACH_FT * ppf


def views_of(sheet: Dict[str, Any], plans: Sequence[Dict[str, Any]], taken: List[str]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """(the elevations drawn on one sheet that are proven to stand along a side of the plans, the marks left over). `sheet`: {"ppf",
    "marks", ...}; two elevations on one sheet are found one after the other. A side once taken is no other elevation's."""
    left, out = list(sheet["marks"]), []
    here = {f for p in plans for f in p["floors"]}
    while left:
        got = _fit([m for m in left if m["storey"] in here], plans, sheet["ppf"], taken)
        if got is None:
            break
        lo, hi = _span(got["side"], plans, sheet["ppf"])
        mine = [m for m in left if lo + got["c"] <= m["x"] <= hi + got["c"]]
        of = sum(1 for m in mine if m["storey"] in here)
        if got["n"] < FIT_MARKS or got["n"] < FIT_SHARE * of or got["rival"] > FIT_RIVAL * got["n"]:
            break
        taken.append(got["side"])
        out.append(dict(got, sheet=sheet, ppf=sheet["ppf"], marks=mine))
        left = [m for m in left if not any(m is q for q in mine)]
    return out, left


# ── each mark beside its tag ───────────────────────────────────────────────

def _pair(plan: Dict[str, Any], storey: str, views: Sequence[Dict[str, Any]]) -> Tuple[List[Tuple[int, int, int]], List[List[Dict[str, Any]]]]:
    """[(view, its mark on this floor, the plan's tag)] one to one: the same mark at the same place along the wall, of two tags in one
    line the outer one. And the marks of each view on the floor."""
    import numpy as np
    from scipy.optimize import linear_sum_assignment
    on = [[m for m in v["marks"] if m["storey"] == storey] for v in views]
    ends = {v["side"]: min(_deep(v["side"], q["x"], q["y"]) for q in plan["marks"]) for v in views} if plan["marks"] else {}
    shown = {v["side"]: set(_seen_from(v["side"], plan)[0]) for v in views}
    left = [(i, j) for i, ms in enumerate(on) for j in range(len(ms))]
    if not left or not plan["marks"]:
        return [], on
    FAR = 1e4
    cost = np.full((len(left), len(plan["marks"])), FAR)
    for a, (i, j) in enumerate(left):
        v, m = views[i], on[i][j]
        for b, q in enumerate(plan["marks"]):
            if q["flat"] != m["flat"] or b not in shown[v["side"]]:
                continue
            off = abs(m["x"] - _along(v["side"], q["x"], q["y"], v["ppf"] / plan["ppf"]) - v["c"]) / v["ppf"]
            if off <= PAIR_FT:
                cost[a, b] = off + 0.1 * (_deep(v["side"], q["x"], q["y"]) - ends[v["side"]]) / plan["ppf"]
    ra, rb = linear_sum_assignment(cost)
    return [(*left[a], int(b)) for a, b in zip(ra, rb) if cost[a, b] < FAR], on


def _held(plans: Sequence[Dict[str, Any]], views: Sequence[Dict[str, Any]]) -> Dict[Tuple[int, str], Dict[str, Any]]:
    """{(plan, floor): {"on": the marks of each view there, "pairs": [(view, mark, tag)]}}"""
    out = {}
    for n, p in enumerate(plans):
        for f in p["floors"]:
            pairs, on = _pair(p, f, views)
            out[(n, f)] = {"pairs": pairs, "on": on}
    return out


def _shifted(v: Dict[str, Any], plans: Sequence[Dict[str, Any]]) -> Tuple[int, int]:
    """(how many of an elevation's marks stand at their tags, the most that would with its floors read one lower or one higher)"""
    def at(d: int) -> int:
        ms = [dict(m, storey=str(int(m["storey"]) + d) if str(m["storey"] or "").isdigit() else m["storey"]) for m in v["marks"]]
        return sum(len(_pair(p, f, [dict(v, marks=ms)])[0]) for p in plans for f in p["floors"])
    return at(0), max(at(-1), at(1))


def placed(sheets: Sequence[Dict[str, Any]], plans: Sequence[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], bool]:
    """(every elevation proven to stand along a side of the plans, whether every mark of these sheets is on one of them). An elevation that
    could stand in two places is tried again against the tags no other elevation shows."""
    taken: List[str] = []
    views: List[Dict[str, Any]] = []
    left = sorted(sheets, key=lambda s: (-len(s["marks"]), str(s.get("sheet"))))
    lost = 0                                                   # (elevations found, whose floors are another floor's)
    for again in (False, True):
        rest = plans
        if again and views and left:
            held = _held(plans, views)
            rest = [dict(p, all=p["marks"], marks=[q for i, q in enumerate(p["marks"]) if any(
                not any(b == i for _v, _m, b in held[(n, f)]["pairs"]) for f in p["floors"])]) for n, p in enumerate(plans)]
        still = []
        for s in left:
            got, over = views_of(s, rest, taken)
            for v in got:
                v["shift"] = _shifted(v, plans)
                if v["shift"][1] > v["shift"][0]:              # its floors are read one too high or too low: it proves nothing
                    taken.remove(v["side"])
                    lost += 1
                else:
                    views.append(v)
            if over:
                still.append(dict(s, marks=over))
        left = still
    # an elevation whose marks do not stand at the plan's own tags once each tag is given to one mark is not where it was put
    held = _held(plans, views)
    good = []
    for i, v in enumerate(views):
        n = sum(1 for h in held.values() for a, _j, _b in h["pairs"] if a == i)
        if n >= max(FIT_MARKS, FIT_SHARE * sum(len(h["on"][i]) for h in held.values())):
            good.append(v)
    return good, not left and not lost and len(good) == len(views)


# ── what the two drawings say ──────────────────────────────────────────────

_FACADE = re.compile(r"\b(NORTH[ -]?EAST|NORTH[ -]?WEST|SOUTH[ -]?EAST|SOUTH[ -]?WEST|NORTH|SOUTH|EAST|WEST|FRONT|REAR)\b(?=[^()]*\bELEVATIONS?\b)", re.I)
_OPPOSITE = ({"NORTH", "SOUTH"}, {"EAST", "WEST"}, {"FRONT", "REAR"})


def _facade(text: Any) -> str:
    got = {m.upper() for m in _FACADE.findall(str(text or ""))}
    return got.pop() if len(got) == 1 else ""


def _name_walls(views: Sequence[Dict[str, Any]]) -> bool:
    """Each view its `wall`, as its sheet or the title under it names it ("" when neither does). False when two walls that face each other
    by their names do not by their places: then none of it is right."""
    per = Counter(id(v["sheet"]) for v in views)
    for v in views:
        xs = [m["x"] for m in v["marks"]]
        under = {_facade(t) for t, x in v["sheet"].get("titles") or [] if min(xs) - 10 * v["ppf"] <= x <= max(xs) + 10 * v["ppf"]} - {""}
        v["wall"] = under.pop() if len(under) == 1 else _facade(v["sheet"].get("title")) if per[id(v["sheet"])] == 1 else ""
    across = ({"bottom", "top"}, {"left", "right"})
    for a in views:
        for b in views:
            if a is not b and a["wall"] and a["wall"] == b["wall"]:
                return False
            if {a["wall"], b["wall"]} in _OPPOSITE and {a["side"], b["side"]} not in across:
                return False
    return True


def _drawn_as_pair(strokes: Sequence[Tuple[float, float, float]], m: Dict[str, Any], ppf: float, width_ft: float) -> bool:
    """Whether the elevation draws two leaves at a mark: the two sides of an opening this wide and a line down its middle. `strokes`:
    [(x, top, bottom)] of the upright lines at least a door's leaf long."""
    w, xs = width_ft * ppf, sorted({x for x, top, bot in strokes if top <= m["y"] + 2 * ppf and bot >= m["y"] - 2 * ppf
                                    and abs(x - m["x"]) <= 1.5 * width_ft * ppf})
    on = lambda v: any(abs(x - v) <= 0.12 * ppf for x in xs)              # noqa: E731
    return any(x <= m["x"] + 0.5 * w and x + w >= m["x"] - 0.5 * w and on(x + w / 2) and on(x + w) for x in xs)


def compare(plans: Sequence[Dict[str, Any]], sheets: Sequence[Dict[str, Any]], sizes: Optional[Dict[str, Dict[str, Any]]] = None,
            track: str = "filed") -> Tuple[Optional[Dict[str, Any]], List[Dict[str, Any]]]:
    """(the facts a count is settled by, the contradictions) of the plans and the elevations of ONE file.

    `plans`: [{"sheet", "page", "floors", "ppf", "marks": [{"mark", "flat", "kind", "x", "y", "box"}], "others": [(x, y)] of what else on the
    plan may be a tag, "openings": what gives the lines of the openings at a tag}]. `sheets`: [{"sheet", "page", "title", "titles", "ppf",
    "levels": how many floors are printed on it, "marks": [{"mark", "flat", "x", "y", "box", "storey"}],
    "strokes", "spots": what gives the lines and the boxes of all that is drawn}]. `sizes`: {flat mark: {"said", "width_in", "pair", "inside"}} of the schedules."""
    from lib import plan_disagree as pd
    twice = Counter(f for p in plans for f in p["floors"])
    # (two plans of one floor: which of them an elevation is to agree with is not known, and neither is compared)
    plans = [dict(p, floors=[] if any(twice[f] > 1 for f in p["floors"]) else p["floors"]) for p in plans]
    sheets = [dict(s, marks=_once(s["marks"], s["ppf"])) for s in sheets]
    views, _all = placed(sheets, plans)
    if not views or not _name_walls(views):
        return None, []
    for i, v in enumerate(views):
        v["i"] = i
    held = _held(plans, views)
    on_a_view = {id(m) for v in views for m in v["marks"]}
    # a mark on an elevation that found no place, or at a height that is no floor's: whether it is one of these is not known
    adrift = {m["flat"] for s in sheets for m in s["marks"] if id(m) not in on_a_view or not m["storey"]}
    twins, stray = _twins(sheets, plans, on_a_view)
    planned = {f for p in plans for f in p["floors"]}
    adrift |= {m["flat"] for v in views for m in v["marks"] if m["storey"] not in planned}
    shown_somewhere = {m["flat"] for s in sheets for m in s["marks"]}
    found: List[Dict[str, Any]] = []
    counts: Dict[Tuple[int, str], List[Dict[str, Any]]] = defaultdict(list)
    for (n, f), h in held.items():
        p = plans[n]
        got = {(i, j): b for i, j, b in h["pairs"]}
        free_e = [(i, j) for i, ms in enumerate(h["on"]) for j in range(len(ms)) if (i, j) not in got]
        free_p = [b for b in range(len(p["marks"])) if b not in set(got.values())]
        here, unsure = [], set()
        listed = _disagree(p, f, views, h["on"], got, free_e, free_p, shown_somewhere)
        named = {d["b"] for d in listed if d["what"] == "renamed"}
        for d in listed:
            why = _not_proven(d, p, views, h["on"], free_e, [b for b in free_p if b not in named], twins, stray)
            if not why:
                here.append(d)
            elif why != "inside":                              # (what is no contradiction may still be one more, or another)
                unsure |= {_flat(d["mark"]), _flat(d.get("plan_mark"))}
            if isinstance(why, dict):
                found.append(why)
        found += _two_marks(p, f, views, h["on"], twins, found)
        seen = {b for v in views for b in _seen_from(v["side"], p)[0]}
        found += here
        for flat in {q["flat"] for q in p["marks"]} | {h["on"][i][j]["flat"] for i, j in free_e}:
            by = sorted({views[i]["sheet"]["sheet"] for (i, j), b in got.items() if p["marks"][b]["flat"] == flat}
                        | {views[i]["sheet"]["sheet"] for i, j in free_e if h["on"][i][j]["flat"] == flat})
            counts[(n, flat)].append({
                "floor": f, "plan": sum(1 for q in p["marks"] if q["flat"] == flat),
                "shown": sum(1 for b in got.values() if p["marks"][b]["flat"] == flat),
                "more": sum(1 for i, j in free_e if h["on"][i][j]["flat"] == flat), "by": by,
                "hidden": sum(1 for b in free_p if p["marks"][b]["flat"] == flat and b not in seen),       # (in a wall none of them looks at)
                "unsure": flat in unsure,
                "window": any(q["flat"] == flat and q["kind"] == "window" for q in p["marks"]),
                "differs": [[d["what"], d["mark"], d.get("plan_mark") or "", views[d["view"]]["sheet"]["sheet"], d["kind"]] for d in here
                            if flat in (_flat(d["mark"]), _flat(d.get("plan_mark")))]})
    facts = {"sheets": [[p["sheet"], p["floors"]] for p in plans], "elevations": sorted({v["sheet"]["sheet"] for v in views}),
             "adrift": sorted(adrift), "shown": sorted(shown_somewhere), "inside": sorted(k for k, z in (sizes or {}).items() if z.get("inside") and not z.get("qty")),
             "marks": [{"sheet": plans[n]["sheet"], "mark": flat, "at": [[round(q["x"], 1), round(q["y"], 1)] for q in plans[n]["marks"] if q["flat"] == flat],
                        "floors": sorted(rows, key=lambda r: _rank(r["floor"]))} for (n, flat), rows in sorted(counts.items())]}
    return facts, _listed(found, plans, views, sizes or {}, pd, track)


def _once(marks: Sequence[Dict[str, Any]], ppf: float) -> List[Dict[str, Any]]:
    """A mark printed twice on one spot is one."""
    out: List[Dict[str, Any]] = []
    for m in marks:
        if not any(q["flat"] == m["flat"] and abs(q["x"] - m["x"]) < 1.5 * ppf and abs(q["y"] - m["y"]) < 1.5 * ppf for q in out):
            out.append(m)
    return out


def _disagree(p: Dict[str, Any], floor: str, views: Sequence[Dict[str, Any]], on: Sequence[Sequence[Dict[str, Any]]], got: Dict[Tuple[int, int], int],
              free_e: Sequence[Tuple[int, int]], free_p: Sequence[int], shown: set) -> List[Dict[str, Any]]:
    """The places of one floor where both drawings are proven on both sides and say two things."""
    k, out = p["ppf"], []
    kinds = {q["flat"]: q["kind"] for q in p["marks"]}
    along = lambda v, q: _along(v["side"], q["x"], q["y"], v["ppf"] / k) + v["c"]                      # noqa: E731

    def beside(i: int, x: float, deep: Optional[float]):
        """the nearest proven place on each side of this one, in one wall with each other (or one that stands over it); None when there is no such proof
        (each: along the elevation, behind the sheet's edge, which tag)"""
        v = views[i]
        row = sorted((on[a][j]["x"], _deep(v["side"], p["marks"][b]["x"], p["marks"][b]["y"]), b) for (a, j), b in got.items() if a == i)
        lo, hi = [r for r in row if r[0] < x and (deep is None or abs(r[1] - deep) <= WALL_FT * k)], [
            r for r in row if r[0] > x and (deep is None or abs(r[1] - deep) <= WALL_FT * k)]
        over = [r for r in lo + hi if abs(r[0] - x) <= OVER_FT * v["ppf"]]
        if deep is not None and over:
            return over[0], over[0]
        if not lo or not hi or hi[0][0] - lo[-1][0] > STRETCH_FT * v["ppf"] or abs(lo[-1][1] - hi[0][1]) > WALL_FT * k:
            return None
        return lo[-1], hi[0]
    named: set = set()
    for i, j in free_e:                                        # one opening, two marks
        v, m = views[i], on[i][j]
        near = [b for b in free_p if b in _seen_from(v["side"], p)[0] and abs(along(v, p["marks"][b]) - m["x"]) <= PAIR_FT * v["ppf"]
                and p["marks"][b]["kind"] == kinds.get(m["flat"], m.get("kind")) and p["marks"][b]["flat"] != m["flat"]
                and beside(i, m["x"], _deep(v["side"], p["marks"][b]["x"], p["marks"][b]["y"])) is not None]
        if len(near) != 1 or near[0] in named:
            continue
        q = p["marks"][near[0]]
        rivals = [e for e in free_e if e[0] == i and e != (i, j) and abs(on[i][e[1]]["x"] - along(v, q)) <= PAIR_FT * v["ppf"]]
        if rivals:
            continue
        named.add(near[0])
        named.add((i, j))
        nb = beside(i, m["x"], _deep(v["side"], q["x"], q["y"]))
        out.append({"what": "renamed", "view": i, "mark": m["mark"], "plan_mark": q["mark"], "kind": q["kind"], "floor": floor, "plan": p, "e": m, "q": q,
                    "b": near[0], "by": [r[2] for r in nb]})
    for i, j in free_e:                                        # on the elevation only
        v, m = views[i], on[i][j]
        nb = beside(i, m["x"], None)
        if (i, j) in named or nb is None:
            continue
        deep = (nb[0][1] + nb[1][1]) / 2
        t = (m["x"] - v["c"]) * k / v["ppf"]
        x, y = {"bottom": (t, -deep), "top": (-t, deep), "right": (-deep, -t), "left": (deep, t)}[v["side"]]
        near = lambda a, b, ft: abs(a - x) <= ft * k and abs(b - y) <= ft * k                    # noqa: E731
        same = [b for b in free_p if p["marks"][b]["flat"] == m["flat"] and b in _seen_from(v["side"], p)[0]]
        if same or any(near(p["marks"][b]["x"], p["marks"][b]["y"], 2 * PAIR_FT) for b in free_p) or any(near(a, b, 2 * PAIR_FT) for a, b in p.get("others") or []):
            continue                                           # the plan has something there, or has this mark somewhere no elevation was matched
        out.append({"what": "more", "view": i, "mark": m["mark"], "kind": kinds.get(m["flat"], m.get("kind") or "door"), "floor": floor, "plan": p, "e": m, "q": {"x": x, "y": y, "box": None}, "b": None, "by": []})
    tall = {(q["box"][3] - q["box"][1]) > (q["box"][2] - q["box"][0]) for q in p["marks"] if q.get("box")}
    for b in free_p:                                           # on the plan only
        q = p["marks"][b]
        if b in named or q["flat"] not in shown or len(tall) < 2 or not q.get("box"):
            continue                                           # (a sheet that turns no tag does not say which way a wall faces)
        for i, v in enumerate(views):
            deep, x = _deep(v["side"], q["x"], q["y"]), along(v, q)
            nb = beside(i, x, deep)
            up = lambda w: (w["box"][3] - w["box"][1]) > (w["box"][2] - w["box"][0])               # noqa: E731
            if nb is None or any(not p["marks"][r[2]].get("box") or up(p["marks"][r[2]]) != up(q) for r in nb):
                continue
            ys = [on[a][c]["y"] for (a, c), z in got.items() if a == i and z in (nb[0][2], nb[1][2])]
            y = sum(ys) / len(ys)
            if any(abs(on[a][c]["x"] - x) <= 2 * PAIR_FT * v["ppf"] for a, c in free_e if a == i) or not _blank(v, x, y):
                continue
            out.append({"what": "fewer", "view": i, "mark": q["mark"], "kind": q["kind"], "floor": floor, "plan": p, "q": q, "e": {"x": x, "y": y, "box": None},
                        "b": b, "by": [r[2] for r in nb]})
            break
    return out


def _twins(sheets: Sequence[Dict[str, Any]], plans: Sequence[Dict[str, Any]], on_a_view: set) -> Tuple[List[Dict[str, Any]], Optional[set]]:
    """(the elevations of the file that stand along a side another one has taken, the marks that are on no elevation with a place: None when a
    whole elevation is, for it may be of any wall)"""
    twins: List[Dict[str, Any]] = []
    stray: Optional[set] = set()
    for s in sheets:
        rest = [m for m in s["marks"] if id(m) not in on_a_view]
        if not rest:
            continue
        got, over = views_of(dict(s, marks=rest), plans, [])
        good = [t for t in got for n, other in [_shifted(t, plans)] if n >= other]
        twins += [dict(t, sheet=s) for t in good]
        over = [m for m in rest if not any(m is q for t in good for q in t["marks"])]
        if len(over) >= FIT_MARKS and len(over) == len(s["marks"]):
            stray = None
        elif stray is not None:
            stray |= {m["flat"] for m in over}
    return twins, stray


def _at(v: Dict[str, Any], t: Dict[str, Any], x: float) -> float:
    """where a place on one elevation is on the other one of the same side"""
    return (x - v["c"]) / v["ppf"] * t["ppf"] + t["c"]


def _covers(t: Dict[str, Any], x: float) -> bool:
    xs = [m["x"] for m in t["marks"]]
    return min(xs) - PAIR_FT * t["ppf"] <= x <= max(xs) + PAIR_FT * t["ppf"]


def _not_proven(d: Dict[str, Any], p: Dict[str, Any], views: Sequence[Dict[str, Any]], on: Sequence[Sequence[Dict[str, Any]]], free_e: Sequence[Tuple[int, int]],
                free_p: Sequence[int], twins: Sequence[Dict[str, Any]], stray: Optional[set]) -> Any:
    """What a place where the plan and an elevation say two things still wants to be a contradiction: "" when all of it is proven; "inside"
    when the plan's opening is surely in another wall; what the two elevations say when they are the ones that differ."""
    v, k, flats = views[d["view"]], p["ppf"], [_flat(x) for x in (d["mark"], d.get("plan_mark")) if x]
    # the openings beside it on the plan stand in one line with it
    if d["b"] is not None:
        flat_wall = v["side"] in ("bottom", "top")
        lines = lambda q: list(p["openings"](q["x"], q["y"], flat_wall)) if p.get("openings") else []             # noqa: E731
        own, others = lines(d["q"]), [y for b in d["by"] for y in lines(p["marks"][b])]
        if not own or not others or max(own) - min(own) > WALL_THICK_FT * k or max(others) - min(others) > WALL_FT * k:
            return "wall"
        if not all(any(abs(y - z) <= LINE_FT * k for z in others) for y in own):
            return "inside"
    # the two numbers of the floor differ
    for flat in flats:
        if sum(1 for b in range(len(p["marks"])) if p["marks"][b]["flat"] == flat) == sum(1 for ms in on for m in ms if m["flat"] == flat):
            return "same number"
    # nothing else of that mark is left at that place along the wall
    along = lambda q: _along(v["side"], q["x"], q["y"], v["ppf"] / k) + v["c"]                                    # noqa: E731
    if any(p["marks"][b]["flat"] in flats and b != d["b"] and abs(along(p["marks"][b]) - d["e"]["x"]) <= 2 * PAIR_FT * v["ppf"] for b in free_p):
        return "one behind it"
    if v["shift"][0] <= v["shift"][1] and int(v["sheet"].get("levels") or 0) < 2:
        return "floors"
    if stray is None or stray & set(flats):
        return "an elevation with no place"
    for t in twins:
        x = _at(v, t, d["e"]["x"])
        if t["side"] != v["side"] or not _covers(t, x):
            continue
        here = [m for m in t["marks"] if m["storey"] == d["floor"]]
        near = sorted((m for m in here if abs(m["x"] - x) <= PAIR_FT * t["ppf"]), key=lambda m: abs(m["x"] - x))
        if not here or d["what"] == "fewer":                   # (that both walls are bare there is not known)
            return "another elevation"
        if not any(m["flat"] == flats[0] for m in near):
            other = next((m for m in near if m["kind"] == d["kind"] and abs(m["x"] - x) <= REACH_FT * t["ppf"]), None)
            return {"what": "apart", "view": d["view"], "twin": t, "mark": d["mark"], "plan_mark": other["mark"] if other else "", "kind": d["kind"], "floor": d["floor"],
                    "plan": p, "e": d["e"], "q": other or {"x": x, "y": d["e"]["y"], "box": None}}
    return ""


def _two_marks(p: Dict[str, Any], floor: str, views: Sequence[Dict[str, Any]], on: Sequence[Sequence[Dict[str, Any]]], twins: Sequence[Dict[str, Any]],
               found: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The places of one floor where two elevations of one wall have a mark each, and not the same one."""
    out = []
    for i, v in enumerate(views):
        for t in twins:
            if t["side"] != v["side"]:
                continue
            here = [m for m in t["marks"] if m["storey"] == floor]
            for m in on[i]:
                x = _at(v, t, m["x"])
                near = [q for q in here if abs(q["x"] - x) <= PAIR_FT * t["ppf"]]
                q = min((q for q in near if q["kind"] == m["kind"] and abs(q["x"] - x) <= REACH_FT * t["ppf"]), key=lambda q: abs(q["x"] - x), default=None)
                if q is None or any(o["flat"] == m["flat"] for o in near) or any(o["flat"] == q["flat"] and abs(o["x"] - m["x"]) <= PAIR_FT * v["ppf"] for o in on[i]) \
                        or any(f["what"] == "apart" and f["e"] is m for f in found):
                    continue
                out.append({"what": "apart", "view": i, "twin": t, "mark": m["mark"], "plan_mark": q["mark"], "kind": m["kind"], "floor": floor, "plan": p, "e": m, "q": q})
    return out


def _blank(v: Dict[str, Any], x: float, y: float) -> bool:
    """Bare wall on the elevation: nothing is drawn or written there but lines that run on past it. Anything else may cover an opening."""
    if v["sheet"].get("spots") is None:
        return False
    spots = v["sheet"]["spots"]()
    r = 2.0 * v["ppf"]
    a, b, c, d = x - r, y - r, x + r, y + r
    return not any(x1 >= a and x0 <= c and y1 >= b and y0 <= d and not (y1 - y0 < 1 and x0 < a and x1 > c) for x0, y0, x1, y1 in spots)


def _box(q: Dict[str, Any], ppf: float) -> List[float]:
    b = q.get("box")
    return [float(v) for v in b] if b else [q["x"] - 1.5 * ppf, q["y"] - 1.5 * ppf, q["x"] + 1.5 * ppf, q["y"] + 1.5 * ppf]


def _sheets(sheets: Sequence[str]) -> str:
    """"A-201", "A-102, A-103 and A-105", "A-101 to A-103\""""
    from lib import plan_disagree as pd
    ss = sorted({s for s in sheets if s}, key=pd._sheet_sort_key)
    run = pd.sheets_phrase(ss) if ss else ""
    return run if " to " in run and " and " not in run and ", " not in run or len(ss) < 2 else ", ".join(ss[:-1]) + " and " + ss[-1]


def floors_said(floors: Sequence[str]) -> str:
    """The floors in words: floors 3 to 6; 2nd floor; floors 3, 9 and 10; roof."""
    from lib.plan_floor_to_floor import level_label
    ns, rest = sorted(int(f) for f in floors if f.isdigit()), sorted(f.replace("_", " ") for f in floors if not f.isdigit())
    runs: List[List[int]] = []
    for n in ns:
        if runs and n == runs[-1][-1] + 1:
            runs[-1].append(n)
        else:
            runs.append([n])
    parts = [f"{r[0]} to {r[-1]}" if len(r) > 2 else " and ".join(map(str, r)) if len(runs) == 1 else ", ".join(map(str, r)) for r in runs]
    said = [] if not ns else [level_label(f"FLOOR_{ns[0]}").lower()] if len(ns) == 1 else [
        "floors " + (parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1])]
    return " and ".join(said + rest)


def _listed(found: Sequence[Dict[str, Any]], plans: Sequence[Dict[str, Any]], views: Sequence[Dict[str, Any]], sizes: Dict[str, Dict[str, Any]], pd, track: str) -> List[Dict[str, Any]]:
    """One line for each kind of contradiction on each wall, with its floors, and a picture of both drawings."""
    groups: Dict[Tuple, List[Dict[str, Any]]] = defaultdict(list)
    out: List[Dict[str, Any]] = []
    for d in found:
        if d["what"] == "apart":
            out.append(d)
            continue
        groups[(d["what"], d["view"], d["mark"], d.get("plan_mark") or "")].append(d)
    out = _apart(out, views, pd, track)
    for (what, i, mark, other), ds in sorted(groups.items(), key=lambda e: (e[0][1], e[0][0], e[0][2])):
        v = views[i]
        ds.sort(key=lambda d: _rank(d["floor"]))
        kind = ds[0]["kind"]
        per = Counter(d["floor"] for d in ds)
        ps = _sheets({d["plan"]["sheet"] for d in ds})
        el, n = v["sheet"]["sheet"], len(ds)
        where = f"{v['wall'].capitalize() + ', ' if v['wall'] else ''}{floors_said(sorted(per, key=_rank))}"
        where = where[0].upper() + where[1:]
        each = f"{per.most_common(1)[0][1]} on each floor, " if len(per) > 1 and len(set(per.values())) == 1 else ""
        things = kind if n == 1 else f"{kind}s"
        if what == "renamed":
            line = (f"{where}: {n} {things} {'is' if n == 1 else 'are'} marked {other} on the plan ({ps}) and {mark} on the elevation ({el})"
                    f"{', ' + each.rstrip(', ') if each else ''}.")
            a, b = sizes.get(_flat(other)) or {}, sizes.get(_flat(mark)) or {}
            wide = max((z for z in ((a, other), (b, mark)) if z[0].get("width_in")), key=lambda z: z[0]["width_in"], default=None)
            one = next((z for z in ((b, mark), (a, other)) if z[0].get("width_in") and z[0]["width_in"] <= 48 and not z[0].get("pair")), None)
            strokes = v["sheet"]["strokes"]() if v["sheet"].get("strokes") else []
            if wide and one and wide[0]["width_in"] >= 1.6 * one[0]["width_in"] and all(
                    _drawn_as_pair(strokes, d["e"], v["ppf"], wide[0]["width_in"] / 12) for d in ds):
                line += f" It is drawn as a pair; the schedule has {one[1]} as a single {_feet(one[0]['width_in'])} {kind}."
            elif a.get("said") and b.get("said"):
                line += f" In the schedule {other} is {a['said']} and {mark} is {b['said']}."
            line += " Ask the architect which mark is meant."
        elif what == "more":
            line = _counts_said(where, ds, mark, plans, views, kind) + (
                f" The elevation {el} shows {n} {mark} at {'a place' if n == 1 else 'places'} where the plan ({ps}) has none"
                f"{', ' + each.rstrip(', ') if each else ''}. Ask the architect which is right.")
        else:
            line = _counts_said(where, ds, mark, plans, views, kind) + (
                f" The plan ({ps}) has {n} {mark} at {'a place' if n == 1 else 'places'} where the elevation {el} shows a bare wall"
                f"{', ' + each.rstrip(', ') if each else ''}. Ask the architect which is right.")
        d, places = ds[0], []
        pp, ep = d["plan"], v["sheet"]
        on_plan = f"has no {mark} here" if what == "more" else f"says {other or mark}"
        on_elev = "shows a bare wall here" if what == "fewer" else f"says {mark}"
        places.append(pd._place(dict(pp["page"], label=pp["sheet"]), _box(d["q"], pp["ppf"]), "" if what == "more" else other or mark, "flagged",
                                f"On the plan {pp['sheet']}, {floors_said([d['floor']])}, it {on_plan}"))
        places.append(pd._place(dict(ep["page"], label=el), _box(d["e"], v["ppf"]), "" if what == "fewer" else mark, "reference",
                                f"On the elevation {el} it {on_elev}"))
        out.append(pd._item(KIND, pp["sheet"], f"{what}:{v['side']}:{other}:{mark}", track, line, places, floors=sorted(per, key=_rank), marks=[x for x in (other, mark) if x]))
    return out


def _apart(found: Sequence[Dict[str, Any]], views: Sequence[Dict[str, Any]], pd, track: str) -> List[Dict[str, Any]]:
    """One line for two elevations of one wall that differ: which of them holds is not known, so the plan is held to neither."""
    groups: Dict[Tuple, List[Dict[str, Any]]] = defaultdict(list)
    for d in found:
        a, b = (views[d["view"]]["sheet"]["sheet"], d["mark"], d["e"], views[d["view"]]), (d["twin"]["sheet"]["sheet"], d["plan_mark"], d["q"], d["twin"])
        if a[1] and b[1]:
            a, b = sorted((a, b), key=lambda s: pd._sheet_sort_key(s[0]))
        groups[(d["view"], id(d["twin"]), a[0], a[1], b[0], b[1])].append((d, a, b))
    out = []
    for (i, _t, on, mark, off, other), ds in groups.items():
        v, n, per = views[i], len(ds), Counter(d["floor"] for d, _a, _b in ds)
        floors = sorted(per, key=_rank)
        where = f"{v['wall'].capitalize() + ', ' if v['wall'] else ''}{floors_said(floors)}"
        each = f", {per.most_common(1)[0][1]} on each floor" if len(per) > 1 and len(set(per.values())) == 1 else ""
        line = (f"{where[0].upper()}{where[1:]}: the elevations {_sheets([on, off])} differ here: {n} place{' is' if n == 1 else 's are'} marked {mark} on {on} and "
                f"{other + ' on ' + off if other else 'have no mark on ' + off if n > 1 else 'has no mark on ' + off}{each}. Ask the architect which one is right.")
        _d, a, b = min(ds, key=lambda x: _rank(x[0]["floor"]))
        places = [pd._place(dict(e[3]["sheet"]["page"], label=e[0]), _box(e[2], e[3]["ppf"]), e[1], role, f"On the elevation {e[0]} it {'says ' + e[1] if e[1] else 'has no mark here'}")
                  for e, role in ((a, "flagged"), (b, "reference"))]
        out.append(pd._item(KIND, on, f"apart:{v['side']}:{off}:{mark}:{other}", track, line, places, floors=floors, marks=[x for x in (mark, other) if x]))
    return out


def _counts_said(where: str, ds: Sequence[Dict[str, Any]], mark: str, plans, views, kind: str) -> str:
    """"South, 2nd floor: 17 W-15 on the plan and 18 on the elevations." where that is so of every floor named"""
    said = {(sum(1 for q in d["plan"]["marks"] if q["flat"] == _flat(mark)),
             sum(1 for v in views for m in v["marks"] if m["storey"] == d["floor"] and m["flat"] == _flat(mark))) for d in ds}
    if len(said) != 1:
        return f"{where}: the plans and the elevations do not show the same number of {mark}."
    a, b = said.pop()
    n_floors = len({d["floor"] for d in ds})
    return f"{where}: {a} {mark} on the plan and {b} on the elevations{' of each floor' if n_floors > 1 else ''}."


def _feet(inches: float) -> str:
    n = int(round(inches))
    return f"{n // 12}'-{n % 12}\""


# ── the pages ──────────────────────────────────────────────────────────────

def _lines_of(page: Any):
    """((x0, y0), (x1, y1)) of every straight line drawn on a page, a rectangle's four sides among them"""
    for d in page.drawings or []:
        for it in d.get("items") or []:
            if it[0] == "l":
                yield it[1], it[2]
            elif it[0] == "re":
                x0, y0, x1, y1 = it[1]
                yield from (((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0)))
            elif it[0] == "c":
                xs, ys = [q[0] for q in it[1:]], [q[1] for q in it[1:]]
                yield (min(xs), min(ys)), (max(xs), max(ys))


def elevation_sheet(page: Dict[str, Any], pg: Any, known: Dict[str, str], floors: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """One sheet of elevations: every known mark that stands alone on it, outside a table, with its floor. `known`: {flat mark: kind}."""
    from lib import plan_tag_symbols as pts
    from lib.plan_scale import text_lines
    boxes = pg.directed_word_boxes
    lines = text_lines(boxes)
    alone = [(ln["text"], tuple(ln["bbox"])) for ln in lines] + [(b[0], tuple(b[1:5])) for b in boxes if b[5] != "ltr"]
    got = [(t, b) for t, b in alone if _flat(t) in known]
    if got:
        regions = pts.proven_schedule_regions(pg)
        like = pts.schedule_like_places(pg, sorted({t for t, _b in got}), boxes=boxes)
        got = [(t, b) for t, b in got if not pts.in_proven_region((t, *b, "ltr"), regions) and not any(
            abs((b[0] + b[2]) / 2 - x) < 8 and abs((b[1] + b[3]) / 2 - y) < 8 for x, y in like.get(t) or [])]
    marks = [{"mark": known[_flat(t)][0], "flat": _flat(t), "kind": known[_flat(t)][1], "x": (b[0] + b[2]) / 2, "y": (b[1] + b[3]) / 2, "box": list(b),
              "storey": storey_at(floors, (b[1] + b[3]) / 2) if floors else None} for t, b in got]

    def strokes():
        reach = 5.0 * (floors or {"ppf": 1e9})["ppf"]
        return [((a[0] + b[0]) / 2, min(a[1], b[1]), max(a[1], b[1])) for a, b in _lines_of(pg) if abs(a[0] - b[0]) < 0.6 and abs(a[1] - b[1]) >= reach]

    def spots():
        return [(min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])) for a, b in _lines_of(pg)] + [tuple(b[1:5]) for b in boxes]
    return {"sheet": str(page.get("sheet_number") or ""), "page": page, "title": page.get("sheet_title"),
            "titles": [(ln["text"], (ln["bbox"][0] + ln["bbox"][2]) / 2) for ln in lines if _FACADE.search(ln["text"])],
            "ppf": (floors or {}).get("ppf"), "levels": len({s for s, _ft, _x, _y in level_marks(boxes) if _ft is not None}), "marks": marks, "strokes": strokes, "spots": spots}


def schedule_sizes(schedules: Sequence[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """{flat mark: what the schedules say of it}: its size as printed, its width, whether it is a pair, and whether it is an inside door.
    A mark two rows describe is left out."""
    from lib import plan_schedule_any as psa
    out: Dict[str, Dict[str, Any]] = {}
    twice: set = set()
    for s in schedules:
        name = re.sub(r"\s+", " ", str(s.get("name") or "")).strip().upper()
        if not re.search(r"DOOR|WINDOW|LOUVER|LOUVRE", name) or not s.get("rows"):
            continue
        for e in psa.read_entries(name, s.get("columns") or [], s["rows"])["entries"]:
            said = str(e.get("size_text") or "").strip() or " x ".join(str(x) for x in (e.get("width_said"), e.get("height_said")) if x)
            kind = str(e.get("type") or "").upper()
            row = {"said": re.sub(r"''|\u201d|\u2033", '"', said), "width_in": e.get("width_in"), "pair": bool(e.get("pair")), "qty": e.get("qty"),
                   "inside": bool(re.search(r"\bINT(?:ERIOR|\.)?\b", kind)) and not re.search(r"\bEXT", kind)}
            flat = _flat(e["mark"])
            if out.setdefault(flat, row) != row:
                twice.add(flat)
    return {k: v for k, v in out.items() if k not in twice}


def read(plans_read: Sequence[Tuple[str, Dict[str, Any]]], pages: Sequence[Dict[str, Any]], open_page: Callable[[Dict[str, Any]], Any],
         rows: Sequence[Dict[str, Any]], health: Sequence[Dict[str, Any]], schedules: Sequence[Dict[str, Any]], check: str,
         track: str = "filed") -> Tuple[Optional[List[Dict[str, Any]]], List[Dict[str, Any]]]:
    """(the facts, the contradictions) of one drawing set as it was read. `plans_read`: [(sheet, page)] of the plans whose tags were read."""
    from lib import plan_scale
    from lib.plan_schedule_exact import levels_of
    by_file: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for p in pages:
        if is_elevation(p):
            by_file[str(p.get("file_id"))].append(p)
    facts, found = [], []
    for file_id, elevs in sorted(by_file.items()):
        mine = [(s, p) for s, p in plans_read if str(p.get("file_id")) == file_id]
        tags = {s: _plan_marks(s, p, open_page, rows, health) for s, p in mine}
        known: Dict[str, Tuple[str, str]] = {}
        for ms in tags.values():
            for m in ms:
                known.setdefault(m["flat"], (m["mark"], m["kind"]))
        known = {k: v for k, v in known.items() if re.fullmatch(r"[A-Z]+\d+[A-Z]?", k)}
        if not known:
            continue
        opened = [(p, open_page(p)) for p in elevs]
        feet: Dict[str, float] = {}
        for _p, pg in opened:
            for k, v in ((floors_of(pg.directed_word_boxes) or {}).get("feet") or {}).items():
                feet.setdefault(k, v)
        sheets = [elevation_sheet(p, pg, known, floors_of(pg.directed_word_boxes, feet)) for p, pg in opened]
        if sum(len(s["marks"]) for s in sheets) < FIT_MARKS:
            continue
        plans = []
        for s, p in mine:
            floors = list(dict.fromkeys("roof" if f == "bulkhead" else "1" if f == "ground" else str(f) for f in levels_of(p)))
            ms = [m for m in tags[s] if m["flat"] in known]
            ppi = plan_scale.proven_ppi(plan_scale.read_sheet(open_page(p))) if ms and floors else None
            if ppi:
                plans.append({"sheet": s, "page": p, "floors": floors, "ppf": 12 * ppi, "marks": ms, "others": _others(s, open_page(p), tags[s], rows, health, check),
                              "openings": _openings(open_page(p), ppi)})
        for s in sheets:                                       # an elevation whose levels are not proven: its marks are of no known floor
            s["ppf"] = s["ppf"] or 1.0
        got, more = compare(plans, sheets, schedule_sizes(schedules), track) if plans else (None, [])
        if got:
            facts.append(got)
            found += more
    return facts or None, found


def _plan_marks(sheet: str, page: Dict[str, Any], open_page, rows: Sequence[Dict[str, Any]], health: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Every door and window tag counted on one plan, with its place: the schedule's marks, the marks no schedule lists, and the marks of a
    set with no readable schedule."""
    from lib.plan_openings import tag_symbols_of
    from lib.plan_spot_questions import noun
    out: List[Dict[str, Any]] = []

    def put(mark, kind, x, y, box=None):
        out.append({"mark": str(mark), "flat": _flat(mark), "kind": kind, "x": float(x), "y": float(y), "box": [float(v) for v in box] if box else None})
    for r in rows:
        px = r.get("payload") or {}
        if r.get("glyph_status") == "resolved" and r.get("label") and str(r.get("sheet_number")) == sheet and px.get("label_at"):
            put(r["label"], noun(px.get("family")), *px["label_at"], px.get("symbol_bbox"))
    for h in health:
        if str(h.get("sheet")) != sheet:
            continue
        if h.get("kind") == "plan_tag_not_in_schedule" and (h.get("proven") or {}).get("count"):
            # (every counted place of it, which each of the sheet's items has: `printed_at` is the item's own)
            every = [(p["x"], p["y"]) for p in h["proven"].get("places") or [] if isinstance(p, dict)] or h.get("printed_at") or []
            for x, y in every:
                if not any(m["mark"] == str(h["subject"]) and math.dist((m["x"], m["y"]), (x, y)) < 2 for m in out):
                    put(h["subject"], noun(h.get("family")) if h.get("family") else str(h.get("noun") or "door"), x, y)
        elif h.get("kind") == "tags_counted_from_plans" and h.get("class") == "mark" and h.get("counted"):
            at = [t for t in tag_symbols_of(open_page(page))["symbols"] if t["text"] == h["subject"] and not t["table"]]
            if len(at) == int(h.get("count") or 0):
                for t in at:
                    put(h["subject"], str(h.get("kind_of") or "door"), t["x"], t["y"], t["box"])
    return out


def _openings(pg: Any, ppi: float) -> Callable[[float, float, bool], List[float]]:
    """What gives the lines of the openings a tag may stand at: how far across the sheet the wall runs in which an opening is drawn beside
    the tag (its two ends capped, each with the wall running on from it). `flat`: the wall runs along the sheet, not up it."""
    from lib.plan_door_leaves import _walls_of
    walls: List[Any] = []

    def lines(x: float, y: float, flat: bool) -> List[float]:
        if not walls:
            walls.append(_walls_of(pg, ppi))
        w, u = walls[0], (1.0, 0.0) if flat else (0.0, 1.0)
        back, a_, d_ = (-u[0], -u[1]), 0 if flat else 1, 1 if flat else 0
        at, deep, starts, ends = (x, y)[a_], (x, y)[d_], [], []
        for a, b, _w, n in w.near((x, y), 14 * 12 * ppi):
            lo, hi = sorted((a[d_], b[d_]))
            if not 3 * ppi <= n <= 16 * ppi or abs(a[a_] - b[a_]) > 0.07 * n or abs((lo + hi) / 2 - deep) > WALL_FT * 12 * ppi:
                continue
            for way, into in ((back, starts), (u, ends)):
                if w._face(a, way, 0) or w._face(b, way, 0):
                    into.append(((a[a_] + b[a_]) / 2, lo, hi))
        got = {round((l0 + h0 + l1 + h1) / 4, 1) for s0, l0, h0 in starts for s1, l1, h1 in ends if 14 * ppi <= s1 - s0 <= 170 * ppi
               and s0 - 6 * ppi <= at <= s1 + 6 * ppi and min(h0, h1) - max(l0, l1) >= 0.5 * min(h0 - l0, h1 - l1)}
        return sorted(got)
    return lines


def _others(sheet: str, pg: Any, marks: Sequence[Dict[str, Any]], rows: Sequence[Dict[str, Any]], health: Sequence[Dict[str, Any]], check: str) -> List[List[float]]:
    """What else on a plan may be a door's or window's tag: outlines the reading left open or set aside, the openings drawn with no tag it
    could read, and every other text that is written as the plan's marks are (their letters, then a number)"""
    mine = [(m["x"], m["y"]) for m in marks]
    at = [(p["x"], p["y"]) for h in health if h.get("kind") == check and str(h.get("sheet")) == sheet for p in [*(h.get("places") or []), *(h.get("excused") or [])]]
    for r in rows:
        px = r.get("payload") or {}
        b = px.get("symbol_bbox")
        if str(r.get("sheet_number")) == sheet and r.get("glyph_status") != "resolved" and (b or px.get("label_at")):
            at.append(tuple(px["label_at"]) if px.get("label_at") else ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2))
    letters = {re.match(r"[A-Z]*", m["flat"]).group(0) for m in marks}
    like = re.compile(rf"(?:{'|'.join(sorted(map(re.escape, letters), key=len, reverse=True))})\d+[A-Z]?")
    at += [((b[1] + b[3]) / 2, (b[2] + b[4]) / 2) for b in pg.directed_word_boxes if like.fullmatch(_flat(b[0]))]
    return [[x, y] for x, y in at if not any(abs(x - a) < 6 and abs(y - b) < 6 for a, b in mine)]


def put(health: List[Dict[str, Any]], got: Optional[List[Dict[str, Any]]], found: Sequence[Dict[str, Any]], check: str) -> None:
    """The facts, on the first sheet's own item of this reading (or the first count of its plans' tags), and the contradictions beside them."""
    item = next((h for k in (check, "tags_counted_from_plans") for h in health if h.get("kind") == k), None) if got else None
    if item is not None:
        item[FACTS] = got
    health.extend(found)


# ── what the counts say of it ──────────────────────────────────────────────

#: a row's own words: why its count is not exact, as the elevations have it (its sheet's, its set's), and whether the two drawings say two things
SECOND, SECOND_ANY, DIFFERS, DIFFERS_ANY = "second", "second_any", "differs", "differs_any"
_APART = "the app could not match every one of them with the elevations"
_UNEVEN = "the elevations do not show the same number on each floor of this sheet"
#: what they say where they were compared and it did not come out: the plans' number does not stand on its own either (lib.plan_counted_on_plans)
UNCLEAR = (_APART, _UNEVEN)
_INSIDE = "no elevation can show inside doors, and the schedule gives no number"


def _why_open(flat: str, floors: Sequence[Dict[str, Any]], adrift: bool, inside: bool, whole: bool) -> Tuple[str, bool]:
    """(why the plans' number of a mark is not exact, whether the two drawings disagree), of its floors as they were compared"""
    renamed: Dict[Tuple[str, str, str], List[str]] = defaultdict(list)
    more: List[str] = []
    fewer: List[str] = []
    for f in floors:
        for what, mark, other, sheet, kind in f["differs"]:
            if what == "renamed":
                renamed[(other, mark, kind)].append(sheet)
            else:
                (more if what == "more" else fewer).append(sheet)
    n, shown, extra = (sum(f[k] for f in floors) for k in ("plan", "shown", "more"))
    said = []
    for (other, mark, kind), on in sorted(renamed.items()):
        many = f"{len(on)} {kind if len(on) == 1 else kind + 's'}"
        said.append(f"the plan{'s call' if whole else ' calls'} {many} {other}, the elevation{'s' if len(set(on)) > 1 else ''} {_sheets(on)} {mark}: "
                    f"{many}, type not certain, ask the architect")
    if more:
        said.append(f"the plan{'s show' if whole else ' shows'} {n} and the elevations {shown + extra} ({_sheets(more)}), ask the architect" if n == shown and not renamed else
                    f"the elevations show {len(more)} more that the plan{'s do' if whole else ' does'} not ({_sheets(more)}), ask the architect")
    if fewer:
        said.append(f"where the plan{'s have' if whole else ' has'} {len(fewer)} of them the elevation {_sheets(fewer)} shows a bare wall, ask the architect")
    if said:
        return ", and ".join(said), True
    if extra or adrift or any(f.get("unsure") for f in floors):
        return _APART, False
    if not shown:
        return (_INSIDE if inside else "the app found none of them on the elevations, and no second drawing that gives the number"), False
    left = n - shown
    if not left:                                               # (what keeps it "at least" is something else, and that is said)
        return "", False
    window = any(f.get("window") for f in floors)
    if window and left == sum(f.get("hidden") or 0 for f in floors):
        return f"the elevations show {shown} of the {n}, the other{'s are in walls' if left > 1 else ' is in a wall'} no elevation shows", False
    # (an opening may be drawn there and its tag left off: only what was found is said)
    return (f"the elevations show {shown} of the {n} with a tag, and the app found none for the other {left if left > 1 else 'one'} "
            f"({'' if window else 'inside the building, '}in a court or recess, or drawn there with no tag)"), False


class _Said:
    """One drawing set's elevations beside the counts as they stand now."""

    def __init__(self, got: Sequence[Dict[str, Any]], closed):
        self.closed = closed
        self.adrift = {m for f in got for m in f.get("adrift") or []}
        self.inside = {m for f in got for m in f.get("inside") or []}
        self.of = {(e["sheet"], e["mark"]): e for f in got for e in f.get("marks") or []}
        self.ok: Dict[Tuple[str, str], bool] = {}

    def look(self, sheet: str, mark: str, at: Sequence[Sequence[float]]) -> Optional[Dict[str, Any]]:
        """What the elevations say of one mark's count on one sheet, or None when its plan was not compared. `at`: its places now."""
        flat = _flat(mark)
        e = self.of.get((sheet, flat))
        if e is None or not e["floors"]:
            return None
        same = len(at) == len(e["at"]) and all(any(abs(x - a) < 2 and abs(y - b) < 2 for a, b in e["at"]) for x, y in at)
        whole = same and all(f["shown"] == f["plan"] and not f["more"] and not f["differs"] for f in e["floors"])
        out = {"n": len(at), "floors": e["floors"], "by": sorted({s for f in e["floors"] for s in f["by"]}), "same": same,
               "ok": whole and flat not in self.adrift and not self.closed(sheet, mark)}
        why, differs = _why_open(flat, e["floors"][:1], flat in self.adrift, flat in self.inside, False)
        if any(not _alike(f, e["floors"][0]) for f in e["floors"]):
            why, differs = _UNEVEN, any(f["differs"] for f in e["floors"])
        out.update(why=why if same or differs or self.absent(flat, e["floors"]) else _APART, differs=differs)
        return out

    def building(self, mark: str, looks: Dict[str, Optional[Dict[str, Any]]]) -> Tuple[str, bool, bool]:
        """(why the set's number of a mark is not exact, whether the drawings disagree, whether an elevation shows more of it on a floor
        whose plan has none); no words when a plan of it was not compared"""
        flat = _flat(mark)
        lone = [f for (sheet, m), e in self.of.items() if m == flat and sheet not in looks for f in e["floors"] if f["more"] or f["differs"]]
        if any(k is None for k in looks.values()) or not looks:
            return "", False, bool(lone)
        why, differs = _why_open(flat, [f for k in looks.values() for f in k["floors"]] + lone, flat in self.adrift, flat in self.inside, True)
        same = all(k["same"] for k in looks.values()) or self.absent(flat, [f for k in looks.values() for f in k["floors"]])
        return why if differs or same else _APART, differs, bool(lone)

    def absent(self, flat: str, floors: Sequence[Dict[str, Any]]) -> bool:
        """No elevation has this mark anywhere: that is so whatever the places of the plans' tags are."""
        return flat not in self.adrift and not any(f["shown"] or f["more"] for f in floors)


def _alike(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    return all(a[k] == b[k] for k in ("plan", "shown", "more", "differs"))


def settle(records: Sequence[Dict[str, Any]], *, check: str, refused: str, unlisted: str) -> List[Dict[str, Any]]:
    """The records with "at least" lifted from every count the elevations show place by place, and put on every one they contradict;
    a count that stays "at least" for want of a second drawing says what the elevations do show of it.

    WHAT THE APP KNOWS TO BE MISSING IS NOT CLOSED BY THEM (ruling 2026-12-31): a door of the type drawn with no tag, a plan that may show the
    floor and was not read, a title that is not proven, a place that waits. The elevations then show the tags that were read, and no more."""
    from lib import plan_counted_on_plans as pcp
    from lib import plan_schedule_exact as pse
    from lib.plan_spot_questions import noun
    facts_of = {pse._track(h): h[FACTS] for h in records if h.get("record_type") == "set_health" and h.get(FACTS)}
    if not facts_of or any(h.get("record_type") == "set_health" and h.get("kind") == pse._CHANGED for h in records):
        return list(records)
    change: Dict[int, Dict[str, Any]] = {}
    plans = pcp.plans_of(records, check=check, refused=refused, unlisted=unlisted)

    def gaps(track, mark, kind, sheets):
        """({sheet: what its count is known to want}, the same of the building's)"""
        own = plans.get(track)
        if own is None:
            return {sh: pcp.NOT_CHECKED for sh in sheets}, pcp.NOT_CHECKED
        here = {sh: own.gap(sh, kind, mark) for sh in sheets}
        return here, next((w for w in here.values() if w), "") or own.of_building(list(sheets), kind, mark, True)
    for track, got in facts_of.items():
        health = [h for h in records if h.get("record_type") == "set_health" and pse._track(h) == track]
        rows = [r for r in records if r.get("record_type", "glyph") == "glyph" and isinstance(r.get("payload"), dict) and r["payload"].get("kind") == "opening"
                and r.get("label") and r.get("glyph_status") == "resolved" and pse._track(r["payload"]) == track]
        shut = pse._Read({}, rows, health, check, refused, unlisted)
        s = _Said(got, shut.closed)
        by: Dict[str, Dict[str, List[Dict[str, Any]]]] = defaultdict(lambda: defaultdict(list))
        for r in rows:
            by[str(r["label"])][str(r.get("sheet_number"))].append(r)
        for mark, sheets in by.items():
            looks = {sh: s.look(sh, mark, [r["payload"].get("label_at") or (-1, -1) for r in rs]) for sh, rs in sheets.items()}
            family = str(next(iter(sheets.values()))[0]["payload"].get("family") or "")
            _tell(change, sheets, looks, lambda x: x["payload"], s.building(mark, looks), *gaps(track, mark, noun(family), sheets))
        # the marks no schedule lists, and those of a set with no readable schedule, are counted on the sheets' own items
        items: Dict[Tuple[str, str], Dict[str, List[Dict[str, Any]]]] = defaultdict(lambda: defaultdict(list))
        for h in health:
            if h.get("kind") == unlisted and (h.get("proven") or {}).get("count") and not h.get("also_in") and not h.get("outside") \
                    or h.get("kind") == "tags_counted_from_plans" and h.get("class") == "mark" and h.get("counted"):
                items[(str(h["kind"]), str(h.get("subject")))][str(h.get("sheet"))].append(h)
        for (kind, mark), sheets in items.items():
            looks = {}
            for sh, hs in sheets.items():
                e = s.of.get((sh, _flat(mark))) or {}
                n = sum(int((h.get("proven") or h).get("count") or 0) for h in hs)
                at = [p for h in hs for p in h.get("printed_at") or []] if kind == unlisted else (e.get("at") or [])
                looks[sh] = s.look(sh, mark, at if len(at) == n else [])
            one = next(iter(sheets.values()))[0]
            named = noun(one.get("family")) if one.get("family") else str(one.get("kind_of") or one.get("noun") or "door").split()[0]
            _tell(change, sheets, looks, lambda x: x, s.building(mark, looks), *gaps(track, mark, named, sheets))
    out = []
    for r in records:
        new = change.get(id(r))
        if new is None:
            out.append(r)
        elif r.get("record_type") == "set_health":
            out.append(_with(r, new))
        else:
            out.append(dict(r, payload=_with(r["payload"], new)))
    return out


def _with(px: Dict[str, Any], new: Dict[str, Any]) -> Dict[str, Any]:
    gone = [k for k, v in new.items() if v is None]
    return {k: v for k, v in dict(px, **new).items() if k not in gone}


def _waits(px: Dict[str, Any]) -> bool:
    """A place somewhere in the set that may be this tag has no answer. (`waiting_any` is written only beside another reason; where it
    is not, an open total that is not open for want of a second drawing is open for that.)"""
    return bool(px.get("waiting_any", px.get("open_any") and not px.get("alone_any")) and not px.get("unlooked_any"))


def _tell(change: Dict[int, Dict[str, Any]], sheets: Dict[str, List[Dict[str, Any]]], looks: Dict[str, Optional[Dict[str, Any]]], of,
          whole: Tuple[str, bool, bool], gaps: Dict[str, str], gap_any: str) -> None:
    """What changes on the rows of one mark, sheet by sheet and for the building. `gaps`, `gap_any`: what each of the numbers is known to want."""
    from lib.plan_counted_on_plans import WHY, WHY_ANY
    rows = [of(r) for rs in sheets.values() for r in rs]
    held = lambda sh: any(of(r).get("open") for r in sheets[sh])                     # noqa: E731
    # (only the second drawing is missing, or the app could not look for more tags: anything else that holds a count open still does)
    only = lambda px, end: not any(px.get(x + end) for x in ("untagged", "doubt")) and px.get("count_basis") != "tag_symbol_ocr" and (            # noqa: E731
        not px.get("open" + end) or bool(px.get("alone" + end) or px.get("unlooked" + end)))
    shown = {sh: bool(k and k["ok"]) and all(only(of(r), "") for r in sheets[sh]) for sh, k in looks.items()}
    good = {sh: ok and not gaps[sh] for sh, ok in shown.items()}
    # the building's number is the sum of its floors': each shown by the elevations, or exact before
    fits = all(shown[sh] or not held(sh) and not (looks[sh] or {}).get("differs") for sh in sheets) and any(shown.values()) and not whole[2] and not any(
        _waits(px) or px.get("unasked_any") or not only(px, "_any") for px in rows)
    every = fits and not gap_any
    n = sum(k["n"] * len(k["floors"]) for k in looks.values() if k)
    by = _sheets([s for k in looks.values() if k for s in k["by"]])
    for sh, rs in sheets.items():
        k = looks[sh]
        for r in rs:
            px, new = of(r), {}
            if k and k["differs"]:
                new.update({"open": True, **({} if px.get("open") else {"alone": True}), "exact": None, SECOND: k["why"], DIFFERS: True})
            elif good[sh] and (px.get("open") or "open" not in px):
                new.update({"open": False, "alone": None, "unlooked": None,
                            "exact": f"the plan {sh} and the elevation{'s' if len(k['by']) > 1 else ''} {_sheets(k['by'])} show the same number: {k['n']}"})
            elif shown[sh] and px.get("open"):                  # (its own reason, in place of "only the plans say it" or "could not look")
                new.update({"alone": True, "unlooked": None, WHY: gaps[sh]})
            elif k and px.get("open"):
                new[SECOND] = k["why"]
            if whole[1]:
                new.update({"open_any": True, **({} if px.get("open_any") else {"alone_any": True}), "exact_any": None, SECOND_ANY: whole[0], DIFFERS_ANY: True})
            elif every and (px.get("open_any") or "open_any" not in px) and all(looks.values()):
                new.update({"open_any": False, "alone_any": None, "unlooked_any": None, "exact_any": f"the plans and the elevations ({by}) show the same number: {n}"})
            elif every and px.get("open_any"):
                new.update({"open_any": False, "alone_any": None, "unlooked_any": None, "exact_any": "the number of every floor is exact"})
            elif fits and px.get("open_any"):
                new.update({"alone_any": True, "unlooked_any": None, WHY_ANY: gap_any})
            elif px.get("open_any") and whole[0]:
                new[SECOND_ANY] = whole[0]
            if new:
                change[id(r)] = new
