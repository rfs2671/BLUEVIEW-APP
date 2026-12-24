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

A NUMBER IS "AT LEAST" UNLESS IT IS PROVEN. Every outline and patch of a column's size, and every mark, is counted or it is named with
its size, its place and the FACTS that speak against its being a column; two facts of different kinds leave it out, one never does.
`floor_result` gives each floor a certificate of four proofs (lib.plan_column_certificate); only a whole one is exact. Two plans on one
sheet are never added together (lib.plan_column_views).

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

import numpy as np

from lib import plan_column_certificate as CERT
from lib import plan_column_ink as INK
from lib import plan_column_views as V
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
    bare: Dict[str, set] = defaultdict(set)                               # the marks whose cell in a row is a number and nothing else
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
                    if re.fullmatch(r"[\d,.]+\s*(K|KIPS?|KSF|PSF|#)?", word) or marks_in(word) == [m]:
                        bare[s_].add(m)
    # a row in which no mark has a size, bars, a repeat or words that put the size off, only numbers or the marks again, is no storey: it
    # carries loads, or it is a line of names
    for s_, ms in bare.items():
        if all(s_ not in cells[m] or m in ms for m in marks):
            for m in marks:
                cells[m].pop(s_, None)
            gaps = [g for g in gaps if g["level"] != s_]
            levels = [lv for lv in levels if lv != s_]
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


_ORDINAL = r"(?:\d+(?:ST|ND|RD|TH)|FIRST|SECOND|THIRD|FOURTH|FIFTH|SIXTH|SEVENTH|EIGHTH|NINTH|TENTH|ELEVENTH|TWELFTH|ROOF|MAIN|TYPICAL|TYP\.?)"
_SHORT_FLOOR = ((re.compile(r"\b(" + _ORDINAL + r")\s+(?:FLRS?|FLS?)(?![A-Z])\.?"), r"\1 FLOOR"),
                (re.compile(r"\b(?:FLR|FL)\.?\s*(\d+)\b(?!\s*[-/'\"])"), r"FLOOR \1"), (re.compile(r"\b(\d+)(?:ST|ND|RD|TH)?\s*/\s*F(?:LR?)?\b"), r"FLOOR \1"),
                (re.compile(r"\b(?:LVL|LEV)\.?\s*(\d+)\b"), r"LEVEL \1"), (re.compile(r"\b(\d+)(?:ST|ND|RD|TH)\s+(?:LVL|LEVEL|LEV)\b\.?"), r"LEVEL \1"))


def _whole_words(title: Any) -> str:
    """A title with FL, FLR and LVL written out. Closed: nothing else is guessed."""
    t = str(title or "")
    u = t.upper()
    for rx, to in _SHORT_FLOOR:
        u = rx.sub(to, u)
    return u if u != t.upper() else t


def levels_of(title: Any) -> Tuple[str, ...]:
    """The levels a sheet's title names. The one title parser's, with each separately named part over the roof its own level: the
    elevator's bulkhead and the stair's bulkhead are two plans of two places, not two plans of one floor."""
    title = _whole_words(title)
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

    def past(segs, pos, a, b):
        """The line of this side runs on past a corner."""
        return any(abs(s[0] - pos) < 0.4 and (s[1] < a - 4.0 and s[2] > a or s[2] > b + 4.0 and s[1] < b) for s in segs)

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

    def middle(segs, pos, a, b) -> Optional[float]:
        """How long the one gap of a side is, when it lies right in the middle of it."""
        iv = sorted((max(s[1], a), min(s[2], b)) for s in segs if abs(s[0] - pos) < 0.4 and s[2] > a and s[1] < b)
        ends = [max(q[1] for q in iv[:k]) for k in range(1, len(iv))]
        gaps = [(e, q[0]) for e, q in zip(ends, iv[1:]) if q[0] > e + 0.5]
        return gaps[0][1] - gaps[0][0] if len(gaps) == 1 and abs((gaps[0][0] - a) - (b - gaps[0][1])) <= 1.2 else None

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
                    if past(near_h, t, le, ri) and past(near_h, bo, le, ri) and past(near_v, le, t, bo) and past(near_v, ri, t, bo):
                        continue                               # four lines that cross: no outline, and no size to say
                    state = ""
                    if low < 0.95:
                        # drawn broken: gaps in most sides, or several in each of two, or in each of two one of the same length and right
                        # in the middle, as a long dash falls. One opening in a side, or two where a line passes through, is a joint
                        broken = [k for k, (c, n) in enumerate(cov) if n >= 2 and c < 0.95]
                        even = [middle(near_h, p, le, ri) if k < 2 else middle(near_v, p, t, bo) for k, p in enumerate((t, bo, le, ri)) if k in broken]
                        if len(broken) >= 3 or sum(cov[k][1] >= 3 for k in broken) >= 2 or \
                                len(broken) == 2 and None not in even and abs(even[0] - even[1]) <= 0.6:
                            state = "dashed"
                        elif any(n >= 2 for _c, n in cov) or low >= 0.75:
                            state = "gap" if low < 0.75 else ""
                        else:
                            continue
                    rank = (state == "gap", w * h)
                    if best is None or rank < best[0]:
                        best = (rank, t, bo, le, ri, state)
    if not best:
        return None
    _a, t, bo, le, ri, state = best
    return {"polygon": [[le, t], [ri, t], [ri, bo], [le, bo]], "box": (le, t, ri, bo), "shape": "rect",
            "sides": (min(ri - le, bo - t), max(ri - le, bo - t)), "dark": False, "hint": False,
            "dashed": state == "dashed", "gap": state == "gap", "texture": 0}


def _box_gap(a, b) -> float:
    return math.hypot(max(a[0] - b[2], b[0] - a[2], 0.0), max(a[1] - b[3], b[1] - a[3], 0.0))


def _over(a, b) -> bool:
    """One of two boxes lies for the most part on the other."""
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    return w > 0 and h > 0 and w * h >= 0.6 * min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1]))


def _sizes_agree(said, sides) -> bool:
    """A size written out is the size drawn, whichever side is named first."""
    if not said or said[0] not in ("rect", "round"):
        return False
    want = sorted(said[1:]) if said[0] == "rect" else [said[1]] * 2
    return len(want) == 2 and all(abs(a - b) <= SIZE_TOL_IN for a, b in zip(want, sorted(sides)))


def _in_shape(s, x, y) -> bool:
    b = s["box"]
    if not (b[0] - 0.5 <= x <= b[2] + 0.5 and b[1] - 0.5 <= y <= b[3] + 0.5):
        return False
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


def _cut_across(s: dict, segs, ends: bool = False) -> bool:
    """One straight line runs across the circle through its middle, from edge to edge; `ends`: and stops there."""
    (cx, cy), r = _centre(s["box"]), s["sides"][0] / 2.0
    for (x1, y1), (x2, y2) in segs:
        n = math.hypot(x2 - x1, y2 - y1)
        if n >= 1.9 * r and abs((x2 - x1) * (y1 - cy) - (y2 - y1) * (x1 - cx)) / n <= 1.5 \
                and max(min(x1, x2), cx - r - 2) <= min(max(x1, x2), cx + r + 2) and math.dist((x1, y1), (cx, cy)) <= 1.2 * n \
                and (not ends or max(math.dist((x1, y1), (cx, cy)), math.dist((x2, y2), (cx, cy))) <= r + 2.0):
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
SHAPE_TOL = 1.15             # how far one width-to-depth ratio may stand from another and be the same shape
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
        own = [h for h in heads if set(h["levels"]) & set(levels)] or [h for h in heads if h["role"] == "name"]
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


