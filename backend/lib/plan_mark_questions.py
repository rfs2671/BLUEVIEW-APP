"""IS C01 A DOOR TAG? - a mark in the shape of the set's door tags that no door schedule lists.

The shape alone proves nothing: EF-1 (a fan), P1 (a partition) and R101 (a room) stand in the same outlines (review,
2026-12-30). THE APP NEVER COUNTS SUCH A MARK BY ITSELF: ONLY A PERSON'S YES DOES. A proof that nothing else of the set has the
mark is a search for a spelling, and the next office spells it another way. What the app finds out only says

  1  whether to ask: where the mark is plainly another trade's thing (elsewhere: a schedule of something else lists it, or a sheet
     of another trade prints it that shows none of the set's doors), nobody is asked, and the line names where it is;
  2  in what order, and which place the picture shows: one with a door drawn at it (drawn_at) comes first.

A person is asked ONCE for the kind of mark, not for each place, floor or number (operator, 2026-12-30): C01, C02 and C07 in one
outline are one kind, what stands before the number. AN ANSWER BELONGS TO WHAT WAS SHOWN: the same letters, in the same outline, of
a door or of a window. For that it holds on every floor, the ones drawn later and the sheets named anew too, and the line quotes the
person only for the marks and sheets they were asked about. "Not a tag" said of one place on a floor's own picture is a no for the
kind only where the place has exactly one of its marks, in its outline; where the kind has a yes, the newer of the two counts for
that mark, and the other is named.

The questions are asked, stored and answered beside the door widths' (lib.plan_width_questions), one answer for many doors.
Pure: no database, no network."""
from __future__ import annotations

import hashlib
import math
import re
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
    n = int(it[HELD]["count"])
    why = f"{it['unlisted_why']}. A person has to say if " if it.get("unlisted_why") else "a person has to say if "
    return why + (f"it is a {noun(it)} tag" if n == 1 else f"these {n} are {noun(it)} tags")


# ── one kind of mark, and what was answered about it ───────────────────────
def _alike(a: Sequence[Dict[str, Any]], b: Sequence[Dict[str, Any]]) -> bool:
    """are all the outlines `a` among the outlines `b`"""
    from lib.plan_openings import same_shape
    return (not a) == (not b) and all(any(same_shape(x, y) for y in b) for x in a)


def _groups(items: Sequence[Dict[str, Any]]) -> List[Tuple[Tuple[str, str, str], List[Dict[str, Any]], List[Dict[str, Any]]]]:
    """[((set, door or window, letters), outlines, items)]: one entry for each kind of mark"""
    out: List[Tuple[Tuple[str, str, str], List[Dict[str, Any]], List[Dict[str, Any]]]] = []
    for it in sorted(items_of(items), key=lambda it: (-len(it.get(SHAPES) or []), str(it.get("sheet")), str(it.get("subject")))):
        key, shapes = (str(it.get("track") or "filed"), noun(it), kind_of(it.get("subject"))), list(it.get(SHAPES) or [])
        got = next((g for g in out if g[0] == key and _alike(shapes, g[1])), None)
        if got is None:
            out.append((key, shapes, got_ := []))
            got = (key, shapes, got_)
        got[2].append(it)
    return sorted(out, key=lambda g: g[0])


def _time(a: Optional[Dict[str, Any]]) -> str:
    return str((a or {}).get("answered_at") or "").replace(" ", "T")[:19]


def _answer(key: Tuple[str, str, str], shapes: Sequence[Dict[str, Any]], answers: Optional[Dict[str, Dict[str, Any]]]) -> Dict[str, Any]:
    """the newest answer given for this kind of mark, whichever of its marks and sheets were shown then; {} where there is none"""
    mine = [dict(a, _id=i) for i, a in (answers or {}).items() if (q := a.get("asked")) and tuple(q.get("kind") or ()) == key
            and _alike(shapes, q.get(SHAPES) or [])]
    return max(mine, key=lambda a: (_time(a), str(a["_id"])), default={})


