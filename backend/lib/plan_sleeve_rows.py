"""PIPES DRAWN SIDE BY SIDE UNDER ONE NOTE: which of them go through the slab.

A note may say 8" SD UP on one line and 4" SD DN on the next, beside two circles. Its words are for one circle each, never for both. Two things settle
which circle is which, and only for what they show:
  - the plan of the floor below. A circle that stands right over a pipe that goes up from there comes through this slab. When as many circles do so as the
    note has lines that go down, the others start on this floor;
  - a person, who says that the circles stand in the order of the lines: then each circle has its OWN line, for its way, its size and its service.

Pure: marks in, plain data out."""
from __future__ import annotations

import math
from collections import defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

from lib import plan_sleeve_sizes as Z

#: a circle stands right over a pipe when it is nearer to it than this share of the distance between two circles of the row
RIGHT_OVER = 0.4


def texts(row: Dict[str, Any]) -> List[str]:
    """The lines of a row's note in their order; [] when they stand on two sides of the tag, where no order is one order."""
    if row.get("note_lines"):
        return [str(x) for x in row["note_lines"]]
    sides = [ls for ls in (row.get("note_strokes") or {}).values() if ls]
    return [str(x) for x in sides[0]] if len(sides) == 1 else []


def lines(row: Dict[str, Any]) -> List[Optional[dict]]:
    ends = row.get("drops_end") or ()                        # a drop that ends at its fixture goes no way through a slab (lib.plan_drops)
    got = [Z.parse_line(t) or Z.way_line(t) for t in texts(row)]
    return [dict(p, ways=(), ends=True) if p and p["text"] in ends else p for p in got]


def drops(row: Dict[str, Any]) -> List[int]:
    """The lines of a note that are drops which end at their fixture."""
    return [i for i, p in enumerate(lines(row)) if p and p.get("ends")]


def own(row: Dict[str, Any], i: int) -> Dict[str, Any]:
    """The row with the note cut down to one line: what the other lines say is of other pipes."""
    return dict(row, note_lines=[texts(row)[i]], note_strokes=None, note_ocr=None, own_line=True)


def can_order(m: Any) -> bool:
    """Whether the note has one line for each circle of the row."""
    i, n = m.group_at or (None, None)
    return bool(m.group and m.rows and i is not None and n == len(m.group) == len(texts(m.rows[0])))


def in_order(m: Any) -> bool:
    """A person said that the circles stand in the order of the note: the mark takes its own line. False when the note has not one line for each circle."""
    if not can_order(m):
        return False
    i, ls = m.group_at[0], lines(m.rows[0])
    say = {w for p in ls if p for w in p["ways"]}
    m.service, m.group = m.group[i], None
    m.rows = [own(m.rows[0], i)]
    m.ways, m.some = (ls[i]["ways"] if ls[i] else None) or None, ()
    m.own = {"line": texts(m.rows[0])[0], "others_go_down": Z.DOWN in say}
    m.through_roof = bool(ls[i] and ls[i]["through_roof"])
    return True


def _services(m: Any, way: str) -> List[str]:
    if m.service:
        return [m.service]
    ls = [p for p in lines(m.rows[0]) if p] if m.rows else []
    return list(dict.fromkeys(p["service"] for p in ls if way in p["ways"] and p["service"])) or list(m.group or ())


#: the pipes of two floors that stand off one another by one and the same step: within this (inches), so many, and so many more than for any other step
STEP_IN, STEP_MIN, STEP_MORE = 0.5, 8, 1.5