def read_plan(page, schedule: dict, *, dashed: Optional[Sequence[tuple]] = None, refs: frozenset = frozenset(),
              tables: Sequence[tuple] = (), proven: bool = True, heads: Sequence[tuple] = (), levels: Sequence[str] = (),
              title: Any = None, forms: Sequence[dict] = (), wall_marks: frozenset = frozenset()) -> Dict[str, Any]:
    """Columns of one plan sheet by mark. {"columns", "named", "ledger", "ppi", "alias", ...}; floor-independent. `tables` are the
    boxes of a column schedule printed on this same sheet (`proven`: their extent is known; `heads`: its own line of marks): what
    stands in them is the schedule, not the plan. `levels` are the floors the sheet's title names. `forms`: readings of sheets that
    hold no plan; what stands at the same place on one of them belongs to the printed form of the sheets, not to this plan. `wall_marks`:
    the marks of the set's wall schedule.

    THE LEDGER: every closed outline of a column's size, every filled or speckled patch of one, and every mark-like word has one
    entry in "ledger": "counted", "named" (in "named", with its facts) or "part" (of an outline that has its own entry).

    "no_count": why the sheet gives no floor a number (two drawings that cannot be told apart). "views": the drawing each floor of a
    sheet with several plans is. "one": why it is not shown that one drawing holds the floor (empty: it is)."""
    words_here = phrases(page)
    ink = INK.Ink(page)
    raw = INK.raw_shapes(ink)
    ours, other, alias = plan_word_marks(page, schedule["marks"], refs)
    for w in ours + other:
        w.setdefault("marks", [w["mark"]])
    found = INK.scales(page, words_here)
    sizes = [z for row in schedule["cells"].values() for z in row.values() if z]
    implied = _implied_scales([s for s in raw if s["sides"][0] >= PLAN_MIN_PT], ours, schedule)
    segs_h, segs_v, diag = [], [], []
    pens: Dict[float, Tuple[list, list]] = defaultdict(lambda: ([], []))   # the same strokes, by the width of their line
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
                pens[round(d["width"], 2)][0].append(segs_h[-1])
            elif abs(x1 - x2) < 0.3:
                segs_v.append((x1, min(y1, y2), max(y1, y2)))
                pens[round(d["width"], 2)][1].append(segs_v[-1])
    plan_heads = V.headings(words_here, [b for _v, b in found], levels_of, levels, title, [s for s in segs_h if s[2] - s[1] >= 12.0])
    ppi, scale_why = _plan_scale(page, found, plan_heads, implied, levels)

    def area(b):
        return max((b[2] - b[0]) * (b[3] - b[1]), 1e-6)

    def scheduled_size(sh):
        return bool(ppi) and any(_size_agrees(z, sh["sides"][0] / ppi, sh["sides"][1] / ppi, sh["shape"]) for z in sizes)

    def in_table(box):
        x, y = _centre(box)
        return any(t[0] <= x <= t[2] and t[1] <= y <= t[3] for t in tables)
    apart = [w for w in ours + other if in_table(w["box"])]
    ours, other = [w for w in ours if not in_table(w["box"])], [w for w in other if not in_table(w["box"])]
    _mark_dashed(raw, _dashed_rects(page) if dashed is None else dashed)
    for s in raw:
        # speckle that carries on all round a plain outline is the slab's, unless the outline is of a column's size
        if s.get("shaded") and not (ppi and scheduled_size(s)):
            s["texture"] = 0
    drawn = [s for s in raw if INK.fits(s, ppi, scheduled_size)]
    patches, walls = INK.patches(ink, drawn, ppi)
    # concrete drawn by strokes alone: a run of them of a column's size, with its four sides or without
    least, most = (INK.SIDE_MIN_IN * ppi, INK.LONG_MAX_IN * ppi) if ppi else (INK.PLAIN_MIN_PT, INK.INKED_MAX_PT)
    for h in ink.hatchings(least, most, [s["box"] for s in raw] + [s["box"] for s in patches]):
        got = dict(INK._patch(h["box"], "rect"), hatched=True, texture=0)
        if h["edge"]:
            del got["patch"]
        else:
            got["patch"] = "hatch"
        patches.append(got)

    def one_pen(x, y, word=None) -> Optional[dict]:
        """The outline of a scheduled size round a place that strokes of one and the same width draw."""
        best = None
        for hs, vs in pens.values():
            q = _segment_box(hs, vs, x, y, ppi, word) if hs and vs else None
            if q and not q["gap"] and scheduled_size(q) and (best is None or area(q["box"]) < area(best["box"])):
                best = q
        return best

    def loose_box(x, y, word=None):
        """The outline drawn as separate strokes round a place, with the ink inside it."""
        got = _segment_box(segs_h, segs_v, x, y, ppi, word)
        if got is None or got["gap"] or not got["dashed"] and not scheduled_size(got):
            got = one_pen(x, y, word) or got
        elif not got["dashed"]:
            # other lines may run along the sides of a broken outline: its own strokes tell
            own = one_pen(x, y, word)
            got["dashed"] = bool(own and own["dashed"] and _same_box(own["box"], got["box"], 1.0))
        if got is None:
            return None
        (x0, y0, x1, y1) = got["box"]
        q = (x0 + 1.0, y0 + 1.0, x1 - 1.0, y1 - 1.0)                   # the dashes of its own sides are no specks in it
        n = ink.texture([(q[0], q[1]), (q[2], q[1]), (q[2], q[3]), (q[0], q[3])], q)
        if got["dashed"]:                                              # specks in a broken outline are the slab's when the slab has them all round
            got["shaded"] = bool(n) and (ink.of_area(got["polygon"], got["box"], n) or ink._strewn(got["box"], n))
        got = dict(got, texture=n, draws=1, hatched=False,
                   filled=ink.cover(got["polygon"], got["box"]) >= INK.COVER_MIN)
        if got.get("shaded"):
            got["texture"] = 0
        got["hatched"] = not got["filled"] and got["texture"] < SC.SPECKLE_MIN and ink.hatched(got["polygon"], got["box"])
        if INK.inked(got):                                             # filled: gaps in its sides are where walls or beams meet it
            got["dashed"] = False
        return got
    # speckle in no closed outline: the four strokes round it are its outline when they are there
    for i, s in enumerate(patches):
        if s.get("patch") == "speckle":
            got = loose_box(*_centre(s["box"]))
            if got and all(abs(v) <= 0.6 * max(s["sides"]) + 4 for v in (got["box"][k] - s["box"][k] for k in range(4))) \
                    and got["texture"] >= SC.SPECKLE_MIN:
                patches[i] = got
    drawn += patches
    shapes = [s for s in drawn if "patch" not in s and not in_table(s["box"])]
    loose_ink = [s for s in drawn if "patch" in s and not in_table(s["box"])]
    named: List[dict] = []
    shape_state: Dict[int, tuple] = {}
    word_state: Dict[int, tuple] = {}
    word_spots = [(str(b[0]), _centre(b[1:5])) for b in page.directed_word_boxes]
    size = (round(page.width), round(page.height))
    forms = [f for f in forms if f["page"] == size]

    boxed = [(p["text"].upper(), p["box"]) for p in words_here]

    def speaks(sh) -> Optional[str]:
        """Words in the outline, or right beside it, that call it a column or a post, or existing concrete."""
        b, near = sh["box"], 1.0
        within = [_in_shape(sh, *_centre(q)) or (b[0] - near <= q[0] and q[2] <= b[2] + near and b[1] - near <= q[1] and q[3] <= b[3] + near)
                  for _t, q in boxed]
        inside_it = [t for i, (t, _q) in zip(within, boxed) if i]
        other_thing = any(_SAYS_OTHER.search(t) for t in inside_it)
        # its own size and nothing else written in it: a thing of a size, and no word says which
        if ppi and len(inside_it) == 1 and _sizes_agree(parse_size(inside_it[0].replace(" ", "")), [v / ppi for v in sh["sides"]]):
            return inside_it[0][:40]
        for inside, (t, q) in zip(within, boxed):
            h = min(q[3] - q[1], q[2] - q[0])
            if inside and _SAYS_IN.search(t) and not other_thing or not inside and _box_gap(b, q) <= 1.2 * h and _SAYS_COLUMN.search(t) and len(t.split()) <= 6:
                return t[:40]
        return None

    def of_form(sh) -> bool:
        (x, y), (a, b) = _centre(sh["box"]), sh["sides"]
        return any(abs(x - p) <= 6.0 and abs(y - q) <= 6.0 and abs(a - c) <= 1.0 and abs(b - d) <= 1.0 for f in forms for p, q, c, d in f["things"])

    def word_of_form(w) -> bool:
        x, y = _centre(w["box"])
        return any(t == w["printed"] and abs(x - c[0]) <= 6.0 and abs(y - c[1]) <= 6.0 for f in forms for t, c in f["words"])
    lines = np.array([(*a, *b) for a, b in diag], dtype=float).reshape(-1, 4)

    def lettered(w):
        return not w["printed"].strip(".:,()").isdigit()

    def evidence(sh):
        return INK.inked(sh) or sh["hint"]

    def shape_facts(sh) -> List[str]:
        """The facts that speak against an outline with no mark. The odd size of something filled is one only where its place speaks
        against it too."""
        facts = ["elsewhere"] if of_form(sh) else []
        facts += ["in_table"] if proven and in_table(sh["box"]) else []
        texts = [t for t, c in word_spots if _in_shape(sh, *c)]
        if any(sheet_ref(t) and norm_mark(t) not in schedule["marks"] for t in texts):
            facts.append("sheet_ref")
        elif any(re.search(r"[A-Z0-9]", t.upper()) and not _MARK.match(t.upper().strip(":,().")) for t in texts):
            facts.append("other_text")
        if sh.get("triangle"):
            facts.append("triangle")
        if INK.inked(sh):
            form = _solid_form(sh, ppi, sizes)
            facts += form or (["size"] if ppi and not scheduled_size(sh) and set(facts) & {"elsewhere", "in_table"} else [])
        else:
            if sh["shape"] == "odd" and not scheduled_size(dict(sh, shape="rect")):
                facts.append("shape")
            elif ppi and not scheduled_size(dict(sh, shape="rect") if sh["shape"] == "odd" else sh):
                facts.append("size")
            if sh["dashed"]:
                facts.append("broken")
            if sh["shape"] == "round" and _leader_out(diag, sh):
                facts.append("line_out")
            if ink.crossed(sh["polygon"], sh["box"]):
                facts.append("crossed")
            if sh.get("runs_on"):
                facts.append("runs_on")
            if sh.get("row", 1) >= 3:
                facts.append("treads")
            if sh.get("hatch"):
                facts.append("hatch_space")
            if _signs_in(sh, raw, ink.triangles):
                facts.append("signs_in")
            if any(_one_side_on(sh["box"], shapes[j]["box"]) for j, st in shape_state.items() if st[0] == "counted"):
                facts.append("against")
            if sh["shape"] == "round" and _solid_form(sh, ppi, sizes) == ["small"]:
                facts += [f for f in _on_a_line(sh, lines, words_here, shapes, schedule["marks"]) if f == "bar"]
        return facts

    def name(kind, why, at, mark=None, k=None, words=(), facts=(), **extra):
        entry = {"kind": kind, "mark": mark, "at": [round(at[0], 1), round(at[1], 1)], "why": why, "facts": list(facts)}
        named.append(dict(entry, **extra))
        if k is not None:
            sh = shapes[k]
            shape_state[k] = ("named", why)
            solid = INK.inked(sh)
            said = speaks(sh) if mark is None and facts else None
            if said:                                                       # words that call it a column outweigh what it looks like
                named[-1].update(facts=[], speaks=True, why=f"{why}; it has the words {said!r} at it")
            elif sh.get("pale"):
                named[-1]["why"] = f"{why}; drawn in light grey, so it may be an existing column"
            named[-1].update(size=_drawn_size(sh, ppi), k=k, solid=solid, box=sh["box"],
                             empty=not solid and (bool(sh.get("shaded")) and ink.cover(sh["polygon"], sh["box"]) <= 0.1
                                                  or ink.empty(sh["polygon"], sh["box"])))
            named[-1].setdefault("like_column", solid)
        for w in words:
            word_state[id(w)] = ("named", why)

    def part(k=None, words=(), why=_PART_OF):
        if k is not None:
            shape_state[k] = ("part", why)
        for w in words:
            word_state[id(w)] = ("part", why)

    # a circle cut across its middle with a sheet's number in it is a section or detail bubble, whatever slab speckle shows in it
    numbered = [c for t, c in word_spots if sheet_ref(t)]
    for s in shapes:
        if s["shape"] == "round" and not s["filled"] and not s["dark"] and any(_in_shape(s, x, y) for x, y in numbered) \
                and _cut_across(s, diag):
            s.update(texture=0, hatched=False, shaded=True)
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
            fit = [k for k in inner if not ppi or scheduled_size(shapes[k])]
            if not fit and lettered(w) | (not w["in_text"]):
                # a column's own lines inside a larger outline, at the end of a beam
                got = loose_box(x, y, w["box"])
                if got and scheduled_size(got) and not any(_same_box(got["box"], s["box"]) for s in shapes):
                    shapes.append(got)
                    held[len(shapes) - 1].append(w)
                    continue
            k = min(inner, key=lambda k: (shapes[k]["shape"] == "odd", shapes[k]["sides"][0] * shapes[k]["sides"][1]))
            if not w["in_text"] or (evidence(shapes[k]) or own) and not any(not x["in_text"] for x in held[k]):
                held[k].append(w)
            continue
        box = loose_box(x, y, w["box"])
        if box is not None and box["gap"] and not lettered(w) and not evidence(box) and not scheduled_size(box):
            box = None                                                 # a number between some lines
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
    # where the columns are filled or speckled, a plain box round a mark is the mark's tag: its column is the outline at its side
    plain_marked = [k for k, ws in held.items() if not evidence(shapes[k]) and not shapes[k]["dashed"] and shapes[k]["shape"] != "round"
                    and any(w in ours for w in ws)]
    solid_ones = sum(1 for k, s in enumerate(shapes) if evidence(s) and (scheduled_size(s) or any(w in ours for w in held.get(k, ()))))
    tagged = bool(plain_marked) and solid_ones * 2 >= len(plain_marked)
    frames = {}
    for k in plain_marked if tagged else ():
        if len(held[k]) == 1:
            frames[id(held[k][0])] = k
    pairs = []
    for w in free + [held[k][0] for k in frames.values()]:
        around = shapes[frames[id(w)]]["box"] if id(w) in frames else w["box"]
        for k, s in enumerate(shapes):
            if k not in held and evidence(s):
                g = _box_gap(around, s["box"])
                if g <= BESIDE_H * w["h"]:
                    pairs.append((g, len(pairs), w, k))
    used_w, beside = set(), {}
    for g, _i, w, k in sorted(pairs, key=lambda t: t[:2]):
        if id(w) not in used_w and k not in beside:
            beside[k] = w
            used_w.add(id(w))
    for wid, k in frames.items():
        if wid in used_w:
            del held[k]
            part(k, why="the tag of a column that is counted beside it")
    families = {_family(m) for m in schedule["marks"]} | ({""} if alias else set())
    columns = []
    for k, s in enumerate(shapes):
        if k in held:
            ws, by = held[k], "inside"
        elif k in beside:
            ws, by = [beside[k]], "beside"
        else:
            continue
        known = [w for w in ws if w in ours]
        cx, cy = _centre(s["box"])
        if not known:
            w = ws[0]
            facts = shape_facts(s)
            if is_wall_mark(w["mark"]) and _family(w["mark"]) not in families:
                name("wall_outline", f"marked {w['printed']}: a wall", (cx, cy), None, k, ws, facts + ["wall_mark"])
            elif evidence(s) or _family(w["mark"]) in families or scheduled_size(s):
                name("mark_not_in_schedule", f"{w['printed']!r} stands in a column-shaped outline and is not in the column "
                                             "schedule", (cx, cy), w["mark"], k, ws,
                     facts if not evidence(s) and _family(w["mark"]) not in families else [f for f in facts if f == "elsewhere"])
            else:
                name("plain_outline", f"a plain outline with {w['printed']!r} in it, not a mark of the schedule", (cx, cy), None, k, ws,
                     facts + ["other_text"])
            continue
        w = min(known, key=lambda w: math.dist(_centre(w["box"]), (cx, cy)))
        if not evidence(s) and of_form(s):
            name("plain_marked", f"a plain outline with {w['printed']} in it, printed at the same place on a sheet that holds no plan", (cx, cy),
                 w["mark"], k, ws, ["elsewhere"] + (["size"] if ppi and not scheduled_size(s) else []))
            continue
        both = sorted({m for x in known for m in x["marks"]}, key=_natural)
        if len(both) > 1:
            name("two_marks", "one outline holds " + " and ".join(both), (cx, cy), w["mark"], k, ws)
            continue
        note = next((t for t, q in boxed if w["box"][0] >= q[0] - 1 and w["box"][2] <= q[2] + 1 and w["box"][1] >= q[1] - 1 and w["box"][3] <= q[3] + 1
                     and _ELSEWHERE.search(t)), None) or next(
            (t for t, q in boxed if _ELSEWHERE.fullmatch(t.strip(" ().")) and -1 <= q[1] - w["box"][3] <= 1.2 * w["h"]
             and q[0] <= w["box"][2] and q[2] >= w["box"][0]), None)
        if note:
            name("noted_elsewhere", f"its mark is printed as {note[:40]!r}: a column over or under this floor, not counted", (cx, cy), w["mark"], k, ws)
            continue
        if s.get("gap"):
            name("gap_outline", f"marked {w['printed']}, and a side of its outline is partly missing: is it that column?", (cx, cy), w["mark"], k, ws)
            continue
        if s.get("pale") and not s["filled"] and not s["dark"]:
            name("pale_marked", f"marked {w['printed']} and drawn in light grey: it may be an existing column", (cx, cy), w["mark"], k, ws)
            continue
        tags = [o for o in other if is_wall_mark(o["mark"]) and _family(o["mark"]) not in families
                and _in_shape(s, *_centre(o["box"]))]
        if tags:
            name("shear_wall", f"the outline is marked {w['printed']} and {tags[0]['printed']} too: a column or a wall, not counted",
                 (cx, cy), w["mark"], k, ws)
            continue
        if s["shape"] == "round" and not evidence(s) and not s["dashed"]:
            leader = ["line_out"] if _leader_out(diag, s) else []
            sign = (["sheet_ref"] if any(_in_shape(s, *c) for c in numbered) else []) + (["cut_across"] if _cut_across(s, diag, ends=True) else [])
            if not _has_round(schedule, w["mark"]) and not _shape_unknown(schedule, w["mark"]):
                name("bubble", "a mark in a plain circle and the schedule gives this column no round size: a grid, detail or view "
                               "bubble, not counted", (cx, cy), w["mark"], k, ws, ["shape"] + leader + sign)
                continue
            if leader or not _has_round(schedule, w["mark"]):
                name("bubble_or_column", ("a plain circle with a line running out of it" if leader else
                                          "a plain circle, and the schedule's cell for this mark could not be read") +
                     ": a round column or a grid bubble, not counted", (cx, cy), w["mark"], k, ws)
                continue
        shape = s["shape"]
        if shape == "odd" and scheduled_size(dict(s, shape="rect")) and "patch" not in s:
            shape = "rect"                                             # cut corners: its size is the scheduled one
        if tagged and k in plain_marked:
            off = ["size"] if ppi and not lettered(w) and not scheduled_size(dict(s, shape=shape)) else []
            name("plain_marked", f"a plain outline marked {w['printed']} on a sheet that fills or speckles its columns: a tag, or a column "
                                 "drawn another way", (cx, cy), w["mark"], k, ws, off, like_column=not off)
            continue
        if shape == "odd" or s.get("patch") in ("speckle", "hatch"):
            name("odd_outline", f"marked {w['printed']} and drawn {_drawn_size(s, ppi)} over all, neither a rectangle nor a circle: "
                                "is it that column?", (cx, cy), w["mark"], k, ws)
            continue
        col = {"mark": w["mark"], "printed": w["printed"], "polygon": s["polygon"], "shape": shape, "by": by,
               "at": [round(cx, 1), round(cy, 1)], "h": w["h"], "solid": bool(s["dark"] or s.get("filled")),
               "evident": bool(evidence(s)), "k": k, "fill": INK.fill_class(s),
               "drawn_in": ([round(s["sides"][0] / ppi, 1), round(s["sides"][1] / ppi, 1)] if ppi else None)}
        if s["dashed"]:
            name("dashed", "the outline is dashed: a column below or above this slab, not counted", (cx, cy), w["mark"], k, ws, ["broken"])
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
    # ── two ways of filling among the marked columns: a legend tells them apart (rising, below, existing), so only the usual one counts ──
    fills = Counter(c["fill"] for c in columns if c["evident"])
    if len(fills) > 1:
        usual = max(fills, key=lambda f: (fills[f], -list(INK.FILLS).index(f)))
        for c in [c for c in columns if c["evident"] and c["fill"] != usual]:
            columns.remove(c)
            name("other_fill", f"marked {c['printed']} and {INK.FILLS[c['fill']]}, where {fills[usual]} marked columns here are {INK.FILLS[usual]}: "
                               "it may be a column over or under this floor, or one to stay", c["at"], c["mark"], c["k"])
    for c in columns:
        c["alone"] = all(q is c or q["mark"] != c["mark"] or math.dist(q["at"], c["at"]) > 1.5 * max(shapes[c["k"]]["sides"]) for q in columns)
        c["like_others"] = c["evident"] and sum(1 for q in columns if q["evident"] and q is not c) >= 3
    # ── marks at the end of a leader, or beside a plain outline of their own scheduled size ──
    for w, k in _led(free, used_w, word_state, shapes, held, beside, shape_state, lines, schedule, ppi, ours):
        s = shapes[k]
        cx, cy = _centre(s["box"])
        columns.append({"mark": w["mark"], "printed": w["printed"], "polygon": s["polygon"], "shape": s["shape"], "by": "leader", "at": [round(cx, 1), round(cy, 1)],
                        "h": w["h"], "solid": bool(s["dark"] or s.get("filled")), "evident": bool(evidence(s)), "k": k, "fill": INK.fill_class(s),
                        "alone": True, "like_others": False, "drawn_in": [round(s["sides"][0] / ppi, 1), round(s["sides"][1] / ppi, 1)]})
        shape_state[k] = ("counted", None)
        word_state[id(w)] = ("counted", None)
    # ── two plain outlines with one mark, side by side: one is a tag ──
    again = V.tags_of([dict(c, area=c["drawn_in"][0] * c["drawn_in"][1] if c["drawn_in"] else 0.0) for c in columns])
    for i in sorted(again, reverse=True):
        c = columns.pop(i)
        name("plain_marked", f"the mark {c['printed']} stands in two plain outlines close together: one may be the other's tag", c["at"],
             c["mark"], c["k"])
    # ── 3. marks with no outline ──
    heights = [c["h"] for c in columns]
    stray: List[dict] = []
    for w in free:
        if id(w) in used_w or id(w) in word_state or w not in ours:
            continue
        x, y = _centre(w["box"])
        facts = ["no_outline"] + (["sentence"] if w["in_text"] else []) + (["elsewhere"] if word_of_form(w) else [])
        if not lettered(w):
            if heights and abs(w["h"] - median(heights)) > 0.3 * median(heights):
                facts.append("text_size")
            if any(t.startswith("#") and 0 <= bx - w["box"][2] <= h and abs(by - y) <= 0.5 * h for t, bx, by, h in _bar_sizes(page)):
                facts.append("bar_count")
        if CERT.excluded(facts):
            stray.append({"printed": w["printed"], "mark": w["mark"], "at": [round(x, 1), round(y, 1)], "facts": facts, "lettered": lettered(w)})
            word_state[id(w)] = ("named", CERT.words(facts))
            continue
        name("mark_without_outline", f"{w['printed']!r} is a column mark with no column outline at it", (x, y), w["mark"], words=[w], facts=facts)
    # the spaces between the sheet's lines that no stroke closes by itself, now that every mark has its outline
    if ppi:
        have = [s["box"] for s in shapes] + [s["box"] for s in raw]
        for c in ink.cells(INK.SIDE_MIN_IN * ppi, INK.SIDE_MAX_IN * ppi, have):
            got = {"polygon": [list(p) for p in c["polygon"]], "box": c["box"], "shape": "rect", "sides": c["sides"], "dark": False, "hint": False,
                   "dashed": False, "draws": 1, "pale": None, "tone": None, "runs_on": c["runs_on"], "row": c["row"], "cell": True, "hatch": c["hatch"]}
            got["texture"] = ink.texture(got["polygon"], got["box"])
            got["shaded"] = got["texture"] >= SC.SPECKLE_MIN and ink.of_area(got["polygon"], got["box"], got["texture"])
            if got["shaded"] and not scheduled_size(got):
                got["texture"] = 0
            got["filled"] = ink.cover(got["polygon"], got["box"]) >= INK.COVER_MIN
            got["hatched"] = not got["filled"] and got["texture"] < SC.SPECKLE_MIN and ink.hatched(got["polygon"], got["box"])
            # ink in a space between lines that run on is a piece of some fill, which has an entry of its own as an outline or a patch
            # and a plain piece of an outline that lines part in two or more is that outline's
            if any(s["draws"] and s["shape"] == "rect" and area(got["box"]) < area(s["box"]) <= 10 * area(got["box"]) and INK.fits(s, ppi, scheduled_size) and _in_shape(s, *_centre(got["box"]))
                   and all(s["box"][i] - 2 <= got["box"][i] and got["box"][i + 2] <= s["box"][i + 2] + 2 for i in (0, 1)) for s in raw) and not INK.inked(got):
                continue
            if INK.inked(got) and (got["runs_on"] or any(INK.inked(s) and _in_shape(s, *_centre(got["box"])) and area(s["box"]) > area(got["box"]) for s in raw)):
                continue
            if not in_table(got["box"]) and _a_cell(got, ppi, scheduled_size(got)):
                if not INK.inked(got):                                 # what shows of a broken outline that a column stands over
                    whole = one_pen(*_centre(got["box"]))
                    got["dashed"] = bool(whole and whole["dashed"] and all(whole["box"][i] - 1.5 <= got["box"][i] and got["box"][i + 2] <= whole["box"][i + 2] + 1.5
                                                                          for i in (0, 1)))
                shapes.append(got)
    # ── 4. every outline left over: evident ones first, and the smaller of two before the larger one round it ──
    taken = [k for k, st in shape_state.items() if st[0] != "part"]
    loose = [w for w in ours if id(w) not in word_state]
    letters = INK.lettering(shapes) | {k for k, s in enumerate(shapes) if s.get("letter")}
    corners = _pointers(shapes, page)
    order = sorted((k for k in range(len(shapes)) if k not in shape_state),
                   key=lambda k: (bool(shapes[k].get("cell")), not INK.inked(shapes[k]), "patch" in shapes[k], area(shapes[k]["box"])))
    for k in order:
        s = shapes[k]
        cx, cy = _centre(s["box"])
        b = s["box"]
        solid = INK.inked(s)
        # what stands in an outline that has its entry is part of it: another line of it, or something in it too small for a column.
        # A column's outline inside a much larger one (a bay between two beams) is not
        own_size = scheduled_size(s) if ppi else min(s["sides"]) >= PLAN_MIN_PT
        inside_of = any(_box_gap(b, shapes[j]["box"]) <= 0 and (_in_shape(shapes[j], cx, cy) or _same_box(shapes[j]["box"], b))
                        and (shape_state[j][0] == "counted" and (area(shapes[j]["box"]) <= 4 * area(b) or not own_size)
                             or area(shapes[j]["box"]) <= 1.35 * area(b) or not solid and not own_size
                             or not solid and area(shapes[j]["box"]) <= 4 * area(b) and INK.inked(shapes[j]))
                        for j in taken)
        if inside_of or any(_box_gap(b, shapes[j]["box"]) <= 0 and _in_shape(s, *_centre(shapes[j]["box"])) and
                            (shape_state[j][0] == "counted" or not solid and area(b) <= 4 * area(shapes[j]["box"])) for j in taken):
            part(k)
            continue
        inside = [w for w in loose if id(w) not in word_state and _in_shape(s, *_centre(w["box"]))]
        looks = solid or s["hint"]
        facts = shape_facts(s)
        if k in letters:
            facts.append("lettering")
        if k in corners:
            facts += [f for f in ("pointer", "sheet_ref") if f not in facts]
        if solid:
            if "small" in facts or "thin" in facts:
                facts += _on_a_line(s, lines, words_here, shapes, schedule["marks"])
                if "leads_to_column" in facts:
                    facts = []
            if s.get("patch") == "speckle":
                facts.append("loose")
            if INK.is_long(s, ppi):
                tag = next((o["printed"] for o in other if is_wall_mark(o["mark"]) and o["mark"] in wall_marks and _family(o["mark"]) not in families
                            and _box_gap(o["box"], b) <= 2 * o["h"]), None)
                # its own ink read a second time is no wall it runs into
                joins = any(_box_gap(b, w_) <= 1.5 and not _over(b, w_) for w_ in walls) or any(
                    j != k and INK.inked(q) and INK.is_long(q, ppi) and _box_gap(b, q["box"]) <= 1.5 and not _over(b, q["box"]) for j, q in enumerate(shapes))
                facts += (["wall_mark"] if tag else []) + (["joins_wall"] if joins else [])
        sized = scheduled_size(s)
        odd = [w for w in other if id(w) not in word_state and lettered(w) and not is_wall_mark(w["mark"])
               and _family(w["mark"]) in families and _in_shape(s, *_centre(w["box"]))]
        run_in = _mark_run_into(page, s, schedule["marks"])
        if odd or run_in:
            name("mark_not_in_schedule", f"{odd[0]['printed'] if odd else run_in!r} stands in a column-shaped outline and is not in the column "
                                         "schedule (it may be a mark run into a note)", (cx, cy), odd[0]["mark"] if odd else None, k, odd + inside,
                 [f for f in facts if f == "elsewhere"] if looks or sized else facts)
        elif looks:
            name("outline_without_mark" if sized or not ppi else "outline_other_size",
                 "drawn like a column of a schedule size and carries no mark" if sized else
                 f"drawn like a column, {_drawn_size(s, ppi)}, not in the schedule" if ppi else "drawn like a column and carries no mark",
                 (cx, cy), None, k, inside, facts)
        elif s["shape"] == "round" and inside and not any(_has_round(schedule, w["mark"]) or _shape_unknown(schedule, w["mark"]) for w in inside):
            name("bubble", "a number in a plain circle, and the schedule gives no such round column", (cx, cy), None, k, inside, facts + ["shape"])
        elif inside:
            name("mark_without_outline", f"{inside[0]['printed']!r} stands in a run of text inside a plain outline: not taken as "
                                         "its mark", (cx, cy), inside[0]["mark"], k, inside, facts)
        else:
            name("plain_outline", "a plain outline of a column's size carries no mark", (cx, cy), None, k, inside, facts)
        taken.append(k)
    # ── what stands in the schedule's own table ──
    head_at = [_centre(b) for b in heads]
    for s in drawn:
        if not in_table(s["box"]):
            continue
        shapes.append(s)
        mark = next((w for w in apart if lettered(w) and w["mark"] in schedule["marks"] and _in_shape(s, *_centre(w["box"]))
                     and not any(math.dist(_centre(w["box"]), h) <= 2 for h in head_at)), None)
        facts = shape_facts(s)
        what = f"marked {mark['printed']}" if mark else "drawn like a column" if INK.inked(s) else "a plain outline"
        name("in_schedule_box", f"{what}, {_drawn_size(s, ppi)}, inside the column schedule's table", _centre(s["box"]), mark["mark"] if mark else None,
             len(shapes) - 1, (), facts if not mark else [f for f in facts if f == "in_table"])
    for w in apart:
        word_state[id(w)] = ("named", "in the column schedule's table")
    for w in ours + other:
        word_state.setdefault(id(w), ("named", "a number or tag in a run of text" if w["in_text"] else
                                      "not a mark of the schedule, at no column outline"))
    # ── 5. which drawing each stands in ──
    for c in columns:
        c["box"] = shapes[c["k"]]["box"]
    like = [n for n in named if n.get("k") is not None and (n["solid"] or n["mark"]) and not CERT.excluded(n["facts"])]
    rounds = [(*_centre(s["box"]), s["sides"][0] / 2.0) for s in raw if s["shape"] == "round" and 4.0 <= s["sides"][0] / 2.0 <= 24.0]
    views = V.read(page, columns, like, plan_heads, levels, the_floor, ink.strokes(), V.grid_labels(rounds, word_spots, lines))
    goes_on = V.continues(words_here)
    if goes_on:
        views.why.append(f"the sheet says its plan goes on elsewhere: {goes_on!r}")
    plan = {"columns": columns, "named": named, "ppi": ppi, "scale_why": scale_why, "alias": alias, "stray": stray,
            "implied": [r for r, _s in implied], "title_levels": sorted({lv for h in plan_heads if h["strong"] for lv in h["levels"]}, key=_level_rank),
            "walls": [(round((b[0] + b[2]) / 2, 1), round((b[1] + b[3]) / 2, 1), b[2] - b[0], b[3] - b[1]) for b in walls], "scales": sorted({round(v, 4) for v, _b in found}),
            "nts": any(re.search(r"\bN\.?T\.?S\b|NOT TO SCALE", p["text"].upper()) for p in words_here),
            "drawn_things": len(page.drawings), "no_count": views.no_count, "views": None, "one": list(dict.fromkeys(views.why)),
            "page": size,
            "inked_sides": [(*s["sides"], s["shape"]) for s in raw if INK.inked(s) and s["shape"] != "odd" and not in_table(s["box"])],
            "things": [(*_centre(s["box"]), *s["sides"]) for s in shapes], "words": word_spots}
    main = views.views.get(None)
    if not plan["no_count"] and main and columns and views.drawings and isinstance(views.drawings, V.Slabs):
        # what stands apart from the one slab that holds the columns
        x0, y0, x1, y1 = views.drawings.box[main]
        for n in named:
            if n.get("k") is not None and not views.drawings.of(n["box"]) == main:
                cx, cy = _centre(n["box"])
                # something filled may be a post on a slab of its own: that it is small, or its specks loose, does not settle it
                may = n["solid"] and set(n["facts"]) <= {"loose", "small"}
                # and a mark of the schedule in an outline says more than where it stands, unless it is in a circle
                may = may or n["mark"] and n["kind"] != "bubble"
                # nor is it settled for an outline of its own that stands in another slab: that may be a part of the floor
                own = views.drawings.of(n["box"])
                may = may or own and not shapes[n["k"]].get("cell") and views.drawings.large(own, [n["box"]]) \
                    and (not ppi or max(shapes[n["k"]]["sides"]) <= 1.6 * ppi * max(z[-1] for z in sizes))
                if not may and not (x0 - 6 <= cx <= x1 + 6 and y0 - 6 <= cy <= y1 + 6):
                    n["facts"] = n["facts"] + ["outside"]
    elif not plan["no_count"] and main and not columns and views.drawings:
        x0, y0, x1, y1 = views.drawings.box[main]
        for n in named:
            if n.get("k") is not None and views.drawings.of(n["box"]) != main:
                cx, cy = _centre(n["box"])
                if not (n["mark"] and n["kind"] != "bubble") and not (x0 - 6 <= cx <= x1 + 6 and y0 - 6 <= cy <= y1 + 6):
                    n["facts"] = n["facts"] + ["apart"]
    if not plan["no_count"]:
        _part_views(plan, views, shapes, shape_state, ppi, [p["box"] for p in words_here if _SAMPLES.match(p["text"].upper().strip())],
                    [p["box"] for p in words_here if _EXPLAINS.search(p["text"].upper())])
    _witnesses(plan["columns"], schedule)
    plan["main"] = views.views
    plan["ledger"] = [{"what": "outline", "at": [round(v, 1) for v in _centre(shapes[k]["box"])], "state": st, "why": why, "k": k}
                      for k, (st, why) in sorted(shape_state.items())]
    plan["ledger"] += [{"what": "mark", "printed": w["printed"], "at": [round(v, 1) for v in _centre(w["box"])],
                        "state": word_state[id(w)][0], "why": word_state[id(w)][1]} for w in ours + other + apart]
    assert len(shape_state) == len(shapes)
    return plan


