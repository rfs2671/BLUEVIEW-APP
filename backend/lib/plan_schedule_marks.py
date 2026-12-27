"""The MARKS of a schedule: the closed set a drawing's tags are checked against.

    read_table(name, columns, rows)   one schedule record -> MarkRead
    merge_parts(reads)                a schedule split over two tables
    read_panels(words)                an elevation-style schedule sheet
    qty_crosscheck(qty, counted)      a schedule's own QTY beside the count

WHY THIS EXISTS. lib.plan_symbols.closed_set_from_schedule takes the closed
set from the one column whose printed header is a bare MARK / TAG / TYPE /
SYMBOL / DESIGNATION / UNIT / ITEM. The reader was built around one building
(588 Boyland). On other offices' sets a door, window or equipment schedule is
drawn another way - a header TAG NO or DESIG., an NO. column that holds
labels, a first column with no header at all, tags across the top of a
transposed table, one schedule printed as two tables, tag bubbles above
elevation panels - and every one of them was refused with "no identifier
column", so no tag of it could be counted.

WHAT COUNTS AS A MARK. Nothing is guessed from a picture and nothing from a
single cell. A reading is accepted only when

  1. the marks are DISTINCT, SHORT LABELS (W1, D-12, PTAC-7, FE2, S30): one
     to four letters, an optional dash, one to three digits, an optional
     letter. A cell that is a phrase, a list ("TX-1, 2, 3") or a measurement
     is not a label, and one such cell refuses the column - a closed set with
     a hole in it is not closed;
  2. the column is named by its header, or has NO header and is the schedule's
     first column (the way an unheaded mark column is drawn), or is the header
     row of a transposed table whose first column holds attribute names; a
     column of codes is never taken for marks from its cells alone;
  3. a mark with no letter (door 101, 102 by room) is NUMERIC. Bare numbers
     are also dimensions, room numbers and quantities, so a numeric mark is
     accepted by the caller only on the proof of its drawn tag symbol
     (lib.plan_openings.prove_marks), never from the schedule alone.

A schedule that stays unreadable keeps a NAMED refusal that says what was
found and what is missing (`why_not`), not a bare "no identifier column".

A SCHEDULE'S QTY COLUMN IS A CROSS-CHECK, NEVER THE COUNT. `qty` is read
beside the marks and compared with what the plans show (qty_crosscheck); a
disagreement is reported and nothing is settled by it.

Pure: no database, no PDF, no model.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from lib.plan_records import column_role

# ── what a mark looks like ───────────────────────────────────────────────────

#: a lettered mark: W1, D-12, PTAC-7, FE2, EF-1A, S30, A, WH-1. The letters
#: are one to four, the digits (when any) one to three; ONE optional trailing
#: letter. A bare letter (A..G) is allowed - interior doors are lettered on
#: 588 - and is NOT numeric.
LABEL = re.compile(r"^[A-Z]{1,4}(?:\s?[-.]?\s?\d{1,3}[A-Z]?)?$")
#: a numeric mark: 101, 12, 204A, and the doors of one room by its number: 101-1, 301-A (never a size: 3-0, 12-6)
NUMERIC = re.compile(r"^(?:\d{1,4}[A-Z]?|\d{3,4}-(?:\d{1,2}|[A-Z]))$")

#: ONE unit of several parts, as a window schedule lists it: W5-2/W6, W6-W5-W6. Every part is a lettered mark, so a list
#: ("1/2"), a size and a date are none. Read from a mark column only (lib.plan_schedule_any.code_of): on a plan the
#: letters mean this unit only when a schedule lists it.
_PART_MARK = r"[A-Z]{1,2}\d{1,3}(?:-\d{1,2})?"
COMPOSITE = re.compile(rf"^(?:{_PART_MARK}(?:\s?[-/+]\s?{_PART_MARK})+|[A-Z]{{1,2}}\d{{1,3}}-\d{{1,2}})$")

#: header words that name a MARK column beyond column_role's bare words. The
#: whole header is matched (after the unit/footnote noise is stripped).
_MARK_HEADER = re.compile(
    r"^(?:(?:door|window|equip(?:ment)?|fixture|unit|item|frame|opening|louver|"
    r"panel|plumbing|pump|fan|heater)\s+)?"
    r"(?:tag(?:\s*(?:no|number|#|id))?|mark(?:\s*(?:no|number|#))?|mk|desig(?:nation)?|abbr(?:ev(?:iation)?)?|"
    r"symbol|type|id|ref(?:erence)?|no|number|#)\.?(?:\s*\(.*\))?$", re.I)
#: a header that says the column counts things, not names them
_QTY_HEADER = re.compile(r"^(?:qty|quantity|count|total|no\.?\s*req'?d|req'?d|#\s*of\b.*)\.?$", re.I)
#: a header that is plainly something else
_NOT_MARK = re.compile(r"(?:^|\s)(?:location|room|area|size|width|height|material|finish|"
                       r"remarks?|notes?|description|manuf|model|cfm|btu|hp|volt|amp|kw|"
                       r"weight|service|serving|rating|hardware|glass|frame|u-?value)\b", re.I)

#: first-column words of a TRANSPOSED table (attributes down the side)
_ATTRIBUTE = re.compile(
    r"^(?:size|width|height|w|h|type|material|frame|rating|fire\s*rating|hardware|finish|"
    r"glazing|glass|u-?value|remarks?|notes?|location|model|manufacturer|mfr|qty|quantity|"
    r"cfm|capacity|description|operation|swing|thickness|head|jamb|sill|threshold|"
    r"detail|elevation|plan|section|color|colour|weight|voltage|power|service)\b", re.I)

#: "(CONT.)", "CONT'D", "(CONTINUED)", "(2 OF 2)", "- PART 2", "SHEET 2"
_PART = re.compile(r"\s*[-(,]?\s*(?:\(?\s*(?:cont(?:inued|'d|\.|d)?|\d+\s+of\s+\d+|part\s+\d+|"
                   r"sheet\s+\d+|page\s+\d+)\s*\)?)\s*\)?\s*$", re.I)


def _clean(v: Any) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip()


def norm_label(v: Any) -> str:
    """A mark as the plans print it: upper case, one space at most, the space
    between letters and digits dropped ("S 30" is S30) - never a different
    letter or digit."""
    s = _clean(v).upper()
    s = re.sub(r"^([A-Z]{1,4})\s+(\d)", r"\1\2", s)
    return s


def is_label(v: Any) -> bool:
    s = norm_label(v)
    return bool(s) and bool(LABEL.match(s)) and len(s) <= 8


#: what a door or window schedule writes beside a mark in the mark's own cell ("D-1 entr.", "D3 (E)", "W2 *"): a CLOSED list.
#: Anything else in the cell leaves it as it is printed, so a set of marks is never closed over a word nobody listed here.
_REMARK = re.compile(r"^([A-Z]{1,4}\s?[-.]?\s?\d{1,3}[A-Z]?)\s*(?:\(\s*(?:E|N|EXIST\.?|EXISTING|NEW)\s*\)|\*{1,3}|"
                     r"(?<=\s)\(?(?:ENTR\.?|ENTRY|ENTRANCE|EXT\.?|EXTERIOR|INT\.?|INTERIOR|PAIR|PR\.?)\)?)$")


def without_remarks(columns: Sequence[Any], rows: Sequence[Sequence[Any]]) -> List[List[Any]]:
    """`rows` with the remark taken off each mark in the mark column. A column is changed only when the marks stay as distinct
    as they were printed ("D1" and "D1 (E)" in one column are two rows, so that column is left as it is)."""
    out = [list(r or []) for r in rows or []]
    for i, (c, h) in enumerate(zip(columns or [], _headers(columns))):
        role = c.get("role") if isinstance(c, dict) and c.get("role") is not None else column_role(h)
        if role != "identifier" and (not h or _NOT_MARK.search(h) or _QTY_HEADER.match(h)
                                     or not _MARK_HEADER.match(re.sub(r"[:*]+$", "", h))):
            continue
        cells = [norm_label(r[i]) if i < len(r) else "" for r in out]
        bare = [m.group(1).strip() if (m := _REMARK.match(s)) else s for s in cells]
        if bare == cells or len({b for b in bare if b}) != len({s for s in cells if s}):
            continue
        # a column is cleaned whole or not at all: with one cell still holding a word that is not known ("D1 (FPSC)"), the cleaned
        # marks would be read as the whole list and D1 left out of it unsaid. As printed, the reader of every form takes it.
        if any(b and not is_label(b) and not is_numeric(b) for b in bare):
            continue
        for r, s, b in zip(out, cells, bare):
            if s != b:
                r[i] = b
    return out


def is_numeric(v: Any) -> bool:
    return bool(NUMERIC.match(norm_label(v))) and not is_label(v)


def base_name(name: str) -> str:
    """The schedule's name without a continuation marker."""
    n = _clean(name)
    while True:
        m = _PART.sub("", n).strip(" -,")
        if m == n:
            return n.upper()
        n = m


