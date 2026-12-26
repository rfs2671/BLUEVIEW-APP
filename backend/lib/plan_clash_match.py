"""PIPES AGAINST HOLES: which drawn pipe has a hole of its own on the sleeve drawing, and does the pipe drawing sit where it was put.

THE RULE. A hole serves one pipe, of its own kind. One tag stands for a group of circles that carries several kinds (water, hot
water, drain, vent) without saying which circle is which, so the group is matched only when EVERY kind it carries has a hole
within MATCH_IN of one of its circles, and no hole is counted twice, not in the group and not by the group next door
(a maximum matching over the whole floor: a hole is only called taken when no other sharing works). A hole whose kind could
not be read never proves anything and never disproves it.

HOLES OF A SIZE NO PIPE STANDS ON. The big drain holes under toilets and tubs are drains too. A size that no drawn pipe stands on,
and that few pipes need, is not counted as a pipe's own hole (`sizes_for_other_things`), and that is a guess about what the hole is
for, never a proof that there is no hole: such a hole near a pipe is always named with the pipe (`beside`), and "none near" is never
said over it.

THE LINE-UP. Two sheets laid on one plan by a shift can share corners by chance. The pipes prove the shift when, at PROOF_IN, more
of them stand on a hole of their kind than at any other shift within PROOF_REACH_IN: pipes among many holes find one within a
foot wherever they are laid, so "within a foot" proves nothing."""
from __future__ import annotations

import math
from collections import defaultdict
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

#: a pipe and a hole of its kind are the same penetration when they are within this (in)
MATCH_IN = 12.0
#: a hole further than MATCH_IN and within this is "set away"; past it there is none near
NEAR_MAX_IN = 30.0
#: the line-up proof: a pipe stands ON a hole within this (in), about the size of the hole itself
PROOF_IN = 3.0
#: the other shifts tried, from three times PROOF_IN out to here (in), and the step between them
PROOF_REACH_IN = 36.0
PROOF_STEP_IN = 3.0
#: the drawn place must beat the BEST of all the other shifts (some 400) by this factor, the same margin the sheets' own line-up must
#: have, and by PROOF_MIN pipes
PROOF_MARGIN = 1.3
PROOF_MIN = 3

#: a size of hole is "not for these pipes" when chance leaves no more than this that none of them stands on one
SIZE_CHANCE = 0.05
#: a size no pipe stands on is still the pipes' own when more than this share of its holes each stand within MATCH_IN of a pipe that has
#: no other hole, after taking off those that stand as near a pipe that has one (a set that draws its stack holes beside the stack)
SIZE_NEEDED = 0.5

#: the pipe kinds plan_stacks names -> the sleeve sheet's legend names
RISER_TO_SLEEVE = {"sanitary": ("sanitary",), "vent": ("vent",), "storm": ("storm", "cd drain"),
                   "hot water": ("dhw",), "hot water return": ("dhwr",), "cold water": ("dcw",),
                   "gas": ("gas",)}
#: a kind the sleeve drawings of the set never draw is compared with the holes of this kind instead (each still with its own hole)
STAND_IN = {"hot water": ("dcw",), "hot water return": ("dcw",)}

KIND_WORDS = {"sanitary": "drain", "vent": "vent", "storm": "storm drain", "cold water": "cold water", "hot water": "hot water",
              "hot water return": "hot water return", "gas": "gas"}


def kind_word(kind: Optional[str]) -> str:
    return KIND_WORDS.get(str(kind), str(kind)) if kind else "one of these pipes"


#: the names of a sleeve drawing's legend, as a reader knows them
HOLE_WORDS = {"sanitary": "drain", "cd drain": "storm drain", "dcw": "cold water", "dhw": "hot water", "dhwr": "hot water return", "storm": "storm drain",
              "duct openings": "duct", "elec. lines": "electrical", "ref. lines": "refrigerant"}


def hole_word(system: Optional[str]) -> str:
    return HOLE_WORDS.get(str(system), str(system))


def holes_for(kind: str, drawn: Set[str]) -> Tuple[str, ...]:
    """The hole kinds that serve a pipe of `kind`; `drawn` are the kinds the set's sleeve drawings draw anywhere."""
    own = RISER_TO_SLEEVE.get(str(kind), ())
    if kind in STAND_IN and not any(k in drawn for k in own):
        return STAND_IN[kind]
    return own


