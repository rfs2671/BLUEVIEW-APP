"""A STRETCH OF WALL IS COUNTED ONCE, whatever number of layers it is drawn with and whatever number of questions touch it
(2026-12-26).

An outside wall is often drawn as its framing and, against it, a strip of insulation. The reader makes one wall only of lines a
wall type's own thickness proves to be one (lib.plan_walls.OneOrTwo); where the legend gives no thickness it holds two walls,
face to face. Both were then asked about, and a person who answered both had the same wall counted twice.

Two walls drawn side by side (less than BESIDE_IN between them) share the stretch they run along together. What they are:
  two walls         where a tag on one of them is of a type exactly as thick as THAT one by itself (apart)
  one wall          where that type is as thick as the two together: the other is its layer
  not known         otherwise: the drawing does not say, and nor does the app
Two walls are counted each for itself. In both other cases the stretch is counted for ONE of them, the first that has a right to
it: what the drawing's own tags type, then what people answered, then nothing. The chain goes on: of three layers against each
other one is counted.

ONE GATE, used twice: when questions are made (lib.plan_layer_questions.asked: a stretch of a wall counted already, or in
another question already, is not asked again) and when a wall's type is worked out (lib.plan_wall_type.Read: an answer stored
before this rule doubles nothing either). What the drawing itself types is never touched here. Pure."""
from __future__ import annotations

from collections import defaultdict
from typing import Any, Dict, Iterable, List, NamedTuple, Optional, Sequence, Tuple

from lib.plan_walls import LEGEND_FIT_IN, STRIP_IN, wall_lf

#: two walls with less than this between their facing faces (inches) may be the layers of one
BESIDE_IN = STRIP_IN
#: two pieces of one wall parted by less than this (inches) are parted by a wall that crosses it, not by an opening
JOINT_IN = 16.0
#: a stretch shorter than this (inches) is a corner or a joint, not a wall beside a wall
LEAST_IN = 2.0
#: a wall of which no more than this is left beside the wall that is counted (feet, or this share of it) is that wall's altogether
REST_FT, REST_SHARE = 1.0, 0.1


class Taken(NamedTuple):
    """What of a wall is another wall's already."""
    lf: float                      # feet of it counted (or asked) with the other wall
    open_lf: float                 # the openings in that stretch
    whole: bool                    # nothing worth a line of its own is left
    by: Dict[str, Any]             # the other wall's row
    one: bool                      # that wall's type is as thick as the two together: this is its layer


def _p(r: Dict[str, Any]) -> Dict[str, Any]:
    return r.get("payload") or {}


def track_of(r: Dict[str, Any]) -> str:
    return str(_p(r).get("track") or _p(r).get("drawing_track") or "filed")


def _spans(p: Dict[str, Any], ppi: float) -> List[Tuple[float, float]]:
    """Where a wall is solid along its axis: its pieces, joined where only a wall across it parts them."""
    j = 0 if p["axis"] == "h" else 1
    out: List[List[float]] = []
    for a, b in sorted((float(q[j]), float(q[j + 2])) for q in p.get("pieces") or [p["rect"]]):
        if out and a - out[-1][1] <= JOINT_IN * ppi:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [(a, b) for a, b in out if b > a]