#: words in an outline, and words right beside one, that call it a column
_SAYS_IN = re.compile(r"\b(COLS?|COLUMNS?|POSTS?|PIERS?|CONC|CONCRETE|EXIST|EXISTING|EXTG|EXG)\b")
_SAYS_OTHER = re.compile(r"\b(SLABS?|WALLS?|BEAMS?|FRAMED|FOOTINGS?|FTG|PADS?|CURBS?|PLANTERS?)\b")
_SAYS_COLUMN = re.compile(r"\b(COLS?|COLUMNS?|POSTS?|PIERS?)\b")
#: a mark with one of these is a note about a column of another floor
_ELSEWHERE = re.compile(r"\b(ABOVE|BELOW|UNDER|OVER|BEYOND|UP ONLY|DN ONLY|STOPS?|DISCONTINUED|TERMINATES?|HUNG|REMOVED?)\b")
#: words that explain a sample of a column
_EXPLAINS = re.compile(r"^[=:\- ]*((INDICATES|DENOTES|DESIGNATES|REPRESENTS|TYPICAL|TYP\.?|CONC\.?|CONCRETE|REINF\.?|REINFORCED|R\.?C\.?|NEW|EXISTING|EXIST\.?) )*"
                       r"(COLS?\.?|COLUMNS?)( (MARK|TAG|NUMBER|NO\.?|SIZE|ABOVE|BELOW|AND|&|SEE|PER|IN|SCHEDULES?|SCHED\.?|,))*[.,]?( SEE.*)?$")