def kind_unread(system: Any) -> bool:
    """A hole whose kind the legend does not tell (no colour of it, or one colour for two kinds)."""
    return str(system) in ("None", "", "unknown")


def _xy(t: dict) -> Tuple[float, float]:
    return t["footprint_arch"]["x"], t["footprint_arch"]["y"]


class _Grid:
    """Points in square cells: the ones within a distance, and the nearest one, without looking at all of them."""

    def __init__(self, pts: Iterable[Tuple[float, float, int]], cell: float):
        self.cell = max(float(cell), 1e-6)
        self.at: Dict[Tuple[int, int], List[Tuple[float, float, int]]] = defaultdict(list)
        for x, y, j in pts:
            if math.isfinite(x) and math.isfinite(y):
                self.at[(math.floor(x / self.cell), math.floor(y / self.cell))].append((x, y, j))
        self.box = (min(k[0] for k in self.at), min(k[1] for k in self.at), max(k[0] for k in self.at), max(k[1] for k in self.at)) if self.at else None

    def within(self, x: float, y: float, r: float) -> List[Tuple[float, int]]:
        if not self.box or not (math.isfinite(x) and math.isfinite(y)):
            return []
        c, out = self.cell, []
        for a in range(max(math.floor((x - r) / c), self.box[0]), min(math.floor((x + r) / c), self.box[2]) + 1):
            for b in range(max(math.floor((y - r) / c), self.box[1]), min(math.floor((y + r) / c), self.box[3]) + 1):
                for hx, hy, j in self.at.get((a, b), ()):
                    d = math.hypot(hx - x, hy - y)
                    if d <= r:
                        out.append((d, j))
        return out

    def nearest(self, x: float, y: float) -> Optional[float]:
        if not self.box or not (math.isfinite(x) and math.isfinite(y)):
            return None
        for n in (1, 2, 4):
            got = self.within(x, y, n * self.cell)
            if got:
                return min(got)[0]
        return min(math.hypot(hx - x, hy - y) for v in self.at.values() for hx, hy, _j in v)


def _grids(holes: Sequence[dict], ppi: float, cell: float = NEAR_MAX_IN) -> Dict[Any, _Grid]:
    """{hole kind: its holes, in inches}."""
    by: Dict[Any, List[Tuple[float, float, int]]] = defaultdict(list)
    for j, h in enumerate(holes):
        by[h.get("system")].append((_xy(h)[0] / ppi, _xy(h)[1] / ppi, j))
    return {k: _Grid(v, cell) for k, v in by.items()}


def _systems(rz: dict) -> List[str]:
    return [str(s) for s in (rz.get("systems") or ([rz["system"]] if rz.get("system") else []))]


def slots_of(group: Sequence[dict]) -> List[dict]:
    """What a group needs: one slot per hole, {"kind", "kinds", "circles"}. `kind` None: any of `kinds` (a circle more than there
    are kinds, or fewer circles than kinds, where nothing says which kinds these are). A circle whose own kind is known, and
    a group of one kind, needs its hole at that circle."""
    kinds: List[str] = []
    for rz in group:
        for s in _systems(rz):
            if s not in kinds:
                kinds.append(s)
    single = [rz for rz in group if len(_systems(rz)) == 1]
    if len(single) == len(group):
        return [{"kind": _systems(rz)[0], "kinds": _systems(rz), "circles": [rz]} for rz in group]
    if len(group) < len(kinds):
        return [{"kind": None, "kinds": kinds, "circles": list(group)} for _ in group]
    return ([{"kind": k, "kinds": [k], "circles": list(group)} for k in kinds]
            + [{"kind": None, "kinds": kinds, "circles": list(group)} for _ in range(len(group) - len(kinds))])


def _wants(slot: dict, drawn: Set[str]) -> Set[str]:
    return {h for k in slot["kinds"] for h in holes_for(k, drawn)}


def _reach(slot: dict, grids: Dict[Any, _Grid], ppi: float, drawn: Set[str]) -> Tuple[List[Tuple[float, int]], Optional[float]]:
    """([(inches, hole index)] nearest first of the holes of the slot's kinds within NEAR_MAX_IN, the nearest of all (in))."""
    best: Dict[int, float] = {}
    pools = [grids[k] for k in sorted(_wants(slot, drawn)) if k in grids]
    pts = [(x / ppi, y / ppi) for x, y in map(_xy, slot["circles"])]
    for gr in pools:
        for x, y in pts:
            for d, j in gr.within(x, y, NEAR_MAX_IN):
                if d < best.get(j, math.inf):
                    best[j] = d
    if best:
        near = sorted((d, j) for j, d in best.items())
        return near, near[0][0]
    far = [d for gr in pools for x, y in pts for d in [gr.nearest(x, y)] if d is not None]
    return [], min(far, default=None)