class Stretches:
    """Which walls stand side by side, and over which stretch. `bool()`: any do."""

    def __init__(self, wall_rows: Sequence[Dict[str, Any]]):
        from lib.plan_takeoff_trades import pt_per_inch
        self.at: Dict[int, List[Tuple[float, float, frozenset]]] = {}      # id(row) -> [(from, to, the walls that share it)]
        self.row: Dict[int, Dict[str, Any]] = {}
        self._ppi: Dict[int, float] = {}
        self._solid: Dict[int, List[Tuple[float, float]]] = {}
        self._one: set = set()                                             # pairs whose tag says they are one wall
        by: Dict[tuple, List[Tuple[float, float, Dict[str, Any]]]] = defaultdict(list)
        for r in wall_rows:
            p = _p(r)
            if p.get("kind") != "wall" or p.get("source") == "unlayered" or p.get("axis") not in ("h", "v") or not p.get("rect") \
                    or p.get("quads") or r.get("status") not in ("typed", "untyped", "ambiguous"):
                continue
            ppi = pt_per_inch(p.get("scale_text"))
            if not ppi or not wall_lf(p) > 0:
                continue
            i = 1 if p["axis"] == "h" else 0
            self._ppi[id(r)], self.row[id(r)] = ppi, r
            by[(track_of(r), str(r.get("page_id")), str(p.get("viewport") or ""), p["axis"])].append(
                (float(p["rect"][i]), float(p["rect"][i + 2]), r))
        links: Dict[int, List[int]] = defaultdict(list)
        for ws in by.values():
            ws.sort(key=lambda w: (w[0], w[1]))
            for n, (s, e, r) in enumerate(ws):
                reach = BESIDE_IN * self._ppi[id(r)] - 0.05
                for s2, e2, q in ws[n + 1:]:
                    if s2 - e >= reach:
                        break
                    if self._common(r, q) > LEAST_IN * self._ppi[id(r)] and not self._apart(r, q, s, max(e, e2)):
                        links[id(r)].append(id(q))
                        links[id(q)].append(id(r))
        seen: set = set()
        for k in links:
            if k in seen:
                continue
            group, todo = {k}, [k]
            while todo:
                for z in links[todo.pop()]:
                    if z not in group:
                        group.add(z)
                        todo.append(z)
            seen |= group
            self._cut(group, links)

    def _solids(self, r: Dict[str, Any]) -> List[Tuple[float, float]]:
        if id(r) not in self._solid:
            self._solid[id(r)] = _spans(_p(r), self._ppi[id(r)])
        return self._solid[id(r)]

    def _common(self, r: Dict[str, Any], q: Dict[str, Any]) -> float:
        return sum(max(0.0, min(b, d) - max(a, c)) for a, b in self._solids(r) for c, d in self._solids(q))

    def _apart(self, r: Dict[str, Any], q: Dict[str, Any], s: float, e: float) -> bool:
        """Does a tag on either say that it is a wall by itself? (Where it says that the two are one wall, that is kept.)"""
        said = None
        for t in (r, q):
            p, ppi = _p(t), self._ppi[id(t)]
            th = (p.get("legend") or {}).get("thick_in")
            if t.get("status") != "typed" or not p.get("wall_type") or th is None:
                continue
            i = 1 if p["axis"] == "h" else 0
            own, whole = (abs(x / ppi - float(th)) for x in (float(p["rect"][i + 2]) - float(p["rect"][i]), e - s))
            if own <= LEGEND_FIT_IN and own <= whole:
                return True
            if whole <= LEGEND_FIT_IN:
                said = True
        if said:
            self._one.add(frozenset((id(r), id(q))))
        return False

    def _cut(self, group: Iterable[int], links: Dict[int, List[int]]) -> None:
        """Every stretch of a group of walls side by side, with the walls of it that are linked over that stretch."""
        solid = {k: self._solids(self.row[k]) for k in group}
        cuts = sorted({x for sp in solid.values() for ab in sp for x in ab})
        for u, v in zip(cuts, cuts[1:]):
            here = {k for k, sp in solid.items() if any(a <= (u + v) / 2 <= b for a, b in sp)}
            while here:
                k = here.pop()
                comp, todo = {k}, [k]
                while todo:
                    for z in links[todo.pop()]:
                        if z in here:
                            here.discard(z)
                            comp.add(z)
                            todo.append(z)
                if len(comp) > 1:
                    for z in comp:
                        self.at.setdefault(z, []).append((u, v, frozenset(comp)))

    def __bool__(self) -> bool:
        return bool(self.at)

    def with_(self, r: Dict[str, Any]) -> List[Dict[str, Any]]:
        """The walls that share any stretch with this one."""
        return [self.row[k] for k in sorted({k for _u, _v, c in self.at.get(id(r), ()) for k in c if k != id(r)},
                                            key=lambda k: (-wall_lf(self.row[k]), k))]

    def taken(self, r: Dict[str, Any], owners: Iterable[int]) -> Optional[Taken]:
        """What of this wall belongs to the walls `owners` (id(row)) already, or None."""
        own = set(owners) - {id(r)}
        got: List[Tuple[float, float]] = []
        of: Dict[int, float] = defaultdict(float)
        for u, v, comp in self.at.get(id(r), ()):
            who = comp & own
            if who:
                got.append((u, v))
                for k in who:
                    of[k] += v - u
        if not got:
            return None
        p, ppi = _p(r), self._ppi[id(r)]
        solid = self._solids(r)
        # (the row's own measured feet, shared out over the stretch it is drawn on: they are the figure every line states)
        whole = wall_lf(p)
        lf = min(whole, whole * sum(v - u for u, v in got) / max(1e-6, sum(b - a for a, b in solid)))
        if lf * 12.0 < LEAST_IN:
            return None
        ends = [x for uv in got for x in uv]
        near = lambda x: any(abs(x - z) <= 0.5 for z in ends)                                             # noqa: E731
        gaps = [(b, c) for (_a, b), (c, _d) in zip(solid, solid[1:])]
        shut = sum(c - b for b, c in gaps if near(b) and near(c))
        open_lf = float(p.get("opening_lf") or 0) * shut / max(1e-6, sum(c - b for b, c in gaps)) if gaps else 0.0
        by = max(of, key=lambda k: (of[k], wall_lf(self.row[k]), k))
        rest = whole - lf
        return Taken(round(lf, 4), round(open_lf, 4), rest <= max(REST_FT, REST_SHARE * whole), self.row[by],
                     frozenset((id(r), by)) in self._one)


__all__ = ["Stretches", "Taken", "BESIDE_IN", "REST_FT", "REST_SHARE", "track_of"]
