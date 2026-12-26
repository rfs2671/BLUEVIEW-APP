"""A NUMBER ONCE GIVEN STAYS. The number of a sleeve is on a printed sheet, on a schedule and in people's mouths: a question answered later, or
a new reading of the drawings, never gives it to another hole.

    keep(rows, given, ppi, prefix)   the rows with the number each was given before; a new one takes the next that was never used
    given_by(docs, given)            what to remember of the floors as they stand: only what is not remembered yet

`given`: [{"floor", "id", "no", "at"}], everything ever numbered, the holes that are gone too: their numbers are not used again. A hole is the one it was
by its id, or by standing where it stood (an answer that names the pipe changes what the id is made of, and not the hole).
Pure of the database."""
from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional, Sequence

#: two holes cannot stand this near each other (inches): what is read here now is the hole that was read here before
SAME_PLACE_IN = 2.0
#: under this name the floors' answers carry what was given, by floor
KEY = "numbers given"


def _n(no: Any) -> int:
    return int(re.sub(r"\D", "", str(no)) or 0)


def by_floor(given: Optional[Sequence[dict]]) -> Dict[str, List[dict]]:
    out: Dict[str, List[dict]] = {}
    for g in given or ():
        out.setdefault(str(g["floor"]), []).append(g)
    return out


def keep(rows: List[dict], answers: Optional[Dict[str, Any]], floor: Any, ppi: Optional[float], prefix: str = "") -> List[dict]:
    """`rows` in the order they would be numbered; each with its "no", sorted by it."""
    mine = [g for g in ((answers or {}).get(KEY) or {}).get(str(floor)) or () if (str(g["no"]).startswith(prefix) if prefix else isinstance(g["no"], int))]
    no: Dict[int, int] = {}
    used: set = set()
    of = {}
    for g in mine:
        of.setdefault(g["id"], g)
    for i, r in enumerate(rows):
        g = of.get(r["id"])
        if g and _n(g["no"]) not in used:
            no[i] = _n(g["no"])
            used.add(no[i])
    near = sorted((math.dist(g["at"], r["at_pt"]), i, _n(g["no"])) for i, r in enumerate(rows) if i not in no for g in mine
                  if g.get("at") and r.get("at_pt") and _n(g["no"]) not in used)
    for d, i, n in near:
        if d <= SAME_PLACE_IN * (ppi or 1.0) and i not in no and n not in used:
            no[i] = n
            used.add(n)
    after = max([_n(g["no"]) for g in mine], default=0)
    for i, r in enumerate(rows):
        if i not in no:
            after += 1
            no[i] = after
        r["no"] = f"{prefix}{no[i]}" if prefix else no[i]
    return [r for _k, r in sorted(((no[i], r) for i, r in enumerate(rows)), key=lambda t: t[0])]


def given_by(docs: Sequence[dict], given: Optional[Sequence[dict]] = None) -> List[dict]:
    had = {(str(g["floor"]), g["id"]) for g in given or ()}
    return [{"floor": str(d["floor"]["key"]), "id": r["id"], "no": r["no"], "at": [float(v) for v in r["at_pt"]] if r.get("at_pt") else None}
            for d in docs for kind in ("sleeves", "ducts", "outlets") for r in d.get(kind) or ()
            if r.get("id") and r.get("no") is not None and (str(d["floor"]["key"]), r["id"]) not in had]
