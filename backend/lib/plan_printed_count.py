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

ONE LIST OF WHAT IS NOT COUNTED (`left`). Every tag printed on a sheet of the trade, in any ordinary spelling (spelled()), is a counted
place or an entry of it, with its sheet, the words beside it and the reason; the last look at each sheet (_not_in_the_list) puts in what
no rule had a reason for. Three kinds of entries:
  open      nobody knows that it is no unit: it is named (`short`), and takes the proof from the mark
  known     the reason is proven (KNOWN): a riser diagram, a detail, a plan of what is taken out, the notes, EXISTING. It is silent only
            where the count is the schedule's number; where the schedule has another, or none, it is named like the others
  never     it is a row of the schedule itself or of a legend, or another trade's own item: no unit, and never named
A sheet that is the schedules, a legend or the list of drawings and nothing else is not looked at (lib.plan_tag_words.lists_only).

WHAT IS PUT IN. A whole tag that stands alone, in the letters of the tags that were counted on that sheet, outside a list and
outside the title block, where the picture did not read another tag. The picture must have read most of the sheet's printed tags
itself: that says its text is what a person sees there. What fails one of these is not counted and not lost: `left` names it with
the reason, and a person who is asked about the sheet can show it. The number of a mark with a printed tag nobody can tell for one
more or not says so (`short`).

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
        self._have: Set[tuple] = set()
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
        if (t, *map(round, b)) in self._have:               # (a file may hold one print twice, one copy on the other: it is one)
            return
        self._have.add((t, *map(round, b)))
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


IN_THE_NOTES, IN_THE_TITLE, LONGER, WRITTEN = "it is in the notes", "it stands in the title block", "it is part of a longer note", "it is written"
#: why a printed tag is known to be no more units: how each reason begins
KNOWN = ("it is printed twice in one place", "it is a row of a list", "print beside it says: ", IN_THE_NOTES, IN_THE_TITLE,
         "a demolition plan", "a riser diagram", "a diagram", "a sheet of ", "an elevation", "the cover sheet", "sheet ")               # (the last: "sheet M-101 shows the same one", by the rule for floors)
#: ... and to be no unit at all
NEVER = ("it is the name of a sheet", "it is a row under: ", "it is a row of the schedule", "it is another trade's own item")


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
    from lib.plan_tag_words import no_plan
    t = str(p.get("sheet_title") or "")
    try:
        return set() if re.search(r"\bDEMO|\bREMOVALS?\b", t, re.I) and no_plan(t) else {str(x) for x in title_levels(t) or ()}
    except Exception:
        return set()


#: the trade whose schedules the equipment comes from, where nothing at all was found on the plans
EQUIPMENT_TRADE = "M"


def _titles(p: Dict[str, Any]) -> List[str]:
    """the sheet's title; one that two readers read two ways has no stored title, and what is said of it has to hold for both"""
    read = (p.get("title_read") or {}).get("sources") if isinstance(p.get("title_read"), dict) else None
    return [str(p["sheet_title"])] if p.get("sheet_title") else [str(t) for t in read.values() if t] if isinstance(read, dict) else []


def _is_no_plan(p: Dict[str, Any]) -> bool:
    """the sheet's title proves that it is no plan"""
    from lib.plan_tag_words import no_plan
    return bool(_titles(p)) and all(map(no_plan, _titles(p)))


def _others(own: Dict[str, Dict[str, Any]], trades: Set[str], but: Iterable[str]) -> List[str]:
    """The other sheets of the trade, or of no known one: those that are no plan by their title, and those the reading refused. No count is
    made from them, and what they print is in the list too. The schedules themselves, a legend and a list of drawings are not."""
    from lib.plan_tag_words import lists_only
    but = set(but)
    return sorted(i for i, p in own.items() if i not in but and (_trades(p) & trades or not _trades(p)) and not (_titles(p) and all(map(lists_only, _titles(p)))))


def _trades_of(sample: Dict[str, Dict[str, Any]], own: Dict[str, Dict[str, Any]]) -> Set[str]:
    return set().union(*(_trades(own.get(i) or r) for i, r in sample.items())) or {EQUIPMENT_TRADE}


def sheets_of(track: Any, own: Dict[str, Dict[str, Any]], places: Sequence[Dict[str, Any]], refused: Iterable[str] = ()
              ) -> Tuple[Dict[str, Dict[str, Any]], List[str], Dict[str, Set[str]]]:
    """(sample, bare, elsewhere) of one drawing set, `own` its sheets as they stand today: {sheet: a row counted on it}, the floor
    plans of the same trade that nothing was found on, and {other sheet: the floors it shows that no sheet of the trade does}. The
    last has every other sheet of the trade that may be a plan, and every one whose trade nobody can tell, also for no floor."""
    from lib.plan_search import typical_levels
    from lib.plan_tag_words import floor_title
    here = [r for r in places if _is_place(r) and (track is None or _p(r).get("track") == track)]
    sample = {str(r.get("page_id")): r for r in reversed(here)}
    refused = set(refused)
    trades = _trades_of(sample, own)
    of_trade = {i for i, p in own.items() if _trades(p) & trades}
    bare = sorted(i for i in of_trade if i not in sample and i not in refused and floor_title(own[i].get("sheet_title")))
    shown = set().union(*(_floors(own.get(i) or r) | set(typical_levels(r)) for i, r in sample.items()),
                        *(_floors(own[i]) for i in own if i in bare or i in refused and i in of_trade))
    elsewhere = {i: _floors(p) - shown for i, p in own.items() if i not in sample and i not in bare and i not in refused and not _is_no_plan(p)
                 and (_floors(p) - shown or i in of_trade or not _trades(p))}
    return sample, bare, elsewhere


def sheets_to_read(sets: Dict[Any, Sequence[Dict[str, Any]]], places: Sequence[Dict[str, Any]]) -> List[str]:
    """the sheets whose stored print complete() looks at"""
    out: Set[str] = set()
    for track, ps in sets.items():
        own = {_page_id(p): p for p in ps}
        sample, bare, elsewhere = sheets_of(track, own, places)
        out |= {*sample, *bare, *elsewhere, *_others(own, _trades_of(sample, own), ())}
    return sorted(out)