def is_composite(v: Any) -> bool:
    """One unit of several parts. "W1-W4" is not one: it may be the four marks W1 to W4, and nothing says which."""
    s = _clean(v).upper()
    m = re.fullmatch(r"([A-Z]{1,2})(\d{1,3})\s?-\s?([A-Z]{1,2})(\d{1,3})", s)
    return bool(COMPOSITE.match(s)) and not (m and m.group(1) == m.group(3) and int(m.group(4)) > int(m.group(2)))


def is_part(name: str) -> bool:
    return base_name(name) != _clean(name).upper()


# ── the result ───────────────────────────────────────────────────────────────

class MarkRead(dict):
    """{"marks": [...], "numeric": [marks that are bare numbers], "qty": {mark: int},
    "form": str, "column": int | None, "why_not": str | None, "found": str}.

    `form` says HOW the marks were read: "header" (a column headed with a
    bare MARK/TAG/..., the original reading, lib.plan_symbols), "header_variant"
    (TAG NO, DESIG., an NO. column of labels), "unheaded_first_column",
    "transposed", "panels" (elevation-style heads), "parts" (a schedule split
    over tables). `why_not` is set exactly when `marks` is empty."""


def _refuse(found: str, missing: str) -> MarkRead:
    return MarkRead(marks=[], numeric=[], qty={}, form=None, column=None,
                    why_not=f"{found}; {missing}", found=found)


