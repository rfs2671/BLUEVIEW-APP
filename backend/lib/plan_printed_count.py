"""EVERY TAG THE DRAWING PRINTS IS COUNTED, FROM WHAT IS ALREADY STORED.

The equipment pass reads a plan's tags from its picture and, since lib.plan_text_marks, from the file's own text. A reading made
before that, or one whose schedule was stored with a row missing, counts too few, and stays so until the drawings are read
again. The print of every sheet is stored when a drawing is uploaded, each piece with its place, so what a reading left out is
put in when its counts are read: nothing is written, and no file is opened.

  whole_schedules()  a row the sheet prints under a schedule's other rows, in their columns, is a row of that schedule
  complete()         a tag printed on a plan that no counted place stands on is a counted place

WHOSE SHEETS. A kind of thing is counted on the plans of the trade that counts it, in the drawing set as it stands today: the
architect's plan prints the same tags for the same things, and a sheet that was replaced is no sheet of the set. A second plan of
one floor in that trade goes by the rule for floors (lib.plan_floor_once). When none of these shows a floor and another sheet of
the set prints a tag for it, nothing is counted from it, and the count says "at least" with that reason (`short`).

WHAT IS PUT IN. A whole tag that stands alone, in the letters of the tags that were counted on that sheet, outside a list and
outside the title block, where the picture did not read another tag. The picture must have read most of the sheet's printed tags
itself: that says its text is what a person sees there. What fails one of these is not counted and not lost: `left` names it with
the reason, and a person who is asked about the sheet can show it. The number of a mark with a printed tag nobody can tell for one
more or not says so (`short`); a tag that is known to be none (a legend's, one that is removed) says nothing.

A MARK NO SCHEDULE LISTS is counted on its own row (`unlisted`) when its letters are those of marks one schedule lists ("AC-20"
beside AC-7 and AC-9), or when the schedule has it only joined to another ("AC-7/AC-8" in one cell). Any other tag stays what it
was: named in the set's health, not counted.

WHAT IS PROVEN is decided by lib.plan_text_marks.census() and prove(), on the stored print; a reading whose own proof looked at
the file and refused a mark is never overruled.

Pure: rows in, rows out.
"""
from __future__ import annotations

import math
import re
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from lib import plan_text_marks as TM

Box = Tuple[float, float, float, float]

_ID = re.compile(r"^([A-Z]{1,6})-?(\d{1,3})[A-Z]?$")
#: a counted place is the printed tag this near its middle (in the tag's text heights)
SAME = 3.0
#: the share of a sheet's printed tags the picture has to have read itself
SEEN = 0.5
#: rows put in here are numbered from this on: a pass numbers its own from 0
FIRST = 10_000_000


def letters(mark: Any) -> str:
    """what a mark's sizes share: "AC" of "AC-7"; the whole mark where it ends in no number"""
    m = re.match(r"^([A-Z]{1,6})-?\d", str(mark).strip().upper())
    return m.group(1) if m else str(mark).strip().upper()


def may_name_one(text: Any, tags: Iterable[Any]) -> bool:
    """`text` names a mark of the letters of `tags` that is none of them: "how many HP-7" beside HP-1 and HP-2, or one that stands in a cell with another"""
    listed = {str(t).strip().upper() for t in tags}
    kinds = {letters(p) for t in listed for p in _parts(t) if len(letters(p)) >= 2}
    said = {(a, n) for a, n in re.findall(r"(?<![A-Z0-9])([A-Z]{2,6})[\s-]?(\d{1,3}[A-Z]?)(?![A-Z0-9])", str(text or "").upper())}
    return any(a in kinds and f"{a}-{n}" not in listed for a, n in said)


def _parts(cell: Any) -> List[str]:
    """the marks one schedule cell names: AC-7, or both of AC-7/AC-8"""
    ps = [p.strip() for p in str(cell).upper().split("/")]
    return ps if all(map(_ID.match, ps)) else []


# ── a sheet as it is stored ────────────────────────────────────────────────

#: a letter's width, and the height of a line with its gap, in letter heights
WIDE, LINE = 0.6, 1.2


def _lines_of(text: str, b: Box, usual: float = 0.0) -> List[Tuple[str, Box]]:
    """A piece of print is stored whole, a note of five lines too, with one box round it: its lines, by how many letters of their
    size fit the box. One line is most often one line. `usual`: how high the sheet's tags are, for a tag with print under it."""
    w, tall, words = b[2] - b[0], b[3] - b[1], text.split(" ")
    if usual and len(words) > 1 and TM._MARK.match(words[0].upper()) and tall >= (LINE + 0.8) * usual:
        return [(words[0], (b[0], b[1], b[2], b[1] + usual)), *_lines_of(" ".join(words[1:]), (b[0], b[1] + LINE * usual, b[2], b[3]))]
    if len(words) < 2 or tall <= 1.6 * w / (WIDE * len(text)):
        return [(text, b)]
    for k in range(2, len(words) + 1):
        h = tall / (LINE * k - (LINE - 1))
        room, got = 1.15 * w / (WIDE * h), [words[0]]
        for i, x in enumerate(words[1:]):
            if len(got[-1]) + 1 + len(x) <= room and not (i == 0 and TM._MARK.match(words[0].upper())):
                got[-1] += " " + x
            else:
                got.append(x)
        if len(got) <= k:
            h = tall / (LINE * len(got) - (LINE - 1))
            return [(ln, (b[0], b[1] + LINE * h * i, b[2], b[1] + LINE * h * i + h)) for i, ln in enumerate(got)]
    return [(text, b)]

