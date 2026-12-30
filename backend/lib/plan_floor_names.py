"""ONE FLOOR, TWO KEYS. What people said, and the numbers of holes, are stored under the floor's key of that day: "level_2", "ground". Once the titles of the
set show that LEVEL 2 is its 2nd floor (lib.plan_floors_by_the_set) the next reading calls the same floor "2". This module says, FROM THE SET, which floor of
today's reading a stored key is:

    of_pages(pages)                  {"printed": {today's key: [the keys its sheets print]}} of one drawing set
    now_of(floor, printed, names)    today's key of a stored floor, or None: it is not shown to be any of them
    may_be(a, b)                     whether two keys could be one floor, for all that is known

"2" and "level_2" are never one floor by their look: in a set that prints LEVEL 2 and 2ND FLOOR and does not say how they stand they are two.

For the sleeve drawing: `person_now` (a person's answers), `given_now` (the numbers of the holes), `ident` (an id that is made of the floor's key).
For the lists of places: `other_marks`, what the marks of today's lines were in the other spelling of the same set.

Pure: dicts in, dicts out."""
from __future__ import annotations

import re
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple

#: under this name the floors' answers carry the older keys of each floor, and every id that was answered
KEY = "older floor keys"
#: where a stored thing keeps what its floor's sheets printed, when that is not its own key
PRINTED = "floor_printed"

_LOW = {"cellar", "subcellar", "sub_cellar", "basement", "subbasement", "sub_basement", "lower_level", "concourse"}
_STREET = {"ground", "main_floor", "lobby", "concourse"}
_TOP = {"roof", "upper_roof", "main_roof", "bulkhead", "bulkhead_top", "stair_bulkhead"}


# ---- what today's reading calls the floors of a set

def of_pages(pages: Iterable[dict]) -> Dict[str, Any]:
    from lib.plan_floors_by_the_set import PRINTED as TITLE
    from lib.plan_sleeve_titles import floor_keys
    out: Dict[str, Set[str]] = {}
    for p in pages:
        now = floor_keys(p.get("sheet_title"))
        was = floor_keys(p[TITLE]) if TITLE in p else now
        for i, k in enumerate(now):
            out.setdefault(k, set()).update([was[i]] if len(was) == len(now) else [])
    return {"printed": {k: sorted(v) for k, v in sorted(out.items())}}


def _family(f: str) -> str:
    return "n" if f.isdigit() else "level" if re.fullmatch(r"level_\d+", f) else "low" if f in _LOW or re.fullmatch(r"b\d", f) else "street" if f in _STREET else "top" if f in _TOP else "other"


def may_be(a: Any, b: Any) -> bool:
    a, b = str(a), str(b)
    x, y = _family(a), _family(b)
    if a == b:
        return True
    if x == y and x in ("n", "level"):
        return False
    if {x, y} == {"n", "low"} or {x, y} == {"n", "top"}:
        return False
    if {x, y} == {"n", "street"}:                          # the floor at the street is the 1st or none
        return "1" in (a, b)
    return True


def now_of(floor: Any, printed: Optional[Sequence[str]], names: Optional[Dict[str, Any]]) -> Optional[str]:
    """Today's key of a floor stored as `floor`, whose sheets then printed `printed` (None: its own key)."""
    f = str(floor)
    if not names:
        return f
    P = names["printed"]
    was = set(map(str, printed or [f]))
    got = [k for k, v in P.items() if was & set(v)]
    if len(got) == 1:
        return got[0]
    if got:
        return f if f in got else None
    if f in P and f == "1" and P[f] == ["ground"]:         # GROUND is the 1st floor of a set that has no other: the 1ST FLOOR of an earlier set stood over a ground floor
        return None
    return f if f in P else None


# ---- a person's answers about the sleeves of one set

_OF_FLOOR = ("ends", "hung", "under", "electric_room")


def _qid(qid: str, old: str, new: str) -> str:
    kind, _, rest = qid.partition(":")
    return f"{kind}:{new}{rest[len(old):]}" if kind in _OF_FLOOR and (rest == old or rest.startswith(old + ":")) else qid


