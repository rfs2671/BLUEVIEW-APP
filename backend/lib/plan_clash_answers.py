"""What a person said of a line of the problems list: "Real problem", "Not a problem" or "Ask the engineer", with who, when and what the screen showed.

One document a place, in a collection of its own: a reading of the drawings replaces every row of the list, and never touches these. A place is found again
by its id, else by what it shows, else by where it stands (the same drawing, the same kind, a floor in common, the middles within ONE_SPOT_PT). Where it looks
the same the answer stands; where it changed the line is open again and says what was answered. An answer never takes a line off the list, changes no
count of it, and is no word about safety: what carries the building is still the engineer's to decide.

Pure: dicts in, dicts out. No database, no clock."""
from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from lib import plan_floor_names as FN
from lib.plan_clash_list import ONE_SPOT_PT, _floors, _middle, every_place
from lib.plan_dates import day_words

COLLECTION = "plan_clash_answers"
REAL, NOT, ENGINEER = "real_problem", "not_a_problem", "ask_engineer"
WORDS = {REAL: "Real problem", NOT: "Not a problem", ENGINEER: "Ask the engineer"}
STILL = "The engineer still decides this"
NOT_YET = "Not answered yet"
#: letters of a note; places of one press; changes kept of one place
MOST_NOTE, MOST_PLACES, MOST_HISTORY = 1000, 500, 200

_CARRIES = re.compile(r"concrete|beam|column|stud|steel|brac|shear|wall|slab|footing|foundation|joist|girder|rebar|\bpost\b|struct|engineer", re.I)
_NUMBER = re.compile(r"\d+(?:[./]\d+)*")
#: what an answer is made of, as it is put back by an undo
_STATE = ("answer", "note", "shown", "place", "answered_by", "answered_by_name", "answered_by_role", "answered_at")


# ---- a line of the list

def answerable(payload: Dict[str, Any]) -> List[dict]:
    """Every line a person can answer: the places (those under a folded line too), what the app could not read, and what does not match."""
    return [i for i in [*every_place(payload.get("items") or []), *(payload.get("not_checked") or []), *(payload.get("inconsistencies") or [])] if i.get("id")]


def _kind(i: dict) -> str:
    return str(i.get("kind") or ("unread" if "crosses" in i or i.get("why") is not None else "differs"))


def _sheet(i: dict) -> str:
    s = (i.get("crop") or {}).get("sheet") or next(iter(i.get("sheets") or ()), "")
    return re.sub(r"\.00$", "", str(s or ""))


def _words(i: dict) -> str:
    return " ".join(str(x) for x in (i.get("title") or i.get("a"), i.get("title") and "" or i.get("b"), *(i.get("story") or ()), i.get("what"), i.get("why")) if x)


def _near(v: Any) -> Any:
    if isinstance(v, (list, tuple)):
        return [_near(x) for x in v]
    return round(float(v)) if isinstance(v, (int, float)) and not isinstance(v, bool) else v