def _headers(columns: Sequence[Any]) -> List[str]:
    return [_clean(c.get("header") if isinstance(c, dict) else c) for c in columns or []]


def _qty_column(headers: Sequence[str], roles: Sequence[Optional[str]]) -> Optional[int]:
    for i, (h, r) in enumerate(zip(headers, roles)):
        if (r == "quantity" and not re.match(r"(?i)^(no\.?|number)$", h)) or _QTY_HEADER.match(h):
            return i
    return None


def _qty(rows: Sequence[Sequence[Any]], marks_at: Dict[str, int], col: Optional[int]) -> Dict[str, int]:
    out: Dict[str, int] = {}
    if col is None:
        return out
    for mark, ri in marks_at.items():
        row = rows[ri]
        if col < len(row):
            s = _clean(row[col])
            if re.fullmatch(r"\d{1,4}", s):
                out[mark] = int(s)
    return out


def _take_column(rows: Sequence[Sequence[Any]], col: int, *, header_is_blank: bool
                 ) -> Tuple[List[str], Dict[str, int], Optional[str]]:
    """(marks, mark -> its row, why_not) from one column. Blank cells are
    skipped (a merged sub-header row has them); any other cell that is not a
    label refuses the column, as a duplicate does."""
    marks: List[str] = []
    at: Dict[str, int] = {}
    bad: List[str] = []
    for i, row in enumerate(rows):
        if col >= len(row):
            continue
        raw = _clean(row[col])
        if not raw:
            continue
        s = norm_label(raw)
        if is_label(s) or is_numeric(s):
            if s in at:
                return [], {}, f"{s} is listed twice in the column"
            marks.append(s)
            at[s] = i
        else:
            bad.append(raw[:30])
    if bad:
        # a sub-header or note row inside an unheaded column is tolerated only
        # when almost everything else is a mark; one prose cell among many
        # marks still leaves the set open (it may be a mark the shape rejects)
        return [], {}, "the column also holds " + ", ".join(repr(b) for b in bad[:3])
    return marks, at, None