def person_now(person: Optional[dict], track: str, names: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """The answers document with what was said of one set under today's keys of its floors. An answer whose floor is not shown to be one of today's keeps its old
    key: it holds for no floor, nothing is lost, and the question is asked again."""
    d = dict(person or {})
    if not names or not d.get("answers"):
        return d
    ids: Set[str] = set()
    facts: Dict[str, List[dict]] = {}
    mine = [a for a in d["answers"] if a.get("set") == track]
    moves = [now_of(a["floor"], a.get(PRINTED), names) if a.get("floor") is not None else None for a in mine]
    # what stands under today's key already keeps its id; what comes to it takes the next free one
    out: List[dict] = [{}] * len(mine)
    for n_, (a, new) in sorted(enumerate(zip(mine, moves)), key=lambda x: x[1][1] is not None and x[1][1] != str(x[1][0].get("floor"))):
        old = str(a.get("floor"))
        a = out[n_] = dict(a)                              # (in the order they were given: a later answer goes before an earlier one)
        if a.get("places"):
            a["places"] = [dict(p, floor=now_of(p["floor"], p.get(PRINTED) or (a.get(PRINTED) if str(p["floor"]) == old else None), names) or p["floor"]) if p.get("floor") is not None else p for p in a["places"]]
        if new is not None and new != old:
            qid = _qid(str(a["id"]), old, new)
            if qid.startswith("under:"):
                facts.setdefault(qid, []).append(a)
            elif qid != a["id"]:
                base, n = qid, 2
                while qid in ids:
                    qid, n = f"{base}:{n}", n + 1
            a.update(id=qid, floor=new, first_floor=a.get("first_floor") or old)
            a.setdefault(PRINTED, [old])
        elif new is None and old in names["printed"]:       # today's floor of this key is another one
            a.update(id=f"{a['id']}:was", set=None, was_set=track)
        elif str(a["id"]).startswith("under:"):
            facts.setdefault(a["id"], []).append(a)
        ids.add(a["id"])
    for same in facts.values():                            # one fact of one floor: said twice alike it is one answer, said two ways it is open
        for a in same[1:] if len({str(a["value"]) for a in same}) == 1 else same if len(same) > 1 else ():
            a.update(id=f"{a['id']}:was", set=None, was_set=track)
    d["answers"] = [a for a in d["answers"] if a.get("set") != track] + out
    return d


def stamped(person: Dict[str, Any], track: str, names: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """The document to be stored: each answer with what its floor's sheets print, where that is not the floor's own key."""
    if not names:
        return person
    P = names["printed"]

    def said(x):
        v = P.get(str(x.get("floor")))
        return dict(x, **{PRINTED: v}) if v and v != [str(x["floor"])] and x.get(PRINTED) != v else x

    def one(a):
        if a.get("set") != track:
            return a
        return said(dict(a, places=[said(p) for p in a["places"]]) if a.get("places") else a)
    return dict(person, answers=[one(a) for a in person.get("answers") or ()])


def older(person: Optional[dict], names: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """What `ident` goes by: {"of": {today's key: its older keys}, "ids": every id that was answered}."""
    of: Dict[str, List[str]] = {k: [x for x in v if x != k] for k, v in ((names or {}).get("printed") or {}).items()}
    for a in (person or {}).get("answers") or ():
        if a.get("first_floor") and a["first_floor"] not in of.setdefault(str(a["floor"]), []):
            of[str(a["floor"])].append(a["first_floor"])
    return {"of": {k: v for k, v in of.items() if v}, "ids": {str(a["id"]) for a in (person or {}).get("answers") or ()}}


def ident(answers: Optional[Dict[str, Any]], floor: Any, make: Callable[[str], str]) -> str:
    """`make(floor)`, the id of a question that is made of its floor's key; the id the same question had under an older key of this floor when it was answered then."""
    new, held = make(str(floor)), (answers or {}).get(KEY)
    if not held or new in held["ids"]:
        return new
    return next((i for i in (make(k) for k in held["of"].get(str(floor), ())) if i in held["ids"]), new)


# ---- the numbers of the holes

def given_now(given: Optional[Sequence[dict]], names: Optional[Dict[str, Any]]) -> List[dict]:
    """The numbers ever given, each under today's key of its floor ("was": the key it was given under). One whose floor is not shown to be any of today's is `retired`
    for every floor it could be: nobody can say which hole it names on a printed sheet, so no new hole gets it. A hole that has it by its own floor keeps it."""
    if not names:
        return list(given or ())
    out = []
    for g in given or ():
        new = now_of(g["floor"], g.get(PRINTED), names)
        if new is not None:
            out.append(g if new == str(g["floor"]) else dict(g, floor=new, was=str(g["floor"])))
        else:
            out += [{"floor": k, "id": None, "no": g["no"], "at": None, "retired": True} for k in names["printed"] if may_be(g["floor"], k)]
    return out


# ---- the marks of a list's lines in the other spelling

def of_tracks(by_track: Sequence[Tuple[str, Sequence[dict]]]) -> Dict[str, Any]:
    """What a clash reading keeps of its floors: {"tracks": {set: {key: [printed]}}, "levels": every sheet of the job that names a numbered floor prints LEVEL n}."""
    from lib import plan_sheet_kind as K
    from lib.plan_floors_by_the_set import PRINTED as TITLE
    fams = {t.split("_")[0] for _t, ps in by_track for p in ps for t in K.floors_of(p.get(TITLE) or p.get("sheet_title")) if t.split("_")[0] in ("FLOOR", "LEVEL")}
    return {"tracks": {str(t): of_pages(ps)["printed"] for t, ps in by_track}, "levels": fams == {"LEVEL"}}


_KEYED = re.compile(r"(?:^|_)floors?$|^read_on$")
_OWN_WORDS = re.compile(r"(?:^|_)(?:id|ids|page_id|file_id|file_name|file_hash|sheet_title|titles?_printed|floor_names|key)$")
_QUOTED = re.compile(r"\((['\"]).*?\1\)|\"[^\"]*\"")
_RUN = r"(\d{1,3}(?:(?:, and |, | and | & | to |-)\d{1,3})*)"
_FLOORS = re.compile(r"(?<!\bthis )(?<!\bthat )(?<!\bone )(?<!\bsame )(?<!\beach )(?<!\bevery )(?<!\bper )\b([Ff])loor(s?|\(s\)) " + _RUN)
_NTH = re.compile(r"\b((?:[Tt]he )?)(\d{1,3})(?:st|nd|rd|th) floor(?!s?\w)")
_LEVELS = re.compile(r"\b([Ll])evel(s?|\(s\)) " + _RUN + r"(?!\w)")
_LISTED = re.compile(r"\blevel \d{1,3}(?:, level \d{1,3})* and level \d{1,3}\b")


def _numbers(run: str) -> List[int]:
    m = re.fullmatch(r"(\d+)(?: to |-)(\d+)", run)
    return list(range(int(m.group(1)), int(m.group(2)) + 1)) if m else [int(x) for x in re.findall(r"\d+", run)]


def _nth(n: int) -> str:
    return f"{n}" + ("th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th"))


def _outside_quotes(v: str, f: Callable[[str], str]) -> str:
    out, at = [], 0
    for m in _QUOTED.finditer(v):
        out += [f(v[at:m.start()]), m.group(0)]
        at = m.end()
    return "".join(out) + f(v[at:])


def _to_levels(which: Set[int], listed: bool) -> Callable[[Any, str], str]:
    def run(m):
        ns = _numbers(m.group(3))
        if not set(ns) <= which:
            return m.group(0)
        if listed and len(ns) > 1:
            from lib import plan_floor_order as FO
            said = FO.words([f"level_{n}" for n in ns])
            return said[0].upper() + said[1:] if m.group(1) == "F" else said
        return ("L" if m.group(1) == "F" else "l") + f"evel{m.group(2)} {m.group(3)}"

    def nth(m):
        n = m.group(2)
        return m.group(0) if int(n) not in which else ("Level " if m.group(1) == "The " or not m.group(1) and not m.string[:m.start()].strip() else "level ") + n

    def word(k, v):
        if isinstance(k, str) and _OWN_WORDS.search(k):
            return v
        if v.isdigit():
            return f"level_{v}" if isinstance(k, str) and _KEYED.search(k) and int(v) in which else v
        v = re.sub(r"\bFLOOR_(\d+)\b", lambda m: f"LEVEL_{m.group(1)}" if int(m.group(1)) in which else m.group(0), v)
        return v if v.isupper() or "loor" not in v else _outside_quotes(v, lambda t: _NTH.sub(nth, _FLOORS.sub(run, t)))
    return word


def _to_floors(which: Set[int], style: str) -> Callable[[Any, str], str]:
    def run(m):
        ns = _numbers(m.group(3))
        if not set(ns) <= which:
            return m.group(0)
        if len(ns) == 1 and not m.group(2) and style != "floor":
            return ("The " if m.group(1) == "L" and style == "the" else "the " if style == "the" else "") + f"{_nth(ns[0])} floor"
        return ("F" if m.group(1) == "L" else "f") + f"loor{m.group(2)} {m.group(3)}"

    def listed(m):
        ns = [int(x) for x in re.findall(r"\d+", m.group(0))]
        from lib import plan_floor_order as FO
        return FO.words([str(n) for n in ns]) if set(ns) <= which else m.group(0)

    def word(k, v):
        if isinstance(k, str) and _OWN_WORDS.search(k):
            return v
        v = re.sub(r"\blevel_(\d+)\b", lambda m: m.group(1) if int(m.group(1)) in which else m.group(0), re.sub(r"\bLEVEL_(\d+)\b", lambda m: f"FLOOR_{m.group(1)}" if int(m.group(1)) in which else m.group(0), v))
        return v if v.isupper() or "evel" not in v else _outside_quotes(v, lambda t: _LEVELS.sub(run, _LISTED.sub(listed, t)))
    return word


def respelled(word_of: Dict[str, Set[int]], rows: Sequence[dict], make: Callable[[Set[int]], Callable[[Any, str], str]]) -> List[dict]:
    """The rows with the floors `word_of` names for their set told the other way."""
    from lib.plan_sheet_kind import _words_changed
    words = {t: make(ns) for t, ns in word_of.items() if ns}
    one = lambda r: str(r.get("track") or "filed")                                  # noqa: E731
    return [_words_changed(r, words[one(r)]) if one(r) in words else r for r in rows]


def _levels_of(printed: Dict[str, List[str]]) -> Tuple[Set[int], Set[int]]:
    """(the numbered floors whose sheets print LEVEL n, the levels that have no number and that no other sheet of the set prints as a floor)."""
    a = {int(k) for k, v in printed.items() if k.isdigit() and f"level_{k}" in v}
    return a, {int(k[6:]) for k in printed if re.fullmatch(r"level_\d+", k) and k[6:] not in printed}


def other_marks(rows: Sequence[dict], lines: Sequence[dict], names: Optional[Dict[str, Any]], build: Callable[[List[dict]], List[dict]], shown: Callable[[dict], str]) -> None:
    """Each line gets `spelled`: {"printed": what its floors' sheets print, "levels" / "floors": what its mark was in the other spelling, "set": "levels" when the
    whole job counts in levels}. `build(rows)`: the list made of these rows, `shown(line)`: a line's mark. The same rows in other words: a mark that is
    equal then says that nothing else about the line is another."""
    if not names:
        return
    T = names["tracks"]
    both = {t: _levels_of(p) for t, p in T.items()}
    marks: Dict[str, Dict[str, List[str]]] = {}

    def more(kind: str, new: List[dict]) -> None:
        for i in build(new):
            if i.get("id"):
                got = marks.setdefault(str(i["id"]), {}).setdefault(kind, [])
                m = shown(i)
                if m not in got:
                    got.append(m)
    a, b = {t: x[0] for t, x in both.items()}, {t: x[1] for t, x in both.items()}
    for listed in (False, True) if any(a.values()) else ():
        more("levels", respelled(a, rows, lambda ns, k=listed: _to_levels(ns, k)))
    for style in ("floor", "nth", "the") if any(b.values()) else ():
        more("floors", respelled(b, rows, lambda ns, k=style: _to_floors(ns, k)))
    for i in lines:
        P = T.get(str(i.get("track") or "filed")) or {}
        fs = [str(f).lower() for f in i.get("floors") or ([i["floor"]] if i.get("floor") is not None else [])]
        # (only when every floor of the line is one this set's sheets name: else it is not known, and nothing is said of it)
        i["spelled"] = {"printed": sorted({x for f in fs for x in P[f]}) if all(P.get(f) for f in fs) else None, **marks.get(str(i.get("id")), {}), **({"set": "levels"} if names.get("levels") else {})}


def same_but_for_the_name(stored: Dict[str, Any], mark: Any, line: Dict[str, Any]) -> bool:
    """A line of today shows what it showed when it was answered (`mark`, on `stored`: the place kept with the answer), and only the name of its floor is
    spelled another way in the same set."""
    s = line.get("spelled")
    if not s or not mark:
        return False
    was = stored.get("printed")
    if mark in s.get("levels", ()):                        # LEVEL 2 then, and the set shows today that it is the 2nd floor
        return was is None or set(was) <= set(s.get("printed") or ())
    if mark in s.get("floors", ()):                        # counted as floor 2 then: in a job of levels every LEVEL 2 was, before what the sheets print was kept beside it
        return s.get("set") == "levels" if was is None else was == s["printed"]
    return False


def floors_meet(stored: Dict[str, Any], floors: Set[str], line: Dict[str, Any]) -> bool:
    """Whether the floors of a stored place and of a line have one in common, by today's keys or by what their sheets print."""
    a, s = set(stored.get("floors") or ()), line.get("spelled") or {}
    if not a or not floors or a & floors:
        return True
    if stored.get("printed") is not None:
        return bool(set(stored["printed"]) & set(s.get("printed") or ()))
    old = a | ({f"level_{f}" for f in a if f.isdigit()} if s.get("set") == "levels" else set())
    return bool(old & set(s.get("printed") or ()))


__all__ = ["KEY", "PRINTED", "of_pages", "of_tracks", "now_of", "may_be", "person_now", "stamped", "older", "ident", "given_now", "other_marks", "same_but_for_the_name", "floors_meet"]