def _give(adj: Sequence[Sequence[int]], order: Iterable[int]) -> Dict[int, int]:
    """{slot: hole}: a maximum matching. The slots served first keep a hole for good: giving one to a later slot never takes one away."""
    owner: Dict[int, int] = {}
    mine: Dict[int, int] = {}
    for i in order:
        come: Dict[int, int] = {}                       # hole -> the slot that asks for it
        queue, free = [i], None
        for u in queue:
            for j in adj[u]:
                if j not in come:
                    come[j] = u
                    if j not in owner:
                        free = j
                        break
                    queue.append(owner[j])
            if free is not None:
                break
        while free is not None:                         # each slot on the way passes its hole on and takes the next
            u = come[free]
            before = mine.get(u)
            owner[free], mine[u] = u, free
            free = None if u == i else before
    return mine


def _beside(near: Sequence[Tuple[float, int]], holes: Sequence[dict]) -> List[dict]:
    """[{"size_in", "n", "nearest_in", "furthest_in"}] of holes of a size not counted for pipes, one row per size."""
    by: Dict[Optional[float], List[float]] = defaultdict(list)
    for d, j in near:
        by[_size(holes[j])].append(d)
    return [{"size_in": k, "n": len(v), "nearest_in": round(min(v), 1), "furthest_in": round(max(v), 1)}
            for k, v in sorted(by.items(), key=lambda kv: min(kv[1]))]


def match(groups: Dict[Any, List[dict]], holes: Sequence[dict], ppi: float, drawn: Optional[Iterable[str]] = None,
          other_sizes: Optional[Dict[str, List[float]]] = None) -> Dict[Any, List[dict]]:
    """{group key: [{"kind", "state", "nearest_in", "hole", "beside"}]}, one per slot. state: "matched" (its own hole within MATCH_IN),
    "away" (a hole of its own within NEAR_MAX_IN, `nearest_in` is that hole's distance), "taken" (the only holes that near serve
    other pipes), "unread" (a hole of unread kind stands within MATCH_IN), "unread_away" (one stands further, within NEAR_MAX_IN), "other_size" (within NEAR_MAX_IN there are only holes of a size
    not counted for pipes, `other_sizes`), "not_drawn" (the set's sleeve drawings, `drawn`, draw no hole of its kinds anywhere), "none",
    "not_told" (a kind of pipe whose hole has no name here).
    `nearest_in` is the nearest COUNTED hole; `beside` names the holes of the other sizes within NEAR_MAX_IN, whatever the state;
    `unread_in` is how far the nearest hole of unread kind is, when one stands within NEAR_MAX_IN of a pipe without its own hole: it may be that
    pipe's, so "there is no hole" is never said over it. While the set has such holes no kind is called "not_drawn"."""
    drawn = set(drawn) if drawn is not None else {str(h.get("system")) for h in holes}
    own = [h for h in holes if serves_pipes(h, other_sizes)]
    odd = [h for h in holes if not serves_pipes(h, other_sizes)]
    slots: List[Tuple[Any, dict]] = [(k, s) for k, g in groups.items() for s in slots_of(g)]
    grids, odd_grids = _grids(own, ppi), _grids(odd, ppi)
    got = [_reach(s, grids, ppi, drawn) for _k, s in slots]
    near = [n for n, _d in got]
    # the kinds first, then the circles over
    order = sorted(range(len(slots)), key=lambda i: (slots[i][1]["kind"] is None, near[i][0][0] if near[i] else 1e9))
    mine = _give([[j for d, j in n if d <= MATCH_IN] for n in near], order)
    unread = [h for h in holes if kind_unread(h.get("system"))]
    unread_grid = _Grid([(_xy(h)[0] / ppi, _xy(h)[1] / ppi, n) for n, h in enumerate(unread)], NEAR_MAX_IN)
    some_unread = any(kind_unread(k) for k in drawn)
    spare: Set[int] = set()
    around: Dict[int, List[Tuple[float, int]]] = {}
    takes: Set[int] = set()                             # the slots with a hole of unread kind where they stand
    for i, (_k, s) in enumerate(slots):
        if i in mine:
            continue
        around[i] = sorted(q for c in s["circles"] for q in unread_grid.within(_xy(c)[0] / ppi, _xy(c)[1] / ppi, NEAR_MAX_IN))
        u = next((n for q, n in around[i] if q <= MATCH_IN and n not in spare), None)
        if u is not None:
            spare.add(u)
            takes.add(i)
    # then what is left: a hole drawn off to the side serves one pipe too, and never one that already has its hole, or stands on one of unread kind
    used = set(mine.values())
    side = _give([[] if i in mine or i in takes else [j for _d, j in n if j not in used] for i, n in enumerate(near)], order)
    out: Dict[Any, List[dict]] = {k: [] for k in groups}
    for i, (k, s) in enumerate(slots):
        d = got[i][1]
        beside = _beside(_reach(s, odd_grids, ppi, drawn)[0], odd) if odd and i not in mine else []
        row = {"kind": s["kind"], "kinds": s["kinds"], "nearest_in": None if d is None else round(d, 1), "hole": None}
        if beside:
            row["beside"] = beside
        if i in mine:
            row.update(state="matched", hole=mine[i], nearest_in=round(next(q for q, j in near[i] if j == mine[i]), 1))
        else:
            by = around[i]
            if by:
                row["unread_in"] = round(by[0][0], 1)
            if i in takes:
                row["state"] = "unread"
            elif i in side:
                row.update(state="away", nearest_in=round(next(q for q, j in near[i] if j == side[i]), 1))
            elif near[i]:
                row["state"] = "taken"
            else:
                want = _wants(s, drawn)
                row["state"] = ("not_told" if not want else "other_size" if beside else "unread_away" if by
                                else "none" if d is not None or want & drawn or some_unread else "not_drawn")
        out[k].append(row)
    return out


