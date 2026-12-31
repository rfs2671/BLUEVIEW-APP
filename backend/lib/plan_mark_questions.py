"""IS C01 A DOOR TAG? - a mark in the shape of the set's door tags that no door schedule lists.

The shape alone proves nothing: EF-1 (a fan), P1 (a partition) and R101 (a room) stand in the same outlines (review,
2026-12-30). Such a mark is counted by itself only when BOTH are proven:

  1  a door or window is drawn at every one of its tags, and is no other tag's (drawn_at);
  2  nothing else of the set has the mark: no page of any trade prints it outside those tags - a schedule, a legend, a
     column bubble, a room, a sheet's own number, a list or a range that holds it - no schedule read from a picture holds
     it, no room's name stands over it, and no page is a picture nobody could look through (printed_in, elsewhere, room_at).

If either is not proven nothing is counted and a person is asked ONCE for the kind of mark, not for each place, floor or
number (operator, 2026-12-30): C01, C02 and C07 are one kind, what stands before the number. A yes counts all of them, on
every floor. A no settles them on every floor, and so does "not a tag" said of a single one of them on a floor's own picture.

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
#: what follows a mark in a list or a range of them: "EF-1, 2 & 3", "EF-1 THRU EF-4", "EF-1/EF-2"
_MORE = r"\s*(?P<how>,|&|/|\+|\bAND\b|\bOR\b|\bTO\b|\bTHRU\b|\bTHROUGH\b|-|–|—)\s*(?:{0}[-. ]?)?0*(?P<n>\d{{1,3}})(?![\dA-Z\"'/])"


def _mark(m: str) -> Optional[Tuple[str, int, str]]:
    got = _PART.fullmatch(str(m).strip().upper())
    return (got.group(1), int(got.group(3)), got.group(4)) if got else None


def said_in(text: Any, marks: Sequence[str]) -> Dict[str, str]:
    """{mark: the print that names it} of a line, by itself or in a list or a range. C1 names C01: offices write both"""
    text = re.sub(r"\s+", " ", str(text or "").upper())
    want = {m: k for m in marks if (k := _mark(m))}
    out: Dict[str, str] = {}
    for head in sorted({k[0] for k in want.values()}):
        if head not in text:
            continue
        more = re.compile(_MORE.format(re.escape(head)))
        for at in re.finditer(rf"(?<![A-Z0-9]){re.escape(head)}[-. ]?0*(\d{{1,3}})([A-Z]?)(?![A-Z0-9])", text):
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


def elsewhere(marks: Sequence[str], mine: Dict[Tuple[str, str], List[Sequence[float]]], pages: Sequence[Dict[str, Any]],
              words_of: Callable[[Dict[str, Any]], Any], schedules: Sequence[Dict[str, Any]] = ()) -> Dict[str, str]:
    """{mark: where else the set has it, in words}. `mine`: {page_key: the outlines of the counted tags there}; `words_of` raises for a
    page that cannot be read."""
    out: Dict[str, str] = {}
    for s in schedules:
        for t in _texts(s.get("rows")):
            for m, as_ in said_in(t, marks).items():
                out.setdefault(m, f"the {s.get('name') or 'schedule'} on sheet {s.get('sheet_number')} has {as_} too")
    for p in pages:
        left = [m for m in marks if m not in out]
        if not left:
            break
        sheet = str(p.get("sheet_number") or "")
        for m in said_in(sheet, left):
            out[m] = f"there is a sheet {sheet}"
        try:
            words = words_of(p)
        except Exception:                               # noqa: BLE001 - what a page that cannot be opened prints is not known
            words = None
        if not words:
            unread = f"sheet {sheet} could not be searched for it" if sheet else "a page could not be searched for it"
            out.update({m: unread for m in left if m not in out})
            break
        here = page_key(p) in mine
        for m, as_ in printed_in(words, left, mine.get(page_key(p)) or ()).items():
            out.setdefault(m, f"{f'sheet {sheet}' if sheet else 'a page without a number'} prints {as_} {'outside such a tag ' if here else ''}too")
    return out


# ── the question ───────────────────────────────────────────────────────────
def kind_of(mark: Any) -> str:
    """what stands before the number: C01 and C02 are one kind"""
    return re.match(r"[A-Z]*", str(mark).upper()).group(0)


def items_of(records: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """the marks that wait for a person"""
    return [r for r in records if r.get("kind") == UNLISTED and r.get(ASK) and r.get(HELD)]


def listed_words(it: Dict[str, Any], one: bool = True) -> str:
    """what the door schedules say of the mark, and no more than is known"""
    if it.get("written_in"):
        return f"the {it['written_in']} lists {'it' if one else 'them'} only together with others"
    if it.get("unread_schedule"):
        return f"the app could not read the marks of the {it['unread_schedule']}"
    return f"no {noun(it)} schedule lists {'it' if one else 'them'}"


def noun(it: Dict[str, Any]) -> str:
    return "window" if "WINDOW" in str(it.get("family") or "").upper() and "DOOR" not in str(it.get("family") or "").upper() else "door"


def _groups(items: Sequence[Dict[str, Any]]) -> Dict[Tuple[str, str, str], List[Dict[str, Any]]]:
    out: Dict[Tuple[str, str, str], List[Dict[str, Any]]] = {}
    for it in items_of(items):
        out.setdefault((str(it.get("track") or "filed"), noun(it), kind_of(it.get("subject"))), []).append(it)
    return out


def _key(project_id: Any, key: Tuple[str, str, str], prefix: str) -> str:
    return prefix + "k-" + hashlib.sha1("|".join([str(project_id), *key]).encode()).hexdigest()[:20]


def _places(got: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return sorted(({"sheet": str(it.get("sheet") or ""), "mark": str(it.get("subject")), "box": [round(float(b), 1) for b in p["box"]]}
                   for it in got for p in it[HELD].get("places") or []), key=lambda p: (p["sheet"], p["mark"], p["box"]))


def _shown(places: Sequence[Dict[str, Any]]) -> str:
    return hashlib.sha1("|".join(f"{p['sheet']}:{p['mark']}:{round(p['box'][0])},{round(p['box'][1])}" for p in places).encode()).hexdigest()[:20]


def _and(names: Sequence[str], most: int = 4) -> str:
    names = list(names)
    if len(names) > most:
        names = names[:most - 1] + [f"{len(names) - most + 1} more like them"]
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def every(project_id: Any, items: Sequence[Dict[str, Any]], answers: Optional[Dict[str, Dict[str, Any]]] = None,
          sets: Optional[Dict[str, str]] = None, *, prefix: str, stamp: Callable[[Any, str], str]) -> List[Dict[str, Any]]:
    """One question for each kind of mark, answered or not, in the shape of the shared picture question"""
    from lib.plan_search import _track_label
    out = []
    groups = _groups(items)
    many = len({k[0] for k in groups} | set(sets or {})) > 1
    for key, got in sorted(groups.items()):
        track, tag, _kind = key
        places = _places(got)
        if not places:
            continue
        gid, marks = _key(project_id, key, prefix), sorted({str(it["subject"]) for it in got})
        prev, shown = (answers or {}).get(gid) or {}, _shown(places)
        current = prev.get("answer") == NO or prev.get("shown") == shown        # (a no is of the kind, wherever it stands)
        sheets, n = sorted({p["sheet"] for p in places}), len(places)
        one, one_place = len(marks) == 1, n == 1
        their = f"{'It is' if one else 'They are'} drawn like this set's {tag} tags, and {listed_words(got[0], one)}"
        whys = {str(it.get("unlisted_why") or "") for it in got}
        why = whys.pop() if len(whys) == 1 else ""
        out.append({
            "kind": "spot", "group_id": gid, "spot_id": gid, "tag": ", ".join(marks), "track": track, "sheet": places[0]["sheet"],
            "floor": ", ".join(sheets), "callout": "", "hidden": False,
            "question": (f"Is {marks[0]} a {tag} tag" if one else f"Are {_and(marks)} {tag} tags")
            + (f" ({(sets or {}).get(track) or _track_label(track, [])})" if many else "") + "?",
            "where": (f"One place, on sheet {sheets[0]}." if one_place else
                      f"{n} places, on sheet{'s' if len(sheets) > 1 else ''} {', '.join(sheets)}. The picture shows one of them, {places[0]['mark']}."),
            "help": f"{their}" + (f"; {why}" if why and one else "") + f". One answer settles {'it' if one_place else f'all {n}'}.",
            "buttons": {"yes": f"Yes, {'a ' if one else ''}{tag} tag{'' if one else 's'}", "no": "No, something else", "not_sure": "Not sure"},
            "verdicts": dict(VERDICTS), "places": places, "count": n, "shown": shown,
            "answer": prev.get("answer") if current else None, "seen": stamp(answers, gid),
            "answered_by": str(prev.get("answered_by_name") or "") if current and prev.get("answer") else "", "building_blocked_by": [],
            "finishes": f"Yes counts {'it' if one_place else 'them'} as {'a ' if one_place else ''}{tag}{'' if one_place else 's'}. "
                        f"No leaves {'it' if one_place else 'them'} out{'' if one_place else ' on every floor'}."})
    return out


def _who(a: Dict[str, Any]) -> str:
    from lib.plan_spot_questions import when
    return str(a.get("answered_by_name") or "A team member") + (f" on {when(a['answered_at'])}" if a.get("answered_at") else "")


def _refused(it: Dict[str, Any], a: Dict[str, Any]) -> Dict[str, Any]:
    it = {k: v for k, v in it.items() if k not in (ASK, HELD, "proven")}
    return dict(it, **{SAID_NO: f"{_who(a)} said it is not a {noun(it)} tag"},
                detail=f"{it.get('subject')} on {it.get('sheet')} ({it.get('track') or 'filed'} set) is not a {noun(it)} tag: {_who(a)} said so")


def apply(project_id: Any, records: Sequence[Dict[str, Any]], answers: Dict[str, Dict[str, Any]], *, prefix: str) -> List[Dict[str, Any]]:
    """The records with every answered kind settled: a yes gives the marks their count, for the places it was given on; a no leaves
    them out wherever they stand. Neither: they are as they were."""
    out = list(records)
    at = {id(r): i for i, r in enumerate(out)}
    for key, got in _groups(out).items():
        a = answers.get(_key(project_id, key, prefix)) or {}
        if a.get("answer") == NO:
            for it in got:
                out[at[id(it)]] = _refused(it, a)
        elif a.get("answer") == YES and a.get("shown") == _shown(_places(got)):
            for it in got:
                n = int(it[HELD]["count"])
                out[at[id(it)]] = dict({k: v for k, v in it.items() if k not in (ASK, HELD, "unlisted_why")}, proven=dict(
                    it[HELD], named_by=[str(a.get("answered_by_name") or "a person")], named=n, basis="a person said these are tags", said=True),
                    detail=f"{it.get('subject')} on {it.get('sheet')} ({it.get('track') or 'filed'} set) is a {noun(it)} tag, as {_who(a)} said, and {listed_words(it)}")
    return out


def no_at_a_place(records: Sequence[Dict[str, Any]], checks: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """A NO FOR ONE PLACE SETTLES THE KIND: "not a tag", said on a floor's own picture of a place that prints one of the marks (before
    the kind had a question of its own), holds for the kind on every floor. The latest is the one that is said."""
    said: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for d in checks:
        for p in d.get("places") or []:
            word = re.sub(r"\s+", "", str(p.get("words") or "")).upper()
            if p.get("answer") != NO or not _mark(word):
                continue
            k = (str(d.get("track") or "filed"), kind_of(word))
            if str(p.get("answered_at") or "") >= str((said.get(k) or {}).get("answered_at") or ""):
                said[k] = p
    if not said:
        return list(records)
    asked = {id(r) for r in items_of(records)}
    return [_refused(r, a) if id(r) in asked and (a := said.get((str(r.get("track") or "filed"), kind_of(r.get("subject"))))) else r for r in records]