# ── forms of a schedule table ────────────────────────────────────────────────

#: A TABLE THAT IS NOT A SCHEDULE OF MARKED THINGS. The forms below INFER
#: marks from cells (the original reading never did), so they are tried only on
#: a schedule that could list marked equipment or openings: not a code table
#: (occupancy classes M, B, R-2 head TABLE 504.3), a legend, an abbreviation
#: list or a notes block, and not a light-fixture list (lib.plan_light_fixtures
#: counts those with its own proof - reading them here would count them twice).
#: A schedule whose cells were OCR'd is not inferred from either: one wrong
#: letter makes a different mark.
_NOT_A_MARK_SCHEDULE = re.compile(
    r"\b(?:table|legend|abbreviations?|notes?|symbols?\s+list|code|calculations?|"
    r"light(?:ing)?\s+fixtures?|fixtures?\s+schedule|luminaires?)\b", re.I)
_OCR_TIERS = ("ocr_grid_cell", "ocr")


#: The names a SHEET'S OWN FRAME is read as a "schedule" under: a title-block field (ADDRESS, DRAWN BY, DRAWING NO,
#: a DOB/DOE job number, SCALE), a revision table (REV, REVISION, DESCRIPTION, DATE), the drawing list and a
#: list of abbreviations. None of them lists equipment or openings, whatever its cells hold.
_TITLE_BLOCK_NAME = re.compile(
    r"^(?:address|drawn by|design(?:ed)? by|checked by|approved by|drawing (?:no|number|title|list)|sheet (?:no|number|title)|"
    r"project (?:no|number|name)|(?:[a-z.]+ )?job (?:no|number)|d\.?o\.?b\.? ?bscan|scale|date|rev|revisions?|description|"
    r"table|(?:general )?abbreviations?)\.?$", re.I)
#: a table whose every column heading is one of these is a revision block
_REVISION_HEADERS = {"REV", "REV.", "REVISION", "REVISIONS", "DESCRIPTION", "DATE", "BY", "NO", "NO.", "#", "DRAWN BY",
                     "DESIGN BY", "CHECKED BY", "APPROVED"}


def is_title_block_table(name: str, columns: Sequence[Any] = ()) -> bool:
    """True for a table that is a sheet's title block, revision block or drawing list, not a schedule."""
    if _TITLE_BLOCK_NAME.match(_clean(name)):
        return True
    heads = [h.upper() for h in _headers(columns) if h]
    # (two of its columns can be ruled as one: "REV. DATE" | "DESCRIPTION")
    return len(heads) >= 2 and all(h in _REVISION_HEADERS or all(w in _REVISION_HEADERS for w in h.split()) for h in heads)


def may_infer(name: str, tier: Optional[str]) -> Optional[str]:
    """None when the marks of this schedule may be inferred from its cells,
    else the reason they may not."""
    if tier and str(tier).startswith(_OCR_TIERS):
        return f"its cells were OCR'd ({tier}), so marks are not inferred from them"
    m = _NOT_A_MARK_SCHEDULE.search(_clean(name))
    if m:
        return f"{_clean(name)!r} is not a schedule of marked equipment or openings ({m.group(0).lower()})"
    return None