def complete(rows: Sequence[Dict[str, Any]], censuses: Sequence[Dict[str, Any]], texts: Sequence[Dict[str, Any]],
             pages: Sequence[Dict[str, Any]] = (), places: Optional[Sequence[Dict[str, Any]]] = None,
             sets: Optional[Dict[Any, Sequence[Dict[str, Any]]]] = None, schedules: Sequence[Dict[str, Any]] = ()
             ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
    """(rows, censuses, left): the reading's rows with a row for each printed tag it has none for, the schedules' censuses with
    these counted, and the printed tags that are not counted: [{page_id, track, mark, box, why, line}].

    `rows`, `censuses`: what lib.plan_search.glyph_books takes, of EVERY schedule: which tag is whose, and which sheet's print is to
    be believed, is decided with all of them. `texts`: the stored print of the sheets (record types text and note). `sets`: each
    drawing set's sheets as they stand today, {track: page index rows}; `pages`: the same where there is one set. `places`: every
    counted place of the project, where `rows` are not all. `schedules`: the stored schedules of the set, every trade's."""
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
        trades = _trades_of(sample, own)
        others = _others(own, trades, {*sample, *bare, *elsewhere})
        if not sample and not bare and not elsewhere and not others:
            continue
        named = {TM.plain_tag(re.split(r"\.", str(p.get("sheet_number") or ""))[0]) for p in own.values()} - {""}
        page = lambda i: sample.get(i) or own.get(i) or {}  # noqa: B023,E731
        on_page: Dict[str, List[Dict[str, Any]]] = {}
        for r in here:
            on_page.setdefault(str(r.get("page_id")), []).append(r)
        is_one = lambda t: t in owner or letters(t) in kinds and _no_zeros(t, owner) == t  # noqa: B023,E731       (one with zeros is another spelling: _in_print)
        sheets: Dict[str, _Sheet] = {}
        for pid in sorted(sample) + bare:
            if pid in refused or pid not in by_text:
                continue
            st = Stored(by_text[pid], page(pid).get("sheet_number"))
            every_tag = TM.printed(st, math.inf)
            tags = [(t, b) for t, b in every_tag if _mid(b)[0] <= st.edge and is_one(t)]
            at = on_page.get(pid, [])
            got, other = _pair(tags, [(str(r["label"]).upper(), tuple(map(float, r["bbox"]))) for r in at])
            sheets[pid] = _Sheet(st, every_tag, tags, got, other, at)
        seen: Dict[str, List[int]] = {}                     # of each file: the schedules' tags its picture shows, and those it prints
        for pid, s in sheets.items():
            f = seen.setdefault(str(page(pid).get("file_id")), [0, 0])
            f[0] += sum(s.tags[i][0] in owner for i in s.got)
            f[1] += sum(t in owner for t, _b in s.tags)
        fresh: List[Dict[str, Any]] = []
        few = "the picture shows few of the tags the file prints" if sample else "nothing has been counted on it"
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
                if t not in owner and TM.plain_tag(t) in named:
                    why = "it is the name of a sheet"
                elif any(j != i and TM._same_box(b, tags[j][1]) and tags[j][0] == t for j in near(b, h) if j in got or j < i):
                    why = "it is printed twice in one place"
                elif aside.get(b, ("", False))[1]:
                    why = aside[b][0]
                elif t not in owner and len(_ID.match(t).group(2)) > digits[letters(t)]:
                    why, known = "its number has more digits than those of the schedule", False
                elif _in_list(b, t, (s.every[j] for j in near_all(b, (TM.LISTED + 1) * h))):
                    why, known = "it stands straight over or under another tag", False
                elif len(cs) != 1:
                    why, known = "two schedules list it", False
                elif i in s.other:
                    why, known = f"the picture reads {s.other[i]} there", False
                elif b in aside:
                    why, known = aside[b][0], False
                elif like and max(h, like[len(like) // 2]) > TM.SAME_SIZE * min(h, like[len(like) // 2]):
                    why, known = "it is lettered at another size than the tags that were read", False
                elif (not b_ or a < SEEN * b_) and pid not in unread:
                    why, known = few, False
                if why:
                    left.append({"page_id": pid, "track": track, "mark": t, "box": b, "why": why, "line": t, **_grade(why, known)})
                    continue
                n_new += 1
                fresh.append(_row(sample.get(pid) or next(iter(sample.values()), {}), None if pid in sample else own[pid],
                                  t, b, str(cs[0].get("family")), FIRST + n_new, track,
                                  False if t in owner else next((str(c) for c in cs[0]["tags"] if t in _parts(c)), True)))
        fresh, second = _each_floor_from_one(fresh, [r for r in rows if _is_place(r) and of_track(r)], set(bare))
        left += [dict(x, track=track) for x in second]
        left += [{"page_id": str(r["page_id"]), "track": track, "mark": r["label"], "box": tuple(r["bbox"]), "why": few,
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
                  "why": "as many as the schedule says are counted already", "line": r["label"], "open": True} for r in fresh if id(r) not in kept]
        _prove(rows, [r for r in rows if _is_place(r) and of_track(r)], sheets, owner, track, prints)
        find = _finder(owner, kinds)
        for pid, s in sheets.items():
            left += [dict(x, track=track) for x in _in_print(s.st, pid, find, [r for i, r in enumerate(s.at) if i not in set(s.got.values())])]
        for pid, s in sheets.items():
            left += _not_in_the_list(s, pid, track, [t for t in s.every if is_one(t[0])], put, left)
        theirs, no_floor = _their_schedules(schedules, own), {**dict.fromkeys([*others, *(i for i in [*sample, *bare] if i in refused and i in own)], set()), **elsewhere}
        left += [dict(x, track=track) for pid in sorted(no_floor, key=lambda i: (str(own[i].get("sheet_number")), i)) if pid in by_text
                 for x in _on_no_plan(own[pid], no_floor[pid], by_text[pid], owner, kinds, find, bool(_trades(own[pid]) & trades), theirs, pid in refused, on_page.get(pid, ()))]
        done = {str(r.get("page_id")) for r in rows if _is_place(r) and of_track(r)}
        tables = _tables(schedules, own, {str(c.get("family")).upper() for c in mine})
        left = [x if x["track"] != track else {**{k: v for k, v in x.items() if k != "open"}, "why": NEVER[2], "never": True} if _in_table(x, tables)
                else dict(x, away=True) if x["page_id"] not in done else x for x in left]
        said = _named([x for x in left if x["track"] == track], page, {str(r["label"]).upper() for r in rows if _is_place(r) and of_track(r)})
        # A PLAN OF THE TRADE THE APP COULD READ NO TAG ON: nobody but the schedule says that a number is the whole one
        blank = [i for i in {*sample, *bare, *no_floor} if i in own and prints_nothing(own[i], by_text.get(i) or ())]
        for i in sorted(set(blank) - done):
            p = own[i]
            if not _is_no_plan(p) and _trades(p) & trades and (_floors(p) or not _titles(p) or re.search(r"\bPLANS?\b", " ".join(_titles(p)).upper())):
                for t in {*owner, *(str(r["label"]).upper() for r in rows if _is_place(r) and of_track(r))}:
                    said.setdefault(t, []).append(_blank_part(t, p, i))
        _say_short(rows, mine, track, said, kinds)
    return rows, censuses, left


def prints_nothing(p: Dict[str, Any], texts: Sequence[Dict[str, Any]]) -> bool:
    """Whether the sheet's stored print is empty, or has no more than its title, its scale and its title block: a drawing whose tags are a
    picture, or drawn as lines."""
    st = Stored(texts, p.get("sheet_number"))
    title = set(re.findall(r"[A-Z0-9]+", f"{' '.join(_titles(p))} {p.get('sheet_number') or ''} NORTH TRUE PROJECT PLAN FLOOR".upper()))
    of_drawing = [str(w[0]).upper() for w in st.directed_word_boxes if (w[1] + w[3]) / 2 <= st.edge]
    return not st.notes and not any(not re.search(r"\bSCALE\b|\bN\.?T\.?S\b|^[\d\s/\"'=.-]+$", t) and re.search(r"[A-Z0-9]{2}", t)
                                    and not set(re.findall(r"[A-Z0-9]+", t)) <= title for t in of_drawing)


def _blank_part(mark: str, p: Dict[str, Any], pid: str) -> Dict[str, Any]:
    """what _named() says of a printed tag, of a sheet the app could read none on"""
    return {"mark": mark, "n": 0, "sheet": _sheet_said(p), "why": "", "words": "", "page": pid, "levels": sorted(_floors(p)), "open": False, "floor": "", "away": True,
            "more": False, "again": "", "everywhere": not _floors(p), "blank": True}


def _of_equipment(c: Dict[str, Any]) -> bool:
    return bool(c.get("kind") == "family" and c.get("scope") is None and c.get("plan_only") is None and c.get("tags"))


class _Sheet:
    """one sheet of the count: its print, every tag it prints, those of the schedules' kinds, which of them the reading has
    (`got`), where the picture reads another tag (`other`), and the counted places on it (`at`)"""

    def __init__(self, st: Stored, every: List[Tuple[str, Box]], tags: List[Tuple[str, Box]], got: Dict[int, int], other: Dict[int, str], at: List[Dict[str, Any]]):
        self.st, self.every, self.tags, self.got, self.other, self.at = st, every, tags, got, other, at


def _not_in_the_list(s: _Sheet, pid: str, track: Any, tags: Sequence[Tuple[str, Box]], put: Sequence[Dict[str, Any]], left: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """the whole tags of a sheet of the count that are neither a counted place nor in the list: those of the title block, and any that no
    rule above had a word for"""
    have = [*((s.tags[i][0], s.tags[i][1]) for i in s.got), *((str(r["label"]).upper(), r["bbox"]) for r in put if str(r["page_id"]) == pid),
            *((str(x["mark"]).upper(), x["box"]) for x in left if x["page_id"] == pid and x["track"] == track)]
    at: Dict[str, List[Tuple[float, float]]] = {}
    for t, b in have:                                       # (a stored place is rounded: the same one within a point)
        at.setdefault(t, []).append(_mid(b))
    return [{"page_id": pid, "track": track, "mark": t, "box": b, "line": t, **({"why": IN_THE_TITLE} if _mid(b)[0] > s.st.edge else {"why": "the app could not tell what it is", "open": True})}
            for t, b in tags if not any(math.dist(_mid(b), o) <= 1 for o in at.get(t, ()))]


def _sheet_said(p: Dict[str, Any]) -> str:
    return str(p.get("sheet_number") or f"page {p.get('page_number')}")


def _grade(why: str, known: bool) -> Dict[str, Any]:
    return {"never": True} if why.startswith(NEVER) else {} if known else {"open": True}


def _named(left: Sequence[Dict[str, Any]], page: Callable[[str], Dict[str, Any]], counted: Set[str]) -> Dict[str, List[Dict[str, Any]]]:
    """{mark: [the printed tags of one sheet that are not counted for one reason]}: {"n", "sheet", "why", "words": what stands there, "page",
    "levels": the sheet's floors, "open": nobody knows that they are no units, "floor": for this floor, which no counted sheet shows,
    "everywhere": nobody knows of which floor, "away": nothing is counted on the sheet, "more": others of the mark are counted,
    "again": what the sheet is called when it shows the units of the plans once more (a riser diagram)}"""
    from lib.plan_tag_words import drawn_again
    by: Dict[Tuple[Any, ...], List[Dict[str, Any]]] = {}
    for x in left:
        if not x.get("never"):
            by.setdefault((str(x["mark"]), not x.get("floors"), not x.get("open"), _sheet_said(page(x["page_id"])), x["why"], x["page_id"]), []).append(x)
    out: Dict[str, List[Dict[str, Any]]] = {}
    for (mark, _f, known, sheet, why, pid), xs in sorted(by.items()):
        p, words = page(pid), list(dict.fromkeys(x.get("words") or "" for x in xs))
        as_ = [drawn_again(t) for t in _titles(p)] if xs[0].get("away") else []
        out.setdefault(mark, []).append({
            "mark": mark, "n": len(xs), "sheet": sheet, "why": why, "words": words[0] + (", and others" if len(words) > 1 else ""), "page": pid, "levels": sorted(_floors(p)),
            "open": not known, "floor": xs[0].get("floors") or "", "away": bool(xs[0].get("away")), "more": mark in counted,
            "again": as_[0] if as_ and all(as_) else "", "everywhere": bool(xs[0].get("away")) and not _floors(p) and not _is_no_plan(p)})
    return out


#: how many sheets are said with their reason; the others with their number of tags
IN_FULL = 3


def _reason(x: Dict[str, Any]) -> str:
    words = x["words"] and ((" " if x["why"] == WRITTEN else ": ") + x["words"])
    said = f"the {x['floor']}, which no sheet that {x['mark']} is counted on shows" if x["floor"] else f"{x['why']}{words}"
    if x["n"] > 1:
        said = re.sub(r"shows the same one$", "shows the same ones", said)
    return re.sub(" *;", ",", re.sub("[.](?= |$|[)\"])", "", said))


def said_of(parts: Sequence[Dict[str, Any]]) -> str:
    """Which printed tags of a mark are not counted, in one line: how many, on which sheets, and why. Each sheet once."""
    of: Dict[str, List[Dict[str, Any]]] = {}
    for x in {(x["page"], x["why"], x["floor"], x["open"]): x for x in parts}.values():                # (a sheet that two drawing sets have is one)
        of.setdefault(x["sheet"], []).append(x)
    if not of:
        return ""
    sheets = [(s, sum(x["n"] for x in xs), xs) for s, xs in of.items()]
    sheets.sort(key=lambda q: (not any(x["floor"] for x in q[2]), not any(x["open"] for x in q[2])))
    mark, more = parts[0]["mark"], " more" if any(x["more"] for x in parts) else ""

    def why(xs: List[Dict[str, Any]]) -> str:
        return _reason(xs[0]) if len(xs) == 1 else ", ".join(f"{x['n']}: {_reason(x)}" for x in xs)
    if len(sheets) == 1:
        (s, n, xs), = sheets
        tags = f"{n}{more} {mark} tag{'s' if n != 1 else ''}"
        if len(xs) == 1 and xs[0]["floor"]:
            return f"sheet {s} prints {tags} for the {xs[0]['floor']}, and no sheet that {mark} is counted on shows that floor"
        return f"sheet {s} prints {tags}, not counted ({why(xs)})"
    alike: Dict[str, List[Tuple[str, int]]] = {}
    for s, n, xs in sheets:
        alike.setdefault(why(xs), []).append((s, n))
    full, rest = list(alike.items())[:IN_FULL], [q for _w, on in list(alike.items())[IN_FULL:] for q in on]
    bits = [f"{_and([f'{n} on {s}' for s, n in on])} ({_of_each(w) if len(on) > 1 else w})" for w, on in full] + [f"{n} on {s}" for s, n in rest]
    return f"{sum(n for _s, n, _x in sheets)}{more} {mark} tags are printed and not counted: {_and(bits)}"


def _of_each(why: str) -> str:
    """a reason as it is said of several sheets"""
    return f"each {why}" if why.startswith("a ") else re.sub(r"\bthis sheet\b", "these sheets", re.sub(r"\bcounted on it\b", "counted on them", why))


def _and(xs: Sequence[str]) -> str:
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


#: the sheets that show the units of the plans once more (plan_tag_words.drawn_again), and what is said of the marks on them
_AGAIN = r"(?:riser diagram|diagram|detail sheet|elevation)"
AGAIN = rf"(?:{_AGAIN}s? \S+ [^;:]*?prints? [^;:]+? (?:too: (?:it draws|they draw) the units |(?:once|\d+ times), )|The app found [^.;:]+ only on {_AGAIN}s? )"
BLANK = r"the app could read no tags on (?:sheet )?\S+"
#: a sentence of said_of(), of again_of(), or of blank_of()
SAID = rf"(?:{BLANK}|sheet \S+ prints \d+ (?:more )?\S+ tags?(?:, not counted| for the )|\d+ (?:more )?\S+ tags are printed and not counted: |{AGAIN})"


def marks_said(marks: Sequence[str]) -> str:
    """marks in one short list: those of three numbers and more in a row as "HP-1 to HP-4\""""
    runs: List[List[str]] = []
    key = lambda t: (lambda m: (m.group(1), int(m.group(2))) if m else (t, 0))(re.fullmatch(r"(.*?)(\d+)", t))  # noqa: E731
    for t in sorted(set(marks), key=key):
        (a, n), last = key(t), key(runs[-1][-1]) if runs else None
        if last and re.search(r"\d$", t) and last == (a, n - 1):
            runs[-1].append(t)
        else:
            runs.append([t])
    return _and([s for r in runs for s in ([f"{r[0]} to {r[-1]}"] if len(r) > 2 else r)])


def _again_on(parts: Sequence[Dict[str, Any]]) -> Tuple[str, bool]:
    """(the sheets that show the units of the plans once more, whether there are several)"""
    of: Dict[str, List[str]] = {}
    for x in sorted(parts, key=lambda x: x["sheet"]):
        if x["again"] and x["sheet"] not in of.setdefault(x["again"], []):
            of[x["again"]].append(x["sheet"])
    return _and([f"{k}{'s' if len(on) > 1 else ''} {_and(on)}" for k, on in of.items()]) if of else "", sum(map(len, of.values())) > 1


def again_of(marks: Sequence[str], parts: Sequence[Dict[str, Any]], only: bool) -> str:
    """What is said of marks on the sheets that show the units of the plans once more. No number: they are no more units.
    `only`: the app found them nowhere else."""
    sheets, many = _again_on(parts)
    if not sheets:
        return ""
    names = marks_said(marks)
    if only:
        return f"The app found {names} only on {sheets}, so {'they are' if len(set(marks)) > 1 else 'it is'} not counted"
    return f"{sheets} print{'' if many else 's'} {names} too: {'they draw' if many else 'it draws'} the units of the plans again, so these are not added"


def again_times(parts: Sequence[Dict[str, Any]]) -> int:
    """how often those sheets print the mark (a sheet that two drawing sets have is one)"""
    of: Dict[str, Dict[str, int]] = {}
    for x in {(x["page"], x["why"], x["floor"], x["open"]): x for x in parts if x["again"]}.values():
        of.setdefault(x["sheet"], {}).setdefault(x["page"], 0)
        of[x["sheet"]][x["page"]] += x["n"]
    return sum(max(c.values()) for c in of.values())


def again_more(mark: str, parts: Sequence[Dict[str, Any]], have: int) -> str:
    """... where they print it more often than it is counted, so that they do not only draw the same units"""
    (sheets, many), n = _again_on(parts), again_times(parts)
    return (f"{sheets} print{'' if many else 's'} {mark} {'once' if n == 1 else f'{n} times'}, "
            + (f"{n - have} more than the app counted on the plans" if have else "and the app counted none on the plans") + f". Check {'it' if n - have == 1 else 'them'}")


def blank_of(parts: Sequence[Dict[str, Any]]) -> str:
    """the plans the app could read no tag on, "" for none"""
    on = list(dict.fromkeys(x["sheet"] for x in sorted(parts, key=lambda x: x["sheet"]) if x.get("blank")))
    return f"the app could read no tags on {_and(on)}" if on else ""


def short_of(parts: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """What is said of the printed tags of a mark that are not in its number. "why": of those that nobody knows to be no units, all that is
    said where the number is the schedule's; "all": of every one, said where it is not; "away", "away_all": the same two of those on sheets
    nothing is counted on; "floor": whether a floor is missing. Those on a sheet that shows the units of the plans once more are no more
    units, and are in "again" alone (again_of), with "only": whether the app found the mark nowhere else; "blank": the plans the app could
    read no tag on (blank_of): only the schedule's own number stands beside them."""
    blank, parts, whole = blank_of(parts), [x for x in parts if not x.get("blank")], list(parts)
    open_, again = [x for x in parts if x["open"]], [x for x in parts if x["again"]]
    every, only = [x for x in parts if not x["again"]], bool(again) and len(again) == len(parts) and not any(x["more"] for x in parts)
    return {"why": said_of(open_), "all": said_of(every), "away": said_of([x for x in open_ if x["away"]]), "away_all": said_of([x for x in every if x["away"]]),
            "again": again_of([x["mark"] for x in again], again, only), "only": only,
            "floor": any(x["floor"] for x in open_), "blank": blank, "parts": whole}


def _their_schedules(schedules: Sequence[Dict[str, Any]], own: Dict[str, Dict[str, Any]]) -> List[Tuple[Set[str], Dict[str, frozenset]]]:
    """[(the trade of the schedule's sheet, {mark: what the schedule and its row say it is})] of the set's stored schedules"""
    from lib.plan_tag_words import scheduled_as
    out = []
    for s in schedules:
        if str(s.get("page_id")) not in own:
            continue
        name = _p(s).get("name")
        got = {str(r[0]).strip().upper(): scheduled_as(name, r) for r in _p(s).get("rows") or [] if r and _ID.match(str(r[0]).strip().upper())}
        if got:
            out.append((_trades(own[str(s.get("page_id"))]) or _trades(s), got))
    return out


def _their_own(tag: str, trades: Set[str], owner: Dict[str, List[Dict[str, Any]]], theirs: Sequence[Tuple[Set[str], Dict[str, frozenset]]]) -> bool:
    """A tag on another trade's sheet is proven to be that trade's own item: a schedule of that trade has the mark for another kind of
    thing ("RD-1", a roof drain, and a return grille here), or no sheet of that trade shows such things."""
    from lib import plan_tag_words as TW
    ours = TW.what_it_is(*(c.get("family") for c in owner.get(tag, ())))
    if not ours:
        return False
    if ours <= TW._OF_AIR and trades <= {"P", "SP"}:
        return True
    said = [got[tag] for ts, got in theirs if ts & trades and tag in got]
    return bool(said) and all(g and not g & ours for g in said)


def _tables(schedules: Sequence[Dict[str, Any]], own: Dict[str, Dict[str, Any]], names: Set[str]) -> Dict[str, List[Tuple[Box, Set[str]]]]:
    """{sheet: [(the place on it of one of these schedules, the marks of its rows)]}"""
    out: Dict[str, List[Tuple[Box, Set[str]]]] = {}
    for s in schedules:
        b = _p(s).get("bbox")
        if s.get("tier") == "schedule_cell" and str(_p(s).get("name") or "").strip().upper() in names and isinstance(b, (list, tuple)) and len(b) == 4 and str(s.get("page_id")) in own:
            out.setdefault(str(s.get("page_id")), []).append((tuple(map(float, b)), {str(r[0]).strip().upper() for r in _p(s).get("rows") or [] if r}))
    return out


def _in_table(x: Dict[str, Any], tables: Dict[str, List[Tuple[Box, Set[str]]]]) -> bool:
    """the tag is the first cell of a row of a schedule that is stored with its place"""
    (cx, cy), wide = _mid(x["box"]), x["box"][2] - x["box"][0]
    return any(b[0] - 3 <= cx <= b[2] + 3 and b[1] - 3 <= cy <= b[3] + 3 and x["mark"] in marks and x["box"][0] - b[0] <= max(wide, 0.25 * (b[2] - b[0]))
               for b, marks in tables.get(x["page_id"], ()))


def _on_no_plan(p: Dict[str, Any], missing: Set[str], texts: Sequence[Dict[str, Any]], owner: Dict[str, Any], kinds: Dict[str, Any], find: Callable[..., Any], of_trade: bool,
                theirs: Sequence[Tuple[Set[str], Dict[str, frozenset]]], refused: bool = False, at: Sequence[Dict[str, Any]] = ()) -> List[Dict[str, Any]]:
    """The printed tags of a sheet nothing is counted from (`missing`: the floors of its title that no counted sheet shows), each with
    why. Of another trade's sheet: the scheduled marks, for these floors."""
    from lib import plan_tag_words as TW
    from lib.plan_plumbing_fixtures import level_name
    pid, trades, out = _page_id(p), _trades(p), []
    st = Stored(texts, p.get("sheet_number"))
    every = TM.printed(st, math.inf)
    gone = TM.aside(st, st.edge, [(t, b) for t, b in every if _mid(b)[0] <= st.edge])
    title = re.sub(r"\s+", " ", str(p.get("sheet_title") or "")).strip()
    known = _is_no_plan(p) and (not refused or all(map(TW.drawn_again, _titles(p))))
    if known:
        why = TW.kind_of_sheet(_titles(p)[0])
    elif refused:
        why = "the app could not count this sheet"
    elif of_trade:
        why = f"{title[:60]} is not the title of a whole floor's plan" if title else "the app could not read the title of this sheet"
    else:
        why = "the trade of this sheet is not known"
    floors = " and ".join(level_name(f) for f in sorted(missing, key=lambda f: (not f.isdigit(), f.zfill(3))))
    ours = of_trade or not trades
    seen: List[Tuple[str, Box]] = []

    def put(t: str, b: Box, line: str, own_why: str = "", sure: bool = True, words: str = "") -> None:
        """`own_why`: a reason of the tag's own; one that is proven stands, and any other gives way to the sheet's"""
        if own_why and sure:
            out.append({"page_id": pid, "mark": t, "box": b, "line": line, "why": own_why, "words": words, **_grade(own_why, True)})
        elif known:
            out.append({"page_id": pid, "mark": t, "box": b, "line": line, "why": why})
        else:
            said = (own_why, words) if own_why and not floors else (why, "")
            out.append({"page_id": pid, "mark": t, "box": b, "line": line, "why": said[0], "words": said[1], "floors": floors, "open": True})
    for t, b in every:
        if not (t in owner or ours and letters(t) in kinds) or not ours and len(letters(t)) < 2 or _no_zeros(t, owner) != t:
            continue
        if not ours and _their_own(t, trades, owner, theirs):
            put(t, b, t, NEVER[3])
            continue
        twice = any(u == t and TM._same_box(b, o) for u, o in seen)
        seen.append((t, b))
        put(t, b, t, IN_THE_TITLE if _mid(b)[0] > st.edge else KNOWN[0] if twice else gone[b][0] if gone.get(b, ("", False))[1] else "")
    for x in _in_print(st, pid, find, at):
        if ours or x["mark"] in owner and not _their_own(x["mark"], trades, owner, theirs):
            put(x["mark"], x["box"], x["line"], x["why"], not x.get("open"), x.get("words") or "")
    return out


def _say_short(rows: List[Dict[str, Any]], mine: Sequence[Dict[str, Any]], track: Any, named: Dict[str, List[Dict[str, Any]]], kinds: Dict[str, List[Dict[str, Any]]]) -> None:
    """census["short"] = {mark: short_of()}: why a count is "at least", said by the take-off and the assistant alike
    (lib.plan_takeoff_export._mech_minimum), also for a mark that no schedule lists and nothing is counted of. The print proves none of
    these numbers, and with a floor missing the schedule does not either."""
    for t, parts in named.items():
        of = [c for c in mine if t in {str(x).upper() for x in c["tags"]}] or kinds.get(letters(t), [])[:1]
        for c in of:
            name = next((str(x) for x in c["tags"] if str(x).upper() == t), t)
            c.setdefault("short", {})[name] = short_of(parts)
    open_ = {t for t, parts in named.items() if any(x["open"] for x in parts)}
    for i, r in enumerate(rows):
        if _is_place(r) and str(r["label"]).upper() in open_ and (track is None or _p(r).get("track") == track) and _p(r).get("tag_printed"):
            rows[i] = dict(r, payload={**{k: v for k, v in _p(r).items() if k != "tag_printed"}, "text_checked": True, "each_printed": True})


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
    TM.each_printed(copies, said)
    done = {(str(r.get("page_id")), r.get("ordinal"), str(r["label"])): {k: True for k in ("tag_printed", "each_printed") if r["payload"].get(k)} for r in copies}
    for i, r in enumerate(rows):
        if _is_place(r) and (track is None or _p(r).get("track") == track) and (new := done.get((str(r.get("page_id")), r.get("ordinal"), str(r["label"])))):
            rows[i] = dict(r, payload=dict(_p(r), **new))


#: what may stand between a tag's letters and its number where it is not written as the schedule writes it: HP–1, HP- 1, HP -1, HP#1, HP.1,
#: HP NO. 1, HP 1, HP1
_DASH = "-\u2010\u2011\u2012\u2013\u2014\u2212"
_JOINT = rf"(?:\s?[{_DASH}]\s?|[._]|\s?#\s?|\s?\bNO\b\.?\s?|\s|)"
#: what makes letters and a number ordinary print, where no hyphen joins them: a power or a floor ("5 HP 3 PH", "EF 2 ND FLOOR", "HP 1 1/2")
_POWER_BEFORE = re.compile(r"(?:^|[^A-Z0-9(])\d+(?:[./ -]+\d+)*[\s-]*$")
_AFTER = re.compile(r"\s*(?:(?:ST|ND|RD|TH|PH|PHASE|V|VOLTS?|VAC|HZ|KW|W|WATTS?|CFM|HP(?!\s?[-#.]?\s?\d)|GPM|GPH|GAL|GALLONS?|TONS?|AMPS?|MCA|MOCP|BTUH?|MBH|SF|LBS|PSI|FT|IN)\b|[%\"'\u201d\u2033\u00d8]"
                    r"|X\s*\d|/\s*\d|[.,]\d|-\d|\s\d+\s*/\s*\d)")
#: ... but not where a word follows, behind a mark of the schedule: "HP 1 IN CLOSET", "HP 1 W/ CURB", "HP 1 FT ABOVE"
_NO_UNIT = re.compile(r"\s*(?:(?:IN|W|V|FT)(?:\s+[A-Z]{2}|\s?[/.]\s?[A-Z])|ST(?!\.?\s*(?:FL|STOR|LEVEL|$)))")
#: a room's number before the tag is no power: "APT 2 HP 1"
_ROOM_BEFORE = re.compile(r"\b(?:APT|APARTMENT|UNIT|ROOM|RM|SUITE)\.?\s*#?[A-Z]?\d{1,4}[\s-]*$")
_POWER = frozenset("HP KW CFM GPM GPH KVA BTU MBH VAC AMP TON GAL PH HZ".split())
#: a number of them, before the tag or after it. One in brackets after it is as often the unit's own number ("HP-1 (10)"): it is quoted, and
#: nothing is said of what it means; a bracket before such a tag is the end of the one before
_MANY_BEFORE = re.compile(r"(?:\(\s*(\d{1,2})\s*\)|(?:^\s*|(?<=\s)(?=\d+\s*[Xx\u00d7-]))(\d{1,2})\s*[Xx\u00d7-]?)\s*$")
_MANY_AFTER = re.compile(r"\s*(?:\(\s*(?:\d{1,3}[A-Z]?|X\s*(\d{1,2})|(\d{1,2})\s*X)\s*\)|[Xx\u00d7]\s?(\d{1,2})(?![A-Z0-9]))")
#: more numbers for the same letters: HP-1 & 2, HP-1, 2 AND 3, HP-1 THRU 4
_ONE_MORE = re.compile(r"\s*(?:,|&|/|\+|\bAND\b)\s*(\d{1,3}[A-Z]?)(?![A-Z0-9./\"'-])")
_UP_TO = re.compile(r"\s*(?:\bTHRU\b|\bTHROUGH\b|\bTO\b)\s*(?:([A-Z]{1,6})\s?-?\s?)?(\d{1,3})(?![A-Z0-9./\"'])")


def _no_zeros(t: str, owner: Any) -> str:
    """the schedule's own spelling of a tag that is printed with zeros before its number ("AC-07" for AC-7)"""
    u = re.sub(r"-0+(?=\d)", "-", t)
    return u if t not in owner and u in owner else t


def _finder(owner: Iterable[str], kinds: Iterable[str]) -> Callable[[str], List[Tuple[str, int, int, int]]]:
    """spelled() for these schedules' marks: `owner` each of them, `kinds` the letters of which another number is one of the kind too"""
    owner, kinds = set(owner), set(kinds)
    plain = {TM.plain_tag(t): t for t in sorted(owner)}
    ls = sorted(kinds | {letters(t) for t in owner if _ID.match(t)}, key=lambda a: (-len(a), a))
    ids = re.compile(rf"(?<![A-Z])({'|'.join(map(re.escape, ls))})({_JOINT})(\d{{1,3}}[A-Z]?)(?![A-Z0-9])") if ls else None
    longer = {t: re.split(r"[^A-Z0-9]+", t) for t in owner if not _ID.match(t) and not _parts(t) and re.search(r"[A-Z]", t)}
    whole = [(t, re.compile(rf"(?<![A-Z0-9{_DASH}])" + rf"\s?[{_DASH}._/ ]\s?".join(map(re.escape, filter(None, ps))) + rf"(?![A-Z0-9]|[{_DASH}.]\d)"))
             for t, ps in sorted(longer.items(), key=lambda x: -len(x[0])) if len(list(filter(None, ps))) > 1 and re.search(r"\d", t)]
    alone = {t for t in longer if not re.search(r"\d", t) and len(t) >= 2}

    def spelled(text: str) -> List[Tuple[str, int, int, int]]:
        """[(mark, where it begins and ends in the line, how many of it the line may mean)], each tag of a line of print"""
        got: List[Tuple[str, int, int, int]] = []
        for t, rx in whole:
            got += [(t, *m.span(), 1) for m in rx.finditer(text) if not any(a < m.end() and m.start() < z for _t, a, z, _n in got)]
        if text.strip() in alone:
            got.append((text.strip(), 0, len(text), 1))
        for m in ids.finditer(text) if ids else ():
            a, joint, n = m.groups()
            exact, before, after = joint == "-", text[:m.start()], text[m.end():]
            if any(p < m.end() and m.start() < q for _t, p, q, _n in got) or re.search(r"[A-Z]\d+$", before):
                continue
            t = f"{a}-{n}"
            t = _no_zeros(t, owner)
            if t not in owner:
                t = plain.get(TM.plain_tag(a + n), "") or (t if a in kinds and (exact or joint in _DASH and joint) else "")
            if not t or len(a) < 2 and joint.strip() in ("", ".", "_") and _MANY_BEFORE.sub("", before).strip() + _MANY_AFTER.sub("", after).strip():
                continue                                    # ("P 1", "P1": of one letter, only where nothing else is in the line)
            unit = _AFTER.match(after) and not (t in owner and _NO_UNIT.match(after))
            if not exact and (unit or a in _POWER and _POWER_BEFORE.search(before) and not _ROOM_BEFORE.search(before) and not re.search(rf"(?<![A-Z0-9]){a}{_JOINT}\d{{1,3}}\s*$", before)):
                continue
            q, z = _MANY_BEFORE.search(before), _MANY_AFTER.match(after)
            if q and not q.group(1) and a in _POWER and not exact:
                q = None
            many = max(1, next((int(v) for g in ([z] if z else [q] if q else []) for v in g.groups() if v), 1))
            got.append((t, q.start() if q else m.start(), m.end() + (z.end() if z else 0), many))
            at = m.end()
            while (x := _ONE_MORE.match(text, at)):
                if f"{a}-{x.group(1)}" not in owner or _AFTER.match(text[x.end():]):
                    break
                got.append((f"{a}-{x.group(1)}", m.start(), x.end(), 1))
                at = x.end()
            x = _UP_TO.match(text, at)
            if x and x.group(1) in (None, a) and n.isdigit() and int(n) < int(x.group(2)):
                got += [(f"{a}-{k}", m.start(), x.end(), 1) for k in range(int(n) + 1, int(x.group(2)) + 1) if f"{a}-{k}" in owner or k == int(x.group(2))]
        return got
    return spelled


def _in_print(st: Stored, pid: str, find: Callable[[str], List[Tuple[str, int, int, int]]], at: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Every other tag of the sheet's print: one in a line of words ("PROVIDE AC-7 AT ...", "AC-7 AC-9"), in two pieces, in another spelling
    or with a number of them before it (_finder), and one in the title block, each that no counted place of `at` stands on. None is
    counted. One in the notes column is known to be no label, and one whose line says of it that it is existing, removed or by others; of
    any other it is said how it is written, or what line it is part of."""
    from lib import plan_tag_words as TW
    words = st.directed_word_boxes
    alone = {b for _t, b in TM.printed(st, math.inf)}
    left_over = [(str(r["label"]).upper(), tuple(map(float, r["bbox"]))) for r in at]
    rows = TM._once(st, "every line", lambda: TW.rows_of(words))
    lines = [r[:3] for r in rows]
    near = TM._once(st, "near every line", lambda: TW.Near([ln[2] for ln in lines]))
    found: List[Tuple[str, Box, str, str, int, Optional[int], bool]] = []          # (mark, box, line, as it is written, how many, the line's number, a piece by itself)
    for i, (text, _h, _b, pieces) in enumerate(rows):
        text, at_, ends = text.upper(), 0, []
        for t, b in pieces:
            ends.append((at_, at_ + len(t), b))
            at_ += len(t) + 1
        for t, a, z, many in find(text):
            on = [q for q in ends if q[0] < z and a < q[1]] or ends[:1]
            if len(on) == 1 and on[0][2] in alone and text[on[0][0]:on[0][1]] == t:
                continue                                    # (a whole tag that stands alone: it has its reason, or is counted)
            box = (min(q[2][0] for q in on), min(q[2][1] for q in on), max(q[2][2] for q in on), max(q[2][3] for q in on))
            by_itself = len(on) == 1 and text[on[0][0]:on[0][1]].strip() == text[a:z].strip() and any(" " in t_ for t_, _o in pieces)
            found.append((t, box, text, text[a:z].strip(), many, i, by_itself))
    for t, b in [*TM._pieces(words), *_stacked(rows)]:
        got = find(t)
        if got and not any(u == got[0][0] and TM._over(b, o) for u, o, *_ in found):
            found.append((got[0][0], b, t, t, 1, None, True))
    out = []
    for t, b, line, said, many, i, by_itself in found:
        h = min(b[2] - b[0], b[3] - b[1])
        here = next((k for k, (u, o) in enumerate(left_over) if TM.plain_tag(u) == TM.plain_tag(t) and (
            TM._over(b, o) or b[0] - h <= _mid(o)[0] <= b[2] + h and b[1] - h <= _mid(o)[1] <= b[3] + h)), None)
        if here is not None:
            left_over.pop(here)
            continue
        rest = " ".join(line.replace(said, " ", 1).split())
        x: Dict[str, Any] = {"page_id": pid, "mark": t, "box": b, "line": line.replace(said, letters(t) + "-#"), "times": many}
        if _mid(b)[0] > st.edge:
            x["why"] = IN_THE_TITLE
        elif i is not None and not by_itself and TM.in_the_notes(i, lines, near) and (_NUMBERED.match(line) or not line.startswith(said)):
            x.update(why=IN_THE_NOTES, words=_first(line))
        elif rest and TW.not_a_new_one(rest, t) and many == 1:
            x["why"] = f"print beside it says: {rest[:40]}"
        elif rest and many == 1:
            x.update(why=LONGER, words=_first(line), open=True)
        else:
            x.update(why=WRITTEN, words=f'"{said}"' + (f", which may mean {many} units" if many > 1 else ""), open=True)
        out.append(x)
    return out


_NUMBERED = re.compile(r"\s*(?:\d{1,2}|[A-Z])[.)]\s")


def _first(line: str, most: int = 45) -> str:
    """the first words of a line, as it is quoted"""
    got = ""
    for w in re.sub(r"^\s*(\d{1,2}|[A-Z])[.](?=\s)", r"\1)", line).split():
        if len(got) + len(w) > most:
            return f'"{got.strip()} ..."'
        got += w + " "
    return f'"{got.strip(" ,;")}"'


def _stacked(rows: Sequence[Tuple[str, float, Box, Any]]) -> List[Tuple[str, Box]]:
    """a tag whose number stands under its letters, each a line of its own: [("HP 1", the box round both)]"""
    from lib import plan_tag_words as TW
    tops = [r for r in rows if re.fullmatch(r"[A-Z]{2,6}", r[0].upper())]
    low = [r for r in rows if re.fullmatch(r"\d{1,3}[A-Z]?", r[0].upper())]
    if not tops or not low:
        return []
    near, out = TW.Near([r[2] for r in low]), []
    for t, h, b, _w in tops:
        for i in near(b, 3.5 * h):                          # (in a round tag the two stand apart, with a line between them)
            n, k, o, _w = low[i]
            if 0 <= o[1] - b[3] + 0.3 * h <= 2.6 * h and abs(_mid(o)[0] - _mid(b)[0]) <= 0.6 * h and max(h, k) <= TM.SAME_SIZE * min(h, k):
                out.append((f"{t.upper()} {n.upper()}", (min(b[0], o[0]), b[1], max(b[2], o[2]), o[3])))
    return out