class Stored:
    """the print of one sheet, as lib.plan_page gives a file's: each piece with its box"""
    no_ink = True

    def __init__(self, rows: Iterable[Dict[str, Any]], sheet_number: Any = ""):
        from lib.plan_tag_words import floor_title
        rows = list(rows)
        got: List[Tuple[str, Box]] = []
        for r in rows:
            b, t = r.get("bbox"), re.sub(r"\s+", " ", str(r.get("quote") or "")).strip()
            if t and isinstance(b, (list, tuple)) and len(b) == 4 and r.get("read_by") != "vision":
                got.append((t, tuple(float(v) for v in b)))
        hs = sorted(min(b[2] - b[0], b[3] - b[1]) for t, b in got if TM._MARK.match(t.upper()))
        usual = hs[len(hs) // 2] if hs else 0.0
        self.directed_word_boxes: List[tuple] = []
        self.kept: Dict[Any, Any] = {}                      # (what its print says, made once: lib.plan_text_marks._once)
        #: the sheet's notes, stored without their place
        self.notes = [str(r.get("quote") or "") for r in rows if r.get("record_type") == "note"]
        for t, b in got:
            across = b[2] - b[0] >= b[3] - b[1] or len(t) < 2
            first, _, rest = t.partition(" ")
            if across and first.isdigit() and floor_title(rest):            # the drawing's number in its circle, then its title
                w = (b[2] - b[0]) * (len(first) + 0.5) / len(t)
                self._put(first, (b[0], b[1], b[0] + w, (b[1] + b[3]) / 2))          # (in letters of its own: no word of the title)
                self._put(rest, (b[0] + w, b[1], b[2], b[3]))
            else:
                for line, o in _lines_of(t, b, usual) if across else [(t, b)]:
                    self._put(line, o, across)
        far = max((w[3] for w in self.directed_word_boxes), default=0.0)
        num = str(sheet_number or "").strip().upper()
        edge = [w[1] for w in self.directed_word_boxes if num and str(w[0]).upper() == num and w[1] >= 0.7 * far]
        #: the title block begins here: its largest print, the sheet's number, stands in it
        self.edge = min(edge) - 0.02 * far if edge else math.inf

    def _put(self, t: str, b: Box, across: bool = True) -> None:
        self.directed_word_boxes.append((t, *b, "ltr" if across else "btt"))


# ── a schedule's row that was lost ─────────────────────────────────────────

def _mid(b: Sequence[float]) -> Tuple[float, float]:
    return (float(b[0]) + float(b[2])) / 2, (float(b[1]) + float(b[3])) / 2


def lost_rows(payload: Dict[str, Any], texts: Sequence[Dict[str, Any]]) -> List[List[str]]:
    """The rows the sheet prints straight under a stored schedule's own, and the schedule does not hold: the first cell is a mark of
    the same letters in the marks' own column, one row's height below the last, and each other cell is what stands in that
    column at that height. A quantity is a number that stands wholly in the table's quantity column, in a row as high as its
    others: what only reaches into the column, or stands in another table's row below, is not it, and the row then has none."""
    from lib.plan_search import _quantity_columns
    rows = [[str(c or "").strip() for c in r] for r in payload.get("rows") or []]
    ids = [(i, r[0].upper()) for i, r in enumerate(rows) if r and _ID.match(r[0].upper())]
    if len(ids) < 2 or ids[-1][0] != len(rows) - 1:
        return []
    held, kinds = {t for _i, t in ids}, {letters(t) for _i, t in ids}
    print_ = [(re.sub(r"\s+", " ", str(t.get("quote") or "")).strip(), tuple(float(v) for v in t["bbox"])) for t in texts
              if isinstance(t.get("bbox"), (list, tuple)) and len(t["bbox"]) == 4 and t.get("read_by") != "vision"]
    # where the rows it holds stand: one place each, one under the other in one column
    at: Dict[str, Box] = {}
    box = payload.get("bbox") if isinstance(payload.get("bbox"), (list, tuple)) and len(payload.get("bbox")) == 4 else None
    for t, b in print_:
        if t.upper() in held and (box is None or box[0] - 3 <= _mid(b)[0] <= box[2] + 3 and box[1] - 3 <= _mid(b)[1] <= box[3] + 3):
            if t.upper() in at:
                return []
            at[t.upper()] = b
    if len(at) != len(held):
        return []
    order = [at[t] for _i, t in ids]
    ys = [_mid(b)[1] for b in order]
    gaps = [b - a for a, b in zip(ys, ys[1:])]
    h = min(b[3] - b[1] for b in order)
    x0, x1 = min(b[0] for b in order), max(b[2] for b in order)
    if min(gaps) <= h or max(gaps) > 1.6 * min(gaps) or max(b[0] for b in order) - x0 > 3 * h:
        return []
    pitch = sorted(gaps)[len(gaps) // 2]
    # each column's print, from the rows it holds
    cols: Dict[int, List[Box]] = {}
    for i, t in ids:
        for j, cell in enumerate(rows[i]):
            here = [b for s, b in print_ if j and cell and s == cell and abs(_mid(b)[1] - _mid(at[t])[1]) < 0.4 * pitch]
            if len(here) == 1:
                cols.setdefault(j, []).append(here[0])
    many = set(_quantity_columns(payload))
    out: List[List[str]] = []
    y, same_table = ys[-1], True
    while True:
        nxt = [(t.upper(), b) for t, b in print_ if _ID.match(t.upper()) and letters(t) in kinds and x0 - h <= _mid(b)[0] <= x1 + h
               and 0.6 * pitch <= _mid(b)[1] - y <= 1.4 * pitch and max(b[3] - b[1], h) <= 1.2 * min(b[3] - b[1], h)]
        if len(nxt) != 1 or nxt[0][0] in held:
            return out
        t, b = nxt[0]
        row = [""] * max(len(r) for r in rows)
        row[0] = t
        same_table = same_table and min(gaps) - 0.15 * pitch <= _mid(b)[1] - y <= max(gaps) + 0.15 * pitch
        beside = 0
        for j, bs in cols.items():
            lo, hi = min(q[0] for q in bs), max(q[2] for q in bs)
            here = [(s, q) for s, q in print_ if q is not b and abs(_mid(q)[1] - _mid(b)[1]) < 0.4 * pitch and q[0] < hi and q[2] > lo]
            beside += len(here)
            if len(here) == 1 and (j not in many or same_table and re.fullmatch(r"\d{1,4}", here[0][0]) and _inside(here[0][1], lo, hi, h)):
                row[j] = here[0][0]
        if not beside:                                      # a mark with nothing beside it is no row
            return out
        out.append(row)
        held.add(t)
        y = _mid(b)[1]


def _inside(q: Box, lo: float, hi: float, h: float) -> bool:
    """a number at `q` stands wholly in the column whose other numbers go from `lo` to `hi`: no more than a digit over, on one side
    where it begins or ends with them, or half a one on both"""
    a, z = lo - q[0], q[2] - hi
    return a <= 0.7 * h and z <= 0.7 * h or a <= 0.3 * h and z <= 1.4 * h or z <= 0.3 * h and a <= 1.4 * h


def whole_schedules(schedules: Sequence[Dict[str, Any]], texts: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The schedule records with the rows their sheets print and they do not hold (lost_rows); a list read off a picture as it is."""
    by: Dict[str, List[Dict[str, Any]]] = {}
    for t in texts:
        by.setdefault(str(t.get("page_id")), []).append(t)
    # a mark another table of the sheet lists is that table's row
    listed: Dict[str, List[set]] = {}
    for s in schedules:
        listed.setdefault(str(s.get("page_id")), []).append({str(r[0]).strip().upper() for r in (s.get("payload") or {}).get("rows") or [] if r})
    out = []
    for s in schedules:
        p = s.get("payload") or {}
        more = lost_rows(p, by.get(str(s.get("page_id")), ())) if s.get("tier") == "schedule_cell" else []
        more = [r for r in more if not any(r[0] in marks for marks in listed[str(s.get("page_id"))])]
        out.append(dict(s, payload=dict(p, rows=list(p.get("rows") or []) + more)) if more else s)
    return out


# ── the tags a reading left out ────────────────────────────────────────────

def _p(r: Dict[str, Any]) -> Dict[str, Any]:
    return r.get("payload") if isinstance(r.get("payload"), dict) else {}


def _is_place(r: Dict[str, Any]) -> bool:
    return r.get("record_type") == "glyph" and bool(r.get("label")) and isinstance(r.get("bbox"), (list, tuple)) and _p(r).get("kind") != "opening"


def _in_list(b: Box, tag: str, tags: Iterable[Tuple[str, Box]]) -> bool:
    h = min(b[2] - b[0], b[3] - b[1])
    return any(t != tag and abs(o[0] - b[0]) <= 1.0 and 0 <= max(o[1] - b[3], b[1] - o[3]) <= TM.LISTED * h for t, o in tags)


def _pair(printed: Sequence[Tuple[str, Box]], places: Sequence[Tuple[str, Box]]) -> Tuple[Dict[int, int], Dict[int, str]]:
    """({printed: the place counted for it}, {printed: another tag the picture read there}); each place is one printed tag's"""
    from lib.plan_tag_words import Near
    at, plain = Near([o for _u, o in places]), [TM.plain_tag(u) for u, _o in places]
    around = [at(b, (SAME + 1) * max(1.0, min(b[2] - b[0], b[3] - b[1]))) for _t, b in printed]
    near = sorted((math.dist(_mid(b), _mid(places[j][1])), i, j) for i, (t, b) in enumerate(printed) for j in around[i] for o in [places[j][1]]
                  if TM.plain_tag(t) == plain[j] and (TM._over(b, o) or math.dist(_mid(b), _mid(o)) <= SAME * min(b[2] - b[0], b[3] - b[1])))
    got: Dict[int, int] = {}
    used: Set[int] = set()
    for _d, i, j in near:
        if i not in got and j not in used:
            got[i] = j
            used.add(j)
    other = {i: places[j][0] for i, (t, b) in enumerate(printed) if i not in got for j in around[i] if TM.plain_tag(t) != plain[j] and TM._over(b, places[j][1])}
    return got, other


# ── whose sheets ───────────────────────────────────────────────────────────

def _page_id(p: Dict[str, Any]) -> str:
    return str(p.get("page_id") or p.get("_id"))


def _trades(p: Optional[Dict[str, Any]]) -> Set[str]:
    from lib.plan_sheet_kind import disciplines_of
    return set(disciplines_of(p or {}))


def _floors(p: Dict[str, Any]) -> Set[str]:
    """the floors a sheet's title names, a sheet of what is taken out left aside"""
    from lib.plan_sheet_roles import title_levels
    t = str(p.get("sheet_title") or "")
    try:
        return set() if re.search(r"\bDEMO|\bREMOVALS?\b", t, re.I) else {str(x) for x in title_levels(t) or ()}
    except Exception:
        return set()


def sheets_of(track: Any, own: Dict[str, Dict[str, Any]], places: Sequence[Dict[str, Any]], refused: Iterable[str] = ()
              ) -> Tuple[Dict[str, Dict[str, Any]], List[str], Dict[str, Set[str]]]:
    """(sample, bare, elsewhere) of one drawing set, `own` its sheets as they stand today: {sheet: a row counted on it}, the floor
    plans of the same trade that nothing was found on, and {other sheet: the floors it shows that no sheet of the trade does}."""
    from lib.plan_search import typical_levels
    from lib.plan_tag_words import floor_title
    here = [r for r in places if _is_place(r) and (track is None or _p(r).get("track") == track)]
    sample = {str(r.get("page_id")): r for r in reversed(here)}
    if not sample:
        return {}, [], {}
    refused = set(refused)
    trades = set().union(*(_trades(own.get(i) or r) for i, r in sample.items()))
    of_trade = {i for i, p in own.items() if _trades(p) & trades}
    bare = sorted(i for i in of_trade if i not in sample and i not in refused and floor_title(own[i].get("sheet_title")))
    shown = set().union(*(_floors(own.get(i) or r) | set(typical_levels(r)) for i, r in sample.items()),
                        *(_floors(own[i]) for i in own if i in bare or i in refused and i in of_trade))
    elsewhere = {i: _floors(p) - shown for i, p in own.items() if i not in sample and i not in bare and i not in refused and _floors(p) - shown}
    return sample, bare, elsewhere


def sheets_to_read(sets: Dict[Any, Sequence[Dict[str, Any]]], places: Sequence[Dict[str, Any]]) -> List[str]:
    """the sheets whose stored print complete() looks at"""
    out: Set[str] = set()
    for track, ps in sets.items():
        sample, bare, elsewhere = sheets_of(track, {_page_id(p): p for p in ps}, places)
        out |= {*sample, *bare, *elsewhere}
    return sorted(out)


def complete(rows: Sequence[Dict[str, Any]], censuses: Sequence[Dict[str, Any]], texts: Sequence[Dict[str, Any]],
             pages: Sequence[Dict[str, Any]] = (), places: Optional[Sequence[Dict[str, Any]]] = None,
             sets: Optional[Dict[Any, Sequence[Dict[str, Any]]]] = None
             ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
    """(rows, censuses, left): the reading's rows with a row for each printed tag it has none for, the schedules' censuses with
    these counted, and the printed tags that are not counted: [{page_id, track, mark, box, why, line}].

    `rows`, `censuses`: what lib.plan_search.glyph_books takes, of EVERY schedule: which tag is whose, and which sheet's print is to
    be believed, is decided with all of them. `texts`: the stored print of the sheets (record types text and note). `sets`: each
    drawing set's sheets as they stand today, {track: page index rows}; `pages`: the same where there is one set. `places`: every
    counted place of the project, where `rows` are not all."""
    fams = [c for c in censuses if _of_equipment(c)]
    if not fams or not texts:
        return list(rows), list(censuses), []
    from lib import plan_search as S
    from lib.plan_tag_words import Near
    by_text: Dict[str, List[Dict[str, Any]]] = {}
    for t in texts:
        by_text.setdefault(str(t.get("page_id")), []).append(t)
    every = [r for r in (places if places is not None else rows) if _is_place(r)]
    rows, censuses, left = list(rows), [dict(c) for c in censuses], []
    tracks = sorted({c.get("track") for c in fams}, key=str)
    if sets is None:
        sets = {t: [p for p in pages if not p.get("superseded_by")] for t in tracks}
    elif None in tracks and None not in sets:               # (a reading from before each set had its own rows)
        sets = {**sets, None: next(iter(sets.values()), ())}
    n_new = 0
    for track in tracks:
        mine = [c for c in censuses if _of_equipment(c) and c.get("track") == track]
        of_track = lambda r: track is None or _p(r).get("track") == track  # noqa: B023,E731
        owner: Dict[str, List[Dict[str, Any]]] = {}
        kinds: Dict[str, List[Dict[str, Any]]] = {}
        for c in mine:
            for t in map(str, c["tags"]):
                owner.setdefault(t.upper(), []).append(c)
                for part in _parts(t):
                    if len(letters(part)) >= 2 and not any(c is k for k in kinds.get(letters(part), ())):
                        kinds.setdefault(letters(part), []).append(c)
        digits = {k: max(len(_ID.match(p).group(2)) for c in cs for t in c["tags"] for p in _parts(t) if letters(p) == k) for k, cs in kinds.items()}
        here = [r for r in every if of_track(r)]
        refused = {str(r.get("page_id")) for r in rows if S._is_refusal(r) and of_track(r)}
        own = {_page_id(p): p for p in sets.get(track) or ()}
        sample, bare, elsewhere = sheets_of(track, own, here, refused)
        if own:                                             # (a counted place on a sheet that was replaced since: nothing is added to it)
            sample = {i: r for i, r in sample.items() if i in own}
        if not sample:
            continue
        page = lambda i: sample.get(i) or own.get(i) or {}  # noqa: B023,E731
        on_page: Dict[str, List[Dict[str, Any]]] = {}
        for r in here:
            on_page.setdefault(str(r.get("page_id")), []).append(r)
        sheets: Dict[str, _Sheet] = {}
        for pid in sorted(sample) + bare:
            if pid in refused or pid not in by_text:
                continue
            st = Stored(by_text[pid], page(pid).get("sheet_number"))
            every_tag = TM.printed(st, math.inf)
            tags = [(t, b) for t, b in every_tag if _mid(b)[0] <= st.edge and (t in owner or letters(t) in kinds)]
            at = on_page.get(pid, [])
            got, other = _pair(tags, [(str(r["label"]).upper(), tuple(map(float, r["bbox"]))) for r in at])
            sheets[pid] = _Sheet(st, every_tag, tags, got, other, at)
        seen: Dict[str, List[int]] = {}                     # of each file: the schedules' tags its picture shows, and those it prints
        for pid, s in sheets.items():
            f = seen.setdefault(str(page(pid).get("file_id")), [0, 0])
            f[0] += sum(s.tags[i][0] in owner for i in s.got)
            f[1] += sum(t in owner for t, _b in s.tags)
        fresh: List[Dict[str, Any]] = []
        unread: Dict[str, bool] = {i: False for i in bare}  # {a plan nothing was found on: are its tags held back for that}
        for pid, s in sheets.items():
            tags, got = s.tags, s.got
            like = sorted(min(tags[i][1][2] - tags[i][1][0], tags[i][1][3] - tags[i][1][1]) for i in got)
            listed_here = [i for i, (t, _b) in enumerate(tags) if t in owner]
            # a sheet is judged by itself; one with too few tags of the schedules by its file
            a, b_ = (sum(i in got for i in listed_here), len(listed_here)) if len(listed_here) >= 3 else seen[str(page(pid).get("file_id"))]
            if len(got) == len(tags):
                continue
            if pid in unread:                               # (after the rule for floors: what a floor's own plan shows needs no reason)
                unread[pid] = not b_ or a < SEEN * b_
            aside, near, near_all = TM.aside(s.st, s.st.edge, TM.printed(s.st, s.st.edge)), Near([b for _t, b in tags]), Near([b for _t, b in s.every])
            for i, (t, b) in enumerate(tags):
                if i in got:
                    continue
                cs = owner.get(t) or kinds.get(letters(t)) or []
                h, why, known = min(b[2] - b[0], b[3] - b[1]), "", True
                if len(cs) > 1:                             # a mark two schedules list is the one's that has it on this sheet
                    cs = [c for c in cs if any(_p(r).get("family") == c.get("family") for r in s.at)] or cs
                if t not in owner and len(_ID.match(t).group(2)) > digits[letters(t)]:
                    why = "it may be the name of a sheet"
                elif any(j != i and TM._same_box(b, tags[j][1]) and tags[j][0] == t for j in near(b, h) if j in got or j < i):
                    why = "it is printed twice in one place"
                elif _in_list(b, t, (s.every[j] for j in near_all(b, (TM.LISTED + 1) * h))):
                    why = "it stands in a list"
                elif aside.get(b, ("", False))[1]:
                    why = aside[b][0]
                elif len(cs) != 1:
                    why, known = "two schedules list it", False
                elif i in s.other:
                    why, known = f"the picture reads {s.other[i]} there", False
                elif b in aside:
                    why, known = aside[b][0], False
                elif like and max(h, like[len(like) // 2]) > TM.SAME_SIZE * min(h, like[len(like) // 2]):
                    why, known = "it is lettered at another size than the tags that were read", False
                elif (not b_ or a < SEEN * b_) and pid not in unread:
                    why, known = "the picture shows few of the tags the file prints", False
                if why:
                    left.append({"page_id": pid, "track": track, "mark": t, "box": b, "why": why, "line": t, **({} if known else {"open": True})})
                    continue
                n_new += 1
                fresh.append(_row(sample.get(pid) or next(iter(sample.values())), None if pid in sample else own[pid],
                                  t, b, str(cs[0].get("family")), FIRST + n_new, track,
                                  False if t in owner else next((str(c) for c in cs[0]["tags"] if t in _parts(c)), True)))
        fresh, second = _each_floor_from_one(fresh, [r for r in rows if _is_place(r) and of_track(r)], set(bare))
        left += [dict(x, track=track) for x in second]
        left += [{"page_id": str(r["page_id"]), "track": track, "mark": r["label"], "box": tuple(r["bbox"]), "why": "the picture shows few of the tags the file prints",
                  "line": r["label"], "open": True} for r in fresh if unread.get(str(r["page_id"]))]
        fresh = [r for r in fresh if not unread.get(str(r["page_id"]))]
        prints: Dict[Any, Any] = {}
        # a total the schedule and the plans agree on is moved by print that is proven on one sheet a floor, and by no other
        agreed = _agreed(rows, mine, fresh)
        if agreed:
            from lib import plan_floor_once as FO
            new = [dict(r, payload=dict(_p(r))) for r in fresh]
            trial, _c, _k = _put_in(rows, [dict(c) for c in censuses], [dict(c) for c in mine], new)
            _prove(trial, [r for r in trial if _is_place(r) and of_track(r)], sheets, owner, track, prints)
            by_mark: Dict[str, List[Dict[str, Any]]] = {}
            for r in trial:
                if _is_place(r) and of_track(r) and r["label"] in agreed:
                    by_mark.setdefault(str(r["label"]), []).append(r)
            agreed -= {t for t, rs in by_mark.items() if any(_p(r).get("tag_printed") for r in rs) and not FO.not_once(FO.split(rs)[0])[0]}
        rows, censuses, put = _put_in(rows, censuses, mine, fresh, agreed)
        kept = {id(r) for r in put}
        left += [{"page_id": str(r["page_id"]), "track": track, "mark": r["label"], "box": tuple(r["bbox"]),
                  "why": "the plans already show as many as the schedule says", "line": r["label"]} for r in fresh if id(r) not in kept]
        _prove(rows, [r for r in rows if _is_place(r) and of_track(r)], sheets, owner, track, prints)
        for pid, s in sheets.items():
            left += _in_print(s, pid, track, owner)
        _say_short(rows, mine, track, _open_said(left, track, page), _elsewhere_said(elsewhere, own, by_text, owner))
    return rows, censuses, left


def _of_equipment(c: Dict[str, Any]) -> bool:
    return bool(c.get("kind") == "family" and c.get("scope") is None and c.get("plan_only") is None and c.get("tags"))


class _Sheet:
    """one sheet of the count: its print, every tag it prints, those of the schedules' kinds, which of them the reading has
    (`got`), where the picture reads another tag (`other`), and the counted places on it (`at`)"""

    def __init__(self, st: Stored, every: List[Tuple[str, Box]], tags: List[Tuple[str, Box]], got: Dict[int, int], other: Dict[int, str], at: List[Dict[str, Any]]):
        self.st, self.every, self.tags, self.got, self.other, self.at = st, every, tags, got, other, at


def _tags(n: int, mark: str) -> str:
    return f"{n} more {mark} tag{'s' if n != 1 else ''}"


def _open_said(left: Sequence[Dict[str, Any]], track: Any, page: Callable[[str], Dict[str, Any]]) -> Dict[str, str]:
    """{mark: which printed tags of it nobody can tell for one more or not}"""
    by: Dict[Tuple[str, str, str], int] = {}
    for x in left:
        if x.get("open") and x["track"] == track:
            k = (str(x["mark"]), str(page(x["page_id"]).get("sheet_number") or f"page {page(x['page_id']).get('page_number')}"), x["why"])
            by[k] = by.get(k, 0) + 1
    out: Dict[str, List[str]] = {}
    for (mark, sheet, why), n in sorted(by.items()):
        out.setdefault(mark, []).append(f"sheet {sheet} prints {_tags(n, mark)}, not counted ({re.sub('[;.](?= |$)', ',', why)})")
    return {m: " and ".join(xs[:3]) for m, xs in out.items()}


def _elsewhere_said(elsewhere: Dict[str, Set[str]], own: Dict[str, Dict[str, Any]], by_text: Dict[str, List[Dict[str, Any]]], owner: Iterable[str]) -> Dict[str, str]:
    """{mark: the sheets of other trades that print it for a floor none of the counted sheets shows}"""
    from lib.plan_plumbing_fixtures import level_name
    out: Dict[str, List[str]] = {}
    for pid in sorted(elsewhere, key=lambda i: (str(own[i].get("sheet_number")), i)):
        if pid not in by_text:
            continue
        st = Stored(by_text[pid], own[pid].get("sheet_number"))
        tags = TM.printed(st, st.edge)
        gone, n = TM.aside(st, st.edge, tags), {}
        for t, b in tags:
            if t in owner and len(letters(t)) >= 2 and not gone.get(b, ("", False))[1] and not _in_list(b, t, tags):
                n[t] = n.get(t, 0) + 1
        floors = " and ".join(level_name(f) for f in sorted(elsewhere[pid], key=lambda f: (not f.isdigit(), f.zfill(3))))
        for t, k in sorted(n.items()):
            out.setdefault(t, []).append(f"sheet {own[pid].get('sheet_number') or own[pid].get('page_number')} prints {_tags(k, t)} for the {floors}, "
                                         f"and no sheet that {t} is counted on shows that floor")
    return {m: " and ".join(xs[:3]) for m, xs in out.items()}


def _say_short(rows: List[Dict[str, Any]], mine: Sequence[Dict[str, Any]], track: Any, open_: Dict[str, str], elsewhere: Dict[str, str]) -> None:
    """census["short"] = {mark: {"why", "floor": a floor is missing}}: why a count is "at least", said by the take-off and the assistant
    alike (lib.plan_takeoff_export._mech_minimum). With a floor missing, neither the print nor the schedule proves the number."""
    for c in mine:
        said = {t: {"why": "; ".join(x for x in (elsewhere.get(t.upper()), open_.get(t.upper())) if x), "floor": t.upper() in elsewhere}
                for t in map(str, c["tags"]) if t.upper() in elsewhere or t.upper() in open_}
        if said:
            c["short"] = said
    gone = {str(t) for c in mine for t, x in (c.get("short") or {}).items() if x["floor"]}
    for i, r in enumerate(rows):
        if gone and _is_place(r) and str(r["label"]) in gone and (track is None or _p(r).get("track") == track) and _p(r).get("tag_printed"):
            rows[i] = dict(r, payload={**{k: v for k, v in _p(r).items() if k != "tag_printed"}, "text_checked": True})


def _each_floor_from_one(fresh: List[Dict[str, Any]], counted: Sequence[Dict[str, Any]], bare: Set[str]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """(the rows to put in, the tags left out): a floor whose plan has a mark counted on it gets none of that mark from a second plan
    the reading found nothing on. Where the rule for floors says that the two show the same ones, that is all; else the count says
    that the second sheet prints more."""
    from lib import plan_floor_once as FO
    if not any(str(r["page_id"]) in bare for r in fresh):
        return fresh, []
    keep, left = [r for r in fresh if str(r["page_id"]) not in bare], []
    by: Dict[str, Dict[str, List[Dict[str, Any]]]] = {}
    for r in fresh:
        if str(r["page_id"]) in bare:
            by.setdefault(str(r["label"]), {}).setdefault(str(r["page_id"]), []).append(r)
    for mark, on in by.items():
        have = [r for r in [*counted, *keep] if str(r.get("label")) == mark]
        for _pid, rs in sorted(on.items(), key=lambda x: (-len(x[1]), str(x[1][0].get("sheet_number")), x[0])):
            floors = FO._row_levels(rs[0]) or frozenset()
            there = [r for r in have if (FO._row_levels(r) or frozenset()) & floors]
            if not there:
                have += rs
                keep += rs
                continue
            again = len(FO.split([*there, *rs])[1]) == len(rs)
            on_sheet = FO.sheet_name(there[0])
            left += [{"page_id": str(r["page_id"]), "mark": mark, "box": tuple(r["bbox"]), "line": mark, **({} if again else {"open": True}),
                      "why": f"sheet {on_sheet} shows the same one" if again else f"that floor is counted from sheet {on_sheet}"} for r in rs]
    return keep, left


def _agreed(rows, mine, fresh) -> Set[str]:
    """the marks of `fresh` whose number on the plans is the schedule's already"""
    from lib import plan_search as S
    out: Set[str] = set()
    for c in mine:
        for t in {str(r["label"]) for r in fresh if _p(r).get("family") == c.get("family")}:
            q = str((c.get("qty") or {}).get(t) or "")
            if q.isdigit() and int(q) == sum(S._weight(r) for r in rows if _is_place(r) and r.get("label") == t and S.glyph_in_census(r, c)):
                out.add(t)
    return out


def _put_in(rows, censuses, mine, fresh, but=()):
    """`rows` and `censuses` with `fresh` in them, without the marks of `but`"""
    from lib import plan_search as S
    keep: List[Dict[str, Any]] = []
    for c in mine:
        name, new = c.get("family"), [r for r in fresh if _p(r).get("family") == c.get("family")]
        got = [r for r in new if str(r["label"]) not in but]
        keep += got
        if not got:
            continue
        per: Dict[str, int] = {}
        for r in got:
            per[str(r["page_id"])] = per.get(str(r["page_id"]), 0) + 1
        # what the sheet's own look located, with these: every row of it on the sheet says the same number
        was = {str(r.get("page_id")): _p(r).get("mech_count") for r in rows if _p(r).get("family") == name and "label_at" in _p(r) and S.glyph_in_census(r, c)}
        rows = [dict(r, payload=dict(_p(r), mech_count=_p(r)["mech_count"] + per[str(r.get("page_id"))]))
                if _p(r).get("family") == name and _p(r).get("mech_count") is not None and str(r.get("page_id")) in per and S.glyph_in_census(r, c) else r for r in rows]
        for r in got:
            i = str(r["page_id"])
            if i in was and was[i] is None:
                r["payload"].pop("mech_count", None)
            else:
                r["payload"]["mech_count"] = (was.get(i) or 0) + per[i]
        c["tags"] = sorted({*map(str, c["tags"]), *(str(r["label"]) for r in got)})
        c["count"] = int(c.get("count") or 0) + len(got)
        c["page_ids"] = sorted({*map(str, c.get("page_ids") or ()), *per})
        if isinstance(c.get("reads"), dict):
            c["reads"] = {"pages": sorted({*map(str, c["reads"].get("pages") or ()), *per}),
                          "sheets": sorted({*map(str, c["reads"].get("sheets") or ()), *(str(r["sheet_number"]) for r in got if r.get("sheet_number"))})}
        rows += got
    return rows, censuses, keep


def _row(like: Dict[str, Any], page: Optional[Dict[str, Any]], tag: str, b: Box, family: str, ordinal: int, track: Any, unlisted: Any) -> Dict[str, Any]:
    """one counted place, as the reading would have written it: named and counted, placed in no apartment. `unlisted`: True, or the
    schedule's cell that has the mark joined to another"""
    from lib.plan_tag_words import floor_title
    keep = ("arch", "method", "registration", "units", "widest_door_in", "generic_numbering", "typical_levels", "emit_version", "track")
    x, y = _mid(b)
    p = {**{k: _p(like)[k] for k in keep if k in _p(like)}, "family": family, "pass_key": f"print|{family}", "mech_count": 0,
         "placement": "refused", "reason": "read from the sheet's own print: counted on its floor, not placed in an apartment", "how": "print",
         "label_at": [round(x, 1), round(y, 1)], "symbol_at": None, "symbol_bbox": None, "at_arch": None, "from_print": True}
    if unlisted:
        p["unlisted"] = unlisted
    out = {**like, "label": tag, "quote": tag, "bbox": [round(v, 2) for v in b], "unit": None, "glyph_status": "resolved", "ordinal": ordinal, "payload": p}
    out.pop("_id", None)
    if page is not None:                                    # a sheet the reading found nothing on: what the page index says of it
        out.update({k: page.get(k) for k in ("file_id", "file_hash", "file_name", "page_number", "sheet_number", "sheet_title", "discipline")},
                   page_id=str(page.get("page_id") or page.get("_id")))
        lv = floor_title(page.get("sheet_title"))
        p.pop("typical_levels", None)
        p.update({"arch": None, "units": {"tags": [], "method": "sheet_scope", "zero_units": False, "multi_level": {}}},
                 **({"typical_levels": lv} if len(lv) > 1 else {}))
    return out


def health_now(health: Sequence[Dict[str, Any]], families: Dict[str, Dict[str, Any]], rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """What the set's health says of tags no schedule lists, against the schedules with their lost rows and the counts with their
    printed tags: an item about a mark a schedule does list is not true any more; one about a mark counted on its own row says so."""
    listed = {str(t).upper() for f in families.values() for t in f.get("tags") or []}
    own = {str(r.get("label")).upper() for r in rows if _p(r).get("unlisted")}
    out = []
    for h in health:
        t = str(h.get("subject") or "").upper()
        if h.get("kind") == "plan_tag_not_in_schedule" and str(h.get("sheet") or "").upper().startswith("M"):
            if t in listed:
                continue
            if t in own:
                h = dict(h, counted=True, detail=f"{str(h.get('detail') or '').split(', so it is not counted')[0].rstrip('.')}: it is counted on its own line")
        out.append(h)
    return out


def _prove(rows, places, sheets, owner, track, held) -> None:
    """payload.tag_printed on the rows of each mark whose count the stored print proves (plan_text_marks.prove). A reading that
    looked at the file for this itself has said what is proven, and its marks are left as it said. `held`: what was made out of
    the sheets before, for the same counted places."""
    from lib.plan_tag_words import note_against
    asked = {str(r["label"]) for r in places if _p(r).get("text_checked") or _p(r).get("tag_printed")}
    looked = any(_p(r).get("tag_printed") for r in places if not _p(r).get("from_print"))
    if looked:                                              # (one before it marked its rows: some proven, so all were looked at)
        asked |= {str(r["label"]) for r in places if not _p(r).get("from_print")}
    # a mark counted on a sheet whose print is not stored is not proven by the others
    asked |= {str(r["label"]) for r in places if str(r.get("page_id")) not in sheets}
    said: Dict[Any, Any] = {}
    on: Dict[str, List[Any]] = {}
    for r in places:
        on.setdefault(str(r.get("page_id")), []).append((str(r["label"]), *_mid(r["bbox"]), tuple(map(float, r["bbox"]))))
    for pid, st in ((pid, s.st) for pid, s in sheets.items()):
        reads = on.get(pid, [])
        if (held.get(pid) or (None,))[0] == reads:
            said[pid] = held[pid][1]
            continue
        got = TM.Reads(reads)
        got.census = c = TM.census(reads, st, st.edge, owner)
        for t in TM._TOKEN.findall(" ".join(st.notes).upper()):
            c["bad"].setdefault(TM.plain_tag(t), "it is printed in a note")
        against = note_against([(n, 1.0, (0.0, 100.0 * i, 900.0, 100.0 * i + 1)) for i, n in enumerate(st.notes)], owner)
        if against and not c["blind"]:
            c["blind"] = f"a note on the sheet says of its equipment: {against[:80]}"
        said[pid] = got
        held[pid] = (reads, got)
    copies = [dict(r, payload=dict(_p(r))) for r in places if str(r["label"]) not in asked]
    TM.prove(copies, said)
    done = {(str(r.get("page_id")), r.get("ordinal"), str(r["label"])) for r in copies if r["payload"].get("tag_printed")}
    for i, r in enumerate(rows):
        if _is_place(r) and (track is None or _p(r).get("track") == track) and (str(r.get("page_id")), r.get("ordinal"), str(r["label"])) in done:
            rows[i] = dict(r, payload=dict(_p(r), tag_printed=True))


def _in_print(s: _Sheet, pid: str, track: Any, owner: Iterable[str]) -> List[Dict[str, Any]]:
    """the schedules' tags that stand in a line of print ("PROVIDE AC-7 AT ..."): no label to the count, each with its line"""
    out, st = [], s.st
    alone = {b for _t, b in s.every}
    for w in st.directed_word_boxes:
        b, text = tuple(w[1:5]), str(w[0]).upper()
        if b in alone or (b[0] + b[2]) / 2 > st.edge:
            continue
        got = [t for t in re.findall(r"(?<![A-Z0-9-])[A-Z]{1,6}-\d{1,3}[A-Z]?(?![A-Z0-9])", text) if t in owner]
        if len(got) == 1:
            out.append({"page_id": pid, "track": track, "mark": got[0], "box": b, "why": "it stands in a line of print",
                        "line": re.sub(re.escape(got[0]), letters(got[0]) + "-#", text)})
    return out
