"""WHICH PIPES CAN STAND IN A CONCRETE BEAM: only those that pass the slab the beam hangs under.

A framing plan draws the beams of the floor it carries: the beams on the 3rd floor's framing plan hang under the 3rd floor's slab. A plumbing plan draws
the pipes of a floor over that floor's slab, and the note at a pipe says which way it goes. So

    DN, or UP & DN on the plan of floor n    it passes the slab of floor n and is held against the beams of floor n
    UP on the plan of floor n                it starts over that slab and passes the one above: it is held against the beams of floor n + 1, moved there by
                                             the columns and walls the two floors' plans share
    no note read, or a note that does not tell    nobody knows which slab it passes. Where it stands at a beam it is a place to look at, never a finding
    UP, and the floor above has no framing plan here    the same: the place to look at is said, with the reason
    a DROP that is shown to end at its fixture (lib.plan_drops)    it stays in the list where it stands at a beam, as a place to look at, and the place says that it is called a drop

How far a pipe stands in the beam ("measured") and what is known of its way through the slab ("passes") are two facts, and they are kept as two. `class_of` alone makes of them what
the place is, when the drawings are read and each time a person says something of the pipe (lib.plan_drops_told.clash_rows).

A sleeve is a hole in the slab of its own floor and needs none of this. Pure: stored rows in, plain data out."""
from __future__ import annotations

import math
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from lib import plan_floor_order as FO

#: one pipe drawn on the plans of two floors: the same kind of pipe within this (real in)
SAME_IN = 6.0
SOLID = ("column", "shear_wall")
#: where columns change between two floors: this share of the shorter list at least, so many of them, and no other move with more than this share of it
FEWER, FEWER_LEAST, RIVAL = 0.4, 12, 0.3


def next_up(floor: str, floors: Sequence[str]) -> Tuple[Optional[str], Optional[str]]:
    """(the floor above, None), or (None, why it is not known)."""
    order = FO.ordered(floors)
    if floor not in order or not FO.placed(floor):
        return None, "where this floor stands among the others is not known"
    above = order[order.index(floor) + 1:]
    if not above:
        return None, "the set has no plan of a floor above it"
    g = above[0]
    if not all(FO.placed(f) for f in order):
        return None, "the set names some floors as levels and others as floors, and nothing shows how the two stand to each other"
    if floor.isdigit() and g.isdigit() and int(g) != int(floor) + 1:
        return None, f"the set has no plan of floor {int(floor) + 1}"
    return g, None


def way_of(t: dict) -> str:
    """"down" (it passes this floor's slab), "up" (it starts over it), "" (not told)."""
    from lib import plan_clash_rooms as R
    row = t.get("row")
    if not row:
        return ""
    sign = {"open": "down", "closed": "not down"}.get(row.get("pipe_drawn")) if row.get("_sign") else None
    w = R.way([dict(row, _sign=row.get("_sign") or sign)])
    return w if w in ("up", "down") else ""


def called_drop(t: dict) -> Optional[Dict[str, str]]:
    """What is known of a pipe whose note calls it a DROP, where it stands at a beam ("passes" of `class_of`): it stays in the list, as what it is."""
    from lib import plan_drops as DR
    from lib.plan_drops_told import proven
    row = t.get("row") or {}
    sure = proven(row)
    line = (row.get("drop") or {}).get("line") or DR.only_drop(row)
    if not line:
        return None
    state = "ends" if sure else "shown" if row.get("drop_goes_on") else "open"
    return {"state": state, "why": drop_words(line, state), "line": line}


CALLED = "The pipe is called a drop on the plan ("


def drop_words(line: str, state: str, by: Optional[str] = None) -> str:
    """`state`: as the sleeve drawing has it (lib.plan_drops_told)."""
    stays = " its fixture on this floor, so it may not reach the beam."
    return f"{CALLED}{line}): " + {
        "ends": "it is shown to end at" + stays, "called": "it is taken to end, to be checked, at" + stays, "person": f"{by} said that it ends at{stays}",
        "through": f"{by} said that it goes on through this floor, so it passes where the beam is.",
        "shown": "the drawings show that it goes on through this floor, so it passes where the beam is.",
    }.get(state, "a drop ends at its fixture. If this one goes on through this floor, it passes where the beam is: look at the riser diagram.")