def read_table(name: str, columns: Sequence[Any], rows: Sequence[Sequence[Any]],
               *, numeric_ok: bool = False) -> MarkRead:
    """The marks of one schedule record, in the forms offices draw them.

    ORIGINAL FORM FIRST: a column whose stored role (or printed header, by
    plan_records.column_role) is `identifier` gives the closed set exactly as
    lib.plan_symbols.closed_set_from_schedule always did - this function only
    adds forms where that returns nothing, so no schedule read today reads
    differently. Callers use `read_table` for the fallback.

    `numeric_ok` lets bare-number marks through (a door schedule by room
    number); the caller must then prove each by its drawn tag symbol. Only the
    door and window reader passes it, and only it reads a mark column by what
    it holds (lib.plan_schedule_any): two qualifying columns are both named
    and neither is taken."""
    from lib import plan_schedule_any as psa
    opening = numeric_ok and bool(psa.kind_of(name))
    if opening:
        why = psa.refused_reason(columns)
        if why:
            return _refuse(why, "not counted")
        cands = psa.mark_columns(columns, rows)
        lost = psa.lost_mark_column(columns, rows)
        if lost:
            return _refuse(f"its {lost!r} column cannot be read whole, and no other column is taken for the marks",
                           "not counted")
        if len(cands) > 1:
            got = _refuse(psa.ask_reason(cands), "neither is taken")
            got["ask"] = [c["header"] for c in cands]
            return got
        if cands:                   # the one column that qualifies: never a neighbour of it
            more = psa.read_entries(name, columns, rows)
            if more["entries"]:
                marks = [e["mark"] for e in more["entries"]]
                heads = _headers(columns)
                col = _qty_column(heads, [column_role(h) for h in heads])
                return MarkRead(marks=marks, numeric=[m for m in marks if is_numeric(m)],
                                qty=_qty([list(r or []) for r in rows],
                                         dict(zip(cands[0]["marks"], cands[0]["rows"])), col),
                                form=("header_variant" if _MARK_HEADER.match(cands[0]["header"]) and not any(cands[0]["notes"])
                                      else "by_content"), column=cands[0]["column"], why_not=None,
                                entries=more["entries"],
                                found=f"{len(marks)} marks read {more['layout']} the table")
    headers = _headers(columns)
    rows = [list(r or []) for r in rows or []]
    roles = [(c.get("role") if isinstance(c, dict) and c.get("role") is not None
              else column_role(h)) for c, h in zip(columns or [], headers)]
    if not headers and not rows:
        return _refuse("the schedule has no readable cells", "nothing to take marks from")

    # 1. a column headed with a mark word column_role does not know (TAG NO,
    #    DESIG., MARK NO., DOOR NO.), the first of them
    tried: List[str] = []
    for i, h in enumerate(headers):
        if not h or _NOT_MARK.search(h) or _QTY_HEADER.match(h):
            continue
        if not _MARK_HEADER.match(re.sub(r"[:*]+$", "", h)):
            continue
        marks, at, why = _take_column(rows, i, header_is_blank=False)
        if why or not marks:
            tried.append(f"column {h!r}: {why or 'no cells'}")
            continue
        numeric = [m for m in marks if is_numeric(m)]
        if numeric and not numeric_ok:
            tried.append(f"column {h!r} holds bare numbers ({', '.join(numeric[:4])}), "
                         f"which are also dimensions and room numbers")
            continue
        if re.fullmatch(r"(?i)no\.?|number|#", re.sub(r"[:*]+$", "", h)) and numeric:
            # NO. over numbers is a count column, not a mark column
            tried.append(f"column {h!r} holds numbers: a count, not marks")
            continue
        return MarkRead(marks=marks, numeric=numeric, qty=_qty(rows, at, _qty_column(headers, roles)),
                        form="header_variant", column=i, why_not=None,
                        found=f"{len(marks)} marks under {h!r}")

    # 2. an unheaded first column: the header cell over it is blank, prose
    #    (a merged header the reader could not split), or is itself a mark
    #    (the table's first line was taken for the header)
    if headers and rows:
        head0 = headers[0]
        head_mark = bool(head0) and is_label(head0) and any(ch.isdigit() for ch in head0)
        never = opening and bool(psa._NEVER.search(head0))
        unheaded = not never and (not head0 or head_mark or len(head0) > 20
                    or not (_MARK_HEADER.match(head0) or _NOT_MARK.search(head0)
                            or column_role(head0)))
        lead = [norm_label(r[0]) for r in rows if r and _clean(r[0])]
        if unheaded and lead:
            marks, at, why = _take_column(rows, 0, header_is_blank=True)
            if why:
                tried.append(f"the first column (no mark header): {why}")
            elif head0 and not head_mark and len(marks) < 2:
                tried.append("the first column holds fewer than two marks")
            else:
                at = dict(at)
                if head_mark and norm_label(head0) not in at:
                    marks = [norm_label(head0)] + marks
                    at[norm_label(head0)] = -1
                numeric = [m for m in marks if is_numeric(m)]
                if len(marks) < 2:
                    tried.append("the first column holds fewer than two marks")
                elif numeric and not numeric_ok:
                    tried.append(f"the unheaded first column holds bare numbers "
                                 f"({', '.join(numeric[:4])})")
                else:
                    return MarkRead(marks=marks, numeric=numeric,
                                    qty=_qty(rows, {m: i for m, i in at.items() if i >= 0},
                                             _qty_column(headers, roles)),
                                    form="unheaded_first_column", column=0, why_not=None,
                                    found=f"{len(marks)} marks in the first column, "
                                          f"which has no mark header")

    # 3. a transposed table: marks across the top, attributes down the side
    tr = _transposed(headers, rows, roles)
    if tr is not None:
        if isinstance(tr, str):
            tried.append(tr)
        else:
            return tr
    # 4. a door or window schedule, by what its columns hold: a note after the
    #    code, a heading of another office, marks across a row under drawings
    if opening:
        more = psa.read_entries(name, columns, rows)
        if more["entries"]:
            marks = [e["mark"] for e in more["entries"]]
            return MarkRead(marks=marks, numeric=[m for m in marks if is_numeric(m)],
                            qty={}, form="by_content", column=None, why_not=None,
                            entries=more["entries"],
                            found=f"{len(marks)} marks read {more['layout']} the table")
        tried.append(more["why_not"])
    found = "; ".join(tried) if tried else (
        f"{len(headers)} columns ({', '.join(repr(h) for h in headers[:5] if h) or 'none headed'}) "
        f"and {len(rows)} rows, no column of marks")
    return _refuse(found, "no column headed MARK / TAG / TYPE / NO. / SYMBOL / DESIG. holds a "
                          "closed set of distinct short labels, the first column is not an "
                          "unheaded column of labels, and no header row of labels sits over "
                          "attribute names")


