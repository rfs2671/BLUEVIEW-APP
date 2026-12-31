"""IS C01 A DOOR TAG? - a mark in the shape of the set's door tags that no door schedule lists.

The shape alone proves nothing: EF-1 (a fan), P1 (a partition) and R101 (a room) stand in the same outlines (review,
2026-12-30). THE APP NEVER COUNTS SUCH A MARK BY ITSELF: ONLY A PERSON'S YES DOES. A proof that nothing else of the set has the
mark is a search for a spelling, and the next office spells it another way. What the app finds out only says

  1  whether to ask: where the mark is plainly another trade's thing (elsewhere: a schedule of something else lists it, or a sheet
     of another trade prints it that shows none of the set's doors), nobody is asked, and the line names where it is;
  2  in what order, and which place the picture shows: one with a door drawn at it (drawn_at) comes first.

A person is asked ONCE for the kind of mark, not for each place, floor or number (operator, 2026-12-30): C01, C02 and C07 in one
outline are one kind, what stands before the number, and one question. THE QUESTION IS ONLY FOR SHOWING: an answer is stored for each
mark it showed, in its outline, with the places (docs_of), and what holds is decided place by place (_decide). A later answer
replaces that of its own marks alone. A place nobody was shown is counted by an earlier yes only where nothing speaks against a
door there; otherwise it is asked, and the places that were answered stay counted. "Not a tag" said of a place on a floor's own
picture is an answer for its mark too. An answer that holds no more is named with the reason, never dropped.

The questions are asked, stored and answered beside the door widths' (lib.plan_width_questions), one answer for many doors.
Pure: no database, no network."""
from __future__ import annotations

import hashlib
import math
import re
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

UNLISTED = "plan_tag_not_in_schedule"
#: on an UNLISTED item: it is not known whether the mark is a door's; `HELD` is the count a yes gives
ASK, HELD, SAID_NO = "is_it_a_door", "held", "said_no"
#: ... or it is plainly another trade's thing (where, in words), and nobody is asked; what a person said of one of its places; the
#: outlines it is drawn in; whether a door or window of its own is drawn at each of its places
ANOTHER, PLACE_NO, SHAPES, DRAWN = "another_thing", "place_no", "drawn_in", "door_drawn"
VERDICTS = {"yes": "these_are_tags", "no": "these_are_not_tags", "not_sure": "not_sure"}
YES, NO = "yes", "no"


# ── 1: a door or window is drawn at it ─────────────────────────────────────
#: lines of one door or window meet: ends nearer than this are one drawing
MEET_PT = 3.0


def _openings(page, outlines: Sequence[Sequence[float]], at: Sequence[Tuple[float, float]], reach: float) -> List[List[Any]]:
    """the doors and windows the drawing itself says are such (a layer named for them, a door's swing) within `reach` of the
    places `at`, each its lines. The tags' own outlines are left out, whatever layer they are on."""
    from lib import plan_drawn_openings as pdo
    inside = lambda p, r: r[0] - 1 <= p[0] <= r[2] + 1 and r[1] - 1 <= p[1] <= r[3] + 1       # noqa: E731
    by = lambda s: any(min(s[0][0], s[1][0]) <= x + reach and max(s[0][0], s[1][0]) >= x - reach                            # noqa: E731
                       and min(s[0][1], s[1][1]) <= y + reach and max(s[0][1], s[1][1]) >= y - reach for x, y in at)
    segs = [s for s in pdo.ink(page) if s[2] and by(s) and not any(inside(s[0], r) and inside(s[1], r) for r in outlines)]
    cell, group = {}, list(range(len(segs)))

    def root(i):
        while group[i] != i:
            group[i] = group[group[i]]
            i = group[i]
        return i
    for i, s in enumerate(segs):
        for p in s[:2]:
            kx, ky = int(p[0] // MEET_PT), int(p[1] // MEET_PT)
            for q, j in [e for dx in (-1, 0, 1) for dy in (-1, 0, 1) for e in cell.get((kx + dx, ky + dy), ())]:
                if math.dist(p, q) <= MEET_PT:
                    group[root(j)] = root(i)
            cell.setdefault((kx, ky), []).append((p, i))
    out: Dict[int, List[Any]] = {}
    for i, s in enumerate(segs):
        out.setdefault(root(i), []).append(s)
    boxes = [((min(p[0] for s in o for p in s[:2]) - 1, min(p[1] for s in o for p in s[:2]) - 1,
               max(p[0] for s in o for p in s[:2]) + 1, max(p[1] for s in o for p in s[:2]) + 1), o) for o in out.values()]
    # what stands in the box of a door's swing (its leaf, its frame) is that door
    merged = True
    while merged:
        merged = False
        for i, (a, mine) in enumerate(boxes):
            more = [e for e in boxes[i + 1:] if e[0][0] <= a[2] and a[0] <= e[0][2] and e[0][1] <= a[3] and a[1] <= e[0][3]]
            if more:
                for b, o in more:
                    a, mine = (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])), mine + o
                boxes = boxes[:i] + [(a, mine)] + [e for e in boxes[i + 1:] if not any(e is m for m in more)]
                merged = True
                break
    return [o for _b, o in boxes]


def drawn_at(page, tags: Sequence[Dict[str, Any]], others: Sequence[Dict[str, Any]], reach: Dict[str, float]) -> List[bool]:
    """for each tag {"x", "y", "rect", "families"}: is a door or window drawn at it, within the reach the set's tags have to theirs,
    that is the nearest one of no other tag? `others`: every other tag or outline of the sheet {"x", "y", "rect"}."""
    from lib import plan_drawn_openings as pdo
    far = max([24.0] + [float(reach.get(f) or 0) for t in tags for f in t.get("families") or []]) + 150
    every = list(tags) + [o for o in others if any(math.dist((o["x"], o["y"]), (t["x"], t["y"])) <= far for t in tags)]
    drawn = _openings(page, [t["rect"] for t in every if t.get("rect")], [(t["x"], t["y"]) for t in tags], 2 * far)

    def near(t) -> Tuple[Optional[int], float]:
        d = [(min(pdo.dist(t["x"], t["y"], a, b) for a, b, _k in o), i) for i, o in enumerate(drawn)]
        return (min(d)[1], min(d)[0]) if d else (None, 0.0)
    whose = [near(t) for t in every]
    # a tag has a claim on a door as far as the set's tags stand from theirs; where that is not known, twice as far as a proof reaches
    claim = max([24.0, *reach.values()]) if reach else 48.0
    return [i is not None and d_ <= max([24.0] + [float(reach.get(f) or 0) for f in t.get("families") or []])
            and sum(1 for j, far_ in whose if j == i and far_ <= claim) == 1 for t, (i, d_) in zip(tags, whose)]