def _pairs(near: Sequence[Sequence[int]]) -> int:
    """How many slots get a hole of their own (maximum matching)."""
    return len(_give(near, range(len(near))))


def _size(h: dict) -> Optional[float]:
    v = h.get("printed_size_in")
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def sizes_for_other_things(floors: Sequence[Tuple[Dict[Any, List[dict]], Sequence[dict], float]], drawn: Iterable[str]) -> Dict[str, List[float]]:
    """{hole kind: [printed sizes in inches]} that no drawn pipe of the set stands on, though pipes do stand on the kind's other sizes:
    the big drain holes under toilets and tubs are drains too, and a riser beside one has not found its own hole. `floors` is
    [(pipe groups, holes, points per inch)], one per floor of the set. Said only when chance does not explain it: with the share of the
    other sizes that carry a pipe, the holes of this size on ONE floor (floors repeat each other) would have none by chance less than
    once in 1/SIZE_CHANCE. On drawings that do not line up no pipe stands on anything, and nothing is said.
    And never of a size the pipes need: a set may draw its stack holes a few inches beside the stack (SIZE_NEEDED)."""
    drawn = set(drawn)
    seen: Dict[Tuple[str, float], List[int]] = defaultdict(lambda: [0, 0, 0])          # holes, with a pipe on them, most on one floor
    for groups, holes, ppi in floors:
        at: Dict[str, List[Tuple[float, float, int]]] = defaultdict(list)
        for rz in (r for g in groups.values() for r in g):
            for k in {h for s in _systems(rz) for h in holes_for(s, drawn)}:
                at[k].append((_xy(rz)[0] / ppi, _xy(rz)[1] / ppi, 0))
        grid = {k: _Grid(v, MATCH_IN) for k, v in at.items()}
        here: Dict[Tuple[str, float], int] = defaultdict(int)
        for h in holes:
            k, d = str(h.get("system")), _size(h)
            if d is None or k not in grid:
                continue
            q = seen[(k, d)]
            q[0] += 1
            q[1] += bool(grid[k].within(_xy(h)[0] / ppi, _xy(h)[1] / ppi, PROOF_IN))
            here[(k, d)] += 1
            q[2] = max(q[2], here[(k, d)])
    out: Dict[str, List[float]] = defaultdict(list)
    for (k, d), (_n, on, most) in seen.items():
        n2 = sum(v[0] for (k2, _d), v in seen.items() if k2 == k and v[1])              # the sizes of this kind that do carry pipes
        on2 = sum(v[1] for (k2, _d), v in seen.items() if k2 == k and v[1])
        if on == 0 and on2 >= PROOF_MIN and (1 - on2 / n2) ** most < SIZE_CHANCE:
            out[k].append(d)
    if out:
        need = _needed(floors, drawn, out)
        out = {k: [d for d in v if need.get((k, d), 0) <= SIZE_NEEDED * seen[(k, d)][0]] for k, v in out.items()}
    return {k: sorted(v) for k, v in out.items() if v}


