"""WHAT PEOPLE ALWAYS SAY OF A SORT OF PLACE on the problems list, so that the next one of that sort is not asked for by itself.

`note_facts` gives a place its CATEGORIES, from facts the check has proven and never from its words: what meets the concrete (an upright pipe, a pipe under
a ceiling, a hole), how it is drawn (in it, a little into it, touching it, beside it with a gap), and whether the two plans agree on that concrete. A place at
which two findings meet has the categories of both. `tally` counts what the people of ONE company answered, and `usual` says of which places on this list the
answer has always been "Not a problem".

What that may do: such places stand in one closed group at the end of the list. They stay on the list, in the file and in every count, and each can be
opened and answered. What it may never do, whatever anybody answered:
  - touch a line for the engineer, or one where the two plans differ about the concrete: CAN_BE_USUAL holds the only categories it works on;
  - say anything of an area the app could not name. Two such areas have only that in common: one can be bare floor and the next a beam.

HOW MANY ANSWERS. ON_ONE_JOB different places on this job, or IN_ALL places over the company's jobs with ON_EACH or more on two of them; every one "Not a
problem", not one otherwise. Eight in a row without a real one still fit with up to 3 real ones in 10 (0.7 ** 8 = 0.06), twelve with 2 in 10: enough to ask
later and together, far too little to drop a place. One building repeats one draughtsman's habits, so what one job shows is used on that job only. Several places
answered with one tap are one look, and count as one answer.

Pure: dicts in, dicts out. No database, no clock."""
from __future__ import annotations

from collections import defaultdict
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from lib import plan_clash_answers as A
from lib.plan_clash_list import every_place

ON_ONE_JOB, IN_ALL, ON_EACH = 8, 12, 4
#: jobs of the company beside this one whose list is looked at for their answers, the last answered first; of the rest only what speaks against is used
MOST_JOBS = 6

SITE = "within_tolerance"
UNNAMED = "unnamed area"
_WHO = {"riser": "pipe", "run": "ceiling pipe", "sleeve": "hole"}
#: the categories that can be "usually fine" -> (one, many)
CAN_BE_USUAL: Dict[str, Tuple[str, str]] = {
    "pipe beside": ("pipe drawn beside concrete", "pipes drawn beside concrete"),
    "pipe touching": ("pipe drawn right against concrete", "pipes drawn right against concrete"),
    "ceiling pipe touching": ("ceiling pipe drawn right at concrete", "ceiling pipes drawn right at concrete"),
    "hole touching": ("hole drawn right at concrete", "holes drawn right at concrete"),
    "open floor, goes up": ("pipe that goes up from the open floor", "pipes that go up from the open floor"),
}
#: for an answer from before its categories were kept: what a line of this kind could have been
_OF_KIND = {"vertical_at_column": ("pipe", "hole"), "vertical_in_concrete_wall": ("pipe", "hole"), "vertical_through_beam": ("pipe", "hole"),
            "horizontal_pipe_in_concrete": ("ceiling pipe",), "pipes_in_open_floor": ("open floor",)}

HERE = "Not asked one by one: on this job people always said these are fine."
JOBS = "Not asked one by one: people on your jobs always said these are fine."


# ---- the category of a place

def _drawn(i: dict) -> Optional[str]:
    """How the concrete and the thing at it are drawn, of one line of the check on one floor."""
    ms = (i.get("_geo") or {}).get("measures") or []
    if i.get("status") != SITE:
        return "in"
    if not ms:
        return None
    if any(float(m.get("overlap_in") or 0) >= 0.05 or float(m.get("centre_depth_in") or 0) >= 0.05 for m in ms):
        return "a little into"
    return "beside" if all(m.get("size_unread") and m.get("gap_in") for m in ms) else "touching"


def of_concrete(items: Iterable[dict]) -> Dict[str, str]:
    """{id: category} of the lines of the concrete check, before the floors of one place are put together."""
    out = {}
    for i in items:
        who, how = _WHO.get((i.get("_geo") or {}).get("source")), _drawn(i)
        if who and how:
            out[str(i.get("id"))] = f"{who} {how}" + (", plans differ" if i.get("plans_differ") else "")
    return out


def _own(i: dict, concrete: Dict[str, str]) -> List[str]:
    ids = [str(x) for x in i.get("ids") or [i.get("id")]]
    if any(x in concrete for x in ids):
        return sorted({concrete.get(x, "not known") for x in ids})
    if i.get("kind") == "pipes_in_open_floor":
        return ["open floor, goes up" if i.get("goes_up") and i.get("rank") != 0 and i.get("status") == SITE else "open floor"]
    return [str(i.get("kind") or "not known")]


def note_facts(items: Sequence[dict], concrete: Dict[str, str]) -> Sequence[dict]:
    """Each line given its `category`, and the ones drawn beside concrete with a gap their own sort (lib.plan_clash_list)."""
    for i in items:
        i["category"] = _own(i, concrete)
        if i["category"] == ["pipe beside"] and i.get("status") == SITE:
            i["sort"] = "beside"
    return items


def note_joined(lines: Sequence[dict], items: Sequence[dict]) -> Sequence[dict]:
    """After two findings at one place became one line: it has the categories of both."""
    of = {str(i.get("id")): i.get("category") or ["not known"] for i in items}
    for p in every_place(lines):
        got, todo, seen = set(p.get("category") or ["not known"]), [str(x) for x in p.get("joined") or ()], set()
        for x in todo:
            if x not in seen:
                seen.add(x)
                got |= set(of.get(x, ["not known"]))
        p["category"] = sorted(got)
    return lines