def _id(project_id: Any, key: Tuple[str, str, str], shapes: Sequence[Dict[str, Any]], prefix: str, taken: Any) -> str:
    """an id of its own: the outline is part of it, and one that another outline's answer has is not used again"""
    drawn = sorted(f"{[round(c, -1) for c in s['corners']]} {round(s['long'])} {round(s['short'])} {round(s['fill'], 1)}" for s in shapes)
    made = "|".join([str(project_id), *key, *drawn])
    while True:
        gid = prefix + "k-" + hashlib.sha1(made.encode()).hexdigest()[:20]
        if gid not in taken:
            return gid
        made += "|"


def _places(got: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """every place of the kind; one with a door drawn at it comes first, and the picture shows the first"""
    return sorted(({"sheet": str(it.get("sheet") or ""), "mark": str(it.get("subject")), "box": [round(float(b), 1) for b in p["box"]],
                    **({"door": True} if p.get("door") else {})}
                   for it in got for p in it[HELD].get("places") or []), key=lambda p: (not p.get("door"), p["sheet"], p["mark"], p["box"]))


def _shown(places: Sequence[Dict[str, Any]]) -> str:
    return hashlib.sha1("|".join(sorted(f"{p['sheet']}:{p['mark']}:{round(p['box'][0])},{round(p['box'][1])}" for p in places)).encode()).hexdigest()[:20]


def _and(names: Sequence[str], most: int = 4) -> str:
    names = list(names)
    if len(names) > most:
        names = names[:most - 1] + [f"{len(names) - most + 1} more like them"]
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def _place_no(got: Sequence[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """the newest "not a tag" said of a place of one of these marks"""
    return max((it[PLACE_NO] for it in got if it.get(PLACE_NO)), key=_time, default=None)


def _settled(it: Dict[str, Any], got: Sequence[Dict[str, Any]], a: Dict[str, Any]) -> Tuple[Optional[str], Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
    """(yes, no or None: what holds for this mark; the answer that says so; the one it overrules) from the answer for the kind and
    what was said of single places"""
    own = it.get(PLACE_NO)
    if a.get("answer") not in (YES, NO):
        said = own or _place_no(got)
        return (NO, said, None) if said else (None, None, None)
    if a["answer"] == NO:
        return NO, a, None
    asked = str(it.get("subject")) in a["asked"].get("marks", ())
    if own and (not asked or _time(own) > _time(a)):
        return NO, own, a if asked else None
    return (YES, a, own) if asked or it.get(ASK) else (None, None, None)       # (another trade's thing by all that is known: only a yes for itself)


def every(project_id: Any, items: Sequence[Dict[str, Any]], answers: Optional[Dict[str, Dict[str, Any]]] = None,
          sets: Optional[Dict[str, str]] = None, *, prefix: str, stamp: Callable[[Any, str], str]) -> List[Dict[str, Any]]:
    """One question for each kind of mark, answered or not, in the shape of the shared picture question. Those with a door drawn at
    every place come first."""
    from lib.plan_search import _track_label
    out: List[Dict[str, Any]] = []
    groups = _groups(items)
    many = len({k[0] for k, _s, _g in groups} | set(sets or {})) > 1
    taken = set(answers or {})
    for key, shapes, all_ in groups:
        track, tag, _kind = key
        prev = _answer(key, shapes, answers)
        # what "not a tag" on a floor's picture settled is not asked again
        got = [it for it in all_ if it.get(ASK) and (_settled(it, all_, prev)[1] or prev) is prev]
        places = _places(got)
        if not places:
            continue
        gid = prev.get("_id") or _id(project_id, key, shapes, prefix, taken)
        taken.add(gid)
        marks, shown = sorted({str(it["subject"]) for it in got}), _shown(places)
        current = prev.get("answer") in (YES, NO) or prev.get("shown") == shown        # (a yes and a no are of the kind, wherever it stands)
        sheets, n = sorted({p["sheet"] for p in places}), len(places)
        one, one_place = len(marks) == 1, n == 1
        their = f"{'It is' if one else 'They are'} drawn like this set's {tag} tags, and {listed_words(got[0], one)}"
        whys = {str(it.get("unlisted_why") or "") for it in got}
        why = whys.pop() if len(whys) == 1 else ""
        drawn = all(it.get(DRAWN) for it in got)
        if drawn and not why:
            why = f"a {tag} is drawn at {'it' if one_place else 'each of them'}"
        out.append({
            "kind": "spot", "group_id": gid, "spot_id": gid, "tag": ", ".join(marks), "track": track, "sheet": places[0]["sheet"],
            "floor": ", ".join(sheets), "callout": "", "hidden": False,
            "question": (f"Is {marks[0]} a {tag} tag" if one else f"Are {_and(marks)} {tag} tags")
            + (f" ({(sets or {}).get(track) or _track_label(track, [])})" if many else "") + "?",
            "where": (f"One place, on sheet {sheets[0]}." if one_place else
                      f"{n} places, on sheet{'s' if len(sheets) > 1 else ''} {', '.join(sheets)}. The picture shows one of them, {places[0]['mark']}."),
            "help": f"{their}" + (f"; {why}" if why and (one or drawn) else "") + f". One answer settles {'it' if one_place else f'all {n}'}.",
            "buttons": {"yes": f"Yes, {'a ' if one else ''}{tag} tag{'' if one else 's'}", "no": "No, something else", "not_sure": "Not sure"},
            "verdicts": dict(VERDICTS), "places": places, "count": n, "shown": shown, "unproven": not drawn,
            "asked": {"kind": list(key), "marks": marks, "sheets": sorted({(p["mark"], p["sheet"]) for p in places}), SHAPES: shapes},
            "answer": prev.get("answer") if current else None, "seen": stamp(answers, gid),
            "answered_by": str(prev.get("answered_by_name") or "") if current and prev.get("answer") else "", "building_blocked_by": [],
            "finishes": f"Yes counts {'it' if one_place else 'them'} as {'a ' if one_place else ''}{tag}{'' if one_place else 's'}. "
                        f"No leaves {'it' if one_place else 'them'} out{'' if one_place else ' on every floor'}."})
    return sorted(out, key=lambda q: q["unproven"])


def _who(a: Dict[str, Any]) -> str:
    from lib.plan_spot_questions import when
    return str(a.get("answered_by_name") or "A team member") + (f" on {when(a['answered_at'])}" if a.get("answered_at") else "")


def _said(a: Dict[str, Any], it: Dict[str, Any], yes: bool) -> Tuple[str, bool]:
    """(what the person said, in words that hold for what they were asked; was this mark on this sheet among it)"""
    what = f"{'' if yes else 'not '}a {noun(it)} tag"
    mark, sheet = str(it.get("subject")), str(it.get("sheet"))
    asked = a.get("asked") or {"marks": [a.get("mark")], "sheets": [(a.get("mark"), a.get("sheet"))]}
    if mark in asked["marks"]:
        on = sorted({str(s) for m, s in asked["sheets"] if m == mark})
        if sheet in on:
            return f"{_who(a)} said it is {what}", True
        return f"{_who(a)} said {mark} on sheet{'s' if len(on) > 1 else ''} {', '.join(on)} is {what}", False
    marks = list(asked["marks"])
    return f"{_who(a)} said {_and(marks)} " + (f"is {what}" if len(marks) == 1 else f"are {'' if yes else 'not '}{noun(it)} tags"), False


def _same_kind(a: Dict[str, Any], it: Dict[str, Any]) -> str:
    """what a line adds where the person was asked about other marks of the kind"""
    asked = (a.get("asked") or {}).get("marks") or [a.get("mark")]
    return "" if str(it.get("subject")) in asked else f", and {it.get('subject')} is the same kind of mark"


def _refused(it: Dict[str, Any], a: Dict[str, Any], over: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    said = _said(a, it, False)[0] + _same_kind(a, it)
    if over:
        said += f"; before that {_said(over, it, True)[0]}"
    it = {k: v for k, v in it.items() if k not in (ASK, HELD, ANOTHER, PLACE_NO, "proven")}
    return dict(it, **{SAID_NO: said}, detail=f"{it.get('subject')} on {it.get('sheet')} ({it.get('track') or 'filed'} set) is not counted as a {noun(it)}: {said}")


def _yes(it: Dict[str, Any], a: Dict[str, Any], over: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    n = int(it[HELD]["count"])
    said, same = _said(a, it, True)
    if not same:
        alike = _same_kind(a, it)
        said = f"{'' if alike else 'also '}on sheet {it.get('sheet')}, counted because {said}{alike}"
    if over:
        said += f"; before that {_said(over, it, False)[0]}"
    return dict({k: v for k, v in it.items() if k not in (ASK, HELD, ANOTHER, PLACE_NO, "unlisted_why")}, proven=dict(
        it[HELD], named_by=[str(a.get("answered_by_name") or "a person")], named=n, basis="a person said these are tags", said=said),
        detail=f"{it.get('subject')} on {it.get('sheet')} ({it.get('track') or 'filed'} set) is counted as a {noun(it)}, {said}, and {listed_words(it)}")


def apply(project_id: Any, records: Sequence[Dict[str, Any]], answers: Dict[str, Dict[str, Any]], *, prefix: str) -> List[Dict[str, Any]]:
    """The records with every answered kind settled: a yes gives the marks their count, a no leaves them out, wherever they stand.
    Neither: they are as they were."""
    out = list(records)
    at = {id(r): i for i, r in enumerate(out)}
    for key, shapes, got in _groups(out):
        a = _answer(key, shapes, answers)
        for it in got:
            holds, by, over = _settled(it, got, a)
            if holds and by and (it.get(ASK) or holds == YES):
                out[at[id(it)]] = _yes(it, by, over) if holds == YES else _refused(it, by, over)
    return out


def no_at_a_place(records: Sequence[Dict[str, Any]], checks: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The records, each mark with the newest "not a tag" a person said of a place that prints EXACTLY it, in its outline, on a
    floor's own picture (PLACE_NO); `every` and `apply` hold it against the answer for the kind. A circle round column C1 says nothing
    of the door tag C01."""
    said = []
    for d in checks:
        for p in d.get("places") or []:
            word = re.sub(r"\s+", "", str(p.get("words") or "")).upper()
            if p.get("answer") == NO and _mark(word):
                said.append((d, p, word))
    if not said:
        return list(records)

    def of(it, d, p):
        if str(d.get("track") or "filed") != str(it.get("track") or "filed"):
            return False
        if str(d.get("sheet_number")) == str(it.get("sheet")) and any(
                q["box"][0] - 1 <= float(p["x"]) <= q["box"][2] + 1 and q["box"][1] - 1 <= float(p["y"]) <= q["box"][3] + 1 for q in it[HELD].get("places") or []):
            return True
        families = p.get("families") or []
        drawn = [s for f in families for s in (d.get("shapes") or {}).get(f) or []]
        return bool(families) and {noun({"family": f}) for f in families} == {noun(it)} and bool(drawn) and any(
            _alike([s], it.get(SHAPES) or []) for s in drawn)
    out = list(records)
    asked = {id(r) for r in items_of(records)}
    for i, r in enumerate(out):
        mine = [(d, p, w) for d, p, w in said if w == str(r.get("subject")).upper() and of(r, d, p)] if id(r) in asked else []
        if mine:
            d, p, w = max(mine, key=lambda e: _time(e[1]))
            out[i] = dict(r, **{PLACE_NO: {**{k: p.get(k) for k in ("answered_by_name", "answered_at")}, "mark": w, "sheet": str(d.get("sheet_number") or "")}})
    return out