# ── 2: nothing else has it ─────────────────────────────────────────────────
_PART = re.compile(r"([A-Z]{1,5})([-. ]?)0*(\d{1,3})([A-Z]?)(?![A-Z0-9])")
#: what may stand between the letters of a mark and its number: "EF-1", "EF - 1", "EF.1", "EF#1", "EF NO. 1", nothing
_BETWEEN = r"(?:[^A-Z0-9,;]{0,3}(?:NO\b[^A-Z0-9,;]{0,3})?)"
#: what follows a mark in a list or a range of them: "EF-1, 2 & 3", "EF-1 THRU EF-4", "EF-1/EF-2"
_MORE = r"\s*(?P<how>,|&|/|\+|\bAND\b|\bOR\b|\bTO\b|\bTHRU\b|\bTHROUGH\b|-|–|—)\s*(?:{0}" + _BETWEEN.replace("{", "{{").replace("}", "}}") + r"|-)?0*(?P<n>\d{{1,3}})(?![\dA-Z\"'/])"


def _mark(m: str) -> Optional[Tuple[str, int, str]]:
    got = _PART.fullmatch(str(m).strip().upper())
    return (got.group(1), int(got.group(3)), got.group(4)) if got else None


def said_in(text: Any, marks: Sequence[str]) -> Dict[str, str]:
    """{mark: the print that names it} of a line, by itself or in a list or a range. C1 names C01: offices write both"""
    text = re.sub(r"\s+", " ", str(text or "").upper())
    want = {m: k for m in marks if (k := _mark(m))}
    out: Dict[str, str] = {}
    for head in sorted({k[0] for k in want.values()}):
        if not all(c in text for c in head):
            continue
        spelled = r"[. ]{0,2}".join(head)               # "E.F."
        more = re.compile(_MORE.format(spelled))
        for at in re.finditer(rf"(?<![A-Z0-9])(?<![A-Z]\.){spelled}{_BETWEEN}0*(\d{{1,3}})([A-Z]?)(?![A-Z0-9])", text):
            named = {(int(at.group(1)), at.group(2))}
            last, end = int(at.group(1)), at.end()
            while m := more.match(text, end):
                n = int(m.group("n"))
                if m.group("how") in ("TO", "THRU", "THROUGH", "-", "–", "—") and last < n:
                    named |= {(i, "") for i in range(last, n + 1)}
                named.add((n, ""))
                last, end = n, m.end()
            for w, k in want.items():
                if k[0] == head and k[1:] in named:
                    out.setdefault(w, text[at.start():end])
    return out


def _lines(words: Sequence[Any]) -> List[str]:
    """the print as lines: words side by side, and a word straight under another (a mark in two lines of a bubble)"""
    rows: List[List[Any]] = []
    for w in sorted(words, key=lambda w: ((w[2] + w[4]) / 2, w[1])):
        mid, tall = (w[2] + w[4]) / 2, max(1.0, w[4] - w[2])
        row = next((r for r in rows[-6:] if abs((r[-1][2] + r[-1][4]) / 2 - mid) <= 0.4 * tall), None)
        if row is None:
            rows.append([w])
        else:
            row.append(w)
    out = [str(w[0]) for w in words]
    for r in rows:
        r.sort(key=lambda w: w[1])
        out += [" ".join(str(w[0]) for w in r)] + [f"{a[0]} {b[0]}" for a, b in zip(r, r[1:])]
    heads = [w for w in words if re.fullmatch(r"[A-Za-z]{1,5}-?", str(w[0]))]
    for w in [w for w in words if re.fullmatch(r"\d{1,3}[A-Za-z]?", str(w[0]))] if heads else ():
        out += [f"{h[0]}{w[0]}" for h in heads if abs((h[1] + h[3]) - (w[1] + w[3])) <= 8 and 0 <= (w[2] + w[4] - h[2] - h[4]) / 2 <= 2.2 * (w[4] - w[2])]
    return out


def printed_in(words: Sequence[Any], marks: Sequence[str], but: Sequence[Sequence[float]] = ()) -> Dict[str, str]:
    """{mark: the print that names it} of a page, outside the boxes `but`"""
    in_ = lambda w: any(b[0] - 1 <= (w[1] + w[3]) / 2 <= b[2] + 1 and b[1] - 1 <= (w[2] + w[4]) / 2 <= b[3] + 1 for b in but)   # noqa: E731
    left = [w for w in words if not in_(w)]
    out: Dict[str, str] = {}
    for t in dict.fromkeys(_lines(left)):
        for m, as_ in said_in(t, marks).items():
            out.setdefault(m, as_)
    return out


def room_at(words: Sequence[Any], rect: Sequence[float]) -> bool:
    """does a line of ordinary words stand straight over or under the outline, as a room's name does over its number ("OFFICE" / R101)"""
    tall, mid = rect[3] - rect[1], (rect[0] + rect[2]) / 2
    return any(re.fullmatch(r"[A-Za-z]{3,}[.,]?", str(w[0])) and w[1] - 2 <= mid <= w[3] + 2
               and (-1 <= rect[1] - w[4] <= tall or -1 <= w[2] - rect[3] <= tall) for w in words)


def _texts(v: Any) -> List[str]:
    if isinstance(v, dict):
        return [t for x in v.values() for t in _texts(x)]
    if isinstance(v, (list, tuple)):
        return [t for x in v for t in _texts(x)]
    return [str(v)] if v not in (None, "") else []


def page_key(p: Dict[str, Any]) -> Tuple[str, str]:
    return str(p.get("file_id")), str(p.get("page_number"))


def _things(schedule: Dict[str, Any]) -> bool:
    """is it a schedule of something else than doors and windows"""
    return bool(schedule.get("name")) and not re.search(r"DOOR|WINDOW|OPENING|HARDWARE", str(schedule["name"]).upper())