def _transposed(headers: Sequence[str], rows: Sequence[Sequence[Any]],
                roles: Sequence[Optional[str]]):
    """MarkRead / a reason string / None. Tags across the header row, the
    first column naming attributes (WIDTH, HEIGHT, RATING ...)."""
    cells = [(i, h) for i, h in enumerate(headers) if i > 0 and h]
    labels = [(i, norm_label(h)) for i, h in cells if is_label(h) or is_numeric(h)]
    if len(labels) < 3 or len(labels) < 0.8 * len(cells):
        return None
    side = [_clean(r[0]) for r in rows if r and _clean(r[0])]
    if not side:
        return None
    attr = sum(bool(_ATTRIBUTE.match(s)) for s in side)
    if attr < max(2, 0.6 * len(side)):
        return (f"the header row holds {len(labels)} labels but the first column "
                f"({', '.join(repr(s[:16]) for s in side[:3])}) does not name attributes")
    marks = [m for _i, m in labels]
    if len(set(marks)) != len(marks):
        return "a mark is repeated across the header row"
    numeric = [m for m in marks if is_numeric(m)]
    qty: Dict[str, int] = {}
    for r in rows:
        if r and re.match(r"(?i)^(qty|quantity|count)\.?$", _clean(r[0])):
            for i, m in labels:
                if i < len(r) and re.fullmatch(r"\d{1,4}", _clean(r[i])):
                    qty[m] = int(_clean(r[i]))
    return MarkRead(marks=marks, numeric=numeric, qty=qty, form="transposed", column=None,
                    why_not=None, found=f"{len(marks)} marks across the top of a transposed table")


# ── a schedule split over two tables ─────────────────────────────────────────

