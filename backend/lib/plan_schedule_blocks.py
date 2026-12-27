"""A DOOR OR WINDOW SCHEDULE PRINTED IN BLOCKS, read from the words and the ruled lines of its sheet.

    read_blocks(words, rules)          every door or window schedule whose one heading stands over blocks of rows
    merged(found, words, rules, as_schedules)   the table finder's tables, with those schedules in place of their pieces

A schedule of a whole building is often ruled as one block per floor: the heading once, then "CELLAR" and its doors,
"1ST FLOOR" and its doors, a last block of one row, "Grand total: 48". The table finder returns each block as a table of
its own, and a table's first row was then taken for its heading: every floor lost its first door AND its mark column.

THE RULES, for any office's drawing:
  * a heading is a line of heading WORDS (closed list below) that names the marks and at least two other columns, one of them
    a size. A line holding a mark with a size, or any figure, is data and is never a heading;
  * every row under it whose words stand in the same columns belongs to it, whatever is ruled or printed between two blocks:
    a floor's name, the heading again, the schedule's own title;
  * a line that is neither ends the plain reading; after it a row is taken only with a mark and its size in their columns;
  * another schedule's heading or title ends it for good;
  * a row that has a size but no mark that can be read is kept as unread, never dropped;
  * a total the schedule prints is kept beside the rows (lib.plan_openings compares the two).

It never replaces a table the finder read as well or better: `merged` keeps that one, unchanged.

Pure: no database, no PDF, no model.
"""
from __future__ import annotations

import re
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from lib import plan_schedule_any as psa
from lib import plan_schedule_marks as psm

#: the headings of a door or window schedule beside its marks. Closed.
_SIZE_HEAD = re.compile(
    r"(?i)^(?:(?:door|window|opening|unit|panel|leaf|overall|nominal|frame|rough|r\.?o\.?|masonry)\s+)*"
    r"(?:size|sizes|width|height|hgt|ht|w|h|w\s*x\s*h)\.?(?:\s*\(.{0,20}\))?$")
_OTHER_HEAD = re.compile(
    r"(?i)^(?:(?:door|window|frame|panel|fire|energy|sound|stc|glass|glazing|hardware|hdw\.?|opening|unit|total|room|floor)\s+)?"
    r"(?:type|style|operation|description|desc\.?|function|use|area|room|location|loc\.?|material|mat'?l\.?|finish|frame|door|"
    r"thickness|thk\.?|rating|ratings|rated|label|hardware|hdw\.?|set|glass|glazing|manufacturer|manuf\.?|mfr\.?|mfg\.?|model|"
    r"count|qty\.?|quantity|total|remarks?|notes?|comments?|detail|details|head|jamb|sill|saddle|threshold|level|floor|"
    r"u-?(?:value|factor)|shgc|vt|vlt|swing|hand|color|colour|undercut|louver|elevation|elev\.?|name|from|to|leaf|leaves)"
    r"(?:\s*(?:no|#|set|type)\.?)?(?:\s*\(.{0,20}\))?$")
_TOTAL = re.compile(r"(?i)^(?:grand\s+|sub\s*-?\s*)?total(?:\s+(?:number|no\.?|count|qty\.?|quantity|of|doors?|windows?))*\s*[:=]?\s*(\d{1,4})$")
_SUBTOTAL = re.compile(r"(?i)^sub")

#: what a line between two blocks may say: a part of the building, in words of this list only
_PLACE = {"FLOOR", "FLOORS", "FL", "FLR", "LEVEL", "LEVELS", "CELLAR", "BASEMENT", "SUBCELLAR", "SUB-CELLAR", "ROOF", "BULKHEAD", "MEZZANINE",
          "PENTHOUSE", "BUILDING", "BLDG", "TOWER", "WING", "GROUND", "ATTIC", "INTERIOR", "EXTERIOR", "APARTMENT", "APARTMENTS",
          "UNIT", "UNITS", "LOBBY", "STAIR", "STAIRS"}
_BESIDE = {"DOOR", "DOORS", "WINDOW", "WINDOWS", "THRU", "THROUGH", "TO", "AND", "&", "-", "TYPICAL", "TYP", "UPPER", "LOWER", "MAIN",
           "COMMON", "AREA", "AREAS", "PUBLIC", "PLAN", "SUB", "FIRST", "SECOND", "THIRD", "FOURTH", "FIFTH", "SIXTH", "SEVENTH",
           "EIGHTH", "NINTH", "TENTH"}
