"""AN ANSWER BELONGS TO THE PLACES IT WAS GIVEN FOR. "All of them go through the slab" was said of the places a person had in front of them; a pipe end that
a later reading adds, or finds somewhere else, was not among them: it is open and is asked about, and never drawn as confirmed by a person.

    records(person)                    what people said, each with its places (KEY of the floors' answers)
    of(answers, base, spots, ppi)      for today's places of one question: what was said of each, and under which id
    next_id(answers, base)             the id of the question for those that are left: the answer given before keeps its own
    shown(question)                    a short mark of what a question shows: an answer that carries another was given to an older screen

Bound to places so: the pipe ends without a tag ("ends:"), the toilets without a tank ("hung:"), the floor drain marks without a tag ("fd_mark"), the pipes marked DROP
("drops": yes, they all end at their fixtures, or the ids of those that go through). The ids of
"pass:" and "duct:" are made of the place itself. A fact of the building or a rule for the whole set ("under:", "row_order", "duct_rule") has no places.
Pure."""
from __future__ import annotations

import hashlib
import json
import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

#: under this name the floors' answers carry what was said, with its places
KEY = "answers with their places"
#: a place that a later reading finds this near (inches) is the place it was; further off it has moved
SAME_IN = 1.0
NOT_SURE = "not_sure"
BOUND = ("ends", "hung", "fd_mark", "drops")


def bound(qid: Any) -> bool:
    return str(qid).split(":")[0] in BOUND


def records(person: Optional[dict]) -> Dict[str, Dict[str, Any]]:
    """{id: {"value", "places": [(floor, service, at, said)]}} of the answers that hold for places. One stored without its places holds for none."""
    out: Dict[str, Dict[str, Any]] = {}
    for a in (person or {}).get("answers") or ():
        if not bound(a["id"]):
            continue
        v = a["value"]
        if str(a["id"]).startswith("ends:"):
            said = lambda c: "yes" if v == "all" or isinstance(v, (list, tuple)) and c.get("id") in v else "no"      # noqa: E731
            got = [(str(a.get("floor")), c.get("service"), c.get("at_pt"), said(c)) for c in a.get("choices") or ()]
        elif str(a["id"]).split(":")[0] == "drops":
            got = [(str(p.get("floor")), p.get("service"), p.get("at_pt"), drop_said(v, p.get("id"))) for p in a.get("places") or ()]
        else:
            got = [(str(p.get("floor")), p.get("service"), p.get("at_pt"), str(v).lower()) for p in a.get("places") or ()]
        out[a["id"]] = {"value": v, "places": [g for g in got if g[2]], "by": a.get("by"), "at": a.get("at")}
    return out


def drop_said(value: Any, place: Any) -> str:
    """What an answer to the question of the drops says of one of them: "ends", "through" or "not_sure"."""
    if isinstance(value, (list, tuple, set)):
        return "through" if place in value else "ends"
    return "ends" if str(value).lower() == "yes" else NOT_SURE


def who(answers: Optional[Dict[str, Any]], qid: str) -> Dict[str, Any]:
    """{"by", "at"} of an answer that holds for places."""
    r = ((answers or {}).get(KEY) or {}).get(qid) or {}
    return {"by": r.get("by"), "at": r.get("at")}


def _mine(answers: Optional[Dict[str, Any]], base: str) -> Dict[str, Dict[str, Any]]:
    return {k: r for k, r in ((answers or {}).get(KEY) or {}).items() if k == base or k.startswith(base + ":")}


def of(answers: Optional[Dict[str, Any]], base: str, spots: Sequence[dict], ppi: Optional[float]) -> List[Optional[Tuple[str, str]]]:
    """For each of `spots` ({"floor", "service", "at_pt"}): (what was said: yes, no or not_sure; the id it was said under), or None when nobody was asked about it."""
    out: List[Optional[Tuple[str, str]]] = [None] * len(spots)
    if KEY not in (answers or {}):                                  # a bare answer, given for these very places
        v = (answers or {}).get(base)
        if v is None or not isinstance(v, (list, tuple, set)) and str(v).lower() not in ("all", "yes", "none", "no"):
            return out
        if base == "drops":
            return [(drop_said(v, s.get("id")), base) for s in spots]
        yes = (lambda s: s.get("id") in v) if isinstance(v, (list, tuple, set)) else lambda s: str(v).lower() in ("all", "yes")
        return [("yes" if yes(s) else "no", base) for s in spots]
    near = []
    for n, (k, r) in enumerate(_mine(answers, base).items()):
        for j, (floor, service, at, said) in enumerate(r["places"]):
            for i, s in enumerate(spots):
                if str(s["floor"]) == floor and s.get("service") == service:
                    d = math.dist(at, s["at_pt"])
                    if d <= SAME_IN * (ppi or 1.0):
                        near.append((d, -n, j, i, said, k))
    used = set()
    for _d, n, j, i, said, k in sorted(near):
        if out[i] is None and (n, j) not in used:
            out[i] = (said, k)
            used.add((n, j))
    return out


def next_id(answers: Optional[Dict[str, Any]], base: str) -> str:
    had, n = _mine(answers, base), 2
    if base not in had:
        return base
    while f"{base}:{n}" in had:
        n += 1
    return f"{base}:{n}"


def again(answers: Optional[Dict[str, Any]], base: str, n: int) -> str:
    """What is added to the reason of a question that was answered before for other places."""
    if not _mine(answers, base):
        return ""
    return f". An answer was given before; {'this one was' if n == 1 else 'these were'} not among the places it is known to be about, or {'has' if n == 1 else 'have'} moved since"


def shown(q: dict) -> str:
    return hashlib.sha1(json.dumps([q["id"], q.get("text"), [(c["id"], c.get("at_pt")) for c in q.get("choices") or ()], q.get("places"), q.get("at_pts") or q.get("at_pt")],
                                   default=str).encode()).hexdigest()[:12]


__all__ = ["KEY", "SAME_IN", "bound", "records", "drop_said", "who", "of", "next_id", "again", "shown"]