def _needed(floors: Sequence[Tuple[Dict[Any, List[dict]], Sequence[dict], float]], drawn: Set[str], sizes: Dict[str, List[float]]) -> Dict[Tuple[str, float], int]:
    """{(kind, size): how many of its holes are the only hole of a pipe}: within MATCH_IN of a pipe that has no hole of the other
    sizes, one hole a pipe, less the holes that stand as near a pipe that has its own (those stand there for something else)."""
    out: Dict[Tuple[str, float], int] = defaultdict(int)
    for groups, holes, ppi in floors:
        slots = [s for g in groups.values() for s in slots_of(g) if s["kinds"]]
        grids = _grids([h for h in holes if serves_pipes(h, sizes)], ppi)
        near = [_reach(s, grids, ppi, drawn)[0] for s in slots]
        have = _give([[j for d, j in n if d <= MATCH_IN] for n in near], range(len(slots)))
        for k, ds in sizes.items():
            for d in ds:
                mine = [h for h in holes if str(h.get("system")) == k and _size(h) == d]
                gr = _grids(mine, ppi)
                adj = [[j for q, j in _reach(s, gr, ppi, drawn)[0] if q <= MATCH_IN] for s in slots]
                got = set(_give([[] if i in have else a for i, a in enumerate(adj)], range(len(slots))).values())
                out[(k, d)] += len(got) - len({j for i in have for j in adj[i]} - got)
    return out


def serves_pipes(hole: dict, other: Optional[Dict[str, List[float]]]) -> bool:
    return _size(hole) not in ((other or {}).get(str(hole.get("system"))) or ())


def line_up(groups: Dict[Any, List[dict]], holes: Sequence[dict], ppi: float, drawn: Optional[Iterable[str]] = None) -> Dict[str, Any]:
    """{"on_a_hole", "elsewhere", "proven"}: pipes standing on a hole of their own kind, each on its own hole, as drawn and at the best
    other shift. (Only a shift that could still be the best is matched one to one.)"""
    drawn = set(drawn) if drawn is not None else {str(h.get("system")) for h in holes}
    slots = [s for g in groups.values() for s in slots_of(g) if s["kinds"]]
    here: List[Set[int]] = [set() for _ in slots]
    shifted: Dict[Tuple[int, int], Dict[int, Set[int]]] = defaultdict(lambda: defaultdict(set))
    far = PROOF_REACH_IN + PROOF_IN
    grids = _grids(holes, ppi, far)
    at_ = [(_xy(h)[0] / ppi, _xy(h)[1] / ppi) for h in holes]
    around = int(PROOF_IN // PROOF_STEP_IN) + 1
    for i, s in enumerate(slots):
        for gr in (grids[k] for k in _wants(s, drawn) if k in grids):
            for c in s["circles"]:
                cx, cy = _xy(c)[0] / ppi, _xy(c)[1] / ppi
                for _d, j in gr.within(cx, cy, far):
                    dx, dy = at_[j][0] - cx, at_[j][1] - cy                      # the shift that puts this circle on this hole
                    if math.hypot(dx, dy) <= PROOF_IN:
                        here[i].add(j)
                    gx, gy = round(dx / PROOF_STEP_IN), round(dy / PROOF_STEP_IN)
                    for a in range(gx - around, gx + around + 1):
                        for b in range(gy - around, gy + around + 1):
                            if math.hypot(a * PROOF_STEP_IN - dx, b * PROOF_STEP_IN - dy) <= PROOF_IN \
                                    and 3 * PROOF_IN <= math.hypot(a, b) * PROOF_STEP_IN <= PROOF_REACH_IN:
                                shifted[(a, b)][i].add(j)
    at = _pairs([sorted(x) for x in here])
    other = 0
    bound = {g: min(len(w), len(set().union(*w.values()))) for g, w in shifted.items()}
    for g in sorted(bound, key=lambda g: (-bound[g], g)):
        if bound[g] <= other:
            break
        other = max(other, _pairs([sorted(x) for x in shifted[g].values()]))
    return {"on_a_hole": at, "elsewhere": other,
            "proven": at >= PROOF_MIN and at >= PROOF_MARGIN * other and at - other >= PROOF_MIN}