_ORDINAL = re.compile(r"^(?:\d{1,2}(?:ST|ND|RD|TH)?|[A-F])$")

#: one mark of several leaves or units built together: W5-2/W6, W6-W5-W6. Only a mark column gives one.
COMPOSITE = psm.COMPOSITE
#: points: how far a word may stand over a column's rule
EDGE_PT = 1.5
#: a cell taller than this many lines of its own lettering is not a row of a schedule
_ROW_LINES = 8.0


class _W(tuple):
    """(text, x0, top, x1, bottom)"""
    @property
    def cx(self):
        return (self[1] + self[3]) / 2

    @property
    def cy(self):
        return (self[2] + self[4]) / 2

    @property
    def h(self):
        return self[4] - self[2]


def _words(words: Sequence[Any]) -> List[_W]:
    out = []
    for w in words or []:
        if isinstance(w, dict):
            w = (w.get("text"), w.get("x0"), w.get("top"), w.get("x1"), w.get("bottom"))
        text = str(w[0] or "").strip()
        if text:
            out.append(_W((text, float(w[1]), float(w[2]), float(w[3]), float(w[4]))))
    return out


def _lines(ws: Sequence[_W]) -> List[List[_W]]:
    """The words of each printed line, left to right, top to bottom."""
    out: List[List[_W]] = []
    for w in sorted(ws, key=lambda w: (w.cy, w[1])):
        if out and abs(out[-1][0].cy - w.cy) <= 0.4 * max(1.0, min(w.h, out[-1][0].h)):
            out[-1].append(w)
        else:
            out.append([w])
    return [sorted(x, key=lambda w: w[1]) for x in out]


def _text(ws: Sequence[_W]) -> str:
    return " ".join(w[0] for w in ws)


def _printed(ws: Sequence[_W]) -> str:
    """The text of one cell, its lines one after another."""
    return " ".join(_text(x) for x in _lines(ws))


def is_mark_head(text: str) -> bool:
    t = psa._head(text)
    return bool(t) and bool(psa._STRONG.match(t) or psa._WEAK.match(t))


def is_head(text: str) -> bool:
    t = psa._head(text)
    return bool(t) and bool(is_mark_head(t) or _SIZE_HEAD.match(t) or _OTHER_HEAD.match(t))


def mark_of(cell: str) -> Optional[str]:
    """The mark a mark cell prints, alone or with a listed note; None for a word, a size or nothing."""
    got = psa.code_of(cell)
    if got is None or not (any(c.isdigit() for c in got[0]) or len(got[0]) <= 2):
        return None
    return got[0]


def is_place(text: str) -> bool:
    """A line that only names a part of the building: every word is on the list."""
    toks = [t for t in re.split(r"[\s,/]+", text.upper().strip(" :.")) if t]
    return bool(toks) and any(t.strip(".:") in _PLACE for t in toks) and all(
        t.strip(".:") in _PLACE or t.strip(".:") in _BESIDE or _ORDINAL.match(t.strip(".:")) or re.fullmatch(r"\d{1,2}(?:ST|ND|RD|TH)?-\d{1,2}(?:ST|ND|RD|TH)?", t)
        for t in toks)


class Rules:
    """The sheet's straight ruled lines."""

    def __init__(self, segments: Sequence[Sequence[float]] = ()):
        self.v: List[Tuple[float, float, float]] = []
        self.h: List[Tuple[float, float, float]] = []
        for x0, y0, x1, y1 in segments or ():
            x0, x1, y0, y1 = min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1)
            if x1 - x0 <= 1.5 and y1 - y0 >= 4:
                self.v.append(((x0 + x1) / 2, y0, y1))
            elif y1 - y0 <= 1.5 and x1 - x0 >= 4:
                self.h.append(((y0 + y1) / 2, x0, x1))
            elif y1 - y0 >= 4 and x1 - x0 >= 4:             # a drawn box is its four sides
                self.v += [(x0, y0, y1), (x1, y0, y1)]
                self.h += [(y0, x0, x1), (y1, x0, x1)]
        self.v.sort()
        self.h.sort()

    def across(self, y: float, lo: float, hi: float) -> List[float]:
        """The x of every upright rule crossing the level y between lo and hi, one for a doubled line."""
        out: List[float] = []
        for x, y0, y1 in self.v:
            if lo <= x <= hi and y0 - 1 <= y <= y1 + 1 and not (out and x - out[-1] <= 2.0):
                out.append(x)
        return out

    def band(self, x: float, y: float) -> Optional[Tuple[float, float]]:
        """The level rules over and under (x, y)."""
        ys = [v for v, x0, x1 in self.h if x0 - 1 <= x <= x1 + 1]
        up, down = [v for v in ys if v <= y], [v for v in ys if v > y]
        return (max(up), min(down)) if up and down else None