#: what is known of a pipe's way through the slab a beam hangs under, where its place in the beam counts as it is measured
GOES_THROUGH = ("through", "shown")
DERIVED = ("within_tolerance", "tolerance_basis", "site_why", "goes_on")


def not_through(by: Optional[str]) -> str:
    return f"{by or 'A person'} said that this pipe does not go through this floor's slab, so it may not reach the beam."


def said_through(by: Optional[str]) -> str:
    return f"{by or 'A person'} said that this pipe goes through this floor's slab, so it passes where the beam is."


def class_of(entry: dict, passes: Optional[dict] = None) -> dict:
    """THE ONE PLACE THAT SAYS WHAT A PIPE AT A BEAM IS. `entry["measured"]`: {"within_tolerance", "tolerance_basis"} as its place was measured; `passes`: {"state", "why"}, what is known of
    its way through the slab, None when its own note tells it. A pipe that passes the slab is what it measures. Of any other nobody can say that it reaches the beam: a place to look at,
    with the reason. Nothing of an earlier answer is left: it is made of the two facts each time."""
    out = {k: v for k, v in entry.items() if k not in DERIVED + ("passes",)}
    if passes:
        out["passes"] = passes
    if passes and passes["state"] not in GOES_THROUGH:
        return dict(out, within_tolerance=True, site_why=passes["why"], tolerance_basis=passes["why"].rstrip("."))
    return dict(out, **entry["measured"], **({"goes_on": passes["why"]} if passes else {}))


def crosses(prow: dict, poly: Sequence[Sequence[float]]) -> bool:
    """Whether a sideways pipe of this sheet is drawn across the outline."""
    from lib import plan_clash as C
    return any(kind != "upright" and C.path_near_poly(pts, poly) and C.path_poly_dist(pts, poly) <= 0 for kind, _i, pts, _s in C._pieces(prow))


def over_words(sheets: Sequence[str]) -> str:
    return (f"sideways pipes of {', '.join(sorted(sheets))} are drawn across beams of this floor's framing plan. These beams hang under this floor and a "
            "sideways pipe does not pass it; how high it runs is not drawn, so none is listed as a problem")


def _moved(t: dict, by: dict, ppi: float) -> dict:
    """The pipe of the floor below, put on this floor's plan. What the two plans miss one another by is added to the error it is held to."""
    from lib.plan_clash_concrete import PT_PER_INCH
    fp = dict(t["footprint_arch"])
    dx, dy = by["dx"] * ppi, by["dy"] * ppi
    fp["x"], fp["y"] = fp["x"] + dx, fp["y"] + dy
    for k in ("polygon", "points", "corners"):
        if isinstance(fp.get(k), (list, tuple)):
            fp[k] = [[q[0] + dx, q[1] + dy] for q in fp[k]]
    reg = t.get("registration")
    if reg and reg.get("max_in") is not None:
        reg = dict(reg, max_in=float(reg["max_in"]) + by["err"] * ppi / PT_PER_INCH)
    return dict(t, footprint_arch=fp, registration=reg, from_below=True)


def _kinds(t: dict) -> set:
    return {str(s) for s in [t.get("system"), *(t.get("systems") or [])] if s}


def _same_pipe(a: dict, b: dict, ppi: float) -> bool:
    p, q = a["footprint_arch"], b["footprint_arch"]
    ka, kb = _kinds(a), _kinds(b)
    return math.hypot(p["x"] - q["x"], p["y"] - q["y"]) <= SAME_IN * ppi and (not ka or not kb or bool(ka & kb))


