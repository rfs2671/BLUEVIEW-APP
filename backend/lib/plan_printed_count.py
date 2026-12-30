"""EVERY TAG THE DRAWING PRINTS IS COUNTED, FROM WHAT IS ALREADY STORED.

The equipment pass reads a plan's tags from its picture and, since lib.plan_text_marks, from the file's own text. A reading made
before that, or one whose schedule was stored with a row missing, counts too few, and stays so until the drawings are read
again. The print of every sheet is stored when a drawing is uploaded, each piece with its place, so what a reading left out is
put in when its counts are read: nothing is written, and no file is opened.

  whole_schedules()  a row the sheet prints under a schedule's other rows, in their columns, is a row of that schedule
  complete()         a tag printed on a plan that no counted place stands on is a counted place

WHAT IS PUT IN. A whole tag that stands alone, in the letters of the tags that were counted on that sheet, outside a list and
outside the title block, where the picture did not read another tag. The picture must have read most of the sheet's printed tags
itself: that says its text is what a person sees there. What fails one of these is not counted and not lost: `left` names it with
the reason, and a person who is asked about the sheet can show it.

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
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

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
    column at that height."""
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
    out: List[List[str]] = []
    y = ys[-1]
    while True:
        nxt = [(t.upper(), b) for t, b in print_ if _ID.match(t.upper()) and letters(t) in kinds and x0 - h <= _mid(b)[0] <= x1 + h
               and 0.6 * pitch <= _mid(b)[1] - y <= 1.4 * pitch and max(b[3] - b[1], h) <= 1.2 * min(b[3] - b[1], h)]
        if len(nxt) != 1 or nxt[0][0] in held:
            return out
        t, b = nxt[0]
        row = [""] * max(len(r) for r in rows)
        row[0] = t
        for j, bs in cols.items():
            lo, hi = min(q[0] for q in bs), max(q[2] for q in bs)
            here = [s for s, q in print_ if q is not b and abs(_mid(q)[1] - _mid(b)[1]) < 0.4 * pitch and q[0] < hi and q[2] > lo]
            if len(here) == 1:
                row[j] = here[0]
        if sum(bool(c) for c in row) < 3:                   # a mark with nothing beside it is no row
            return out
        out.append(row)
        held.add(t)
        y = _mid(b)[1]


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


def _in_list(b: Box, tag: str, tags: Sequence[Tuple[str, Box]]) -> bool:
    h = min(b[2] - b[0], b[3] - b[1])
    return any(t != tag and abs(o[0] - b[0]) <= 1.0 and 0 <= max(o[1] - b[3], b[1] - o[3]) <= TM.LISTED * h for t, o in tags)


def _pair(printed: Sequence[Tuple[str, Box]], places: Sequence[Tuple[str, Box]]) -> Tuple[Dict[int, int], Dict[int, str]]:
    """({printed: the place counted for it}, {printed: another tag the picture read there}); each place is one printed tag's"""
    near = sorted((math.dist(_mid(b), _mid(o)), i, j) for i, (t, b) in enumerate(printed) for j, (u, o) in enumerate(places)
                  if TM.plain_tag(t) == TM.plain_tag(u) and (TM._over(b, o) or math.dist(_mid(b), _mid(o)) <= SAME * min(b[2] - b[0], b[3] - b[1])))
    got: Dict[int, int] = {}
    for _d, i, j in near:
        if i not in got and j not in got.values():
            got[i] = j
    other = {i: u for i, (t, b) in enumerate(printed) if i not in got for u, o in places if TM.plain_tag(t) != TM.plain_tag(u) and TM._over(b, o)}
    return got, other