def _heading_runs(line: List[_W]) -> List[List[Tuple[str, List[_W]]]]:
    """The runs of heading phrases printed on one line, by the longest phrase of the closed list at each place. A run starts at
    a heading that names marks, and a second such "DOOR NO." starts the next table's."""
    runs: List[List[Tuple[str, List[_W]]]] = []
    cur: List[Tuple[str, List[_W]]] = []
    i = 0
    while i < len(line):
        for n in (4, 3, 2, 1):
            part = line[i:i + n]
            if len(part) == n and all(b[1] - a[3] <= 0.9 * a.h for a, b in zip(part, part[1:])) and is_head(_text(part)):
                break
        else:
            if cur:
                runs.append(cur)
            cur, i = [], i + 1
            continue
        text = _text(part)
        if cur and text.upper() == cur[0][0].upper():
            runs.append(cur)
            cur = []
        cur.append((text, part))
        i += n
    if cur:
        runs.append(cur)
    return runs


def _good_heading(texts: Sequence[str]) -> bool:
    texts = [t for t in texts if t]
    return (len(texts) >= 3 and sum(is_head(t) for t in texts) >= max(3, 0.6 * len(texts)) and any(_SIZE_HEAD.match(psa._head(t)) for t in texts)
            and any(is_mark_head(t) for t in texts) and not any(psa.inches(t) or (mark_of(t) and any(c.isdigit() for c in t)) for t in texts))


def _ruled_columns(run, ws: Sequence[_W], rules: Rules) -> Optional[Dict[str, Any]]:
    """The heading's ruled cells: every upright rule across it, and every word inside, a heading on two lines too."""
    first, last = run[0][1][0], run[-1][1][-1]
    y = first.cy
    xs = rules.across(y, first[1] - 400, last[3] + 400)
    left = [x for x in xs if x <= first[1] + EDGE_PT]
    right = [x for x in xs if x >= last[3] - EDGE_PT]
    if not left or not right:
        return None
    band = rules.band(first.cx, y)
    if band is None or band[1] - band[0] > _ROW_LINES * max(4.0, first.h):
        return None
    edges = [x for x in xs if left[-1] <= x <= right[0]]
    # (the columns go on, to either side, while the cell beside is a heading of the same line)
    def cell(a: float, b: float) -> List[_W]:
        return [w for w in ws if a < w.cx < b and band[0] < w.cy < band[1]]
    for x in right[1:]:
        got = _printed(cell(edges[-1], x))
        if not is_head(got) or (is_mark_head(got) and got.upper() == run[0][0].upper()):
            break
        edges.append(x)
    for x in reversed(left[:-1]):
        got = _printed(cell(x, edges[0]))
        if not is_head(got):
            break
        edges.insert(0, x)
    cells = [_printed(cell(a, b)) for a, b in zip(edges, edges[1:])]
    if len(edges) < 4 or sum(1 for c in cells if not c) > 1 or not _good_heading(cells):
        return None
    if any(w[1] < x - EDGE_PT and w[3] > x + EDGE_PT for _t, part in run for w in part for x in edges):
        return None                                         # a rule through a word: not this line's columns
    return {"edges": edges, "heads": cells, "top": band[0], "bottom": band[1], "ruled": True}