class Floors:
    """The pipes of one drawing set, by the slab they pass. `plans`: [(track, page, floors, ppi)]; `risers(track, page, floor)`: its pipes; `members(track, page,
    floor)`: the concrete placed there."""

    def __init__(self, plans: Sequence[Tuple[Any, str, Sequence[str], Optional[float]]], risers: Callable, members: Callable):
        self.risers, self.members = risers, members
        self.at: Dict[Any, Dict[str, List[Tuple[str, float]]]] = {}
        for track, page, floors, ppi in plans:
            for f in floors:
                self.at.setdefault(track, {}).setdefault(str(f), []).append((page, ppi))
        self._shift: Dict[Tuple, Any] = {}

    def _one(self, track: Any, floor: str) -> Optional[Tuple[str, float]]:
        got = [p for p in self.at.get(track, {}).get(floor, []) if p[1]]
        return got[0] if len(got) == 1 else None

    def _solids(self, track: Any, page: str, floor: str, ppi: float) -> List[tuple]:
        from lib.plan_clash_holes import _member
        return [_member(e["element"], [[q[0] / ppi, q[1] / ppi] for q in e["polygon_a"]]) for e in self.members(track, page, floor)
                if e.get("element") in SOLID and e.get("polygon_a")]

    def shift(self, track: Any, f: str, g: str) -> Tuple[Optional[dict], Optional[str]]:
        """(how the plan of f lies on the plan of g, None), or (None, why not)."""
        k = (track, f, g)
        if k not in self._shift:
            a, b = self._one(track, f), self._one(track, g)
            if a is None or b is None:
                got = None, f"{FO.one(g)} has " + ("no plan" if not self.at.get(track, {}).get(g) else "more than one plan") + " the app could use"
            elif not any(e.get("element") == "beam" or e.get("element") in SOLID for e in self.members(track, b[0], g)):
                got = None, f"no framing plan of {FO.one(g)} was read"
            elif a[0] == b[0]:
                got = {"dx": 0.0, "dy": 0.0, "err": 0.0}, None
            elif abs(a[1] - b[1]) > 1e-6:
                got = None, f"the plans of {FO.one(f)} and {FO.one(g)} are drawn at two scales"
            else:
                from lib.plan_clash_holes import shift_between
                A, B = self._solids(track, a[0], f, a[1]), self._solids(track, b[0], g, b[1])
                s = shift_between(A, B)
                if s is None:                                     # many columns end or start between these two floors: fewer agree, and then no other
                    s = shift_between(A, B, FEWER, RIVAL)         # move may come near what they agree on
                    s = s if s and s["n"] >= FEWER_LEAST else None
                got = (s, None) if s else (None, f"the plans of {FO.one(f)} and {FO.one(g)} could not be laid on one another by their columns and walls")
            self._shift[k] = got
        return self._shift[k]

    def for_beams(self, track: Any, page: str, floor: str, own: Sequence[dict], ppi: float) -> List[dict]:
        """What is held against the beams of this floor: the pipes that pass its slab, and with `passes` (`class_of`) those whose own note does not say it."""
        floors = list(self.at.get(track, {}))
        order = FO.ordered(floors)
        came: List[dict] = []
        here = self._one(track, floor)
        i = order.index(floor) if floor in order else 0
        if i and here and here[0] == page:
            f = order[i - 1]
            if next_up(f, floors)[0] == floor:
                s, _why = self.shift(track, f, floor)
                below = self._one(track, f)
                if s and below:
                    came = [_moved(t, s, ppi) for t in self.risers(track, below[0], f) if way_of(t) == "up"]
        g, why_up = next_up(floor, floors)
        if g:
            s, why_up = self.shift(track, floor, g)
        out: List[dict] = []
        for t in own:
            w, called = way_of(t), called_drop(t)
            up = [c for c in came if _same_pipe(c, t, ppi)]
            if w == "down" or not w and up:                       # its own note, or the plan below that says the pipe comes up here
                came = [c for c in came if not any(c is u for u in up)]
                out.append(t)
            elif called and not w:
                out.append(dict(t, passes=called))
            elif not w:
                out.append(dict(t, passes={"state": "open", "why": "The note at the pipe that says UP or DN was not read, so the app does not know if the pipe passes this floor, where the beam is."}))
            elif why_up:
                out.append(dict(t, passes={"state": "above", "why": f"The pipe is marked UP: it starts on this floor and passes the slab above. The beams there were not checked, because {why_up}."}))
        return out + came


__all__ = ["Floors", "next_up", "way_of", "SAME_IN", "class_of"]
