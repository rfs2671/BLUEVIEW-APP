"""Concrete columns counted by their SCHEDULE MARK, on any structural set.

A structural set names its columns twice: a COLUMN SCHEDULE (mark x floor -> size) and, on each framing plan, the mark beside or
inside the column's outline. This module reads both from geometry and real text alone:

  schedule   found by content on any sheet of the structural set: mark tokens in one line, floor names on the other axis, sizes
             ("12X24", 12"x24", 24" DIA.) in the cells. Either orientation; floors named in the rows or written on the level
             lines. Reinforcing is left out. "SEE PLAN", "VARIES" or a cell with no readable size is a named gap.
  plan       a mark of that schedule inside (or uniquely beside) a column-shaped closed outline or fill. Geometry decides;
             a layer name is only a hint. A count needs no scale.
  size       the schedule's cells for the story below and the story above the plan's floor. When the scale is proven the drawn
             size must agree within SIZE_TOL_IN, else it is a named contradiction and the column is not confirmed.

WHAT IS NEVER DROPPED (each is named, none is confirmed): a dashed outline, a mark with no outline, a column-like outline with no
mark, a mark that is not in the schedule, a schedule mark for the floor that no plan shows, a cell that cannot be read.
Shear walls (SW marks) are not columns.

Pure: PlanPage objects in, rows out. A set with no column schedule in real text is left exactly as it was.
"""
from __future__ import annotations

import ctypes
import logging
import math
import re
from collections import Counter, defaultdict
from statistics import median
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from lib import plan_column_ink as INK
from lib import plan_sheet_kind as K
from lib import plan_structural_concrete as SC

log = logging.getLogger(__name__)

SIZE_TOL_IN = 1.0
SIDE_MIN_IN, SIDE_MAX_IN, ASPECT_MAX = 6.0, 60.0, 5.0
#: without a proven scale, a column outline is no longer than this on paper (pt)
SIDE_MAX_PT, PLAN_MIN_PT = 90.0, 4.0
WORD_PT = 2.0                     # a mark's text may touch or just cross its outline
PLAN_PPI = (0.37, 6.1)            # points per inch of a 1/16" to a 1" = 1'-0" plan
STUB_PT = 1.2                     # a stroke shorter than this is a dot or a speckle, never part of a column's side
#: a mark stands beside an outline when the gap is at most this many text heights
BESIDE_H = 1.2

_MARK = re.compile(r"^(?:[A-Z]{1,3}-?)?\d{1,3}[A-Z]?$")
_NUM = r"(\d{1,2}(?:\.\d+)?)"
_RECT_SIZE = re.compile(rf'^{_NUM}"?[X×]{_NUM}"?(?:COL\.?)?$')
_FT_SIZE = re.compile(r"^(\d)'-?(\d{1,2})?\"?[X×](\d)'-?(\d{1,2})?\"?$")
_ROUND_SIZE = re.compile(rf'^(?:{_NUM}(?:"|IN\.?)?(?:Ø|⌀|PHI|DIA\.?|DIAM\.?|DIAMETER|ROUND|RND\.?|CIRC\.?)|(?:Ø|⌀|DIA\.?)\s?{_NUM}"?)$')
#: a schedule cell that repeats the cell above it, and one that says there is no column. Closed: any other words in a cell with
#: no size are a named gap
DITTO = frozenset({"DO", "DO.", "DITTO", "DITTO.", '"', "''", "\u201d", "\u201c", "\u3003"})
NO_COLUMN = frozenset({"-", "--", "\u2014", "\u2013", "N/A", "NONE"})
_DEFERRED = re.compile(r"\b(SEE\s*(PLAN|DWG|DETAIL|ARCH|NOTE)|VARIES|VAR\.|TBD|T\.B\.D)")


_DRAWING = re.compile(r"\b(PLANS?|FRAMING|FRMG|LAYOUTS?|DETAILS?|SECTIONS?|ELEVATIONS?|SCHEDULES?|NOTES?|SEE)\b")
#: a sheet or a heading that says it is the column schedule (steel columns are not counted here)
_CLAIMS = re.compile(r"^(?:(?:CONCRETE|REINFORCED|R\.? ?C\.?|TYPICAL|TYP\.?|BUILDING)\s+)*COLL?(?:UMNS?|S?\.)\s*(?:(?:&|AND)\s*\w+\s+|REINF\w*\.?\s+)?SCHED(?:ULES?|\.)?\b"
                     r"|^SCHEDULE OF (?:CONCRETE )?COLUMNS?\b")


# ══════════════════════════════════════════════════════════════════════════
# text
# ══════════════════════════════════════════════════════════════════════════

def norm_mark(t: str) -> str:
    """"C-01" -> "C1", "01" -> "1": the separator and leading zeros are not part of a mark."""
    m = re.match(r"^([A-Z]*)-?0*(\d+)([A-Z]?)$", t.upper().strip())
    return (m.group(1) + m.group(2) + m.group(3)) if m else t.upper().strip()


def _family(mark: str) -> str:
    return re.match(r"[A-Z]*", mark).group()


def is_wall_mark(mark: str) -> bool:
    return mark.startswith(("SW", "W", "FW"))


def marks_in(text: str) -> List[str]:
    """The marks one header cell prints ("C1, C3 & C5"), or [] when any part is not a mark."""
    parts = [p.strip() for p in re.split(r"\s*(?:,|/|&|\bAND\b)\s*", text.upper().strip()) if p.strip()]
    return [norm_mark(p) for p in parts] if parts and all(_MARK.match(p) for p in parts) else []


def parse_size(text: str) -> Optional[Tuple]:
    """("rect", short, long) or ("round", dia) in inches, else None."""
    s = re.sub(r"\s+", "", text.upper()).replace("”", '"').replace("’", "'")
    m = _RECT_SIZE.match(s)
    if m:
        a, b = float(m.group(1)), float(m.group(2))
        if SIDE_MIN_IN <= min(a, b) and max(a, b) <= 96:
            return ("rect", min(a, b), max(a, b))
        return None
    m = _FT_SIZE.match(s)
    if m:
        a = 12 * int(m.group(1)) + int(m.group(2) or 0)
        b = 12 * int(m.group(3)) + int(m.group(4) or 0)
        return ("rect", float(min(a, b)), float(max(a, b))) if SIDE_MIN_IN <= min(a, b) and max(a, b) <= 96 else None
    m = _ROUND_SIZE.match(s)
    if m:
        d = float(m.group(1) or m.group(2))
        return ("round", d) if SIDE_MIN_IN <= d <= 96 else None
    return None


def size_text(size: Tuple) -> str:
    g = lambda v: f"{v:g}"                                              # noqa: E731
    return f'{g(size[1])}" DIA' if size[0] == "round" else f"{g(size[1])}X{g(size[2])}"


def floor_label(text: str) -> Optional[str]:
    """The level token a schedule's floor label names, else None. Uses the title parser; adds only the schedule shorthands."""
    s = re.sub(r"\s+", " ", text.upper().replace(".", " ")).strip()
    s = re.sub(r"\b(EL|ELEV)\b [+\-]?\d.*$", "", s).strip()
    if _DRAWING.search(s):                                               # the title of a drawing, not the name of a row
        return None
    if not s or len(s) > 40:
        return None
    if re.fullmatch(r"(FOUNDATION|FDN)( .*)?", s):
        return "FOUNDATION"
    if re.fullmatch(r"(BHR|BH ROOF|BULKHEAD ROOF)", s):
        return "BULKHEAD_ROOF"
    if re.fullmatch(r"(BH|BULKHEAD)", s):
        return "BULKHEAD"
    if re.fullmatch(r"(ELEVATOR|ELEV|EBH)( BULKHEAD| BH)?( ROOF)?", s):
        return "ELEVATOR_BULKHEAD"
    if re.fullmatch(r"STAIRS? (BULKHEAD|BH)( ROOF)?", s):
        return "STAIR_BULKHEAD"
    s = re.sub(r"\bFL\b|\bFLR\b", "FLOOR", s)
    m = re.fullmatch(r"(?:FLOOR|LEVEL) ?(\d{1,2})", s)
    if m:
        return f"FLOOR_{int(m.group(1))}"
    got = K.floors_of(s)
    return got[0] if len(got) == 1 else None


def phrases(page) -> List[dict]:
    """Words of one direction on one line joined while the gap is under a character height: {"text", "box", "dir"}."""
    groups: Dict[str, list] = defaultdict(list)
    for t, x0, top, x1, bot, d in page.directed_word_boxes:
        groups[d].append((t, x0, top, x1, bot))
    out = []
    for d, words in groups.items():
        flat = d in ("ltr", "rtl")
        cross = (lambda w: (w[2] + w[4]) / 2) if flat else (lambda w: (w[1] + w[3]) / 2)
        h_of = (lambda w: w[4] - w[2]) if flat else (lambda w: w[3] - w[1])
        along = {"ltr": lambda w: (w[1], w[3]), "rtl": lambda w: (-w[3], -w[1]),
                 "ttb": lambda w: (w[2], w[4]), "btt": lambda w: (-w[4], -w[2])}[d]
        words.sort(key=cross)
        lines: List[list] = []
        for w in words:
            if lines and abs(cross(w) - cross(lines[-1][-1])) <= 0.35 * h_of(w):
                lines[-1].append(w)
            else:
                lines.append([w])
        for line in lines:
            line.sort(key=lambda w: along(w)[0])
            run = [line[0]]
            for w in line[1:]:
                if along(w)[0] - along(run[-1])[1] <= 0.9 * h_of(w):
                    run.append(w)
                else:
                    out.append(_phrase(run, d))
                    run = [w]
            out.append(_phrase(run, d))
    return out


def _phrase(run, d) -> dict:
    return {"text": " ".join(w[0] for w in run), "dir": d,
            "box": (min(w[1] for w in run), min(w[2] for w in run), max(w[3] for w in run), max(w[4] for w in run))}