def _a_cell(s: dict, ppi: float, sized: bool) -> bool:
    """Whether a space between lines is looked at: anything with a fill in it, and a plain one unless it is thinner than any column."""
    return INK.inked(s) or sized or s["sides"][0] >= THINNEST_IN * ppi


def _witnesses(columns: Sequence[dict], schedule: dict) -> None:
    """What each counted column says of the scale, as "witness": its drawn size against the sizes its mark is scheduled at, {"size": the
    scheduled one its proportions fit, "ratio": drawn over scheduled}, both None where none fits; None where nothing can be measured."""
    for c in columns:
        c["witness"] = None
        d = c.get("drawn_in")
        zs = list(dict.fromkeys(z for z in schedule["cells"].get(c["mark"], {}).values() if z and (z[0] == "round") == (c["shape"] == "round")))
        if not d or not zs or c["by"] == "leader":
            continue
        rs = [(d[0] / z[1] if z[0] == "round" else math.sqrt(d[0] * d[1] / (z[1] * z[2])), z) for z in zs
              if z[0] == "round" or 1 / SHAPE_TOL <= (d[1] / max(d[0], 0.1)) / (z[2] / z[1]) <= SHAPE_TOL]
        if rs:
            r, z = min(rs, key=lambda t: abs(t[0] - 1.0))
            c["witness"] = {"size": z, "ratio": r}
        else:
            # of other proportions, but one side as scheduled: a question about its size, not about the scale
            half = any(abs(a - b) <= SIZE_TOL_IN for z in zs for a in d for b in z[1:])
            c["witness"] = None if half else {"size": None, "ratio": None}