def category(i: dict) -> List[str]:
    if i.get("category"):
        return list(i["category"])
    return [UNNAMED] if i.get("crosses") is not None and not i.get("kind") else ["not known"]


def can_be_usual(i: dict) -> bool:
    return i.get("status") == SITE and all(c in CAN_BE_USUAL for c in category(i))


# ---- what a company's people answered

def _speaks_of(categories: Iterable[str], status: Any) -> Set[str]:
    """What an answer says something of. One given to a line for the engineer is about what makes it one: that the same pipe stands beside the concrete on
    another floor is neither fine nor a problem by it."""
    return {c for c in categories if status in (None, SITE) or c not in CAN_BE_USUAL}


def _of_answer(d: dict) -> Set[str]:
    """The categories of an answer whose place is no longer there as it was shown: as they were kept with it, else all that its kind could have been."""
    p = d.get("place") or {}
    if p.get("category"):
        return _speaks_of(p["category"], p.get("status"))
    if p.get("status") not in (None, SITE):
        return set()
    who = _OF_KIND.get(str(p.get("kind")), ())
    return {c for c in CAN_BE_USUAL if c.startswith(tuple(who))} if who else set()


def tally(docs: Sequence[dict], lines: Optional[Sequence[dict]]) -> Dict[str, Dict[str, Any]]:
    """{category: {"fine": how many looks said "Not a problem", "other": how many said anything else}} of ONE job. `lines`: its list as it is now (None: not at
    hand, and then only what speaks against is counted). A place counts once whoever answered it, and only while the answer stands: one that was undone, or whose
    place the drawings have since changed or lost, is not a "fine" any more. A "Real problem" counts even then."""
    bound, gone = A.bind(docs, lines) if lines else ({}, list(docs))
    by = {str(i["id"]): i for i in lines or ()}
    out: Dict[str, Dict[str, Any]] = defaultdict(lambda: {"fine": set(), "other": 0})
    for key, d in [*bound.items(), *((None, d) for d in gone)]:
        if not d.get("answer"):
            continue
        i = by.get(key) if key is not None else None
        there = i is not None and A.stands(d, i)
        if d["answer"] == A.NOT:
            for c in _speaks_of(category(i), i.get("status")) if there else ():
                out[c]["fine"].add((str(d.get("answered_by")), str(d.get("answered_at"))))      # one tap for many places is one look
        else:
            for c in _speaks_of(category(i), i.get("status")) if there else _of_answer(d):
                out[c]["other"] += 1
    return {c: {"fine": len(v["fine"]), "other": v["other"]} for c, v in out.items()}


def _where_usual(c: str, here: dict, others: Sequence[dict]) -> Optional[str]:
    """HERE, JOBS or None, of one category."""
    all_ = [t[c] for t in [here, *others] if c in t]
    if c not in CAN_BE_USUAL or any(t["other"] for t in all_):
        return None
    if sum(t["fine"] for t in all_) >= IN_ALL and sum(1 for t in all_ if t["fine"] >= ON_EACH) >= 2:
        return JOBS
    return HERE if here.get(c, {}).get("fine", 0) >= ON_ONE_JOB else None


def usual(lines: Sequence[dict], answers: Dict[str, dict], here: dict, others: Sequence[dict] = ()) -> List[Dict[str, Any]]:
    """[{"one", "many", "line", "ids"}]: the places of this list that are not asked for one by one, by what they are. Answered ones are not among them."""
    says = {c: _where_usual(c, here, others) for c in CAN_BE_USUAL}
    out: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for i in lines:
        a = answers.get(str(i.get("id"))) or {}
        cs = category(i)
        if a.get("answer") or a.get("before") or not can_be_usual(i) or not all(says[c] for c in cs):
            continue                                            # (answered before the drawings changed: it is asked again)
        c = min(cs, key=list(CAN_BE_USUAL).index)
        line = HERE if any(says[x] == HERE for x in cs) else JOBS
        one, many = CAN_BE_USUAL[c]
        out.setdefault((c, line), {"one": one, "many": many, "line": line, "ids": []})["ids"].append(str(i["id"]))
    return list(out.values())


# ---- what the workbook says

def report_line(groups: Sequence[dict]) -> Optional[str]:
    """How many places of the file were not asked one by one, and why."""
    if not groups:
        return None
    n = sum(len(g["ids"]) for g in groups)
    what = [f"{len(g['ids'])} {g['one'] if len(g['ids']) == 1 else g['many']}" for g in groups]
    why = " ".join(dict.fromkeys(g["line"].split(": ", 1)[1].capitalize() for g in groups))
    return (f"{n} place{'s were' if n != 1 else ' was'} not asked about one by one ({', '.join(what)}). {why} "
            f"{'They are' if n != 1 else 'It is'} in this list and in its counts like every other. Check {'them' if n != 1 else 'it'} on site.")


def report_answers(payload: Dict[str, Any]) -> Dict[str, dict]:
    """The answers by line, and the places not asked one by one saying so where an answer would stand."""
    said = dict(payload.get("answers") or {})
    for g in payload.get("usual") or ():
        for k in g["ids"]:
            said.setdefault(k, {"answer": None, "not_asked": g["line"].rstrip(".")})
    return said


__all__ = ["ON_ONE_JOB", "IN_ALL", "ON_EACH", "MOST_JOBS", "CAN_BE_USUAL", "UNNAMED", "HERE", "JOBS", "of_concrete", "note_facts", "note_joined", "category", "can_be_usual", "tally",
           "usual", "report_line", "report_answers"]
