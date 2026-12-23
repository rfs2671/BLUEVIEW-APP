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
import math
import re
from collections import Counter, defaultdict
from statistics import median
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from lib import plan_sheet_kind as K
from lib import plan_structural_concrete as SC

SIZE_TOL_IN = 1.0
SIDE_MIN_IN, SIDE_MAX_IN, ASPECT_MAX = 6.0, 60.0, 5.0
#: without a proven scale, a column outline is no longer than this on paper (pt)
SIDE_MAX_PT, SIDE_MIN_PT = 90.0, 4.0
WORD_PT = 2.0                     # a mark's text may touch or just cross its outline
PLAN_PPI = (0.37, 6.1)            # points per inch of a 1/16" to a 1" = 1'-0" plan
STUB_PT = 1.2                     # a stroke shorter than this is a dot or a speckle, never part of a column's side
#: a mark stands beside an outline when the gap is at most this many text heights
BESIDE_H = 1.2
SPECKLE_PT = 3.0

_MARK = re.compile(r"^(?:[A-Z]{1,3}-?)?\d{1,3}[A-Z]?$")
_NUM = r"(\d{1,2}(?:\.\d+)?)"
_RECT_SIZE = re.compile(rf'^{_NUM}"?[X×]{_NUM}"?(?:COL\.?)?$')
_FT_SIZE = re.compile(r"^(\d)'-?(\d{1,2})?\"?[X×](\d)'-?(\d{1,2})?\"?$")
_ROUND_SIZE = re.compile(rf'^(?:{_NUM}"?(?:Ø|⌀|DIA\.?|DIAM\.?|DIAMETER|ROUND|RND\.?)|(?:Ø|⌀|DIA\.?)\s?{_NUM}"?)$')
#: a schedule cell that repeats the cell above it, and one that says there is no column. Closed: any other words in a cell with
#: no size are a named gap
DITTO = frozenset({"DO", "DO.", "DITTO", "DITTO.", '"', "''", "\u201d", "\u201c", "\u3003"})
NO_COLUMN = frozenset({"-", "--", "\u2014", "\u2013", "N/A", "NONE"})
_DEFERRED = re.compile(r"\b(SEE\s*(PLAN|DWG|DETAIL|ARCH|NOTE)|VARIES|VAR\.|TBD|T\.B\.D)")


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
    return dict(parts[0], marks=marks, levels=sorted(levels, key=_level_rank), cells=cells, gaps=gaps, tables=boxes_,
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
        pitch = median([b - a for a, b in zip(xs, xs[1:])])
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
    col = _own_rows(col)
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
    for k, i in col_of.items():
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
                    gaps.append({"mark": m, "level": s, "why": f"the schedule says {text!r}, not a size"})
                elif s in cells[m] and cells[m][s] != size:
                    gaps.append({"mark": m, "level": s, "why": f"the schedule prints two sizes, {size_text(cells[m][s])} and "
                                                               f"{size_text(size)}"})
                    cells[m][s] = None
                else:
                    cells[m][s] = size
                    where[(m, s)] = y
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
    return {"marks": marks, "levels": levels, "cells": {m: dict(cells.get(m, {})) for m in marks}, "gaps": gaps,
            "score": (score[0], len(levels)), "labels_on_lines": on_lines, "transposed": flip,
            "header": (head_y, tuple(m for c in line for m in c[1])), "lines": headers,
            "tables": [_swap(table) if flip else table]}


def _own_rows(col: list) -> list:
    """The labels of one unbroken run of rows: a floor's name printed far below or above the table is not one of its rows."""
    rows = sorted(col, key=lambda t: _centre(t[1])[1])
    steps = [_centre(b[1])[1] - _centre(a[1])[1] for a, b in zip(rows, rows[1:])]
    pitch = median([d for d in steps if d > 1.0] or [0.0])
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
                    gaps.append({"mark": m, "level": lv, "sheet": sheet, "why": "two schedule sheets give different sizes"})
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
            n = ctypes.c_int()
            if R.FPDFPageObj_GetDashCount(obj) <= 0:
                return
            got = page._path_items(obj, _mul(matrix(obj), pm))
            if got:
                out.append(got["rect"])
            del n
    if not hasattr(page, "_pg"):
        return out
    with PDFIUM_LOCK:
        raw = page._pg.raw
        for i in range(R.FPDFPage_CountObjects(raw)):
            walk(R.FPDFPage_GetObject(raw, i), (1.0, 0.0, 0.0, 1.0, 0.0, 0.0), 0)
    return out


def _sides_of(poly) -> Optional[Tuple[float, float]]:
    th = SC.rect_angle(poly)
    if len(poly) != 4 or th is None:
        return None
    r = SC._rot(poly, th)
    w = max(p[0] for p in r) - min(p[0] for p in r)
    h = max(p[1] for p in r) - min(p[1] for p in r)
    return (min(w, h), max(w, h)) if abs(SC.area(poly) - w * h) <= 0.05 * w * h else None


def _fits(short, long_, ppi) -> bool:
    if ppi:
        return (SIDE_MIN_IN <= short / ppi and long_ / ppi <= SIDE_MAX_IN and long_ <= ASPECT_MAX * short)
    return SIDE_MIN_PT <= short and long_ <= SIDE_MAX_PT and long_ <= ASPECT_MAX * short


def _two_triangles(d: dict) -> bool:
    """A solid rectangle filled as two triangles: six lines, each three closing on itself, together covering their box."""
    items, r = d["items"], d["rect"]
    if len(items) != 6 or any(i[0] != "l" for i in items):
        return False
    halves = [items[:3], items[3:]]
    if any(math.dist(h[0][1], h[-1][-1]) > 0.5 for h in halves):
        return False
    box = (r[2] - r[0]) * (r[3] - r[1])
    return bool(box) and abs(sum(SC.area([i[1] for i in h]) for h in halves) - box) <= 0.05 * box


def column_shapes(page, ppi: Optional[float], dashed: Sequence[tuple] = ()) -> List[dict]:
    """Every closed rectangle or circle of column size drawn in ink, once: {"polygon","box","shape","sides","dark","hint",
    "dashed","texture"}."""
    from lib import plan_cells as pc
    from lib import plan_sheet as PS
    edge = pc.title_block_edge(PS.display_segments(page), page.width, page.height)
    out: Dict[tuple, dict] = {}
    bits: List[tuple] = []
    for d in page.drawings:
        r = d["rect"]
        if max(r[2] - r[0], r[3] - r[1]) <= SPECKLE_PT:
            bits.append(((r[0] + r[2]) / 2, (r[1] + r[3]) / 2))
            continue
        stroked = d.get("width") is not None
        lum = SC._lum(d.get("colour"))
        dark_fill = bool(d.get("filled")) and lum <= SC.DARK_MAX
        # a column filled grey (an architect's usual way) is a fill too: anything darker than the pale underlay and masks
        body_fill = bool(d.get("filled")) and lum < SC.UNDERLAY_MIN
        if not (body_fill or (stroked and lum < SC.UNDERLAY_MIN)):
            continue
        if (r[0] + r[2]) / 2 > edge or len(d["items"]) > 80:
            continue
        runs = SC._closed_runs(d)
        if body_fill and _two_triangles(d):
            corners = [(r[0], r[1]), (r[2], r[1]), (r[2], r[3]), (r[0], r[3])]
            runs = [{"vertices": corners, "samples": corners, "curved": False}]
        for run in runs:
            circ = SC._circle_of(run)
            if circ:
                cx, cy, rad = circ
                if not _fits(2 * rad, 2 * rad, ppi):
                    continue
                poly = [(cx + rad * math.cos(2 * math.pi * k / 24), cy + rad * math.sin(2 * math.pi * k / 24)) for k in range(24)]
                sides, shape = (2 * rad, 2 * rad), "round"
            else:
                poly = SC.simplify(run["vertices"])
                sides, shape = _sides_of(poly), "rect"
                if not sides or not _fits(sides[0], sides[1], ppi):
                    continue
            box = SC._poly_box(poly)
            key = tuple(round(v / 2.0) for v in box) + (shape,)
            s = out.get(key)
            if s is None:
                s = out[key] = {"polygon": [list(p) for p in poly], "box": box, "shape": shape, "sides": sides,
                                "dark": False, "filled": False, "hint": False, "dashed": False, "texture": 0, "draws": 0}
            s["draws"] += 1
            s["dark"] |= dark_fill
            s["filled"] |= body_fill
            s["hint"] |= "COL" in str(d.get("layer") or "").split("|")[-1].upper()
    shapes = list(out.values())
    grid: Dict[tuple, list] = defaultdict(list)
    for x, y in bits:
        grid[(int(x // 50), int(y // 50))].append((x, y))
    for s in shapes:
        b = s["box"]
        s["texture"] = sum(1 for i in range(int(b[0] // 50), int(b[2] // 50) + 1)
                           for j in range(int(b[1] // 50), int(b[3] // 50) + 1)
                           for x, y in grid.get((i, j), ()) if b[0] < x < b[2] and b[1] < y < b[3])
        # drawn broken only: a solid line or a fill on the same outline is a column at this level under a dashed one
        broken = sum(1 for r in dashed if all(abs(b[k] - r[k]) <= 1.5 for k in range(4)))
        s["dashed"] = broken > 0 and not s["filled"] and not s["dark"] and s["draws"] <= broken
    return shapes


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


def _range_dot(page, s: dict) -> bool:
    """A dot with one straight line running through its centre to an arrowhead at EACH end: the mark for the range a
    reinforcing bar is repeated over. A grid or centre line has no arrowheads at its ends."""
    b = s["box"]
    cx, cy = _centre(b)
    heads = [d["rect"] for d in page.drawings
             if d.get("filled") and len(d["items"]) == 3 and max(d["rect"][2] - d["rect"][0], d["rect"][3] - d["rect"][1]) <= 14]
    for d in page.drawings:
        if len(d["items"]) != 1 or d["items"][0][0] != "l":
            continue
        (x1, y1), (x2, y2) = d["items"][0][1], d["items"][0][2]
        for axis, mid, lo, hi in ((0, cx, b[0], b[2]), (1, cy, b[1], b[3])):
            ends = sorted(((x1, y1), (x2, y2)), key=lambda p: p[1 - axis])
            side = (b[1], b[3]) if axis == 0 else (b[0], b[2])
            if (abs(ends[0][axis] - mid) <= 1.0 and abs(ends[1][axis] - mid) <= 1.0
                    and ends[0][1 - axis] < side[0] - 2 and ends[1][1 - axis] > side[1] + 2
                    and all(any(r[0] - 1.5 <= x <= r[2] + 1.5 and r[1] - 1.5 <= y <= r[3] + 1.5 for r in heads) for x, y in ends)):
                return True
    return False


def sheet_scale(page) -> Optional[float]:
    """Points per real inch: the concrete reader's scale reading, else the one scale printed with its "=" run into a word
    ('=1\'-0"'). Only a scale a building plan is drawn at is taken (1/16" to 1" to the foot): anything else is a figure
    misread as a scale. None when the sheet gives none or two different ones; the outlines are then judged in points."""
    got = SC.sheet_pt_per_in(page)
    if got and PLAN_PPI[0] <= got <= PLAN_PPI[1]:
        return got
    seen = set()
    for p in phrases(page):
        for m in re.finditer(r"(?<![\d/])(\d+)(?:/(\d+))?\"\s*=\s*1'-\s*0\"", p["text"]):
            num, den = int(m.group(1)), int(m.group(2) or 1)
            if num and den and PLAN_PPI[0] <= 72.0 * num / den / 12.0 <= PLAN_PPI[1]:
                seen.add(72.0 * num / den / 12.0)
    return seen.pop() if len(seen) == 1 else None


def _has_round(schedule: dict, mark: str) -> bool:
    return any(z and z[0] == "round" for z in schedule["cells"].get(mark, {}).values())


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


def read_plan(page, schedule: dict, *, dashed: Optional[Sequence[tuple]] = None,
              refs: frozenset = frozenset(), tables: Sequence[tuple] = ()) -> Dict[str, Any]:
    """Columns of one plan by mark. {"columns", "named", "ledger", "ppi", "alias"}; floor-independent. `tables` are the
    boxes of a column schedule printed on this same sheet: what stands in them is the schedule, not the plan.

    THE LEDGER: every closed outline of column size and every mark-like word has one entry in "ledger", and each is
    "counted", "named" (in "named", with why) or "set_aside" (with why it is no column). Nothing is left without one."""
    ppi = sheet_scale(page)
    from lib import plan_cells as pc
    from lib import plan_sheet as PS
    segments = PS.display_segments(page)
    edge = pc.title_block_edge(segments, page.width, page.height)

    def on_plan(box):
        x, y = _centre(box)
        return x < edge and not any(t[0] <= x <= t[2] and t[1] <= y <= t[3] for t in tables)
    ours, other, alias = plan_word_marks(page, schedule["marks"], refs)
    in_table = [w for w in ours + other if not on_plan(w["box"]) and _centre(w["box"])[0] < edge]
    ours = [w for w in ours if on_plan(w["box"])]
    other = [w for w in other if on_plan(w["box"])]
    drawn = column_shapes(page, ppi, _dashed_rects(page) if dashed is None else dashed)
    shapes = [s for s in drawn if on_plan(s["box"])]
    boxed = [s for s in drawn if not on_plan(s["box"]) and _centre(s["box"])[0] < edge]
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
    named: List[dict] = []
    shape_state: Dict[int, tuple] = {}
    word_state: Dict[int, tuple] = {}

    def name(kind, why, at, mark=None, k=None, words=()):
        named.append({"kind": kind, "mark": mark, "at": [round(at[0], 1), round(at[1], 1)], "why": why})
        if k is not None:
            shape_state[k] = ("named", why)
            named[-1]["size"] = _drawn_size(shapes[k], ppi)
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
        return sh["texture"] >= SC.SPECKLE_MIN or sh["dark"] or sh.get("filled") or sh["hint"]

    # ── 1. the mark inside an outline ──
    inside_first = sorted(ours + other, key=lambda w: w["in_text"])
    held: Dict[int, list] = defaultdict(list)
    free = []
    drawn_closed = len(shapes)
    # words standing in a closed outline first: an outline put together from loose strokes (below) never takes a mark
    # away from a closed one
    inside_first.sort(key=lambda w: not any(_in_shape(s, *_centre(w["box"])) for s in shapes))
    for w in inside_first:
        x, y = _centre(w["box"])
        # a lettered mark of the schedule is one even where a note runs into it; a bare number there needs the outline to
        # be drawn as a column
        own = lettered(w) and w in ours
        inner = [k for k, s in enumerate(shapes[:drawn_closed]) if _in_shape(s, x, y)] \
            or [k for k, s in enumerate(shapes) if k >= drawn_closed and _in_shape(s, x, y)]
        if inner:
            k = min(inner, key=lambda k: shapes[k]["sides"][0] * shapes[k]["sides"][1])
            if not w["in_text"] or (evidence(shapes[k]) or own) and not any(not x["in_text"] for x in held[k]):
                held[k].append(w)
            continue
        box = _segment_box(segs_h, segs_v, x, y, ppi, w["box"])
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
    sizes = [z for row in schedule["cells"].values() for z in row.values() if z]
    families = {_family(m) for m in schedule["marks"]} | ({""} if alias else set())

    def scheduled_size(sh):
        return bool(ppi) and any(_size_agrees(z, sh["sides"][0] / ppi, sh["sides"][1] / ppi, sh["shape"]) for z in sizes)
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
            if is_wall_mark(w["mark"]):
                aside(f"marked {w['printed']}: a wall, not a column", k, ws)
            elif evidence(s) or _family(w["mark"]) in families or scheduled_size(s):
                name("mark_not_in_schedule", f"{w['printed']!r} stands in a column-shaped outline and is not in the column "
                                             "schedule", (cx, cy), w["mark"], k, ws)
            else:
                aside(f"holds {w['printed']!r}, not a mark of the schedule, and is not drawn as a column", k, ws)
            continue
        w = min(known, key=lambda w: math.dist(_centre(w["box"]), (cx, cy)))
        if len({x["mark"] for x in known}) > 1:
            name("two_marks", "one outline holds " + " and ".join(sorted({x["mark"] for x in known})), (cx, cy), w["mark"], k, ws)
            continue
        walls = [o for o in other if is_wall_mark(o["mark"]) and _in_shape(s, *_centre(o["box"]))]
        if walls:
            name("shear_wall", f"the outline is marked {walls[0]['printed']} too: a wall, not a column", (cx, cy), w["mark"], k, ws)
            continue
        if s["shape"] == "round":
            # a circle drawn as a column (filled or speckled) is one even with a beam running into its face
            leader = _leader_out(diag, s)
            if not _has_round(schedule, w["mark"]) and (leader or not evidence(s)):
                name("bubble", "a mark in a circle and the schedule gives this column no round size there: a grid, detail or view "
                               "bubble, not counted", (cx, cy), w["mark"], k, ws)
                continue
            if leader and not evidence(s):
                name("bubble_or_column", "a plain circle with a line running out of it: a round column or a grid bubble, not "
                                         "counted", (cx, cy), w["mark"], k, ws)
                continue
        col = {"mark": w["mark"], "printed": w["printed"], "polygon": s["polygon"], "shape": s["shape"], "by": by,
               "at": [round(cx, 1), round(cy, 1)], "h": w["h"], "solid": s["dark"] or s.get("filled", False),
               "evident": bool(evidence(s)),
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
            if not drawn_as_one:
                why = "a plain box round a mark may be a keynote: is it a column?"
            elif max(seen) > SHAPE_TOL * min(seen):
                why = "the outlines of this mark are of different shapes: which are columns?"
            elif not any((z[0] == "round") == (c["shape"] == "round") and
                         (z[0] == "round" or 1 / SHAPE_TOL <= ratio / (z[2] / z[1]) <= SHAPE_TOL) for z in cells):
                why = "the outline is not of the scheduled column's proportion: is it that column?"
            else:
                columns.append(c)
                continue
            name("no_scale", "no scale on this sheet, so not counted: " + why, c["at"], c["mark"], k, ws)
        if columns:
            named.append({"kind": "sizes_not_checked", "mark": None, "at": None, "why": "no scale on this sheet, sizes not checked"})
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
    # ── 4. every outline left over ──
    layers_hinted = any(s["hint"] for s in shapes)
    taken = [shapes[k]["box"] for k, st in shape_state.items() if st[0] != "set_aside"]
    # "3 #6" is a number of bars, never a mark: the figure run up against a bar size
    bar_sizes = [(x0, (top + bot) / 2, bot - top) for t, x0, top, _x1, bot, _d in page.directed_word_boxes if t.startswith("#")]
    for w in ours + other:
        if id(w) not in word_state and not lettered(w) and any(
                0 <= bx - w["box"][2] <= h and abs(by - _centre(w["box"])[1]) <= 0.5 * h for bx, by, h in bar_sizes):
            aside("a number of reinforcing bars", words=[w])
    loose = [w for w in ours if id(w) not in word_state]
    extra: List[dict] = []
    plain_sizes: Counter = Counter()
    tags = [((x0 + x1) / 2, (top + bot) / 2) for t, x0, top, x1, bot, _d in page.directed_word_boxes if sheet_ref(t) in refs]
    for k, s in enumerate(shapes):
        if k in shape_state:
            continue
        cx, cy = _centre(s["box"])
        b = s["box"]
        if any(t[0] - 2 <= cx <= t[2] + 2 and t[1] - 2 <= cy <= t[3] + 2 or b[0] <= (t[0] + t[2]) / 2 <= b[2]
               and b[1] <= (t[1] + t[3]) / 2 <= b[3] for t in taken):
            aside(_PART_OF, k)
            continue
        if s["shape"] == "round" and _range_dot(page, s):
            aside("a dot on a double-arrow line: the range of reinforcing bars", k)
            continue
        if s["dashed"]:
            aside("drawn broken and unmarked: not a column at this level", k)
            continue
        if any(_in_shape(s, x, y) for x, y in tags):
            aside("holds a sheet reference: a section or detail tag", k)
            continue
        looks = s["texture"] >= SC.SPECKLE_MIN or s["dark"] or s.get("filled") or (s["hint"] and layers_hinted)
        sized = scheduled_size(s)
        like = not ppi and any(abs(s["sides"][0] - c_[0]) <= 0.1 * c_[0] and abs(s["sides"][1] - c_[1]) <= 0.1 * c_[1]
                               for c_ in ((min(w_, h_), max(w_, h_)) for w_, h_ in
                                          ((c["box"][2] - c["box"][0], c["box"][3] - c["box"][1]) for c in
                                           (shapes[i] for i, st in shape_state.items() if st[0] == "counted"))))
        inside = [w for w in loose if _in_shape(s, *_centre(w["box"]))]
        odd = [w for w in other if id(w) not in word_state and lettered(w) and not is_wall_mark(w["mark"])
               and _family(w["mark"]) in families and _in_shape(s, *_centre(w["box"]))]
        if odd and (looks or sized or like):
            name("mark_not_in_schedule", f"{odd[0]['printed']!r} stands in a column-shaped outline and is not in the column "
                                         "schedule (it may be a mark run into a note)", (cx, cy), odd[0]["mark"], k, odd + inside)
        elif looks and (sized or not ppi):
            name("outline_without_mark", "drawn like a column of a schedule size and carries no mark", (cx, cy), None, k, inside)
        elif (sized or like) and (run_in := _mark_run_into(page, s, schedule["marks"])):
            name("mark_not_in_schedule", f"{run_in!r} stands in a column-shaped outline and is not in the column schedule (it may "
                                         "be a mark run into a note)", (cx, cy), None, k, inside)
        elif sized or like:
            name("plain_outline", "a plain outline of a column's size carries no mark", (cx, cy), None, k, inside)
        elif looks:
            name("outline_other_size", f"drawn like a column, {_drawn_size(s, ppi)}, not in the schedule", (cx, cy), None, k,
                 inside)
        elif inside and s["shape"] == "round" and not any(_has_round(schedule, w["mark"]) for w in inside):
            aside("a number in a plain circle, and the schedule gives no such round column: a title, grid or detail bubble", k,
                  inside)
        elif inside:
            name("mark_without_outline", f"{inside[0]['printed']!r} stands in a run of text inside a plain outline: not taken as "
                                         "its mark", (cx, cy), inside[0]["mark"], k, inside)
        else:
            aside(_PLAIN, k)
            plain_sizes[_drawn_size(s, ppi)] += 1
    # what stands inside the schedule's table is left out of the count, and said when it could be a column of the plan
    for s in boxed:
        cx, cy = _centre(s["box"])
        at = [round(cx, 1), round(cy, 1)]
        if evidence(s) and not s["dashed"]:
            why = f"drawn like a column, {_drawn_size(s, ppi)}, inside the column schedule's table: not counted"
            named.append({"kind": "in_schedule_box", "mark": None, "at": at, "why": why})
            extra.append({"what": "outline", "at": at, "state": "named", "why": why})
        else:
            extra.append({"what": "outline", "at": at, "state": "set_aside", "why": _IN_TABLE})
    extra += [{"what": "mark", "printed": w["printed"], "at": [round(v, 1) for v in _centre(w["box"])], "state": "set_aside",
               "why": _IN_TABLE} for w in in_table]
    for w in ours + other:
        if id(w) not in word_state:
            aside("a number or tag in a run of text" if w["in_text"] else "not a mark of the schedule, at no column outline",
                  words=[w])
    ledger = [{"what": "outline", "at": [round(v, 1) for v in _centre(shapes[k]["box"])], "state": st, "why": why}
              for k, (st, why) in sorted(shape_state.items())]
    ledger += [{"what": "mark", "printed": w["printed"], "at": [round(v, 1) for v in _centre(w["box"])],
                "state": word_state[id(w)][0], "why": word_state[id(w)][1]} for w in ours + other]
    assert len(shape_state) == len(shapes) and len(word_state) >= len(ours + other)
    ledger += extra
    return {"columns": columns, "named": named, "ledger": ledger, "ppi": ppi, "alias": alias, "numbers_elsewhere": dict(stray),
            "plain_sizes": dict(plain_sizes)}


def _mark_run_into(page, s: dict, marks: Sequence[str]) -> Optional[str]:
    """A word in the outline that begins with a lettered mark of the schedule and runs on: "C1SEE"."""
    lettered = [m for m in marks if not m[0].isdigit()]
    for t, x0, top, x1, bot, _d in page.directed_word_boxes:
        u = t.upper().strip(".:,()")
        if _in_shape(s, (x0 + x1) / 2, (top + bot) / 2) or _in_shape(s, x0 + 2, (top + bot) / 2):
            if any(u != m and u.startswith(m) for m in lettered):
                return t
    return None


_IN_TABLE = "inside the column schedule's table"


def _drawn_size(s: dict, ppi: Optional[float]) -> str:
    if not ppi:
        return "of a size the sheet's scale does not give"
    if s["shape"] == "round":
        return f"{round(s['sides'][0] / ppi)} in round"
    return f"{round(min(s['sides']) / ppi)}x{round(max(s['sides']) / ppi)} in"


_PLAIN = "a plain outline of no scheduled size"
SHAPE_TOL = 1.15             # how far one width-to-depth ratio may stand from another and be the same shape


def plain_left(plan: dict) -> Dict[str, int]:
    """The plain (not filled, not speckled) outlines of one plan that carry no mark and are not counted, by size."""
    out = Counter(plan.get("plain_sizes") or {})
    out.update(n["size"] for n in plan["named"] if n["kind"] == "plain_outline")
    return dict(out)


def left_out(plan: dict) -> Dict[str, int]:
    """The outlines of one plan left out of the count without being named one by one, by why. An outline that is part of one
    already counted or named is not left out."""
    return dict(Counter(e["why"] for e in plan["ledger"] if e["what"] == "outline" and e["state"] == "set_aside"
                        and e["why"] not in (_PART_OF, _PLAIN)))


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
        return {"confirmed": False, "size": None,
                "why": f"contradiction: the column schedule has no {mark} under or over {level}"}
    if ends_at(schedule, mark, level):
        return {"confirmed": False, "size": None, "ends_here": True,
                "why": f"the schedule ends {mark} below {level} and the plan draws it solid there"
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
                       + f" under and over {level}"}
    return {"confirmed": True, "size": size_text(shape_ok[0]), "why": None}


#: names that mean a column of that floor may be missing from its count (the floor then says "at least")
OPEN_KINDS = ("contradiction", "two_marks", "mark_not_in_schedule", "mark_without_outline", "outline_without_mark",
              "sizes_not_checked", "outline_other_size", "in_schedule_box", "ends_here", "no_scale", "bubble_or_column", "unread_sheet")
SIZE_OPEN = "size not settled"
SIZE_TO_SETTLE = "size to settle"       # drawn and scheduled sizes disagree: the column is counted, its size is not


def floor_result(plan: dict, schedule: dict, level: str, rising: bool = False) -> Dict[str, Any]:
    """The count of one floor from one plan: confirmed columns, and everything else by name."""
    named = list(plan["named"])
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
            named.append({"kind": "ends_here" if r.get("ends_here") else "contradiction", "mark": c["mark"], "at": c["at"], "why": r["why"]})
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
                          "open": not settled, "why": f"the schedule has {m} {'under and over' if must else 'under or over'} {level} "
                                 "and no confirmed outline carries it on the plan"})
    named = [n if "open" in n else dict(n, open=n["kind"] in OPEN_KINDS) for n in named]
    return {"level": level, "count": len(confirmed), "by_mark": dict(Counter(c["mark"] for c in confirmed)),
            "by_size": dict(Counter(c["size"] or (f"{SIZE_TO_SETTLE}, {c['to_settle']}" if c["to_settle"] else SIZE_OPEN)
                                    for c in confirmed)),
            "columns": confirmed, "named": named}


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


# a title that says it is some other drawing than a plan
_OTHER_DRAWING = re.compile(r"\b(DETAILS?|SCHEDULES?|NOTES?|SECTIONS?|ELEVATIONS?|DIAGRAMS?)\b")


def read_set(pages: Sequence[dict], open_page: Callable[[dict], Any]) -> Optional[Dict[str, Any]]:
    """The column schedule and every floor's columns of one set, or None when no sheet prints a column schedule.
    `pages`/`open_page` are plan_structural.run_track's contract. Floors come from sheet TITLES only; a typical plan counts
    once per floor it names."""
    struct = [p for p in pages if K.is_discipline(p, "S")]
    found = []
    tables: Dict[tuple, list] = {}
    for p in struct:
        pg = open_page(p)
        try:
            got = read_schedule(pg)
        finally:
            pg.close()
        if got:
            found.append((p.get("sheet_number"), got))
            tables[_key(p)] = got["tables"]
    schedule = merge_schedules(found)
    if not schedule:
        return None
    sheets: Dict[tuple, dict] = {}
    floors: Dict[str, dict] = {}
    skipped: List[dict] = []
    skipped_pages: List[dict] = []
    claims: Dict[str, list] = defaultdict(list)
    for p in struct:
        sn, title = p.get("sheet_number"), p.get("sheet_title")
        status, levels, _w = K.floors_status(title)
        why = K.not_whole_why(sn, title) or K.other_purpose_why(sn, title)
        words = str(title or "").upper()
        if not (levels and not why and "DETAIL" not in words):
            # could it be a plan of columns? a title that names a level, or says it is a plan or framing
            plan = bool(levels) or status != "none" or re.search(r"\bPLANS?\b|\bFRAMING\b|\bFRMG\b", words)
            if p.get("sheet_number") in schedule["sheets"] and not levels:
                plan = plan and "SCHEDULE" not in words
            skipped.append({"sheet": sn, "title": title, "why": why or f"the title {title!r} names no floor to count",
                            "levels": list(levels), "open": bool(plan)})
            skipped_pages.append(p)
            continue
        for lv in levels:
            claims[lv].append(p)
    plans: Dict[tuple, dict] = {}
    refs = frozenset(r for r in (sheet_ref(p.get("sheet_number")) for p in pages) if r)

    def plan_of(p):
        k = _key(p)
        if k not in plans:
            pg = open_page(p)
            try:
                plans[k] = read_plan(pg, schedule, refs=refs, tables=tables.get(k, ()))
            finally:
                pg.close()
        return plans[k]

    for u, p in zip(skipped, skipped_pages):
        if u["open"] or u["levels"] or _OTHER_DRAWING.search(str(u["title"] or "").upper()):
            continue
        got = plan_of(p)
        if got["columns"] or any(n["kind"] == "outline_without_mark" for n in got["named"]):
            u.update(open=True, holds=True, why="it holds columns but its floor is not clear")
    rising = rising_plans({lv: plan_of(ps[0]) for lv, ps in claims.items() if len(ps) == 1}, schedule)
    for lv in sorted(claims, key=_level_rank):
        ps = claims[lv]
        if len(ps) > 1:
            # never added together and never picked between: each sheet's own reading is said
            shows = "; ".join(f"{p.get('sheet_number')} shows {len(floor_result(plan_of(p), schedule, lv, rising)['columns'])}" for p in ps)
            floors[lv] = {"level": lv, "count": None, "by_mark": {}, "by_size": {}, "columns": [], "named": [
                {"kind": "two_plans", "mark": None, "at": None, "open": True,
                 "why": f"not counted: more than one plan is titled {lv} ({shows})"}]}
            continue
        p = ps[0]
        got = plan_of(p)
        res = floor_result(got, schedule, lv, rising)
        res["sheet"] = p.get("sheet_number")
        res["left_out"] = left_out(got)
        res["plain"] = plain_left(got)
        a, why = K.plan_for(pages, "A", lv)
        res["architect"] = architect_check(res, plan_of(a) if a else None, str(p.get("sheet_number")),
                                           str(a.get("sheet_number")) if a else str(why))
        floors[lv] = res
        sheets[_key(p)] = got
    # a sheet that could be a plan and was not read, by the floor its title names (else it stands for the set)
    for u in skipped:
        for lv in u["levels"] if u["open"] else ():
            f = floors.setdefault(lv, {"level": lv, "count": None, "by_mark": {}, "by_size": {}, "columns": [], "named": []})
            f["named"].append({"kind": "unread_sheet", "mark": None, "at": None, "open": True,
                               "why": f"{u['sheet']} ({u['title']!r}) was not read: {u['why']}"})
    return {"schedule": schedule, "floors": floors, "sheets": sheets, "skipped_sheets": skipped, "rising": rising}


def report(colset: Optional[dict]) -> Optional[dict]:
    """What a pass stores: each floor's count and every name, without the polygons."""
    if not colset:
        return None
    return {"schedule_sheets": colset["schedule"]["sheets"], "schedule_gaps": colset["schedule"]["gaps"],
            "skipped_sheets": colset["skipped_sheets"],
            "floors": {lv: {k: v for k, v in f.items() if k != "columns"} for lv, f in colset["floors"].items()}}


def merge(elements: List[dict], colset: Optional[dict], page_row: dict) -> List[dict]:
    """The elements of one S sheet with its columns by mark in them. An element the other readers made of the same outline
    (a wall layer holds columns too) is replaced, not counted twice."""
    plan = (colset or {}).get("sheets", {}).get(_key(page_row))
    if not plan or not plan["columns"]:
        return elements
    boxes = [SC._poly_box(c["polygon"]) for c in plan["columns"]]

    def same(e):
        if e.get("element") not in ("wall", "bearing_wall", "braced_frame", "column", "post"):
            return False
        b = SC._poly_box(e["polygon"])
        return any(all(abs(b[i] - c[i]) <= 2.0 for i in range(4)) for c in boxes)
    out = [e for e in elements if not same(e)]
    for c in plan["columns"]:
        out.append({"element": "column", "polygon": c["polygon"], "tag": c["mark"],
                    "attrs": {"system": "concrete_column", "material": "concrete", "mark": c["mark"], "drawn_as": "at_level", "shape": c["shape"],
                              "drawn_in": c["drawn_in"], "size_from": "column schedule"},
                    "evidence": {"mark_is": c["by"], "printed": c["printed"], "column_by_mark": c,
                                 "schedule": colset["schedule"]["sheets"]}})
    return out


def for_floor(element: dict, attrs: dict, colset: Optional[dict], level: str) -> Optional[dict]:
    """The row attributes of one element on one floor: unchanged for anything but a column by mark; None for a column that
    floor contradicts (it is named in the report, never stored as confirmed)."""
    col = (element.get("evidence") or {}).get("column_by_mark")
    if not col:
        return attrs
    r = resolve(col, colset["schedule"], level, colset.get("rising", False))
    if not r["confirmed"]:
        return None
    return dict(attrs, size=r["size"], size_note=r["why"])


__all__ = ["read_schedule", "read_plan", "read_set", "report", "merge", "for_floor", "floor_result", "resolve", "parse_size",
           "floor_label", "norm_mark"]