def _led(free, used_w, word_state, shapes, held, beside, shape_state, lines, schedule, ppi, ours) -> List[Tuple[dict, int]]:
    """[(mark, outline)] for the marks with no outline round them that a leader ties to an outline of their own scheduled size, or that
    stand right beside a plain one of it. Two facts, the tie and the size; and one mark, one outline."""
    if not ppi:
        return []
    left = [w for w in free if id(w) not in used_w and id(w) not in word_state and w in ours and len(w["marks"]) == 1]
    open_ = [k for k, s in enumerate(shapes) if k not in held and k not in beside and k not in shape_state and "patch" not in s and not s["dashed"]
             and not s.get("pale")]

    def own(w, k):
        s = shapes[k]
        return any(z and _size_agrees(z, s["sides"][0] / ppi, s["sides"][1] / ppi, s["shape"]) for z in schedule["cells"].get(w["mark"], {}).values())
    ends = lines.reshape(-1, 2, 2) if len(lines) else np.zeros((0, 2, 2))
    ties: List[Tuple[dict, int]] = []
    for w in left:
        b, h = w["box"], w["h"]
        got = {k for k in open_ if own(w, k) and _box_gap(b, shapes[k]["box"]) <= BESIDE_H * h}
        at = [(i, e) for i in range(len(ends)) for e in (0, 1)
              if b[0] - h <= ends[i, e, 0] <= b[2] + h and b[1] - 0.6 * h <= ends[i, e, 1] <= b[3] + 0.6 * h] if len(ends) < 4000 else \
            [(int(i), e) for e in (0, 1) for i in np.nonzero((ends[:, e, 0] >= b[0] - h) & (ends[:, e, 0] <= b[2] + h) & (ends[:, e, 1] >= b[1] - 0.6 * h)
                                                              & (ends[:, e, 1] <= b[3] + 0.6 * h))[0]]
        for i, e in at:
            p, seen = ends[i, 1 - e], {i}
            for _ in range(3):
                hit = {k for k in open_ if _box_gap((*p, *p), shapes[k]["box"]) <= 2.0}
                if hit:
                    got |= hit
                    break
                more = [(int(j), q) for q in (0, 1) for j in np.nonzero(np.hypot(*(ends[:, q] - p).T) <= 1.0)[0] if int(j) not in seen]
                if len(more) != 1:
                    break
                seen.add(more[0][0])
                p = ends[more[0][0], 1 - more[0][1]]
        if len(got) == 1 and own(w, next(iter(got))):
            ties.append((w, next(iter(got))))
    n = Counter(k for _w, k in ties)
    return [(w, k) for w, k in ties if n[k] == 1]


def _signs_in(s: dict, raw: Sequence[dict], triangles: Sequence[tuple]) -> bool:
    """A plain outline with an arrow head, or a filled dot far smaller than itself, standing in it."""
    b, a = s["box"], s["sides"][0] * s["sides"][1]
    for q in [t for t in triangles] + [r["box"] for r in raw if INK.inked(r) and r["sides"][1] <= 0.75 * s["sides"][0]]:
        if (q[2] - q[0]) * (q[3] - q[1]) <= 0.12 * a and b[0] - 1 <= q[0] and q[2] <= b[2] + 1 and b[1] - 1 <= q[1] and q[3] <= b[3] + 1 \
                and _in_shape(s, *_centre(q)):
            return True
    return False


def _one_side_on(b, c) -> bool:
    """One whole side of box b lies on the outline of box c, from outside it."""
    for i in (0, 1):
        j = 1 - i
        if min(abs(b[i] - c[i + 2]), abs(b[i + 2] - c[i])) <= 1.5 and b[j] >= c[j] - 1.5 and b[j + 2] <= c[j + 2] + 1.5:
            return True
    return False


THINNEST_IN = 8.0                        # a concrete column is not built thinner


def _solid_form(s: dict, ppi: Optional[float], sizes: Sequence[tuple]) -> List[str]:
    """What the size of something filled or speckled says against a column, against the schedule's own columns: far smaller than all
    of them, with no part as thick, or longer. An odd size alone says nothing."""
    if not ppi or not sizes:
        return []
    least, longest = min(z[1] for z in sizes), max(z[-1] for z in sizes)
    a, b = s["sides"][0] / ppi, s["sides"][1] / ppi
    if b < min(10.0, 0.8 * least):
        return ["small"]
    specks = s.get("patch") == "speckle" or not (s["dark"] or s.get("filled"))
    if not specks and a < min(THINNEST_IN, 0.8 * least) and a * b < 0.5 * min(z[1] * z[-1] for z in sizes):
        return ["thin"]
    return ["long"] if INK.is_long(s, ppi) and b > longest + SIZE_TOL_IN else []


def _bar_sizes(page) -> List[tuple]:
    return [(t, x0, (top + bot) / 2, bot - top) for t, x0, top, _x1, bot, _d in page.directed_word_boxes if t.startswith("#")]