def complete(rows: Sequence[Dict[str, Any]], censuses: Sequence[Dict[str, Any]], texts: Sequence[Dict[str, Any]],
             pages: Sequence[Dict[str, Any]] = (), places: Optional[Sequence[Dict[str, Any]]] = None
             ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
    """(rows, censuses, left): the reading's rows with a row for each printed tag it has none for, the schedules' censuses with
    these counted, and the printed tags that are not counted: [{page_id, track, mark, box, why, line}].

    `rows`, `censuses`: what lib.plan_search.glyph_books takes. `texts`: the stored print of the sheets (record types text and
    note). `pages`: the sheets of the page index, for a floor plan the reading found nothing on. `places`: every counted place of
    the project, where `rows` are only some schedules'."""
    fams = [c for c in censuses if c.get("kind") == "family" and c.get("scope") is None and c.get("plan_only") is None and c.get("tags")]
    if not fams or not texts:
        return list(rows), list(censuses), []
    from lib import plan_search as S
    from lib.plan_tag_words import floor_title
    by_text: Dict[str, List[Dict[str, Any]]] = {}
    for t in texts:
        by_text.setdefault(str(t.get("page_id")), []).append(t)
    every = [r for r in (places if places is not None else rows) if _is_place(r)]
    rows, censuses, left = list(rows), [dict(c) for c in censuses], []
    page_of = {str(p.get("page_id") or p.get("_id")): p for p in pages}
    n_new = 0
    for track in sorted({c.get("track") for c in fams}, key=str):
        mine = [c for c in censuses if c.get("kind") == "family" and c.get("scope") is None and c.get("plan_only") is None
                and c.get("tags") and c.get("track") == track]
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
        sample = {str(r.get("page_id")): r for r in reversed(here)}
        refused = {str(r.get("page_id")) for r in rows if S._is_refusal(r) and of_track(r)}
        files = {str(r.get("file_id")) for r in here}
        # a floor plan of the same file that nothing at all was found on
        bare = [i for i, p in page_of.items() if i not in sample and i not in refused and str(p.get("file_id")) in files
                and i in by_text and floor_title(p.get("sheet_title"))]
        sheets: Dict[str, Tuple[Stored, List[Tuple[str, Box]], Dict[int, int], Dict[int, str], List[Dict[str, Any]]]] = {}
        for pid in sorted(sample) + sorted(bare):
            if pid in refused or pid not in by_text:
                continue
            num = (sample.get(pid) or page_of.get(pid) or {}).get("sheet_number")
            st = Stored(by_text[pid], num)
            tags = [(t, b) for t, b in TM.printed(st, st.edge) if t in owner or letters(t) in kinds]
            at = [r for r in here if str(r.get("page_id")) == pid]
            got, other = _pair(tags, [(str(r["label"]).upper(), tuple(map(float, r["bbox"]))) for r in at])
            sheets[pid] = (st, tags, got, other, at)
        seen = {f: (sum(len(s[2]) for s in g), sum(sum(t in owner for t, _b in s[1]) for s in g)) for f in files
                for g in [[s for i, s in sheets.items() if str((sample.get(i) or page_of.get(i) or {}).get("file_id")) == f]]}
        fresh: List[Dict[str, Any]] = []
        for pid, (st, tags, got, other, at) in sheets.items():
            like = sorted(min(tags[i][1][2] - tags[i][1][0], tags[i][1][3] - tags[i][1][1]) for i in got)
            all_tags = TM.printed(st, math.inf)
            listed_here = [i for i, (t, _b) in enumerate(tags) if t in owner]
            fid = str((sample.get(pid) or page_of.get(pid) or {}).get("file_id"))
            # a sheet is judged by itself; one with too few tags of the schedules by its file
            a, b_ = (sum(i in got for i in listed_here), len(listed_here)) if len(listed_here) >= 3 else seen.get(fid, (0, 0))
            for i, (t, b) in enumerate(tags):
                if i in got:
                    continue
                cs = owner.get(t) or kinds.get(letters(t)) or []
                h, why = min(b[2] - b[0], b[3] - b[1]), ""
                if len(cs) > 1:                             # a mark two schedules list is the one's that has it on this sheet
                    cs = [c for c in cs if any(_p(r).get("family") == c.get("family") for r in at)] or cs
                if len(cs) != 1:
                    why = "two schedules list it"
                elif t not in owner and len(_ID.match(t).group(2)) > digits[letters(t)]:
                    why = "it may be the name of a sheet"
                elif i in other:
                    why = f"the picture reads {other[i]} there"
                elif any(j != i and TM._same_box(b, o) and u == t for j, (u, o) in enumerate(tags) if j in got or j < i):
                    why = "it is printed twice in one place"
                elif _in_list(b, t, all_tags):
                    why = "it stands in a list"
                elif like and max(h, like[len(like) // 2]) > TM.SAME_SIZE * min(h, like[len(like) // 2]):
                    why = "it is lettered at another size than the tags that were read"
                elif not b_ or a < SEEN * b_:
                    why = "the picture shows few of the tags the file prints"
                if why:
                    left.append({"page_id": pid, "track": track, "mark": t, "box": b, "why": why, "line": t})
                    continue
                n_new += 1
                fresh.append(_row(sample.get(pid) or next(iter(sample.values())), page_of.get(pid) if pid in bare else None,
                                  t, b, str(cs[0].get("family")), FIRST + n_new, track,
                                  False if t in owner else next((str(c) for c in cs[0]["tags"] if t in _parts(c)), True)))
        # a total the schedule and the plans agree on is moved by print that is proven, and by no other
        agreed = _agreed(rows, mine, fresh)
        if agreed:
            new = [dict(r, payload=dict(_p(r))) for r in fresh]
            trial, _c, _k = _put_in(rows, [dict(c) for c in censuses], [dict(c) for c in mine], new)
            _prove(trial, [r for r in trial if _is_place(r) and of_track(r)], sheets, owner, track)
            agreed -= {str(r["label"]) for r in trial if _is_place(r) and of_track(r) and _p(r).get("tag_printed")}
        rows, censuses, put = _put_in(rows, censuses, mine, fresh, agreed)
        left += [{"page_id": str(r["page_id"]), "track": track, "mark": r["label"], "box": tuple(r["bbox"]),
                  "why": "the plans already show as many as the schedule says", "line": r["label"]} for r in fresh if not any(r is q for q in put)]
        _prove(rows, [r for r in rows if _is_place(r) and of_track(r)], sheets, owner, track)
        for pid, (st, tags, _g, _o, _a) in sheets.items():
            left += _in_print(st, pid, track, owner)
    return rows, censuses, left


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


def _prove(rows, places, sheets, owner, track) -> None:
    """payload.tag_printed on the rows of each mark whose count the stored print proves (plan_text_marks.prove). A reading that
    looked at the file for this itself has said what is proven, and its marks are left as it said."""
    from lib.plan_tag_words import note_against
    asked = {str(r["label"]) for r in places if _p(r).get("text_checked") or _p(r).get("tag_printed")}
    looked = any(_p(r).get("tag_printed") for r in places if not _p(r).get("from_print"))
    if looked:                                              # (one before it marked its rows: some proven, so all were looked at)
        asked |= {str(r["label"]) for r in places if not _p(r).get("from_print")}
    # a mark counted on a sheet whose print is not stored is not proven by the others
    asked |= {str(r["label"]) for r in places if str(r.get("page_id")) not in sheets}
    said: Dict[Any, Any] = {}
    for pid, (st, _t, _g, _o, _a) in sheets.items():
        reads = [(str(r["label"]), *_mid(r["bbox"]), tuple(map(float, r["bbox"]))) for r in places if str(r.get("page_id")) == pid]
        got = TM.Reads(reads)
        got.census = c = TM.census(reads, st, st.edge, owner)
        for t in TM._TOKEN.findall(" ".join(st.notes).upper()):
            c["bad"].setdefault(TM.plain_tag(t), "it is printed in a note")
        against = note_against([(n, 1.0, (0.0, 100.0 * i, 900.0, 100.0 * i + 1)) for i, n in enumerate(st.notes)], owner)
        if against and not c["blind"]:
            c["blind"] = f"a note on the sheet says of its equipment: {against[:80]}"
        said[pid] = got
    copies = [dict(r, payload=dict(_p(r))) for r in places if str(r["label"]) not in asked]
    TM.prove(copies, said)
    done = {(str(r.get("page_id")), r.get("ordinal"), str(r["label"])) for r in copies if r["payload"].get("tag_printed")}
    for i, r in enumerate(rows):
        if _is_place(r) and (track is None or _p(r).get("track") == track) and (str(r.get("page_id")), r.get("ordinal"), str(r["label"])) in done:
            rows[i] = dict(r, payload=dict(_p(r), tag_printed=True))


def _in_print(st: Stored, pid: str, track: Any, owner: Iterable[str]) -> List[Dict[str, Any]]:
    """the schedules' tags that stand in a line of print ("PROVIDE AC-7 AT ..."): no label to the count, each with its line"""
    out = []
    alone = {b for _t, b in TM.printed(st, math.inf)}
    for w in st.directed_word_boxes:
        b, text = tuple(w[1:5]), str(w[0]).upper()
        if b in alone or (b[0] + b[2]) / 2 > st.edge:
            continue
        got = [t for t in re.findall(r"(?<![A-Z0-9-])[A-Z]{1,6}-\d{1,3}[A-Z]?(?![A-Z0-9])", text) if t in owner]
        if len(got) == 1:
            out.append({"page_id": pid, "track": track, "mark": got[0], "box": b, "why": "it stands in a line of print",
                        "line": re.sub(re.escape(got[0]), letters(got[0]) + "-#", text)})
    return out