def one_step(here: Sequence[Any], lows: Sequence[Any], alike, sh: dict, ppi: float, reach_in: float) -> Optional[Dict[str, Any]]:
    """{"dx", "dy" (points), "n"}: the one step by which the pipes of the floor below stand off those of this floor, when one step fits far more of them than
    any other. Risers are plumb, so it is the two sheets that are off, not the pipes. In a row of pipes at even distances a wrong step fits many too: then
    none is given."""
    V = [((q.at[0] - sh["dx"] - m.at[0]) / ppi, (q.at[1] - sh["dy"] - m.at[1]) / ppi) for m in here for q in lows if alike(m, q)]
    V = [v for v in V if math.hypot(*v) <= reach_in]
    if len(V) < STEP_MIN:
        return None
    n = [sum(1 for w in V if math.dist(v, w) <= STEP_IN) for v in V]
    k = max(range(len(V)), key=lambda i: (n[i], -math.hypot(*V[i])))
    other = max((c for v, c in zip(V, n) if math.dist(v, V[k]) > 2 * STEP_IN), default=0)
    if n[k] < STEP_MIN or n[k] < STEP_MORE * other:
        return None
    near = [w for w in V if math.dist(V[k], w) <= STEP_IN]
    return {"dx": sum(w[0] for w in near) / len(near) * ppi, "dy": sum(w[1] for w in near) / len(near) * ppi, "n": len(near)}


def right_over(here: Sequence[Any], lows: Sequence[Any], row_of, alike, sh: Optional[dict], ppi: float, reach_in: float) -> Dict[int, Tuple[int, float]]:
    """{circle of a row on this floor: (the pipe of the floor below it stands right over, how far off in inches)}: each the nearest of the other, both ways, and
    nearer than any neighbour in the row could be."""
    if not sh:
        return {}
    rows = defaultdict(list)
    for i, m in enumerate(here):
        if row_of(m):
            rows[row_of(m)].append(i)
    at = [(q.at[0] - sh["dx"], q.at[1] - sh["dy"]) for q in lows]
    out: Dict[int, Tuple[int, float]] = {}
    for g in rows.values():
        gaps = [math.dist(here[a].at, here[b].at) for k, a in enumerate(g) for b in g[k + 1:]]
        reach = min([reach_in * ppi] + [RIGHT_OVER * v for v in gaps if v > 0])
        for i in g:
            c = sorted((math.dist(at[j], here[i].at), j) for j, q in enumerate(lows) if alike(here[i], q))
            if c and c[0][0] <= reach and min(g, key=lambda k: math.dist(at[c[0][1]], here[k].at)) == i:
                out[i] = (c[0][1], c[0][0] / ppi)
    return out


def settled_by_below(here: Sequence[Any], lows: Sequence[Any], over: Dict[int, Tuple[int, float]], row_of, low_name: Optional[str], beside: Optional[Dict[int, set]] = None) -> Dict[int, Dict[str, Any]]:
    """{circle: {"what": "comes" | "starts" | "open", "low", "among": the services it can be, "line": its own line when only one is left, "why"}} for the rows
    whose note says that only some of their pipes go down. `beside`: {circle: the pipes of the floor below within reach of it}."""
    rows = defaultdict(list)
    for i, m in enumerate(here):
        if row_of(m) and m.group and Z.DOWN in (m.some or ()):
            rows[row_of(m)].append(i)
    out: Dict[int, Dict[str, Any]] = {}
    for g in rows.values():
        m = here[g[0]]
        ls = lines(m.rows[0])
        n = int(m.rows[0].get("row_size") or 0)
        if not ls or None in ls or len(ls) != n or len(g) != n:
            continue
        down = [k for k, p in enumerate(ls) if Z.DOWN in p["ways"]]
        rest = [k for k in range(n) if k not in down]
        up = [i for i in g if i in over and Z.UP in (lows[over[i][0]].ways or ()) + tuple(lows[over[i][0]].some or ())]
        if len(up) < len(down):                          # circles below whose note could not be read stand for pipes that come up, when they are just as many as are missing
            bare = [i for i in g if i in over and i not in up and not (lows[over[i][0]].ways or lows[over[i][0]].some)]
            up += bare if len(up) + len(bare) == len(down) else []
        rise = "go up from" if all(lows[over[i][0]].ways or lows[over[i][0]].some for i in up) else "are drawn on"
        one = lambda ks: {"among": list(dict.fromkeys(ls[k]["service"] for k in ks if ls[k]["service"])), "line": ks[0] if len(ks) == 1 else None}
        note = f"{m.sheet} says that {len(down)} of the {n} pipes of this row go down"
        for i in g:
            low = lows[over[i][0]] if i in over else None
            if len(up) > len(down):
                out[i] = {"what": "open", "low": low, **one(list(range(n))), "why": f"{note}, and {len(up)} of them stand over pipes that go up from {low_name}: which of them come through this slab, the drawings do not say"}
            elif i in up:
                got = one(down)
                can = [s for s in got["among"] if s in _services(low, Z.UP)]
                sure = Z.UP in (low.ways or ())
                k = [q for q in down if ls[q]["service"] in can] if can else []
                out[i] = {"what": "comes", "low": low, "among": can or got["among"], "line": k[0] if len(k) == 1 else got["line"], "sure": sure,
                          "why": f"{note}, and this one stands right over a pipe that {'goes up from' if low.ways or low.some else 'is drawn on'} {low_name}"}
            elif len(up) == len(down):
                out[i] = {"what": "starts", "low": None, **one(rest), "why": f"{note}, and {'those are' if len(down) > 1 else 'that is'} the {str(len(down)) + ' that stand' if len(down) > 1 else 'one that stands'} over pipes that {rise} "
                                                                             f"{low_name}. Nothing stands under this one: it starts on this floor"}
            elif not up and (k := len(set().union(*((beside or {}).get(x, set()) for x in g)))):
                out[i] = {"what": "open", "low": low, **one(list(range(n))), "why": f"{note}, and {k} pipe{'s' if k > 1 else ''} of {low_name} stand{'' if k > 1 else 's'} beside the row, too far to one side of its circles to tell which is under which: "
                                                                                    "which of them come through this slab, the drawings do not say"}
            else:
                out[i] = {"what": "open", "low": low, **one(list(range(n))), "why": f"{note}. {len(up) or 'None'} of them stand{'s' if len(up) < 2 else ''} over a pipe that goes up from {low_name}, and this one does not: whether it comes through "
                                                                                    "this slab, the drawings do not say"}
    return out