def _on_a_line(s: dict, lines, words_here: Sequence[dict], shapes: Sequence[dict], marks: Sequence[str]) -> List[str]:
    """What a small filled dot is joined to: "bar" when a line runs through it that has a bar size ("#5@12") written along it, "leader"
    when one line and no other points at its middle, ends at it, and starts at some words that are no column mark and at no other
    outline."""
    if not len(lines):
        return []
    (cx, cy), r = _centre(s["box"]), max(s["sides"]) / 2.0
    d = lines[:, 2:] - lines[:, :2]
    n = np.sqrt(np.maximum((d * d).sum(1), 1e-9))
    t = np.clip((((cx, cy) - lines[:, :2]) * d).sum(1) / n ** 2, 0.0, 1.0)
    near = np.hypot(*(lines[:, :2] + t[:, None] * d - (cx, cy)).T)
    bars = [p["box"] for p in words_here if "#" in p["text"]]
    for x1, y1, x2, y2 in lines[(near <= max(0.6 * r, 1.5)) & (n >= 30.0)]:
        box = (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))
        if any(_box_gap(box, b) <= 0.9 * min(b[3] - b[1], b[2] - b[0]) for b in bars):
            return ["bar"]
    # a line that points at the middle and stops in the dot or just short of it
    aims = np.abs(d[:, 0] * (cy - lines[:, 1]) - d[:, 1] * (cx - lines[:, 0])) / n <= max(0.35 * r, 1.0)
    ends = [(int(i), e) for i in np.nonzero(aims & (near <= r + 4.0) & (n >= 2.5 * r) & ((t <= 0.0) | (t >= 1.0) | (near <= 0.6 * r)))[0]
            for e in (0, 1) if math.dist(lines[i, 2 * e:2 * e + 2], (cx, cy)) <= r + 4.0]
    if len({i for i, _e in ends}) != 1:
        return []
    i, e = ends[0]
    # follow it, over its bends and past other leaders that start at the same words
    todo, seen = [(tuple(lines[i, 2 - 2 * e:4 - 2 * e]), None, 0)], {i}
    while todo:
        at, along, bends = todo.pop(0)
        if any(_box_gap(along or (*at, *at), p["box"]) <= 1.2 * min(p["box"][3] - p["box"][1], p["box"][2] - p["box"][0])
               and len(p["text"]) > 1 and norm_mark(p["text"]) not in marks for p in words_here):
            note = " ".join(p["text"].upper() for p in words_here if _box_gap(along or (*at, *at), p["box"]) <= 3.0 * min(p["box"][3] - p["box"][1], p["box"][2] - p["box"][0]))
            if _SAYS_COLUMN.search(note):
                return ["leads_to_column"]
            return [] if any(q is not s and INK.inked(q) and _box_gap((*at, *at), q["box"]) <= 3.0 for q in shapes) else ["leader"]
        go = [(int(j), 1 - q) for q in (0, 1) for j in np.nonzero(np.hypot(*(lines[:, 2 * q:2 * q + 2] - at).T) <= 1.0)[0] if int(j) not in seen]
        if bends >= 3 or len(go) > 4:
            continue
        for j, q in go:
            seen.add(j)
            x1, y1, x2, y2 = lines[j]
            flat = min(abs(x1 - x2), abs(y1 - y2)) <= 0.5
            todo.append(((float(lines[j, 2 * q]), float(lines[j, 2 * q + 1])),
                         (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)) if flat else None, bends + 1))
    return []


def _same_box(a, b, tol: float = 2.0) -> bool:
    return all(abs(a[i] - b[i]) <= tol for i in range(4))


def _pointers(shapes: Sequence[dict], page) -> set:
    """The filled corners round a section bubble: a plain circle with a sheet's number in it."""
    refs = [((x0 + x1) / 2, (top + bot) / 2) for t, x0, top, x1, bot, _d in page.directed_word_boxes if sheet_ref(t)]
    bubbles = [s for s in shapes if s["shape"] == "round" and any(_in_shape(s, x, y) for x, y in refs)]
    out = set()
    for k, s in enumerate(shapes):
        if s["shape"] != "odd" and "patch" not in s or not (s.get("filled") or s["dark"]):
            continue
        for c in bubbles:
            r, b = c["sides"][0] / 2.0, s["box"]
            far = max(math.dist(_centre(c["box"]), p) for p in ((b[0], b[1]), (b[2], b[1]), (b[0], b[3]), (b[2], b[3])))
            if _box_gap(b, c["box"]) <= 1.5 and far <= 2.3 * r:
                out.add(k)
    # the sliver of a pointer that joins two of its corners
    corners = [shapes[k]["box"] for k in out]
    out |= {k for k, s in enumerate(shapes) if any(s is c for c in bubbles) and any(_box_gap(s["box"], b) <= 1.5 for b in corners)}     # the bubble itself
    return out | {k for k, s in enumerate(shapes) if "patch" in s and sum(_box_gap(s["box"], b) <= 1.0 for b in corners) >= 2
                  and any(_box_gap(s["box"], c["box"]) <= 0.0 for c in bubbles)}


#: the heading of a list of samples. A column right under one may be a sample: it is named, never counted, and never shut out
_SAMPLES = re.compile(r"^((COLUMN|PLAN|DRAWING|STRUCTURAL|FRAMING|WALL|SYMBOLS?|HATCH) )*(LEGENDS?|KEY|SYMBOLS?)[:.]?$")


def _part_views(plan, views, shapes, shape_state, ppi, samples=(), explained=()) -> None:
    """Leave in the count only what stands in a floor's own drawing, once; the rest is named, with the drawing it stands in."""
    several = None not in views.views
    own = {k for k in views.views.values() if k}
    second, again = set(views.copies), set(views.again)
    keep = []
    for i, c in enumerate(plan["columns"]):
        k = views.at[i]
        title = views.titles.get(k)
        x, y = c["at"]
        over = next((t for t, b in views.under if -20 <= b[1] - y <= 200 and b[0] - 130 <= x <= b[2] + 130), None)
        sample = any(0 <= y - b[3] <= 110 and b[0] - 90 <= x <= b[2] + 90 for b in samples)
        q = c["box"]
        said = any(0 <= b[0] - q[2] <= 60 and b[1] - 6 <= y <= b[3] + 6 for b in explained)
        if k in own and i not in second and i not in again and not sample and not over and not said:
            keep.append(dict(c, view=k) if several else c)
            continue
        why = ("the same marks stand in the same arrangement elsewhere on the sheet: a second print of the floor" if i in second else
               f"{c['mark']} is drawn twice where each mark names one place: one of the two may be a drawing of the other" if i in again else
               "stands right under the heading of a legend or key: a sample, or a column" if sample and k in own else
               "has words beside it that explain a column, as a sample in a legend has" if said and k in own else
               f"stands right over the title {over}, which names another plan" if over and k in own else
               "stands apart from the plan on this sheet" + (f", in the drawing titled {title}" if title else ""))
        shape_state[c["k"]] = ("named", why)
        plan["named"].append({"kind": "apart", "mark": c["mark"], "at": c["at"], "why": why, "size": _drawn_size(shapes[c["k"]], ppi), "k": c["k"],
                              "facts": [], "solid": c["evident"], "empty": False,
                              "box": c["box"], "like_column": True, "view": k if several and k in own else None})
    plan["columns"] = keep
    if several:
        plan["views"] = dict(views.views)
        for n in plan["named"] + plan["stray"]:
            at = views.drawings.of(n["box"]) if n.get("box") else views.drawings.at(*n["at"])
            n["view"] = at if at in own else None