def _another_trades(p: Dict[str, Any], words: Sequence[Any], doors: Sequence[str]) -> bool:
    """is the page another trade's and shows none of the architect's plan: it is no plan by its title, and prints no mark of the set's
    doors and windows"""
    from lib.plan_text import discipline_from_sheet_number
    trade = discipline_from_sheet_number(str(p.get("sheet_number") or ""))
    return trade not in (None, "AR", "ID", "GN") and not re.search(r"\bPLANS?\b", str(p.get("sheet_title") or "").upper()) \
        and not {str(w[0]).strip().upper() for w in words} & {str(d).upper() for d in doors}


def elsewhere(marks: Sequence[str], mine: Dict[Tuple[str, str], List[Sequence[float]]], pages: Sequence[Dict[str, Any]],
              words_of: Callable[[Dict[str, Any]], Any], schedules: Sequence[Dict[str, Any]] = (), doors: Sequence[str] = ()
              ) -> Dict[str, Tuple[str, bool]]:
    """{mark: (where else the set has it, in words; is it plainly another trade's thing there)}. `mine`: {page_key: the outlines of
    the marks' tags there}; `doors`: the marks the door and window schedules list; `words_of` raises for a page that cannot be read.

    One letter and a number ("C1", "P 2") stand on every trade's sheets for many things: only a schedule's own cell is plain."""
    out: Dict[str, Tuple[str, bool]] = {}

    def say(m, words, plain=False, as_=""):
        plain = plain and not re.search(r"\d\s*[-–—]\s*0*\d", as_)       # ("EF-1 - 20 CFM" is no range of fans)
        if m not in out or plain and not out[m][1]:
            out[m] = (words, plain)
    for s in schedules:
        for t in _texts(s.get("rows")):
            cell = re.sub(r"\s+", " ", t.strip().upper())
            for m, as_ in said_in(t, marks).items():
                say(m, f"the {s.get('name') or 'schedule'} on sheet {s.get('sheet_number')} has {as_} too",
                    _things(s) and (cell == as_ or len(kind_of(m)) > 1 and cell.startswith(as_)), as_)
    unread: Dict[str, Tuple[str, bool]] = {}
    for p in pages:
        left = [m for m in marks if not out.get(m, ("", False))[1]]
        if not left:
            break
        sheet = str(p.get("sheet_number") or "")
        for m in said_in(sheet, left):
            say(m, f"there is a sheet {sheet}")
        try:
            words = words_of(p)
        except Exception:                               # noqa: BLE001 - what a page that cannot be opened prints is not known
            words = None
        if not words:
            why = f"sheet {sheet} could not be searched for it" if sheet else "a page could not be searched for it"
            for m in left:
                unread.setdefault(m, (why, False))
            continue
        here = page_key(p) in mine
        found = printed_in(words, left, mine.get(page_key(p)) or ())
        trades = bool(found) and not here and _another_trades(p, words, doors)
        for m, as_ in found.items():
            say(m, f"{f'sheet {sheet}' if sheet else 'a page without a number'} prints {as_} {'outside such a tag ' if here else ''}too",
                trades and len(kind_of(m)) > 1, as_)
    return {**unread, **out}


# ── the question ───────────────────────────────────────────────────────────
def kind_of(mark: Any) -> str:
    """what stands before the number: C01 and C02 are one kind"""
    return re.match(r"[A-Z]*", str(mark).upper()).group(0)


