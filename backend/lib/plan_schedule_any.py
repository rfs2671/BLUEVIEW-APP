"""A DOOR OR WINDOW SCHEDULE DRAWN ANY OFFICE'S WAY.

    mark_columns(columns, rows)          the columns that QUALIFY as the mark column, by what they HOLD
    read_entries(name, columns, rows)    one record -> entries (mark, kind, width, height, type, rating)
    expand_schedules(schedules)          the records lib.plan_openings.families() takes, normalised

A column qualifies when its cells are short codes, distinct, one on every row, near the left edge or under a
heading that names marks. A code may carry a note from a closed list ("D-1 entr."). Two qualifying columns are
both named and neither is chosen. A value a row does not give stays None. Nothing is read from a picture here.

Pure: no database, no PDF, no model.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from lib import plan_schedule_marks as psm

#: headings that name a mark column
_STRONG = re.compile(
    r"^(?:(?:door|window|opening|unit|item)\s+)?(?:tag|mark|mk|desig(?:nation)?|symbol|no|number|#)\.?"
    r"(?:\s*(?:no|number|#)\.?)?$|^(?:door|window)$", re.I)
#: headings that sometimes name marks and sometimes a kind of thing: their codes need a digit or one letter
_WEAK = re.compile(r"^(?:(?:door|window)\s+)?(?:type|id|key|ref(?:erence)?)\.?(?:\s*(?:mark|no\.?|#))?$", re.I)
#: a heading whose column is never the marks, whatever it holds
_NEVER = re.compile(r"(?:^|\s|\.)(?:head|jamb|sill|saddle|detail|details|set|group|sheet|dwg|drawing|keynote|page|"
                    r"qty|quantity|count|total)\b", re.I)
_BARE_NO = re.compile(r"^(?:no|number|#)\.?$", re.I)
#: the notes a mark cell may carry after its code. Closed: anything else leaves the column unread.
_NOTE = r"(?:ENTR|ENTRY|ENTRANCE|ENT|TYP|FPSC|EXT|INT)\.?|\*{1,3}"
_CELL = re.compile(rf"^(?P<code>.+?)(?:\s*\(?(?P<note>{_NOTE})\)?)?$")
_BLANKS = {"", "-", "--", "—", "–", "N/A", "NA", "."}

#: row labels of a table whose marks run ACROSS
_MARK_ROW = re.compile(r"^(?:designation|mark|tag|symbol|(?:door|window)\s*(?:no\.?|number|#|mark|tag))$", re.I)

_HEADING = re.compile(r"^(?:size.*|width|height|type|description|remarks?|notes?|location|qty|quantity|model|"
                      r"material|finish|frame|rating|fire rating)$", re.I)

_SCHEDULE_WORD = re.compile(r"\bschedule\b", re.I)


def _clean(v: Any) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip()


#: a long dash, a dash that does not break and a soft one, between the feet and the inches or before a figure
_LONG_DASH = re.compile(r"(?<=[\d'\u2019\u2032\u00b4)])(\s*)[\u00ad\u2010-\u2015\u2212\ufe58\ufe63\uff0d](?=\s*[\d\u00bc-\u00be\u2150-\u215e])")
_ONE_SIGN = re.compile(r"(\d)?\s*-?\s*([\u00bc-\u00be\u2150-\u215e])")


def typed(text: Any) -> str:
    """A text whose lengths are written as on a keyboard: 2'\u20136" is 2'-6", 32\u00bd" is 32 1/2". Nothing else changes."""
    s = _LONG_DASH.sub(lambda m: m.group(1) + "-", str(text or "")).replace("\u00b4", "'")
    return _ONE_SIGN.sub(lambda m: (m.group(1) + " " if m.group(1) else "") + unicodedata.normalize("NFKC", m.group(2)).replace("\u2044", "/"), s)


def _head(v: Any) -> str:
    h = _clean(v.get("header") if isinstance(v, dict) else v)
    return re.sub(r"\s*[:*]+$", "", h)


_HEADING_WORD = re.compile(r"^(?:SIZE|SIZES|TYPE|TYP|WIDTH|HEIGHT|HGT|WD|HT|QTY|MARK|TAG|NO|FRAME|DOOR|WINDOW|NOTE|NOTES|"
                           r"ROOM|FIRE|RATING|SET|HEAD|JAMB|SILL|GLASS|MAT|MATL|FINISH|MODEL|UNIT)\.?$")


def code_of(cell: Any) -> Optional[Tuple[str, str]]:
    """(mark, note) when the cell is one short code, alone or followed by a listed note; else None."""
    s = _clean(cell).upper()
    if not s or _HEADING_WORD.match(s):              # a heading word is never a mark
        return None
    m = _CELL.match(s)
    if not m:
        return None
    code = psm.norm_label(m.group("code"))
    if psm.is_composite(code):                      # (W5-2/W6 is one unit: its spaces are not part of the mark)
        code = re.sub(r"\s+", "", code)
    elif not (psm.is_label(code) or psm.is_numeric(code)):
        return None
    return code, (m.group("note") or "").strip()


#: a row that only names the part of the building the rows under it belong to
_SECTION = re.compile(
    r"(?i)^(?:(?:building|bldg\.?|tower|floor|level|wing)\s+[\w\-]{1,6}|(?:\d+(?:st|nd|rd|th)|first|second|third|typical)\s+floor|"
    r"cellar|basement|roof|bulkhead|interior|exterior)(?:\s+(?:doors?|windows?))?\s*:?$")


def _is_note_row(cells: Sequence[str]) -> bool:
    """A title or note line across the table: one non-blank cell that is plainly words. A lone short cell is
    NOT skipped - it may be a row that gives only its mark, or a range of marks."""
    live = [c for c in cells if c]
    if len(live) != 1:
        return False
    s = live[0]
    if _SECTION.match(s):
        return True
    return bool(re.search(r"(?i)^\s*(?:general\s+)?notes?\b|\bschedule\b", s)) or \
        (len(s.split()) >= 5 and code_of(s) is None)


def _body(headers: Sequence[str], rows: Sequence[Sequence[Any]]) -> List[Tuple[int, List[str], Optional[str]]]:
    """[(row index, cells, sub-title above it)] - blank lines, note lines and repeated heading lines left out.
    The sub-title is the last line naming a schedule ("WINDOW SCHEDULE" inside a stacked table)."""
    out: List[Tuple[int, List[str], Optional[str]]] = []
    sub: Optional[str] = None
    up = [h.upper() for h in headers]
    for i, row in enumerate(rows or []):
        cells = [_clean(c) for c in row or []]
        if not any(cells):
            continue
        if _is_note_row(cells):
            live = next(c for c in cells if c)
            if _SCHEDULE_WORD.search(live):
                sub = live
            continue
        same = sum(1 for c, h in zip(cells, up) if c and c.upper() == h)
        heads = sum(1 for c in cells if c and (_STRONG.match(c) or re.match(r"(?i)^(size.*|width|height|type)$", c)))
        if (same >= 2 or heads >= 2) and not (cells[0] and code_of(cells[0]) and not _STRONG.match(cells[0])):
            continue
        out.append((i, cells, sub))
    return out