def _open_columns(run, ws: Sequence[_W]) -> Optional[Dict[str, Any]]:
    """Columns with no upright rules: between two headings runs a strip no word of any row stands in."""
    first = run[0][1][0]
    heads = [t for t, _p in run]
    if not _good_heading(heads):
        return None
    top, bottom = min(w[2] for _t, p in run for w in p), max(w[4] for _t, p in run for w in p)
    spans = [(p[0][1], p[-1][3]) for _t, p in run]
    lo, hi = spans[0][0] - 3 * first.h, spans[-1][1] + 6 * first.h
    mark = next(i for i, t in enumerate(heads) if is_mark_head(t))
    rows = []
    for line in _lines([w for w in ws if w[2] > bottom - 1 and lo <= w.cx <= hi]):
        at = [w for w in line if w[1] < spans[mark][1] + first.h and w[3] > spans[mark][0] - first.h]
        if at and mark_of(_text(at)) and len(line) >= 3:
            rows.append(line)
    if not rows:
        return None
    seen = [(w[1], w[3]) for line in rows for w in line] + spans
    edges = [min(a for a, _b in seen if a >= lo) - 1]
    for (a0, a1), (b0, b1) in zip(spans, spans[1:]):
        marks = sorted((max(x0, (a0 + a1) / 2), min(x1, (b0 + b1) / 2)) for x0, x1 in seen if x1 > (a0 + a1) / 2 and x0 < (b0 + b1) / 2)
        best, end = (0.0, 0.0), (a0 + a1) / 2
        for x0, x1 in marks:
            best = max(best, (x0 - end, (x0 + end) / 2))
            end = max(end, x1)
        best = max(best, ((b0 + b1) / 2 - end, ((b0 + b1) / 2 + end) / 2))
        if best[0] < 3.0:
            return None
        edges.append(best[1])
    edges.append(max(b for a, b in seen if a >= edges[-1] - 1 and b <= hi + 200) + 1)
    return {"edges": edges, "heads": heads, "top": top, "bottom": bottom, "ruled": False}


def _title_over(t: Dict[str, Any], ws: Sequence[_W]) -> Optional[str]:
    """The line naming a door or window schedule directly over the heading, nothing printed in between."""
    x0, x1 = t["edges"][0], t["edges"][-1]
    size = max(6.0, min(t["bottom"] - t["top"], 20.0))
    for line in reversed(_lines([w for w in ws if w[4] <= t["top"] + 2 and w[2] >= t["top"] - 4 * size and x0 - 5 <= w.cx <= x1 + 5])):
        text = _text(line)
        return text if psa.kind_of(text) and psa._SCHEDULE_WORD.search(text) and not psa.is_hardware(text) else None
    return None


def _strong(cells: Sequence[str], heads: Sequence[str]) -> bool:
    """A size in every size column (one at least)."""
    held = [c for c, h in zip(cells, heads) if _SIZE_HEAD.match(psa._head(h))]
    return bool(held) and all(psa.inches(c) or all(psa.size_of(c)) for c in held)