def view_of(plan: dict, level: str) -> dict:
    """The part of a sheet's reading that is one floor's: all of it, unless the sheet draws several titled plans."""
    views = plan.get("views")
    if not views or level not in views or plan.get("no_count"):
        return plan
    if not views[level]:
        return dict(plan, no_count=f"no drawing on the sheet is titled for the {the_floor(level)}")
    own = lambda x: x.get("view") in (None, views[level])                                      # noqa: E731
    return dict(plan, columns=[c for c in plan["columns"] if c.get("view") == views[level]], named=[n for n in plan["named"] if own(n)],
                stray=[p for p in plan["stray"] if own(p)], main={None: views[level]})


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
            times = next((drawn[0] / z[1] for z in shape_ok if drawn[0] >= 1.9 * z[1] and abs(drawn[0] / z[1] * z[-1] / drawn[1] - 1.0) <= 0.04), None)
            if times:                           # both sides alike: a drawing of it at a larger scale, not a column of this plan
                return {"confirmed": False, "size": None,
                        "why": f"contradiction: drawn {times:.3g} times its scheduled size {size_text(shape_ok[0])}, as an enlarged drawing shows it"}
            # drawn as a column: that it is there is proven, its size is the question. A plain outline may be anything
            # with a mark at it and filled like the marked columns round it, alone at its mark and near the scheduled size
            near = any(0.6 <= drawn[0] / z[1] <= 1.6 and 0.6 <= drawn[1] / z[-1] <= 1.6 for z in shape_ok)
            return {"confirmed": bool(col.get("evident")) and near and bool(col.get("alone", True)) and bool(col.get("like_others", True)), "size": None,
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


#: what the third proof is about: the schedule against the plan
SCHEDULE_KINDS = ("contradiction", "ends_here", "scheduled_not_found", "scheduled_one_side_not_found", "mark_not_in_schedule", "schedule_unread")
SIZE_OPEN = "size not settled"
SIZE_TO_SETTLE = "size to settle"       # drawn and scheduled sizes disagree: the column is counted, its size is not
#: facts that are measured in inches: none of them holds on a sheet whose scale is not proven
SCALED_FACTS = ("size", "small", "thin", "long")
SCALE_LEAST = 3                         # so many marked columns drawn at their scheduled size prove the printed scale
PLACES_KEPT = 60


def runs_through(schedule: dict, mark: str, level: str) -> bool:
    """The schedule has this mark both under and over the floor."""
    row = schedule["cells"].get(mark, {})
    below, above = stories_at(schedule, level)
    return below in row and above in row


def scale_proof(plan: dict, sisters: Sequence[float] = ()) -> dict:
    """The printed scale of a plan shown true by its own marked columns; on a plan of fewer than three, by two other plans of the set
    proven at that scale and no column against it."""
    ppi = plan["ppi"]
    if not ppi:
        return CERT.proof(CERT.SCALE, False, plan.get("scale_why") or "no scale on this sheet, so sizes were not checked")
    seen = [(c["by"], c["witness"]) for c in plan["columns"] if c.get("witness")]
    fit = [w for _by, w in seen if w["ratio"] and abs(w["ratio"] - 1.0) <= SCALE_TOL]
    # a mark beside an outline was matched to it by its place alone. That the sizes come out right is a witness of its own where they are of
    # two or more sizes, or many times of one that is not square
    if len({w["size"] for w in fit}) < 2 and sum(w["size"][0] == "rect" and w["size"][1] != w["size"][2] for w in fit) < 6:
        seen = [t for t in seen if t[0] == "inside"]
        fit = [w for _by, w in seen if w["ratio"] and abs(w["ratio"] - 1.0) <= SCALE_TOL]
    good, n = len(fit), len(seen)
    if good >= SCALE_LEAST and good * 2 > n:
        return CERT.proof(CERT.SCALE, True, f"{good} of {n} marked columns are drawn at their scheduled size at the printed scale")
    if good * 2 >= n and sum(abs(v / ppi - 1.0) <= 0.001 for v in sisters) >= 2 and (good or not n):
        return CERT.proof(CERT.SCALE, True, "the printed scale is the one proven on this set's other plans")
    return CERT.proof(CERT.SCALE, False, "the printed scale is not shown to be this plan's: " + (
        f"{good} of {n} marked columns are drawn at their scheduled size by it" if n else "no marked column could be measured against the schedule"))


def _places(plan: dict) -> Dict[str, Tuple[float, float]]:
    """Where each mark that stands once on a plan stands."""
    at: Dict[str, list] = defaultdict(list)
    for c in plan["columns"] + [n for n in plan["named"] if n.get("k") is not None and n.get("mark")]:
        at[c["mark"]].append(tuple(c["at"]))
    return {m: v[0] for m, v in at.items() if len(v) == 1}


def _at_its_place(plan: dict, under: Optional[dict], schedule: dict, level: str, mark: str) -> Optional[dict]:
    """The outline with no mark read at it that stands where the floor below has this mark, at this mark's size there."""
    if not under or not plan["ppi"]:
        return None
    was, now = _places(under), _places(plan)
    both = [m for m in was if m in now]
    if mark not in was or len(both) < 3:
        return None
    x, y = (was[mark][i] + median([now[m][i] - was[m][i] for m in both]) for i in (0, 1))
    z = schedule["cells"].get(mark, {}).get(stories_at(schedule, level)[0])
    for n in plan["named"]:
        if n.get("k") is None or n.get("mark") or math.dist(n["at"], (x, y)) > 12.0 * max(plan["ppi"], 1.0) or not n.get("box"):
            continue
        a, b = sorted(((n["box"][2] - n["box"][0]) / plan["ppi"], (n["box"][3] - n["box"][1]) / plan["ppi"]))
        if z and _size_agrees(z, a, b, "round" if z[0] == "round" else "rect"):
            return n
    return None


def floor_result(plan: dict, schedule: dict, level: str, rising: bool = False, sisters: Sequence[float] = (),
                 under: Optional[dict] = None) -> Dict[str, Any]:
    """The count of one floor from one plan: confirmed columns, everything else by name, and the certificate that says whether the number
    is whole. `plan["set_solid"]`: every column counted in this set is filled or speckled. `under`: the reading of the floor below."""
    plan = view_of(plan, level)
    if plan.get("no_count"):
        why = f"not counted: {plan['no_count']}"
        rest = [dict(n, facts=n["facts"] + (["unfilled"] if n.get("empty") and plan.get("set_solid") else []))
                for n in plan["named"] if n.get("k") is not None]
        left = [{"kind": "not_placed" if x.get("solid", True) or x["mark"] else x["kind"], "mark": x["mark"], "at": x["at"], "open": True,
                 "why": "stands on the sheet and is in no floor's number",
                 "size": x.get("size") or ("{:g}x{:g} in".format(*x["drawn_in"]) if x.get("drawn_in") else None)}
                for x in [dict(c, solid=True) for c in plan["columns"]] + [n for n in rest if not CERT.excluded(n["facts"])]]
        return {"level": level, "count": None, "by_mark": {}, "by_size": {}, "columns": [],
                "left_out": _grouped([n for n in rest if CERT.excluded(n["facts"])]),
                "certificate": [CERT.proof(CERT.ONE_DRAWING, False, plan["no_count"])],
                "named": [{"kind": "unsplit_sheet", "mark": None, "at": None, "open": True, "why": why}] + left}
    scale = scale_proof(plan, sisters)
    named, left = [], []
    for n in plan["named"]:
        facts = [f for f in n["facts"] if scale["held"] or f not in SCALED_FACTS]
        if n.get("empty") and plan.get("set_solid") and not n.get("speaks"):
            facts.append("unfilled")
        if n.get("k") is not None and n.get("mark") and not n.get("solid") and ends_at(schedule, n["mark"], level):
            facts.append("schedule_ends")
        if n.get("speaks"):
            facts = []
        n = {k: v for k, v in n.items() if k in ("kind", "mark", "at", "why", "size", "solid")}
        n["facts"] = facts
        if CERT.excluded(facts) and n["kind"] not in ("dashed", "bubble") or CERT.excluded(facts) and not n["mark"]:
            left.append(n)
        else:
            named.append(n)
    for m, n in sorted(Counter(w["mark"] for w in plan["stray"]).items(), key=lambda t: _natural(t[0])):
        ws = [w for w in plan["stray"] if w["mark"] == m]
        if any(w["lettered"] for w in ws):
            named.append({"kind": "mark_in_words", "mark": m, "at": ws[0]["at"], "facts": ws[0]["facts"],
                          "why": f"printed {n} time(s) in a line of words, with no column outline at it"})
        else:
            named.append({"kind": "number_not_taken_as_mark", "mark": m, "at": None, "facts": ws[0]["facts"],
                          "why": f"{n} bare number(s) reading {m} {CERT.words(ws[0]['facts'])}: not taken as marks"})
    confirmed = []
    for c in plan["columns"]:
        r = resolve(c, schedule, level, rising)
        if r["confirmed"]:
            confirmed.append(dict(c, size=r["size"], to_settle=r.get("to_settle")))
            if r.get("to_settle"):
                named.append({"kind": "size_contradiction", "mark": c["mark"], "at": c["at"], "why": r["why"]})
            elif r["why"]:
                named.append({"kind": "size_gap", "mark": c["mark"], "at": c["at"], "why": r["why"]})
        elif r.get("ends_here") and not c["evident"] and plan.get("set_solid"):
            named.append({"kind": "ends_here", "mark": c["mark"], "at": c["at"], "facts": ["schedule_ends", "drawn_empty_here"],
                          "size": "{:g}x{:g} in".format(*c["drawn_in"]) if c.get("drawn_in") else None,
                          "why": f"the schedule ends {c['mark']} below the {the_floor(level)}, and it is drawn empty there on a set that fills its columns"})
        else:
            named.append({"kind": "ends_here" if r.get("ends_here") else "contradiction", "mark": c["mark"], "at": c["at"], "why": r["why"],
                          "size": "{:g}x{:g} in".format(*c["drawn_in"]) if c.get("drawn_in") else None})
    drawn = {c["mark"] for c in plan["columns"]}
    seen_below = {n["mark"] for n in plan["named"] if n["kind"] == "dashed"}
    below, above = stories_at(schedule, level)
    ended = []
    for m in schedule["marks"]:
        row = schedule["cells"].get(m, {})
        # a mark scheduled both under and over this floor runs through it: the plan must show it
        must = below in row and above in row
        may = not must and (below in row or above in row)
        if m not in drawn and (must or may):
            facts = []
            # one mark, one statement: an outline that carries it has its own entry already
            if any(n.get("mark") == m and n["kind"] not in ("mark_in_words", "number_not_taken_as_mark", "mark_without_outline") for n in named) \
                    or not must and any(n.get("mark") == m for n in left):
                continue
            if ends_at(schedule, m, level):
                facts = ["schedule_ends"] + (["drawn_broken_here"] if m in seen_below else [])
            it = _at_its_place(plan, under, schedule, level, m)
            if it:
                broken = "broken" in it["facts"] or it.get("empty") and plan.get("set_solid")
                facts += ["drawn_broken_here" if "broken" in it["facts"] else "drawn_empty_here"] if broken and facts and len(facts) < 2 else []
                named.append({"kind": "scheduled_not_found" if must else "scheduled_one_side_not_found", "mark": m, "at": it["at"], "facts": facts,
                              "size": it.get("size"), "why": f"no mark could be read at the outline that stands where the floor below has {m}: it may be {m}"
                              + (f", which the schedule ends below the {the_floor(level)}" if "schedule_ends" in facts else "")})
                continue
            if facts == ["schedule_ends"]:
                ended.append(m)
                continue
            named.append({"kind": "scheduled_not_found" if must else "scheduled_one_side_not_found", "mark": m, "at": None, "facts": facts,
                          "why": f"the schedule has {m} {'under and over' if must else 'under or over'} "
                                 f"the {the_floor(level)} and no confirmed outline carries it on the plan"})
    # a mark the schedule ends under this floor and that is not here: it stops below, unless something drawn like a column has no answer yet
    answered = not any(CERT.is_open(n) and (n.get("size") or n.get("solid")) for n in named)
    for m in ended:
        named.append({"kind": "scheduled_one_side_not_found", "mark": m, "at": None, "facts": ["schedule_ends"] + (["nothing_open"] if answered else []),
                      "why": f"the schedule ends {m} below the {the_floor(level)} and the plan does not show it"
                             + ("" if answered else ", but shows outlines with no answer: one of them may be it")})
    if not plan["ppi"] and confirmed:
        named.append({"kind": "sizes_not_checked", "mark": None, "at": None, "why": scale["said"] + ", sizes not checked"
                      if "sizes" not in scale["said"] else "no scale on this sheet, sizes not checked"})
    gaps = [g for g in schedule["gaps"] if g.get("level") is None]
    for n in named:
        n["open"] = CERT.is_open(n)
    open_ = [n for n in named if n["open"]]
    off = [n for n in open_ if n["kind"] in SCHEDULE_KINDS]
    odd = [n for n in open_ if n["kind"] not in SCHEDULE_KINDS + ("sizes_not_checked",)]
    at_floor = sorted({m for m in schedule["marks"] if above is not None and above in schedule["cells"].get(m, {})}, key=_natural)
    found = {c["mark"] for c in confirmed}
    if found != set(at_floor) and not off:
        off = [{"mark": m} for m in sorted(found ^ set(at_floor), key=_natural)]
    cert = [
        CERT.proof(CERT.ONE_DRAWING, not plan["one"], "; ".join(plan["one"]) or
                   (f"all {len(confirmed)} stand in the one plan drawn on the sheet" if confirmed else "the sheet draws one plan")),
        CERT.proof(CERT.NOTHING_LEFT_OUT, not odd, _count_words(odd) if odd else
                   f"{len(left)} other outlines of a column's size are each left out for two reasons"),
        CERT.proof(CERT.SCHEDULE_AGREES, not off and not gaps and above is not None,
                   "the schedule and the plan do not show the same marks here: " + ", ".join(dict.fromkeys(str(n["mark"]) for n in off)) if off else
                   "a line of the schedule could not be placed at a floor" if gaps else
                   f"the schedule has no line that starts at the {the_floor(level)}" if above is None else
                   f"the {len(at_floor)} marks the schedule starts at the {the_floor(level)} are the marks found" if at_floor else
                   f"the schedule starts no column at the {the_floor(level)}, and none was counted"),
        scale]
    return {"level": level, "count": len(confirmed), "by_mark": dict(Counter(c["mark"] for c in confirmed)),
            "by_size": dict(Counter(c["size"] or (f"{SIZE_TO_SETTLE}, {c['to_settle']}" if c["to_settle"] else SIZE_OPEN)
                                    for c in confirmed)),
            "columns": confirmed, "named": named, "left_out": _grouped(left) + _long_walls(plan), "certificate": cert}


def _long_walls(plan: dict) -> List[dict]:
    """The concrete longer than a column can be, with its places, so that nothing filled goes unsaid."""
    by: Dict[Optional[str], list] = defaultdict(list)
    for x, y, w, h in plan.get("walls") or []:
        by[f"{min(w, h) / plan['ppi']:.0f}x{max(w, h) / plan['ppi']:.0f} in over all" if plan.get("ppi") else None].append([x, y])
    return [{"why": f"longer than {INK.LONG_MAX_IN / 12:g} ft, as a wall is", "size": z, "n": len(at), "at": at[:PLACES_KEPT], "solid": True, "walls": True}
            for z, at in sorted(by.items(), key=lambda t: str(t[0]))]


def _count_words(items: Sequence[dict]) -> str:
    n = sum(1 for x in items if x.get("size"))
    m = len(items) - n
    said = ([f"{n} outline{'s' if n > 1 else ''} not counted"] if n else []) + ([f"{m} mark{'s' if m > 1 else ''} with no outline"] if m else [])
    return " and ".join(said)


def _grouped(items: Sequence[dict]) -> List[dict]:
    """What is left out for two reasons, one entry for each reason and size, with the places."""
    out: Dict[tuple, dict] = {}
    for n in items:
        g = out.setdefault((CERT.words(n["facts"]), n.get("size")), {"why": CERT.words(n["facts"]), "size": n.get("size"), "n": 0, "at": [],
                                                                     "solid": bool(n.get("solid"))})
        if set(n["facts"]) & {"runs_on", "treads", "hatch_space"}:     # no outline of its own: a space the sheet's lines leave
            g["space"] = True
        g["n"] += 1
        if len(g["at"]) < PLACES_KEPT:
            g["at"].append(n["at"])
    return sorted(out.values(), key=lambda g: (g["why"], str(g["size"])))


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
                 "left_out": [], "certificate": [CERT.proof(CERT.ONE_DRAWING, False, why or "its plan was not read")],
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
    if any(n.get("mark") and n.get("like_column") and n["kind"] not in ("bubble", "in_schedule_box", "mark_not_in_schedule") for n in plan["named"]) \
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
    wall_marks: set = set()

    def opened(p, use):
        pg = open_page(p)
        try:
            return use(pg)
        finally:
            pg.close()
    for p in struct:
        sn, title = p.get("sheet_number"), p.get("sheet_title")
        try:
            def look(pg):
                wall_marks.update(marks_of_walls(pg))
                g = read_schedule(pg)
                return g, not g and claims_schedule(pg, title)
            got, claims = opened(p, look)
        except Exception:                                                # noqa: BLE001 - said below, never silent
            log.exception("columns by mark: the schedule search failed on %s", sn)
            got, claims = None, True
        if got:
            found.append((sn, got))
            on_sheet[_key(p)] = got
        elif claims:
            unread.append({"sheet": sn, "title": title})
    schedule = merge_schedules(found)
    walls = frozenset(wall_marks)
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

    def plan_of(p, forms: Sequence[dict] = ()) -> Optional[dict]:
        """The sheet's reading, or None when it failed (said where it is used)."""
        k = _key(p)
        if k not in plans:
            t = on_sheet.get(k) or {}
            try:
                plans[k] = opened(p, lambda pg: read_plan(
                    pg, schedule, refs=refs, tables=t.get("tables", ()), proven=t.get("proven", True), heads=t.get("heads", ()),
                    levels=levels_of(p.get("sheet_title")), title=p.get("sheet_title"), forms=forms, wall_marks=walls))
            except Exception:                                            # noqa: BLE001 - said below, never silent
                log.exception("columns by mark: %s could not be read", p.get("sheet_number"))
                plans[k] = None
        return plans[k]

    # the sheets that are no floor's plan first: what the plan sheets share with one that holds no plan is the printed form of the set.
    # What is drawn on a sheet decides whether it holds a plan, never the words of its title; one that turns out to hold columns is no
    # witness, and the plans are read again without it.
    titled = {lv: list(ps) for lv, ps in claims_.items()}
    apart = [plan_of(p) for p in skipped_pages]
    forms = [g for g in apart if g and not any(c["evident"] for c in g["columns"])]
    while True:
        claims_ = {lv: list(ps) for lv, ps in titled.items()}
        for p in [p for ps in titled.values() for p in ps]:
            got = plan_of(p, forms)
            # a second titled plan on a sheet, of a floor its own title leaves out, is that floor's plan
            for lv in (got or {}).get("views") or {}:
                if p not in claims_.setdefault(lv, []) and any(c.get("view") == got["views"][lv] for c in got["columns"]):
                    claims_[lv].append(p)
        claims_ = {lv: ps for lv, ps in claims_.items() if ps}
        used = list({id(g): g for ps in claims_.values() for p in ps for g in (plan_of(p),) if g}.values())
        plan_scales = [g["ppi"] for g in used if g["ppi"]]
        for g in apart:
            if g:
                g["like_columns"] = _unmarked_like(g, g["inked_sides"], sizes, plan_scales)
        good = [g for g in forms if not _holds_columns(g, plan_scales)[0]]
        if len(good) == len(forms):
            break
        forms = good
        for p in [p for ps in titled.values() for p in ps]:
            plans.pop(_key(p), None)
    for u, p, got in zip(skipped, skipped_pages, apart):
        words = str(u["title"] or "").upper()
        says_plan = bool(u["levels"]) or K.floors_status(u["title"])[0] in ("other", "unparsed") or \
            bool(re.search(r"\bPLANS?\b|\bFRAMING\b|\bFRMG\b", words) and not re.search(r"\b(PLOT|SITE|KEY)\b", words))
        if got is None:
            u.update(open=True, failed=True, why="it could not be read")
            continue
        holds, what = _holds_columns(got, plan_scales)
        if holds:
            u.update(open=True, holds=True)
            if not u["levels"]:
                u["why"] = "it holds columns but its floor is not clear"
        elif says_plan and (u["levels"] or got["drawn_things"] < 40):
            u.update(open=True)
        else:
            u["drawn"] = what
    single = {lv: v for lv, ps in claims_.items() if len(ps) == 1 for g in (plan_of(ps[0]),) if g for v in (view_of(g, lv),)
              if not v["no_count"]}
    counted = [c for lv, v in single.items() for c in v["columns"] if resolve(c, schedule, lv)["confirmed"]]
    # the way this set fills its columns, by all its plans: a marked one filled so is like the others also on a sheet with one or two
    ways = Counter(c["fill"] for c in counted if c["evident"])
    for g in used:
        for c in g["columns"]:
            c["like_others"] = c["like_others"] or c["evident"] and ways[c["fill"]] >= 3 and ways[c["fill"]] == max(ways.values())
    for g in used:
        g["set_solid"] = len(counted) >= 3 and all(c["evident"] for c in counted)
    proven_at = {id(g): g["ppi"] for g in used if not g["views"] and not g["no_count"] and scale_proof(g)["held"]}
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
        lower = [x for x in single if _level_rank(x) < _level_rank(lv)]
        res = floor_result(got, schedule, lv, rising, [v for q, v in proven_at.items() if q != id(got)],
                           single[max(lower, key=_level_rank)] if lower else None)
        res["sheet"] = p.get("sheet_number")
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
            why = f"{u['sheet']} ({u['title']!r}) was not read: {u['why']}"
            f["named"].append({"kind": "unread_sheet", "mark": None, "at": None, "open": True, "why": why})
            _withdraw(f, CERT.ONE_DRAWING, why)
    # a sheet that holds columns at a floor it does not name in its title: the floor its own plan titles name, else it may be any
    for u, got in zip(skipped, apart):
        if not (got and u.get("holds") and not u["levels"]):
            continue
        own = [lv for lv in got["title_levels"] if lv in floors]
        for lv in own or list(floors):
            why = f"{u['sheet']} ({u['title']!r}) holds columns" + (f" and a plan titled for the {the_floor(lv)}" if own else " and names no floor") \
                  + ": they may be of this floor"
            floors[lv]["named"].append({"kind": "unread_sheet", "mark": None, "at": None, "open": True, "why": why})
            _withdraw(floors[lv], CERT.ONE_DRAWING, why)
    if unread:
        for f in floors.values():
            _withdraw(f, CERT.SCHEDULE_AGREES, "a column schedule of this set could not be read")
    return {"schedule": schedule, "floors": floors, "sheets": sheets, "skipped_sheets": skipped, "rising": rising,
            "unread_schedules": unread, "building_levels": building_levels(pages)}


def marks_of_walls(page) -> set:
    """The marks of a wall schedule printed on this page; none where no heading says there is one."""
    if not any(re.search(r"\bWALLS?\b.*\bSCHED", p["text"].upper()) for p in phrases(page)):
        return set()
    return {m for w in page.words for m in (norm_mark(str(w[0]).strip(":,().")),) if is_wall_mark(m)}


def _withdraw(floor: dict, name: str, why: str) -> None:
    """One proof of a floor's certificate taken back."""
    floor["certificate"] = [CERT.proof(name, False, why) if p["proof"] == name else p for p in floor["certificate"]]


def building_levels(pages: Sequence[dict]) -> List[str]:
    """Every level the titles of the structural and the architect's plans name: the floors of the building."""
    from lib import plan_title_floors as TF
    out: Dict[str, None] = {}
    for p in pages:
        title = str(p.get("sheet_title") or "")
        if (K.is_discipline(p, "S") or K.is_discipline(p, "A")) and re.search(r"\bPLANS?\b", title.upper()):
            for lv in tuple(levels_of(title)) or tuple(re.sub(r"\W+", "_", str(x).upper()) for x in TF.parse(title).get("other_levels") or ()):
                out.setdefault(lv)
    return sorted(out, key=_level_rank)


def _architect_of(pages, p, lv, res, plan_of) -> dict:
    """This floor's count against the architect's plan of it, or why there is no comparing them."""
    own = [q for q in pages if K.is_discipline(q, "A") and lv in levels_of(q.get("sheet_title"))]
    base = "BULKHEAD" if lv in _ABOVE_ROOF else lv
    a, why = K.plan_for(own, "A", base)
    theirs = plan_of(a) if a else None
    if a and (theirs is None or theirs["no_count"]):
        return {"compared": False, "why": f"{a.get('sheet_number')}: {theirs['no_count'] if theirs else 'could not be read'}"}
    return architect_check(res, view_of(theirs, lv) if theirs else None, str(p.get("sheet_number")),
                           str(a.get("sheet_number")) if a else str(why))


def report(colset: Optional[dict]) -> Optional[dict]:
    """What a pass stores: each floor's count and every name, without the polygons."""
    if not colset:
        return None
    return {"schedule_sheets": colset["schedule"]["sheets"], "schedule_gaps": colset["schedule"]["gaps"],
            "skipped_sheets": colset["skipped_sheets"], "unread_schedules": colset.get("unread_schedules") or [],
            "schedule_levels": {lv: [m for m in colset["schedule"]["marks"] if lv in colset["schedule"]["cells"].get(m, {})]
                                for lv in colset["schedule"]["levels"]},
            "building_levels": colset.get("building_levels") or [],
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
        ev = {"mark_is": c["by"], "printed": c["printed"], "column_by_mark": {k: v for k, v in c.items() if k not in ("k", "view", "box", "witness", "fill")},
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