def mark_columns(columns: Sequence[Any], rows: Sequence[Sequence[Any]]) -> List[Dict[str, Any]]:
    """Every column that qualifies as the mark column: {"column", "header", "marks", "notes", "rows"}."""
    headers = [_head(c) for c in columns or []]
    body = _body(headers, rows)
    if not body:
        return []
    out: List[Dict[str, Any]] = []
    for i, h in enumerate(headers):
        strong, weak = bool(h and _STRONG.match(h)), bool(h and _WEAK.match(h))
        if h and not (strong or weak) and (psm._NOT_MARK.search(h) or psm._QTY_HEADER.match(h) or _NEVER.search(h)):
            continue
        left = i == 0 or (i == 1 and all(not (len(c) > 0 and c[0]) for _n, c, _s in body))
        if not (strong or weak or left):
            continue
        marks: List[str] = []
        notes: List[str] = []
        at: List[int] = []
        odd: List[str] = []
        lone = True                                  # every odd row is a line of words across the table
        named = bool(strong and (_EXPLICIT.search(h) or _NUMBERED.match(h)))
        for n, cells, _sub in body:
            got = code_of(cells[i]) if i < len(cells) else None
            if got is None:
                if named:                        # one odd row never throws the table away: it is named
                    odd.append(cells[i] if i < len(cells) and cells[i] else next((c for c in cells if c), ""))
                    lone = lone and sum(1 for c in cells if c) == 1
                    continue
                marks = []
                break
            marks.append(got[0])
            notes.append(got[1])
            at.append(n)
        if odd and (not marks or len(odd) > max(2, len(marks) // 4) or (len(marks) < 2 and not lone)):
            continue
        if not marks or len(set(marks)) != len(marks) or (len(marks) < 2 and not strong):
            continue
        if any(psm.is_numeric(m) for m in marks) and (not (strong or weak) or _BARE_NO.match(h)):
            continue                      # bare numbers are counts, rooms and dimensions unless a heading says marks
        if not strong and not all(any(ch.isdigit() for ch in m) or len(m) == 1 for m in marks):
            continue                      # "HM", "WD" are kinds of door, not marks
        out.append({"column": i, "header": h, "marks": marks, "notes": notes, "rows": at, "strong": strong, "odd": odd})
    # a column headed MARK / TAG / SYMBOL is the marks: nothing else can take its place, even when it cannot be read
    if any(_EXPLICIT.search(h) and _STRONG.match(h) for h in headers if h):
        return [c for c in out if _EXPLICIT.search(c["header"]) and c["strong"]]
    if any(_NUMBERED.match(h) for h in headers if h):
        if not any(_NUMBERED.match(c["header"]) for c in out):
            return []
        out = [c for c in out if not _TYPE_HEAD.match(c["header"])]
    return out


#: a heading that says "mark" in so many words
_EXPLICIT = re.compile(r"(?i)\b(?:mark|mk|tag|symbol|desig(?:nation)?)\b")
#: "DOOR NO." / "DOOR #": the door's own number, so a TYPE column never takes its place
_NUMBERED = re.compile(r"(?i)^(?:door|window|opening)\s*(?:no\.?|number|#)$")
_TYPE_HEAD = re.compile(r"(?i)^(?:(?:door|window)\s+)?type\b")


def lost_mark_column(columns: Sequence[Any], rows: Sequence[Sequence[Any]]) -> Optional[str]:
    """The heading of a MARK column that cannot be read whole: then no other column is taken for the marks."""
    heads = [_head(c) for c in columns or []]
    named = next((h for h in heads if h and (_EXPLICIT.search(h) and _STRONG.match(h) or _NUMBERED.match(h))), None)
    return named if named and not mark_columns(columns, rows) else None


def ask_reason(cands: Sequence[Dict[str, Any]]) -> str:
    names = " and ".join(repr(c["header"] or f"column {c['column'] + 1}") for c in cands)
    return f"{names} could each hold the marks; which column is it has to be asked"


# ── what a row gives ───────────────────────────────────────────────────────

_FT_IN = r"(\d{1,2})\s*['\u2019\u2032]\s*(?:-?\s*(\d{1,2})(?:\s+(\d)/(\d))?\s*(?:\"|''|\u201d|\u2033|['\u2019])?)?"
_IN = r"(\d{1,3})(?:\s+(\d)/(\d))?\s*(?:\"|''|\u201d|\u2033)"
_DIM = rf"(?:{_FT_IN}|{_IN})"
_LEN = re.compile(rf"^\s*{_DIM}\s*$")
_WXH = re.compile(rf"^\s*(?P<w>{_DIM})\s*[xX\u00d7]\s*(?P<h>{_DIM})(?P<rest>\s*(?:@.*)?)$")


def inches(text: Any) -> Optional[float]:
    """A whole printed length in inches ("3'-2\"" is 38, "36\"" is 36); None for anything else."""
    m = _LEN.match(_clean(typed(text)))
    if not m:
        return None
    ft, inch, a, b, only, c, d = m.groups()
    if only is not None:
        v = float(only) + (int(c) / int(d) if c and int(d) else 0.0)
    else:
        if inch is not None and int(inch) >= 12:
            return None
        v = int(ft) * 12 + float(inch or 0) + (int(a) / int(b) if a and int(b) else 0.0)
    return v or None


#: a cell that says "as the row above"
_DITTO = re.compile(r"""^\s*(?:"|''|\u201d|\u3003|do\.?|ditto|same)\s*$""", re.I)
_BARE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*$")
_BARE_UNIT = re.compile(r"(?i)^\s*(\d+(?:\.\d+)?)\s*(mm|in)\s*$")
_UNIT_HEAD = re.compile(r"(?i)\(\s*(mm|in|inches)\.?\s*\)")
#: a note over the whole column ("WIDTH (V.I.F.)"): the column is still the width's
_HEAD_NOTE = re.compile(r"(?i)\(?\s*\b(?:v\.?\s*i\.?\s*f\b\.?|(?:verify|confirm)\s+(?:in|on)\s+(?:the\s+)?(?:field|site)|field\s+verify|varies)\s*\)?")


def unit_of(header: str) -> Optional[str]:
    """"mm" or "in" where the column heading says which; else None."""
    m = _UNIT_HEAD.search(header or "")
    return None if not m else ("mm" if m.group(1).lower() == "mm" else "in")


def length(cell: Any, header: str = "") -> Optional[float]:
    """Inches: a printed length, or a bare number whose unit the heading (or the cell) says."""
    got = inches(cell)
    if got:
        return got
    s = _clean(cell)
    m = _BARE_UNIT.match(s)
    if m:
        value, unit = float(m.group(1)), m.group(2).lower()
    else:
        m, unit = _BARE.match(s), unit_of(header)
        if not (m and unit):
            return None
        value = float(m.group(1))
    return (round(value / 25.4, 4) if unit == "mm" else value) or None


#: the schedule's words for a pair. "(2) X", "2 @ X", "2 x X", "PAIR OF X" say X is one leaf; a bare "PR" or "PAIR"
#: does not say whether X is one leaf or both
_EACH = r"(?:\(\s*2\s*\)|2\s*[@xX\u00d7](?=\s*\d)|PAIR\s+OF\b)"
_BARE_PAIR = r"(?:\(?\s*\b(?:PAIR|PR)\b\.?\s*\)?)"
_PAIR_SAID = re.compile(r"(?i)\b(?:PAIR|PR)\b|\bDOUBLE\s+(?:LEAF|DOORS?|SWING)\b")


def _one_leaf(cell: Any) -> Tuple[str, str]:
    """(the cell without its pair words, "each" / "pair" / "")."""
    s = str(cell or "")
    for rx, how in ((rf"(?i)^\s*{_EACH}\s*", "each"), (rf"(?i)\s*{_EACH}\s*$", "each"),
                    (rf"(?i)^\s*{_BARE_PAIR}\s*", "pair"), (rf"(?i)\s*{_BARE_PAIR}\s*$", "pair")):
        got, n = re.subn(rx, "", s, count=1)
        if n:
            return got, how
    return s, ""


def pair_width(w: Optional[float], how: str, row_says_pair: bool) -> Optional[float]:
    """The door's width in inches from the figure its cell gives, or None when leaf and both cannot be told apart."""
    if not w:
        return None
    if how == "each":
        return 2 * w if w <= 48 else None
    if how == "pair" or row_says_pair:
        if w >= 60:                                   # no leaf is five feet: it is both
            return w
        return 2 * w if how == "pair" and 30 <= w <= 42 else None
    return w


_DASHED = re.compile(r"(?<![\d'\"\-/.])([1-9])\s*-\s*(1[01]|\d)(?![\d'\"\-/.])")
_THICK = re.compile(r"""(?i)(?<=[\d"'])\s*[x\u00d7]\s*(?:[123](?:\s+\d/\d)?|\d/\d)\s*(?:"|'')\s*$""")


def spoken(text: str, head: str, kind: str = "door") -> str:
    """The trade's short ways of saying a size, written out: 3-0 x 7-0, 3068 (3'-0" x 6'-8", under a SIZE heading
    only) and a third figure that is the leaf's thickness. Anything else comes back as it was."""
    s = typed(text).strip()
    if re.search(r"(?i)\b(?:mm|cm|metric)\b", head or ""):
        return s
    m = re.match(r"^([1-9])(1[01]|\d)([1-9])(1[01]|\d)$", s) if re.search(r"(?i)\bsize\b", head or "") else None
    if m:
        w, h = int(m.group(1)) * 12 + int(m.group(2)), int(m.group(3)) * 12 + int(m.group(4))
        if (kind != "door" or 72 <= h <= 120) and 12 <= w <= 96 and 12 <= h <= 120:
            return f"{m.group(1)}'-{m.group(2)}\" x {m.group(3)}'-{m.group(4)}\""
        return s
    if len(re.findall(r"(?i)[x\u00d7]", s)) == 2:
        s = _THICK.sub("", s)
    if re.fullmatch(rf"{_DASHED.pattern}(?:\s*[xX\u00d7]\s*{_DASHED.pattern})?", s):
        s = _DASHED.sub(lambda g: f"{g.group(1)}'-{g.group(2)}\"", s)
    return s


def size_of(cell: Any, header: str = "") -> Tuple[Optional[float], Optional[float]]:
    """(width, height) of a size cell. Width x height unless the heading says height first. A side the cell does
    not print ("VARIES X 8'-0\"") stays None."""
    s = _clean(typed(cell))
    m = _WXH.match(s)
    if m:
        w, h = inches(m.group("w")), inches(m.group("h"))
    else:
        parts = re.split(r"\s[xX\u00d7]\s", s)
        if len(parts) != 2:
            return None, None
        w, h = length(parts[0], header), length(re.sub(r"\s*@.*$", "", parts[1]), header)
    if re.search(r"(?i)\bh\w*\s*[x\u00d7]\s*w", header or ""):
        w, h = h, w
    return w, h


def _value(cell: Any) -> Optional[str]:
    s = _clean(cell)
    return None if s.upper() in _BLANKS else s


def _roles(headers: Sequence[str]) -> Dict[str, Optional[int]]:
    def first(pattern: str) -> Optional[int]:
        return next((i for i, h in enumerate(headers) if re.match(pattern, _HEAD_NOTE.sub("", _UNIT_HEAD.sub("", h)).strip(), re.I)), None)
    of = r"^(?:(?:door|window|opening|unit|panel|leaf|overall|nominal)\s+)?(?:size\s+)?"
    return {"size": first(r"^(?:(?:overall|unit|door|window|opening|nominal)\s+)?size\b(?!\s+(?:width|height|w|h|hgt|ht)\b)"),
            "width": first(of + r"(?:width|w)\.?$"),
            "height": first(of + r"(?:height|hgt|ht|h)\.?$"),
            "type": first(r"^(?:(?:door|window)\s+)?(?:type|description|style|operation)$"),
            "qty": first(r"^(?:total\s+)?(?:qty|quantity|count)\.?$"),
            "rating": first(r"^(?:(?:fire|f\.?)\s*)?(?:rating|rated|f\.?r\.?r?)\.?(?:\s*\(.*\))?$|^label$")}


def kind_of(name: str) -> List[str]:
    """The kinds a schedule's printed name says it lists: ["door"], ["window"] or both."""
    return [k for k in ("door", "window") if re.search(rf"(?i)\b{k}s?\b", name or "")]


def _kind_for(name: str, sub: Optional[str], header: str, mark: str, words: str) -> Optional[str]:
    """Door or window, from the narrowest thing that says it; None when nothing says it."""
    for text in (sub, header):
        got = kind_of(text or "")
        if len(got) == 1:
            return got[0]
    got = kind_of(name)
    if len(got) == 1:
        return got[0]
    m = re.match(r"^(D|DR|W|WIN)-?\d", mark)
    if m:
        return "door" if m.group(1) in ("D", "DR") else "window"
    got = kind_of(words)
    return got[0] if len(got) == 1 else None


def _entry(mark: str, note: str, name: str, sub: Optional[str], header: str, cells: Dict[str, Any],
           words: str) -> Dict[str, Any]:
    w, h = (None, None)
    size_text = _value(cells.get("size"))
    pairs = bool(_PAIR_SAID.search(words or ""))
    if size_text:
        one, how = _one_leaf(size_text)
        one = spoken(one, cells.get("size_head") or "", _kind_for(name, sub, header, mark, words) or "door")
        w, h = size_of(one, cells.get("size_head") or "")
        w = pair_width(w, how, pairs)
    if w and h and h < 60 and w > h and _kind_for(name, sub, header, mark, words) == "door":
        w = h = None
    said = {}
    for side, head in (("width", "width_head"), ("height", "height_head")):
        cell, unit = _value(cells.get(side)), unit_of(cells.get(head) or "")
        if cell:
            cell = " ".join([spoken(_one_leaf(cell)[0], cells.get(head) or "")]) if _DASHED.fullmatch(cell) else cell
        said[side] = f"{cell} {unit}" if cell and unit and _BARE.match(cell) else cell
    if w is None and not (size_text and size_of(_one_leaf(size_text)[0], cells.get("size_head") or "")[0]):
        one, how = _one_leaf(said["width"])
        w = pair_width(length(one), how, pairs)
    if h is None:
        h = length(said["height"])
    shown = size_text or " x ".join(x for x in (_value(cells.get("width")), _value(cells.get("height"))) if x)
    bare = any(_BARE.match(x.strip()) for x in re.split(r"\s[xX\u00d7]\s", shown or ""))
    return {"mark": mark, "note": note or None, "kind": _kind_for(name, sub, header, mark, words),
            "width_said": said["width"], "height_said": said["height"], "said": shown,
            "no_unit": bool(bare and not (w and h)), "qty": _value(cells.get("qty")), "pair": pairs,
            "width_in": w, "height_in": h, "size_text": size_text, "type": _value(cells.get("type")),
            "heads": {k: cells.get(f"{k}_head") or "" for k in ("size", "width", "height")},
            "rating": _value(cells.get("rating")), "words": words}


def _read_down(name: str, headers: List[str], rows: Sequence[Sequence[Any]], cand: Dict[str, Any]
               ) -> List[Dict[str, Any]]:
    """One row per mark."""
    at = _roles(headers)
    out = []
    subs = {n: s for n, _c, s in _body(headers, rows)}
    above: Dict[str, Any] = {}
    for mark, note, n in zip(cand["marks"], cand["notes"], cand["rows"]):
        row = [_clean(c) for c in rows[n]]
        cells = {k: (row[i] if i is not None and i < len(row) and i != cand["column"] else None)
                 for k, i in at.items()}
        for k, v in list(cells.items()):            # a ditto takes the value above
            if v and _DITTO.match(v):
                cells[k] = above.get(k) or v         # nothing above: shown as written
        above = dict(cells)
        for k in ("size", "width", "height"):
            cells[f"{k}_head"] = headers[at[k]] if at[k] is not None else ""
        words = " ".join(c for i, c in enumerate(row) if i != cand["column"])
        out.append(dict(_entry(mark, note, name, subs.get(n), cand["header"], cells, words),
                        cells=[(h, c) for i, (h, c) in enumerate(zip(headers, row)) if c and i != cand["column"]]))
    return out


def _read_across(name: str, rows: Sequence[Sequence[Any]]) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    """Marks across a row headed DESIGNATION / MARK / TAG, attributes in the rows under it, one such group under
    another. (entries, reason)."""
    grid = [[_clean(c) for c in r or []] for r in rows or []]
    starts = []
    for i, r in enumerate(grid):
        live = [(j, c) for j, c in enumerate(r) if c]
        if len(live) >= 2 and _MARK_ROW.match(live[0][1].rstrip(":")):
            codes = [(j, code_of(c)) for j, c in live[1:]]
            if any(_HEADING.match(c) for _j, c in live[1:]):
                continue                  # a line of headings ("MARK | SIZE | REMARKS"), not a row of marks
            if not all(g for _j, g in codes):
                return [], "the row of marks also holds " + ", ".join(
                    repr(r[j][:30]) for j, g in codes if not g)
            starts.append((i, live[0][0], codes))
    out: List[Dict[str, Any]] = []
    for k, (i, label_at, codes) in enumerate(starts):
        end = starts[k + 1][0] if k + 1 < len(starts) else len(grid)
        attrs: Dict[str, List[str]] = {}
        heads: Dict[str, str] = {}
        for r in grid[i + 1:end]:
            label = next((c for c in r if c), "")
            for key, at in _roles([label.rstrip(":")]).items():
                if at == 0 and key not in attrs:
                    attrs[key], heads[key] = r, label
        above: Dict[str, Any] = {}
        for j, (mark, note) in codes:
            cells = {key: (r[j] if j < len(r) else None) for key, r in attrs.items()}
            for key, v in list(cells.items()):
                if v and _DITTO.match(v):
                    cells[key] = above.get(key) or v
            above = dict(cells)
            for key in ("size", "width", "height"):
                cells[f"{key}_head"] = heads.get(key, "")
            words = " ".join(r[j] for r in grid[i + 1:end] if j < len(r))
            out.append(dict(_entry(mark, note, name, None, "", cells, words),
                            cells=[(next((c for c in r if c), ""), r[j]) for r in grid[i + 1:end] if j < len(r) and r[j]]))
    if len({e["mark"] for e in out}) != len(out):
        return [], "a mark is listed twice across the table"
    return out, None


def read_entries(name: str, columns: Sequence[Any], rows: Sequence[Sequence[Any]]) -> Dict[str, Any]:
    """{"entries": [...], "why_not": str | None, "ask": [headers] | None, "layout": "down" | "across" | None}."""
    headers = [_head(c) for c in columns or []]

    def no(why: str, ask: Optional[List[str]] = None) -> Dict[str, Any]:
        return {"entries": [], "why_not": why, "ask": ask, "layout": None}
    if not any(_clean(c) for r in rows or [] for c in r or []):
        return no("its lines are drawn but no cell holds readable text (lettering drawn as outlines cannot be read)")
    across, why = _read_across(name, rows)
    if across:
        return {"entries": across, "why_not": None, "ask": None, "layout": "across"}
    if why:
        return no(why)
    cands = mark_columns(columns, rows)
    if len(cands) > 1:
        return no(ask_reason(cands), [c["header"] for c in cands])
    if not cands:
        return no("no column holds one distinct short code on every row, at the left or under a mark heading")
    return {"entries": _read_down(name, headers, rows, cands[0]), "why_not": None, "ask": None, "layout": "down"}


def row_figures(columns: Sequence[Any], rows: Sequence[Sequence[Any]], marks: Sequence[str]) -> Dict[str, Dict[str, str]]:
    """{mark: {"size": the cell(s), "qty": the cell}} as one reading of a schedule has them, for a table with a row per
    mark. Words to show and to compare between two readings, never a figure."""
    from lib.plan_records import CONTESTED_CELL, column_role
    heads = [_clean(c.get("header") if isinstance(c, dict) else c) for c in columns or []]
    roles, named = _roles(heads), [column_role(h) for h in heads]
    size = roles["size"] if roles["size"] is not None else next((i for i, r in enumerate(named) if r == "size"), None)
    qty = roles["qty"] if roles["qty"] is not None else next((i for i, r in enumerate(named) if r == "quantity"), None)
    cands = mark_columns(columns, rows)
    at = cands[0]["column"] if len(cands) == 1 else next(
        (i for i, c in enumerate(columns or []) if isinstance(c, dict) and c.get("role") == "identifier"), None)
    wanted, out, above = set(marks), {}, {}
    if at is None:
        return out
    for row in rows or []:
        cells = ["" if _clean(c) == CONTESTED_CELL else _clean(c) for c in row]     # two readings: neither is shown

        def cell(i):
            v = cells[i] if i is not None and i < len(cells) else ""
            v = above.get(i, v) if _DITTO.match(v or "-") else v
            above[i] = v
            return v
        got = code_of(cells[at]) if at < len(cells) else None
        mark = got[0] if got and got[0] in wanted else None
        figures = {i: cell(i) for i in (size, roles["width"], roles["height"], qty)}
        if mark is None or mark in out:
            continue
        said = figures[size] or " x ".join(x for x in (figures[roles["width"]], figures[roles["height"]]) if x)
        got = {k: v for k, v in (("size", said), ("qty", figures[qty])) if v}
        if got:
            out[mark] = got
    return out


def figures_text(got: Dict[str, str]) -> str:
    return ", ".join(x for x in (got.get("size"), f"QTY {got['qty']}" if got.get("qty") else None) if x)


def picture_copies(out: Dict[str, Any], winner: Dict[str, Any], others: Sequence[Dict[str, Any]],
                   marks_of: Callable[[Dict[str, Any]], Sequence[str]]) -> None:
    """What a family carries of its schedule's picture readings. A family read from one: the figures the picture reads
    (`reads`, shown only). A proven family with a picture copy too: where the two differ (`differs`: mark -> (picture,
    own text)) and the marks only the picture lists (`also_listed`)."""
    from lib.plan_records import schedule_proven
    mine = row_figures(winner.get("columns"), winner.get("rows"), out.get("tags") or [])
    read = read_entries(winner.get("name") or "", winner.get("columns") or [], winner.get("rows") or [])["entries"]
    two = out.get("two_rows") or {}
    printed = {e["mark"]: e["qty"] for e in read
               if e.get("qty") and e["mark"] in (out.get("tags") or []) and e["mark"] not in two and not _DITTO.match(e["qty"])}
    if printed and schedule_proven(winner.get("tier")):
        out["printed_qty"] = printed
    # another table under the same heading that was not joined to the one read: its own marks are named
    same_kind = [s for s in others if s is not winner
                 and schedule_proven(s.get("tier")) == schedule_proven(winner.get("tier"))]
    more = {m for s in same_kind for m in marks_of(s)} - set(out.get("tags") or [])
    if more and out.get("tags"):
        out["other_table_lists"] = sorted(more)
    if not schedule_proven(winner.get("tier")):
        if mine:
            out["reads"] = {m: figures_text(v) for m, v in mine.items()}
        return
    differs, extra = {}, set()
    for s in others:
        if schedule_proven(s.get("tier")):
            continue
        theirs = row_figures(s.get("columns"), s.get("rows"), out.get("tags") or [])
        for m, got in theirs.items():
            both = [k for k in got if k in mine.get(m, {})]
            if any(re.sub(r"\s+", "", got[k]).upper() != re.sub(r"\s+", "", mine[m][k]).upper() for k in both):
                differs[m] = (figures_text(got), figures_text(mine[m]))
        if out.get("tags"):
            extra |= set(marks_of(s)) - set(out["tags"])
    if differs:
        out["differs"] = differs
    if extra:
        out["also_listed"] = sorted(extra)


#: the columns that can hold no size. Closed: a column under any other heading may hold one
_NOT_A_SIZE = re.compile(
    r"(?i)^(?:(?:door|window|frame)\s+)?(?:type|description|style|operation|material|mat'?l\.?|finish|frame|hardware|"
    r"hdw\.?(?:\s+set)?|set|rating|fire(?:\s+rating)?|remarks?|notes?|comments?|qty\.?|quantity|location|room|"
    r"glazing|glass)$")
#: a printed length, or one the file gives backwards (\'4-"8)
_FIGURE = re.compile("\\d\\s*['\u2019\u2032\"\u201d\u2033]|['\u2019\"\u201d]\\s*-?\\s*\\d")


def states_no_sizes(s: Dict[str, Any], got: Dict[str, Any]) -> bool:
    """True only for a table read in full that has no column and no cell that could hold a size. Anything else -
    a size heading, a heading not understood, a printed figure, a contested cell, a table not read - is not proof."""
    from lib.plan_records import CONTESTED_CELL
    if not got["entries"] or got["layout"] == "across":
        return False
    heads = [_head(c) for c in s.get("columns") or []]
    rows = [r for r in s.get("rows") or [] if isinstance(r, (list, tuple))]
    cells = [_clean(c) for r in rows for c in r]
    if any(_FIGURE.search(c) or c == CONTESTED_CELL for c in cells):
        return False
    marks = {e["mark"] for e in got["entries"]}
    for i, h in enumerate(heads):
        held = [_clean(r[i]) for r in rows if i < len(r) and _clean(r[i])]
        if _NOT_A_SIZE.match(h) or (not h and not held):
            continue
        if held and all((code_of(x) or (None,))[0] in marks for x in held):
            continue                                     # the mark column
        return False
    return True


def sizes(name: str, s: Dict[str, Any]) -> Dict[str, Any]:
    """{"widths": {mark: inches}, "no_size": {mark: what the cell says}} for one schedule. A mark is in `no_size`
    when its width or height is not read and the same schedule does state sizes for others (a table with no size
    column at all says nothing about any one mark)."""
    got = read_entries(name, s.get("columns") or [], s.get("rows") or [])
    entries, two = got["entries"], dict(s.get("two_rows") or {})
    at = _roles([_head(c) for c in s.get("columns") or []])
    across = got["layout"] == "across" and any(e.get("said") for e in entries)
    sized = across or any(at[k] is not None for k in ("size", "width", "height"))
    widths = {e["mark"]: e["width_in"] for e in entries if e.get("width_in") and e["mark"] not in two}
    missing = [e for e in entries if not (e.get("width_in") and e.get("height_in")) and e["mark"] not in two]
    out: Dict[str, Any] = {}
    if widths:
        out["widths"] = widths
    if missing and sized:
        out["no_size"] = {e["mark"]: e.get("said") or "" for e in missing}
        if any(e.get("no_unit") for e in missing):
            out["no_unit"] = sorted(e["mark"] for e in missing if e.get("no_unit"))
    if sized and not entries and got["why_not"]:
        out["sizes_not_read"] = got["why_not"]
    grilles = {e["mark"]: e["type"] for e in entries
               if e["kind"] == "window" and e.get("type") and type_class(e["type"]) == "grille"}
    if grilles:
        out["types"] = grilles
    if two:
        out["two_rows"] = two
    if states_no_sizes(s, got):
        out["sizes_none"] = True
    elif not (widths or out.get("no_size") or two or out.get("sizes_not_read")):
        out["sizes_unread"] = True
    return out


def sizes_unread_says(name: str, sheet: Any) -> str:
    """"The exterior door table's sizes could not be read. See sheet A-400.00." """
    table = re.sub(r"(?i)\bschedule\b", "table", name.split(" - ")[0]).strip().lower()
    return f"The {table}'s sizes could not be read. See sheet {sheet or 'with the schedule'}"


# ── the records families() takes ───────────────────────────────────────────

#: the header of a record that stands for a schedule this module refuses, with why
REFUSED_HEAD = "SCHEDULE NOT READ: "


def refused_reason(columns: Sequence[Any]) -> Optional[str]:
    h = _head(columns[0]) if columns else ""
    raw = _clean(columns[0].get("header") if columns and isinstance(columns[0], dict) else h)
    return raw[len(REFUSED_HEAD):] if raw.startswith(REFUSED_HEAD) else None


def _refusal(s: Dict[str, Any], name: str, why: str) -> Dict[str, Any]:
    return dict(s, name=name, columns=[{"header": REFUSED_HEAD + why, "role": "text"}], rows=[[""]],
                witness_rows=s.get("rows") or [])


def cell_codes(s: Dict[str, Any]) -> set:
    """Every mark-shaped word in a table's cells: what a table that cannot be read whole still says it lists."""
    out = set()
    for row in s.get("witness_rows") or s.get("rows") or []:
        for c in row or []:
            for word in [_clean(c)] + re.split(r"[\s,;&/]+", _clean(c)):
                got = code_of(word)
                if got:
                    out.add(got[0])
    return out


def _normal(s: Dict[str, Any], name: str, entries: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    kept = [(h, k, r) for h, k, r in (("WIDTH", "width_said", "text"), ("HEIGHT", "height_said", "text"),
                                      ("QTY", "qty", "quantity")) if any(e.get(k) for e in entries)]
    cols = [{"header": h, "role": "text"} for h in ("TAG NO", "SIZE", "DESCRIPTION", "FIRE RATING")] + \
        [{"header": h, "role": r} for h, _k, r in kept]
    said_pair = any(e.get("pair") for e in entries)
    if said_pair:
        cols.append({"header": "REMARKS", "role": "text"})
    return dict(s, name=name, columns=cols,
                rows=[[e["mark"], e["size_text"] or "", e["type"] or "", e["rating"] or ""]
                      + [e.get(k) or "" for _h, k, _r in kept] + (["PAIR" if e.get("pair") else ""] if said_pair else [])
                      for e in entries])


def _split(s: Dict[str, Any], name: str) -> List[Dict[str, Any]]:
    """A door AND window schedule under one heading, as one record of each."""
    got = read_entries(name, s.get("columns") or [], s.get("rows") or [])
    if not got["entries"]:
        return [_refusal(s, name, got["why_not"])]
    out = []
    for kind in ("door", "window"):
        mine = [e for e in got["entries"] if e["kind"] == kind]
        if mine:
            out.append(_normal(s, f"{kind.upper()} SCHEDULE - {name}", mine))
    lost = [e["mark"] for e in got["entries"] if e["kind"] is None]
    if lost:
        out.append(_refusal(s, name, f"it does not say whether {', '.join(lost)} are doors or windows"))
    return out


#: the plain codes the original reading keeps (lib.plan_openings.TAG_SHAPE)
_PLAIN = re.compile(r"^[A-Z]{1,2}\d{0,2}$")


def _partial_column_cleared(s: Dict[str, Any]) -> Dict[str, Any]:
    """Which column is the marks is decided once, here (mark_columns), and every other column loses the identifier
    role, so no other reading can take a TYPE or ROOM column for them. The decided column keeps the role only when
    EVERY cell of it is a plain code: the original reading keeps the plain cells and drops the rest unsaid, so such
    a column is left to the forms that read a column whole or refuse it."""
    cols = s.get("columns") or []
    rows = s.get("rows") or []
    named = [i for i, c in enumerate(cols) if isinstance(c, dict) and c.get("role") == "identifier"]
    if not named:
        return s
    headers = [_head(c) for c in cols]
    body = _body(headers, rows)
    cands = mark_columns(cols, rows)
    lost = lost_mark_column(cols, rows)
    keep = []
    for i in named:
        cells = [cs[i] for _n, cs, _s in body if i < len(cs) and cs[i]]
        whole = bool(cells) and all(_PLAIN.match(c.upper()) for c in cells)
        if not cells:
            keep.append(i)                    # it gives the original reading nothing
        elif whole and not lost and (not cands or [c["column"] for c in cands] == [i]):
            keep.append(i)
    if len(keep) == len(named):
        return s
    return dict(s, columns=[dict(c, role="text") if i in named and i not in keep else c for i, c in enumerate(cols)])


#: a hardware schedule lists hinges and locksets under a door heading: not doors
_HARDWARE = re.compile(r"(?i)\bhardware\b")


def total_disagrees(records: Sequence[Dict[str, Any]], marks: int, entries: Sequence[Dict[str, Any]]
                    ) -> Optional[Tuple[int, int, str]]:
    """(the total the schedule prints, what was read, in which words) when the two are not equal; None when they are, or when no
    total is printed. A schedule with a quantity on every row totals its quantities, any other its rows. Tables under one
    heading that each print a total are added up."""
    totals = [int(r["printed_total"]) for r in records if r.get("printed_total") is not None]
    if not totals or not marks:
        return None
    qty = [str(e.get("qty") or "") for e in entries]
    if qty and all(q.isdigit() for q in qty):
        got, what = sum(int(q) for q in qty), "the quantities of its rows add up to"
    else:
        got, what = marks, "the marks read from it number"
    return None if got in (sum(totals), max(totals)) else (max(totals) if len(totals) == 1 else sum(totals), got, what)


def types_disagree(records: Sequence[Dict[str, Any]]) -> List[Tuple[str, int, int]]:
    """[(type, the count the sheet prints for it, the rows of that type)] where the count by type printed beside a schedule that
    lists its doors one by one is not what its rows add up to; [] when they agree or no such count is printed."""
    printed = {str(t).upper(): int(n) for r in records for t, n in r.get("type_counts") or []}
    if not printed:
        return []
    rows: Dict[str, str] = {}
    for r in records:
        for e in read_entries(r.get("name") or "", r.get("columns") or [], r.get("rows") or [])["entries"]:
            rows.setdefault(str(e["mark"]), str(e.get("type") or "").strip().upper())
    got: Dict[str, int] = {}
    for t in rows.values():
        if t:
            got[t] = got.get(t, 0) + 1
    if set(printed) & {m.upper() for m in rows} or not set(printed) & set(got):
        return []                                   # a count of the schedule's own marks, or of other things than its TYPE column says
    return [(t, printed.get(t, 0), got.get(t, 0)) for t in [*printed, *[g for g in got if g not in printed]] if printed.get(t, 0) != got.get(t, 0)]


def is_hardware(name: str) -> bool:
    return bool(_HARDWARE.search(name or ""))


#: the words a second heading row may hold under a group heading
_SUB_HEAD = re.compile(r"(?i)^(?:width|height|w|h|hgt|ht|thk\.?|thickness|type|material|mat'?l\.?|finish|size|rating|glazing)\.?$")
_SIDE = re.compile(r"(?i)^(?:width|height|w|h|hgt|ht)\.?$")


def _two_row_heading(s: Dict[str, Any]) -> Dict[str, Any]:
    """SIZE over WIDTH | HEIGHT, or DOOR | FRAME over WIDTH | HEIGHT twice: one heading per column."""
    from lib.plan_records import column_role
    cols, rows = s.get("columns") or [], s.get("rows") or []
    if not cols or not rows:
        return s
    heads = [_head(c) for c in cols]
    subs = [_clean(c) for c in rows[0]]
    live = [x for x in subs if x]
    if sum(bool(_SIDE.match(x)) for x in live) < 1 or not all(_SUB_HEAD.match(x) or x.upper() in
                                                              (h.upper() for h in heads) for x in live):
        return s
    group, out = "", []
    for i, h in enumerate(heads):
        sub = subs[i] if i < len(subs) else ""
        group = h or (group if sub else "")
        text = h if not sub or sub.upper() == h.upper() else f"{group} {sub}".strip()
        out.append({"header": text, "role": column_role(text)})
    return dict(s, columns=out, rows=list(rows[1:]))


def _side_by_side(s: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Two schedules ruled against each other are read as one grid: each heading that names a schedule starts its
    own table, whose first row is its column headings."""
    from lib.plan_records import column_role
    cols, rows = s.get("columns") or [], s.get("rows") or []
    heads = [_head(c) for c in cols]
    at = [i for i, h in enumerate(heads) if _SCHEDULE_WORD.search(h)]
    if len(at) < 2 or at[0] != 0 or not rows or refused_reason(cols):
        return [s]
    out = []
    for k, i in enumerate(at):
        end = at[k + 1] if k + 1 < len(at) else len(heads)
        part = [list(r)[i:end] for r in rows]
        out.append(dict(s, name=heads[i], columns=[{"header": _clean(c), "role": column_role(_clean(c))} for c in part[0]],
                        rows=[r for r in part[1:] if any(_clean(c) for c in r)]))
    return out


def _unheaded(schedules: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """A table of D or W marks with sizes whose heading was not read, where no schedule of that kind was: it is
    named as not read."""
    out = []
    have = {k for k in ("door", "window") for s in schedules if k.upper() in _clean(s.get("name")).upper()}
    for s in schedules:
        cols = s.get("columns") or []
        if _clean(s.get("name")).upper() not in ("", "TABLE") or s.get("form") \
                or not any(re.search(r"(?i)\b(?:width|size)\b", _head(c)) for c in cols):
            continue
        for m in mark_columns(cols, s.get("rows") or []):
            for letter, kind in (("D", "door"), ("W", "window")):
                if kind not in have and len(m["marks"]) >= 2 \
                        and all(re.match(rf"^{letter}-?\d{{1,3}}[A-Z]?$", x) for x in m["marks"]):
                    have.add(kind)
                    why = "the heading of its table was not read (it may be turned on its side); not counted"
                    out.append(dict(_refusal(s, f"{kind.upper()} SCHEDULE", why), unheaded=True))
    return out


def _marks_across_the_top(s: Dict[str, Any]) -> Dict[str, Any]:
    """DESIGNATION | D-1 | D-2 as the heading row: the same table as one whose first ROW is the marks."""
    heads = [_head(c) for c in s.get("columns") or []]
    name = _clean(s.get("name")).upper()
    if len(heads) < 3 or not kind_of(name) or not _MARK_ROW.match(heads[0]) \
            or not all(code_of(h) and any(c.isdigit() for c in h) for h in heads[1:] if h):
        return s
    entries, why = _read_across(name, [heads] + list(s.get("rows") or []))
    if entries:
        return _normal(s, name, entries)
    return _refusal(s, name, why or "its marks run across the top and its rows could not be read")


def _continued_without_a_heading(schedules: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """A later sheet with the rows of a schedule and no heading of its own: same columns (or, with no heading row at
    all, the same number of them), marks of the same letter that the schedule does not already hold."""
    def marks_of(x):
        c = mark_columns(x.get("columns") or [], x.get("rows") or [])
        return set(c[0]["marks"]) if len(c) == 1 else set()
    out = []
    for s in schedules:
        if _clean(s.get("name")).upper() not in ("", "TABLE") or s.get("form"):
            out.append(s)
            continue
        heads = [_head(c) for c in s.get("columns") or []]
        for of in schedules:
            name = _CONTINUED.sub("", _clean(of.get("name")).upper())
            if not kind_of(name) or _HARDWARE.search(name) or of.get("tier") != s.get("tier") or of.get("form"):
                continue
            mine = [_head(c) for c in of.get("columns") or []]
            have = marks_of(of)
            if not have or len(mine) != len(heads):
                continue
            letters = {re.match(r"[A-Z]*", m).group() for m in have} - {""}
            if heads == mine:
                joined = dict(s, name=name)
            else:
                at = mark_columns(of.get("columns"), of.get("rows"))[0]["column"]
                got = code_of(heads[at])
                if not got or not any(c.isdigit() for c in got[0]):
                    continue
                joined = dict(s, name=name, columns=of.get("columns"),
                              rows=[[_clean(c.get("header") if isinstance(c, dict) else c) for c in s.get("columns")]]
                              + list(s.get("rows") or []))
            new = marks_of(joined)
            if new and not (new & have) and len(letters) == 1 \
                    and {re.match(r"[A-Z]*", m).group() for m in new} == letters:
                s = joined
                break
        out.append(s)
    return out


def _odd_rows_named(s: Dict[str, Any]) -> Dict[str, Any]:
    """A MARK column with a row or two that is not a mark: the other rows are read, the odd ones named."""
    name = _clean(s.get("name")).upper()
    cands = mark_columns(s.get("columns") or [], s.get("rows") or [])
    if len(cands) != 1 or not cands[0].get("odd"):
        return _partial_column_cleared(s)
    entries = read_entries(name, s.get("columns") or [], s.get("rows") or [])["entries"]
    if not entries:
        return _partial_column_cleared(s)
    return dict(_normal(s, name, entries), odd_rows=cands[0]["odd"], witness_rows=s.get("rows") or [])


#: "DOOR SCHEDULE (CONT.)" is the DOOR SCHEDULE: one schedule carried onto another sheet
_CONTINUED = re.compile(r"(?i)\s*[(\[,\u2013\u2014-]*\s*\bCONT(?:INUED|INUATION|['\u2019]?D)?\b\.?\s*[)\]]?\s*:?\s*$")


def _remarks_off(s: Dict[str, Any], name: str) -> Dict[str, Any]:
    """The record with the remark beside a mark taken off it ("D-1 entr." is the mark D-1: plan_schedule_marks.without_remarks),
    before its rows are told apart, so no known remark makes a row one that is not read. The SAME object when there is none."""
    if not s.get("rows") or not kind_of(name) or _HARDWARE.search(name):
        return s
    rows = psm.without_remarks(s.get("columns") or [], s["rows"])
    return s if rows == [list(r or []) for r in s["rows"]] else dict(s, rows=rows)


def expand_schedules(schedules: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The schedule records, normalised for lib.plan_openings.families(). A record that needs none of this comes
    back as the SAME object.

      * a heading naming doors AND windows becomes a door record and a window record;
      * two tables under one identical heading (same reading tier) become one record, or a refusal when a mark
        is in both with different rows - families() would otherwise keep the first and drop the second unsaid;
      * an identifier column the original reading would keep only part of is not read by it.
    """
    out: List[Dict[str, Any]] = []
    shaped = []
    for s in schedules or []:
        if (kind_of(_clean(s.get("name"))) or _clean(s.get("name")).upper() in ("", "TABLE")) and not s.get("form"):
            shaped += [_marks_across_the_top(_two_row_heading(x)) for x in _side_by_side(s)]
        else:
            shaped.append(s)
    shaped = _continued_without_a_heading(shaped)
    for s in shaped + _unheaded(shaped):
        if s.get("unheaded"):
            out.append(s)
            continue
        name = _clean(s.get("name")).upper()
        whole = _CONTINUED.sub("", name)
        if whole != name and kind_of(whole) and _SCHEDULE_WORD.search(whole):
            name, s = whole, dict(s, name=whole)
        s = _remarks_off(s, name)
        if not name or not kind_of(name) or not _SCHEDULE_WORD.search(name) or s.get("form") \
                or _HARDWARE.search(name):
            out.append(s)
        elif psm.may_infer(name, s.get("tier")):      # read off a picture: which column is the marks still holds
            out.append(_partial_column_cleared(s))
        elif len(kind_of(name)) == 2:
            out.extend(_split(s, name))
        else:
            out.append(_odd_rows_named(s))
    groups: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for s in out:
        name = _clean(s.get("name")).upper()
        if kind_of(name) and not s.get("form") and not _HARDWARE.search(name) and not psm.may_infer(name, s.get("tier")):
            groups.setdefault((name, str(s.get("tier"))), []).append(s)
    for (name, _tier), recs in groups.items():
        if len(recs) < 2:
            continue
        reads = [read_entries(name, r.get("columns") or [], r.get("rows") or []) for r in recs]
        whole = [(r, g) for r, g in zip(recs, reads) if g["entries"]]      # the rest are witnesses (families())
        if len(whole) < 2:
            continue
        recs, reads = [r for r, _g in whole], [g for _r, g in whole]
        tables = [{e["mark"]: e for e in g["entries"]} for g in reads]
        if all(t == tables[0] for t in tables[1:]):
            continue                      # the same table read twice: equal marks and equal cells
        seen: Dict[str, Dict[str, Any]] = {}
        two: Dict[str, str] = {}
        for r, table in zip(recs, tables):
            for mark, e in table.items():
                if mark not in seen:
                    seen[mark] = dict(e, on=r.get("sheet_number"))
                elif any(seen[mark].get(k) != e.get(k) for k in ("width_in", "height_in", "said", "type", "qty", "pair")):
                    rows = [f"{x.get('said') or 'no size'}{', QTY ' + x['qty'] if x.get('qty') else ''} on sheet {w}" for x, w in
                            ((seen[mark], seen[mark].get("on")), (e, r.get("sheet_number")))]
                    two.setdefault(mark, "; ".join(rows))
        for mark in two:                  # which row is the door's is not said: no size and no QTY of either
            seen[mark] = dict(seen[mark], size_text="", width_said="", height_said="", qty="")
        joined = _normal(recs[0], name, list(seen.values()))
        if two:
            joined["two_rows"] = two
        first = True
        for i, s in enumerate(out):
            if any(s is r for r in recs):
                out[i] = joined if first else None
                first = False
        out = [s for s in out if s is not None]
    return out


# ── elevation panels captioned with their size ─────────────────────────────

#: the two words printed under every panel, above its size
_CAPTIONS = (("UNIT", "SIZE"), ("OVERALL", "SIZE"), ("NOMINAL", "SIZE"), ("ROUGH", "OPENING"))
#: how far (points) a heading mark may stand from its panel's caption, sideways
CAPTION_REACH_PT = 90.0
#: fewer panels than this is a detail, not a schedule
PANELS_MIN = 3


def _cx(w) -> float:
    return (w[1] + w[3]) / 2


def _run_over(line, x: float) -> List[Any]:
    """The words of one printed line that belong to the cell centred on x: the unbroken run nearest it (a
    neighbouring cell's text is a gap away)."""
    runs: List[List[Any]] = []
    for w in sorted(line, key=lambda w: w[1]):
        if runs and w[1] - runs[-1][-1][3] < 10:
            runs[-1].append(w)
        else:
            runs.append([w])
    return min(runs, key=lambda r: abs((r[0][1] + r[-1][3]) / 2 - x), default=[])


def _captions(words) -> List[Tuple[float, float, float]]:
    """(x centre, top, bottom) of every caption."""
    ltr = [w for w in words if w[5] == "ltr"]
    out = []
    for a in ltr:
        for first, second in _CAPTIONS:
            if a[0].upper().rstrip(":") != first:
                continue
            b = next((b for b in ltr if b[0].upper().rstrip(":") == second and abs(b[2] - a[2]) < 3
                      and 0 <= b[1] - a[3] < 12), None)
            if b:
                out.append(((a[1] + b[3]) / 2, a[2], a[4]))
    return out


# ── a schedule laid across that says each width twice ──────────────────────

_ACROSS_MARK = re.compile(r"^[A-Z]{0,2}-?\d{1,2}$")
_SIZE_CELL = re.compile(r"""^\s*(.+?["'])\s*X\s*(.+?["'])\s*(?:@.*)?$""", re.I)


def two_widths(words) -> List[Tuple[str, float, float]]:
    """[(mark, the SIZE row's width, the width drawn over its elevation)] in inches, where the two differ. Words are
    (text, x0, y0, x1, y1, direction). Under a DESIGNATION row's marks, a SIZE row gives width X height; above the
    mark, the elevation's height is dimensioned sideways and its width over it. Said only when the height drawn is
    the SIZE row's (so the drawing is that mark's) and exactly one length, in feet or inches, is printed over it in
    the mark's column, no farther above the height than twice the way down to the marks (a chain of pane widths,
    or a figure of the block above, says nothing)."""
    def mid(w):
        return (w[1] + w[3]) / 2, (w[2] + w[4]) / 2

    def inch(text):
        return inches(str(text).replace("''", '"'))
    heads = sorted((w for w in words if w[5] == "ltr" and w[0].upper().rstrip(":") == "DESIGNATION"),
                   key=lambda w: w[2])
    out: List[Tuple[str, float, float]] = []
    above = 0.0                     # the bottom of the block before
    for head in heads:
        hx, hy = mid(head)
        marks = sorted((mid(w)[0], w[0].upper()) for w in words if w[5] == "ltr" and mid(w)[0] > hx
                       and abs(mid(w)[1] - hy) < 8 and _ACROSS_MARK.match(w[0].upper()))
        top, above = above, hy
        if not marks:
            continue
        gaps = [b[0] - a[0] for a, b in zip(marks, marks[1:])]
        half = (min(gaps) if gaps else 2 * (marks[0][0] - hx)) / 2
        under = [mid(w)[1] for w in words if w[0].upper().rstrip(":") == "SIZE" and mid(w)[1] > hy
                 and mid(w)[0] < marks[0][0] - half]
        if not under:
            continue
        sy = min(under)
        for x, mark in marks:
            col = [w for w in words if abs(mid(w)[0] - x) < half]
            cell = sorted((w for w in col if w[5] == "ltr" and abs(mid(w)[1] - sy) < 6), key=lambda w: w[1])
            m = _SIZE_CELL.match(" ".join(w[0] for w in cell))
            wide, high = (inch(m.group(1)), inch(m.group(2))) if m else (None, None)
            if not wide or not high:
                continue
            tall = [mid(w)[1] for w in col if w[5] != "ltr" and top < mid(w)[1] < hy and inch(w[0]) == high]
            if not tall:
                continue
            centre = max(tall)
            drawn = [v for w in col if w[5] == "ltr" and ("'" in w[0] or '"' in w[0])
                     and max(top, centre - 2 * (hy - centre)) < mid(w)[1] < centre and (v := inch(w[0]))]
            if len(drawn) == 1 and drawn[0] != wide:
                out.append((mark, wide, drawn[0]))
    return out


# ── what a panel says of its unit ──────────────────────────────────────────

#: a printed area agrees with the product of its sides within this (square feet; two decimals are printed)
AREA_TOL_SF = 0.015
_SIZE_TOKEN = re.compile(r"""\s*(\d+'(?:\s*-\s*\d+(?:\s+\d+/\d+)?")?|\d+(?:\s+\d+/\d+)?"|[X+()])""", re.I)


def unit_size(text: str, across: Sequence[float], up: Sequence[float]) -> Optional[Dict[str, Any]]:
    """{"text", "sf"} for a panel's "W x H = N SF" line, or for a unit made of parts ("(A + B) X C + (D X E)"),
    ONLY when the drawing agrees: every width is drawn as a horizontal dimension (`across`, inches), every height as
    a vertical one (`up`), and the parts make the printed area. Anything else is not read."""
    m = re.match(r"^(.*?)=\s*(\d+(?:\.\d+)?)\s*SF\b", _clean(text), re.I)
    if not m:
        return None
    lhs, said = m.group(1).strip(), float(m.group(2))
    tokens, at = [], 0
    while at < len(lhs):
        t = _SIZE_TOKEN.match(lhs, at)
        if not t:
            return None
        tokens.append(t.group(1).upper())
        at = t.end()
    tokens = [t for t in tokens if t not in "()"]
    area, widths, i = 0.0, [], 0
    while i + 1 < len(tokens):
        w = inches(tokens[i])
        if w is None or w not in across:
            return None
        widths.append(w)
        if tokens[i + 1] == "+":
            i += 2
            continue
        h = inches(tokens[i + 2]) if tokens[i + 1] == "X" and i + 2 < len(tokens) else None
        if h is None or h not in up:
            return None
        area, widths, i = area + sum(widths) * h / 144.0, [], i + 3
        if i < len(tokens):
            if tokens[i] != "+":
                return None
            i += 1
    if widths or i < len(tokens) or not area or abs(area - said) > AREA_TOL_SF:
        return None
    # the parentheses are kept as printed, a stray one dropped
    shown, depth = [], 0
    for ch in re.sub(r"\s+[Xx]\s+", " x ", lhs):
        depth += (ch == "(") - (ch == ")")
        if depth < 0:
            depth = 0
            continue
        shown.append(ch)
    return {"text": f"{''.join(shown).strip()} ({m.group(2)} SF)", "sf": said}


_GRILLE_NOUNS = {"GRILLE", "GRILLES", "LOUVER", "LOUVERS", "VENT", "VENTS"}
_GRILLE_WORDS = _GRILLE_NOUNS | {"ARCHITECTURAL", "ALUMINUM", "METAL", "STEEL", "DECORATIVE", "EXHAUST", "INTAKE",
                                 "FIXED", "WALL", "BRICK"}
_WINDOW_WORDS = {"CASEMENT", "FIXED", "AWNING", "HOPPER", "DOUBLE", "SINGLE", "HUNG", "SLIDING", "SLIDER", "PICTURE",
                 "TRANSOM", "TILT", "AND", "TURN", "WINDOW", "VENT"}
#: a word that says the unit is a window whatever else it says ("CASEMENT vent" is a window with a vent)
_OPERATION = _WINDOW_WORDS - {"FIXED", "VENT", "AND"}


def type_class(said: str) -> str:
    """"grille" | "window" | "unknown" for a panel's TYPE line. Closed vocabulary: every word must be understood."""
    words = [w for w in re.split(r"[^A-Z]+", str(said or "").upper()) if w]
    if words and set(words) & _GRILLE_NOUNS and set(words) <= _GRILLE_WORDS and not set(words) & _OPERATION:
        return "grille"
    return "window" if words and set(words) <= _WINDOW_WORDS else "unknown"


def _panel_type(words, x: float, bottom: float, half: float) -> Optional[str]:
    """What the panel's "TYPE:" line says, with the line under it when that continues it."""
    ltr = [w for w in words if w[5] == "ltr"]
    heads = [w for w in ltr if w[0].upper() == "TYPE:" and bottom < w[2] <= bottom + 130 and x - half - 40 <= w[1] < x]
    if not heads:
        return None
    head = max(heads, key=lambda w: w[1])

    def chain(start: float, y: float) -> List[Any]:
        out: List[Any] = []
        for w in sorted((w for w in ltr if abs(w[2] - y) < 4 and w[1] >= start - 2), key=lambda w: w[1]):
            if w[1] - (out[-1][3] if out else start) > 30 or w[0].endswith(":"):
                break
            out.append(w)
        return out
    said = chain(head[3], head[2])
    if not said:
        return None
    for start in (head[1], said[0][1]):
        under = [w for w in ltr if 4 <= w[2] - head[2] < 20 and abs(w[1] - start) < 6 and not w[0].endswith(":")]
        # a line that carries its own label ("GLASS: ...") is the next entry, not more of the type
        if under and not any(w[0].endswith(":") and abs(w[2] - under[0][2]) < 4 and head[1] - 8 <= w[1] < under[0][1]
                             for w in ltr):
            said = said + chain(under[0][1], under[0][2])
            break
    return " ".join(w[0] for w in said)


def _panel_unit(words, x: float, top: float, bottom: float, head_y: float, half: float) -> Tuple[Any, str]:
    """(unit size or None, what the size lines say)."""
    across, up = [], []
    for w in words:
        if abs(_cx(w) - x) <= half and head_y < w[2] < top - 4:
            v = inches(w[0])
            if v:
                (across if w[5] == "ltr" else up).append(v)
    lines: List[List[Any]] = []
    for w in sorted((w for w in words if w[5] == "ltr" and bottom - 2 <= w[2] <= bottom + 50
                     and abs(_cx(w) - x) <= half), key=lambda w: (w[2], w[1])):
        if lines and w[2] - lines[-1][0][2] < 6:
            lines[-1].append(w)
        else:
            lines.append([w])
    text = ""
    for line in lines:
        text = f"{text} {' '.join(w[0] for w in sorted(line, key=lambda w: w[1]))}".strip()
        if re.search(r"\bSF\b", text):
            break
    return unit_size(text, across, up), text


def read_captioned_panels(words) -> Optional[Dict[str, Any]]:
    """{"marks", "kinds", "entries", "why_not"} for a sheet of elevation panels, each headed by its mark bubble and
    captioned "UNIT SIZE"; None when the sheet has no such panels.

    ONE MARK A PANEL: the heading line of a panel is the highest line of labels over its caption and under the
    caption of the row above. A heading may name a second thing (the door beside a window): the marks are the
    labels of the letters most headings carry, and every panel must give exactly one, no two the same. A size
    that is not one plain width x height (a sum of parts) is not read."""
    caps = _captions(words)
    if len(caps) < PANELS_MIN:
        return None
    rows: List[float] = []
    for _x, top, _b in sorted(caps, key=lambda c: c[1]):
        if not rows or top - rows[-1] > 40:
            rows.append(top)
    labels = [w for w in words if w[5] == "ltr" and psm.is_label(w[0]) and any(ch.isdigit() for ch in w[0])]
    heads: List[List[Any]] = [[] for _ in caps]
    for i, (x, top, _bottom) in enumerate(caps):
        row = next(k for k, y in enumerate(rows) if abs(top - y) <= 40)
        above = rows[row - 1] if row else 0.0
        mine = []
        for w in labels:
            if not above < w[2] < top:
                continue
            same_row = [c for c in caps if abs(c[1] - rows[row]) <= 40]
            if abs(_cx(w) - x) > CAPTION_REACH_PT or min(same_row, key=lambda c: abs(c[0] - _cx(w)))[0] != x:
                continue
            mine.append(w)
        if mine:
            first = min(w[2] for w in mine)
            heads[i] = sorted((w for w in mine if w[2] - first <= 6), key=lambda w: w[1])

    def refuse(why: str) -> Dict[str, Any]:
        return {"marks": [], "kinds": {}, "entries": [], "why_not": why}
    letters = [re.match(r"[A-Z]+", psm.norm_label(w[0])).group(0) for h in heads for w in h]
    if not letters:
        return refuse(f"{len(caps)} panels but no mark heads any of them")
    major = max(set(letters), key=letters.count)
    marks: List[str] = []
    for h in heads:
        got = {psm.norm_label(w[0]) for w in h
               if re.match(r"[A-Z]+", psm.norm_label(w[0])).group(0) == major}
        if len(got) != 1:
            return refuse(f"a panel is headed by {len(got)} {major} marks: one mark a panel is needed")
        marks.append(got.pop())
    if len(set(marks)) != len(marks):
        return refuse("two panels are headed by the same mark")
    # DOOR OR WINDOW: the sheet's own "... SCHEDULE" line above the first panels
    first_head = min(w[2] for h in heads for w in h)
    said = set()
    for w in words:
        if w[5] == "ltr" and w[0].upper().startswith("SCHEDULE") and w[2] < first_head:
            line = " ".join(v[0] for v in words if v[5] == "ltr" and abs(v[2] - w[2]) < 6 and v[1] <= w[1])
            said.update(kind_of(line))
    entries, kinds = [], {}
    for i, ((x, top, bottom), mark) in enumerate(zip(caps, marks)):
        gaps = [abs(c[0] - x) for c in caps if abs(c[1] - top) <= 40 and c[0] != x]
        half = min(150.0, min(gaps) / 2) if gaps else 150.0
        unit, unit_said = _panel_unit(words, x, top, bottom, min(w[2] for w in heads[i]), half)
        under = sorted((w for w in words if w[5] == "ltr" and bottom - 2 <= w[2] <= bottom + 30
                        and abs(_cx(w) - x) <= 2 * CAPTION_REACH_PT), key=lambda w: (round(w[2] / 6), w[1]))
        line = _run_over([w for w in under if abs(w[2] - under[0][2]) < 5], x)
        text = " ".join(w[0] for w in line).split("=")[0]
        w_in, h_in = size_of(text)
        kind = next(iter(said)) if len(said) == 1 else _kind_for("", None, "", mark, "")
        kinds[mark] = kind
        entries.append({"mark": mark, "note": None, "kind": kind, "width_in": w_in, "height_in": h_in,
                        "size_text": text.strip() if w_in else None, "type": _panel_type(words, x, bottom, half),
                        "rating": None, "unit": unit, "unit_said": unit_said})
    order = sorted(range(len(marks)), key=lambda i: int(re.sub(r"\D", "", marks[i]) or 0))
    return {"marks": [marks[i] for i in order], "kinds": kinds, "entries": [entries[i] for i in order],
            "why_not": None}
