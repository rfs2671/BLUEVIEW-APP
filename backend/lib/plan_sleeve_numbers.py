"""A NUMBER ONCE GIVEN STAYS. The number of a sleeve is on a printed sheet, on a schedule and in people's mouths: a question answered later, or
a new reading of the drawings, never gives it to another hole.

    keep(rows, given, ppi, prefix)   the rows with the number each was given before; a new one takes the next that was never used
    given_by(docs, given)            what to remember of the floors as they stand: only what is not remembered yet

A number follows its floor when the set gives it another key, and one of a floor that is not known any more is retired (lib.plan_floor_names.given_now):
no NEW hole gets it. That never takes it from a hole this floor itself gave it to. Only two old floors that the set shows to be ONE take numbers from each
other: the one both gave to different holes, for the printed sheets of that floor do contradict each other.

`given`: [{"floor", "id", "no", "at"}], everything ever numbered, the holes that are gone too: their numbers are not used again. A hole is the one it was
by its id, or by standing where it stood (an answer that names the pipe changes what the id is made of, and not the hole).
Pure of the database."""
from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

#: two holes cannot stand this near each other (inches): what is read here now is the hole that was read here before
SAME_PLACE_IN = 2.0
#: under this name the floors' answers carry what was given, by floor
KEY = "numbers given"
#: in it, until the floors of the set are known (`settle`): the numbers as they were stored, and what the sheets print
_AS_STORED = ("as stored",)


def _n(no: Any) -> int:
    return int(re.sub(r"\D", "", str(no)) or 0)


def by_floor(given: Optional[Sequence[dict]], names: Optional[Dict[str, Any]] = None) -> Dict[Any, Any]:
    out: Dict[Any, Any] = {_AS_STORED: (list(given or ()), names)}
    for g in given or ():
        out.setdefault(str(g["floor"]), []).append(g)
    return out


def settle(answers: Optional[Dict[str, Any]], floors: Sequence[Any]) -> None:
    """Once the floors of the set are known (`floors`), each number is put under the one it belongs to today, or retired."""
    from lib.plan_floor_names import given_now
    held = (answers or {}).get(KEY) or {}
    if _AS_STORED not in held:
        return
    given, names = held[_AS_STORED]
    now = {"printed": {**{str(f): [str(f)] for f in floors}, **((names or {}).get("printed") or {})}}
    for f in [f for f in held if f != _AS_STORED]:
        del held[f]
    for g in given_now(given, now):
        held.setdefault(str(g["floor"]), []).append(g)


def _same_place(a: dict, b: dict, reach: float) -> bool:
    return bool(a.get("at") and b.get("at")) and math.dist(a["at"], b["at"]) <= reach


def _nobodys(mine: Sequence[dict], reach: float) -> set:
    """The numbers no hole keeps: those that two floors now SHOWN to be one gave to two holes. (A floor that only could be this one shows nothing.)"""
    out: set = set()
    by: Dict[int, List[dict]] = {}
    for g in mine:
        if not g.get("retired"):
            by.setdefault(_n(g["no"]), []).append(g)
    for n, gs in by.items():
        if len({g.get("was") for g in gs}) > 1 and any(a.get("was") != b.get("was") and not _same_place(a, b, reach) for i, a in enumerate(gs) for b in gs[:i]):
            out.add(n)
    return out


def keep(rows: List[dict], answers: Optional[Dict[str, Any]], floor: Any, ppi: Optional[float], prefix: str = "") -> List[dict]:
    """`rows` in the order they would be numbered; each with its "no", sorted by it."""
    mine = [g for g in ((answers or {}).get(KEY) or {}).get(str(floor)) or () if (str(g["no"]).startswith(prefix) if prefix else isinstance(g["no"], int))]
    after = max([_n(g["no"]) for g in mine], default=0)
    no: Dict[int, int] = {}
    used = _nobodys(mine, SAME_PLACE_IN * (ppi or 1.0))
    of: Dict[Any, dict] = {}                                # what each hole was called LAST, by whichever key its floor had then
    for g in reversed([g for g in mine if not g.get("retired") and _n(g["no"]) not in used]):
        if g["id"] not in of and not any(o.get("was") != g.get("was") and _same_place(o, g, SAME_PLACE_IN * (ppi or 1.0)) for o in of.values()):
            of[g["id"]] = g
    for i, r in enumerate(rows):
        g = of.get(r["id"])
        if g and _n(g["no"]) not in used:
            no[i] = _n(g["no"])
            used.add(no[i])
    near = sorted((math.dist(g["at"], r["at_pt"]), i, _n(g["no"])) for i, r in enumerate(rows) if i not in no for g in of.values()
                  if g.get("at") and r.get("at_pt") and _n(g["no"]) not in used)
    for d, i, n in near:
        if d <= SAME_PLACE_IN * (ppi or 1.0) and i not in no and n not in used:
            no[i] = n
            used.add(n)
    for i, r in enumerate(rows):
        if i not in no:
            after += 1
            no[i] = after
        r["no"] = f"{prefix}{no[i]}" if prefix else no[i]
    return [r for _k, r in sorted(((no[i], r) for i, r in enumerate(rows)), key=lambda t: t[0])]


def given_by(docs: Sequence[dict], given: Optional[Sequence[dict]] = None, names: Optional[Dict[str, Any]] = None) -> List[dict]:
    """`names`: what the sheets of each floor print (lib.plan_floor_names), kept with a number where that is not the floor's own key. A number is remembered
    again only when something else was said of its hole since: another number, or a number under a key no floor of today has. The last word stands."""
    from lib.plan_floor_names import PRINTED, may_be
    was = {k: {PRINTED: v} for k, v in ((names or {}).get("printed") or {}).items() if v and v != [k]}
    today = {str(d["floor"]["key"]) for d in docs}
    last: Dict[tuple, Tuple[int, dict]] = {}
    gone: Dict[str, List[Tuple[int, dict]]] = {}
    for i, g in enumerate(given or ()):
        last[str(g["floor"]), g["id"]] = (i, g)
        if str(g["floor"]) not in today and g.get("at"):
            gone.setdefault(str(g["floor"]), []).append((i, g))
    out = []
    for d in docs:
        f, reach = str(d["floor"]["key"]), SAME_PLACE_IN * ((d.get("frame") or {}).get("ppi") or 1.0)
        others = [x for k, v in gone.items() if may_be(k, f) for x in v]
        for r in (r for kind in ("sleeves", "ducts", "outlets") for r in d.get(kind) or () if r.get("id") and r.get("no") is not None):
            new = {"floor": f, "id": r["id"], "no": r["no"], "at": [float(v) for v in r["at_pt"]] if r.get("at_pt") else None, **was.get(f, {})}
            i, had = last.get((f, r["id"]), (-1, None))
            if had and had["no"] == new["no"] and had.get(PRINTED) == new.get(PRINTED) and not any(j > i and _same_place(g, new, reach) for j, g in others):
                continue
            out.append(new)
    return out