def _body(t: Dict[str, Any], ws: Sequence[_W], rules: Rules) -> None:
    """The rows under one heading, into `t`."""
    edges, heads = t["edges"], t["heads"]
    at = next(i for i, h in enumerate(heads) if is_mark_head(h) and psa._STRONG.match(psa._head(h))) if any(
        psa._STRONG.match(psa._head(h)) for h in heads if h) else next(i for i, h in enumerate(heads) if h and is_mark_head(h))
    ncol = len(heads)

    def split(line: Sequence[_W]) -> List[str]:
        return [_printed([w for w in line if a <= w.cx < b]) for a, b in zip(edges, edges[1:])]
    below = [w for w in ws if w.cy > t["bottom"] and edges[0] < w.cx < edges[-1]]
    used: set = set()
    rows: List[Tuple[float, List[str]]] = []
    ends, totals, unread, broken, last, place, places = t["bottom"], [], [], False, None, "", []
    for line in _lines(below):
        line = [w for w in line if id(w) not in used]
        if not line:
            continue
        text = _text(line)
        cells = split(line)
        if is_place(text):
            place = text                                    # the rows under it are that floor's
            continue
        if (psa._HEADING_WORD.match(text.upper()) is None and re.fullmatch(r"\d", text) and not cells[at]):
            continue
        m = _TOTAL.match(text)
        if m:
            if not _SUBTOTAL.match(text):
                totals.append(int(m.group(1)))
            continue
        if psa._SCHEDULE_WORD.search(text) and len(line) <= 8:
            if re.sub(r"\W+", "", psa._CONTINUED.sub("", text)).upper() == re.sub(r"\W+", "", psa._CONTINUED.sub("", t["name"])).upper():
                continue
            break
        if sum(1 for c in cells if c and is_head(c)) >= 3:
            if [c.upper() for c in cells if c] == [h.upper() for h in heads if h]:
                continue                                    # the heading again over the next block
            break
        mark = mark_of(cells[at])
        band = rules.band((edges[at] + edges[at + 1]) / 2, line[0].cy) if t["ruled"] else None
        if band and band[1] - band[0] <= _ROW_LINES * max(4.0, line[0].h):
            whole = [w for w in below if band[0] < w.cy < band[1]]
            wider = split(whole)
            if mark_of(wider[at]):                          # (the mark of a tall row stands on another line of it)
                line, cells, mark = whole, wider, mark_of(wider[at])
        if mark and sum(1 for c in cells if c) >= 2 and (not broken or _strong(cells, heads)):
            rows.append((line[0].cy, cells))
            places.append(place)
            used |= {id(w) for w in line}
            ends, last = max(ends, max(w[4] for w in line)), max(w[4] for w in line)
            continue
        if not mark and _strong(cells, heads) and sum(1 for c in cells if c) >= max(3, ncol // 2):
            unread.append(" | ".join(c for c in cells if c)[:120])
            ends = max(ends, line[0][4])
            continue
        if not cells[at] and rows and not broken and last is not None and line[0][2] - last <= 0.6 * line[0].h and not t["ruled"]:
            rows[-1] = (rows[-1][0], [f"{a} {b}".strip() for a, b in zip(rows[-1][1], cells)])     # a cell on two lines
            last = line[0][4]
            continue
        if re.fullmatch(r"\d", text):                       # a revision triangle's number, over the table
            continue
        broken = True
    t.update(rows=[r for _y, r in rows], places=places, mark=at, totals=totals, unread=unread, bbox=[edges[0], t["top"], edges[-1], ends])


def read_blocks(words: Sequence[Any], rules: Any = ()) -> List[Dict[str, Any]]:
    """[{"name", "columns", "rows", "bbox", "marks", "printed_total"?, "unread_rows"?}] of a sheet, left to right."""
    ws = _words(words)
    rules = rules if isinstance(rules, Rules) else Rules(rules)
    out: List[Dict[str, Any]] = []
    for line in _lines(ws):
        for run in _heading_runs(line):
            start = next((i for i, (t, _p) in enumerate(run) if is_mark_head(t)), None)
            if start is None or len(run) < 2:
                continue
            t = _ruled_columns(run, ws, rules) or _open_columns(run, ws)
            if t is None or any(o["edges"][0] - 2 <= t["edges"][0] < o["edges"][-1] and o["top"] - 1 <= t["top"] <= o["bbox"][3] for o in out):
                continue
            name = _title_over(t, ws)
            if name is None:
                said = [k for h in t["heads"] for k in psa.kind_of(h) if is_mark_head(h)]
                if len(set(said)) != 1:
                    continue
                name = f"{said[0].upper()} SCHEDULE"
            t["name"] = name
            _body(t, ws, rules)
            if t["rows"]:
                out.append(t)
    # a floor's rows that run on in the next column stand under the heading at the foot of the last one
    out.sort(key=lambda t: (t["bbox"][0], t["bbox"][1]))
    for before, t in zip(out, out[1:]):
        if before["heads"] == t["heads"] and before["name"] == t["name"] and before["bbox"][2] <= t["bbox"][0] + 2 and before["places"][-1]:
            n = next((i for i, p in enumerate(t["places"]) if p), len(t["places"]))
            t["places"][:n] = [before["places"][-1]] * n
    done = []
    for t in out:
        done.append({"name": t["name"], "columns": t["heads"], "rows": t["rows"], "bbox": t["bbox"],
                     "marks": [mark_of(r[t["mark"]]) for r in t["rows"]],
                     **({"printed_total": t["totals"][-1]} if t["totals"] else {}),
                     **({"row_places": [[mark_of(r[t["mark"]]), p] for r, p in zip(t["rows"], t["places"])]} if any(t["places"]) else {}),
                     **({"unread_rows": t["unread"]} if t["unread"] else {})})
    return done


#: what a block says beside its rows, kept on the schedule's record: the total it prints, the rows whose mark is not read, the
#: heading each row stands under ("2ND FLOOR"), and the count by type printed beside it
KEPT = ("printed_total", "unread_rows", "row_places", "type_counts")
_TYPE_COUNT = re.compile(r"(?i)^(?:(?:total|number\s+of)\s+)*(door|window)s?(?:\s+(?:type|total))*\s+count(?:\s+by\s+type)?$|^(?:total|number\s+of)\s+(door|window)s?$")


def type_counts(schedules: Sequence[Dict[str, Any]]) -> Dict[str, List[List[Any]]]:
    """{"door": [["D3", 24], ...]}: the table that prints how many there are of each type, beside a schedule that lists them one by
    one. Only a table of two columns, headed TYPE and COUNT, with a type and a number on every row."""
    out: Dict[str, List[List[Any]]] = {}
    for s in schedules:
        m = _TYPE_COUNT.match(str(s.get("name") or "").strip())
        heads = [psa._head(h).upper() for h in s.get("columns") or []]
        if not m or len(heads) != 2 or heads[0] not in ("TYPE", "DOOR TYPE", "WINDOW TYPE", "MARK") or heads[1] not in ("COUNT", "QTY", "QUANTITY", "TOTAL"):
            continue
        rows = [[str(c or "").strip().upper() for c in r] for r in s.get("rows") or [] if any(str(c or "").strip() for c in r)]
        rows = [r for r in rows if not re.fullmatch(r"(?:GRAND )?TOTAL.*", r[0])]
        if rows and all(len(r) == 2 and r[0] and r[1].isdigit() for r in rows) and len({r[0] for r in rows}) == len(rows):
            out.setdefault((m.group(1) or m.group(2)).lower(), []).extend([r[0], int(r[1])] for r in rows)
    return out


def with_type_counts(schedules: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """A page's schedules, the first door (or window) schedule with the count by type the page prints beside it."""
    out = list(schedules)
    for kind, rows in type_counts(out).items():
        i = next((i for i, s in enumerate(out) if psa.kind_of(str(s.get("name") or "")) == [kind] and not _TYPE_COUNT.match(str(s.get("name") or "").strip())
                  and len(s.get("columns") or []) > 2), None)
        if i is not None:
            out[i] = dict(out[i], type_counts=rows)
    return out


def _inside(b: Sequence[float], a: Sequence[float]) -> bool:
    """Most of `b` is within `a`."""
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    area = max((b[2] - b[0]) * (b[3] - b[1]), 1.0)
    return w > 0 and h > 0 and w * h >= 0.7 * area


def _finder_marks(schedules: Sequence[Dict[str, Any]]) -> Dict[str, List[str]]:
    """{mark: its row} of what the finder's own tables give."""
    out: Dict[str, List[str]] = {}
    for s in schedules:
        cands = psa.mark_columns(s.get("columns") or [], s.get("rows") or [])
        if len(cands) == 1 and psa.kind_of(s.get("name") or "") and psa._SCHEDULE_WORD.search(s["name"]):
            for m, n in zip(cands[0]["marks"], cands[0]["rows"]):
                out[m] = s["rows"][n]
    return out


def merged(found: List[Dict[str, Any]], words: Sequence[Any], rules: Any,
           as_schedules: Callable[[List[Dict[str, Any]]], List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    """The finder's tables, with each schedule read in blocks standing in place of the pieces it was found in. A schedule the
    finder gives every mark of is left exactly as it is."""
    try:
        blocks = read_blocks(words, rules)
    except Exception:                                       # the finder's own reading stands
        return found
    out = list(found)
    for b in blocks:
        inside = [t for t in out if "blocks" not in t and _inside(t.get("bbox") or (0, 0, 0, 0), b["bbox"])]
        have = _finder_marks(as_schedules(inside))
        mine = [m for m in b["marks"] if m]
        if not mine or set(mine) <= set(have) and not b.get("unread_rows"):
            own = {k: b[k] for k in KEPT if k != "unread_rows" and b.get(k) is not None}
            if own and inside:                              # its own total and its floors are kept beside the finder's rows
                for i, t in enumerate(out):
                    if t is inside[0]:
                        out[i] = dict(t, **own)
            continue
        entry = {"bbox": list(b["bbox"]), "rows": [[b["name"]], b["columns"], *b["rows"]], "blocks": b}
        if set(have) - set(mine):                           # the finder has a mark this reading lacks: both are kept
            out.append(entry)
            continue
        first = next((i for i, t in enumerate(out) if any(t is x for x in inside)), len(out))
        out.insert(first, entry)
        out = [t for t in out if not any(t is x for x in inside)]
    return out
