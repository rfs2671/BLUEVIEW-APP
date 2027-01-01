"""What a person said of a line of "Drawings that disagree" or of "An engineer must decide": the same three answers as in the problems list, kept, undone and
shown by the same rules (lib.plan_clash_answers), in a collection of their own.

A list here is named: DISAGREE, or `floor_list` for one floor of the sleeve drawing. An answer stands beside its line and never takes it away: the count of a list,
the red triangles of a sheet and the engineer's list in the files are the same with it and without it.

Pure: dicts in, dicts out. No database, no clock."""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from lib import plan_clash_answers as A

COLLECTION = "plan_place_answers"
DISAGREE = "disagree"
#: the drawings give two thicknesses of a slab: worded from the answers of today, so its words are no mark of what the drawings show
_SLAB = "drawings_disagree_slab"
_NUMBER = re.compile(r"\d+(?:[./]\d+)*")
GONE = "This is not in the list any more. Look at the list again."
CHANGED = "This changed since your screen showed it. Look at it again, then answer."


def floor_list(track: Any, floor: Any) -> str:
    return f"sleeves:{track or 'filed'}:{floor}"


def _mark(*parts: Any) -> str:
    return hashlib.sha1(json.dumps(parts, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:16]


def disagree_lines(findings: Sequence[dict]) -> List[dict]:
    """The findings as lines a person can answer, in their order: one with no key of its own has no answer."""
    out, seen = [], set()
    for f in findings:
        key = str(f.get("key") or "")
        if not key or key in seen:
            continue
        seen.add(key)
        words = str(f.get("sentence") or f.get("detail") or "")
        kind = str(f.get("kind") or "")
        places = [(p.get("sheet"), p.get("printed"), p.get("what") if kind != _SLAB else None) for p in f.get("places") or ()]
        out.append({"id": key, "kind": kind, "track": f.get("track"), "title": words, "where": str(f.get("sheet") or ""), "sheets": [str(f["sheet"])] if f.get("sheet") else [],
                    "shown": _mark(kind, f.get("track"), f.get("sheet"), places, None if kind == _SLAB and places else _NUMBER.findall(words)),
                    "engineer": kind == _SLAB or bool(A._CARRIES.search(words))})
    return out


def decide_lines(doc: dict, track: Any) -> List[dict]:
    """What the engineer must decide on one floor, as lines: a line is known again by its holes, whatever its number in the list is today."""
    out, had = [], {}
    floor = doc["floor"]
    for t in doc.get("trouble") or ():
        of = sorted(str(n) for n in t.get("of") or ())
        base = (str(t.get("kind") or ""), of)
        k = had[str(base)] = had.get(str(base), 0) + 1
        out.append({"id": "e" + _mark(floor_list(track, floor["key"]), base, k), "kind": str(t.get("kind") or "decide"), "track": track, "floor": str(floor["key"]), "floors_text": floor.get("label"),
                    "title": str(t.get("text") or ""), "where": str(floor.get("label") or ""), "shown": _mark(base, str(t.get("text") or "")), "engineer": True, "no": t.get("no")})
    return out


def lists_of_floor(track: Any, floor: Any) -> List[str]:
    """The lists the answers of one floor may be kept under: its own, and those of the other names this floor can have had."""
    f = str(floor)
    more = {"level_1", "ground"} if f == "1" else {"1", "ground"} if f == "level_1" else {"1", "level_1"} if f == "ground" else {f"level_{f}"} if f.isdigit() else {f[6:]} if re.fullmatch(r"level_\d+", f) else set()
    return [floor_list(track, x) for x in [f, *sorted(more)]]


def of_today(docs: Sequence[dict], doc: dict, track: Any, names: Optional[Dict[str, Any]]) -> List[dict]:
    """The answers of a floor's lines, those given while the floor had another key too (lib.plan_floor_names): their line and their mark as they are called today
    where nothing but the floor's name differs. One of a floor that is not shown to be this one is left out."""
    from lib import plan_floor_names as FN
    key = str(doc["floor"]["key"])
    lines, was, out = decide_lines(doc, track), {}, []
    for d in docs:
        f = str(d.get("list") or "")[len(floor_list(track, "")):]
        if FN.now_of(f, d.get(FN.PRINTED), names if names and key in names["printed"] else None) != key:
            continue
        if f != key:
            if f not in was:
                was[f] = decide_lines(dict(doc, floor=dict(doc["floor"], key=f), trouble=[dict(t, text=_told(str(t.get("text") or ""), names, key, f)) for t in doc.get("trouble") or ()]), track)
            pair = next(((n, o) for n, o in zip(lines, was[f]) if o["id"] == (d.get("place") or {}).get("id")), None)
            if pair:
                d = _as(d, *pair)
                d["previous"] = _as(d["previous"], *pair) if d.get("previous") else d.get("previous")
        out.append(d)
    return out


def _as(d: dict, now: dict, was: dict) -> dict:
    return dict(d, place=dict(d.get("place") or {}, id=now["id"]), shown=now["shown"] if d.get("shown") == was["shown"] else d.get("shown"))


def _told(text: str, names: Dict[str, Any], key: str, old: str) -> str:
    """The words of a line with its floors called as they were."""
    from lib.plan_sleeve_places import the_floor
    from lib.plan_sleeve_titles import said
    to = {k: v[0] for k, v in names["printed"].items() if len(v) == 1 and v[0] != k and old != key and not old.isdigit()}
    if old.isdigit():
        to = {k: k[6:] for k in names["printed"] if re.fullmatch(r"level_\d+", k)}
    to[key] = old
    for say in (the_floor, said):
        words = {say(k): say(v) for k, v in to.items() if say(k) != say(v)}
        if words:
            text = re.sub("|".join(r"(?<!\w)" + re.escape(w) + r"(?!\w)" for w in sorted(words, key=len, reverse=True)), lambda m: words[m.group(0)], text)
    return text


#: paper left round the holes of a line in its picture, and the least piece of the sheet that is shown (points on the sheet)
_ROUND, _LEAST = 60.0, 300.0


def look_at(doc: dict, made: Dict[str, Any], line: dict) -> Optional[Tuple[float, float, float, float]]:
    """The piece of the floor's own sheet that shows the holes of one line, None when it has no plan or they have no place."""
    if not made.get("plan") or not made.get("moved"):
        return None
    row = next((t for t in doc.get("trouble") or () if t.get("no") == line.get("no")), None)
    of = {str(n) for n in (row or {}).get("of") or ()}
    dx, dy, k = (*made["moved"], 1.0)[:3]                                            # `k`: how much larger than the architect's sheet it is drawn
    at = [(s["at_pt"][0] * k + dx, s["at_pt"][1] * k + dy) for sort in ("sleeves", "outlets", "ducts", "added") for s in doc.get(sort) or () if str(s.get("no")) in of and s.get("at_pt")]
    if not at:
        return None
    out = []
    for k in (0, 1):
        lo, hi = min(p[k] for p in at) - _ROUND, max(p[k] for p in at) + _ROUND
        more = max(0.0, (_LEAST if k == 0 else 0.7 * _LEAST) - (hi - lo)) / 2
        out.append((max(lo - more, made["plan"][k]), min(hi + more, made["plan"][k + 2])))
    return (out[0][0], out[1][0], out[0][1], out[1][1])


def said(docs: Sequence[dict], lines: Sequence[dict], me: str = "", now: Any = None) -> Dict[str, dict]:
    """{line id: what the screen says of its answer}. An answer whose line changed is not used: the line is open and says what was answered then."""
    got, _gone = A.bind(docs, lines)
    by = {str(i["id"]): i for i in lines}
    out = {k: A.view(d, by[k], me, now) for k, d in got.items()}
    for v in out.values():
        if v.get("before"):
            v["before"] = dict(v["before"], said=v["before"]["said"].replace("before the drawings changed", "before this changed"))
    return out


def beside(rows: Sequence[dict], lines: Sequence[dict], answers: Dict[str, dict]) -> List[dict]:
    """The rows of a floor's list as they are, each with the name, the mark and the answer of its line. None is left out."""
    return [{**r, "id": i["id"], "shown": i["shown"], "said": answers.get(i["id"])} for r, i in zip(rows, lines)]


def with_said(doc: dict, track: Any, docs: Sequence[dict], me: str = "", now: Any = None, names: Optional[Dict[str, Any]] = None) -> dict:
    """The floor with each answer on its line, for a file. A copy: the floor itself is shared between requests."""
    lines = decide_lines(doc, track)
    on = set(lists_of_floor(track, doc["floor"]["key"]) if names else [floor_list(track, doc["floor"]["key"])])
    mine = of_today([d for d in docs if d.get("list") in on], doc, track, names)
    return dict(doc, trouble=beside(doc.get("trouble") or (), lines, said(mine, lines, me, now))) if mine and lines else doc


def columns(docs: Sequence[dict]) -> Tuple[List[Tuple[str, int]], Any]:
    """(the columns a workbook adds to the engineer's list, what they hold for one of its rows); none while nothing is answered."""
    if not any((t.get("said") or {}).get("answer") or (t.get("said") or {}).get("before") for d in docs for t in d.get("trouble") or ()):
        return [], lambda _t: []
    return list(zip(A.COLUMNS, (46, 50, 30, 16))), lambda t: [_plainly(v) for v in A.columns(t.get("said"))]


def _plainly(v: Optional[str]) -> Optional[str]:
    return v.replace("before the drawings changed", "before this changed") if isinstance(v, str) else v


__all__ = ["COLLECTION", "DISAGREE", "GONE", "CHANGED", "floor_list", "lists_of_floor", "of_today", "disagree_lines", "decide_lines", "said", "beside", "look_at", "with_said", "columns"]