def shown(i: dict) -> str:
    """A mark of what the line showed: what it is about, how sure the app was, its floors, its numbers and the drawing's own shapes. Not the page's id (a
    sheet read again gets a new one) and not the wording, which the app may better without the drawing having changed."""
    c = i.get("crop") or {}
    shapes = {k: _near(c.get(k) or []) for k in ("marks", "hits", "runs", "member", "members")}
    marks = [_kind(i), i.get("status"), i.get("element"), i.get("tag"), i.get("track"), sorted(_floors(i)), _sheet(i), _NUMBER.findall(_words(i)), shapes]
    if not any(shapes.values()):                                # nothing drawn to go by: its words
        marks += [i.get("level"), i.get("where"), _near(c.get("box") or []), _words(i), i.get("note") if not c else None]
    return hashlib.sha1(json.dumps(marks, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:16]


def needs_engineer(i: dict) -> bool:
    """Whether the engineer decides, whatever a person says of it. Only a line for a look on site that names nothing which carries the building does not."""
    return i.get("status") != "within_tolerance" or bool(_CARRIES.search(f"{_words(i)} {i.get('note') or ''}")) or bool((i.get("crop") or {}).get("member") or (i.get("crop") or {}).get("members"))


def mark(payload: Dict[str, Any]) -> List[dict]:
    """The lines of a list just built, each given its `shown` and `engineer`."""
    out = answerable(payload)
    for i in out:
        i["shown"], i["engineer"] = shown(i), needs_engineer(i)
    return out


def place_of(i: dict) -> Dict[str, Any]:
    """What the screen showed, kept with the answer: enough to find the place again and to say what it was."""
    c = i.get("crop") or {}
    mid = _middle(i)
    return {"id": i["id"], "track": i.get("track"), "kind": _kind(i), "title": str(i.get("title") or i.get("what") or " meets ".join(str(i[k]) for k in ("a", "b") if i.get(k)) or i.get("note") or ""),
            "where": str(i.get("place") or i.get("where") or ""), "floors": sorted(_floors(i)), **({"printed": i["spelled"]["printed"]} if (i.get("spelled") or {}).get("printed") is not None else {}), "floors_text": i.get("floors_text") or i.get("level"), "sheet": _sheet(i), "status": i.get("status"), **({"category": i["category"]} if i.get("category") else {}),
            "story": [str(s) for s in i.get("story") or ()], "middle": [round(v, 1) for v in mid] if mid else None, "crop": {k: c[k] for k in ("box", "marks", "hits", "member") if c.get(k)} or None}


# ---- the same place after a new reading

def _far(p: dict, i: dict) -> Optional[float]:
    """How far the place of an answer is from a line of the list (pt on the drawing), or None when it is another place."""
    if p.get("track") != i.get("track") or p.get("kind") != _kind(i) or p.get("sheet") != _sheet(i):
        return None
    if not FN.floors_meet(p, _floors(i), i):
        return None
    m, n = p.get("middle"), _middle(i)
    if m and n:
        d = math.dist(m, n)
        return d if d <= ONE_SPOT_PT else None
    return 0.0 if not m and not n and (p.get("title"), p.get("where")) == (place_of(i)["title"], place_of(i)["where"]) else None


def _as_shown(doc: dict, i: dict) -> bool:
    """The line shows what it showed when it was answered, whatever the set calls the floor today."""
    return doc.get("shown") == i.get("shown") or FN.same_but_for_the_name(doc.get("place") or {}, doc.get("shown"), i)


def bind(docs: Sequence[dict], lines: Sequence[dict]) -> Tuple[Dict[str, dict], List[dict]]:
    """({line id: its answer's document}, the documents whose place is not in the list any more). One answer goes to one line at most."""
    docs = sorted(docs, key=lambda d: str(d.get("answered_at") or d.get("changed_at") or ""), reverse=True)
    got: Dict[str, dict] = {}
    left = [d for d in docs if d.get("place")]
    by_id = {str(i["id"]): i for i in lines}

    def take(d: dict, i: dict) -> None:
        got[str(i["id"])] = d
        left.remove(d)
    for d in list(left):
        i = by_id.get(str(d["place"].get("id")))
        if i is not None and str(i["id"]) not in got and i.get("track") == d["place"].get("track"):
            take(d, i)
    for d in list(left):
        i = next((i for i in lines if d.get("shown") and _as_shown(d, i) and str(i["id"]) not in got), None)
        if i is not None:
            take(d, i)
    pairs = sorted(((f, n, k) for n, d in enumerate(left) for k, i in enumerate(lines) if str(i["id"]) not in got for f in [_far(d["place"], i)] if f is not None))
    late = list(left)
    for _f, n, k in pairs:
        if late[n] in left and str(lines[k]["id"]) not in got:
            take(late[n], lines[k])
    return got, left


def new_id(project_id: str, line_id: str, docs: Iterable[dict]) -> str:
    """The `_id` of a place's first answer: the same for two people who answer it at once."""
    taken, n = {str(d.get("_id")) for d in docs}, 0
    while True:
        key = "clash:" + hashlib.sha1(f"{project_id}|{line_id}|{n or ''}".encode("utf-8")).hexdigest()[:24]
        if key not in taken:
            return key
        n += 1


# ---- an answer

def clean_note(v: Any) -> str:
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", str(v or "")).strip()[:MOST_NOTE]


def stands(doc: Optional[dict], i: dict) -> bool:
    return bool(doc and doc.get("answer") and _as_shown(doc, i))


def check(doc: Optional[dict], i: dict, rev: int, me: str, answer: Optional[str], note: Optional[str], undo: bool) -> str:
    """"write", "done" (it already says so: a second tap) or "taken" (somebody else changed it since this person's screen showed it)."""
    if doc is None:
        return "done" if undo or answer is None else "write"
    said = stands(doc, i)
    same = not undo and (doc["answer"] == answer and (note is None or clean_note(note) == (doc.get("note") or "")) if answer and said else answer is None and not doc.get("answer"))
    if same or undo and not doc.get("answer") and not doc.get("previous"):
        return "done"
    if int(doc.get("rev") or 0) == int(rev or 0):
        return "write"
    since = [h for h in doc.get("history") or () if int(h.get("rev") or 0) > int(rev or 0)]
    if not me or not since or any(str(h.get("by") or "") != me for h in since):
        return "taken"
    return "done" if undo and since[-1].get("undo") else "write"


def make(doc: Optional[dict], i: dict, *, project_id: str, company_id: Any, answer: Optional[str], note: Optional[str], undo: bool, over: int, user_id: str, name: str, role: str, at: str) -> Dict[str, Any]:
    """The document after this press. Every earlier one stays in `history`; `previous` is what an undo gives back."""
    old = {k: v for k, v in (doc or {}).items() if k not in ("_id", "rev")}
    rev = int((doc or {}).get("rev") or 0) + 1
    was = {k: old.get(k) for k in _STATE} if old.get("answer") else None
    blank = dict.fromkeys(_STATE, None)
    if undo:
        now, previous = dict(old.get("previous") or {**blank, "place": old.get("place")}), None
    elif answer is None:
        now, previous = {**blank, "place": old.get("place") or place_of(i)}, was
    else:
        again = stands(doc, i) and old.get("answer") == answer
        now = {"answer": answer, "note": clean_note(note) if note is not None else (old.get("note") or "") if again else "", "shown": i["shown"], "place": place_of(i),
               "answered_by": user_id, "answered_by_name": name, "answered_by_role": role, "answered_at": at}
        previous = old.get("previous") if again else was
    line = {"rev": rev, "over": int(over or 0), "answer": now["answer"], "note": now["note"] or "", "shown": now["shown"], "by": user_id, "by_name": name, "role": role, "at": at, **({"undo": True} if undo else {})}
    return {**old, **now, "project_id": str(project_id), "company_id": company_id, "set": i.get("track"), "previous": previous, "changed_by": user_id, "changed_at": at,
            "history": [*(old.get("history") or []), line][-MOST_HISTORY:]}


# ---- what the screen and the workbook say

def _role(v: Any) -> str:
    from lib.plan_column_questions import role_name
    return role_name(v) if v else ""


def _short(at: Any, now: Any) -> str:
    """"Dec 27", with the year when it is another one."""
    d = day_words(at)
    return re.sub(r", (\d{4})$", lambda m: "" if day_words(now).endswith(m.group(1)) else m.group(0), d)


def _said(doc: dict, me: str, now: Any) -> Dict[str, Any]:
    return {"answer": doc["answer"], "words": WORDS.get(doc["answer"], str(doc["answer"])), "note": doc.get("note") or "", "by": doc.get("answered_by_name") or "a team member", "role": _role(doc.get("answered_by_role")),
            "at": doc.get("answered_at"), "day": _short(doc.get("answered_at"), now), "date": day_words(doc.get("answered_at")), "mine": bool(me and str(doc.get("answered_by") or "") == me)}


def view(doc: dict, i: dict, me: str = "", now: Any = None) -> Dict[str, Any]:
    """The answer of one line. `answer` is None when the line is open: never answered, put back, or changed since (`before` says what was answered then)."""
    now = now or datetime.now()
    base = {"rev": int(doc.get("rev") or 0), "answer": None, "before": None, "engineer": STILL if i.get("engineer", True) else ""}
    if not doc.get("answer"):
        return base
    s = _said(doc, me, now)
    if stands(doc, i):
        return {**base, **s}
    who = "You answered this" if s["mine"] else "This was answered"
    return {**base, "before": {**s, "said": f"{who} before the drawings changed: {s['words']} ({s['by']}, {s['day']})"}}


def kept(docs: Sequence[dict], me: str = "", now: Any = None) -> List[Dict[str, Any]]:
    """The answers whose place is not in the list any more, newest first. None is thrown away."""
    now = now or datetime.now()
    return [{**_said(d, me, now), "title": (d.get("place") or {}).get("title"), "where": (d.get("place") or {}).get("where"), "floors_text": (d.get("place") or {}).get("floors_text"), "track": d.get("set")}
            for d in docs if d.get("answer")]


def taken_words(doc: Optional[dict]) -> str:
    """What the second of two people reads."""
    if not doc:
        return "Somebody else just changed this. Look at it again, then answer."
    last = (doc.get("history") or [{}])[-1]
    who = last.get("by_name") or doc.get("answered_by_name") or "Somebody else"
    if not doc.get("answer"):
        return f"{who} just put this back on the list. Look at it again, then answer."
    return f"{who} answered this just before you: {WORDS.get(doc['answer'], doc['answer'])}. You can still change it."


GONE = "The drawings were read again and this place is not in the list any more. Look at the list again."
CHANGED = "The drawings were read again and this place changed. Look at it again, then answer."


def hatched(n: dict, payload: Dict[str, Any]) -> bool:
    """One question about its hatching stands for this line (lib.plan_hatch_meaning): it is asked and counted there, once."""
    asked = {q["id"] for q in payload.get("hatch_asked") or ()}
    ids = n.get("hatch_questions") or ()
    return bool(ids) and asked.issuperset(ids)


def hatch_said(asked: Sequence[dict], docs: Dict[str, dict], me: str = "", now: Any = None) -> Dict[str, dict]:
    """{id of a question about a hatching: what it was answered}. "Not sure" leaves it open."""
    from lib.plan_hatch_meaning import BUTTONS, NOT_SURE
    now = now or datetime.now()
    got = {q["id"]: docs[q["id"]] for q in asked if (docs.get(q["id"]) or {}).get("answer") not in (None, NOT_SURE)}
    return {k: {**_said(d, me, now), "words": BUTTONS.get(d["answer"], str(d["answer"]))} for k, d in got.items()}


def said_of_hatching(n: dict, payload: Dict[str, Any]) -> Optional[dict]:
    """The answer of a line that a question about its hatching stands for, or None."""
    said = [a for a in ((payload.get("hatch_said") or {}).get(i) for i in n.get("hatch_questions") or ()) if a] if hatched(n, payload) else []
    if not said:
        return None
    words = " or ".join(dict.fromkeys(a["words"] for a in said))
    return {**said[0], "words": f"{words}. Said once for this hatching, it counts from the next reading of the drawings" + (f". {STILL}" if any(a["answer"] == "not" for a in said) else ""), "note": ""}


def counted(payload: Dict[str, Any]) -> List[Tuple[dict, int]]:
    """The lines a person answers, each with how many places it stands for (as problemAnswers.tally on the screen counts): a hatching is one question,
    whatever number of lines it covers."""
    return [(i, 1) for i in every_place(payload.get("items") or [])] + [(q, 1) for q in payload.get("hatch_asked") or ()] + [
        (n, max(1, int(n.get("places") or 1))) for n in payload.get("not_checked") or [] if n.get("crop") and n.get("id") and n.get("crosses") and not hatched(n, payload)]


def answered_line(payload: Dict[str, Any], answers: Dict[str, dict], track: Any = None) -> Optional[str]:
    """"12 to check, 3 answered", or None while nothing is answered."""
    n = {True: 0, False: 0}
    for i, k in counted(payload):
        if track is None or i.get("track") in (None, track):
            n[bool((answers.get(str(i.get("id"))) or {}).get("answer"))] += k
    return f"{n[False]} to check, {n[True]} answered" if n[True] else None


def columns(a: Optional[dict]) -> List[Any]:
    """"Your answer", "Note", "By", "Date" of one line of the workbook."""
    if not a or not a.get("answer"):
        b = (a or {}).get("before")
        if not b and (a or {}).get("not_asked"):
            return [a["not_asked"], None, None, None]
        return [f"{NOT_YET}. This was answered before the drawings changed: {b['words']}", b["note"] or None, ", ".join(x for x in (b["by"], b["role"]) if x), b["date"]] if b else [NOT_YET, None, None, None]
    return [a["words"] + (f". {a['engineer']}" if a.get("engineer") and a["answer"] == NOT else ""), a["note"] or None, ", ".join(x for x in (a["by"], a["role"]) if x), a["date"]]


COLUMNS = ["Your answer", "Note", "By", "Date"]

__all__ = ["COLLECTION", "WORDS", "STILL", "COLUMNS", "answerable", "mark", "shown", "needs_engineer", "place_of", "bind", "new_id", "check", "make", "view", "kept", "hatched", "hatch_said", "said_of_hatching", "taken_words", "answered_line", "columns", "GONE", "CHANGED"]