def merge_parts(reads: Sequence[Tuple[str, MarkRead]]) -> MarkRead:
    """One schedule printed as several tables (the name says CONT.): the
    union of the parts' marks, accepted only when every part read and no mark
    is listed in two parts. `reads` is [(part's printed name, MarkRead)]."""
    ok = [(n, r) for n, r in reads if r.get("marks")]
    bad = [(n, r) for n, r in reads if not r.get("marks")]
    if not ok:
        return _refuse("; ".join(f"{n}: {r.get('why_not')}" for n, r in reads) or "no part read",
                       "no part of the schedule gave a closed set")
    if bad:
        return _refuse(f"{len(ok)} of {len(reads)} parts read; unread: "
                       + "; ".join(f"{n}: {r.get('why_not')}" for n, r in bad),
                       "a part that cannot be read leaves the closed set open")
    seen: Dict[str, str] = {}
    marks: List[str] = []
    qty: Dict[str, int] = {}
    for n, r in ok:
        for m in r["marks"]:
            if m in seen:
                return _refuse(f"{m} is listed in both {seen[m]!r} and {n!r}",
                               "a mark listed twice cannot be told apart")
            seen[m] = n
            marks.append(m)
        qty.update(r.get("qty") or {})
    return MarkRead(marks=marks, numeric=[m for m in marks if is_numeric(m)], qty=qty,
                    form="parts", column=None, why_not=None,
                    found=f"{len(marks)} marks over {len(ok)} tables")


# ── an elevation-style schedule sheet ────────────────────────────────────────

#: a panel's strip word, printed up the side of every elevation panel
_STRIP = "TAG"
#: how far (points) a mark may sit from its panel's TAG strip
PANEL_REACH_PT = 120.0


def read_panels(words: Sequence[Tuple[str, float, float, float, float, str]]) -> MarkRead:
    """The marks of an ELEVATION-STYLE schedule sheet, read off its text.

    One panel is drawn per type: an elevation, a plan and a vertical strip
    "ELEVATION <mark> TAG PLAN NOTES". The mark is printed in the panel's tag
    bubble (twice - above the elevation and on the plan), so the sheet itself
    carries a closed set: the label-shaped words printed within PANEL_REACH_PT
    of a TAG strip, and the count of distinct such labels must EQUAL the count
    of strips (one mark per panel). More or fewer is not a closed set and is
    refused.

    `words` are lib.plan_page.PlanPage.directed_word_boxes: (text, x0, top,
    x1, bottom, direction)."""
    strips = [w for w in words if w[0].upper() == _STRIP and w[5] in ("btt", "ttb")]
    if not strips:
        from lib import plan_schedule_any as psa
        got = psa.read_captioned_panels(words)      # panels captioned "UNIT SIZE" instead of a TAG strip
        if got is not None and got["marks"]:
            return MarkRead(marks=got["marks"], numeric=[], qty={}, kinds=got["kinds"], entries=got["entries"],
                            form="panels_text", column=None, why_not=None,
                            found=f"{len(got['marks'])} panels, one mark each")
        if got is not None:
            return _refuse(got["why_not"], "one mark per panel is needed for a closed set")
        return _refuse("no panel strip (a vertical word TAG) on the sheet",
                       "an elevation-style schedule prints one on every panel")
    near: Dict[str, List[Tuple[float, float]]] = {}
    for w in words:
        if w[5] != "ltr" or not is_label(w[0]) or not any(ch.isdigit() for ch in w[0]):
            continue
        cx, cy = (w[1] + w[3]) / 2, (w[2] + w[4]) / 2
        d = min(((cx - (s[1] + s[3]) / 2) ** 2 + (cy - (s[2] + s[4]) / 2) ** 2) ** 0.5 for s in strips)
        if d <= PANEL_REACH_PT:
            near.setdefault(norm_label(w[0]), []).append((cx, cy))
    marks = sorted(near)
    if len(marks) != len(strips):
        return _refuse(f"{len(strips)} panel strips but {len(marks)} distinct marks printed "
                       f"beside them ({', '.join(marks[:8])})",
                       "one mark per panel is needed for a closed set")
    # DOOR OR WINDOW: the panel's own heading (printed just above its elevation
    # bubble) says it; failing that the sheet's band title, only when that is the
    # nearest title and says DOOR or WINDOW. Anything else is not guessed.
    heads = [w for w in words if w[5] == "ltr" and w[0].upper() in _KIND_WORDS]
    bands = [w for w in words if w[5] in ("btt", "ttb")
             and w[0].upper() in tuple(_KIND_WORDS) + ("FENESTRATION", "OPENING", "OPENINGS")]
    kinds: Dict[str, Optional[str]] = {}
    for m in marks:
        x, y = min(near[m], key=lambda p: p[1])          # the elevation bubble: the top one
        got = {_KIND_WORDS[h[0].upper()] for h in heads
               if 0 < y - (h[2] + h[4]) / 2 <= 30 and abs((h[1] + h[3]) / 2 - x) <= 90}
        if len(got) == 1:
            kinds[m] = got.pop()
            continue
        kinds[m] = None
        if not got and bands:
            near_band = min(bands, key=lambda b: abs((b[2] + b[4]) / 2 - y))
            if near_band[0].upper() in _KIND_WORDS:
                kinds[m] = _KIND_WORDS[near_band[0].upper()]
    return MarkRead(marks=marks, numeric=[m for m in marks if is_numeric(m)], qty={}, kinds=kinds,
                    form="panels_text", column=None, why_not=None,
                    found=f"{len(marks)} panels, one mark each")