def _centre(b) -> Tuple[float, float]:
    return (b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0


# ══════════════════════════════════════════════════════════════════════════
# the schedule
# ══════════════════════════════════════════════════════════════════════════

def _axis_rules(page) -> Tuple[list, list]:
    """(horizontal, vertical) straight strokes as (position, from, to), collinear pieces joined."""
    h, v = defaultdict(list), defaultdict(list)
    for d in page.drawings:
        for it in d["items"]:
            if it[0] != "l":
                continue
            (x1, y1), (x2, y2) = it[1], it[2]
            if abs(y1 - y2) < 0.3 and abs(x2 - x1) > 3:
                h[round(y1)].append((min(x1, x2), max(x1, x2), y1))
            elif abs(x1 - x2) < 0.3 and abs(y2 - y1) > 3:
                v[round(x1)].append((min(y1, y2), max(y1, y2), x1))

    def join(groups):
        out = []
        for runs in groups.values():
            runs.sort()
            lo, hi, p = runs[0]
            for a, b, q in runs[1:]:
                if a <= hi + 1.0:
                    hi = max(hi, b)
                else:
                    out.append((p, lo, hi))
                    lo, hi, p = a, b, q
            out.append((p, lo, hi))
        return out
    return join(h), join(v)


def _swap(b):
    return (b[1], b[0], b[3], b[2])


def read_schedule(page) -> Optional[Dict[str, Any]]:
    """The column schedule printed on this page, else None:
    {"marks": [mark], "levels": [level bottom->top], "cells": {mark: {level: size tuple}}, "gaps": [{mark, level, why}]}.
    A story is keyed by the level it STARTS at. Read in both orientations; the one that explains more size cells wins."""
    words = " ".join(w[0] for w in page.words).upper()
    if "COLUMN" not in words and "COL." not in words:
        return None
    ph = phrases(page)
    if not any(parse_size(p["text"]) for p in ph):
        return None
    hr, vr = _axis_rules(page)
    best = None
    for flip in (False, True):
        boxes = [(p["text"], _swap(p["box"]) if flip else p["box"]) for p in ph]
        got = _read_banded(boxes, vr if flip else hr, flip)
        if got and (best is None or got["score"] > best["score"]):
            best = got
    return best


def _read_banded(boxes, rules, flip) -> Optional[dict]:
    """A schedule set in more than one band on one sheet (marks C1..C4 over their rows, then C5..C8 over theirs): each band is
    read between its own line of marks and the next, so the whole schedule is read."""
    first = _read_oriented(boxes, rules, flip)
    if not first:
        return None
    heads = [first["header"]]
    for y, marks in first["lines"]:
        if all(not set(marks) & set(h[1]) and abs(y - h[0]) > 1 for h in heads) \
                and {_family(m) for m in marks} == {_family(m) for m in first["header"][1]}:
            heads.append((y, marks))
    if len(heads) == 1:
        return first
    heads.sort()
    sized = [_centre(b)[1] for t, b in boxes if parse_size(t)]
    under = sum(y > heads[0][0] for y in sized) * 2 >= len(sized)         # the marks stand over their rows, or under them
    edges = [h[0] for h in heads]
    parts = []
    for i, y in enumerate(edges):
        if under:
            lo, hi = y - 1.0, (edges[i + 1] - 1.0 if i + 1 < len(edges) else float("inf"))
        else:
            lo, hi = (edges[i - 1] + 1.0 if i else float("-inf")), y + 1.0
        got = _read_oriented([(t, b) for t, b in boxes if lo <= _centre(b)[1] <= hi], rules, flip)
        if got:
            parts.append(got)
    if len(parts) < 2 or sum(p["score"][0] for p in parts) < first["score"][0]:
        return first
    marks, levels, cells, gaps = [], [], {}, []
    for part in parts:
        marks += [m for m in part["marks"] if m not in marks]
        levels += [lv for lv in part["levels"] if lv not in levels]
        gaps += part["gaps"]
        for m, row in part["cells"].items():
            cells.setdefault(m, {}).update(row)
    boxes_ = [b for part in parts for b in part["tables"]]
    return dict(parts[0], proven=all(p["proven"] for p in parts), heads=[b for p in parts for b in p["heads"]], marks=marks, levels=sorted(levels, key=_level_rank), cells=cells, gaps=gaps, tables=boxes_,
                score=(sum(p["score"][0] for p in parts), len(levels)))


def _read_oriented(boxes, rules, flip) -> Optional[dict]:
    """Marks in one horizontal line, floor labels down the side. `rules` are the table's lines across the floor axis."""
    cands = []
    for text, b in boxes:
        ms = marks_in(text)
        if ms:
            cands.append((_centre(b), ms, b))
    cands.sort(key=lambda c: c[0][1])
    lines: List[list] = []
    for c in cands:
        if lines and c[0][1] - lines[-1][-1][0][1] <= 0.5 * min(c[2][3] - c[2][1], c[2][2] - c[2][0]):
            lines[-1].append(c)
        else:
            lines.append([c])
    sizes = [(t, b) for t, b in boxes if parse_size(t) or (len(t) <= 24 and _DEFERRED.search(t.upper()))]
    labels = [(floor_label(t), b) for t, b in boxes]
    labels = [(lv, b) for lv, b in labels if lv]
    if not sizes or not labels:
        return None
    best = None
    headers: List[tuple] = []
    for line in lines:
        line = sorted(line, key=lambda c: c[0][0])
        flat = [m for _c, ms, _b in line for m in ms]
        if len(flat) < 2 or len(set(flat)) < 0.9 * len(flat) or all(is_wall_mark(m) for m in flat):
            continue
        xs = [c[0][0] for c in line]
        # the width of a column of the table comes from two marks standing apart: "C1 & C2" alone on a line is no header
        steps = [b - a for a, b in zip(xs, xs[1:]) if b - a > 1.0]
        pitch = median(steps) if steps else 0.0
        if pitch <= 0:
            continue
        col_of = {}
        for k, (t, b) in enumerate(sizes):
            cx = _centre(b)[0]
            i = min(range(len(xs)), key=lambda i: abs(xs[i] - cx))
            if abs(xs[i] - cx) <= 0.6 * pitch:
                col_of[k] = i
        if len(col_of) < 2:
            continue
        # a header is a sorted list of names; a line of loads is not
        keys = [_natural(ms[0]) for _c, ms, _b in line]
        order = sum(a < b for a, b in zip(keys, keys[1:])) / max(len(keys) - 1, 1)
        if order < 0.6:
            continue
        score = (len(col_of), order, len(flat))
        headers.append((line[0][0][1], tuple(flat)))
        if best is None or score > best[0]:
            best = (score, line, xs, pitch, col_of)
    if best is None:
        return None
    score, line, xs, pitch, col_of = best
    # ── the floor axis: the labels standing in one column outside the marks ──
    outside = [(lv, b) for lv, b in labels if _centre(b)[0] < xs[0] - 0.5 * pitch or _centre(b)[0] > xs[-1] + 0.5 * pitch]
    if not outside:
        return None
    clusters: List[list] = []
    for lv, b in sorted(outside, key=lambda t: t[1][0]):
        for c in clusters:
            if min(b[2], c[0][1][2]) - max(b[0], c[0][1][0]) > 0:
                c.append((lv, b))
                break
        else:
            clusters.append([(lv, b)])
    col = max(clusters, key=lambda c: len({lv for lv, _ in c}))
    in_columns = [_centre(b)[1] for t, b in boxes
                  if min(abs(x - _centre(b)[0]) for x in xs) <= 0.6 * pitch and
                  (parse_size(t) or t.strip().upper() in DITTO | NO_COLUMN or len(t) <= 24 and _DEFERRED.search(t.upper()))]
    col = _own_rows(_rows_with_cells(col, in_columns))
    seen: Dict[str, float] = {}
    for lv, b in col:
        seen.setdefault(lv, _centre(b)[1])
    lab = sorted(seen.items(), key=lambda t: t[1])                      # (level, y) down the page
    if len(lab) < 1:
        return None
    ys = [y for _l, y in lab]
    lab_pitch = median([b - a for a, b in zip(ys, ys[1:])]) if len(ys) > 1 else None
    offs = [min(abs(_centre(sizes[k][1])[1] - y) for y in ys) / lab_pitch for k in col_of] if lab_pitch else [0.0]
    on_lines = median(offs) > 0.3
    ups = sum(_level_rank(a[0]) > _level_rank(b[0]) for a, b in zip(lab, lab[1:]))
    top_is_high = ups * 2 >= len(lab) - 1
    bottom_up = list(reversed(lab)) if top_is_high else list(lab)
    levels = [lv for lv, _y in bottom_up]

    def cell_extent(k):
        x, y = _centre(sizes[k][1])
        above = [p for p, a, b in rules if a - 0.5 <= x <= b + 0.5 and p < y]
        below = [p for p, a, b in rules if a - 0.5 <= x <= b + 0.5 and p > y]
        return (max(above) if above else None), (min(below) if below else None)

    cells: Dict[str, Dict[str, tuple]] = defaultdict(dict)
    gaps: List[dict] = []
    def cell_extent_at(x, y):
        above = [p for p, a, b in rules if a - 0.5 <= x <= b + 0.5 and p < y]
        below = [p for p, a, b in rules if a - 0.5 <= x <= b + 0.5 and p > y]
        return (max(above) if above else None), (min(below) if below else None)

    def stories_of(x, y, top, bot) -> List[str]:
        stories: List[str] = []
        if on_lines:
            # level lines: the label's y is the line; a story runs from one label up to the next
            for (lo, ylo), (_hi, yhi) in zip(bottom_up, bottom_up[1:]):
                a, z = sorted((ylo, yhi))
                e0 = top if top is not None else y - 1
                e1 = bot if bot is not None else y + 1
                if min(z, e1) - max(a, e0) > 0.5 * min(z - a, e1 - e0 if top is not None and bot is not None else z - a):
                    stories.append(lo)
            if not stories:
                stories = [lo for (lo, ylo), (_h, yhi) in zip(bottom_up, bottom_up[1:]) if min(ylo, yhi) <= y <= max(ylo, yhi)]
        else:
            if top is not None and bot is not None:
                stories = [lv for lv, ly in lab if top <= ly <= bot]
            if not stories and lab:
                lv, ly = min(lab, key=lambda t: abs(t[1] - y))
                if lab_pitch is None or abs(ly - y) <= 0.5 * lab_pitch:
                    stories = [lv]
        return stories

    top_y, bot_y = _table_rows(line, col, xs, pitch, lab_pitch, rules)
    # a size printed outside the table is a callout on the drawing, not a cell of it
    col_of = {k: i for k, i in col_of.items() if top_y <= _centre(sizes[k][1])[1] <= bot_y}
    where: Dict[Tuple[str, str], float] = {}
    printed: Dict[Tuple[str, str], list] = defaultdict(list)             # every size one cell prints, once each
    for k, i in sorted(col_of.items(), key=lambda t: _centre(sizes[t[0]][1])[1]):
        text, b = sizes[k]
        x, y = _centre(b)
        size = parse_size(text)
        stories = stories_of(x, y, *cell_extent(k))
        for m in line[i][1]:
            if is_wall_mark(m):
                continue
            if not stories and size is not None:
                gaps.append({"mark": m, "level": None, "why": f"the schedule cell {text!r} stands in no floor row"})
            for s in stories:
                if size is None:
                    # words that put the size off to another place: the column is there, its size is not
                    gaps.append({"mark": m, "level": s, "why": f"the schedule says {text!r}, not a size"})
                    cells[m].setdefault(s, None)
                    continue
                if size not in printed[(m, s)]:
                    printed[(m, s)].append(size)
                where[(m, s)] = y
    for (m, s), got in printed.items():
        cells[m][s] = got[0] if len(got) == 1 else None
        if len(got) > 1:
            gaps.append({"mark": m, "level": s, "why": f"the schedule prints {len(got)} sizes, "
                                                       + ", ".join(size_text(z) for z in got[:-1]) + f" and {size_text(got[-1])}"})
    marks = [m for _c, ms, _b in line for m in ms if not is_wall_mark(m)]
    marks = list(dict.fromkeys(marks))
    # a cell that holds reinforcing or other words but no readable size is a gap, never "no column here"
    claimed = {id(sizes[k][1]) for k in col_of}
    for text, b in boxes:
        if "#" not in text or id(b) in claimed:
            continue
        x, y = _centre(b)
        i = min(range(len(xs)), key=lambda i: abs(xs[i] - x))
        if abs(xs[i] - x) > 0.6 * pitch:
            continue
        above = [p for p, a, z in rules if a - 0.5 <= x <= z + 0.5 and p < y]
        below = [p for p, a, z in rules if a - 0.5 <= x <= z + 0.5 and p > y]
        e0, e1 = (max(above) if above else y - 4 * (b[3] - b[1])), (min(below) if below else y + 4 * (b[3] - b[1]))
        has_size = any(e0 <= _centre(sb)[1] <= e1 and abs(_centre(sb)[0] - x) <= 0.6 * pitch for _t, sb in sizes)
        if has_size:
            continue
        for m in line[i][1]:
            if m in marks and lab:
                if on_lines:
                    s = next((lo for (lo, ylo), (_h, yhi) in zip(bottom_up, bottom_up[1:])
                              if min(ylo, yhi) <= y <= max(ylo, yhi)), None)
                else:
                    s = min(lab, key=lambda t: abs(t[1] - y))[0]
                if s and s not in cells[m]:
                    gaps.append({"mark": m, "level": s, "why": f"the cell has reinforcing ({text}) and no readable size"})
                    cells[m][s] = None
    # every other word standing in a mark's floor row where no size is: repeats the cell above, says there is no column, or is
    # asked. Read top of the sheet first, so a run of repeats carries down
    half = 0.5 * (lab_pitch or 2 * pitch)
    y_lo, y_hi = min(ys) - half, max(ys) + half
    head_y = line[0][0][1]
    label_boxes = {id(b) for _lv, b in col}
    for text, b in sorted(boxes, key=lambda t: _centre(t[1])[1]):
        x, y = _centre(b)
        word = text.strip().upper()
        if id(b) in claimed or id(b) in label_boxes or parse_size(text) or "#" in text or "@" in text \
                or not y_lo <= y <= y_hi or abs(y - head_y) <= (b[3] - b[1]):
            continue
        i = min(range(len(xs)), key=lambda i: abs(xs[i] - x))
        if abs(xs[i] - x) > 0.45 * pitch or (word not in DITTO and _DEFERRED.search(word)):
            continue
        for s_ in stories_of(x, y, *cell_extent_at(x, y)):
            for m in line[i][1]:
                if m not in marks or s_ in cells[m] or word in NO_COLUMN:
                    continue
                above = [(yy, cells[m][lv]) for (mm, lv), yy in where.items() if mm == m and yy < y - 1 and cells[m].get(lv)]
                near = max(above, key=lambda t: t[0]) if above else None
                if word in DITTO and near and not flip and y - near[0] <= 1.6 * (lab_pitch or 2 * pitch):
                    cells[m][s_] = near[1]
                    where[(m, s_)] = y
                elif word in DITTO:
                    gaps.append({"mark": m, "level": s_, "why": f"the cell says {text!r} and there is no size above it to repeat"})
                    cells[m][s_] = None
                elif not any(abs(_centre(sb)[0] - x) <= 0.45 * pitch and s_ in stories_of(*_centre(sb), *cell_extent_at(*_centre(sb)))
                             for _t, sb in sizes):
                    gaps.append({"mark": m, "level": s_, "why": f"the cell says {text!r}, which is not read as a size"})
                    cells[m][s_] = None
    lx0 = min(b[0] for _lv, b in col)
    right = max(xs) + 0.5 * pitch
    table = (min(lx0, xs[0] - 0.5 * pitch) - 4.0, top_y, right + 4.0, bot_y)
    # where the table ends is known from three rows or more, or from a ruled line that closes it
    closed = any(a <= xs[0] + 1.0 and z >= xs[-1] - 1.0 and max(ys) < p <= bot_y for p, a, z in rules)
    return {"marks": marks, "levels": levels, "cells": {m: dict(cells.get(m, {})) for m in marks}, "gaps": gaps,
            "score": (score[0], len(levels)), "labels_on_lines": on_lines, "transposed": flip,
            "header": (head_y, tuple(m for c in line for m in c[1])), "lines": headers,
            "tables": [_swap(table) if flip else table], "proven": len(ys) >= 3 or closed,
            "heads": [_swap(c[2]) if flip else c[2] for c in line]}


def _rows_with_cells(col: list, cell_ys: Sequence[float]) -> list:
    """The labels that name a row of the table: those with a cell of the marks' columns beside them (or half a row away, when the
    names stand on the level lines), and the ones that carry on the same run at its own step. A floor's name printed elsewhere on
    the sheet has no cells."""
    if not cell_ys or len(col) < 2:
        return col
    rows = sorted(col, key=lambda t: _centre(t[1])[1])
    y = [_centre(b)[1] for _lv, b in rows]
    off = [min(abs(c - v) for c in cell_ys) for v in y]
    h = median([min(b[3] - b[1], b[2] - b[0]) for _lv, b in rows])
    usual = sorted(off)[(len(off) - 1) // 2]
    own = [i for i, d in enumerate(off) if d <= max(3.0 * h, 2.5 * usual + h)]
    if len(own) < 2:
        return [rows[i] for i in own] or col
    step = median([y[b] - y[a] for a, b in zip(own, own[1:])])
    lo, hi = own[0], own[-1]
    while lo > 0 and y[lo] - y[lo - 1] <= 1.6 * step:
        lo -= 1
    while hi + 1 < len(rows) and y[hi + 1] - y[hi] <= 1.6 * step:
        hi += 1
    return rows[lo:hi + 1]


def claims_schedule_title(title: Any) -> bool:
    return any(_CLAIMS.search(part.strip()) for part in re.split(r"[,&;]| AND ", re.sub(r"\s+", " ", str(title or "").upper())))


def claims_schedule(page, title: Any = "") -> bool:
    """Whether the sheet says it carries a column schedule: in its title, or in a heading printed on it."""
    if claims_schedule_title(title):
        return True
    ph = phrases(page)
    tall = [min(p["box"][3] - p["box"][1], p["box"][2] - p["box"][0]) for p in ph if len(p["text"]) > 1]
    # a heading stands taller than the sheet's running text: a line of the drawing list is none
    return any(h >= 1.15 * median(tall) and len(p["text"].split()) <= 6 and _CLAIMS.search(p["text"].upper().strip(" :."))
               for p, h in zip([p for p in ph if len(p["text"]) > 1], tall))


def _own_rows(col: list) -> list:
    """The labels of one unbroken run of rows: a floor's name printed far below or above the table is not one of its rows."""
    rows = sorted(col, key=lambda t: _centre(t[1])[1])
    steps = [_centre(b[1])[1] - _centre(a[1])[1] for a, b in zip(rows, rows[1:])]
    pitch = sorted([d for d in steps if d > 1.0] or [0.0])[(max(sum(d > 1.0 for d in steps), 1) - 1) // 2]
    if len(rows) < 3 or not pitch:
        return col
    runs = [[rows[0]]]
    for d, r in zip(steps, rows[1:]):
        if d > 2.5 * pitch:
            runs.append([])
        runs[-1].append(r)
    return max(runs, key=lambda c: len({lv for lv, _ in c}))


def _table_rows(line, col, xs, pitch, lab_pitch, rules) -> Tuple[float, float]:
    """(top, bottom) of the schedule's table: its line of marks and its run of floor rows, half a row beyond them, and a
    ruled line of the table's own width that closes the last row."""
    half = 0.5 * (lab_pitch or 2 * pitch)
    ys = [_centre(b)[1] for _lv, b in col]
    top = min([min(c[2][1] for c in line), min(b[1] for _lv, b in col), min(ys) - half]) - 4.0
    bot = max([max(c[2][3] for c in line), max(b[3] for _lv, b in col), max(ys) + half]) + 4.0
    own = [p for p, a, b in rules if a <= xs[0] + 1.0 and b >= xs[-1] - 1.0]
    top = min([top] + [p - 1.0 for p in own if top - half <= p < top])
    bot = max([bot] + [p + 1.0 for p in own if bot < p <= bot + half])
    return top, bot


def _natural(m: str):
    g = re.match(r"^([A-Z]*)(\d+)([A-Z]?)$", m)
    return (g.group(1), int(g.group(2)), g.group(3)) if g else (m, 0, "")


_ABOVE_ROOF = ("BULKHEAD", "BULKHEAD_ROOF", "STAIR_BULKHEAD", "ELEVATOR_BULKHEAD")
_NAMED_PARTS = ((re.compile(r"\b(?:ELEV(?:ATOR)?S?\b\.? ?)(?:& ?STAIRS? )?(?:MACHINE ROOM|(?:SHAFT )?(?:BULKHEAD|BLKHD|BHD|BH))\b(?: ROOF)?"), "ELEVATOR_BULKHEAD"),
                (re.compile(r"\bSTAIRS?(?:WAY|CASE)? (?:BULKHEAD|BLKHD|BHD|BH)\b(?: ROOF)?"), "STAIR_BULKHEAD"),
                (re.compile(r"\b(?:BULKHEAD|BLKHD|BHD|BH) ROOF\b|\bROOF OF (?:THE )?BULKHEAD\b"), "BULKHEAD_ROOF"))


def levels_of(title: Any) -> Tuple[str, ...]:
    """The levels a sheet's title names. The one title parser's, with each separately named part over the roof its own level: the
    elevator's bulkhead and the stair's bulkhead are two plans of two places, not two plans of one floor."""
    got = K.floors_of(title)
    if "BULKHEAD" not in got:
        return tuple(got)
    t = re.sub(r"\s+", " ", str(title or "").upper().replace(".", " "))
    own = []
    for rx, level in _NAMED_PARTS:
        if rx.search(t):
            own.append(level)
            t = rx.sub(" ", t)
    if not own:
        return tuple(got)
    rest = [lv for lv in got if lv != "BULKHEAD" and not (lv == "ROOF" and "BULKHEAD_ROOF" in own and not re.search(r"\bROOF\b", t))]
    if re.search(r"\b(?:BULKHEAD|BLKHD|BHD|BH)\b", t):
        rest.append("BULKHEAD")
    return tuple(sorted(dict.fromkeys(rest + own), key=_level_rank))


def level_words(level: str) -> str:
    """"FLOOR_4" -> "4th floor", "ELEVATOR_BULKHEAD" -> "Elevator bulkhead"."""
    m = re.fullmatch(r"FLOOR_(\d+)", str(level))
    if not m:
        return str(level).replace("_", " ").capitalize()
    n = int(m.group(1))
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')} floor"


def the_floor(level: str) -> str:
    """level_words as it stands inside a sentence."""
    w = level_words(level)
    return w[:1].lower() + w[1:]


def _level_rank(level: str) -> float:
    fixed = {"FOUNDATION": -3, "SUB_CELLAR": -2, "CELLAR": -1, "BASEMENT": -1, "ROOF": 100, "BULKHEAD": 101,
             "BULKHEAD_ROOF": 102, "STAIR_BULKHEAD": 103, "ELEVATOR_BULKHEAD": 104}
    if level in fixed:
        return fixed[level]
    m = re.search(r"\d+", level)
    return float(m.group()) if m else 0.5


def merge_schedules(found: Sequence[Tuple[str, dict]]) -> Optional[dict]:
    """One schedule from every page that prints a part of it; two different sizes for one mark and story are a gap."""
    if not found:
        return None
    levels, marks, cells, gaps = [], [], defaultdict(dict), []
    for sheet, s in found:
        levels += [lv for lv in s["levels"] if lv not in levels]
        marks += [m for m in s["marks"] if m not in marks]
        gaps += [dict(g, sheet=sheet) for g in s["gaps"]]
        for m, row in s["cells"].items():
            for lv, size in row.items():
                if lv in cells[m] and cells[m][lv] != size:
                    was = cells[m][lv]
                    if was and size:
                        gaps.append({"mark": m, "level": lv, "sheet": sheet, "why": f"two schedule sheets give different sizes, "
                                                                                   f"{size_text(was)} and {size_text(size)}"})
                    cells[m][lv] = None
                else:
                    cells[m][lv] = size
    levels.sort(key=_level_rank)
    return {"marks": marks, "levels": levels, "cells": {m: dict(cells.get(m, {})) for m in marks}, "gaps": gaps,
            "sheets": [sh for sh, _ in found]}


def stories_at(schedule: dict, level: str) -> Tuple[Optional[str], Optional[str]]:
    """(the story below the plan's floor, the story starting at it), each the level it starts at, or None."""
    lv = schedule["levels"]
    rank = _level_rank(level)
    below = [x for x in lv if _level_rank(x) < rank]
    return (below[-1] if below else None), (level if level in lv else None)


# ══════════════════════════════════════════════════════════════════════════
# the plan
# ══════════════════════════════════════════════════════════════════════════

def _dashed_rects(page) -> List[tuple]:
    """Boxes of the paths the PDF strokes with a dash pattern (PlanPage.drawings does not carry it)."""
    import pypdfium2.raw as R
    from lib.plan_page import PDFIUM_LOCK, _mul
    out: List[tuple] = []

    def matrix(obj):
        fm = R.FS_MATRIX()
        if not R.FPDFPageObj_GetMatrix(obj, ctypes.byref(fm)):
            return (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
        return (fm.a, fm.b, fm.c, fm.d, fm.e, fm.f)

    def walk(obj, pm, depth):
        kind = R.FPDFPageObj_GetType(obj)
        if kind == R.FPDF_PAGEOBJ_FORM and depth < 15:
            m = _mul(matrix(obj), pm)
            for i in range(R.FPDFFormObj_CountObjects(obj)):
                walk(R.FPDFFormObj_GetObject(obj, i), m, depth + 1)
        elif kind == R.FPDF_PAGEOBJ_PATH:
            if R.FPDFPageObj_GetDashCount(obj) <= 0:
                return
            got = page._path_items(obj, _mul(matrix(obj), pm))
            if got:
                out.append(got["rect"])
    if not hasattr(page, "_pg"):
        return out
    with PDFIUM_LOCK:
        raw = page._pg.raw
        for i in range(R.FPDFPage_CountObjects(raw)):
            walk(R.FPDFPage_GetObject(raw, i), (1.0, 0.0, 0.0, 1.0, 0.0, 0.0), 0)
    return out


def _mark_dashed(shapes: Sequence[dict], dashed: Sequence[tuple]) -> None:
    """Drawn broken only: a solid line or a fill on the same outline is a column at this level under a dashed one."""
    for s in shapes:
        b = s["box"]
        broken = sum(1 for r in dashed if all(abs(b[k] - r[k]) <= 1.5 for k in range(4)))
        s["dashed"] = broken > 0 and not s["filled"] and not s["dark"] and s["draws"] <= broken


def _fits(short, long_, ppi) -> bool:
    if ppi:
        return (SIDE_MIN_IN <= short / ppi and long_ / ppi <= SIDE_MAX_IN and long_ <= ASPECT_MAX * short)
    return PLAN_MIN_PT <= short and long_ <= SIDE_MAX_PT and long_ <= ASPECT_MAX * short


def _segment_box(segs_h, segs_v, x, y, ppi, word=None) -> Optional[dict]:
    """A rectangle of column size drawn as separate strokes round (x, y): solid, or dashed when its sides are broken."""
    reach = (SIDE_MAX_IN * ppi) if ppi else SIDE_MAX_PT
    # a speckle or a dot is no piece of a side; and a side passes near the mark it surrounds (else the dots and short
    # strokes of a busy sheet crowd the real sides out of the nearest few looked at)
    stub = STUB_PT
    close = reach / 3.0
    near_h = [s for s in segs_h if abs(s[0] - y) <= reach and s[2] - s[1] >= stub and s[2] >= x - close and s[1] <= x + close]
    near_v = [s for s in segs_v if abs(s[0] - x) <= reach and s[2] - s[1] >= stub and s[2] >= y - close and s[1] <= y + close]
    tops = sorted({round(s[0], 1) for s in near_h if s[0] < y}, reverse=True)[:6]
    bots = sorted({round(s[0], 1) for s in near_h if s[0] > y})[:6]
    lefts = sorted({round(s[0], 1) for s in near_v if s[0] < x}, reverse=True)[:6]
    rights = sorted({round(s[0], 1) for s in near_v if s[0] > x})[:6]

    def cover(segs, pos, a, b):
        iv = sorted((max(s[1], a), min(s[2], b)) for s in segs if abs(s[0] - pos) < 0.4 and s[2] > a and s[1] < b)
        total, end, n = 0.0, a, 0
        for lo, hi in iv:
            if hi > end:
                if lo > end + 0.5 or n == 0:
                    n += 1
                total += hi - max(lo, end)
                end = hi
        return total / max(b - a, 1e-6), n

    best = None
    for t in tops:
        for bo in bots:
            for le in lefts:
                for ri in rights:
                    w, h = ri - le, bo - t
                    if not _fits(min(w, h), max(w, h), ppi):
                        continue
                    # the outline surrounds its mark: a bar or a leader through the text is no side of it
                    if word and (le > word[0] + WORD_PT or ri < word[2] - WORD_PT):
                        continue
                    cov = [cover(near_h, t, le, ri), cover(near_h, bo, le, ri), cover(near_v, le, t, bo), cover(near_v, ri, t, bo)]
                    low = min(c for c, _n in cov)
                    if low < 0.4:
                        continue
                    if low >= 0.95:
                        dashed = False
                    elif any(n >= 2 for _c, n in cov):     # a side open in its middle (another line may close the opposite one)
                        dashed = True
                    else:
                        continue
                    if best is None or w * h < best[0]:
                        best = (w * h, t, bo, le, ri, dashed)
    if not best:
        return None
    _a, t, bo, le, ri, dashed = best
    return {"polygon": [[le, t], [ri, t], [ri, bo], [le, bo]], "box": (le, t, ri, bo), "shape": "rect",
            "sides": (min(ri - le, bo - t), max(ri - le, bo - t)), "dark": False, "hint": False, "dashed": dashed, "texture": 0}


def _box_gap(a, b) -> float:
    return math.hypot(max(a[0] - b[2], b[0] - a[2], 0.0), max(a[1] - b[3], b[1] - a[3], 0.0))


def _in_shape(s, x, y) -> bool:
    b = s["box"]
    if not (b[0] - 0.5 <= x <= b[2] + 0.5 and b[1] - 0.5 <= y <= b[3] + 0.5):
        return False
    import numpy as np
    return bool(SC.inside(s["polygon"], np.array([[x, y]]))[0]) or s["shape"] == "rect" and len(s["polygon"]) != 4


def _leader_out(segs, s) -> bool:
    """A grid bubble: a line leaves the circle outward, far longer than its radius."""
    cx, cy = _centre(s["box"])
    r = s["sides"][0] / 2.0
    for (x1, y1), (x2, y2) in segs:
        for (ax, ay), (bx, by) in (((x1, y1), (x2, y2)), ((x2, y2), (x1, y1))):
            if abs(math.hypot(ax - cx, ay - cy) - r) <= 1.5 and math.hypot(bx - cx, by - cy) >= 3 * r:
                return True
    return False


def _has_round(schedule: dict, mark: str) -> bool:
    return any(z and z[0] == "round" for z in schedule["cells"].get(mark, {}).values())


def _cut_across(s: dict, segs) -> bool:
    """One straight line runs across the circle through its middle, from edge to edge."""
    (cx, cy), r = _centre(s["box"]), s["sides"][0] / 2.0
    for (x1, y1), (x2, y2) in segs:
        n = math.hypot(x2 - x1, y2 - y1)
        if n >= 1.9 * r and abs((x2 - x1) * (y1 - cy) - (y2 - y1) * (x1 - cx)) / n <= 1.5 \
                and max(min(x1, x2), cx - r - 2) <= min(max(x1, x2), cx + r + 2) and math.dist((x1, y1), (cx, cy)) <= 1.2 * n:
            return True
    return False


def _shape_unknown(schedule: dict, mark: str) -> bool:
    """A cell of this mark could not be read, so whether the column is round is not known."""
    row = schedule["cells"].get(mark, {})
    return not row or any(z is None for z in row.values()) or any(g["mark"] == mark for g in schedule["gaps"])


def sheet_ref(text: str) -> Optional[str]:
    """"A-300.00" -> "A-300": the letter-hyphen-number form of a sheet number, or None when the word is not of it."""
    m = re.fullmatch(r"([A-Z]{1,3}-\d{1,4}[A-Z]?)(\.\d{1,3})?", str(text or "").strip().strip(":,()").upper())
    return m.group(1) if m else None


def plan_word_marks(page, marks: Sequence[str], refs: frozenset = frozenset()
                    ) -> Tuple[List[dict], List[dict], Dict[str, str]]:
    """(words that are schedule marks, other mark-looking words, what a bare number stands for).

    A plan that writes bare numbers against a schedule of C1..Cn is read as C-numbers, and says so."""
    have = set(marks)
    alias: Dict[str, str] = {}
    if not any(m[0].isdigit() for m in have):
        for pre in ("C", "COL"):
            for m in have:
                if re.fullmatch(pre + r"\d+[A-Z]?", m):
                    alias[m[len(pre):]] = m
    ours, other = [], []
    seen = set()
    # a bar count ("3 #5T"), a number in a sentence ("SLAB 8 IN.") and a list number ("3.") are not marks
    bars = [p["box"] for p in phrases(page)
            if "#" in p["text"] or "@" in p["text"] or (len(p["text"].split()) >= 3 and not marks_in(p["text"]))]
    for t, x0, top, x1, bot, _d in page.directed_word_boxes:
        cx, cy = (x0 + x1) / 2, (top + bot) / 2
        if t.strip().endswith("."):
            continue
        # in a bar label or a sentence: a mark only if it stands inside an outline (a column's number can touch a bar's label)
        in_text = any(b[0] <= cx <= b[2] and b[1] <= cy <= b[3] for b in bars)
        u = t.upper().strip(":,()")
        if not _MARK.match(u):
            # "C1/C2": two marks written as one word
            both = [q if q in have else alias.get(q) for q in marks_in(u)]
            if len(both) > 1 and all(both) and any(not c.isdigit() for c in re.sub(r"[/,&]", "", u)):
                w = {"mark": both[0], "marks": both, "printed": t, "box": (x0, top, x1, bot), "h": min(bot - top, x1 - x0),
                     "in_text": in_text}
                ours.append(w)
            continue
        n = norm_mark(u)
        m = n if n in have else alias.get(n)
        if not m and sheet_ref(t) in refs:          # a tag naming a sheet of this set: a reference, not a mark
            continue
        key = (u, round(x0), round(top))
        if key in seen:
            continue
        seen.add(key)
        w = {"mark": m or n, "printed": t, "box": (x0, top, x1, bot), "h": min(bot - top, x1 - x0),
             "in_text": in_text}
        (ours if m else other).append(w)
    return ours, other, {v: k for k, v in alias.items()}


_PART_OF = "part of an outline already accounted for"
_IN_TABLE = "inside the column schedule's table"
_BEYOND = "outside the drawing, in the title block"
_PLAIN = "a plain outline of no scheduled size"
_BROKEN = "drawn broken and unmarked: not a column at this level"
SHAPE_TOL = 1.15             # how far one width-to-depth ratio may stand from another and be the same shape
#: words of a title block: two different ones right of a full-height line make it the edge of the drawing
_TITLE_WORDS = re.compile(r"\b(PROJECT|DRAWING|SHEET|SCALE|DATE|DRAWN|CHECKED|SEAL|DWG|REVISIONS?|ARCHITECTS?|ENGINEERS?|ENGINEERING|"
                          r"CLIENT|OWNER|ISSUED?|JOB|PAGE|TITLE)\b")
SCALE_TOL = 0.06             # how far a drawn size may stand from the scheduled one and still show the sheet's scale


def _implied_scales(shapes: Sequence[dict], words: Sequence[dict], schedule: dict) -> List[Tuple[float, dict]]:
    """Points per inch as each marked outline shows it: its drawn size against the scheduled size of its mark, where the two
    are of one shape."""
    out = []
    for w in words:
        if w["in_text"] or len(w["marks"]) > 1:
            continue
        x, y = _centre(w["box"])
        inner = [s for s in shapes if s["shape"] != "odd" and _in_shape(s, x, y)]
        if not inner:
            continue
        s = min(inner, key=lambda s: s["sides"][0] * s["sides"][1])
        for z in {z for z in schedule["cells"].get(w["mark"], {}).values() if z}:
            if z[0] == "round" and s["shape"] == "round":
                out.append((s["sides"][0] / z[1], s))
                break
            if z[0] == "rect" and s["shape"] == "rect" and \
                    1 / SHAPE_TOL <= (s["sides"][1] / s["sides"][0]) / (z[2] / z[1]) <= SHAPE_TOL:
                out.append((math.sqrt(s["sides"][0] * s["sides"][1] / (z[1] * z[2])), s))
                break
    return out


def _plan_scale(page, found, heads, implied, levels) -> Tuple[Optional[float], Optional[str]]:
    """(points per real inch of the plan, why there is none). The one scale printed; of several, the one printed with the plan's
    own title, or the one at which the marked columns have their scheduled sizes. A scale most of the columns contradict by one
    common factor is not this plan's scale."""
    ok = lambda v: PLAN_PPI[0] <= v <= PLAN_PPI[1]                                             # noqa: E731
    vals = sorted({round(v, 6) for v, _b in found if ok(v)})
    if not vals:
        got = SC.sheet_pt_per_in(page)
        vals = [got] if got and ok(got) else []
    if not vals:
        return None, None
    seen = [r for r, _s in implied]
    agree = lambda v: sum(abs(r / v - 1.0) <= SCALE_TOL for r in seen)                          # noqa: E731
    pick = None
    if len(vals) == 1:
        pick = vals[0]
    else:
        own = [h for h in heads if h["kind"] == "plan" and set(levels_of(h["text"])) & set(levels)] or \
              [h for h in heads if h["kind"] == "plan"]
        tied = {round(v, 6) for v in (INK.scale_at(found, h) for h in own) if v and ok(v)}
        best = max(vals, key=agree)
        if len(tied) == 1 and agree(best) <= agree(min(tied)):
            pick = tied.pop()
        elif agree(best) >= 2 and agree(best) * 2 > len(seen):
            pick = best
        else:
            return None, "the sheet prints more than one scale and none is shown to be the plan's"
    if len(seen) >= 3:
        mid = max(seen, key=lambda r: sum(abs(q / r - 1.0) <= SCALE_TOL for q in seen))
        n = sum(abs(q / mid - 1.0) <= SCALE_TOL for q in seen)
        if n * 2 > len(seen) and abs(mid / pick - 1.0) > 2 * SCALE_TOL and agree(pick) < n:
            return None, "most columns are drawn at another scale than the one the sheet prints"
    return pick, None


def _drawing_edge(page, segments, words, shapes, ppi, sized) -> float:
    """Where the drawing ends and the title block begins: a line nearly the full height of the sheet, right of its middle, with
    title-block words beyond it and no column. A grid or match line has columns on both sides and is none."""
    lines = sorted({round(x1, 1) for x1, y1, x2, y2 in segments
                    if abs(x2 - x1) < 1.0 and abs(y2 - y1) >= 0.8 * page.height and x1 >= 0.55 * page.width})
    if not lines:
        return page.width
    texts = [(_centre(b[1:5])[0], str(b[0]).upper()) for b in page.directed_word_boxes]
    cols = [_centre(s["box"])[0] for s in shapes if INK.fits(s, ppi, sized) and s["shape"] != "odd" and
            (INK.inked(s) and (not ppi or sized(s)) or
             any(not w["in_text"] and not w["printed"].strip(".:,()").isdigit() and _in_shape(s, *_centre(w["box"])) for w in words))]
    for x in lines:
        said = {m.group(1) for cx, t in texts if cx > x for m in _TITLE_WORDS.finditer(t)}
        if len(said) >= 2 and not any(c > x for c in cols):
            return x
    return page.width


def read_plan(page, schedule: dict, *, dashed: Optional[Sequence[tuple]] = None, refs: frozenset = frozenset(),
              tables: Sequence[tuple] = (), proven: bool = True, heads: Sequence[tuple] = (), levels: Sequence[str] = (),
              title: Any = None) -> Dict[str, Any]:
    """Columns of one plan sheet by mark. {"columns", "named", "ledger", "ppi", "alias", ...}; floor-independent. `tables` are the
    boxes of a column schedule printed on this same sheet (`proven`: their extent is known; `heads`: its own line of marks): what
    stands in them is the schedule, not the plan. `levels` are the floors the sheet's title names.

    THE LEDGER: every closed outline of a column's size, every filled or speckled patch of one, and every mark-like word has one
    entry in "ledger", and each is "counted", "named" (in "named", with why) or "set_aside" (with why it is no column).

    "no_count": why the sheet gives no floor a number (two drawings that cannot be told apart). "views": the floor each drawing
    of a sheet with several titled plans is of."""
    from lib import plan_sheet as PS
    words_here = phrases(page)
    ink = INK.Ink(page)
    raw = INK.raw_shapes(ink)
    ours, other, alias = plan_word_marks(page, schedule["marks"], refs)
    for w in ours + other:
        w.setdefault("marks", [w["mark"]])
    found = INK.scales(page, words_here)
    segments = PS.display_segments(page)
    sizes = [z for row in schedule["cells"].values() for z in row.values() if z]
    implied = _implied_scales([s for s in raw if s["sides"][0] >= PLAN_MIN_PT], ours, schedule)
    ppi, scale_why = _plan_scale(page, found, INK.titles(page, words_here, found, page.width), implied, levels)

    def scheduled_size(sh):
        return bool(ppi) and any(_size_agrees(z, sh["sides"][0] / ppi, sh["sides"][1] / ppi, sh["shape"]) for z in sizes)
    edge = _drawing_edge(page, segments, ours, raw, ppi, scheduled_size)
    titled = INK.titles(page, words_here, found, edge)

    def where(box):
        x, y = _centre(box)
        if x >= edge:
            return "beyond"
        return "table" if any(t[0] <= x <= t[2] and t[1] <= y <= t[3] for t in tables) else "plan"
    apart = [w for w in ours + other if where(w["box"]) != "plan"]
    ours = [w for w in ours if where(w["box"]) == "plan"]
    other = [w for w in other if where(w["box"]) == "plan"]
    _mark_dashed(raw, _dashed_rects(page) if dashed is None else dashed)
    for s in raw:
        # speckle that carries on all round a plain outline is the slab's, unless the outline is of a column's size
        if s.get("shaded") and not (ppi and scheduled_size(s)):
            s["texture"] = 0
    drawn = [s for s in raw if INK.fits(s, ppi, scheduled_size)]
    patches, not_columns, walls = INK.patches(ink, drawn, ppi, 9.0)
    segs_h, segs_v, diag = [], [], []
    for d in page.drawings:
        if SC._lum(d.get("colour")) >= SC.UNDERLAY_MIN or d.get("width") is None:
            continue
        for it in d["items"]:
            if it[0] != "l":
                continue
            (x1, y1), (x2, y2) = it[1], it[2]
            diag.append(((x1, y1), (x2, y2)))
            if abs(y1 - y2) < 0.3:
                segs_h.append((y1, min(x1, x2), max(x1, x2)))
            elif abs(x1 - x2) < 0.3:
                segs_v.append((x1, min(y1, y2), max(y1, y2)))

    def loose_box(x, y, word=None):
        """The outline drawn as separate strokes round a place, with the ink inside it."""
        got = _segment_box(segs_h, segs_v, x, y, ppi, word)
        if got is None:
            return None
        got = dict(got, texture=ink.texture(got["polygon"], got["box"]), draws=1, hatched=False,
                   filled=ink.cover(got["polygon"], got["box"]) >= INK.COVER_MIN)
        return got
    # speckle in no closed outline: the four strokes round it are its outline when they are there
    for i, s in enumerate(patches):
        if s["patch"] == "speckle":
            got = loose_box(*_centre(s["box"]))
            if got and all(abs(v) <= 0.6 * max(s["sides"]) + 4 for v in (got["box"][k] - s["box"][k] for k in range(4))) \
                    and got["texture"] >= SC.SPECKLE_MIN:
                patches[i] = got
    whole = [s for s in drawn + patches if "patch" not in s and where(s["box"]) == "plan"]
    loose_ink = [s for s in patches if "patch" in s and where(s["box"]) == "plan"]
    drawn += patches
    shapes = list(whole)
    outside = [s for s in drawn if where(s["box"]) != "plan"]
    named: List[dict] = []
    shape_state: Dict[int, tuple] = {}
    word_state: Dict[int, tuple] = {}

    def name(kind, why, at, mark=None, k=None, words=(), **extra):
        named.append(dict({"kind": kind, "mark": mark, "at": [round(at[0], 1), round(at[1], 1)], "why": why}, **extra))
        if k is not None:
            shape_state[k] = ("named", why)
            named[-1].update(size=_drawn_size(shapes[k], ppi), k=k)
            named[-1].setdefault("like_column", INK.inked(shapes[k]))
        for w in words:
            word_state[id(w)] = ("named", why)

    def aside(why, k=None, words=()):
        if k is not None:
            shape_state[k] = ("set_aside", why)
        for w in words:
            word_state[id(w)] = ("set_aside", why)

    def lettered(w):
        return not w["printed"].strip(".:,()").isdigit()

    def evidence(sh):
        return INK.inked(sh) or sh["hint"]

    # a circle cut across its middle with a sheet's number in it is a section or detail bubble, whatever slab speckle shows in it
    numbered = [_centre(b[1:5]) for b in page.directed_word_boxes if sheet_ref(b[0])]
    for s in shapes:
        if s["shape"] == "round" and not s["filled"] and not s["dark"] and any(_in_shape(s, x, y) for x, y in numbered) \
                and _cut_across(s, diag):
            s.update(texture=0, hatched=False)
    # ── 1. the mark inside an outline ──
    held: Dict[int, list] = defaultdict(list)
    free = []
    drawn_closed = len(shapes)
    # words standing in a closed outline first: an outline put together from loose strokes (below) never takes a mark
    # away from a closed one
    inside_first = sorted(sorted(ours + other, key=lambda w: w["in_text"]),
                          key=lambda w: not any(_in_shape(s, *_centre(w["box"])) for s in shapes))
    for w in inside_first:
        x, y = _centre(w["box"])
        # a lettered mark of the schedule is one even where a note runs into it; a bare number there needs the outline to
        # be drawn as a column
        own = lettered(w) and w in ours
        inner = [k for k, s in enumerate(shapes[:drawn_closed]) if _in_shape(s, x, y)] \
            or [k for k, s in enumerate(shapes) if k >= drawn_closed and _in_shape(s, x, y)]
        if inner:
            # of two outlines round one mark, the rectangle or circle is the column's
            k = min(inner, key=lambda k: (shapes[k]["shape"] == "odd", shapes[k]["sides"][0] * shapes[k]["sides"][1]))
            if not w["in_text"] or (evidence(shapes[k]) or own) and not any(not x["in_text"] for x in held[k]):
                held[k].append(w)
            continue
        box = loose_box(x, y, w["box"])
        if box is not None and box["box"][2] - box["box"][0] >= w["box"][2] - w["box"][0]:
            dup = next((k for k, s in enumerate(shapes) if all(abs(s["box"][i] - box["box"][i]) <= 1.5 for i in range(4))), None)
            if dup is None:
                shapes.append(box)
                dup = len(shapes) - 1
            if not w["in_text"] or own:
                held[dup].append(w)
            continue
        if not w["in_text"] or own:
            free.append(w)
    # ink with no outline of its own, last: a mark in it that no outline holds
    first_patch = len(shapes)
    shapes += loose_ink
    for w in list(free):
        inner = [k for k in range(first_patch, len(shapes)) if _in_shape(shapes[k], *_centre(w["box"]))]
        if inner:
            held[min(inner, key=lambda k: shapes[k]["sides"][0] * shapes[k]["sides"][1])].append(w)
            free = [q for q in free if q is not w]
    held = {k: v for k, v in held.items() if v}
    # ── 2. the mark beside one ──
    pairs = []
    for i, w in enumerate(free):
        for k, s in enumerate(shapes):
            if k not in held and evidence(s):
                g = _box_gap(w["box"], s["box"])
                if g <= BESIDE_H * w["h"]:
                    pairs.append((g, i, k))
    used_w, beside = set(), {}
    for g, i, k in sorted(pairs):
        if i not in used_w and k not in beside:
            beside[k] = i
            used_w.add(i)
    families = {_family(m) for m in schedule["marks"]} | ({""} if alias else set())
    columns = []
    for k, s in enumerate(shapes):
        if k in held:
            ws, by = held[k], "inside"
        elif k in beside:
            ws, by = [free[beside[k]]], "beside"
        else:
            continue
        known = [w for w in ws if w in ours]
        cx, cy = _centre(s["box"])
        if not known:
            w = ws[0]
            if is_wall_mark(w["mark"]) and _family(w["mark"]) not in families:
                aside(f"marked {w['printed']}: a wall, not a column", k, ws)
            elif evidence(s) or _family(w["mark"]) in families or scheduled_size(s):
                name("mark_not_in_schedule", f"{w['printed']!r} stands in a column-shaped outline and is not in the column "
                                             "schedule", (cx, cy), w["mark"], k, ws)
            else:
                aside(f"holds {w['printed']!r}, not a mark of the schedule, and is not drawn as a column", k, ws)
            continue
        w = min(known, key=lambda w: math.dist(_centre(w["box"]), (cx, cy)))
        both = sorted({m for x in known for m in x["marks"]}, key=_natural)
        if len(both) > 1:
            name("two_marks", "one outline holds " + " and ".join(both), (cx, cy), w["mark"], k, ws)
            continue
        tags = [o for o in other if is_wall_mark(o["mark"]) and _family(o["mark"]) not in families
                and _in_shape(s, *_centre(o["box"]))]
        if tags:
            name("shear_wall", f"the outline is marked {w['printed']} and {tags[0]['printed']} too: a column or a wall, not counted",
                 (cx, cy), w["mark"], k, ws)
            continue
        if s["shape"] == "round" and not evidence(s):
            leader = _leader_out(diag, s)
            if not _has_round(schedule, w["mark"]):
                if _shape_unknown(schedule, w["mark"]):
                    name("bubble_or_column", "a plain circle, and the schedule's cell for this mark could not be read: a round column "
                                             "or a grid bubble, not counted", (cx, cy), w["mark"], k, ws)
                else:
                    name("bubble", "a mark in a plain circle and the schedule gives this column no round size: a grid, detail or view "
                                   "bubble, not counted", (cx, cy), w["mark"], k, ws)
                continue
            if leader:
                name("bubble_or_column", "a plain circle with a line running out of it: a round column or a grid bubble, not "
                                         "counted", (cx, cy), w["mark"], k, ws)
                continue
        shape = s["shape"]
        if shape == "odd" and scheduled_size(dict(s, shape="rect")) and "patch" not in s:
            shape = "rect"                                             # cut corners: its size is the scheduled one
        if shape == "odd" or s.get("patch") == "speckle":
            name("odd_outline", f"marked {w['printed']} and drawn {_drawn_size(s, ppi)} over all, neither a rectangle nor a circle: "
                                "is it that column?", (cx, cy), w["mark"], k, ws)
            continue
        col = {"mark": w["mark"], "printed": w["printed"], "polygon": s["polygon"], "shape": shape, "by": by,
               "at": [round(cx, 1), round(cy, 1)], "h": w["h"], "solid": bool(s["dark"] or s.get("filled")),
               "evident": bool(evidence(s)), "k": k,
               "drawn_in": ([round(s["sides"][0] / ppi, 1), round(s["sides"][1] / ppi, 1)] if ppi else None)}
        if s["dashed"]:
            name("dashed", "the outline is dashed: a column below or above this slab, not counted", (cx, cy), w["mark"], k, ws)
            continue
        if not ppi and not lettered(w):
            name("no_scale", "the scale could not be read, and a bare number alone does not make a column: not confirmed",
                 (cx, cy), w["mark"], k, ws)
            continue
        col["shape_of"] = (k, ws, evidence(s), max(s["sides"]) / max(min(s["sides"]), 0.1))
        columns.append(col)
        shape_state[k] = ("counted", None)
        for x in ws:
            word_state[id(x)] = ("counted", None)
    # ── no scale: no size can be checked, so a mark's outlines have to show a column by their shape alone ──
    checked = [(c, c.pop("shape_of")) for c in columns]
    if not ppi:
        ratios: Dict[str, list] = defaultdict(list)
        for c, (_k, _ws, drawn_as_one, ratio) in checked:
            if drawn_as_one:
                ratios[c["mark"]].append(ratio)
        columns = []
        for c, (k, ws, drawn_as_one, ratio) in checked:
            cells = [z for z in schedule["cells"].get(c["mark"], {}).values() if z]
            seen = ratios.get(c["mark"]) or [ratio]
            fits_mark = any((z[0] == "round") == (c["shape"] == "round") and
                            (z[0] == "round" or 1 / SHAPE_TOL <= ratio / (z[2] / z[1]) <= SHAPE_TOL) for z in cells)
            if not drawn_as_one:
                why = "a plain box round a mark may be a keynote: is it a column?"
            elif max(seen) > SHAPE_TOL * min(seen):
                why = "the outlines of this mark are of different shapes: which are columns?"
            elif not fits_mark:
                why = "the outline is not of the scheduled column's proportion: is it that column?"
            else:
                columns.append(c)
                continue
            name("no_scale", "no scale on this sheet, so not counted: " + why, c["at"], c["mark"], k, ws,
                 like_column=bool(drawn_as_one or fits_mark))
        if columns:
            named.append({"kind": "sizes_not_checked", "mark": None, "at": None,
                          "why": (scale_why or "no scale on this sheet") + ", sizes not checked"})
    # ── 3. marks with no outline ──
    heights = [c["h"] for c in columns]
    stray = Counter()
    for i, w in enumerate(free):
        if i in used_w or id(w) in word_state or w not in ours:
            continue
        x, y = _centre(w["box"])
        if not lettered(w) and (not heights or abs(w["h"] - median(heights)) > 0.3 * median(heights)):
            stray[w["mark"]] += 1
            aside("a bare number in another text size than the column marks: counted in numbers_elsewhere", words=[w])
            continue
        name("mark_without_outline", f"{w['printed']!r} is a column mark with no column outline at it", (x, y), w["mark"], words=[w])
    # ── 4. every outline left over: evident ones first, and the smaller of two before the larger one round it ──
    layers_hinted = any(s["hint"] for s in shapes)
    taken = [(shapes[k]["box"], st[0]) for k, st in shape_state.items() if st[0] != "set_aside"]
    # "3 #6" is a number of bars, never a mark: the figure run up against a bar size
    bar_sizes = [(x0, (top + bot) / 2, bot - top) for t, x0, top, _x1, bot, _d in page.directed_word_boxes if t.startswith("#")]
    for w in ours + other:
        if id(w) not in word_state and not lettered(w) and any(
                0 <= bx - w["box"][2] <= h and abs(by - _centre(w["box"])[1]) <= 0.5 * h for bx, by, h in bar_sizes):
            aside("a number of reinforcing bars", words=[w])
    loose = [w for w in ours if id(w) not in word_state]
    plains: List[dict] = []
    tags = [(t, (x0 + x1) / 2, (top + bot) / 2) for t, x0, top, x1, bot, _d in page.directed_word_boxes if sheet_ref(t) in refs]
    dots = _small_dots(shapes, ppi, sizes)
    dots.update({k: INK.LETTER for k in INK.lettering(shapes)})
    dots.update(_pointers(shapes, page))
    counted_sides = [sorted((b[2] - b[0], b[3] - b[1])) for b, st in taken if st == "counted"]

    def area(b):
        return max((b[2] - b[0]) * (b[3] - b[1]), 1e-6)
    order = sorted((k for k in range(len(shapes)) if k not in shape_state),
                   key=lambda k: (not INK.inked(shapes[k]), "patch" in shapes[k], area(shapes[k]["box"])))
    for k in order:
        s = shapes[k]
        cx, cy = _centre(s["box"])
        b = s["box"]
        in_taken = [t for t, st in taken if t[0] - 2 <= cx <= t[2] + 2 and t[1] - 2 <= cy <= t[3] + 2
                    and (st == "counted" or not INK.inked(s) or area(t) <= 4 * area(b))]
        around = [t for t, _st in taken if b[0] <= (t[0] + t[2]) / 2 <= b[2] and b[1] <= (t[1] + t[3]) / 2 <= b[3]]
        if in_taken or around:
            aside(_PART_OF, k)
            continue
        inside = [w for w in loose if _in_shape(s, *_centre(w["box"]))]
        looks = INK.inked(s) or bool(s["hint"] and layers_hinted)
        if k in dots:
            aside(dots[k], k)
            continue
        if INK.inked(s) and INK.is_long(s, ppi):
            tag = next((o["printed"] for o in other if is_wall_mark(o["mark"]) and _box_gap(o["box"], b) <= 2 * o["h"]), None)
            joins = any(_box_gap(b, w_) <= 1.5 for w_ in walls) or any(
                j != k and INK.inked(q) and INK.is_long(q, ppi) and _box_gap(b, q["box"]) <= 1.5 for j, q in enumerate(shapes))
            if tag or joins:
                aside(f"marked {tag}: a wall, not a column" if tag else "runs on into a wall: a piece of it, not a column", k)
                continue
        if s["dashed"] and not INK.inked(s):
            aside(_BROKEN, k)
            continue
        ref = next((t for t, x, y in tags if _in_shape(s, x, y)), None)
        if ref and not INK.inked(s):
            aside("holds a sheet reference: a section or detail tag", k)
            continue
        and_ref = f"; the sheet reference {ref} stands in it" if ref else ""
        sized = scheduled_size(s)
        side = sorted((b[2] - b[0], b[3] - b[1]))
        like = not ppi and any(abs(side[0] - c_[0]) <= 0.1 * c_[0] and abs(side[1] - c_[1]) <= 0.1 * c_[1] for c_ in counted_sides)
        odd = [w for w in other if id(w) not in word_state and lettered(w) and not is_wall_mark(w["mark"])
               and _family(w["mark"]) in families and _in_shape(s, *_centre(w["box"]))]
        if odd and (looks or sized or like):
            name("mark_not_in_schedule", f"{odd[0]['printed']!r} stands in a column-shaped outline and is not in the column "
                                         "schedule (it may be a mark run into a note)", (cx, cy), odd[0]["mark"], k, odd + inside)
        elif looks and sized:
            name("outline_without_mark", "drawn like a column of a schedule size and carries no mark" + and_ref, (cx, cy), None, k,
                 inside)
        elif (sized or like) and (run_in := _mark_run_into(page, s, schedule["marks"])):
            name("mark_not_in_schedule", f"{run_in!r} stands in a column-shaped outline and is not in the column schedule (it may "
                                         "be a mark run into a note)", (cx, cy), None, k, inside)
        elif looks:
            name("outline_other_size" if ppi else "outline_without_mark",
                 (f"drawn like a column, {_drawn_size(s, ppi)}, not in the schedule" if ppi else
                  "drawn like a column and carries no mark") + and_ref, (cx, cy), None, k, inside)
        elif inside and s["shape"] == "round" and not any(_has_round(schedule, w["mark"]) for w in inside):
            aside("a number in a plain circle, and the schedule gives no such round column: a title, grid or detail bubble", k,
                  inside)
        elif inside and not (sized or like):
            name("mark_without_outline", f"{inside[0]['printed']!r} stands in a run of text inside a plain outline: not taken as "
                                         "its mark", (cx, cy), inside[0]["mark"], k, inside)
        elif s["shape"] == "odd":
            aside("a plain outline that is neither a rectangle nor a circle", k)
        else:
            # said with its size and place; whether it unfinishes the floor depends on how this set draws its columns
            aside(_PLAIN if not (sized or like) else "a plain outline of a column's size carries no mark", k, inside)
            plains.append({"at": [round(cx, 1), round(cy, 1)], "size": _drawn_size(s, ppi), "k": k,
                           "column_like": bool(sized or like or _like_scheduled(s, ppi, sizes))})
        if shape_state[k][0] == "named":
            taken.append((b, "named"))
    # what stands in the schedule's table or the title block is left out of the count, and said when it could be a column
    extra: List[dict] = []
    head_at = [_centre(b) for b in heads]
    for s in outside:
        cx, cy = _centre(s["box"])
        at = [round(cx, 1), round(cy, 1)]
        table = where(s["box"]) == "table"
        place = _IN_TABLE if table else _BEYOND
        mark = next((w for w in apart if lettered(w) and w["mark"] in schedule["marks"] and _in_shape(s, *_centre(w["box"]))
                     and not any(math.dist(_centre(w["box"]), h) <= 2 for h in head_at)), None)
        solid = INK.inked(s) and not (s["dashed"] or not table and (s["shape"] == "odd" or "patch" in s))
        if solid or mark or table and not proven and s["shape"] != "odd" and scheduled_size(s) \
                and not any(_in_shape(s, *_centre(p["box"])) for p in words_here):
            what = f"marked {mark['printed']}" if mark else "drawn like a column" if solid else "a plain outline of a column's size"
            why = f"{what}, {_drawn_size(s, ppi)}, {place}: not counted"
            named.append({"kind": "in_schedule_box" if table else "beyond_edge", "mark": mark["mark"] if mark else None, "at": at,
                          "why": why, "size": _drawn_size(s, ppi)})
            extra.append({"what": "outline", "at": at, "state": "named", "why": why})
        else:
            extra.append({"what": "outline", "at": at, "state": "set_aside", "why": place})
    extra += [{"what": "outline", "at": [round(v, 1) for v in p["at"]], "state": "set_aside", "why": p["why"]} for p in not_columns]
    extra += [{"what": "mark", "printed": w["printed"], "at": [round(v, 1) for v in _centre(w["box"])], "state": "set_aside",
               "why": _IN_TABLE if where(w["box"]) == "table" else _BEYOND} for w in apart]
    for w in ours + other:
        if id(w) not in word_state:
            aside("a number or tag in a run of text" if w["in_text"] else "not a mark of the schedule, at no column outline",
                  words=[w])
    plan = {"columns": columns, "named": named, "ppi": ppi, "alias": alias, "numbers_elsewhere": dict(stray), "plains": plains,
            "implied": [r for r, _s in implied], "scales": sorted({round(v, 4) for v, _b in found}),
            "nts": any(re.search(r"\bN\.?T\.?S\b|NOT TO SCALE", p["text"].upper()) for p in words_here),
            "drawn_things": len(page.drawings), "no_count": None, "views": None, "title": str(title or "").upper(),
            "inked_sides": [(*s["sides"], s["shape"]) for s in raw if INK.inked(s) and s["shape"] != "odd" and where(s["box"]) == "plan"]}
    _part_views(page, plan, shapes, shape_state, titled, words_here, found, levels, schedule)
    ledger = [{"what": "outline", "at": [round(v, 1) for v in _centre(shapes[k]["box"])], "state": st, "why": why, "k": k}
              for k, (st, why) in sorted(shape_state.items())]
    ledger += [{"what": "mark", "printed": w["printed"], "at": [round(v, 1) for v in _centre(w["box"])],
                "state": word_state[id(w)][0], "why": word_state[id(w)][1]} for w in ours + other]
    assert len(shape_state) == len(shapes) and len(word_state) >= len(ours + other)
    plan["ledger"] = ledger + extra
    return plan


THINNEST_IN = 8.0                        # a concrete column is not built thinner


def _pointers(shapes: Sequence[dict], page) -> Dict[int, str]:
    """The filled corners round a section bubble: a plain circle with a sheet's number in it."""
    refs = [((x0 + x1) / 2, (top + bot) / 2) for t, x0, top, x1, bot, _d in page.directed_word_boxes if sheet_ref(t)]
    bubbles = [s for s in shapes if s["shape"] == "round" and any(_in_shape(s, x, y) for x, y in refs)]
    out = {}
    for k, s in enumerate(shapes):
        if s["shape"] != "odd" and "patch" not in s or not (s.get("filled") or s["dark"]):
            continue
        for c in bubbles:
            r, b = c["sides"][0] / 2.0, s["box"]
            far = max(math.dist(_centre(c["box"]), p) for p in ((b[0], b[1]), (b[2], b[1]), (b[0], b[3]), (b[2], b[3])))
            if _box_gap(b, c["box"]) <= 1.5 and far <= 2.3 * r:
                out[k] = "the pointer of a section bubble"
    # the sliver of a pointer that joins two of its corners
    corners = [shapes[k]["box"] for k in out]
    for k, s in enumerate(shapes):
        if "patch" in s and k not in out and sum(_box_gap(s["box"], b) <= 1.0 for b in corners) >= 2 \
                and any(_box_gap(s["box"], c["box"]) <= 0.0 for c in bubbles):
            out[k] = "the pointer of a section bubble"
    return out


def _small_dots(shapes: Sequence[dict], ppi: Optional[float], sizes: Sequence[tuple]) -> Dict[int, str]:
    """The filled dots that mark a run of bars or a leader's end: {index: why}. Only on a sheet with a scale, only when they are
    clearly smaller than every column of the schedule and than any column, and only where the sheet repeats the same dot."""
    if not ppi or not sizes:
        return {}
    least = min(z[1] for z in sizes)
    small = {k: s["sides"][1] / ppi for k, s in enumerate(shapes)
             if INK.inked(s) and (s["shape"] == "round" or "patch" in s) and s["sides"][1] / ppi < min(10.0, 0.8 * least)}
    out = {}
    for k, d in small.items():
        n = sum(abs(d - q) <= 1.5 for q in small.values())
        if n >= 3 and shapes[k]["shape"] == "round":
            out[k] = (f"a small filled dot about {round(d)} in across, one of {n} alike on the sheet and smaller than any column "
                      f"in the schedule (the smallest is {least:g} in): a bar or leader mark")
    # ink with no outline of its own, or of no column's shape. A fill is measured as it is drawn: thinner than concrete columns are
    # built and less than half the smallest of the schedule is no column. Specks end short of the outline they fill, so they must be
    # smaller than any column both ways.
    half = 0.5 * min(z[1] * z[-1] for z in sizes)
    for k, s in enumerate(shapes):
        if not INK.inked(s) or not ("patch" in s or s["shape"] == "odd"):
            continue
        a, b = s["sides"][0] / ppi, s["sides"][1] / ppi
        specks = s.get("patch") == "speckle" or not (s["dark"] or s.get("filled"))
        if b < min(10.0, 0.8 * least) or not specks and a < min(THINNEST_IN, 0.8 * least) and a * b < half:
            out[k] = f"a filled mark smaller than any column in the schedule (the smallest is {least:g} in wide)"
    return out


def _like_scheduled(s: dict, ppi: Optional[float], sizes: Sequence[tuple]) -> bool:
    """A plain outline with a column's proportions: no narrower, longer or thinner than the columns of this schedule."""
    if not ppi or not sizes or s["shape"] == "odd":
        return False
    if s["shape"] == "round":
        return any(z[0] == "round" for z in sizes) and s["sides"][0] / ppi <= max(z[-1] for z in sizes) + SIZE_TOL_IN
    a, b = s["sides"][0] / ppi, s["sides"][1] / ppi
    return (min(z[1] for z in sizes) - SIZE_TOL_IN <= a and b <= max(z[-1] for z in sizes) + SIZE_TOL_IN
            and b / a <= max(z[-1] / z[1] for z in sizes) * SHAPE_TOL)


def _part_views(page, plan, shapes, shape_state, titled, words_here, found, levels, schedule) -> None:
    """The drawings of one sheet told apart, by the titles printed under them and the white space between them. A sample in a
    legend, and what stands in a part plan, an enlarged plan or a section, is not a column of the plan. Where a second plan
    cannot be told from the first, no floor of the sheet has a number."""
    columns, named, ppi = plan["columns"], plan["named"], plan["ppi"]

    def move(item, why, open_, kind="other_view"):
        k = item["k"]
        shape_state[k] = ("named", why)
        entry = {"kind": kind, "mark": item.get("mark"), "at": item["at"], "why": why, "size": _drawn_size(shapes[k], ppi), "open": open_,
                 "k": k}
        if item in columns:
            columns.remove(item)
            named.append(entry)
        else:
            named[named.index(item)] = entry
    of_shapes = lambda: list(columns) + [n for n in named if n.get("k") is not None and n["kind"] != "other_view"]  # noqa: E731
    for item in of_shapes():
        if INK.explained(shapes[item["k"]], words_here):
            move(item, "a sample in the legend, with its meaning written beside it", False)
    others = [t for t in titled if t["kind"] != "plan"]
    blocks = None
    if others and columns:
        blocks = INK.Blocks(page, words_here)
    for t in others:
        if not columns:
            break
        said = f"stands in another drawing on this sheet, {t['text']}"
        main_marks = Counter(c["mark"] for c in columns)
        own = INK.scale_at(found, t)
        # drawn at the other drawing's own scale: its size there is the scheduled one
        if own and ppi and abs(own / ppi - 1.0) > 0.2:
            there = [c for c in columns if any(
                _size_agrees(z, c["drawn_in"][0] * ppi / own, c["drawn_in"][1] * ppi / own, c["shape"])
                and not _size_agrees(z, c["drawn_in"][0], c["drawn_in"][1], c["shape"])
                for z in schedule["cells"].get(c["mark"], {}).values() if z)]
            if there:
                for c in there:
                    move(c, f"{said}, drawn at its scale: not counted", not any(d["mark"] == c["mark"] for d in columns if d not in there))
                continue
        step, label = _located(blocks, t, columns)
        if step is not None:
            for item in of_shapes():
                if blocks.at(step, *item["at"]) == label:
                    again = item.get("mark") and any(c["mark"] == item["mark"] and c is not item for c in columns
                                                     if blocks.at(step, *c["at"]) != label)
                    move(item, f"{said}: not counted" + (", drawn again there" if again else ""),
                         not again and t["kind"] == "piece" or bool(item.get("mark")) and not again)
        elif t["kind"] == "piece" and "KEY" not in t["text"].split() and max(main_marks.values()) > 1:
            plan["no_count"] = f"the sheet also draws {t['text']}, and the two drawings could not be told apart"
    # ── the plans themselves ──
    heads: Dict[tuple, dict] = {}
    tallest = max([t["box"][3] - t["box"][1] for t in titled if t["kind"] == "plan"] or [0])
    for t in titled:
        lv = tuple(levels_of(t["text"])) if t["kind"] == "plan" else ()
        scaled = INK.scale_at(found, t) is not None
        if lv and (scaled or t["box"][3] - t["box"][1] >= 0.8 * tallest):
            if lv not in heads or scaled and INK.scale_at(found, heads[lv]) is None:
                heads[lv] = t
    points = [tuple(c["at"]) for c in columns]
    if len(heads) >= 2 and columns:
        blocks = blocks or INK.Blocks(page, words_here)
        order = list(heads)
        part = INK.split_by_titles(points, [heads[lv] for lv in order], blocks)
        if part is None:
            plan["no_count"] = "the sheet draws " + " and ".join(heads[lv]["text"] for lv in order) \
                               + ", and their columns could not be told apart"
            plan["views"] = {lv: None for lvs in order for lv in lvs}
            return
        for c, i in zip(columns, part):
            c["view"] = i
        plan["views"] = {lv: i for i, lvs in enumerate(order) for lv in lvs}
        for item in named + plan["plains"]:
            if item.get("at"):
                one = INK.split_by_titles([tuple(item["at"])], [heads[lv] for lv in order], blocks)
                item["view"] = one[0] if one else None
        return
    if len(levels) > 1 and columns:
        marks = [c["mark"] for c in columns]
        often = Counter(marks)
        alone = len(heads) == 1 and set(next(iter(heads))) == set(levels)
        plural = not heads and re.search(r"\bPLANS\b", plan.get("title") or "") and \
            sum(n > 1 for n in often.values()) * 2 >= len(often)
        if not alone and (plural or INK.two_groups(points, marks, page)):
            plan["no_count"] = ("the sheet is titled for " + ", ".join(the_floor(lv) for lv in levels) + " and its columns stand in two "
                                "groups with the same marks: it may hold more than one plan")


def _located(blocks, title: dict, columns: Sequence[dict]) -> Tuple[Optional[int], int]:
    """(step, block) of the drawing a title belongs to, when white space parts it from the block most columns stand in."""
    for step in INK.Blocks.STEPS:
        at = Counter(blocks.at(step, *c["at"]) for c in columns)
        main, n = at.most_common(1)[0]
        k = blocks.of_title(step, title)
        if not k or k == main or at.get(k, 0) > n / 2:
            continue
        ys, xs = (blocks.labels(step) == k).nonzero()
        if min(ys.max() - ys.min(), xs.max() - xs.min()) / blocks.q >= 60.0:
            return step, k
    return None, 0


def view_of(plan: dict, level: str) -> dict:
    """The part of a sheet's reading that is one floor's: all of it, unless the sheet draws several titled plans."""
    views = plan.get("views")
    if not views or level not in views or views[level] is None:
        return plan
    own = lambda x: x.get("view") in (None, views[level])                                      # noqa: E731
    return dict(plan, columns=[c for c in plan["columns"] if c.get("view") == views[level]], named=[n for n in plan["named"] if own(n)],
                plains=[p for p in plan["plains"] if own(p)])


def _mark_run_into(page, s: dict, marks: Sequence[str]) -> Optional[str]:
    """A word in the outline that begins with a lettered mark of the schedule and runs on: "C1SEE"."""
    lettered = [m for m in marks if not m[0].isdigit()]
    for t, x0, top, x1, bot, _d in page.directed_word_boxes:
        u = t.upper().strip(".:,()")
        if _in_shape(s, (x0 + x1) / 2, (top + bot) / 2) or _in_shape(s, x0 + 2, (top + bot) / 2):
            if any(u != m and u.startswith(m) for m in lettered):
                return t
    return None


def _drawn_size(s: dict, ppi: Optional[float]) -> str:
    if not ppi:
        return "of a size the sheet's scale does not give"
    if s["shape"] == "round":
        return f"{round(s['sides'][0] / ppi)} in round"
    return f"{'about ' if 'patch' in s else ''}{round(min(s['sides']) / ppi)}x{round(max(s['sides']) / ppi)} in"


def plain_left(plan: dict) -> Dict[str, int]:
    """The plain (not filled, not speckled) outlines of one plan that carry no mark and are not counted, by size."""
    return dict(Counter(p["size"] for p in plan.get("plains") or []))


def left_out(plan: dict) -> Dict[str, int]:
    """The outlines of one plan left out of the count without being named one by one, by why. An outline that is part of one
    already counted or named, and a plain one (plain_left), is said elsewhere."""
    plain = {p["k"] for p in plan.get("plains") or []}
    return dict(Counter(e["why"] for e in plan["ledger"] if e["what"] == "outline" and e["state"] == "set_aside"
                        and e["why"] not in (_PART_OF, _IN_TABLE, _BEYOND) and e.get("k") not in plain))


def _size_agrees(size: tuple, short_in: float, long_in: float, shape: str) -> bool:
    if size[0] == "round":
        return shape == "round" and abs(short_in - size[1]) <= SIZE_TOL_IN
    return shape == "rect" and abs(short_in - size[1]) <= SIZE_TOL_IN and abs(long_in - size[2]) <= SIZE_TOL_IN


def ends_at(schedule: dict, mark: str, level: str) -> bool:
    """The schedule has this mark under the floor and not from it upwards."""
    row = schedule["cells"].get(mark, {})
    below, above = stories_at(schedule, level)
    return below in row and above not in row


def rising_plans(plans_by_floor: Dict[str, dict], schedule: dict) -> bool:
    """Whether this set's plans show the columns RISING from their floor: more of the columns that end at a floor are drawn
    broken (dashed, unclosed) on that floor's plan than drawn solid. Only then is a solid one that ends there not counted."""
    broken = solid = 0
    for lv, plan in plans_by_floor.items():
        broken += sum(1 for n in plan["named"] if n["kind"] in ("dashed", "mark_without_outline") and n["mark"]
                      and ends_at(schedule, n["mark"], lv))
        solid += sum(1 for c in plan["columns"] if ends_at(schedule, c["mark"], lv))
    return broken >= 2 and broken > solid


def resolve(col: dict, schedule: dict, level: str, rising: bool = False) -> Dict[str, Any]:
    """One drawn column on one floor: {"confirmed", "size", "why"}. A column drawn as one whose size cannot be settled, or
    disagrees with the schedule, is counted with no size and says why; any other contradiction is not confirmed."""
    mark = col["mark"]
    row = schedule["cells"].get(mark, {})
    below, above = stories_at(schedule, level)
    here = [s for s in (below, above) if s is not None and s in row]
    if not here:
        loose = next((g["why"] for g in schedule["gaps"] if g["mark"] == mark and g.get("level") is None), None)
        if loose:                               # the schedule does have this column; which story the cell is of was not read
            return {"confirmed": bool(col.get("evident", True)), "size": None, "why": "size not settled: " + loose}
        return {"confirmed": False, "size": None,
                "why": f"contradiction: the column schedule has no {mark} under or over the {the_floor(level)}"}
    if ends_at(schedule, mark, level):
        return {"confirmed": False, "size": None, "ends_here": True,
                "why": f"the schedule ends {mark} below the {the_floor(level)} and the plan draws it solid there"
                       + (": this set's plans show the columns that rise from a floor, so it is counted on the floor below"
                          if rising else "")}
    gap = next((g["why"] for g in schedule["gaps"] if g["mark"] == mark and g["level"] in here), None)
    cands = list(dict.fromkeys(row[s] for s in here if row[s] is not None))
    shape_ok = [z for z in cands if (z[0] == "round") == (col["shape"] == "round")]
    if cands and not shape_ok:
        return {"confirmed": False, "size": None,
                "why": f"contradiction: drawn {col['shape']}, scheduled {', '.join(size_text(z) for z in cands)}"}
    drawn = col.get("drawn_in")
    if drawn and shape_ok:
        match = [z for z in shape_ok if _size_agrees(z, drawn[0], drawn[1], col["shape"])]
        if not match:
            # drawn as a column: that it is there is proven, its size is the question. A plain outline may be anything
            return {"confirmed": bool(col.get("evident")), "size": None,
                    "to_settle": f"drawn {drawn[0]:g}x{drawn[1]:g} in, schedule " + " / ".join(size_text(z) for z in shape_ok),
                    "why": f"contradiction: drawn {drawn[0]:g}x{drawn[1]:g} in, scheduled "
                           + " / ".join(size_text(z) for z in shape_ok)}
        if len(match) == 1 and not gap:
            return {"confirmed": True, "size": size_text(match[0]), "why": None}
    if gap or not cands or any(row[s] is None for s in here):
        return {"confirmed": True, "size": None, "why": "size not settled: " + (gap or "the schedule cell has no readable size")}
    if len(shape_ok) > 1:
        return {"confirmed": True, "size": None,
                "why": "size not settled: the schedule gives " + " and ".join(size_text(z) for z in shape_ok)
                       + f" under and over the {the_floor(level)}"}
    return {"confirmed": True, "size": size_text(shape_ok[0]), "why": None}


#: names that mean a column of that floor may be missing from its count (the floor then says "at least")
OPEN_KINDS = ("contradiction", "two_marks", "mark_not_in_schedule", "mark_without_outline", "outline_without_mark",
              "sizes_not_checked", "outline_other_size", "in_schedule_box", "beyond_edge", "ends_here", "no_scale", "bubble_or_column",
              "shear_wall", "odd_outline", "unread_sheet", "unsplit_sheet", "schedule_unread")
SIZE_OPEN = "size not settled"
SIZE_TO_SETTLE = "size to settle"       # drawn and scheduled sizes disagree: the column is counted, its size is not


def runs_through(schedule: dict, mark: str, level: str) -> bool:
    """The schedule has this mark both under and over the floor."""
    row = schedule["cells"].get(mark, {})
    below, above = stories_at(schedule, level)
    return below in row and above in row


def floor_result(plan: dict, schedule: dict, level: str, rising: bool = False) -> Dict[str, Any]:
    """The count of one floor from one plan: confirmed columns, and everything else by name."""
    if plan.get("no_count"):
        return {"level": level, "count": None, "by_mark": {}, "by_size": {}, "columns": [], "plain": {}, "named": [
            {"kind": "unsplit_sheet", "mark": None, "at": None, "open": True, "why": f"not counted: {plan['no_count']}"}]}
    plan = view_of(plan, level)
    named = [dict(n) for n in plan["named"]]
    for n in named:
        # drawn broken on a floor its own schedule row runs through: the column of this floor may be the broken one
        if n["kind"] == "dashed" and n.get("mark"):
            n["open"] = runs_through(schedule, n["mark"], level)
    for m, n in sorted(plan["numbers_elsewhere"].items()):
        named.append({"kind": "number_not_taken_as_mark", "mark": m, "at": None,
                      "why": f"{n} bare number(s) reading {m} in another text size, with no column outline: not taken as marks"})
    confirmed = []
    for c in plan["columns"]:
        r = resolve(c, schedule, level, rising)
        if r["confirmed"]:
            confirmed.append(dict(c, size=r["size"], to_settle=r.get("to_settle")))
            if r.get("to_settle"):
                named.append({"kind": "size_contradiction", "mark": c["mark"], "at": c["at"], "why": r["why"]})
            elif r["why"]:
                named.append({"kind": "size_gap", "mark": c["mark"], "at": c["at"], "why": r["why"]})
        else:
            named.append({"kind": "ends_here" if r.get("ends_here") else "contradiction", "mark": c["mark"], "at": c["at"], "why": r["why"],
                          "size": "{:g}x{:g} in".format(*c["drawn_in"]) if c.get("drawn_in") else None})
    drawn = {c["mark"] for c in plan["columns"]}
    seen_below = {n["mark"] for n in plan["named"] if n["kind"] == "dashed"}
    below, above = stories_at(schedule, level)
    for m in schedule["marks"]:
        row = schedule["cells"].get(m, {})
        # a mark scheduled both under and over this floor runs through it: the plan must show it
        must = below in row and above in row
        may = not must and (below in row or above in row)
        if m not in drawn and (must or may):
            # not unfinished: a column that only ends here, where the plan shows it below the slab or the set's plans
            # show the columns that rise
            settled = not must and (m in seen_below or (rising and ends_at(schedule, m, level)))
            named.append({"kind": "scheduled_not_found" if must else "scheduled_one_side_not_found", "mark": m, "at": None,
                          "open": not settled, "why": f"the schedule has {m} {'under and over' if must else 'under or over'} "
                                 f"the {the_floor(level)} and no confirmed outline carries it on the plan"})
    # this set draws columns as plain outlines (one counted here is, or none is counted and the set's others are): a plain
    # outline of a column's size with no mark may be one more
    as_columns = (any(not c.get("evident", True) for c in confirmed) or (not confirmed and bool(plan.get("set_plain"))))
    for p in plan.get("plains") or []:
        if p["column_like"]:
            named.append({"kind": "plain_outline", "mark": None, "at": p["at"], "size": p["size"], "open": as_columns,
                          "why": f"a plain outline, {p['size']}, carries no mark, and this set draws columns as plain outlines too"
                          if as_columns else "a plain outline of a column's size carries no mark"})
    named = [n if "open" in n else dict(n, open=n["kind"] in OPEN_KINDS) for n in named]
    for n in named:
        n.pop("k", None)
        n.pop("view", None)
        n.pop("like_column", None)
    plain = Counter(p["size"] for p in plan.get("plains") or [] if not (as_columns and p["column_like"]))
    return {"level": level, "count": len(confirmed), "by_mark": dict(Counter(c["mark"] for c in confirmed)),
            "by_size": dict(Counter(c["size"] or (f"{SIZE_TO_SETTLE}, {c['to_settle']}" if c["to_settle"] else SIZE_OPEN)
                                    for c in confirmed)),
            "columns": confirmed, "named": named, "plain": dict(plain), "drawn_plain": as_columns}


def architect_check(structural: dict, arch_plan: Optional[dict], s_sheet: str, a_sheet: str) -> Dict[str, Any]:
    """Count by mark on the structural plan against the architect's own column fills. The structural plan decides."""
    if arch_plan is None:
        return {"compared": False, "why": a_sheet}
    # only SOLID fills: an unfilled shape round a number on an architect's sheet is a wall-type or door tag, not a column
    theirs = Counter(c["mark"] for c in arch_plan["columns"] if c["solid"])
    if not theirs:
        return {"compared": False, "why": f"{a_sheet} shows no filled column carrying a mark of the schedule"}
    ours = Counter(structural["by_mark"])
    # a column the structural plan draws and this reader did not confirm is said as that, not as "shows 0"
    held = Counter(n["mark"] for n in structural.get("named", []) if n["kind"] == "contradiction")
    diffs = [f"{m}: {s_sheet} shows {ours.get(m, 0)}"
             + (f" confirmed and {held[m]} drawn but not confirmed" if held.get(m) else "")
             + f", {a_sheet} shows {theirs.get(m, 0)}"
             # the two plans agree when the architect shows as many as the structural plan draws, confirmed or not (the
             # unconfirmed one is already named as that)
             for m in sorted(set(ours) | set(theirs), key=_natural) if ours.get(m, 0) + held.get(m, 0) != theirs.get(m, 0)]
    return {"compared": True, "agrees": not diffs, "differences": diffs, "s_sheet": s_sheet, "a_sheet": a_sheet,
            "architect_count": sum(theirs.values())}


# ══════════════════════════════════════════════════════════════════════════
# the set
# ══════════════════════════════════════════════════════════════════════════

def _key(p: dict) -> tuple:
    return (str(p.get("page_id")), p.get("sheet_number"), p.get("page_number"))


def _bare(level: str, why: str, kind: str, sheet=None, **extra) -> dict:
    """A floor with no number, and why."""
    return dict({"level": level, "count": None, "by_mark": {}, "by_size": {}, "columns": [], "plain": {}, "sheet": sheet,
                 "named": [{"kind": kind, "mark": None, "at": None, "open": True, "why": why}]}, **extra)


DETAIL_PPI = 2.9             # 1/2" to the foot and larger: no floor is drawn at it


def _holds_columns(plan: dict, plan_scales: Sequence[float]) -> Tuple[bool, str]:
    """(whether a sheet of no known floor holds columns of a plan, what its drawings are when it does not), by what is drawn."""
    seen, usual = plan["implied"], (max(plan_scales) if plan_scales else None)
    if seen:
        mid = median(seen)
        if mid >= DETAIL_PPI or usual and mid >= 2.2 * usual:
            return False, "its columns are drawn at detail scale"
        return True, ""
    small = [v for v in plan["scales"] if v < DETAIL_PPI]
    detail = not small and (bool(plan["scales"]) or plan["nts"])
    if any(n.get("mark") and n.get("like_column") and n["kind"] not in ("bubble", "other_view", "mark_not_in_schedule") for n in plan["named"]) \
            or plan["columns"]:
        return (False, "its drawings are details") if detail else (True, "")
    if detail:
        return False, "its drawings are details"
    return plan["like_columns"] >= 2, "it shows no column"


def _unmarked_like(plan: dict, inked: Sequence[tuple], sizes: Sequence[tuple], plan_scales: Sequence[float]) -> int:
    """How many filled or speckled outlines of a sheet have a scheduled size at its scale, or with none printed at the scale of
    this set's plans."""
    tries = [plan["ppi"]] if plan["ppi"] else [] if plan["scales"] or plan["nts"] else sorted(set(plan_scales))
    return max([sum(any(_size_agrees(z, a / v, b / v, shape) for z in sizes) for a, b, shape in inked) for v in tries] or [0])


def read_set(pages: Sequence[dict], open_page: Callable[[dict], Any]) -> Optional[Dict[str, Any]]:
    """The column schedule and every floor's columns of one set, or None when no sheet claims to print a column schedule.
    `pages`/`open_page` are plan_structural.run_track's contract. Floors come from sheet TITLES only; a typical plan counts once
    per floor it names. A sheet that fails to read is named and never takes the others with it."""
    struct = [p for p in pages if K.is_discipline(p, "S")]
    found, unread = [], []
    on_sheet: Dict[tuple, dict] = {}

    def opened(p, use):
        pg = open_page(p)
        try:
            return use(pg)
        finally:
            pg.close()
    for p in struct:
        sn, title = p.get("sheet_number"), p.get("sheet_title")
        try:
            got, claims = opened(p, lambda pg: (lambda g: (g, not g and claims_schedule(pg, title)))(read_schedule(pg)))
        except Exception:                                                # noqa: BLE001 - said below, never silent
            log.exception("columns by mark: the schedule search failed on %s", sn)
            got, claims = None, True
        if got:
            found.append((sn, got))
            on_sheet[_key(p)] = got
        elif claims:
            unread.append({"sheet": sn, "title": title})
    schedule = merge_schedules(found)
    if not schedule:
        if not unread:
            return None
        return {"schedule": {"marks": [], "levels": [], "cells": {}, "gaps": [], "sheets": []}, "floors": {}, "sheets": {},
                "skipped_sheets": [], "rising": False, "unread_schedules": unread}
    sizes = [z for row in schedule["cells"].values() for z in row.values() if z]
    sheets: Dict[tuple, dict] = {}
    floors: Dict[str, dict] = {}
    skipped: List[dict] = []
    skipped_pages: List[dict] = []
    claims_: Dict[str, list] = defaultdict(list)
    for p in struct:
        sn, title = p.get("sheet_number"), p.get("sheet_title")
        levels = levels_of(title)
        why = K.not_whole_why(sn, title) or K.other_purpose_why(sn, title)
        if not (levels and not why and "DETAIL" not in str(title or "").upper()):
            skipped.append({"sheet": sn, "title": title, "why": why or f"the title {title!r} names no floor to count",
                            "levels": list(levels), "open": False})
            skipped_pages.append(p)
            continue
        for lv in levels:
            claims_[lv].append(p)
    plans: Dict[tuple, Any] = {}
    refs = frozenset(r for r in (sheet_ref(p.get("sheet_number")) for p in pages) if r)

    def plan_of(p) -> Optional[dict]:
        """The sheet's reading, or None when it failed (said where it is used)."""
        k = _key(p)
        if k not in plans:
            t = on_sheet.get(k) or {}
            try:
                plans[k] = opened(p, lambda pg: read_plan(
                    pg, schedule, refs=refs, tables=t.get("tables", ()), proven=t.get("proven", True), heads=t.get("heads", ()),
                    levels=levels_of(p.get("sheet_title")), title=p.get("sheet_title")))
            except Exception:                                            # noqa: BLE001 - said below, never silent
                log.exception("columns by mark: %s could not be read", p.get("sheet_number"))
                plans[k] = None
        return plans[k]

    # a second titled plan on a sheet, of a floor its own title leaves out, is that floor's plan
    for p in [p for ps in list(claims_.values()) for p in ps]:
        got = plan_of(p)
        for lv in (got or {}).get("views") or {}:
            if p not in claims_[lv] and any(c.get("view") == got["views"][lv] for c in got["columns"]):
                claims_[lv].append(p)
    claims_ = {lv: ps for lv, ps in claims_.items() if ps}
    used = [plan_of(p) for ps in claims_.values() for p in ps]
    plan_scales = [g["ppi"] for g in used if g and g["ppi"]]
    set_plain = any(not c["evident"] for g in used if g for c in g["columns"]) and \
        not any(c["evident"] for g in used if g for c in g["columns"])
    for g in used:
        if g:
            g["set_plain"] = set_plain
    # every structural sheet that is no floor's plan is opened: what is drawn on it decides, never the words of its title
    for u, p in zip(skipped, skipped_pages):
        words = str(u["title"] or "").upper()
        says_plan = bool(u["levels"]) or K.floors_status(u["title"])[0] in ("other", "unparsed") or \
            bool(re.search(r"\bPLANS?\b|\bFRAMING\b|\bFRMG\b", words) and not re.search(r"\b(PLOT|SITE|KEY)\b", words))
        got = plan_of(p)
        if got is None:
            u.update(open=True, failed=True, why="it could not be read")
            continue
        got["like_columns"] = _unmarked_like(got, got["inked_sides"], sizes, plan_scales)
        holds, what = _holds_columns(got, plan_scales)
        if holds:
            u.update(open=True, holds=True)
            if not u["levels"]:
                u["why"] = "it holds columns but its floor is not clear"
        elif says_plan and (u["levels"] or got["drawn_things"] < 40):
            u.update(open=True)
        else:
            u["drawn"] = what
    single = {lv: view_of(g, lv) for lv, ps in claims_.items() if len(ps) == 1 for g in (plan_of(ps[0]),) if g and not g["no_count"]}
    rising = rising_plans(single, schedule)
    for lv in sorted(claims_, key=_level_rank):
        ps = claims_[lv]
        failed = [p for p in ps if plan_of(p) is None]
        if failed:
            names = " and ".join(f"{p.get('sheet_number')} ({p.get('sheet_title')!r})" for p in failed)
            floors[lv] = _bare(lv, f"{names} could not be read", "unread_sheet", ps[0].get("sheet_number"))
            continue
        if len(ps) > 1:
            # never added together and never picked between: each sheet's own reading is said
            shows = "; ".join(f"{p.get('sheet_number')} ({p.get('sheet_title')!r}) shows "
                              f"{len(floor_result(plan_of(p), schedule, lv, rising)['columns'])}" for p in ps)
            floors[lv] = _bare(lv, f"not counted: more than one plan is titled for the {the_floor(lv)}: {shows}",
                               "two_plans", ", ".join(str(p.get("sheet_number")) for p in ps))
            continue
        p = ps[0]
        got = plan_of(p)
        res = floor_result(got, schedule, lv, rising)
        res["sheet"] = p.get("sheet_number")
        res["left_out"] = left_out(got) if res["count"] is not None else {}
        others = [x for x in levels_of(p.get("sheet_title")) if x != lv]
        if others and not got["views"]:
            res["typical"] = sorted([lv] + others, key=_level_rank)
        if res["count"] is not None:
            res["architect"] = _architect_of(pages, p, lv, res, plan_of)
        floors[lv] = res
        sheets[_key(p)] = got
    # a sheet that could be a plan and was not read, by the floor its title names (else it stands for the set)
    for u in skipped:
        for lv in u["levels"] if u["open"] else ():
            f = floors.setdefault(lv, dict(_bare(lv, "", "unread_sheet"), named=[]))
            f["named"].append({"kind": "unread_sheet", "mark": None, "at": None, "open": True,
                               "why": f"{u['sheet']} ({u['title']!r}) was not read: {u['why']}"})
    return {"schedule": schedule, "floors": floors, "sheets": sheets, "skipped_sheets": skipped, "rising": rising,
            "unread_schedules": unread}


def _architect_of(pages, p, lv, res, plan_of) -> dict:
    """This floor's count against the architect's plan of it, or why there is no comparing them."""
    own = [q for q in pages if K.is_discipline(q, "A") and lv in levels_of(q.get("sheet_title"))]
    base = "BULKHEAD" if lv in _ABOVE_ROOF else lv
    a, why = K.plan_for(own, "A", base)
    theirs = plan_of(a) if a else None
    if a and (theirs is None or theirs["no_count"]):
        return {"compared": False, "why": f"{a.get('sheet_number')} could not be read"}
    return architect_check(res, view_of(theirs, lv) if theirs else None, str(p.get("sheet_number")),
                           str(a.get("sheet_number")) if a else str(why))


def report(colset: Optional[dict]) -> Optional[dict]:
    """What a pass stores: each floor's count and every name, without the polygons."""
    if not colset:
        return None
    return {"schedule_sheets": colset["schedule"]["sheets"], "schedule_gaps": colset["schedule"]["gaps"],
            "skipped_sheets": colset["skipped_sheets"], "unread_schedules": colset.get("unread_schedules") or [],
            "floors": {lv: {k: v for k, v in f.items() if k != "columns"} for lv, f in colset["floors"].items()}}


def merge(elements: List[dict], colset: Optional[dict], page_row: dict) -> List[dict]:
    """The elements of one S sheet with its columns by mark in them. An element the other readers made of the same outline
    (a wall layer holds columns too) is replaced, not counted twice."""
    plan = (colset or {}).get("sheets", {}).get(_key(page_row))
    if not plan or not plan["columns"] or plan.get("no_count"):
        return elements
    boxes = [SC._poly_box(c["polygon"]) for c in plan["columns"]]

    def same(e):
        if e.get("element") not in ("wall", "bearing_wall", "braced_frame", "column", "post"):
            return False
        b = SC._poly_box(e["polygon"])
        return any(all(abs(b[i] - c[i]) <= 2.0 for i in range(4)) for c in boxes)
    out = [e for e in elements if not same(e)]
    # the floors this sheet's own title names, in this module's words: an elevator bulkhead is its own level
    own = levels_of(page_row.get("sheet_title"))
    known = K.floors_of(page_row.get("sheet_title"))
    as_level = {known[0]: own[0]} if len(own) == len(known) == 1 and own != known else {}
    views = plan.get("views") or {}
    for c in plan["columns"]:
        ev = {"mark_is": c["by"], "printed": c["printed"], "column_by_mark": {k: v for k, v in c.items() if k not in ("k", "view")},
              "schedule": colset["schedule"]["sheets"]}
        if as_level:
            ev["level_is"] = as_level
        if views:
            ev["only_levels"] = [lv for lv, i in views.items() if i == c.get("view")]
        out.append({"element": "column", "polygon": c["polygon"], "tag": c["mark"],
                    "attrs": {"system": "concrete_column", "material": "concrete", "mark": c["mark"], "drawn_as": "at_level", "shape": c["shape"],
                              "drawn_in": c["drawn_in"], "size_from": "column schedule"},
                    "evidence": ev})
    return out


def for_floor(element: dict, attrs: dict, colset: Optional[dict], level: str) -> Optional[dict]:
    """The row attributes of one element on one floor: unchanged for anything but a column by mark; None for a column that
    floor contradicts, or that stands on another floor's drawing of the same sheet (it is named in the report, never stored as
    confirmed)."""
    ev = element.get("evidence") or {}
    col = ev.get("column_by_mark")
    if not col:
        return attrs
    if "only_levels" in ev and level not in ev["only_levels"]:
        return None
    r = resolve(col, colset["schedule"], (ev.get("level_is") or {}).get(level, level), colset.get("rising", False))
    if not r["confirmed"]:
        return None
    return dict(attrs, size=r["size"], size_note=r["why"])


__all__ = ["read_schedule", "read_plan", "read_set", "report", "merge", "for_floor", "floor_result", "resolve", "parse_size",
           "floor_label", "norm_mark", "levels_of"]