def order_shown(here: Sequence[Any], settled: Dict[int, Dict[str, Any]], row_of) -> Dict[tuple, bool]:
    """{row: whether the circles that start on this floor stand where the lines that do not go down stand in the note}, for the rows the floor below settles."""
    rows = defaultdict(list)
    for i in settled:
        rows[row_of(here[i])].append(i)
    out = {}
    for k, g in rows.items():
        if not all(settled[i]["what"] in ("comes", "starts") for i in g):
            continue
        ls = lines(here[g[0]].rows[0])
        out[k] = {here[i].group_at[0] for i in g if settled[i]["what"] == "starts"} == {n for n, p in enumerate(ls) if Z.DOWN not in p["ways"]}
    return out


def give(m: Any, k: int) -> None:
    """One circle of a row takes one line of the note as its own: the drawings show that this line is of this circle."""
    ls = lines(m.rows[0])
    say = {w for p in ls if p for w in p["ways"]}
    m.service, m.group = ls[k]["service"], None
    m.rows = [own(m.rows[0], k)]
    m.ways, m.some = ls[k]["ways"] or None, ()
    m.own = {"line": texts(m.rows[0])[0], "others_go_down": Z.DOWN in say}
    m.through_roof = bool(ls[k]["through_roof"])


def line_of(m: Any, service: Optional[str]) -> Optional[int]:
    """The one line of the note that names a service; None when none does, or two."""
    ls = lines(m.rows[0]) if service and can_order(m) else []
    got = [k for k, p in enumerate(ls) if p and p["service"] == service]
    return got[0] if len(got) == 1 and None not in ls else None


def way_round(places: Dict[int, int], n: int) -> Optional[str]:
    """How the circles of a row of n stand to the lines of its note, by the circles whose line is known ({place in the row: line}): "as" printed, "back" to
    front, or "no" order. None when nothing is known, or what is known would fit both ways."""
    if not places:
        return None
    fits = [w for w, f in (("as", lambda i: i), ("back", lambda i: n - 1 - i)) if all(f(i) == k for i, k in places.items())]
    return fits[0] if len(fits) == 1 else None if fits else "no"


__all__ = ["drops", "give", "line_of", "way_round", "texts", "lines", "own", "can_order", "in_order", "one_step", "right_over", "settled_by_below", "order_shown", "RIGHT_OVER"]
