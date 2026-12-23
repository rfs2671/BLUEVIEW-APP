"""PIPES AGAINST HOLES: which drawn pipe has a hole of its own on the sleeve drawing, and does the pipe drawing sit where it was put.

THE RULE. A hole serves one pipe, of its own kind. One tag stands for a group of circles that carries several kinds (water, hot
water, drain, vent) without saying which circle is which, so the group is matched only when EVERY kind it carries has a hole
within MATCH_IN of one of its circles, and no hole is counted twice, not in the group and not by the group next door
(a maximum matching over the whole floor: a hole is only called taken when no other sharing works). A hole whose kind could
not be read never proves anything and never disproves it.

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


def holes_for(kind: str, drawn: Set[str]) -> Tuple[str, ...]:
    """The hole kinds that serve a pipe of `kind`; `drawn` are the kinds the set's sleeve drawings draw anywhere."""
    own = RISER_TO_SLEEVE.get(str(kind), ())
    if kind in STAND_IN and not any(k in drawn for k in own):
        return STAND_IN[kind]
    return own


def _xy(t: dict) -> Tuple[float, float]:
    return t["footprint_arch"]["x"], t["footprint_arch"]["y"]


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


def _reach(slot: dict, holes: Sequence[dict], ppi: float, drawn: Set[str]) -> List[Tuple[float, int]]:
    """[(inches, hole index)] nearest first, of every hole of the slot's kind (any pipe hole when its kind is not told)."""
    want = {h for k in slot["kinds"] for h in holes_for(k, drawn)}
    out = []
    for j, h in enumerate(holes):
        if h.get("system") not in want and slot["kinds"]:
            continue
        hx, hy = _xy(h)
        out.append((min(math.hypot(hx - x, hy - y) for x, y in map(_xy, slot["circles"])) / ppi, j))
    return sorted(out)


def match(groups: Dict[Any, List[dict]], holes: Sequence[dict], ppi: float, drawn: Optional[Iterable[str]] = None) -> Dict[Any, List[dict]]:
    """{group key: [{"kind", "state", "nearest_in", "hole"}]}, one per slot. state: "matched" (its own hole within MATCH_IN),
    "away" (a hole of its own within NEAR_MAX_IN, `nearest_in` is that hole's distance), "taken" (the only holes that near serve
    other pipes), "unread" (a hole of unread kind stands within MATCH_IN), "none"."""
    drawn = set(drawn) if drawn is not None else {str(h.get("system")) for h in holes}
    slots: List[Tuple[Any, dict]] = [(k, s) for k, g in groups.items() for s in slots_of(g)]
    near = [_reach(s, holes, ppi, drawn) for _k, s in slots]
    adj = [[j for d, j in n if d <= MATCH_IN] for n in near]
    owner: Dict[int, int] = {}

    def give(i: int, seen: Set[int]) -> bool:
        for j in adj[i]:
            if j not in seen:
                seen.add(j)
                if j not in owner or give(owner[j], seen):
                    owner[j] = i
                    return True
        return False
    # the kinds first, then the circles over: giving a hole to a later slot never takes one from an earlier slot for good
    for i in sorted(range(len(slots)), key=lambda i: (slots[i][1]["kind"] is None, near[i][0][0] if near[i] else 1e9)):
        give(i, set())
    mine = {i: j for j, i in owner.items()}
    # then what is left: a hole drawn off to the side serves one pipe too, and never one that already has its hole
    used = set(owner)
    adj = [[] if i in mine else [j for d, j in n if d <= NEAR_MAX_IN and j not in used] for i, n in enumerate(near)]
    owner = {}
    for i in sorted(range(len(slots)), key=lambda i: (slots[i][1]["kind"] is None, near[i][0][0] if near[i] else 1e9)):
        give(i, set())
    side = {i: j for j, i in owner.items()}
    unread = [h for h in holes if not h.get("system") or h.get("system") == "unknown"]
    spare: Set[int] = set()
    out: Dict[Any, List[dict]] = {k: [] for k in groups}
    for i, (k, s) in enumerate(slots):
        d = near[i][0][0] if near[i] else None
        row = {"kind": s["kind"], "kinds": s["kinds"], "nearest_in": None if d is None else round(d, 1), "hole": None}
        if i in mine:
            row.update(state="matched", hole=mine[i], nearest_in=round(next(q for q, j in near[i] if j == mine[i]), 1))
        else:
            u = next((n for n, h in enumerate(unread) if n not in spare and any(
                math.hypot(_xy(h)[0] - _xy(c)[0], _xy(h)[1] - _xy(c)[1]) / ppi <= MATCH_IN for c in s["circles"])), None)
            if u is not None:
                spare.add(u)
                row["state"] = "unread"
            elif i in side:
                row.update(state="away", nearest_in=round(next(q for q, j in near[i] if j == side[i]), 1))
            else:
                row["state"] = "none" if d is None or d > NEAR_MAX_IN else "taken"
        out[k].append(row)
    return out