#: heading words that say what a panel is
_KIND_WORDS = {"WINDOW": "window", "WINDOWS": "window", "DOOR": "door", "DOORS": "door"}


# ── the QTY cross-check ──────────────────────────────────────────────────────

def qty_crosscheck(qty: Dict[str, int], counted: Dict[str, int]) -> Dict[str, Any]:
    """{"agree": [...], "disagree": [{"mark", "schedule", "plans"}], "no_qty": [...]}.

    The schedule's QTY is a cross-check and never the count: a disagreement
    is REPORTED, and neither number replaces the other."""
    agree, disagree, no_qty = [], [], []
    for m in sorted(set(qty) | set(counted)):
        if m not in qty:
            no_qty.append(m)
        elif qty[m] == counted.get(m, 0):
            agree.append(m)
        else:
            disagree.append({"mark": m, "schedule": qty[m], "plans": counted.get(m, 0)})
    return {"agree": agree, "disagree": disagree, "no_qty": no_qty}


# ── a cell that lists several marks ──────────────────────────────────────────

_FULL = re.compile(r"^([A-Z]{1,4})([-.]?)(\d{1,3}[A-Z]?)$")
_BARE = re.compile(r"^\d{1,3}[A-Z]?$")


def expand_list(cell: str) -> Optional[List[str]]:
    """The marks one cell lists: "TX-1, 2, 3, 7, KX-1, 2" -> TX-1 TX-2 TX-3 TX-7
    KX-1 KX-2. A bare number takes the prefix of the full mark before it.
    None when anything in the cell is not a mark or a bare number after one -
    a list that cannot be expanded cleanly is not a closed set."""
    s = _clean(cell).upper()
    if not re.search(r"[,&\s]", s):
        return None
    out: List[str] = []
    prefix: Optional[Tuple[str, str]] = None
    for t in [x for x in re.split(r"[,&\s]+", s) if x and x != "AND"]:
        m = _FULL.match(t)
        if m:
            prefix = (m.group(1), m.group(2))
            out.append(t)
        elif _BARE.match(t) and prefix:
            out.append(prefix[0] + prefix[1] + t)
        else:
            return None
    return out if len(out) >= 2 and len(set(out)) == len(out) else None


def expand_tags(tags: Sequence[str]) -> List[str]:
    """`tags` with every list-shaped entry replaced by the marks it lists.
    Entries that are not lists (or cannot be expanded) are left as they
    were; order is kept and a mark appears once."""
    out: List[str] = []
    for t in tags:
        got = expand_list(t) or [t]
        for x in got:
            if x not in out:
                out.append(x)
    return out