def items_of(records: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """the marks only a person can settle, those nobody is asked about too: a yes may have been given before"""
    return [r for r in records if r.get("kind") == UNLISTED and r.get(HELD) and (r.get(ASK) or r.get(ANOTHER))]


def listed_words(it: Dict[str, Any], one: bool = True) -> str:
    """what the door schedules say of the mark, and no more than is known"""
    if it.get("written_in"):
        return f"the {it['written_in']} lists {'it' if one else 'them'} only together with others"
    if it.get("unread_schedule"):
        return f"the app could not read the marks of the {it['unread_schedule']}"
    return f"no {noun(it)} schedule lists {'it' if one else 'them'}"


def noun(it: Dict[str, Any]) -> str:
    return "window" if "WINDOW" in str(it.get("family") or "").upper() and "DOOR" not in str(it.get("family") or "").upper() else "door"


def in_words(it: Dict[str, Any]) -> str:
    """what a line says of a mark that waits, behind "so it is not counted: " """
    if it.get(ANOTHER):
        return f"{it[ANOTHER]}, so it is taken for that"
    n, why = int(it[HELD]["count"]), it.get("unlisted_why")
    if it.get(BEFORE):
        return f"{it[BEFORE]}; now {why or 'it stands at a new place'}, please look again"
    return (f"{why}. A" if why else "a") + " person has to say if " + (f"it is a {noun(it)} tag" if n == 1 else f"these {n} are {noun(it)} tags")


# ── the places, and what was answered ──────────────────────────────────────
#: on an item: what a person said of the mark before the place that waits was there; the mark has a number in the same outline;
#: a kind of record: an answer whose places are not on the drawings any more
BEFORE, MORE, SET_ASIDE = "said_before", "more_of_it", "mark_answer_set_aside"
NOT_SURE = "not_sure"
#: at a "not a tag" of a floor's picture: its sheet is not in use
GONE = "gone"
#: at a place of an item: which of its outlines it stands in, whether a room's name stands at it; where else the set has the mark
WHICH, ROOM, ELSEWHERE = "in", "room", "elsewhere"


def _alike(a: Sequence[Dict[str, Any]], b: Sequence[Dict[str, Any]]) -> bool:
    """is one of the outlines `a` one of the outlines `b`; not known is like not known"""
    from lib.plan_openings import same_shape
    return (not a) == (not b) and (not a or any(same_shape(x, y) for x in a for y in b))


def _time(a: Dict[str, Any]) -> float:
    try:
        t = datetime.fromisoformat(str(a.get("answered_at") or "").replace("Z", "+00:00"))
        return (t if t.tzinfo else t.replace(tzinfo=timezone.utc)).timestamp()
    except ValueError:
        return 0.0


def _doubts(it: Dict[str, Any], p: Dict[str, Any]) -> List[str]:
    """what speaks against a door's tag at this one place, and against the mark wherever it stands. What a reading without these fields
    says of the mark counts against all its places"""
    own = [w for w, on in (("no door or window of its own is drawn at it", not p.get("door")), ("a room's name stands at it", p.get(ROOM)),
                           ("it is printed outside such a tag too", it.get("outside"))) if on] if DRAWN in it else []
    wide = it.get(ANOTHER) or (it.get(ELSEWHERE) if ELSEWHERE in it else None if own else it.get("unlisted_why"))
    return own + ([str(wide)] if wide else [])


def _spots(items: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """every place of the marks a person can settle: {of: the item's number, key: (set, door or window, letters), mark, sheet, box,
    outline, doubts, ...}. The outline is a list of one, or empty where it is not known."""
    out = []
    for i, it in enumerate(items):
        shapes, held = list(it.get(SHAPES) or []), it[HELD]
        for p in held.get("places") or []:
            k = p.get(WHICH)
            out.append({"of": i, "key": (str(it.get("track") or "filed"), noun(it), kind_of(it.get("subject"))), "mark": str(it.get("subject")),
                        "sheet": str(it.get("sheet") or ""), "box": [round(float(b), 1) for b in p["box"]], "door": bool(p.get("door")), "place": p,
                        "outline": shapes if len(shapes) == 1 else [shapes[k]] if k is not None and k < len(shapes) else [],
                        "doubts": _doubts(it, p), "another": bool(it.get(ANOTHER)),
                        "file_hash": held.get("file_hash"), "page_number": held.get("page_number")})
    return out


def _same_place(q: Dict[str, Any], p: Dict[str, Any]) -> bool:
    """is `p` the place `q` a person was shown: the same spot of the same page, whatever that sheet is called now, or of the sheet of
    that name in a newer file"""
    if q.get("file_hash") and q["file_hash"] == p.get("file_hash"):
        if str(q.get("page_number")) != str(p.get("page_number")):
            return False
    elif str(q.get("sheet")) != str(p.get("sheet")):
        return False
    a, b = q["box"], p["box"]
    at = lambda s, r: r[0] - 1 <= (s[0] + s[2]) / 2 <= r[2] + 1 and r[1] - 1 <= (s[1] + s[3]) / 2 <= r[3] + 1       # noqa: E731
    return at(a, b) or at(b, a)


def _entries(items: Sequence[Dict[str, Any]], answers: Optional[Dict[str, Dict[str, Any]]], gone: bool = False) -> List[Dict[str, Any]]:
    """What was answered, the newest first: one entry for each mark in one outline, with the places the person was shown. "Not a tag"
    said of a place on a floor's own picture is one too (`gone`: those of sheets not in use). (An answer of the older form, one for a whole card, is not read.)"""
    out = [dict(a, _id=str(i), at=(_time(a), int(a.get("n") or 0))) for i, a in (answers or {}).items()
           if a.get("of") == "mark" and a.get("answer") in (YES, NO, NOT_SURE)]
    floor = {}
    for it in items:
        for a in it.get(PLACE_NO) or ():
            key = (str(it.get("track") or "filed"), noun(it), str(a["mark"]), str(a["places"]), str(a.get("answered_at")))
            floor[key] = dict(a, _id="|".join(key), at=(_time(a), 0), answer=NO, floor=True, track=key[0], noun=key[1], marks=[a["mark"]])
    return sorted(out + [f for f in floor.values() if bool(f.get(GONE)) == gone], key=lambda e: (e["at"], e["_id"]), reverse=True)


def _saw(e: Dict[str, Any], p: Dict[str, Any]) -> bool:
    return (not e.get(SHAPES) or not p["outline"] or _alike(e[SHAPES], p["outline"])) and any(_same_place(q, p) for q in e["places"])


def _of_it(e: Dict[str, Any], p: Dict[str, Any]) -> bool:
    """is it an answer about this mark in this outline"""
    return (e["track"], e["noun"], e["mark"]) == (*p["key"][:2], p["mark"]) and (_alike(e.get(SHAPES) or [], p["outline"]) or _saw(e, p))


def _decide(p: Dict[str, Any], entries: Sequence[Dict[str, Any]], of_mark: Sequence[Dict[str, Any]],
            lost: Sequence[Dict[str, Any]] = ()) -> Dict[str, Any]:
    """What holds for one place: {"is": YES, NO, ASK or ANOTHER, "by": the answer that says so, "over": the one it overrules, "how":
    "seen" (the person was shown this place), "mark" (the same mark in the same outline) or "kind" (another number of it), "before": a
    yes that does not reach this place, "why": what speaks against it, "sure": a "not sure" said of it}. `of_mark`: every place of the
    same mark, `lost`: each no said of it on a floor's picture that is not in use.

    A NO IS FOR THE MARK, in its outline, wherever it stands (one given to a card that asked only about new places, `here`, is for
    those). A YES IS FOR WHAT WAS SHOWN. It holds for a place nobody was shown only where nothing speaks against a door there; for
    another number of the kind, only where nothing does anywhere and every number answered so far was a yes."""
    kin = [e for e in entries if (e["track"], e["noun"], kind_of(e["mark"])) == p["key"]]
    own = [e for e in kin if _of_it(e, p)]
    seen = next((e for e in own if _saw(e, p)), None)
    wide = next((e for e in own if e["answer"] in (YES, NO) and not e.get("here")), None)

    def holds(what, by, how):
        over = next((e for e in own if e["at"] < by["at"] and e["answer"] in (YES, NO) and e["answer"] != what and (not e.get("here") or _saw(e, p))), None)
        # (a person who changes their own answer is not quoted against themselves)
        if over and bool(over.get("floor")) == bool(by.get("floor")) and over.get("answered_by_name") == by.get("answered_by_name"):
            over = None
        return {"is": what, "by": by, "how": how, "over": over, "before": None, "why": [], "sure": None}

    def ask(before=None, why=()):
        return {"is": ANOTHER if p["another"] and not before else ASK, "by": None, "how": "", "over": None, "before": before, "why": list(why), "sure": seen}
    if wide and wide["answer"] == NO and (seen is None or wide["at"] > seen["at"]):
        return holds(NO, wide, "seen" if _saw(wide, p) else "mark")
    if seen:
        return holds(seen["answer"], seen, "seen") if seen["answer"] in (YES, NO) else ask()
    if wide:
        against = p["doubts"] + _standing_no(own) + [_of_mark(e) for e in lost if e["at"] > wide["at"]][:1]
        return holds(YES, wide, "mark") if not against else ask(wide, against)
    if own:
        return ask()
    alike = [e for e in kin if _alike(e.get(SHAPES) or [], p["outline"])]
    newest: Dict[str, Dict[str, Any]] = {}
    for e in alike:
        if not e.get("here"):
            newest.setdefault(e["mark"], e)
    said = {e["answer"] for e in newest.values()}
    if said == {NO} and not p["another"]:
        return holds(NO, next(iter(newest.values())), "kind")
    if said == {YES} and not any(q["doubts"] for q in of_mark) and not _standing_no(alike) and not lost:
        return holds(YES, next(iter(newest.values())), "kind")
    return ask()


def _standing_no(entries: Sequence[Dict[str, Any]]) -> List[str]:
    """a place of the same mark (or kind) that a person said is no tag, and nobody has said otherwise since: something else is drawn so.
    (Where something spoke against a door there, that is why; it says nothing of a place where nothing does.)"""
    for e in entries:
        if e["answer"] == NO and any(not any(f["at"] > e["at"] and f["answer"] == YES and f["mark"] == e["mark"] and any(_same_place(r, q) for r in f["places"])
                                             for f in entries) for q in e["places"] if not q.get("doubts")):
            return [f"{_who(e)} said {e['mark']} on sheet {', '.join(_sheets(e))} is not a {e['noun']} tag"]
    return []


def _settled(items: Sequence[Dict[str, Any]], answers: Optional[Dict[str, Dict[str, Any]]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """(every place of the items with what holds for it, `now`; the answers)"""
    spots, entries, lost = _spots(items), _entries(items, answers), _entries(items, None, gone=True)
    of: Dict[Any, List[Dict[str, Any]]] = {}
    for p in spots:
        of.setdefault((p["key"], p["mark"]), []).append(p)
    for p in spots:
        p["now"] = _decide(p, entries, of[(p["key"], p["mark"])], [e for e in lost if (e["track"], e["noun"], e["mark"]) == (*p["key"][:2], p["mark"])])
    return spots, entries


def _more(p: Dict[str, Any], spots: Sequence[Dict[str, Any]], but: Sequence[Dict[str, Any]] = ()) -> bool:
    """is the same mark in the same outline counted at another place (than those of `but`)"""
    return any(q["now"]["is"] == YES and q["mark"] == p["mark"] and q["key"] == p["key"] and _alike(q["outline"], p["outline"])
               and not any(q is b for b in but) for q in spots)


# ── the question ───────────────────────────────────────────────────────────
def _hash(*of: Any) -> str:
    return hashlib.sha1("|".join(map(str, of)).encode()).hexdigest()[:20]


def _drawn(shapes: Sequence[Dict[str, Any]]) -> List[str]:
    return sorted(f"{[round(c, -1) for c in s['corners']]} {round(s['long'])} {round(s['short'])} {round(s['fill'], 1)}" for s in shapes)


def _groups(spots: Sequence[Dict[str, Any]]) -> List[Tuple[Tuple[str, str, str], List[Dict[str, Any]], List[Dict[str, Any]]]]:
    """[((set, door or window, letters), outline, places)]: one entry for each kind of mark. ONLY FOR SHOWING: it decides nothing"""
    out: List[Tuple[Tuple[str, str, str], List[Dict[str, Any]], List[Dict[str, Any]]]] = []
    for p in sorted(spots, key=lambda p: (p["sheet"], p["mark"])):
        got = next((g for g in out if g[0] == p["key"] and _alike(p["outline"], g[1])), None)
        if got is None:
            out.append(got := (p["key"], p["outline"], []))
        got[2].append(p)
    return sorted(out, key=lambda g: g[0])


def _shown(places: Sequence[Dict[str, Any]]) -> str:
    return _hash(*sorted(f"{p['sheet']}:{p['mark']}:{round(p['box'][0])},{round(p['box'][1])}" for p in places))


def _and(names: Sequence[str], most: int = 4) -> str:
    names = list(names)
    if len(names) > most:
        names = names[:most - 1] + [f"{len(names) - most + 1} more like them"]
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def _cards(made: str, project: Any, spots: Sequence[Dict[str, Any]]) -> List[Tuple[str, List[Dict[str, Any]], Optional[Dict[str, Any]]]]:
    """[(id, places, the answer they have)] of one kind: the places that wait, those of each answer given, and those an answer was carried
    over to. THE ID COMES FROM WHAT THE CARD HOLDS, its marks, outlines and places, and nothing else: a place is on one card, so no two
    cards have one id, and a card that is answered as it stands keeps its own"""
    wait: List[Dict[str, Any]] = []
    told: Dict[Any, List[Dict[str, Any]]] = {}
    held: Dict[str, List[Dict[str, Any]]] = {}
    for p in spots:
        now = p["now"]
        if now["is"] == ASK:
            wait.append(p)
        elif now["is"] in (YES, NO) and not now["by"].get("floor"):          # (what was said on a floor's picture is changed there)
            by = now["by"]
            if now["how"] == "seen":
                told.setdefault((by["at"][0], str(by.get("card")), str(by.get("answered_by")), now["is"]), []).append(p)
            else:
                held.setdefault(now["is"], []).append(p)
    named = lambda ps: made + _hash(project, *sorted(                                                       # noqa: E731
        f"{p['key']}:{p['mark']}:{_drawn(p['outline'])}:{p['sheet']}:{p['file_hash']}:{p['page_number']}:{p['box']}" for p in ps))
    out: List[Any] = [(named(wait), wait, None)] if wait else []
    out += [(named(ps), ps, ps[0]["now"]["by"]) for _k, ps in sorted(told.items(), key=lambda e: e[0], reverse=True)]
    return out + [(named(ps), ps, ps[0]["now"]["by"]) for _is, ps in sorted(held.items())]


def every(project_id: Any, items: Sequence[Dict[str, Any]], answers: Optional[Dict[str, Dict[str, Any]]] = None,
          sets: Optional[Dict[str, str]] = None, *, prefix: str) -> List[Dict[str, Any]]:
    """The questions, answered or not, in the shape of the shared picture question: one for each kind of mark that waits, one for each
    answer given. Those with a door drawn at every place come first."""
    from lib.plan_search import _track_label
    out: List[Dict[str, Any]] = []
    items = items_of(items)
    spots, _all = _settled(items, answers)
    groups = _groups(spots)
    many = len({k[0] for k, _s, _g in groups} | set(sets or {})) > 1
    for key, outline, of_kind in groups:
        track, tag, _kind = key
        slot = f"{prefix}k-{_hash(project_id, *key, *_drawn(outline))}"      # (one kind of mark is one of a set's few questions, whatever it holds by then)
        for card, got, by in _cards(f"{prefix}k-", project_id, of_kind):
            first = items[min(p["of"] for p in got)]
            got = sorted(got, key=lambda p: (not p["door"], p["sheet"], p["mark"], p["box"]))         # (the picture shows the first)
            its = list({p["of"]: items[p["of"]] for p in got}.values())
            marks, sheets, n = sorted({p["mark"] for p in got}), sorted({p["sheet"] for p in got}), len(got)
            one, one_place, whole = len(marks) == 1, n == 1, all(p["door"] for p in got)
            whys = {str(_why_of(it, [p for p in got if items[p["of"]] is it]) or "") for it in its}
            # (what is kept as shown to the person is shown: each mark's own, where they differ)
            each = {m: list(dict.fromkeys(d for p in got if p["mark"] == m for d in p["doubts"])) for m in marks}
            each = {} if len(whys) == 1 and (one or whole) else {m: ds for m, ds in each.items() if ds}
            why = whys.pop() if len(whys) == 1 else ""
            if whole and not why:
                why = f"a {tag} is drawn at {'it' if one_place else 'each of them'}"
            units = []
            for m in marks:
                mine = [p for p in got if p["mark"] == m]
                drawn: List[Dict[str, Any]] = []
                drawn += [s for p in mine for s in p["outline"] if s not in drawn and not any(s is d for d in drawn)]
                here = bool(mine[0]["now"]["by"].get("here")) if by and mine[0]["now"]["how"] == "seen" else _more(mine[0], of_kind, got)
                units.append({"mark": m, "here": here, SHAPES: [s for i, s in enumerate(drawn) if s not in drawn[:i]], "places": [
                    {k: p[k] for k in ("sheet", "box", "file_hash", "page_number", "doubts")} for p in mine]})
            before = list(dict.fromkeys(_said(p["now"]["before"], p, True)[0] for p in got if p["now"]["before"]))
            stay = [u["mark"] for u in units if u["here"]]
            unsure = [p["now"]["sure"] for p in got]
            told = by["answer"] if by else NOT_SURE if all(unsure) else None
            said_by = by or unsure[0] or {}
            their = f"{'It is' if one else 'They are'} drawn like this set's {tag} tags, and {listed_words(first, one)}"
            out.append({
                "kind": "spot", "group_id": card, "spot_id": card, "slot": slot, "tag": ", ".join(marks), "track": track, "sheet": got[0]["sheet"],
                "floor": ", ".join(sheets), "callout": "", "hidden": False,
                "question": (f"Is {marks[0]} a {tag} tag" if one else f"Are {_and(marks)} {tag} tags")
                + (f" ({(sets or {}).get(track) or _track_label(track, [])})" if many else "") + "?",
                "where": (f"One place, on sheet {sheets[0]}." if one_place else
                          f"{n} places, on sheet{'s' if len(sheets) > 1 else ''} {', '.join(sheets)}. The picture shows one of them, {got[0]['mark']}."),
                "help": f"{their}" + (f"; {why}" if why and (one or whole) else "") + f". One answer settles {'it' if one_place else f'all {n}'}."
                + "".join(f" {b}." for b in before) + "".join(f" {m}: {'; '.join(ds)}." for m, ds in each.items()),
                "buttons": {"yes": f"Yes, {'a ' if one else ''}{tag} tag{'' if one else 's'}", "no": "No, something else", "not_sure": "Not sure"},
                "verdicts": dict(VERDICTS), "count": n, "shown": _shown(got), "unproven": not whole,
                "places": [{"sheet": p["sheet"], "mark": p["mark"], "box": p["box"], **({"door": True} if p["door"] else {})} for p in got],
                "asked": {"kind": list(key), "marks": marks, "units": units}, "answer": told,
                "seen": _hash(*sorted(f"{p['sheet']}:{p['mark']}:{p['box']}:{(p['now']['by'] or p['now']['sure'] or {}).get('_id')}" for p in got)),
                "answered_by": str(said_by.get("answered_by_name") or "") if told else "", "building_blocked_by": [],
                "finishes": f"Yes counts {'it' if one_place else 'them'} as {'a ' if one_place else ''}{tag}{'' if one_place else 's'}. "
                            f"No leaves {'it' if one_place else 'them'} out{'' if one_place else ' on every floor'}."
                + (f" What is counted of {_and(stay)} already stays either way." if stay else "")})
    return sorted(out, key=lambda q: q["unproven"])


def docs_of(project_id: Any, q: Dict[str, Any], said: Dict[str, Any], answers: Dict[str, Dict[str, Any]], *, prefix: str) -> List[Dict[str, Any]]:
    """The rows an answer to the question `q` writes, ONE FOR EACH MARK: the set, the exact mark, the outline, door or window, the places
    shown, and `said` (what, who, when). A row is only ever added: an answer replaces an older one by being newer, for its own mark
    alone. The id is the mark's next number, so two people cannot both write it."""
    track, tag, _letters = q["asked"]["kind"]
    rows = [a for a in answers.values() if a.get("of") == "mark"]
    out = []
    for u in q["asked"]["units"]:
        mine = [a for a in rows if (a["track"], a["noun"], a["mark"]) == (track, tag, u["mark"]) and _alike(a.get(SHAPES) or [], u[SHAPES])]
        key = max(mine, key=lambda a: a["n"])["key"] if mine else _hash(project_id, track, tag, u["mark"], *_drawn(u[SHAPES][:1]))
        n = 1 + max((a["n"] for a in rows if a["key"] == key), default=0)
        out.append(dict(said, _id=f"{prefix}m-{key}-{n}", of="mark", key=key, n=n, track=track, noun=tag, marks=list(q["asked"]["marks"]),
                        card=q["group_id"], **u))
    return out


# ── what the lines say ─────────────────────────────────────────────────────
def said_once(said: Sequence[str]) -> List[str]:
    """the same answer said of the sheet it was given on and of another is said once"""
    return [s for s in dict.fromkeys(said) if not (m := re.fullmatch(r"(.+ said )\S+ on sheets? .+ is (not an? \w+ tag)", s)) or f"{m.group(1)}it is {m.group(2)}" not in said]


def beside(mark: str, rest: Sequence[Dict[str, Any]]) -> Tuple[str, str]:
    """(why the number of a mark a person said is a tag is "at least", what is said of those that are not in it) from its other items"""
    waits, out = [], []
    for h in sorted(rest, key=lambda h: str(h.get("sheet"))):
        n, sheet, mine = int((h.get(HELD) or {}).get("count") or 0), h.get("sheet"), bool(h.get(MORE) or not h.get(SHAPES) and not h.get(HELD))
        where = f"{mark}{'' if mine else ' in another outline'} on sheet {sheet}"
        if h.get(ASK):
            waits.append(f"{f'{n} more ' if mine else ''}{where} {'wait' if mine and n > 1 else 'waits'} for an answer" + (f", {h['unlisted_why']}" if mine and h.get("unlisted_why") else ""))
        else:
            out.append(f"{where} is not in the number: {h.get(SAID_NO) or h.get(ANOTHER) or listed_words(h)}")
    return "at least this many: " + " and ".join(waits) if waits else "", "; ".join(dict.fromkeys(out))


def no_floor(mark: str, items: Sequence[Dict[str, Any]]) -> str:
    """what is said of places a person said yes to on sheets no floor is known for"""
    return " and ".join(f"{int(h['proven']['count'])} {mark} on sheet {h.get('sheet')}, the floor of which is not known" for h in items)


def set_aside(h: Dict[str, Any], items: Sequence[Dict[str, Any]], counted: bool) -> str:
    """what is said of an answer whose places are not on the drawings any more, "" where the drawings now say the same. `items`: the
    mark's other items, `counted`: a schedule's count has the mark"""
    row = next((i for i in items if i.get("row_not_read")), None)
    other = sorted({str(i.get("sheet")) for i in items if i.get(SHAPES) or i.get(HELD)})
    proven = any(i.get("proven") for i in items)
    if h.get("elsewhere_now") and not counted:
        return f"{h['said']}; now that place is on no sheet in use, please look again"
    if counted or proven and not other:
        return "" if h["answer"] == YES else f"{h['said']}; now {'a schedule lists it and it is' if counted else 'the plans prove it and it is'} counted, please look again"
    now = (f"a row of the {row['row_not_read']} on sheet {row['row_on']} that was not read may list it" if row else
           f"it stands in another outline on sheet {', '.join(other)}" if other else
           f"the tag on sheet {', '.join(sorted({str(i.get('sheet')) for i in items}))} could not be read" if items else "no sheet in use has it")
    return f"{h['said']}; now {now}, please look again" if items or h["answer"] == YES else ""


def _who(a: Dict[str, Any]) -> str:
    from lib.plan_spot_questions import when
    return str(a.get("answered_by_name") or "A team member") + (f" on {when(a['answered_at'])}" if a.get("answered_at") else "")


def _sheets(e: Dict[str, Any]) -> List[str]:
    return sorted({str(q["sheet"]) for q in e["places"]})


def _of_mark(e: Dict[str, Any]) -> str:
    on = _sheets(e)
    return f"{_who(e)} said {e['mark']} on sheet{'s' if len(on) > 1 else ''} {', '.join(on)} is {'' if e['answer'] == YES else 'not '}a {e['noun']} tag"


def _said(e: Dict[str, Any], p: Dict[str, Any], yes: bool) -> Tuple[str, bool]:
    """(what the person said, in words that hold for what they were shown; is this place among it)"""
    what = f"{'' if yes else 'not '}a {p['key'][1]} tag"
    if e["mark"] == p["mark"]:
        same = p["sheet"] in _sheets(e) and (not yes or _saw(e, p))
        return (f"{_who(e)} said it is {what}" if same else _of_mark(e)), same
    marks = list(e.get("marks") or [e["mark"]])
    return (f"{_who(e)} said {_and(marks)} " + (f"is {what}" if len(marks) == 1 else f"are {'' if yes else 'not '}{p['key'][1]} tags")
            + f", and {p['mark']} is the same kind of mark"), False


def _why_of(it: Dict[str, Any], got: Sequence[Dict[str, Any]]) -> Optional[str]:
    """what speaks against a door's tag at these places of the item, in words"""
    if len(got) == len(it[HELD].get("places") or []) and not any(p["now"]["before"] for p in got):
        return it.get("unlisted_why")
    n, without = len(got), sum(not p["door"] for p in got)
    if DRAWN in it and without:
        return "no door or window of its own is drawn at " + ("it" if n == 1 else "any of them" if without == n else f"{without} of its {n} places")
    return next((w for p in got for w in p["doubts"] + p["now"]["why"]), None)


def _since(p: Dict[str, Any]) -> List[str]:
    """WHAT CAME TO LIGHT SINCE THE ANSWER is said beside it: it holds for what the person saw"""
    known = [d for q in p["now"]["by"]["places"] if _same_place(q, p) for d in q.get("doubts") or []]
    return [d for d in p["doubts"] if d not in known]


def _part(it: Dict[str, Any], got: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    held = it[HELD]
    return held if len(got) == len(held.get("places") or []) else dict(held, places=[p["place"] for p in got], count=len(got))


def _refused(it: Dict[str, Any], got: Sequence[Dict[str, Any]], more: bool) -> Dict[str, Any]:
    said = "; ".join(dict.fromkeys(_said(p["now"]["by"], p, False)[0] + (f"; before that {_said(p['now']['over'], p, True)[0]}" if p["now"]["over"] else "") for p in got))
    it = {k: v for k, v in it.items() if k not in (ASK, HELD, ANOTHER, PLACE_NO, "proven")}
    return dict(it, **{SAID_NO: said}, **({MORE: True} if more else {}),
                detail=f"{it.get('subject')} on {it.get('sheet')} ({it.get('track') or 'filed'} set) is not counted as a {noun(it)}: {said}")


def _yes(it: Dict[str, Any], got: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    out, names, since = [], [], []
    for p in got:
        now = p["now"]
        said, same = _said(now["by"], p, True)
        if not same:
            on = "on" if now["how"] == "kind" else "also at a new place on" if p["sheet"] in _sheets(now["by"]) else "also on"
            said = f"{on} sheet {p['sheet']}, counted because {said}"
        out.append(said + (f"; before that {_said(now['over'], p, False)[0]}" if now["over"] else ""))
        names.append(str(now["by"].get("answered_by_name") or "a person"))
        since += [f"now {d}, please look again" for d in _since(p)]
    said = "; ".join(dict.fromkeys(out + since))
    held = _part(it, got)
    return dict({k: v for k, v in it.items() if k not in (ASK, HELD, ANOTHER, PLACE_NO, "unlisted_why")}, proven=dict(
        held, named_by=sorted(set(names)), named=int(held["count"]), basis="a person said these are tags", said=said),
        detail=f"{it.get('subject')} on {it.get('sheet')} ({it.get('track') or 'filed'} set) is counted as a {noun(it)}, {said}, and {listed_words(it)}")


def _waits(it: Dict[str, Any], got: Sequence[Dict[str, Any]], more: bool) -> Dict[str, Any]:
    before = "; ".join(dict.fromkeys(_said(p["now"]["before"], p, True)[0] for p in got if p["now"]["before"]))
    if not before and not more and len(got) == len(it[HELD].get("places") or []) and it.get(ASK):
        return it
    return dict({k: v for k, v in it.items() if k != ANOTHER}, **{ASK: True, HELD: _part(it, got), "unlisted_why": _why_of(it, got)},
                **({BEFORE: before} if before else {}), **({MORE: True} if more else {}))


def apply(project_id: Any, records: Sequence[Dict[str, Any]], answers: Dict[str, Dict[str, Any]], *, prefix: str) -> List[Dict[str, Any]]:
    """The records with every answered mark settled, place by place: a yes gives it its count, a no leaves it out, what waits is as it
    was. A sheet whose places of a mark have more than one of these has an item for each. A mark's newest answer that holds nowhere,
    because the drawings have not that mark, or not that place, any more, is a record of its own (SET_ASIDE): never dropped in silence."""
    items = items_of(records)
    spots, entries = _settled(items, answers)
    lost = _entries(items, None, gone=True)
    if not entries and not lost:
        return list(records)
    of = {id(it): i for i, it in enumerate(items)}
    out: List[Dict[str, Any]] = []
    for r in records:
        mine: Dict[str, List[Dict[str, Any]]] = {}
        for p in (p for p in spots if p["of"] == of[id(r)]) if id(r) in of else ():
            mine.setdefault(p["now"]["is"], []).append(p)
        if not mine:
            out.append(r)
        for what, got in mine.items():
            more = any(_more(p, spots) for p in got)
            out.append(_yes(r, got) if what == YES else _refused(r, got, more) if what == NO else _waits(r, got, more) if what == ASK else dict(
                r, **{HELD: _part(r, got)}))
    aside = []
    for e in lost:                                      # (while a place of the mark has no newer answer, and is not left out already)
        its = [p["now"] for p in spots if (*p["key"][:2], p["mark"]) == (e["track"], e["noun"], e["mark"])]
        if any(now["is"] != NO and not (now["by"] and now["by"]["mark"] == e["mark"] and now["by"]["at"] > e["at"]) for now in its):
            aside.append((e, True))
    left: List[Dict[str, Any]] = []
    for e in entries:                                   # (the newest first)
        if e["answer"] == NOT_SURE or any(
                (e["track"], e["noun"], e["mark"]) == (f["track"], f["noun"], f["mark"]) and _alike(e.get(SHAPES) or [], f.get(SHAPES) or []) for f in left):
            continue
        left.append(e)
        there = [p["now"] for p in spots if _of_it(e, p)]
        # in effect at a place, named beside one, or no other than what holds everywhere
        if not there or not any(e in (now["by"], now["before"], now["over"]) for now in there) and any(now["is"] != e["answer"] for now in there):
            aside.append((e, bool(there)))
    return out + [{"record_type": "set_health", "kind": SET_ASIDE, "project_id": str(project_id), "track": e["track"], "sheet": "", "subject": e["mark"],
                   "noun": e["noun"], "answer": e["answer"], "said": _of_mark(e), "elsewhere_now": there,
                   "detail": f"{_of_mark(e)}; {'that place is on no sheet in use now' if there else 'it does not wait for an answer on any sheet in use now'}"}
                  for e, there in aside]


def no_at_a_place(records: Sequence[Dict[str, Any]], checks: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The records, each mark with every "not a tag" a person said of a place that prints EXACTLY it, in its outline, on a floor's own
    picture (PLACE_NO); `every` and `apply` weigh them with the other answers. A circle round column C1 says nothing of the door tag
    C01. Which outline the place has is known from the mark's own item there: on a sheet that is not in use any more it is not, so
    such a no is only named (GONE)."""
    said = []
    for d in checks:
        for p in d.get("places") or []:
            word = re.sub(r"\s+", "", str(p.get("words") or "")).upper()
            if p.get("answer") == NO and _mark(word):
                said.append((d, p, word))
    if not said:
        return list(records)

    out = list(records)
    asked = {id(r) for r in items_of(records)}
    spots = _spots(items_of(records))

    in_use = {(str(r.get("track") or "filed"), str(r.get("sheet"))) for r in records if r.get("sheet")}

    def stands_in(d, p, w) -> Tuple[Optional[str], Optional[List[Dict[str, Any]]]]:
        """(door or window, the outline) of the place; the outline None: its sheet is not in use; (None, None): no item's place"""
        x, y = float(p["x"]), float(p["y"])
        for q in spots:
            if (q["mark"].upper(), q["sheet"], q["key"][0]) == (w, str(d.get("sheet_number")), str(d.get("track") or "filed")) \
                    and q["box"][0] - 1 <= x <= q["box"][2] + 1 and q["box"][1] - 1 <= y <= q["box"][3] + 1:
                return q["key"][1], q["outline"]
        kinds = {noun({"family": f}) for f in p.get("families") or []}
        return (kinds.pop() if len(kinds) == 1 and (str(d.get("track") or "filed"), str(d.get("sheet_number"))) not in in_use else None), None
    said = [(d, p, w, *stands_in(d, p, w)) for d, p, w in said]
    for i, r in enumerate(out):
        mine = []
        for d, p, w, kind, outline in said if id(r) in asked else ():
            if w == str(r.get("subject")).upper() and kind == noun(r) and str(d.get("track") or "filed") == str(r.get("track") or "filed") \
                    and (outline is None or _alike(outline, r.get(SHAPES) or [])):
                x, y = float(p["x"]), float(p["y"])
                mine.append({**{k: p.get(k) for k in ("answered_by_name", "answered_at")}, "mark": str(r["subject"]), SHAPES: outline, **({GONE: True} if outline is None else {}),
                             "places": [{"sheet": str(d.get("sheet_number") or ""), "box": [x - 1, y - 1, x + 1, y + 1]}]})
        if mine:
            out[i] = dict(r, **{PLACE_NO: mine})
    return out