def _pairs(near: Sequence[Sequence[int]]) -> int:
    """How many slots get a hole of their own (maximum matching)."""
    owner: Dict[int, int] = {}

    def give(i: int, seen: Set[int]) -> bool:
        for j in near[i]:
            if j not in seen:
                seen.add(j)
                if j not in owner or give(owner[j], seen):
                    owner[j] = i
                    return True
        return False
    return sum(give(i, set()) for i in range(len(near)))


def _size(h: dict) -> Optional[float]:
    v = h.get("printed_size_in")
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def sizes_for_other_things(floors: Sequence[Tuple[Sequence[dict], Sequence[dict], float]], drawn: Iterable[str]) -> Dict[str, List[float]]:
    """{hole kind: [printed sizes in inches]} that no drawn pipe of the set stands on, though pipes do stand on the kind's other sizes:
    the big drain holes under toilets and tubs are drains too, and a riser beside one has not found its own hole. `floors` is
    [(pipes, holes, points per inch)], one per floor of the set. Said only when chance does not explain it: with the share of the
    other sizes that carry a pipe, the holes of this size on ONE floor (floors repeat each other) would have none by chance less than
    once in 1/SIZE_CHANCE. On drawings that do not line up no pipe stands on anything, and nothing is said."""
    drawn = set(drawn)
    seen: Dict[Tuple[str, float], List[int]] = defaultdict(lambda: [0, 0, 0])          # holes, with a pipe on them, most on one floor
    for pipes, holes, ppi in floors:
        at: Dict[str, List[Tuple[float, float]]] = defaultdict(list)
        for rz in pipes:
            for k in {h for s in _systems(rz) for h in holes_for(s, drawn)}:
                at[k].append(_xy(rz))
        here: Dict[Tuple[str, float], int] = defaultdict(int)
        for h in holes:
            k, d = str(h.get("system")), _size(h)
            if d is None or not at.get(k):
                continue
            q = seen[(k, d)]
            q[0] += 1
            q[1] += any(math.hypot(_xy(h)[0] - x, _xy(h)[1] - y) / ppi <= PROOF_IN for x, y in at[k])
            here[(k, d)] += 1
            q[2] = max(q[2], here[(k, d)])
    out: Dict[str, List[float]] = defaultdict(list)
    for (k, d), (_n, on, most) in seen.items():
        n2 = sum(v[0] for (k2, _d), v in seen.items() if k2 == k and v[1])              # the sizes of this kind that do carry pipes
        on2 = sum(v[1] for (k2, _d), v in seen.items() if k2 == k and v[1])
        if on == 0 and on2 >= PROOF_MIN and (1 - on2 / n2) ** most < SIZE_CHANCE:
            out[k].append(d)
    return {k: sorted(v) for k, v in out.items()}


def serves_pipes(hole: dict, other: Optional[Dict[str, List[float]]]) -> bool:
    return _size(hole) not in ((other or {}).get(str(hole.get("system"))) or ())


def line_up(groups: Dict[Any, List[dict]], holes: Sequence[dict], ppi: float, drawn: Optional[Iterable[str]] = None) -> Dict[str, Any]:
    """{"on_a_hole", "elsewhere", "proven"}: pipes standing on a hole of their own kind, each on its own hole, as drawn and at the best
    other shift. (Only a shift that could still be the best is matched one to one.)"""
    drawn = set(drawn) if drawn is not None else {str(h.get("system")) for h in holes}
    slots = [s for g in groups.values() for s in slots_of(g) if s["kinds"]]
    by_kind: Dict[Any, List[Tuple[float, float, int]]] = defaultdict(list)
    for j, h in enumerate(holes):
        by_kind[h.get("system")].append((_xy(h)[0] / ppi, _xy(h)[1] / ppi, j))
    here: List[Set[int]] = [set() for _ in slots]
    shifted: Dict[Tuple[int, int], Dict[int, Set[int]]] = defaultdict(lambda: defaultdict(set))
    far = PROOF_REACH_IN + PROOF_IN
    around = int(PROOF_IN // PROOF_STEP_IN) + 1
    for i, s in enumerate(slots):
        for k in {h for k_ in s["kinds"] for h in holes_for(k_, drawn)}:
            for hx, hy, j in by_kind.get(k, ()):
                for c in s["circles"]:
                    dx, dy = hx - _xy(c)[0] / ppi, hy - _xy(c)[1] / ppi          # the shift that puts this circle on this hole
                    if abs(dx) > far or abs(dy) > far:
                        continue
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
