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
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple

import numpy as np
from scipy.spatial import cKDTree

from lib import plan_column_certificate as CERT
from lib import plan_column_ink as INK
from lib import plan_column_views as V
from lib import plan_page_shown as SHOWN
from lib import plan_sheet_kind as K
from lib import plan_structural_concrete as SC
from lib.plan_isolation import FATAL
from lib.plan_text import one_trade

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
    s = re.sub(r"\b(EL|ELEV)\b:? ?[+\-]?\d.*$", "", s).strip()
    s = re.sub(r" ?\(? ?[+\-]? ?\d+'[-\d /\"]*\)?$", "", s).strip()            # its height printed after it
    # the top of a floor is the floor; a story named by the two floors it stands between starts at the first
    s = re.sub(r"^(TOP OF( THE)?|T ?/ ?O|T O|TO|T ?/)( ?(S|C|SLAB|CONC|CONCRETE|STEEL|STL))?( (OF|AT|@))? (?=\w)|[ ,-]+(T ?/ ?O|T O)( ?(S|C|SLAB|CONC|CONCRETE))?$", "", s).strip()
    s = re.sub(r"\bSTOR(E?Y)\b", "FLOOR", s)
    m = re.fullmatch(r"(.+?) ?(?:TO|-) ?(\d.+)", s)
    if m and _DRAWING.search(s) is None:
        a, b = (floor_label(q) for q in m.groups())
        if a and b and re.match(r"FLOOR_\d", a) and b == f"FLOOR_{int(a[6:]) + 1}":
            return a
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


_FROM_TO = re.compile(r"(?:FROM )?(?:FLOORS? |FLRS? |LEVELS? )?(.+?) ?(?:\b(?:UP )?TO\b|\bTHRU\b|\bTHROUGH\b|-|\u2013) ?(?:FLOORS? |FLRS? |LEVELS? )?(\w.*)")
_A_ROW = re.compile(r"\b(FLOORS?|FLRS?|FLS?|STOR(?:E?Y|IES)|LEVELS?|LVLS?|ROOF|CELLAR|BASEMENT|BULKHEAD|\d+(?:ST|ND|RD|TH))\b")


def row_label(text: str) -> Optional[str]:
    """What a row of the schedule stands for: the level its story starts at; "A>B" for a row that runs over several stories, from A up to B; or None."""
    s = re.sub(r"\s+", " ", text.upper().replace(".", " ")).strip()
    if len(s) <= 60 and _DRAWING.search(s) is None:
        m = _FROM_TO.fullmatch(s)
        many = re.match(r"(FROM )?(FLOORS|LEVELS|FLRS)\b", s)
        ends = [floor_label(q) or (floor_label(q + " FLOOR") if re.fullmatch(r"\d{1,2}(ST|ND|RD|TH)", q.strip()) else
                                   f"FLOOR_{int(q)}" if many and re.fullmatch(r"\d{1,2}", q.strip()) else None) for q in m.groups()] if m else []
        if len(ends) == 2 and all(ends) and _level_rank(ends[0]) < _level_rank(ends[1]):
            one = floor_label(text)                                    # from one floor to the next: one story
            return one if one == ends[0] else ">".join(ends)
        if m and all(_A_ROW.search(q) for q in m.groups()) and "T O" not in s and "T/O" not in s:
            return None                                                # it runs from one level to another, and which is not read
    return floor_label(text)


def _whole_labels(boxes: Sequence[tuple]) -> List[tuple]:
    """The phrases, with a row's name printed on two lines put together: "2ND FLOOR" over "TO ROOF"."""
    out = list(boxes)
    for i, (t, b) in enumerate(boxes):
        if not re.match(r"(UP )?(TO|THRU|THROUGH)\b", t.upper()) and not re.search(r"\b(TO|THRU|THROUGH)$|-$", t.upper().strip()):
            continue
        first = not re.match(r"(UP )?(TO|THRU|THROUGH)\b", t.upper())
        h = b[3] - b[1]
        near = [(abs(_centre(q)[1] - _centre(b)[1]), u, q) for j, (u, q) in enumerate(boxes) if j != i and _A_ROW.search(u.upper()) and min(q[2], b[2]) > max(q[0], b[0])
                and -0.5 * h <= (q[1] - b[3] if first else b[1] - q[3]) <= 1.2 * h]
        if near:
            _d, u, q = min(near)
            whole = f"{t} {u}" if first else f"{u} {t}"
            out = [e for e in out if e[1] is not b and e[1] is not q]
            out.append((whole, (min(b[0], q[0]), min(b[1], q[1]), max(b[2], q[2]), max(b[3], q[3]))))
    return out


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
        i = 1 if flip else 0
        runs = [(it[1][i], *sorted((it[1][1 - i], it[2][1 - i]))) for d in page.drawings for it in d["items"]
                if it[0] == "l" and abs(it[1][i] - it[2][i]) < 0.3 and abs(it[1][1 - i] - it[2][1 - i]) > 12.0]
        got = _read_banded(boxes, vr if flip else hr, flip, _with_heads(page, runs, i))
        if got and (best is None or got["score"] > best["score"]):
            best = got
    return best


def _with_heads(page, runs: Sequence[tuple], i: int) -> List[tuple]:
    """(across, from, to, whether an arrow head stands at an end of it) of every stroke: a small filled shape there, or short strokes that spread from it."""
    if not runs:
        return []
    small = [((d["rect"][0] + d["rect"][2]) / 2, (d["rect"][1] + d["rect"][3]) / 2) for d in page.drawings
             if d["filled"] and max(d["rect"][2] - d["rect"][0], d["rect"][3] - d["rect"][1]) <= 16.0]
    short = [q for d in page.drawings for it in d["items"] if it[0] == "l" and 2.0 <= math.dist(it[1], it[2]) <= 14.0
             and min(abs(it[1][0] - it[2][0]), abs(it[1][1] - it[2][1])) >= 0.5 for q in (it[1], it[2])]
    fills, barbs = (cKDTree(np.array(q, dtype=float).reshape(-1, 2)) if q else None for q in (small, short))
    out = []
    for x, a, z in runs:
        ends = [(x, y) if i == 0 else (y, x) for y in (a, z)]
        out.append((x, a, z, any(fills is not None and fills.query(p)[0] <= 8.0 or barbs is not None and len(barbs.query_ball_point(p, 1.0)) >= 2 for p in ends)))
    return out


def _read_banded(boxes, rules, flip, runs: Sequence[tuple] = ()) -> Optional[dict]:
    """A schedule set in more than one band on one sheet (marks C1..C4 over their rows, then C5..C8 over theirs): each band is
    read between its own line of marks and the next, so the whole schedule is read."""
    first = _read_oriented(boxes, rules, flip, runs)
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
        got = _read_oriented([(t, b) for t, b in boxes if lo <= _centre(b)[1] <= hi], rules, flip, runs)
        if got:
            parts.append(got)
    if len(parts) < 2 or sum(p["score"][0] for p in parts) < first["score"][0]:
        return first
    marks, levels, cells, gaps, spans = [], [], {}, [], {}
    for part in parts:
        spans.update(part["spans"])
        marks += [m for m in part["marks"] if m not in marks]
        levels += [lv for lv in part["levels"] if lv not in levels]
        gaps += part["gaps"]
        for m, row in part["cells"].items():
            cells.setdefault(m, {}).update(row)
    boxes_ = [b for part in parts for b in part["tables"]]
    return dict(parts[0], proven=all(p["proven"] for p in parts), heads=[b for p in parts for b in p["heads"]], marks=marks, levels=sorted(levels, key=_level_rank), cells=cells, gaps=gaps, spans=spans, tables=boxes_,
                score=(sum(p["score"][0] for p in parts), len(levels)))


def _read_oriented(boxes, rules, flip, runs: Sequence[tuple] = ()) -> Optional[dict]:
    """Marks in one horizontal line, floor labels down the side. `rules` are the table's lines across the floor axis, `runs` every stroke along it,
    each as it is drawn."""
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
    named_rows = _whole_labels(boxes)
    labels = [(row_label(t), b) for t, b in named_rows]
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
    if {lv for lv, _b in col} == {"ELEVATOR_BULKHEAD"}:                  # a word at a shaft or before a height: it names no row of a table by itself
        return None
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
    # a row of the table whose name was not read: its sizes are of floors this does not know
    side = (min(b[0] for _lv, b in col), max(b[2] for _lv, b in col))
    read = {id(b) for _lv, b in labels}
    unread = [(t, _centre(b)[1]) for t, b in named_rows if id(b) not in read and _A_ROW.search(t.upper()) and not marks_in(t) and min(b[2], side[1]) > max(b[0], side[0])
              and min(abs(_centre(b)[1] - y) for y in ys) <= 2.5 * (lab_pitch or 2 * pitch) and _DRAWING.search(t.upper()) is None]
    lost: Dict[int, str] = {}
    for k in col_of if unread else ():
        y, (e0, e1) = _centre(sizes[k][1])[1], cell_extent(k)
        t, yt = min(unread, key=lambda u: abs(u[1] - y))
        if e0 is not None and e1 is not None and e0 <= yt <= e1 and not any(e0 <= v <= e1 for v in ys) or \
                (e0 is None or e1 is None) and abs(yt - y) < min(abs(v - y) for v in ys) and abs(yt - y) <= 0.5 * (lab_pitch or 2 * pitch):
            lost[k] = t
    for k, t in lost.items():
        for m in line[col_of[k]][1]:
            if not is_wall_mark(m):
                gaps.append({"mark": m, "level": None, "why": f"the schedule's row {t[:40]!r} is not read, and it has a size for {m}"})
    col_of = {k: i for k, i in col_of.items() if k not in lost}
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
    # a size written once on an arrow that runs through several stories, from level to level, is the size of them all. Where the arrow has two
    # sizes, or the line no head, the stories with no size are asked; a line like it at most of the marks is one of the table's own
    if len(bottom_up) > 1:
        ys_ = [y for _lv, y in bottom_up]
        bands = [(lo, *sorted((ylo, yhi))) for (lo, ylo), (_hi, yhi) in zip(bottom_up, bottom_up[1:])] if on_lines else \
            [(lv, y - 0.5 * lab_pitch, y + 0.5 * lab_pitch) for lv, y in bottom_up]
        for i in range(len(xs)):
            own = [(_centre(sizes[k][1])[1], parse_size(sizes[k][0]), sizes[k][0]) for k, j in col_of.items() if j == i]
            for x, a, z, head in _over_words([r for r in runs if abs(r[0] - xs[i]) <= 0.35 * pitch], [y for y, _q, _t in own]):
                if z < min(ys_) - lab_pitch or a > max(ys_) + lab_pitch:
                    continue
                over = [lv for lv, p, q in bands if min(q, z) - max(p, a) >= 0.8 * (q - p)]
                on = {q: t for y, q, t in own if a <= y <= z and q}
                if not head and 2 * sum(any(abs(r[0] - x - (u - xs[i])) <= 2.0 and abs(r[1] - a) <= 2.0 and abs(r[2] - z) <= 2.0 for r in runs) for u in xs) > len(xs) \
                        and len([1 for y, q, _t in own if a <= y <= z]) > 1:
                    continue
                for m in line[i][1] if len(over) > 1 and on else ():
                    for s in over:
                        if is_wall_mark(m) or s in cells[m] or cells[m].get(s):
                            continue
                        cells[m][s] = next(iter(on)) if len(on) == 1 and head else None
                        if cells[m][s] is None:
                            gaps.append({"mark": m, "level": s, "why": "one line runs through this story and others with " + " and ".join(on.values()) + " on it"})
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
    none_at = False                                                       # the table says where there is no column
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
                none_at |= m in marks and word in NO_COLUMN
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
    # the most of the table blank, and no mark with a size in more than half of its stories: a size stands there for more stories than its own
    sized = [m for m in marks if any(cells[m].values())]
    if len(levels) >= 4 and sized and not none_at and max(len(cells[m]) for m in sized) <= 0.5 * len(levels) \
            and sum(len(cells[m]) for m in marks) < 0.4 * len(marks) * len(levels):
        for m in sized:
            for s in levels:
                if s not in cells[m] and _level_rank(s) < 100:         # nothing need stand on the roof
                    cells[m][s] = None
                    gaps.append({"mark": m, "level": s, "why": "the schedule leaves most of its stories blank at every column, and does not say which stories "
                                                               "each size is for"})
    spans = _spans_of(levels, cells, gaps, marks, on_lines)
    lx0 = min(b[0] for _lv, b in col)
    right = max(xs) + 0.5 * pitch
    table = (min(lx0, xs[0] - 0.5 * pitch) - 4.0, top_y, right + 4.0, bot_y)
    # where the table ends is known from three rows or more, or from a ruled line that closes it
    closed = any(a <= xs[0] + 1.0 and z >= xs[-1] - 1.0 and max(ys) < p <= bot_y for p, a, z in rules)
    return {"marks": marks, "levels": levels, "cells": {m: dict(cells.get(m, {})) for m in marks}, "gaps": gaps,
            "spans": {(lv, m): end for lv, end in spans.items() for m in marks}, "score": (score[0], len(levels)), "labels_on_lines": on_lines, "transposed": flip,
            "header": (head_y, tuple(m for c in line for m in c[1])), "lines": headers,
            "tables": [_swap(table) if flip else table], "proven": len(ys) >= 3 or closed,
            "heads": [_swap(c[2]) if flip else c[2] for c in line]}


def _spans_of(levels: List[str], cells: Dict[str, dict], gaps: List[dict], marks: Sequence[str], on_lines: bool) -> Dict[str, float]:
    """{level: the rank it runs up to} for the rows that run over several stories, each now named by the level it starts at. A row "A TO B" ends under B
    where the next row starts at B, takes B in where the next one starts right over it; at the top of the table whether B is in it is asked, and
    where the rows overlap or leave stories between them, the sizes are."""
    out: Dict[str, float] = {}
    starts = [_level_rank(lv) for lv in levels]
    for lv in [q for q in levels if ">" in q]:
        a, b = lv.split(">")
        top, rest = _level_rank(b), [q for q in starts if q > _level_rank(a)]
        clash = a in levels
        after = min(rest) if rest else None
        said = f"the schedule's row {level_words(a)} to {the_floor(b)}"
        why = None
        if on_lines or clash or after is not None and b != "ROOF" and not top <= after <= top + 1 or after is not None and after < top:
            why = f"{said} does not fit the rows beside it"
        end = after if after is not None and not why and b != "ROOF" else top
        for m in marks:
            row = cells[m]
            if lv not in row:
                continue
            z = row.pop(lv)
            row[a] = None if why or a in row else z
            if why:
                gaps.append({"mark": m, "level": a, "why": why})
            elif after is None and b != "ROOF":
                row[b] = None
                gaps.append({"mark": m, "level": b, "why": f"{said} is the last one, and whether it takes in the story over the {the_floor(b)} is not said"})
        for g in gaps:
            if g["level"] == lv:
                g["level"] = a
        levels[levels.index(lv)] = a
        if after is None and b != "ROOF":
            levels.append(b)
        out[a] = end
    seen = list(dict.fromkeys(levels))
    levels[:] = seen if not out else sorted(seen, key=_level_rank)
    return out


def _over_words(runs: Sequence[tuple], at: Sequence[float]) -> List[tuple]:
    """The strokes of one column of the table, two in line joined where only the size written on them parts them."""
    out: List[tuple] = []
    for x, a, z, head in sorted(runs):
        if out and abs(out[-1][0] - x) <= 1.0 and 0.0 <= a - out[-1][2] <= 60.0 and any(out[-1][2] <= y <= a for y in at):
            out[-1] = (x, out[-1][1], z, out[-1][3] or head)
        else:
            out.append((x, a, z, head))
    return out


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


def _may_hold_a_schedule(page) -> bool:
    """Something on the sheet could be a table of columns: a size, a name of a level, ruled lines both ways, a picture, or so few words that the
    rest may be drawn. A page of written notes is none of them."""
    ph = phrases(page)
    if len(ph) < 8 or any(parse_size(p["text"]) for p in ph) or any(floor_label(p["text"]) for p in ph):
        return True
    if any(re.search(r"\d\s*\"?\s*[X\u00d7]\s*\d", p["text"].upper()) for p in ph) or SHOWN.pasted(page):
        return True
    h, v = _axis_rules(page)
    long_ = [sorted({round(p) for p, a, b in q if b - a >= 100.0 and 0.03 * size < p < 0.85 * size}) for q, size in ((h, page.height), (v, page.width))]
    return min(len(long_[0]), len(long_[1])) >= 3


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


#: what a floor's plan is made for: a title with one of these between the floor and the word plan names the same floor
_TRADE = re.compile(r"\b(COLUMNS?|COLS?\.?|CONCRETE|CONC\.?|REINFORCEMENT|REINF\.?|REBAR|LAYOUT|LOCATION|SETTING)(?![A-Z])\s*")


def plain_title(title: Any) -> str:
    """A title with its short words written out, and without the trade's words where only they keep it from being read."""
    t = str(_whole_words(title))
    if K.floors_of(t) or not re.search(r"\b(PLANS?|LAYOUT)\b", t.upper()) or not _TRADE.search(t.upper()):
        return t
    u = _TRADE.sub("", t.upper()).strip()
    return u if re.search(r"\bPLANS?\b", u) else f"{u} PLAN"


def levels_of(title: Any) -> Tuple[str, ...]:
    """The levels a sheet's title names. The one title parser's, with each separately named part over the roof its own level: the
    elevator's bulkhead and the stair's bulkhead are two plans of two places, not two plans of one floor."""
    title = plain_title(title)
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
    level = level.split(">")[0]
    fixed = {"FOUNDATION": -3, "SUB_CELLAR": -2, "CELLAR": -1, "BASEMENT": -1, "ROOF": 100, "BULKHEAD": 101,
             "BULKHEAD_ROOF": 102, "STAIR_BULKHEAD": 103, "ELEVATOR_BULKHEAD": 104}
    if level in fixed:
        return fixed[level]
    m = re.search(r"\d+", level)
    return float(m.group()) if m else 0.5


def merge_schedules(found: Sequence[Tuple[str, dict]], known: Sequence[str] = ()) -> Optional[dict]:
    """One schedule from every page that prints a part of it; two different sizes for one mark and story are a gap. `known`: the levels of the
    building; a row that runs over several stories gives its size to each of them."""
    if not found:
        return None
    levels, marks, cells, gaps = [], [], defaultdict(dict), []
    known = list(dict.fromkeys([lv for _sh, s in found for lv in s["levels"]] + list(known)))
    whole = []
    for sheet, s in found:
        s = dict(s, levels=list(s["levels"]), gaps=list(s["gaps"]), cells={m: dict(row) for m, row in s["cells"].items()})
        for (lv, m), end in (s.get("spans") or {}).items():
            row = s["cells"].get(m, {})
            for q in [q for q in known if _level_rank(lv) < _level_rank(q) < end] if lv in row else ():
                if q not in s["levels"]:
                    s["levels"].append(q)
                if q not in row:
                    row[q] = row[lv]
                    s["gaps"] += [dict(g, level=q) for g in s["gaps"] if g["mark"] == m and g["level"] == lv and row[lv] is None]
        whole.append((sheet, s))
    for sheet, s in whole:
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


_ARR: Dict[int, tuple] = {}


def _nearby(segs, p, q, reach, stub, close):
    got = _ARR.get(id(segs))
    if got is None or got[0] is not segs or len(got[1]) != len(segs):
        if len(_ARR) > 400:
            _ARR.clear()
        got = _ARR[id(segs)] = (segs, np.array(segs, dtype=float).reshape(-1, 3))
    g = got[1]
    return [segs[i] for i in np.nonzero((np.abs(g[:, 0] - p) <= reach) & (g[:, 2] - g[:, 1] >= stub) & (g[:, 2] >= q - close) & (g[:, 1] <= q + close))[0].tolist()]


def _segment_box(segs_h, segs_v, x, y, ppi, word=None, found: Sequence[tuple] = ()) -> Optional[dict]:
    """A rectangle of column size drawn as separate strokes round (x, y): solid, or dashed when its sides are broken. A side of an outline
    already `found` is not a side of this one too, and this one holds none of them: their size would be said for something not drawn."""
    reach = (SIDE_MAX_IN * ppi) if ppi else SIDE_MAX_PT
    # a speckle or a dot is no piece of a side; and a side passes near the mark it surrounds (else the dots and short
    # strokes of a busy sheet crowd the real sides out of the nearest few looked at)
    stub = STUB_PT
    close = reach / 3.0
    near_h, near_v = _nearby(segs_h, y, x, reach, stub, close), _nearby(segs_v, x, y, reach, stub, close)
    tops = sorted({round(s[0], 1) for s in near_h if s[0] < y}, reverse=True)[:6]
    bots = sorted({round(s[0], 1) for s in near_h if s[0] > y})[:6]
    lefts = sorted({round(s[0], 1) for s in near_v if s[0] < x}, reverse=True)[:6]
    rights = sorted({round(s[0], 1) for s in near_v if s[0] > x})[:6]

    def past(segs, pos, a, b):
        """The line of this side runs on past a corner."""
        return any(abs(s[0] - pos) < 0.4 and (s[1] < a - 4.0 and s[2] > a or s[2] > b + 4.0 and s[1] < b) for s in segs)

    kept: Dict[tuple, tuple] = {}

    def cover(segs, pos, a, b):
        key = (segs is near_h, pos, a, b)
        if key not in kept:
            kept[key] = cover_(segs, pos, a, b)
        return kept[key]

    def cover_(segs, pos, a, b):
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

    near_found = [q for q in found if q[2] >= x - 2 * reach and q[0] <= x + 2 * reach and q[3] >= y - 2 * reach and q[1] <= y + 2 * reach]

    def borrowed(b) -> bool:
        for q in near_found:
            if all(abs(q[i] - b[i]) <= 1.5 for i in range(4)):
                continue
            if b[0] - 1 <= q[0] and b[1] - 1 <= q[1] and q[2] <= b[2] + 1 and q[3] <= b[3] + 1:
                return True
            for i in (0, 1):
                j = 1 - i
                if min(abs(b[i] - q[i + 2]), abs(b[i + 2] - q[i])) <= 0.6 and min(b[j + 2], q[j + 2]) - max(b[j], q[j]) >= 0.5 * (q[j + 2] - q[j]):
                    return True
        return False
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
                    if near_found and borrowed((le, t, ri, bo)):
                        continue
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


def _fills_its_box(s) -> bool:
    """The outline is as good as the box round it: no turned one, none with an arm or a notch."""
    p = s["polygon"]
    if s["shape"] == "round" or len(p) < 3 or s["shape"] == "rect" and len(p) != 4:
        return True
    return abs(sum(p[i - 1][0] * p[i][1] - p[i][0] * p[i - 1][1] for i in range(len(p)))) / 2.0 >= 0.95 * _box_area(s["box"])


def _box_area(b) -> float:
    return max(b[2] - b[0], 0.0) * max(b[3] - b[1], 0.0)


def _stands_in(a, b) -> bool:
    """The outline a lies whole inside the outline b, within a point, and not only inside the box round b."""
    if not INK._in_box(a["box"], b["box"], 1.0):
        return False
    if _fills_its_box(b):
        return True
    x0, y0, x1, y1 = a["box"]
    pts = np.array(a["polygon"] if not _fills_its_box(a) else [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], dtype=float)
    mid = np.array(_centre(a["box"]))
    away = np.maximum(np.hypot(*(pts - mid).T), 1e-6)[:, None]
    return bool(SC.inside(b["polygon"], pts - (pts - mid) * np.minimum(1.5 / away, 1.0)).all())


def _lie_over(a, b) -> bool:
    """The outlines a and b have a part in common, two points and more each way, and not only the boxes round them."""
    p, q = a["box"], b["box"]
    x0, y0, x1, y1 = max(p[0], q[0]), max(p[1], q[1]), min(p[2], q[2]), min(p[3], q[3])
    if x1 - x0 < 2.0 or y1 - y0 < 2.0:
        return False
    if _fills_its_box(a) and _fills_its_box(b):
        return True
    xs, ys = np.meshgrid(np.arange(x0 + 0.5, x1, 1.0), np.arange(y0 + 0.5, y1, 1.0))
    pts = np.stack([xs.ravel(), ys.ravel()], axis=1)
    both = np.ones(len(pts), dtype=bool)
    for s in (a, b):
        if not _fills_its_box(s):
            both &= SC.inside(s["polygon"], pts)
    return int(both.sum()) >= 4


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
        if n < 1.8 * r or abs((x2 - x1) * (y1 - cy) - (y2 - y1) * (x1 - cx)) / n > 1.5:
            continue
        along = sorted((((x - cx) * (x2 - x1) + (y - cy) * (y2 - y1)) / n for x, y in ((x1, y1), (x2, y2))))
        if along[0] <= -0.85 * r and along[1] >= 0.85 * r and (not ends or max(-along[0], along[1]) <= r + 2.0):
            return True
    return False


def _shape_unknown(schedule: dict, mark: str) -> bool:
    """A cell of this mark could not be read, so whether the column is round is not known."""
    row = schedule["cells"].get(mark, {})
    return not row or any(z is None for z in row.values()) or any(g["mark"] == mark for g in schedule["gaps"])


def sheet_ref(text: str) -> Optional[str]:
    """"A-300.00" -> "A-300": the letter-hyphen-number form of a sheet number, or None when the word is not of it."""
    m = re.fullmatch(r"([A-Z]{1,3}-\d{1,4}[A-Z]?)(\.\d{1,3})?", one_trade(str(text or "").strip().strip(":,()")).upper())
    return m.group(1) if m else None


def plan_word_marks(page, marks: Sequence[str], refs: frozenset = frozenset(), labels: Sequence[Tuple[float, float]] = ()
                    ) -> Tuple[List[dict], List[dict], Dict[str, str]]:
    """(words that are schedule marks, other mark-looking words, what a bare number stands for). `labels`: where the labels of the grid
    lines stand; they are no marks.

    How a plan writes its marks is settled once for the whole of it: one that writes bare numbers against a schedule of C1..Cn is read as
    C-numbers, and says so; on one that writes C1..Cn themselves a bare number is a note, a grid label or a count."""
    have = set(marks)
    alias: Dict[str, str] = {}
    if not any(m[0].isdigit() for m in have):
        for pre in ("C", "COL"):
            for m in have:
                if re.fullmatch(pre + r"\d+[A-Z]?", m):
                    alias[m[len(pre):]] = m
    if alias:
        full, bare = set(), set()
        for t, x0, top, x1, bot, _d in page.directed_word_boxes:
            u = t.upper().strip(":,()")
            if _MARK.match(u) and norm_mark(u) in have:
                full.add((norm_mark(u), round(x0), round(top)))
            elif u in alias and not any(math.dist(((x0 + x1) / 2, (top + bot) / 2), p) <= 2.0 for p in labels):
                bare.add((u, round(x0), round(top)))
        if len(full) >= 3 or len(full) > len(bare):
            alias = {}
    ours, other = [], []
    seen = set()
    counts = [(x0, top, x1, bot, d) for t, x0, top, x1, bot, d in page.directed_word_boxes if t[:1] in "#@"]

    def counted(x0, top, x1, bot, d) -> bool:
        """The word is the number of a bar size printed right after it: "3 #6", "4 @ 12"."""
        for a0, b0, a1, b1, e in counts:
            if e != d:
                continue
            if d in ("ltr", "rtl"):
                h, gap, off = bot - top, (a0 - x1 if d == "ltr" else x0 - a1), abs(b0 + b1 - top - bot) / 2
            else:
                h, gap, off = x1 - x0, (b0 - bot if d == "ttb" else top - b1), abs(a0 + a1 - x0 - x1) / 2
            if -0.3 * h <= gap <= 0.9 * h and off <= 0.35 * h:
                return True
        return False
    # a bar count ("3 #5T"), a number in a sentence ("SLAB 8 IN.") and a list number ("3.") are not marks
    bars = [p["box"] for p in phrases(page)
            if "#" in p["text"] or "@" in p["text"] or (len(p["text"].split()) >= 3 and not marks_in(p["text"]))]
    for t, x0, top, x1, bot, way in page.directed_word_boxes:
        cx, cy = (x0 + x1) / 2, (top + bot) / 2
        if t.strip().endswith(".") or any(math.dist((cx, cy), p) <= 0.5 for p in labels):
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
             "in_text": in_text, "count": u.isdigit() and counted(x0, top, x1, bot, way)}
        (ours if m else other).append(w)
    return ours, other, {v: k for k, v in alias.items()}


_PART_OF = "part of an outline already accounted for"
_TAG_OF = "the tag of a column that is counted beside it"
SHAPE_TOL = 1.15             # how far one width-to-depth ratio may stand from another and be the same shape
SCALE_TOL = 0.06             # how far a drawn size may stand from the scheduled one and still show the sheet's scale


def _implied_scales(shapes: Sequence[dict], words: Sequence[dict], schedule: dict) -> List[Tuple[float, dict]]:
    """Points per inch as each marked outline shows it: its drawn size against the scheduled size of its mark, where the two
    are of one shape. Only an outline that can be the mark's column is a witness: whole, with this one mark in it and nothing else filled
    or outlined like a column; and where something filled stands right beside the mark, that is what is measured."""
    out = []
    of: Dict[int, Tuple[dict, tuple]] = {}
    solid = [s for s in shapes if INK.inked(s) and s["shape"] != "odd"]
    spots = [_centre(w["box"]) for w in words]
    for w in words:
        if w["in_text"] or len(w["marks"]) > 1:
            continue
        x, y = _centre(w["box"])
        inner = [s for s in shapes if s["shape"] != "odd" and not s["dashed"] and _in_shape(s, x, y) and sum(_in_shape(s, *p) for p in spots) == 1
                 and not any(q is not s and not q["dashed"] and q["shape"] != "odd" and not _in_shape(q, x, y) and _in_shape(s, *_centre(q["box"]))
                             and q["sides"][0] >= PLAN_MIN_PT for q in shapes)]
        inner = [s for s in inner if INK.inked(s)] or [s for s in solid if not _in_shape(s, x, y) and _box_gap(w["box"], s["box"]) <= BESIDE_H * w["h"]] or inner
        if not inner:
            continue
        s = min(inner, key=lambda s: s["sides"][0] * s["sides"][1])
        if not INK.inked(s) and s["shape"] == "rect":
            of[id(s)] = (s, tuple(sorted({z for z in schedule["cells"].get(w["mark"], {}).values() if z}, key=str)))
        for z in {z for z in schedule["cells"].get(w["mark"], {}).values() if z}:
            got = None
            if z[0] == "round" and s["shape"] == "round":
                got = s["sides"][0] / z[1]
            elif z[0] == "rect" and s["shape"] == "rect" and \
                    1 / SHAPE_TOL <= (s["sides"][1] / s["sides"][0]) / (z[2] / z[1]) <= SHAPE_TOL:
                got = math.sqrt(s["sides"][0] * s["sides"][1] / (z[1] * z[2]))
            if got is not None:
                if PLAN_PPI[0] <= got <= PLAN_PPI[1] * 2.1:            # a drawing at a detail's scale is said as that; nothing is drawn larger
                    out.append((got, s))
                break
    # plain boxes all of one size on the paper round marks of different scheduled sizes are tags, and tell of no scale
    boxes = [s for s, _z in of.values()]
    if len(boxes) >= 4 and len({z for _s, z in of.values()}) >= 2:
        a, b = (median([s["sides"][i] for s in boxes]) for i in (0, 1))
        if all(abs(s["sides"][0] - a) <= 0.03 * a and abs(s["sides"][1] - b) <= 0.03 * b for s in boxes):
            out = [(g, s) for g, s in out if id(s) not in of]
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
              title: Any = None, forms: Sequence[dict] = (), wall_marks: frozenset = frozenset(),
              other_marks: frozenset = frozenset(), number: Any = None) -> Dict[str, Any]:
    """Columns of one plan sheet by mark. {"columns", "named", "ledger", "ppi", "alias", ...}; floor-independent. `tables` are the
    boxes of a column schedule printed on this same sheet (`proven`: their extent is known; `heads`: its own line of marks): what
    stands in them is the schedule, not the plan. `levels` are the floors the sheet's title names. `forms`: readings of sheets that
    hold no plan; what stands at the same place on one of them belongs to the printed form of the sheets, not to this plan. `wall_marks`:
    the marks of the set's wall schedule; `other_marks`: those of its beam, footing, lintel and door schedules.

    THE LEDGER: every closed outline of a column's size, every filled or speckled patch of one, and every mark-like word has one
    entry in "ledger": "counted", "named" (in "named", with its facts) or "part" (of an outline that has its own entry).

    "no_count": why the sheet gives no floor a number (two drawings that cannot be told apart). "views": the drawing each floor of a
    sheet with several plans is. "one": why it is not shown that one drawing holds the floor (empty: it is)."""
    page = SHOWN.only(page)                                            # what a person sees of it, and nothing else
    words_here = phrases(page)
    ink = INK.Ink(page)
    raw = INK.raw_shapes(ink)
    dashed = _dashed_rects(page) if dashed is None else dashed
    _mark_dashed(raw, dashed)
    word_spots = [(str(b[0]), _centre(b[1:5])) for b in page.directed_word_boxes]
    for s in raw:
        s["veiled"] = not s["dashed"] and any(_same_box(s["box"], v, 1.0) for v in page.veiled)
    diag = [(it[1], it[2]) for d in page.drawings if SC._lum(d.get("colour")) < SC.UNDERLAY_MIN and d.get("width") is not None for it in d["items"] if it[0] == "l"]
    lines = np.array([(*a, *b) for a, b in diag], dtype=float).reshape(-1, 4)
    rounds = [(*_centre(s["box"]), s["sides"][0] / 2.0) for s in raw if s["shape"] == "round" and 4.0 <= s["sides"][0] / 2.0 <= 24.0]
    strip = _title_strip(page, lines, number, title, rounds, dashed)
    note_list = {m.group(1) for b in page.directed_word_boxes for m in (re.fullmatch(r"(\d{1,2})[.)]", str(b[0])),) if m} \
        | {m.group(1) for w in words_here for m in (re.match(r"(\d{1,2})[.)]? +[A-Z]{2,}.* [A-Z]", w["text"].upper()),) if m}
    letter_h = median([b[4] - b[2] if b[5] in ("ltr", "rtl") else b[3] - b[1] for b in page.directed_word_boxes if len(str(b[0])) > 1] or [7.0])
    norths = [b[1:5] for b in page.directed_word_boxes if str(b[0]).upper().strip(".") == "N"]
    bar_lines, layers = bar_strokes(page, words_here), _Layers(page)
    labels = _grid_words([s for s in raw if s["shape"] == "round" and not INK.inked(s)], word_spots, diag, schedule)
    ours, other, alias = plan_word_marks(page, schedule["marks"], refs, labels)
    for w in ours + other:
        w.setdefault("marks", [w["mark"]])
        w.setdefault("count", False)
    found = INK.scales(page, words_here)
    sizes = [z for row in schedule["cells"].values() for z in row.values() if z]
    implied = _implied_scales([s for s in raw if s["sides"][0] >= PLAN_MIN_PT], ours, schedule)
    segs_h, segs_v = [], []
    pens: Dict[float, Tuple[list, list]] = defaultdict(lambda: ([], []))   # the same strokes, by the width of their line
    for d in page.drawings:
        if SC._lum(d.get("colour")) >= SC.UNDERLAY_MIN or d.get("width") is None:
            continue
        for it in d["items"]:
            if it[0] != "l":
                continue
            (x1, y1), (x2, y2) = it[1], it[2]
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
    for s in raw:
        # speckle that carries on all round a plain outline is the slab's, unless the outline is of a column's size
        if s.get("shaded") and not (ppi and scheduled_size(s)):
            s["texture"] = 0
    drawn = [s for s in raw if INK.fits(s, ppi, scheduled_size)]
    patches, walls = INK.patches(ink, drawn, ppi, max(z[-1] for z in sizes) * ppi if ppi and sizes else 0.0)
    # concrete drawn by strokes alone: a run of them of a column's size, with its four sides or without
    least, most = (INK.SIDE_MIN_IN * ppi, INK.LONG_MAX_IN * ppi) if ppi else (INK.PLAIN_MIN_PT, INK.INKED_MAX_PT)
    for h in ink.hatchings(least, most, [s["box"] for s in raw] + [s["box"] for s in patches]):
        got = dict(INK._patch(h["box"], h.get("shape", "rect")), hatched=True, texture=0)
        if h.get("polygon"):
            got.update(polygon=h["polygon"], sides=h["sides"])
        if h["edge"]:
            del got["patch"]
        else:
            got["patch"] = "hatch"
        patches.append(got)
    # and what the picture shows that no path explains
    for b in SHOWN.unread(page, least, most):
        if not any(INK._in_box(b, s["box"], 2.0) and INK.inked(s) for s in drawn + patches):
            patches.append(dict(INK._patch(b, "rect", filled=True), unread=True))

    drawn_boxes = [s["box"] for s in raw if s["shape"] != "odd" and not s["dashed"] and (INK.inked(s) or scheduled_size(s))]

    def one_pen(x, y, word=None) -> Optional[dict]:
        """The outline of a scheduled size round a place that strokes of one and the same width draw."""
        best = None
        for hs, vs in pens.values():
            q = _segment_box(hs, vs, x, y, ppi, word, drawn_boxes) if hs and vs else None
            if q and not q["gap"] and scheduled_size(q) and (best is None or area(q["box"]) < area(best["box"])):
                best = q
        return best

    def loose_box(x, y, word=None):
        """The outline drawn as separate strokes round a place, with the ink inside it."""
        got = _segment_box(segs_h, segs_v, x, y, ppi, word, drawn_boxes)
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
    size = (round(page.width), round(page.height))
    forms = [f for f in forms if f["page"] == size]

    boxed = [(p["text"].upper(), p["box"]) for p in words_here]
    legends = [p["box"] for p in words_here if _SAMPLES.match(p["text"].upper().strip())]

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

    def lettered(w):
        return not w["printed"].strip(".:,()").isdigit()

    def evidence(sh):
        return INK.inked(sh) or sh["hint"]

    dots: Dict[int, List[str]] = {}

    def on_line(sh) -> List[str]:
        if id(sh) not in dots:
            dots[id(sh)] = _on_a_line(sh, lines, words_here, shapes, schedule["marks"], ppi)
        return dots[id(sh)]

    def shape_facts(sh) -> List[str]:
        """The facts that speak against an outline with no mark. The odd size of something filled is one only where its place speaks
        against it too."""
        facts = ["elsewhere"] if of_form(sh) else []
        facts += ["in_table"] if proven and in_table(sh["box"]) else []
        texts = [(t.upper().strip(":,()"), c) for t, c in word_spots if _in_shape(sh, *c)]
        said = [_word_fact(t, c, sh, refs, schedule["marks"], sh["shape"] == "round" and _cut_across(sh, diag)) for t, c in texts]
        if INK.inked(sh):                                              # filled like concrete and called open: the two do not agree
            said = ["other_text" if f == "opening_words" else f for f in said]
        facts += list(dict.fromkeys(f for f in said if f in CERT.IS_ELSE))[:1] or [f for f in ("bar_words", "other_text") if f in said][:1]
        if any(_in_shape(sh, *p) for p in labels) and sh["shape"] == "round":
            facts.append("grid_label")
        elif sh["shape"] == "round" and not INK.inked(sh) and len(texts) == 1 and re.fullmatch(r"\d{1,2}", texts[0][0]):
            facts.append("note_number")
            # the same circle elsewhere on the sheet with other numbers, and a list of notes that begin with them
            lone = {t for t, c in word_spots if re.fullmatch(r"\d{1,2}", t) and any(math.dist(c, (x, y)) <= 0.6 * r and abs(2 * r - sh["sides"][0]) <= 0.1 * sh["sides"][0]
                                                                                     for x, y, r in rounds)}
            if len(lone) >= 3 and len(lone & note_list) >= 3 and texts[0][0] in note_list:
                facts.append("circles_alike")
            if _title_sign(sh, plan_heads, [b for _v, b in found]):
                facts.append("title_sign")
        if sh.get("triangle") and _at_line_end(sh, lines):
            facts += ["arrow"] + (["sign_size"] if INK.is_arrow(sh["sides"]) else [])
        (x0, y0, x1, y1) = sh["box"]
        if INK.inked(sh) and _in_legend(sh["box"], legends, words_here):
            facts.append("legend")
        if strip and strip[0] - 1 <= x0 and strip[1] - 1 <= y0 and x1 <= strip[2] + 1 and y1 <= strip[3] + 1:
            facts.append("title_block")
        if sh["shape"] == "round" and not INK.inked(sh) and any(_box_gap(sh["box"], q) <= 0.5 * sh["sides"][0] and q[3] - q[1] >= 0.2 * sh["sides"][0] for q in norths) \
                and not scheduled_size(sh):
            facts += ["north"] + (["needle"] if _needle(sh, lines, ink.triangles) else [])
        if INK.inked(sh) and sh["shape"] == "odd":
            facts += _north_part(sh, raw, norths, lines, scheduled_size)
        if INK.inked(sh) and any(len(str(b[0]).strip()) == 1 and str(b[0]).strip().isalpha() and INK._in_box(sh["box"], b[1:5], 1.0)
                                 and 0.5 * (b[4] - b[2]) <= y1 - y0 for b in page.directed_word_boxes):
            facts.append("letter")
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
            if sh["shape"] == "round" and len(texts) == 2 and _halved(sh, texts, lines):
                facts.append("halved")
            if ink.crossed(sh["polygon"], sh["box"]):
                larger = ppi and sizes and sh["sides"][0] > (max(z[1] for z in sizes) + SIZE_TOL_IN) * ppi \
                    and sh["sides"][0] * sh["sides"][1] > 1.2 * ppi * ppi * max(z[1] * z[-1] for z in sizes)
                facts.append("opening" if larger else "crossed")
                if larger and "opening_words" not in facts and _opening_named(sh["box"], boxed, lines):
                    facts.append("opening_named")
            if sh.get("row", 1) >= 3 or sh.get("cell") and _in_a_run(sh["box"], lines):
                facts.append("treads")
            facts += _by_treads(sh["box"], lines)
            if "landing" in facts and texts and all(re.fullmatch(r"UP|DN\.?|DOWN|\d{1,2}R?|RISERS", t) for t, _c in texts) and any(t[0] in "UD" for t, _c in texts):
                facts.append("stair_way")                              # by itself such a word is a column's too
            if any(st[0] == "counted" and _goes_under(sh["box"], shapes[j]["box"], lines) for j, st in shape_state.items()):
                facts.append("goes_under")
            if sh.get("hatch"):
                facts.append("hatch_space")
            if _signs_in(sh, raw, ink.triangles):
                facts.append("signs_in")
            whole = [shapes[j] for j, st in shape_state.items() if st[0] == "counted"]
            over = [q["box"] for q in whole]
            if any(_lie_over(sh, q) and not _stands_in(q, sh) for q in whole):
                facts.append("overlaps")
            elif any(_one_side_on(sh["box"], q) for q in over):
                facts.append("against")
            if sh["dashed"] and any(sh["box"][i] - 1 <= q[i] and q[i + 2] <= sh["box"][i + 2] + 1 for q in over for i in (0,)) and any(
                    INK._in_box(q, sh["box"], 1.0) and area(q) < 0.8 * area(sh["box"]) for q in over):
                facts.append("panel")
            if sh["shape"] == "round" and _solid_form(sh, ppi, sizes) == ["small"]:
                facts += [f for f in _dots(sh, shapes, on_line, letter_h) if f in ("bar", "dots_alike")] if "bar" in on_line(sh) else []
        stands = [q for q in (shapes[j] for j, st in shape_state.items() if st[0] == "counted") if _box_gap(q["box"], sh["box"]) <= 0]
        if any(_stands_in(q, sh) and not _same_box(q["box"], sh["box"]) for q in stands):
            facts.append("holds")
        elif any(_stands_in(sh, q) for q in stands):
            facts.append("within")
        if INK.inked(sh) and ppi and not scheduled_size(sh) and set(facts) & {"holds", "within"} and "size" not in facts:
            facts.append("size")
        if sh.get("cell") and _leader_side(sh["box"], ink.triangles, lines):
            facts.append("leader_side")
        if sh.get("cell") and _bar_side(sh["box"], bar_lines):
            facts.append("bar_side")
        if ppi and INK.inked(sh) and _wall_run(sh, shapes, walls) > INK.LONG_MAX_IN * ppi:
            facts.append("wall_run")                                   # a piece of a wall, or a column as thick as its wall: it settles nothing alone
            if sh.get("cell") and _no_end(sh["box"], list(walls) + [q["box"] for q in shapes if q is not sh and q["shape"] == "rect" and INK.inked(q)
                                                                    and INK.fill_class(q) == INK.fill_class(sh)], lines):
                facts.append("no_end")
        over = [shapes[j]["box"] for j, st in shape_state.items() if st[0] == "counted"]
        if sh.get("cell") and not sh.get("cut") and (sh.get("runs_on") or all(any(_on_edge(p, q, c) for c in over) for p, q in sh["ends"])):
            facts.append("runs_on")
        if INK.inked(sh) and ppi and not scheduled_size(sh) and "size" not in facts and set(facts) & {"runs_on", "wall_run"}:
            facts.append("size")
        if any(s is not sh and INK._in_box(sh["box"], s["box"], 1.0) for s in signs):
            facts.append("in_sign")
            if any(s is not sh and _half_of(sh["box"], s["box"]) for s in signs):
                facts.append("half")
        if layers.names_else(sh, over, [q["box"] for q in raw if q is not sh] + list(walls)):
            facts.append("layer")
        if sh.get("cell") and _between(sh["box"], over):
            facts.append("between")
        fills = {c["fill"] for c in columns}
        if len(columns) >= 3 and all(c["evident"] for c in columns) and len(fills) == 1 and INK.fill_class(sh) not in fills:
            facts.append("other_fill")
        if ppi and sh.get("hatched") and _a_flight(sh["box"], lines, ppi) and "treads" not in facts:
            facts.append("treads")
        if "patch" in sh and INK.inked(sh) and _step_sign(sh["box"], page, lines):
            facts.append("step")
        return facts

    def name(kind, why, at, mark=None, k=None, words=(), facts=(), **extra):
        entry = {"kind": kind, "mark": mark, "at": [round(at[0], 1), round(at[1], 1)], "why": why, "facts": list(facts)}
        named.append(dict(entry, **extra))
        if k is not None:
            sh = shapes[k]
            shape_state[k] = ("named", why)
            solid = INK.inked(sh)
            said = speaks(sh) if mark is None and facts else None
            if said and "legend" in facts:                                 # the words of a legend are of its sample, where it stands outside the plan
                named[-1]["sample_said"] = said
            elif said:                                                       # words that call it a column outweigh what it looks like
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
    numbered = [c for t, c in word_spots if sheet_ref(t) in refs]
    signs: List[dict] = []
    for s in shapes:
        if s["shape"] == "round" and not s["filled"] and not s["dark"] and _cut_across(s, diag) and any(_in_shape(s, *c) for c in numbered):
            signs.append(s)
        if s["shape"] == "round" and not s["filled"] and not s["dark"] and _cut_across(s, diag) \
                and any(sheet_ref(t) and _in_shape(s, *c) and c[1] > _centre(s["box"])[1] for t, c in word_spots):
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
        # a broken outline round the mark and a whole one right by it is a panel round a column: the mark is the column's
        panels = [k for k in inner if shapes[k]["dashed"] and any(
            not q["dashed"] and not _in_shape(q, x, y) and (evidence(q) or scheduled_size(q)) and INK._in_box(q["box"], shapes[k]["box"], 1.0)
            and _box_gap(w["box"], q["box"]) <= 2.0 * BESIDE_H * w["h"] for q in shapes[:drawn_closed])]
        if panels and len(panels) == len(inner):
            if not w["in_text"] or own:
                free.append(w)
            continue
        inner = [k for k in inner if k not in panels]
        if w["count"] and not any(evidence(shapes[k]) and scheduled_size(shapes[k]) for k in inner):
            word_state[id(w)] = ("named", "the number of a bar size")
            continue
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
    # boxed tags that a pattern over the whole sheet ties one to one to its columns
    tag_pairs = _tag_boxes(shapes, held, ours, lines, ppi, schedule, scheduled_size)
    # boxes that all have the size the schedule gives the marks in them may be columns drawn empty beside filled ones
    own_size = all(any(z and _size_agrees(z, *(v / ppi for v in shapes[t]["sides"]), "rect") for z in schedule["cells"].get(held[t][0]["mark"], {}).values())
                   for t, _k in tag_pairs)
    for t, k in tag_pairs:
        w = held.pop(t)[0]
        name("plain_outline", f"the box round {w['printed']} is the tag of the column beside it", _centre(shapes[t]["box"]), None, t, (),
             ["tag_of"] + ([] if own_size else ["tags_alike"]))
        # the same mark printed at the column as well: one column, said twice
        own = [q for q in free if q["marks"] == w["marks"] and _box_gap(q["box"], shapes[k]["box"]) <= BESIDE_H * q["h"]]
        if k in held:
            word_state[id(w)] = ("part", _TAG_OF)
        else:
            held[k] = [w] + own
            free = [q for q in free if not any(q is o for o in own)]
    # an empty outline round a filled column of the size of the mark in it, and round nothing else filled, is its capital or its drop panel: the
    # mark is the column's
    round_: Dict[int, Optional[int]] = {}

    def column_in(k: int) -> Optional[int]:
        if k not in round_:
            q = shapes[k]
            within = [j for j, s in enumerate(shapes) if j != k and evidence(s) and _stands_in(s, q) and area(s["box"]) <= 0.95 * area(q["box"])]
            # what ink there is in it is the column's
            round_[k] = within[0] if len(within) == 1 and (not evidence(q) or ink.share(q["box"]) * area(q["box"]) <= 1.15 * area(shapes[within[0]]["box"])) else None
        return round_[k]
    for k in [k for k, ws in held.items() if ppi and len(ws) == 1 and ws[0] in ours]:
        j = column_in(k)
        if j is not None and j not in held and _near_size(schedule, held[k][0], shapes[j], ppi, 0.15):
            held[j] = held.pop(k)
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
                if g <= BESIDE_H * w["h"] and (not ppi or w not in ours or (lambda j: j is None or j in held or not _near_size(schedule, w, shapes[j], ppi, 0.15))(column_in(k))):
                    pairs.append((g, len(pairs), w, k))
    # beside two of them a mark is not that of the one the schedule's size for it is nowhere near
    if ppi:
        far = {(id(w), k) for _g, _i, w, k in pairs if w in ours and not _near_size(schedule, w, shapes[k], ppi)}
        fit = {id(w) for _g, _i, w, k in pairs if w in ours and (id(w), k) not in far}
        pairs = [q for q in pairs if (id(q[2]), q[3]) not in far or id(q[2]) not in fit]
    used_w, beside = set(), {}
    for g, _i, w, k in sorted(pairs, key=lambda t: t[:2]):
        if id(w) not in used_w and k not in beside:
            beside[k] = w
            used_w.add(id(w))
    for wid, k in frames.items():
        if wid in used_w:
            del held[k]
            part(k, why=_TAG_OF)
    families = {_family(m) for m in schedule["marks"]} | ({""} if alias else set())

    columns = []
    for k, s in enumerate(shapes):
        if k in held:
            ws, by = held[k], "inside" if k not in {c for _t, c in tag_pairs} else "beside"
        elif k in beside:
            ws, by = [beside[k]], "beside"
        else:
            continue
        known = [w for w in ws if w in ours]
        cx, cy = _centre(s["box"])
        if not known:
            w = ws[0]
            facts = shape_facts(s)
            sure = [f for f in facts if f in CERT.IS_ELSE]
            if w["mark"] in wall_marks | other_marks and w["mark"] not in schedule["marks"]:
                name("wall_outline", f"marked {w['printed']}, a mark of another schedule of this set", (cx, cy), None, k, ws, facts + ["wall_mark"])
            elif is_wall_mark(w["mark"]) and _family(w["mark"]) not in families and INK.is_long(s, ppi) and evidence(s) and "long" in facts:
                name("wall_outline", f"marked {w['printed']}, as walls are marked, and {_drawn_size(s, ppi)}", (cx, cy), None, k, ws, facts + ["wall_tag"])
            elif "sheet_ref" in facts:
                name("bubble" if s["shape"] == "round" else "plain_outline", f"{w['printed']!r} is the number of a sheet in a section or detail sign",
                     (cx, cy), None, k, ws, facts)
            elif lettered(w) or evidence(s) or _family(w["mark"]) in families or scheduled_size(s) and "note_number" not in facts:
                # letters with a number in an outline of its own are how a column is tagged, whatever else is at it
                tag = lettered(w) and re.search(r"\d", w["mark"]) and not s.get("cell")
                name("mark_not_in_schedule", f"{w['printed']!r} stands in a column-shaped outline and is not in the column "
                                             "schedule", (cx, cy), w["mark"], k, ws,
                     [] if tag else sure if lettered(w) or evidence(s) or _family(w["mark"]) in families else facts)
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
        if s.get("veiled"):
            name("partly_covered", f"marked {w['printed']} and partly covered by something drawn over it: is it a column of this floor?", (cx, cy),
                 w["mark"], k, ws)
            continue
        if s.get("gap"):
            name("gap_outline", f"marked {w['printed']}, and a side of its outline is partly missing: is it that column?", (cx, cy), w["mark"], k, ws)
            continue
        if s.get("pale") and not s["filled"] and not s["dark"]:
            name("pale_marked", f"marked {w['printed']} and drawn in light grey: it may be an existing column", (cx, cy), w["mark"], k, ws)
            continue
        tags = [o for o in other if (is_wall_mark(o["mark"]) or lettered(o)) and _family(o["mark"]) not in families
                and _in_shape(s, *_centre(o["box"]))]
        if tags:
            name("shear_wall", f"the outline is marked {w['printed']} and {tags[0]['printed']} too: a column or a wall, not counted",
                 (cx, cy), w["mark"], k, ws)
            continue
        if s["shape"] == "round" and not evidence(s) and not s["dashed"]:
            leader = ["line_out"] if _leader_out(diag, s) else []
            sign = [f for f in shape_facts(s) if f in ("sheet_ref", "note_number", "elsewhere", "bar_words", "title_sign", "halved")]
            sign += ["cut_across"] if _cut_across(s, diag, ends=True) else []
            sign += ["grid_label"] if _in_grid_row(s, w["printed"], V.grid_labels(rounds, word_spots, lines)) else []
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
        col = {"mark": w["mark"], "printed": w["printed"], "polygon": s["polygon"], "shape": shape, "by": by, "words": ws,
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
    led = _led(free, used_w, word_state, shapes, held, beside, shape_state, lines, schedule, ppi, ours)
    empty = sum(not evidence(shapes[k]) for _w, k in led)
    solid = sum(c["evident"] for c in columns)
    for w, k in led:
        s = shapes[k]
        cx, cy = _centre(s["box"])
        if not evidence(s) and solid and solid * 2 >= empty:           # as for a mark inside one: empty where the others are filled
            name("plain_marked", f"a plain outline marked {w['printed']} on a sheet that fills or speckles its columns: a column over or under "
                                 "this floor, or one drawn another way", (cx, cy), w["mark"], k, [w], like_column=True)
            continue
        columns.append({"mark": w["mark"], "printed": w["printed"], "polygon": s["polygon"], "shape": s["shape"], "by": "leader", "words": [w], "at": [round(cx, 1), round(cy, 1)],
                        "h": w["h"], "solid": bool(s["dark"] or s.get("filled")), "evident": bool(evidence(s)), "k": k, "fill": INK.fill_class(s),
                        "alone": True, "like_others": False, "drawn_in": [round(s["sides"][0] / ppi, 1), round(s["sides"][1] / ppi, 1)]})
        shape_state[k] = ("counted", None)
        word_state[id(w)] = ("counted", None)
    # ── words at a mark that are not known to be harmless: a question, whatever they say ──
    tags = {*schedule["marks"], *wall_marks, *other_marks}
    notes = [dict(p, text=p["text"].upper()) for p in words_here if not _harmless(p["text"], tags)]
    marked = [c.pop("words") for c in columns]
    said_at = _said_at([(ws, shapes[c["k"]]["box"]) for ws, c in zip(marked, columns)], [w for w in ours + other if lettered(w)], notes, lines)
    struck = _struck([shapes[c["k"]]["box"] for c in columns], lines)
    for i in sorted({*said_at, *struck}, reverse=True):
        c = columns.pop(i)
        if i not in said_at:
            name("noted_elsewhere", f"marked {c['printed']} and struck through with a cross: is it a column of this floor?", c["at"], c["mark"], c["k"], marked[i])
            continue
        name("noted_elsewhere", f"marked {c['printed']}, with the words {said_at[i][:40]!r} at it: is it a column of this floor?", c["at"], c["mark"], c["k"],
             marked[i])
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
    # a mark of the schedule's own kind that the schedule does not have, with nothing drawn at it that could be read
    for w in other:
        if id(w) in word_state or not lettered(w) or w["in_text"] or _family(w["mark"]) not in families or any(_in_shape(s, *_centre(w["box"])) for s in shapes):
            continue
        facts = ["no_outline"] + (["elsewhere"] if word_of_form(w) else [])
        if not CERT.excluded(facts):
            name("mark_not_in_schedule", f"{w['printed']!r} is a mark like the column marks, is not in the column schedule and has no column outline at it",
                 _centre(w["box"]), w["mark"], words=[w], facts=facts)
    # the spaces between the sheet's lines that no stroke closes by itself, now that every mark has its outline
    if ppi:
        have = [s["box"] for s in shapes] + [s["box"] for s in raw]
        for c in ink.cells(INK.SIDE_MIN_IN * ppi, INK.SIDE_MAX_IN * ppi, have, [c for _t, c in word_spots]):
            got = {"polygon": [list(p) for p in c["polygon"]], "box": c["box"], "shape": "rect", "sides": c["sides"], "dark": False, "hint": False,
                   "dashed": False, "draws": 1, "pale": None, "tone": None, "runs_on": c["runs_on"], "row": c["row"], "cell": True, "hatch": c["hatch"],
                   "table": c["table"], "cut": c.get("cut", False), "ends": c.get("ends", ((0, 0), (0, 0)))}
            got["texture"] = ink.texture(got["polygon"], got["box"])
            got["shaded"] = got["texture"] >= SC.SPECKLE_MIN and ink.of_area(got["polygon"], got["box"], got["texture"])
            if got["shaded"] and not scheduled_size(got):
                got["texture"] = 0
            got["filled"] = ink.cover(got["polygon"], got["box"]) >= INK.COVER_MIN
            got["hatched"] = not got["filled"] and got["texture"] < SC.SPECKLE_MIN and ink.hatched(got["polygon"], got["box"])
            # ink in a space between lines that run on is a piece of some fill, which has an entry of its own as an outline or a patch
            # and a plain piece of an outline that lines part in two or more is that outline's
            if any(s["draws"] and s["shape"] == "rect" and area(got["box"]) < area(s["box"]) <= 10 * area(got["box"]) and INK.fits(s, ppi, scheduled_size) and _in_shape(s, *_centre(got["box"])) and not (got["cut"] and scheduled_size(got) and not scheduled_size(s))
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
    open_at = {n["k"] for n in named if n.get("k") is not None and not CERT.excluded(n["facts"])}
    for k in order:
        s = shapes[k]
        if INK.inked(s) and not s.get("cell") and "patch" not in s:
            under = [shapes[j] for j, st in shape_state.items() if st[0] == "counted" and _box_gap(s["box"], shapes[j]["box"]) <= 0]
            if under and ink.borrowed(s, under):                       # all the ink in it stands in the counted column it lies under
                shapes[k] = s = dict(s, texture=0, dark=False, filled=False, hatched=False, shaded=False)
        cx, cy = _centre(s["box"])
        b = s["box"]
        solid = INK.inked(s)
        # what stands in an outline that has its entry is part of it: another line of it, or something in it too small for a column.
        # A column's outline inside a much larger one (a bay between two beams) is not
        own_size = scheduled_size(s) if ppi else min(s["sides"]) >= PLAN_MIN_PT
        tiny = max(s["sides"]) < (min(10.0, 0.8 * min(z[1] for z in sizes)) * ppi if ppi and sizes else PLAN_MIN_PT)

        def absorbs(j) -> bool:
            q, st = shapes[j], shape_state[j][0]
            if _box_gap(b, q["box"]) > 0:
                return False
            if _drawn_again(s, q):
                return True
            into = _in_shape(q, cx, cy) or _same_box(q["box"], b)
            if into and (tiny or st == "counted" and INK._in_box(b, q["box"], 1.0) and solid and "patch" in s):
                return True                                            # too small for a column, or the counted column's own ink
            if st == "counted" or j not in open_at:                    # a second outline over a counted one, or at a settled one, has its own entry
                return False
            return into and (area(q["box"]) <= 1.35 * area(b) or not solid and not own_size or not solid and area(q["box"]) <= 4 * area(b) and INK.inked(q)) \
                or _in_shape(s, *_centre(q["box"])) and not solid and area(b) <= 4 * area(q["box"])
        if any(absorbs(j) for j in taken):
            part(k)
            continue
        inside = [w for w in loose if id(w) not in word_state and _in_shape(s, *_centre(w["box"]))]
        looks = solid or s["hint"]
        facts = shape_facts(s)
        if k in letters:
            facts.append("lettering")
        if k in corners:
            facts += [f for f in ("pointer", "sheet_ref") if f not in facts]
        if s.get("veiled") and (solid or scheduled_size(s)):
            facts = [f for f in facts if f == "elsewhere"]
        if solid:
            if "small" in facts or "thin" in facts:
                facts += _dots(s, shapes, on_line, letter_h)
                if "leads_to_column" in facts:
                    facts = []
            if s.get("patch") == "speckle" and not any(o["drawn"] and INK._in_box(b, o["box"], 2.0) and area(o["box"]) <= 3.0 * area(b) for o in ink.outlines):
                facts.append("loose")
            if INK.is_long(s, ppi):
                tag = next((o["printed"] for o in other if o["mark"] in wall_marks and _family(o["mark"]) not in families
                            and _box_gap(o["box"], b) <= 2 * o["h"]), None)
                # its own ink read a second time is no wall it runs into
                joins = any(_box_gap(b, w_) <= 1.5 and not _over(b, w_) for w_ in walls) or any(
                    j != k and INK.inked(q) and INK.is_long(q, ppi) and _box_gap(b, q["box"]) <= 1.5 and not _over(b, q["box"]) for j, q in enumerate(shapes))
                facts += (["wall_mark"] if tag else []) + (["joins_wall"] if joins else [])
                if ppi and any(INK._in_box(q, b, 1.0) and min(q[2] - q[0], q[3] - q[1]) >= 24.0 * ppi for q in ink.rooms):
                    facts.append("rooms")
                if joins and _wall_to_wall(s, shapes, walls, ppi) or not joins and _side_of_walls(b, walls, ink, ppi):
                    facts.append("wall_ends")
        sized = scheduled_size(s)
        odd = [w for w in other if id(w) not in word_state and lettered(w) and w["mark"] not in wall_marks | other_marks
               and "sheet_ref" not in facts and _in_shape(s, *_centre(w["box"]))]
        run_in = _mark_run_into(page, s, schedule["marks"])
        if odd or run_in:
            tag = odd and re.search(r"\d", odd[0]["mark"]) and not s.get("cell")
            name("mark_not_in_schedule", f"{odd[0]['printed'] if odd else run_in!r} stands in a column-shaped outline and is not in the column "
                                         "schedule (it may be a mark run into a note)", (cx, cy), odd[0]["mark"] if odd else None, k, odd + inside,
                 [] if tag else [f for f in facts if f in CERT.IS_ELSE])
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
        if not CERT.excluded(named[-1]["facts"]):
            open_at.add(k)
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
    # every outline of its own of a scheduled size tells of a drawing, whatever is in it
    like += [n for n in named if n.get("k") is not None and n not in like and not shapes[n["k"]].get("cell") and not CERT.excluded(n["facts"])
             and scheduled_size(shapes[n["k"]])]
    views = V.read(page, columns, [dict(n, outline=not shapes[n["k"]].get("cell") and not CERT.excluded(n.get("facts"))) for n in like], plan_heads, levels, the_floor, ink.strokes(),
                   V.grid_labels(rounds, word_spots, lines), title, strip, words_here, V.closed_lines(page.drawings, 2 * V.DRAWING_PT),
                   [dict(p, sure=bool(_NOT_HERE.search(p["text"]))) for p in notes if not _names_a_thing(_no_figures(p["text"]))])
    goes_on = V.continues(words_here)
    if goes_on:
        views.why.append(f"the sheet says its plan goes on elsewhere: {goes_on!r}")
    if views.drawings and views.views.get(None) in views.drawings.box and columns:
        cut = _cut_by(page, dashed, rounds, words_here, views.drawings.box[views.views[None]])
        if cut:
            views.why.append(cut)
    plan = {"columns": columns, "named": named, "ppi": ppi, "scale_why": scale_why, "alias": alias, "stray": stray,
            "implied": [r for r, _s in implied], "title_levels": sorted({lv for h in plan_heads if h["strong"] for lv in h["levels"]}, key=_level_rank),
            "walls": [(round((b[0] + b[2]) / 2, 1), round((b[1] + b[3]) / 2, 1), b[2] - b[0], b[3] - b[1], ink.ways.get(tuple(b), "area"),
                       bool(views.at) and any(views.drawings.of(b) == q for q in views.at if q > 0) if views.drawings else None) for b in walls], "scales": sorted({round(v, 4) for v, _b in found}),
            "nts": any(re.search(r"\bN\.?T\.?S\b|NOT TO SCALE", p["text"].upper()) for p in words_here),
            "hidden": [b for b in page.hidden if not any(_same_box(b, s["box"], 1.5) for s in shapes)], "drawn_things": len(page.drawings), "no_count": views.no_count, "views": None, "one": list(dict.fromkeys(views.why)),
            "page": size,
            "inked_sides": [(*s["sides"], s["shape"]) for s in raw if INK.inked(s) and s["shape"] != "odd" and not in_table(s["box"])],
            "things": [(*_centre(s["box"]), *s["sides"]) for s in (shapes if ppi else _all_closed(ink, shapes, raw))], "words": word_spots}
    main = views.views.get(None)
    # what is drawn in a ruled table or the title block, and not in the plan
    if views.drawings and isinstance(views.drawings, V.Slabs):
        for n in named:
            if n.get("k") is not None and shapes[n["k"]].get("table") and views.drawings.of(n["box"]) not in {k for k in views.at if k > 0}:
                n["facts"] = n["facts"] + ["other_table"]
    plan["points"] = _points_at(words_here, page, [s for s in shapes if s["shape"] == "round"], number)
    plan["pasted"] = _pasted_on(page.pasted, views, columns)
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
            if n.get("k") is not None and not shapes[n["k"]].get("cell"):   # judged once every outline has its answer (floor_result)
                cx, cy = _centre(n["box"])
                n["second"] = not (x0 <= cx <= x1 and y0 <= cy <= y1) and any(
                    q[0] <= cx <= q[2] and q[1] <= cy <= q[3] for j, q in views.drawings.box.items() if j != main and views.drawings.is_drawing(j))
            if n.get("k") is not None and views.drawings.of(n["box"]) != main:
                cx, cy = _centre(n["box"])
                if not (n["mark"] and n["kind"] != "bubble") and not (x0 - 6 <= cx <= x1 + 6 and y0 - 6 <= cy <= y1 + 6):
                    n["facts"] = n["facts"] + ["apart"]
    for n in named:
        said = n.pop("sample_said", None)
        if said and not set(n["facts"]) & {"outside", "apart"}:
            n.update(facts=[], speaks=True, why=f"{n['why']}; it has the words {said!r} at it")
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


def _grid_words(circles: Sequence[dict], word_spots, segs, schedule: dict) -> List[Tuple[float, float]]:
    """Where the labels of the grid lines stand: a number or a letter alone in a plain circle with a line that runs out of it, one of two and
    more circles of one size that stand in a row or in a column. No mark of the schedule as it is written there, no bare number on a set
    with round columns but in a row of grid lines that counts, on a plan that writes its marks with their letters, and no letters with a number ("TC1"): that is how a column is tagged."""
    any_round = any(_has_round(schedule, m) for m in schedule["marks"])
    # the plan writes the letters of its marks: a bare number on it is no column's
    written = len([t for t, _c in word_spots if not t.strip(" .:,()").isdigit() and norm_mark(t) in schedule["marks"]]) >= 3
    segs_ = np.array([(*a, *b) for a, b in segs], dtype=float).reshape(-1, 4)
    open_: Dict[int, int] = {}
    counts: Set[int] = set()
    got = []
    for s in circles:
        inside = [(t.upper().strip(), c) for t, c in word_spots if _in_shape(s, *c)]
        if len(inside) != 1 or not re.fullmatch(r"[A-Z]{1,2}(\.\d)?'?|\d{1,2}(\.\d)?'?", inside[0][0]) or norm_mark(inside[0][0]) in schedule["marks"]:
            continue
        number = any_round and inside[0][0][:1].isdigit()
        if number and (not written or not inside[0][0].isdigit()):
            continue
        if _leader_out(segs, s) and not _cut_across(s, segs):
            got.append((inside[0][1], *_centre(s["box"]), s["sides"][0]))
            if number:
                open_[len(got) - 1] = int(inside[0][0])
    # where a column may be round, a number is a grid line's only in a row that counts 1, 2, 3, each with a long line out of it
    for i in (0, 1):
        rows: Dict[int, List[int]] = defaultdict(list)
        for k in open_:
            rows[next((r for r in rows if abs(got[rows[r][0]][2 - i] - got[k][2 - i]) <= 0.1 * got[k][3]), k)].append(k)
        for ks in rows.values():
            ks.sort(key=lambda k: got[k][1 + i])
            said = [open_[k] for k in ks]
            if len(ks) >= 3 and said in ([said[0] + n for n in range(len(said))], [said[0] - n for n in range(len(said))]) and all(
                    _line_from({"box": (got[k][1] - got[k][3] / 2, got[k][2] - got[k][3] / 2, got[k][1] + got[k][3] / 2, got[k][2] + got[k][3] / 2),
                                "sides": (got[k][3], got[k][3])}, segs_, 12.0) for k in ks):
                counts |= set(ks)
    for k in sorted(set(open_) - counts, reverse=True):
        del got[k]
    return [c for k, (c, x, y, d) in enumerate(got)
            if any(j != k and abs(d - e) <= 0.1 * d and min(abs(x - u), abs(y - v)) <= 0.5 * d for j, (_c, u, v, e) in enumerate(got))]


#: words of an opening or of a stair. "UP" and "DN" are none: a column that starts at a floor or ends at it is tagged with them too
_OPENS = re.compile(r"^(OPEN|OPENING|OPNG\.?|OPN'?G|SHAFT|STAIRS?|ELEV\.?|ELEVATOR|VOID|CHUTE)$")
#: a bar call, a level, or a dimension in feet and inches
_MEASURES = re.compile(r"^[XY]:?\s?[+\-]?\d+'?(-?\d+(\s?\d/\d)?)?\"?$|^(\(?\d+\)?-?)?#\d+.*$|^.*@\d+.*$|^(EL\.?|ELEV\.?)?[+\-]?\d+(\.\d+)?'(-?\d*.*)?$|^\d+(\s*\d/\d)?\"$")


def _halved(sh: dict, texts: Sequence[tuple], lines) -> bool:
    """A circle with one level line from side to side through its middle, one word over the line and one under it."""
    (cx, cy), r = _centre(sh["box"]), sh["sides"][0] / 2.0
    if not len(lines) or not min(c[1] for _t, c in texts) < cy - 0.15 * r or not max(c[1] for _t, c in texts) > cy + 0.15 * r:
        return False
    lo, hi = np.minimum(lines[:, 0], lines[:, 2]), np.maximum(lines[:, 0], lines[:, 2])
    return bool(((np.abs(lines[:, 1] - lines[:, 3]) <= 0.5) & (np.abs(lines[:, 1] - cy) <= 0.12 * r) & (lo <= cx - 0.85 * r) & (hi >= cx + 0.85 * r)).any())


def _word_fact(t: str, c, sh: dict, refs: frozenset, marks: Sequence[str], cut: bool) -> Optional[str]:
    """What one word standing in an outline proves of it: a sheet's number only when the set has that sheet, or in the lower half of a circle
    cut across; an opening, a bar, a level or a dimension only by its closed words. A short tag of letters and a number proves nothing."""
    if not re.search(r"[A-Z0-9]", t):
        return None
    ref = sheet_ref(t)
    if ref and norm_mark(t) not in marks and (ref in refs or cut and c[1] > _centre(sh["box"])[1]):
        return "sheet_ref"
    if _OPENS.match(t):
        return "opening_words"
    if _MEASURES.match(t):
        return "bar_words"
    return None if _MARK.match(t.strip(".")) else "other_text"


def _all_closed(ink, shapes: Sequence[dict], raw: Sequence[dict]) -> List[dict]:
    """Every closed thing of a sheet with no scale of its own, of any size a column can have at some scale: what its printed form is told by."""
    have = list(shapes) + [s for s in raw if not any(s is q for q in shapes)]
    return have + ink.cells(INK.PLAIN_MIN_PT + 2.0, INK.INKED_MAX_PT, [s["box"] for s in have])


def _title_strip(page, lines, number: Any, title: Any = "", rounds: Sequence[tuple] = (), dashed: Sequence[tuple] = ()) -> Optional[tuple]:
    """The title block: the strip along one edge of the sheet that holds the sheet's own number and its title, closed off by one solid line that
    runs the whole frame. None when it is not shown to be one: no such line, a broken one, one with a grid label at its end, or one that lines
    of the drawing cross."""
    ref = sheet_ref(number) if number else None
    spots = [b for b in page.directed_word_boxes if ref and sheet_ref(b[0]) == ref]
    if not spots or not len(lines):
        return None
    b = max(spots, key=lambda b: min(b[4] - b[2], b[3] - b[1]))
    at = ((b[1] + b[3]) / 2, (b[2] + b[4]) / 2)
    own = set(re.sub(r"[^A-Z0-9 ]", " ", str(title or "").upper()).split())
    for i, size in ((0, (page.width, page.height)), (1, (page.height, page.width))):
        j = 1 - i
        run = lines[(np.abs(lines[:, i] - lines[:, i + 2]) <= 0.5) & (np.abs(lines[:, j] - lines[:, j + 2]) >= 0.85 * size[1])]
        near = [q for q in run if at[i] - 0.25 * size[0] <= q[i] < at[i]]
        if not near or at[i] < 0.7 * size[0]:
            continue
        q = max(near, key=lambda q: q[i])
        x, lo, hi = float(q[i]), min(q[j], q[j + 2]), max(q[j], q[j + 2])
        if any(abs(r[i] - x) <= 1.5 and abs(r[i + 2] - x) <= 1.5 and r[j + 2] - r[j] >= 0.5 * (hi - lo) for r in dashed):
            return None
        if any(abs(c[i] - x) <= 2.0 and min(abs(c[j] - lo), abs(c[j] - hi)) <= c[2] + 6.0 for c in rounds):
            return None
        past = (np.minimum(lines[:, i], lines[:, i + 2]) < x - 6.0) & (np.maximum(lines[:, i], lines[:, i + 2]) > x + 6.0)
        short = np.abs(lines[:, i] - lines[:, i + 2]) < 0.85 * size[0]
        mid = (lines[:, j] + lines[:, j + 2]) / 2
        if (past & short & (mid > lo + 3.0) & (mid < hi - 3.0)).any():
            return None
        box = (x, 0.0, page.width, page.height) if i == 0 else (0.0, x, page.width, page.height)
        there = {w for t, *c in page.directed_word_boxes if box[0] <= (c[0] + c[2]) / 2 and box[1] <= (c[1] + c[3]) / 2
                 for w in re.sub(r"[^A-Z0-9 ]", " ", str(t).upper()).split()}
        return box if own and len(own & there) >= 0.6 * len(own) else None
    return None


def _in_a_run(b, lines) -> bool:
    """Two opposite sides of this space are neighbours in a run of five lines and more, one behind the other at one and the same distance and
    none longer than the space: a flight of treads, also where a break line or an arrow parts some of the spaces."""
    if not len(lines):
        return False
    for i in (0, 1):
        j = 1 - i
        lo, hi = np.minimum(lines[:, j], lines[:, j + 2]), np.maximum(lines[:, j], lines[:, j + 2])
        long_ = b[j + 2] - b[j]
        on = (np.abs(lines[:, i] - lines[:, i + 2]) <= 0.5) & (lo >= b[j] - 3.0) & (hi <= b[j + 2] + 3.0) & (hi - lo >= 0.3 * long_)
        at = sorted(lines[on, i].tolist())
        has = lambda v: next((q for q in at if abs(q - v) <= 0.75), None)                         # noqa: E731
        p, q = has(b[i]), has(b[i + 2])
        if p is None or q is None or q - p < 2.0:
            continue
        step, n = q - p, 2
        for v, way in ((p, -step), (q, step)):
            while (v := has(v + way)) is not None:
                n += 1
        if n >= 5:
            return True
    return False


def _near_size(schedule: dict, w: dict, s: dict, ppi: float, off: float = 0.6) -> bool:
    """This outline may be the column of this mark: some story's size for it is within a half more or less (`off`), or was not read."""
    cells = [z for m in w["marks"] for z in schedule["cells"].get(m, {}).values()]
    a, b = s["sides"][0] / ppi, s["sides"][1] / ppi
    return not cells or any(z is None or max(a / z[1], z[1] / a, b / z[-1], z[-1] / b) <= 1.0 + off for z in cells)


#: the words of an opening, alone or with what goes through it
_AN_OPENING = re.compile(r"^((MECH\.?|MECHANICAL|DUCT|PIPE|PLUMBING|PLBG\.?|ELEC\.?|TRASH|ELEV\.?|ELEVATOR|STAIR|FLOOR|SLAB|NEW|TYP\.?|TYPICAL|FOR|VENT|EXHAUST|KITCHEN|"
                         r"TOILET|HVAC|&|AND) )*(SHAFT|OPENING|OPNG\.?|OPN'?G\.?|OPEN|VOID|CHUTE|HOISTWAY)( ABOVE| BELOW| \(?TYP\.?\)?)?$")


def _opening_named(b, boxed: Sequence[tuple], lines) -> bool:
    """A line of words that names an opening and nothing else stands right over or under this outline, or at the end of a leader from it."""
    said = [q for t, q in boxed if _AN_OPENING.match(t.strip(" .:"))]
    ends = _Ends(lines) if said else None
    for q in said:
        h = min(q[3] - q[1], q[2] - q[0])
        if 0 <= max(q[1] - b[3], b[1] - q[3]) <= 1.5 * h and b[0] - h <= (q[0] + q[2]) / 2 <= b[2] + h:
            return True
        if any(_box_gap((*p, *p), b) <= 1.5 for p in ends.led_to(q, h)):
            return True
    return False


class _Ends:
    """The strokes of a page by their ends."""

    def __init__(self, lines):
        self.at = np.asarray(lines, dtype=float).reshape(-1, 2)         # stroke i has the ends 2i and 2i + 1
        self.tree = cKDTree(self.at) if len(self.at) else None

    def led_to(self, q, h: float) -> List[Tuple[float, float]]:
        """Where the strokes that begin at these words lead: the far end of each, and of up to two more that carry it on."""
        out: List[Tuple[float, float]] = []
        if self.tree is None:
            return out
        for i in sorted(self.tree.query_ball_point(_centre(q), math.hypot(q[2] - q[0], q[3] - q[1]) / 2 + 2 * h)):
            if not (q[0] - h <= self.at[i][0] <= q[2] + h and q[1] - 0.6 * h <= self.at[i][1] <= q[3] + 0.6 * h):
                continue
            p, seen = self.at[i ^ 1], {i // 2}
            for _ in range(3):
                out.append((float(p[0]), float(p[1])))
                more = [j for j in self.tree.query_ball_point(p, 1.0) if j // 2 not in seen]
                if len(more) != 1:
                    break
                seen.add(more[0] // 2)
                p = self.at[more[0] ^ 1]
        return out


def _north_part(sh: dict, raw: Sequence[dict], norths: Sequence[tuple], lines, scheduled) -> List[str]:
    """A filled thing with a point, in or on an empty circle that has the letter N alone in it or right at it and no grid line running out of it:
    the needle of a north arrow."""
    p = [tuple(q) for q in sh["polygon"]]
    if not 3 <= len(p) <= 8 or not norths:
        return []

    def corner(i) -> float:
        (ax, ay), (bx, by), (cx, cy) = p[i - 1], p[i], p[(i + 1) % len(p)]
        a = math.degrees(math.atan2(ay - by, ax - bx) - math.atan2(cy - by, cx - bx)) % 360.0
        return min(a, 360.0 - a)
    if min(corner(i) for i in range(len(p))) > 62.0:
        return []
    b = sh["box"]
    for q in raw:
        if q["shape"] != "round" or INK.inked(q) or not 6.0 <= q["sides"][0] / 2.0 <= 45.0 or scheduled(q) or _box_gap(b, q["box"]) > 1.5:
            continue
        (cx, cy), r = _centre(q["box"]), q["sides"][0] / 2.0
        if max(b[2] - b[0], b[3] - b[1]) > 2.4 * r or not (abs((b[0] + b[2]) / 2 - cx) <= 0.35 * r or abs((b[1] + b[3]) / 2 - cy) <= 0.35 * r):
            continue
        at = [n for n in norths if _box_gap(n, q["box"]) <= 1.2 * r and n[3] - n[1] >= 0.3 * r]
        if at and not _line_from(q, lines, 6.0):
            return ["north_part", "pointed"]
    return []


def _line_from(s: dict, lines, times: float) -> bool:
    """A line leaves this circle, away from its middle and `times` as long as its radius and more: a grid line."""
    if not len(lines):
        return False
    (cx, cy), r = _centre(s["box"]), s["sides"][0] / 2.0
    d = lines[:, 2:] - lines[:, :2]
    n = np.maximum(np.hypot(d[:, 0], d[:, 1]), 1e-6)
    off = np.abs(d[:, 0] * (cy - lines[:, 1]) - d[:, 1] * (cx - lines[:, 0])) / n
    near = np.minimum(np.hypot(lines[:, 0] - cx, lines[:, 1] - cy), np.hypot(lines[:, 2] - cx, lines[:, 3] - cy))
    return bool(((off <= 0.2 * r) & (np.abs(near - r) <= 2.0) & (n >= times * r)).any())


def _in_legend(b, heads: Sequence[tuple], words_here: Sequence[dict]) -> bool:
    """In the column of samples under the heading of a legend, with words beside it that say what a drawing of its kind stands for and nothing more. Any
    other word there may be about the thing itself."""
    h = b[3] - b[1]
    if not any(0 <= b[1] - q[3] <= 140 and q[0] - 40 <= b[0] <= q[2] + 40 for q in heads):
        return False
    return any(0 <= p["box"][0] - b[2] <= 40 and b[1] - 0.3 * h - 2 <= (p["box"][1] + p["box"][3]) / 2 <= b[3] + 0.3 * h + 2
               and len(re.findall(r"[A-Z]{3,}", p["text"].upper())) >= 2 and _of_a_sample(p["text"].upper()) for p in words_here)


def _of_a_sample(text: str) -> bool:
    """Every word is one that legends explain their samples with."""
    words = [w for w in (w.strip(".,:;()=-") for w in text.split()) if w]
    return all(w in _THINGS or w in _WITH or w in _SAMPLE_WORDS or re.fullmatch(r"[\d'\"\-/X]+", w) for w in words)


def _by_treads(b, lines) -> List[str]:
    """What a space is by the treads that end at it: "flights" where five and more of them, one behind the other at one distance, end on each of
    its two long sides from end to end of it; "landing" where one of its sides is the first of such a run, no wider than the space."""
    if not len(lines):
        return []
    out = []
    for i in (0, 1):                                                   # i: the way the treads run
        j = 1 - i
        flat = lines[np.abs(lines[:, j] - lines[:, j + 2]) <= 0.5]
        if not len(flat):
            continue
        lo, hi, at = np.minimum(flat[:, i], flat[:, i + 2]), np.maximum(flat[:, i], flat[:, i + 2]), flat[:, j]
        inside = (at >= b[j] - 1.0) & (at <= b[j + 2] + 1.0) & (hi - lo >= 6.0)

        def run(v) -> bool:
            v = np.unique(np.round(v, 1))
            step = np.diff(v)
            return len(v) >= 5 and bool(step.min() >= 2.0 and step.max() <= 1.15 * step.min() + 0.2 and v[-1] - v[0] >= 0.7 * (b[j + 2] - b[j]))
        if b[j + 2] - b[j] >= 2.0 * (b[i + 2] - b[i]) and run(at[inside & (np.abs(hi - b[i]) <= 1.5)]) and run(at[inside & (np.abs(lo - b[i + 2]) <= 1.5)]):
            out.append("flights")
        within = (lo >= b[i] - 1.5) & (hi <= b[i + 2] + 1.5) & (hi - lo >= 0.35 * (b[i + 2] - b[i]))
        for side, way in ((b[j], -1), (b[j + 2], 1)):
            v = np.unique(np.round(way * (at[within] - side), 1))
            v = v[v >= -1.0]
            if len(v) < 5 or v[0] > 1.0:
                continue
            step = np.diff(v[np.append(True, np.diff(v) > 0.6)])[:5]
            if len(step) >= 4 and step.min() >= 2.0 and step.max() <= 1.15 * step.min() + 0.2:
                out.append("landing")
                break
    return list(dict.fromkeys(out))


def _a_flight(b, lines, ppi: float) -> bool:
    """The strokes in this patch are the treads of a stair, not its fill: five and more, as far apart as treads are and at one distance, on a
    flight as wide as one is walked; and a line runs along the middle of them all, or a second such flight lies beside it, tread by tread."""
    if not len(lines):
        return False
    for i in (0, 1):                                                   # i: the way the treads run
        j = 1 - i
        flat = lines[(np.abs(lines[:, j] - lines[:, j + 2]) <= 0.5) & (np.minimum(lines[:, j], lines[:, j + 2]) >= b[j] - 1.5) & (np.maximum(lines[:, j], lines[:, j + 2]) <= b[j + 2] + 1.5)]
        if not len(flat) or b[i + 2] - b[i] < 28.0 * ppi:
            continue
        lo, hi = np.minimum(flat[:, i], flat[:, i + 2]), np.maximum(flat[:, i], flat[:, i + 2])
        at = lambda on: np.unique(np.round(flat[on, j], 1))                                        # noqa: E731
        own = at((np.abs(lo - b[i]) <= 1.5) & (np.abs(hi - b[i + 2]) <= 1.5))
        step = np.diff(own)
        if len(own) < 5 or not (step.min() >= 9.0 * ppi and step.max() <= 13.0 * ppi and step.max() <= 1.1 * step.min() + 0.2):
            continue
        wide, mid = b[i + 2] - b[i], (b[i] + b[i + 2]) / 2
        along = lines[(np.abs(lines[:, i] - lines[:, i + 2]) <= 0.5) & (np.abs(lines[:, i] - mid) <= 0.2 * wide)
                      & (np.minimum(lines[:, j], lines[:, j + 2]) <= own[1] + 0.5) & (np.maximum(lines[:, j], lines[:, j + 2]) >= own[-2] - 0.5)]
        if len(along):
            return True
        for beside in (((lo - b[i + 2]) >= -0.5) & (lo - b[i + 2] <= 0.6 * wide), ((b[i] - hi) >= -0.5) & (b[i] - hi <= 0.6 * wide)):
            other = at(beside & (np.abs(hi - lo - wide) <= 0.15 * wide))
            if len(other) >= 5 and sum(bool((np.abs(other - v) <= 0.6).any()) for v in own) >= len(own) - 1:
                return True
    return False


def _wall_to_wall(s: dict, shapes: Sequence[dict], walls: Sequence[tuple], ppi: Optional[float]) -> bool:
    """At both ends of this long piece a wall runs across it, longer than any column and past the piece on a side of it: the piece ends against it, or
    it runs off the piece's face right at the end."""
    if not ppi:
        return False
    b = s["box"]
    i = 0 if b[2] - b[0] >= b[3] - b[1] else 1
    j = 1 - i
    long_ = [q for q in list(walls) + [q["box"] for q in shapes if q is not s and INK.inked(q) and INK.is_long(q, ppi)]
             if q[j + 2] - q[j] >= 2.0 * (q[i + 2] - q[i]) and q[j + 2] - q[j] >= INK.SIDE_MAX_IN * ppi
             and q[j] <= b[j + 2] + 1.5 and q[j + 2] >= b[j] - 1.5 and (q[j + 2] - q[j]) >= 3.0 * (b[j + 2] - b[j])]
    past = lambda q: q[j] <= b[j] + 1.5 and q[j + 2] >= b[j + 2] - 1.5                                                    # noqa: E731
    return any(abs(q[i + 2] - b[i]) <= 1.5 and past(q) or abs(q[i] - b[i]) <= 1.5 for q in long_) and any(
        abs(q[i] - b[i + 2]) <= 1.5 and past(q) or abs(q[i + 2] - b[i + 2]) <= 1.5 for q in long_)


def _half_of(b, q) -> bool:
    """One half of a circle cut across its middle: three sides of it are the circle's, the fourth runs through the middle."""
    return any(abs(b[i] - (q[i % 2] + q[i % 2 + 2]) / 2) <= 1.5 and all(abs(b[j] - q[j]) <= 1.5 for j in range(4) if j != i) for i in range(4))


def _side_of_walls(b, walls: Sequence[tuple], ink, ppi: Optional[float]) -> bool:
    """This long piece is one side of walls drawn as one shape: at both its ends the same ink turns the corner and runs on, as thick as the piece and
    longer than any column."""
    if not ppi:
        return False
    t, run = min(b[2] - b[0], b[3] - b[1]), INK.SIDE_MAX_IN * ppi
    if not any(_over(b, w) and (w[2] - w[0] >= 3 * t + 1 and w[3] - w[1] >= 3 * t + 1) for w in walls):
        return False
    flat = b[2] - b[0] >= b[3] - b[1]

    def turns(lo: float) -> bool:
        x0, x1 = lo + 0.15 * t, lo + 0.85 * t
        sides = [(x0, b[1] - run, x1, b[1]), (x0, b[3], x1, b[3] + run)] if flat else [(b[0] - run, x0, b[0], x1), (b[2], x0, b[2] + run, x1)]
        return any(ink.cover([(q[0], q[1]), (q[2], q[1]), (q[2], q[3]), (q[0], q[3])], q) >= 0.97 for q in sides)
    return turns(b[0] if flat else b[1]) and turns((b[2] if flat else b[3]) - t)


def _in_grid_row(sh: dict, label: str, grids: Dict[tuple, List[float]]) -> bool:
    """The label of a circle is one of three and more in a row that count up or down from grid line to grid line."""
    cx, cy = _centre(sh["box"])
    label = label.upper().strip(".:,() ")
    for way in {k[0] for k, at in grids.items() if k[1] == label}:
        th = math.radians(way * 10.0)
        if not any(abs(v - (cy * math.cos(th) - cx * math.sin(th))) <= 6.0 for v in grids[(way, label)]):
            continue
        row = sorted((at[0], t) for (w, t), at in grids.items() if w == way and t.isdigit() == label.isdigit() and len(at) == 1)
        said = [int(t) if t.isdigit() else t for _v, t in row]
        if len(row) >= 3 and label in {t for _v, t in row} and said in (sorted(said), sorted(said, reverse=True)):
            return True
    return False


def _title_sign(sh: dict, heads: Sequence[dict], scales: Sequence[tuple]) -> bool:
    """A circle that stands right before the title of a drawing, with the scale under the two or anywhere under the title: the number of the
    drawing."""
    x0, y0, x1, y1 = sh["box"]
    near = lambda q: 0.0 <= q[0] - x1 <= 0.75 * (x1 - x0) and y0 - 2.0 <= (q[1] + q[3]) / 2 <= y1 + 2.0       # noqa: E731
    titles = [h["box"] for h in heads if near(h["box"])]
    under = lambda q, b: -3.0 <= b[1] - q[3] <= 1.5 * (q[3] - q[1]) and q[0] - 6.0 <= b[0] and b[2] <= q[2] + 6.0 and q[1] <= (y0 + y1) / 2 <= b[3]      # noqa: E731
    return any(any(near(b) and q[3] <= b[1] + 3.0 or under(q, b) for q in titles) for b in scales)


def _needle(sh: dict, lines, triangles: Sequence[tuple]) -> bool:
    """A line through the middle of a circle that is about as long as it, or an arrow head on it: the needle of a north arrow. A grid line is far
    longer."""
    (cx, cy), r = _centre(sh["box"]), sh["sides"][0] / 2.0
    if any(_box_gap(t, sh["box"]) <= 1.5 and abs((t[0] + t[2]) / 2 - cx) <= 1.2 * r and abs((t[1] + t[3]) / 2 - cy) <= 1.8 * r for t in triangles):
        return True
    if not len(lines):
        return False
    d = lines[:, 2:] - lines[:, :2]
    n = np.maximum(np.hypot(d[:, 0], d[:, 1]), 1e-6)
    off = np.abs(d[:, 0] * (cy - lines[:, 1]) - d[:, 1] * (cx - lines[:, 0])) / n
    far = np.maximum(np.hypot(lines[:, 0] - cx, lines[:, 1] - cy), np.hypot(lines[:, 2] - cx, lines[:, 3] - cy))
    if ((n >= 1.2 * r) & (off <= 0.25 * r) & (far <= 3.0 * r)).any():
        return True
    # or an arrow head as large as the circle: two strokes that leave one point of it, to the left and to the right of its middle alike
    at = [[tuple(q[:2]), tuple(q[2:])] for q in lines[(n >= r) & (far <= 1.15 * r)].tolist()]
    arms = [(p, q) for ends in at for p, q in (ends, ends[::-1]) if 0.85 * r <= math.dist(p, (cx, cy)) <= 1.15 * r]
    for i, (p, q) in enumerate(arms):
        for t, u in arms[:i]:
            if math.dist(p, t) <= 1.5 and abs(math.dist(p, q) - math.dist(t, u)) <= 0.1 * r:
                in_ = math.atan2(cy - p[1], cx - p[0])
                a, b = ((math.degrees(math.atan2(v[1] - p[1], v[0] - p[0]) - in_) + 180.0) % 360.0 - 180.0 for v in (q, u))
                if abs(a + b) <= 10.0 and 10.0 <= abs(a) <= 60.0:
                    return True
    return False


def _at_line_end(sh: dict, lines) -> bool:
    """A line much longer than the patch points at its middle and stops in it."""
    if not len(lines):
        return False
    (cx, cy), r = _centre(sh["box"]), max(sh["sides"]) / 2.0
    d = lines[:, 2:] - lines[:, :2]
    n = np.maximum(np.hypot(d[:, 0], d[:, 1]), 1e-6)
    off = np.abs(d[:, 0] * (cy - lines[:, 1]) - d[:, 1] * (cx - lines[:, 0])) / n
    ends = np.minimum(np.hypot(*(lines[:, :2] - (cx, cy)).T), np.hypot(*(lines[:, 2:] - (cx, cy)).T))
    return bool(((n >= 5.0 * r) & (off <= 0.35 * r + 0.5) & (ends <= 1.3 * r + 1.0)).any())


#: a sheet's number as it is written in a sentence, with or without its hyphen
_A_SHEET = re.compile(r"(?<![A-Z0-9#])([A-Z]{1,3})\s?-?\s?(\d{3})(?:\.(\d{1,2}))?([A-Z])?(?![A-Z0-9'\"])")


def _whole_ref(number: Any) -> str:
    """A sheet's number with all that tells it from another: "S-102.00" and "S102" are S-102, "S-102A" and "S-102.1" are sheets of their own."""
    m = re.fullmatch(r"([A-Z]{1,3})[\s-]*(\d+)(?:\.(\d{1,3}))?([A-Z])?(?:\.0+)?", one_trade(str(number or "").strip().strip(":,()")).upper())
    return "" if not m else f"{m.group(1)}-{m.group(2)}" + (f".{int(m.group(3))}" if m.group(3) and int(m.group(3)) else "") + (m.group(4) or "")


def _sheet_like(number: Any):
    """What a sheet's number looks like in this set: three figures, or as few as the sheet's own has, written with its own hyphen or point."""
    m = re.fullmatch(r"([A-Z]{1,3})(\s?-?\s?)(\d{1,2})(\.\d{1,3})?([A-Z])?", one_trade(number).strip().upper())
    if not m or not (m.group(2).strip() or m.group(4)):
        return _A_SHEET
    point = r"\.(\d{1,3})" if m.group(4) else r"(?:\.(\d{1,3}))?"
    return re.compile(r"(?<![A-Z0-9#])(" + m.group(1) + ")" + re.escape(m.group(2).strip()) + r"(\d{1,2})" + point
                      + r"([A-Z])?(?![A-Z0-9'\"])")


#: a reference to a sheet, to its end, for something that is no part of a plan
_FOR_NOTES = re.compile(r"^(?:\d+\.\s*)?(?:(?:NOTES?:?|SEE|REFER|REF\.?|TO|DRAWING|DWG\.?|SHEET|SHT\.?|NO\.?) )*[A-Z]{1,3}\s?-?\s?\d{1,3}[A-Z.\d]* FOR (?:(?:(?:ALL|THE|STRUCTURAL|GENERAL|TYPICAL|TYP\.?|STANDARD|CONCRETE|COLUMN|WALL|BEAM|FOOTING|SHEAR|REINFORCING|REINF\.?|"
                        r"ADDITIONAL|OTHER|MATERIAL|DESIGN) )*(?:NOTES?|DETAILS?|SCHEDULES?|LEGENDS?|SPECIFICATIONS?|ABBREVIATIONS?|SYMBOLS?|SECTIONS?)(?: AND | & |, ?|(?=\.?$)))+\.?$")


def _points_at(words_here: Sequence[dict], page, circles: Sequence[dict], number: Any = None) -> List[Tuple[str, str]]:
    """[(sheet number, the words)] of every other sheet the words on this one name, the signs of sections and details left out."""
    out: Dict[str, str] = {}
    for p in sorted(words_here, key=lambda p: bool(_FOR_NOTES.search(p["text"].upper()))):          # what else is said of a sheet goes first
        # a series of sheets is no sheet: "S-200 SERIES", "S-200 DRAWINGS"
        if re.search(r"\bSERIES\b|\b[A-Z]{1,3}\s?-?\s?\d00\s+(DRAWINGS|DWGS|SHEETS)\b", p["text"].upper()):
            continue
        for m in _sheet_like(number).finditer(p["text"].upper()):
            x, y = _centre(p["box"])
            if not any(_in_shape(s, x, y) for s in circles):
                out.setdefault(_whole_ref(m.group(0)), p["text"])
        # a sheet named by its number alone: "SEE DWG. 103". "SHEET 3 OF 20" counts pages
        for m in re.finditer(r"\b(?:SHEET|SHT|DWG|DRAWING)S?\b\.?\s*(?:NO\.?\s*|#\s*)?(\d{1,4}(?:\.\d+)?)\b(?!\s*(?:OF|/)\s*\d)", p["text"].upper()):
            out.setdefault("#" + m.group(1), p["text"])
    return sorted(out.items())


_BOUNDARY = re.compile(r"\bPROPERTY\b|\bLOT\b|\bSETBACK\b|\bP\.?L\.?$|\bSTREET\b|\bEASEMENT\b|\bRIGHT OF WAY\b|\bCURB\b")


def _cut_by(page, dashed: Sequence[tuple], rounds: Sequence[tuple], words_here: Sequence[dict], plan: tuple) -> Optional[str]:
    """A heavy broken line as long as the plan, beside it or across it, that nothing on the sheet explains: it may be a match line, and the plan a
    part of the floor. Explained: a grid label at an end of it, words of a boundary along it, or such lines on all four sides."""
    seen: List[Tuple[int, float, float, float]] = []
    parts: Dict[Tuple[int, int], List[tuple]] = defaultdict(list)
    broken = {tuple(round(v) for v in r) for r in dashed}
    for d in page.drawings:
        if float(d.get("width") or 0.0) < 1.2 or SC._lum(d.get("colour")) >= SC.UNDERLAY_MIN:
            continue
        whole = tuple(round(v) for v in d["rect"]) in broken
        for it in d["items"]:
            for i in (0, 1):
                j = 1 - i
                if it[0] == "l" and abs(it[1][i] - it[2][i]) <= 0.5:
                    lo, hi = sorted((it[1][j], it[2][j]))
                    if whole:
                        seen.append((i, it[1][i], lo, hi))
                    elif 1.0 <= hi - lo <= 60.0:
                        parts[i, round(it[1][i])].append((lo, hi, it[1][i]))
    for (i, _v), ps in parts.items():                                  # drawn dash by dash
        ps.sort()
        run = [ps[0]]
        for p in ps[1:] + [(1e9, 1e9, 0.0)]:
            if 1.0 < p[0] - run[-1][1] <= 24.0:
                run.append(p)
                continue
            if len(run) >= 6:
                seen.append((i, run[0][2], run[0][0], run[-1][1]))
            run = [p]
    out, sides = [], set()
    for i, at, lo, hi in seen:
        j = 1 - i
        a, b, across = plan[j], plan[j + 2], plan[i + 2] - plan[i]
        if lo > a + 0.05 * (b - a) or hi < b - 0.05 * (b - a) or not plan[i] - 0.25 * across <= at <= plan[i + 2] + 0.25 * across:
            continue
        sides |= {(i, 0)} if at <= plan[i] + 0.1 * across else {(i, 1)} if at >= plan[i + 2] - 0.1 * across else set()
        if any(abs(c[i] - at) <= 3.0 and min(abs(c[j] - lo), abs(c[j] - hi)) <= c[2] + 12.0 for c in rounds):
            continue
        near = lambda q: q[i] - 20 <= at <= q[i + 2] + 20 and q[j + 2] >= lo and q[j] <= hi                 # noqa: E731
        if any(_BOUNDARY.search(p["text"].upper()) and near(p["box"]) for p in words_here):
            continue
        out.append((i, at))
    if out and len(sides) < 4:
        return f"a heavy broken line runs the {'height' if out[0][0] == 0 else 'width'} of the plan and nothing says what it is: it may be a match line"
    return None


def _pasted_on(things: Sequence[dict], views, columns: Sequence[dict]) -> List[str]:
    """The pictures and markups that lie on the plan, or cannot be shown to lie off it, as they are said."""
    own = [views.drawings.box[k] for k in dict.fromkeys([k for k in views.at if k > 0] + [k for k in views.views.values() if k])
           if k in views.drawings.box] if views.drawings else []
    said = []
    for o in things:
        b = o["box"]
        if own and all(_box_gap(b, q) > 0 for q in own):
            continue
        said.append(f"a {o['what']} is laid on the sheet at {(b[0] + b[2]) / 2:.0f}, {(b[1] + b[3]) / 2:.0f}, and what it shows was not read")
    return list(dict.fromkeys(said))


#: words in an outline, and words right beside one, that call it a column
_SAYS_IN = re.compile(r"\b(COLS?|COLUMNS?|POSTS?|PIERS?|CONC|CONCRETE|EXIST|EXISTING|EXTG|EXG)\b")
_SAYS_OTHER = re.compile(r"\b(SLABS?|WALLS?|BEAMS?|FRAMED|FOOTINGS?|FTG|PADS?|CURBS?|PLANTERS?)\b")
_SAYS_COLUMN = re.compile(r"\b(COLS?|COLUMNS?|POSTS?|PIERS?)\b")
#: what may stand at a column's mark and leaves the column as it is. Closed: every other word there makes it a question, whatever it says.
#: figures, sizes, distances and elevations say how large and where
_FIGURES = re.compile(r"[\d'\"\u2019\u201d\-/.,x\u00d7X*+±°=:;()\[\]Ø%]*\d[\d'\"\u2019\u201d\-/.,x\u00d7X*+±°=:;()\[\]Ø%]*")
#: a distance with the way it is measured in, from the corner the sheet measures from
_OFFSET = re.compile(r"[XY]:?-?[\d'\"\u2019\u201d\-/.]*\d[\d'\"\u2019\u201d\-/.]*")
#: a letter by itself at a bar or its call: top, bottom, short
_LETTERS = frozenset("T B S".split())
#: tags of the things a column stands with: a beam, a girder, a shear wall, a steel shape, and their sizes
_TAGGED = re.compile(r"\d{0,2}(SW|FW|CW|W|[A-Z]?BM|[RTCGSF]?B|G|HSS|WF|WT|MC|PL|TS)[-.]?\d+[A-Z]?(\.\d+)?([X×]\d+(\.\d+)?(/\d+)?)*")
#: what the thing is: a concrete column, as most of them are
_IS_ONE = frozenset("COL COLS COLUMN COLUMNS CONC CONCRETE RC TYP TYPICAL X".split())
#: words of figures, only where a figure stands with them: an elevation, a diameter, a strength
_OF_FIGURES = frozenset("EL ELEV TOS TOC TOB T/SLAB T/CONC DIA DIAM THK THICK PSI KSI KIPS K WIDE DEEP HIGH SQ & AND BY @ AT".split())
#: words of bars, only where a bar's call or its spacing stands with them
_OF_BARS = frozenset("VERT VERTS VERTICAL HORIZ HORIZONTAL TIE TIES STIRRUPS HOOPS BAR BARS REINF REINFORCING DOWELS OC EF EW EACH FACE WAY TOP BOT BOTTOM T&B W/ WITH "
                     "& AND @ AT ADD'L ADDL T B CONT SETS SET OF LEGS LEG".split())
#: a bar's call: how many, which size, how far apart or how long, and in which face
_CALL = re.compile(r"[\dLX(),/\-]*#\d+[\d@\"',.\-/OCEFWTB&()]*|[TB]X\d+['\"\u2019\d\-]*")
_SEE_DETAIL = re.compile(r"\bSEE (DETAIL|DET\.?|SECTION|SECT\.?) \d{1,2}(/[A-Z]{1,2}-?\d+(\.\d+)?)?\b|\b(SEE|PER) (COL\.?|COLUMN) (SCHEDULE|SCHED\.?)")


#: words that say of a space that it holds no part of this floor's slab
_NOT_HERE = re.compile(r"(?<!SEE )(?<!PER )(?<!SEE TYP )\b(DETAILS?|ENLARGED|PHASE|LAYOUT|PART(IAL)? PLAN|FUTURE|BY OTHERS|OPEN (COURT|TO)|YARD)\b|\bN\.? ?T\.? ?S\b|NOT TO SCALE|\bN\.? ?I\.? ?C\b|"
                       r"NOT IN CONTRACT|\b(ADJ(ACENT|OINING)?|NEIGHBOU?R(ING|'S)?|EXIST(ING|G)?)\.? (BUILDING|BLDG|PROPERTY)")


def _harmless(text: str, tags: Set[str]) -> bool:
    """Whether every word is on the short list of those that say nothing against a column of this floor. `tags`: the marks of the set's schedules."""
    t = " ".join(text.upper().split())
    t = _SEE_DETAIL.sub(" ", t)
    words = [w for w in t.replace(",", " ").split() if re.search(r"\w|&", w)]
    bars = "#" in t or any(re.search(r"\d+(\"|''|\u201d)?O\.?C", w) for w in words)
    figure = any(_FIGURES.fullmatch(w) for w in words)
    for w in words:
        if w.startswith("(") != w.endswith(")") or not w.startswith("("):
            w = w.strip("()") if len(words) > 1 else w
        elif not re.search(r"\d", w):                                  # a word alone in brackets: (E), (DN)
            return False
        w = w.strip(":;=")
        bare = w.replace(".", "")
        if _FIGURES.fullmatch(w) or _OFFSET.fullmatch(w) or w in _LETTERS and (bars or w != "B" or len(words) == 1) or w == "&" or w.strip("()") in tags or norm_mark(w.strip("()")) in tags or _TAGGED.fullmatch(w.strip("()")) or bare in _IS_ONE \
                or bars and (bare in _OF_BARS or _CALL.fullmatch(w)) or figure and bare in _OF_FIGURES:
            continue
        return False
    return True


def _struck(boxes: Sequence[tuple], lines) -> Set[int]:
    """The outlines with a cross drawn over them: two slanting strokes through the middle, one each way, that both run out of the outline."""
    q = np.asarray(lines, dtype=float).reshape(-1, 4)
    d = q[:, 2:] - q[:, :2]
    n = np.hypot(d[:, 0], d[:, 1])
    ok = np.minimum(np.abs(d[:, 0]), np.abs(d[:, 1])) >= 0.2 * np.maximum(n, 1e-9)
    q, d, n = q[ok], d[ok], n[ok]
    out: Set[int] = set()
    for i, b in enumerate(boxes) if len(q) else ():
        x, y = _centre(b)
        short, long = sorted((b[2] - b[0], b[3] - b[1]))
        ends_out = np.ones(len(q), dtype=bool)
        for k in (0, 2):
            ends_out &= (q[:, k] < b[0] - 1) | (q[:, k] > b[2] + 1) | (q[:, k + 1] < b[1] - 1) | (q[:, k + 1] > b[3] + 1)
        t = ((x - q[:, 0]) * d[:, 0] + (y - q[:, 1]) * d[:, 1]) / (n * n)
        off = np.abs((x - q[:, 0]) * d[:, 1] - (y - q[:, 1]) * d[:, 0]) / n
        on = ends_out & (t > 0) & (t < 1) & (off <= 0.2 * short) & (n <= 5 * long)
        way = np.sign(d[on, 0] * d[on, 1])
        if (way > 0).any() and (way < 0).any():
            out.add(i)
    return out


def _no_figures(text: str) -> str:
    """The words of a note without its sizes: 8" SLAB."""
    return " ".join(w for w in text.split() if not _FIGURES.fullmatch(w)) or text


#: the head of a line of a key: SHADED AREA INDICATES. What follows says what the line is about
_KEY = re.compile(r"^((SHADED|SHADING|HATCHED|HATCH|HATCHING|DASHED|DOTTED|HEAVY|SOLID|GR[AE]Y|THE|AREAS?|LINES?|ZONES?) )+(INDICATES?|DENOTES?|DESIGNATES?|REPRESENTS?) ")
#: the title of the plan itself, which stands under it: 2ND FLOOR FRAMING PLAN
_PLAN_TITLE = re.compile(r"(\d{1,2}(ST|ND|RD|TH) |FIRST |SECOND |THIRD |FOURTH |FIFTH |TYPICAL |MAIN |GROUND |CELLAR |BASEMENT |ROOF |FLOOR |LEVEL |BULKHEAD |STRUCTURAL |"
                         r"FOUNDATION |FRAMING |SLAB |CONCRETE |PROPOSED |& |AND |TO |THRU )+PLAN")
#: the title of a drawing of one column: DETAIL C2, COLUMN DETAIL, N.T.S.
_DETAIL_TITLE = re.compile(r"\bDETAILS?\b|\bENLARGED\b|\bN\.? ?T\.? ?S\b|\bNOT TO SCALE\b")


def _said_at(columns: Sequence[tuple], marks: Sequence[dict], notes: Sequence[dict], lines) -> Dict[int, str]:
    """{column: the words} for the columns with words of another kind tied to them: in the mark's own line; in a line right over or under it or under such
    a line; at its side; at the outline; on a leader that ends at the outline; or the title of a detail (`_DETAIL_TITLE`) further under it. `columns`: (marks, box); `notes`: the words that are not known to be
    harmless. Words nearer to another mark or another column are that one's; words that name a thing that is no column are that thing's, unless
    they stand in the mark's own line."""
    out: Dict[int, str] = {}
    if not notes or not columns:
        return out
    boxes = np.array([p["box"] for p in notes], dtype=float).reshape(-1, 4)
    ends = _Ends(lines)
    of = {id(w): i for i, (ws, _b) in enumerate(columns) for w in ws}
    mine = lambda q, w: q[0] - 1 <= w["box"][0] and w["box"][2] <= q[2] + 1 and q[1] - 1 <= w["box"][1] and w["box"][3] <= q[3] + 1      # noqa: E731
    owner = [next((id(w) for w in marks if mine(p["box"], w)), None) for p in notes]
    thing = [_names_a_thing(_KEY.sub("", _no_figures(p["text"]).upper())) or bool(_PLAN_TITLE.fullmatch(" ".join(p["text"].upper().split()))) for p in notes]
    tall = [min(b[2] - b[0], b[3] - b[1]) for b in boxes]
    # a leader from the words, each to what it ends at
    led: Dict[int, List[int]] = defaultdict(list)
    cols = np.array([b for _ws, b in columns], dtype=float).reshape(-1, 4)
    for n, p in enumerate(notes):
        if thing[n] or owner[n] is not None:
            continue
        for x, y in ends.led_to(p["box"], tall[n]):
            gap = np.maximum(np.maximum(cols[:, 0] - x, x - cols[:, 2]), np.maximum(cols[:, 1] - y, y - cols[:, 3]))
            for i in np.nonzero(gap <= 2.0)[0]:
                led[int(i)].append(n)
    for n, p in enumerate(notes):
        t = " ".join(p["text"].upper().split())
        if len(t) <= 40 and _DETAIL_TITLE.search(_SEE_DETAIL.sub(" ", t)) and not re.search(r"\b(PLAN|FLOOR|SEE|PER|REFER)\b", t):
            q = p["box"]
            i = min(range(len(columns)), key=lambda i: _box_gap(q, columns[i][1]))
            b = columns[i][1]
            if _box_gap(q, b) <= 6.0 * tall[n] and q[0] <= (b[0] + b[2]) / 2 <= q[2]:
                led[i].append(n)
    for i, (ws, box) in enumerate(columns):
        got = [n for n in range(len(notes)) if owner[n] is not None and of.get(owner[n]) == i]
        if not got:
            tied = []
            for w in ws:
                b, h = w["box"], w["h"]
                up = b[3] - b[1] > 1.2 * (b[2] - b[0]) and len(w["printed"]) > 1    # printed up the sheet
                a, c = (1, 0) if up else (0, 1)
                stack = [b]
                for q in stack:
                    for n in np.nonzero((np.maximum(boxes[:, c] - q[c + 2], q[c] - boxes[:, c + 2]) <= 1.2 * h) & (boxes[:, a] <= q[a + 2]) & (boxes[:, a + 2] >= q[a]))[0]:
                        if n not in tied and len(tied) < 4:
                            tied.append(int(n))
                            stack.append(tuple(boxes[n]))
                over = np.minimum(boxes[:, c + 2], b[c + 2]) - np.maximum(boxes[:, c], b[c])
                away = np.maximum(boxes[:, a] - b[a + 2], b[a] - boxes[:, a + 2])
                tied += [int(n) for n in np.nonzero((over >= 0.5 * h) & (away <= 5.0 * h))[0]]
            gap = np.maximum(np.maximum(boxes[:, 0] - box[2], box[0] - boxes[:, 2]), np.maximum(boxes[:, 1] - box[3], box[1] - boxes[:, 3]))
            tied += [int(n) for n in np.nonzero(gap <= 1.2 * np.array(tall))[0]]

            def nearer(n) -> bool:
                q = notes[n]["box"]
                d = min([_box_gap(q, box)] + [_box_gap(q, w["box"]) for w in ws]) - 0.5
                return any(_box_gap(q, w["box"]) < d for w in marks if of.get(id(w)) != i) or any(_box_gap(q, b) < d for j, (_ws, b) in enumerate(columns) if j != i)
            got = [n for n in dict.fromkeys(tied) if not thing[n] and owner[n] is None and not nearer(n)] + led[i]
        if got:
            out[i] = " ".join(notes[n]["text"] for n in dict.fromkeys(got))
    return out


#: words that explain a sample of a column
_EXPLAINS = re.compile(r"^[=:\- ]*((INDICATES|DENOTES|DESIGNATES|REPRESENTS|TYPICAL|TYP\.?|CONC\.?|CONCRETE|REINF\.?|REINFORCED|R\.?C\.?|NEW|EXISTING|EXIST\.?) )*"
                       r"(COLS?\.?|COLUMNS?)( (MARK|TAG|NUMBER|NO\.?|SIZE|ABOVE|BELOW|AND|&|SEE|PER|IN|SCHEDULES?|SCHED\.?|,))*[.,]?( SEE.*)?$")


def _drawn_again(s: dict, q: dict) -> bool:
    """The same outline drawn a second time: the same middle, the same sides, turned the same way."""
    a, b = s["sides"], q["sides"]
    if math.dist(_centre(s["box"]), _centre(q["box"])) > max(2.0, 0.08 * min(b)) or any(abs(x - y) > max(2.5, 0.1 * y) for x, y in zip(a, b)):
        return False
    m, n = ((v["box"][2] - v["box"][0], v["box"][3] - v["box"][1]) for v in (s, q))
    return all(abs(x - y) <= max(3.0, 0.12 * max(b)) for x, y in zip(m, n))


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
        if not d or not zs:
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
    boxes = np.array([shapes[k]["box"] for k in open_], dtype=float).reshape(-1, 4)

    def at_outline(p) -> List[int]:
        """The outlines that this point stands at."""
        gap = np.maximum(np.maximum(boxes[:, 0] - p[0], p[0] - boxes[:, 2]), np.maximum(boxes[:, 1] - p[1], p[1] - boxes[:, 3]))
        return [open_[j] for j in np.nonzero(gap <= 2.0)[0]]
    ties: List[Tuple[dict, int]] = []
    for w in left:
        b, h = w["box"], w["h"]
        got = {k for k in open_ if own(w, k) and _box_gap(b, shapes[k]["box"]) <= BESIDE_H * h}
        at = [(i, e) for i in range(len(ends)) for e in (0, 1)
              if b[0] - h <= ends[i, e, 0] <= b[2] + h and b[1] - 0.6 * h <= ends[i, e, 1] <= b[3] + 0.6 * h] if len(ends) < 4000 else \
            [(int(i), e) for e in (0, 1) for i in np.nonzero((ends[:, e, 0] >= b[0] - h) & (ends[:, e, 0] <= b[2] + h) & (ends[:, e, 1] >= b[1] - 0.6 * h)
                                                              & (ends[:, e, 1] <= b[3] + 0.6 * h))[0]]
        for i, e in at:
            if at_outline(ends[i, e]):                                 # it comes from an outline right by the mark, as a beam's line does: no leader
                continue
            p, seen = ends[i, 1 - e], {i}
            for _ in range(3):
                hit = at_outline(p)
                if hit:                                                # a wall's corner beside the column is no end of its leader
                    got |= {k for k in hit if own(w, k)}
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


def _tag_boxes(shapes, held, ours, lines, ppi, schedule, scheduled_size) -> List[Tuple[int, int]]:
    """[(box, column)] when the plain boxes round marks are the tags of the filled columns: boxes of one size, one mark in each, tied one to one
    to the filled outlines of a scheduled size by one same offset or by a leader each, none left over on either side, and every column of
    a size the schedule gives the mark in its box. Anything less, and nothing is tied."""
    if not ppi:
        return []
    boxes = [k for k, ws in held.items() if not INK.inked(shapes[k]) and not shapes[k]["hint"] and shapes[k]["shape"] == "rect" and any(w in ours for w in ws)]
    if len(boxes) < 4 or any(len(held[k]) != 1 or shapes[k]["dashed"] or shapes[k].get("gap") for k in boxes):
        return []
    a, b = (median([shapes[k]["sides"][i] for k in boxes]) for i in (0, 1))
    if any(abs(shapes[k]["sides"][0] - a) > 0.12 * a or abs(shapes[k]["sides"][1] - b) > 0.12 * b for k in boxes):
        return []
    cols = [k for k, s in enumerate(shapes) if INK.inked(s) and "patch" not in s and not s["dashed"] and scheduled_size(s)]
    if len(cols) != len(boxes) or set(cols) & set(boxes):
        return []
    mid = {k: _centre(shapes[k]["box"]) for k in boxes + cols}

    def fits(got: Dict[int, int]) -> bool:
        if len(got) != len(boxes) or len(set(got.values())) != len(cols):
            return False
        for t, k in got.items():
            mark, s = held[t][0]["mark"], shapes[k]
            if k in held and any(w["mark"] != mark for w in held[k]):
                return False
            if not any(z and _size_agrees(z, s["sides"][0] / ppi, s["sides"][1] / ppi, s["shape"]) for z in schedule["cells"].get(mark, {}).values()):
                return False
        return True
    # by one offset
    steps = Counter((round((mid[k][0] - mid[t][0]) / 6.0), round((mid[k][1] - mid[t][1]) / 6.0)) for t in boxes for k in cols
                    if math.dist(mid[k], mid[t]) <= 4.0 * b + max(shapes[k]["sides"]))
    for (i, j), _n in steps.most_common(6):
        got = {}
        for t in boxes:
            near = [k for k in cols if math.dist(mid[k], (mid[t][0] + 6.0 * i, mid[t][1] + 6.0 * j)) <= 8.0]
            if len(near) == 1:
                got[t] = near[0]
        if fits(got):
            return sorted(got.items())
    # by a leader each
    got = {}
    for t in boxes:
        q, ties = shapes[t]["box"], set()
        for x0, y0, x1, y1 in lines:
            for p, e in (((x0, y0), (x1, y1)), ((x1, y1), (x0, y0))):
                if _box_gap((*p, *p), q) <= 1.5 and _box_gap((*e, *e), q) > 1.5:
                    ties |= {k for k in cols if _box_gap((*e, *e), shapes[k]["box"]) <= 2.0}
        if len(ties) == 1:
            got[t] = ties.pop()
    return sorted(got.items()) if fits(got) else []


def _signs_in(s: dict, raw: Sequence[dict], triangles: Sequence[tuple]) -> bool:
    """A plain outline with an arrow head, or a filled dot far smaller than itself, standing in it."""
    b, a = s["box"], s["sides"][0] * s["sides"][1]
    for q in [t for t in triangles] + [r["box"] for r in raw if INK.inked(r) and r["sides"][1] <= 0.75 * s["sides"][0]]:
        if (q[2] - q[0]) * (q[3] - q[1]) <= 0.12 * a and b[0] - 1 <= q[0] and q[2] <= b[2] + 1 and b[1] - 1 <= q[1] and q[3] <= b[3] + 1 \
                and _in_shape(s, *_centre(q)):
            return True
    return False


def _on_edge(p, q, box, tol: float = 1.5) -> bool:
    """The side from p to q lies on one side of the box."""
    for i in (0, 1):
        j = 1 - i
        if any(abs(p[i] - box[e]) <= tol and abs(q[i] - box[e]) <= tol for e in (i, i + 2)) \
                and min(p[j], q[j]) >= box[j] - tol and max(p[j], q[j]) <= box[j + 2] + tol:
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


#: the words a leader's dot may be explained by, and the words that may stand with them. Closed: a tag, a size or any other word leaves the dot open
_THINGS = frozenset(("SLAB SLABS BEAM BEAMS WALL WALLS EDGE OPENING OPENINGS REBAR REBARS BARS BAR REINF REINFORCING REINFORCEMENT STEP STEPS DEPRESSION DEPRESSED DROP "
                     "RECESS CURB CURBS PAD PADS STIRRUP STIRRUPS DOWEL DOWELS JOINT JOINTS WATERSTOP EMBED EMBEDS PLATE PLATES ANCHOR ANCHORS SLEEVE SLEEVES PIPE DRAIN "
                     "RAILING STAIR STAIRS SHAFT PIT DECK FILL TOPPING INSULATION MEMBRANE TENDON TENDONS SLOPE FINISH MESH BLOCK MASONRY CMU LINTEL LEDGE HAUNCH").split())
_WITH = frozenset(("SEE TYP TYPICAL OF AT THE AND TO FOR IN ON WITH W/ PER ALL ALONG UP DN DOWN TOP BOT BOTTOM T&B EACH WAY EW E.W EF E.F ADDED ADDITIONAL ADD'L CONT "
                   "CONTINUOUS UON U.O.N UNO U.N.O NOTE NOTES DWG DWGS DRAWING DRAWINGS ARCH ARCHITECTURAL ARCH'L DETAIL DETAILS SECTION LINE FACE & T B").split())
_BAR_CALL = re.compile(r"(\(?\d+\)?-?)?#\d+(@\d+(\"|''|O\.?C\.?)*)?(T|B|T&B|EW)?")


_SAMPLE_WORDS = frozenset(("INDICATES DENOTES DESIGNATES REPRESENTS CONC CONCRETE REINFORCED R.C RC COL COLS COLUMN COLUMNS SHEAR BEARING LOAD NON-BEARING NEW EXISTING EXIST "
                           "ABOVE BELOW STEEL METAL BRICK WOOD STUD STUDS PARTITION FLOOR ROOF FOOTING FOOTINGS FTG INTERIOR EXTERIOR AREA HATCH HATCHED MARK TAG SIZE NUMBER "
                           "NO SCHEDULE SPAN DIRECTION ONE TWO C.I.P CIP PRECAST CAST-IN-PLACE REMAIN REMOVED BE THICK THK FULL HEIGHT FACADE").split())


def _names_a_thing(note: str) -> bool:
    """Every word of a leader's note is on the closed list, and one of them names a thing that is no column."""
    words = [w for w in (w.strip(".,:;()") for w in note.split()) if w]
    return any(w in _THINGS or _BAR_CALL.fullmatch(w) for w in words) and all(w in _THINGS or w in _WITH or w.isdigit() or _BAR_CALL.fullmatch(w) for w in words)


def _dots(s: dict, shapes: Sequence[dict], on: Callable[[dict], List[str]], tall: float) -> List[str]:
    """What a small filled dot is by the lines at it (`on`), and whether the sheet has a row of its like: a drafting dot is no larger than the
    sheet's lettering (`tall`), and the same dot ends other leaders or bars. One dot alone, or a larger one, may be a post."""
    got = on(s)
    if "leads_to_column" in got:
        return got
    if not got or max(s["sides"]) > tall:
        return []
    a = max(s["sides"])
    alike = 0
    for q in shapes:
        if q is not s and INK.inked(q) and abs(max(q["sides"]) - a) <= 0.12 * a and abs(min(q["sides"]) - min(s["sides"])) <= 0.12 * a and set(on(q)) & {"bar", "leader"}:
            alike += 1
            if alike >= 2:
                return got + ["dots_alike"]
    return got


def _on_a_line(s: dict, lines, words_here: Sequence[dict], shapes: Sequence[dict], marks: Sequence[str],
               ppi: Optional[float] = None) -> List[str]:
    """What a small filled dot is joined to: "bar" when a line runs through it that has a bar size ("#5@12") written along it, "leader"
    when one line and no other points at its middle, ends at it, and starts at words that name some other thing and nothing else, and at no other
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
            size = [v for v in s["sides"]]
            note = " ".join(p["text"].upper() for p in words_here if _box_gap(along or (*at, *at), p["box"]) <= 3.0 * min(p["box"][3] - p["box"][1], p["box"][2] - p["box"][0]))
            drawn = [parse_size(q) for q in note.split()]
            if _SAYS_COLUMN.search(note) or _SAYS_IN.search(note) and not _SAYS_OTHER.search(note) \
                    or ppi and any(_sizes_agree(z, [v / ppi for v in size]) for z in drawn if z):
                return ["leads_to_column"]
            return [] if not _names_a_thing(note) or any(q is not s and INK.inked(q) and _box_gap((*at, *at), q["box"]) <= 3.0 for q in shapes) else ["leader"]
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


def bar_strokes(page, words_here: Sequence[dict]) -> List[tuple]:
    """The straight strokes that are reinforcing bars: drawn with a pen by which three bars and more have a bar's size ("4-#5", "#5@12") written
    along them, and heavier than the usual line of the sheet."""
    said = [p["box"] for p in words_here if re.search(r"#\s?\d", p["text"])]
    pens: Dict[tuple, list] = defaultdict(list)
    for d in page.drawings:
        if d.get("width"):
            for it in d["items"]:
                if it[0] == "l" and math.dist(it[1], it[-1]) >= 12.0:
                    pens[(round(float(d["width"]), 2), str(d.get("layer") or ""), str(d.get("colour")))].append((*it[1], *it[-1]))
    usual = median([w for (w, _l, _c), v in pens.items() for _ in v]) if pens else 0.0
    out = []
    for (w, _layer, _colour), runs in pens.items():
        if w < 1.5 * usual or not said:
            continue
        n = 0
        for x1, y1, x2, y2 in runs:
            box = (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))
            n += any(_box_gap(box, b) <= 0.9 * min(b[3] - b[1], b[2] - b[0]) for b in said)
        if n >= max(3, 0.3 * len(runs)):                               # the pen of other lines too, by which a bar's size may stand
            out += runs
    return out


class _Layers:
    """What the names of a drawing's own layers say of a thing. A layer's name counts only when it is one of a closed list of words, every side of
    the thing is drawn on such layers, and the columns have a layer of their own: a set drawn on one layer, or with other names, says nothing
    here."""

    _ELSE = frozenset(("DIM DIMS DIMENSION DIMENSIONS ANNO LABEL LABELS TEXT TTLB GRID GRIDS COORDINATES PROPERTY REBAR REBARS SYMBOL SYMBOLS "
                       "STRESS TENDON TENDONS FOOTING FOOTINGS FTG BELOW").split())
    _COLUMN = frozenset(("COL", "COLS", "COLUMN", "COLUMNS"))

    def __init__(self, page):
        self.at: List[tuple] = []                                      # (x1, y1, x2, y2, layer) of every level or upright stroke
        self.boxes: List[tuple] = []
        for d in page.drawings:
            name = str(d.get("layer") or "")
            self.boxes.append((*d["rect"], name))
            if d.get("width") is None and not d.get("filled") or SC._lum(d.get("colour" if d.get("width") else "fill_colour")) >= 250.0:
                continue                                               # white: a patch laid under words, no line
            for it in d["items"]:
                if it[0] == "l":
                    p, q = it[1], it[-1]
                    if min(abs(p[0] - q[0]), abs(p[1] - q[1])) <= 0.7:
                        self.at.append((min(p[0], q[0]), min(p[1], q[1]), max(p[0], q[0]), max(p[1], q[1]), name))
        self.seg = np.array([s[:4] for s in self.at], dtype=float).reshape(-1, 4)
        self.rects = np.array([b[:4] for b in self.boxes], dtype=float).reshape(-1, 4)
        self._ours: Dict[tuple, set] = {}
        self.of_columns = any(set(re.split(r"[^A-Z]+", n.split("|")[-1].upper())) & self._COLUMN and not self._is_else(n) for n in {b[4] for b in self.boxes})

    @classmethod
    def _is_else(cls, name: str) -> bool:
        words = set(re.split(r"[^A-Z]+", name.split("|")[-1].upper()))
        return bool(words & cls._ELSE) and (not words & cls._COLUMN or "BELOW" in words) or {"EDGE", "SLAB"} <= words

    def _sides(self, b, own: bool = False) -> List[Dict[str, float]]:
        """For each side of a box: how much of it each layer draws. `own`: a stroke that runs on far past the side is left out."""
        out = []
        for i, at in ((0, b[0]), (1, b[1]), (0, b[2]), (1, b[3])):
            j, got = 1 - i, defaultdict(float)
            if len(self.seg):
                on = (np.abs(self.seg[:, i] - at) <= 1.6) & (np.abs(self.seg[:, i + 2] - at) <= 1.6)
                span = np.minimum(self.seg[:, j + 2], b[j + 2]) - np.maximum(self.seg[:, j], b[j])
                if own:
                    past = max(9.0, b[j + 2] - b[j])
                    on = on & (self.seg[:, j] >= b[j] - past) & (self.seg[:, j + 2] <= b[j + 2] + past)
                for k in np.nonzero(on & (span > 0.5))[0]:
                    got[self.at[k][4]] += float(span[k]) / max(b[j + 2] - b[j], 1e-6)
            out.append(got)
        return out

    def _inside(self, b) -> set:
        r = self.rects
        if not len(r):
            return set()
        k = np.nonzero((r[:, 0] >= b[0] - 1.5) & (r[:, 1] >= b[1] - 1.5) & (r[:, 2] <= b[2] + 1.5) & (r[:, 3] <= b[3] + 1.5))[0]
        return {self.boxes[i][4] for i in k}

    def names_else(self, sh: dict, columns: Sequence[tuple], others: Sequence[tuple] = ()) -> bool:
        """`columns`: the counted ones; `others`: the outlines of other things, whose sides this one may stand against."""
        ours: set = set()
        for c in columns:
            c = tuple(c)
            if c not in self._ours:
                drawn = Counter(n for side in self._sides(c) for n, v in side.items() if v >= 0.6)
                whole = {n for n, k in drawn.items() if k >= 3} or set(drawn)             # a side of it may lie on the slab's edge
                self._ours[c] = {n for n in whole if not self._is_else(n)} or whole       # and the column below may lie right under it
            ours |= self._ours[c]
        fit = lambda n: n not in ours and self._is_else(n)                                          # noqa: E731
        b = sh["box"]
        known = len(columns) >= 3 or self.of_columns
        if sh.get("layers") and not INK.inked(sh):                     # an outline drawn as one: it knows its own layer
            return known and all(fit(n) for n in sh["layers"])
        if INK.inked(sh):                                              # something filled: all the ink that is wholly its own
            held = self._inside(b)
            if not held or not all(fit(n) for n in held):
                return False
            if not sh.get("cell"):
                return known
        n, on = 0, set()
        ends = (((b[0], b[1]), (b[0], b[3])), ((b[0], b[1]), (b[2], b[1])), ((b[2], b[1]), (b[2], b[3])), ((b[0], b[3]), (b[2], b[3])))
        for (p, q), side, own in zip(ends, self._sides(b), self._sides(b, own=True)):
            if any(_on_edge(p, q, c) for c in columns):
                continue
            i = 0 if p[0] == q[0] else 1
            j, mid = 1 - i, (b[i] + b[i + 2]) / 2
            if any(v >= 0.3 and not fit(name) for name, v in own.items()) and not any(
                    min(abs(o[e] - p[i]) for e in (i, i + 2)) <= 1.5 and (o[i] + o[i + 2] - 2 * mid) * (p[i] - mid) > 0
                    and min(o[j + 2], q[j]) - max(o[j], p[j]) >= 0.5 * (q[j] - p[j]) for o in others):     # a side of its own on a layer that may be the columns'
                return False
            if sum(v for name, v in side.items() if fit(name)) >= 0.6:
                n += 1
                on |= {name for name, v in side.items() if fit(name) and v >= 0.3}
        # with no column to compare with: one thing is never drawn on two layers, so its sides are lines of different things
        return n >= 2 and (known or len(on) >= 2)


def _between(b, columns: Sequence[tuple]) -> bool:
    """Two opposite sides of this box lie on two counted columns."""
    left, top, right, low = ((b[0], b[1]), (b[0], b[3])), ((b[0], b[1]), (b[2], b[1])), ((b[2], b[1]), (b[2], b[3])), ((b[0], b[3]), (b[2], b[3]))
    on = lambda s: any(_on_edge(*s, c) for c in columns)                                             # noqa: E731
    return on(left) and on(right) or on(top) and on(low)


def _bar_side(b, bars: Sequence[tuple]) -> bool:
    """One of the sides of this box lies on a bar for most of its length."""
    for x1, y1, x2, y2 in bars:
        if abs(x1 - x2) <= 0.7 and min(abs(x1 - b[0]), abs(x1 - b[2])) <= 2.0:
            if min(max(y1, y2), b[3]) - max(min(y1, y2), b[1]) >= 0.6 * (b[3] - b[1]):
                return True
        if abs(y1 - y2) <= 0.7 and min(abs(y1 - b[1]), abs(y1 - b[3])) <= 2.0:
            if min(max(x1, x2), b[2]) - max(min(x1, x2), b[0]) >= 0.6 * (b[2] - b[0]):
                return True
    return False


def _leader_side(b, triangles: Sequence[tuple], lines) -> bool:
    """One side of this box is a line that ends on it in an arrow head: the head lies along the side, its middle on it, between the side's
    ends, and the line runs on out of the box or stops at the head. The side of a column carries no arrow head along it."""
    for t in triangles:
        c = _centre(t)
        for i in (0, 1):                                               # i: the way the side runs
            j = 1 - i
            n, thick = t[i + 2] - t[i], t[j + 2] - t[j]
            if n < 1.5 * thick or n > 12.0 or not (b[i] - 1.0 <= t[i] and t[i + 2] <= b[i + 2] + 1.0) or min(abs(c[j] - b[j]), abs(c[j] - b[j + 2])) > 0.8:
                continue
            on = (np.abs(lines[:, j] - c[j]) <= 0.4) & (np.abs(lines[:, j + 2] - c[j]) <= 0.4) if len(lines) else np.zeros(0, dtype=bool)
            lo, hi = np.minimum(lines[on, i], lines[on, i + 2]), np.maximum(lines[on, i], lines[on, i + 2])
            if ((lo <= t[i + 2] + 0.5) & (hi >= t[i] - 0.5) & (hi - lo >= 1.5 * n) & ((lo < b[i] - 6.0) | (hi > b[i + 2] + 6.0))).any():
                return True
    return False


def _wall_run(sh: dict, shapes: Sequence[dict], walls: Sequence[tuple]) -> float:
    """How long the straight run of pieces is that this one is a length of: the same thickness, the same middle line, end to end, and filled
    alike."""
    b = sh["box"]
    i = 0 if b[2] - b[0] >= b[3] - b[1] else 1                         # the way it runs; a wall's crossed piece may be short, so both are tried
    best = 0.0
    alike = [q["box"] for q in shapes if q is not sh and q["shape"] == "rect" and INK.inked(q) == INK.inked(sh) and INK.fill_class(q) == INK.fill_class(sh)]
    # a thing is no evidence about itself: a piece of ink that it is a part of says nothing of how thick the strip beside it is
    walls = [q for q in walls if not _over(q, b)]
    for i in (i, 1 - i):
        j = 1 - i
        run = [q for q in alike + list(walls) if abs(q[j] - b[j]) <= 1.5 and abs(q[j + 2] - b[j + 2]) <= 1.5]
        lo, hi, more = b[i], b[i + 2], True
        while more:
            more = False
            for q in run:
                if q[i] < lo - 1.0 and q[i + 2] >= lo - 1.5:
                    lo, more = q[i], True
                if q[i + 2] > hi + 1.0 and q[i] <= hi + 1.5:
                    hi, more = q[i + 2], True
        if hi - lo > (b[i + 2] - b[i]) + 1.0:
            best = max(best, hi - lo)
    return best


def _no_end(b, walls: Sequence[tuple], lines) -> bool:
    """A length of a wall that only a line of something else cuts off: the wall's own ink goes on past this end at the same thickness, and every
    stroke along the end runs on past both sides of the wall. An outline's own end stops at its corners."""
    if not len(lines):
        return False
    for i in (0, 1):
        j, thick = 1 - i, b[3 - i] - b[1 - i]
        for end, way in ((b[i], -1), (b[i + 2], 1)):
            past = end + way * 0.5 * thick
            if not any(abs(q[j] - b[j]) <= 1.5 and abs(q[j + 2] - b[j + 2]) <= 1.5 and q[i] <= min(past, end + 1.5) and q[i + 2] >= max(past, end - 1.5)
                       for q in walls):
                continue
            lo, hi = np.minimum(lines[:, j], lines[:, j + 2]), np.maximum(lines[:, j], lines[:, j + 2])
            on = (np.abs(lines[:, i] - end) <= 1.5) & (np.abs(lines[:, i + 2] - end) <= 1.5) & (np.minimum(hi, b[j + 2]) - np.maximum(lo, b[j]) >= 0.25 * thick)
            if on.any() and (lo[on] <= b[j] - 0.5 * thick).all() and (hi[on] >= b[j + 2] + 0.5 * thick).all():
                return True
    return False


def _goes_under(b, c, lines) -> bool:
    """Both long sides of this box that run into a counted column come out again on the column's far side."""
    if not len(lines):
        return False
    for i in (0, 1):                                                   # i: the way the sides run
        j = 1 - i
        if not (c[j] - 1.0 <= b[j + 2] and b[j] <= c[j + 2] + 1.0):
            continue
        far = c[i + 2] if abs(b[i + 2] - c[i]) <= 1.5 else c[i] if abs(b[i] - c[i + 2]) <= 1.5 else None
        if far is None:
            continue
        way = 1.0 if far == c[i + 2] else -1.0
        got = 0
        for side in (b[j], b[j + 2]):
            if not c[j] - 0.5 <= side <= c[j + 2] + 0.5:
                continue
            on = (np.abs(lines[:, j] - side) <= 0.7) & (np.abs(lines[:, j + 2] - side) <= 0.7)
            near = np.minimum(way * (lines[:, i] - far), way * (lines[:, i + 2] - far))
            end = np.maximum(way * (lines[:, i] - far), way * (lines[:, i + 2] - far))
            got += bool((on & (np.abs(near) <= 1.5) & (end >= 0.8) & (end <= 60.0)).any())
        if got == 2:
            return True
    return False


def _step_sign(b, page, lines) -> bool:
    """Every short stroke in the box starts on a line and ends free, all of them alike long: strokes along one side of an edge. The hatch of a
    column runs from side to side of it, or stands free of any line at both its ends."""
    if not len(lines):
        return False
    short = []
    for d in page.drawings:
        q = d["rect"]
        if q[0] >= b[0] - 1 and q[1] >= b[1] - 1 and q[2] <= b[2] + 1 and q[3] <= b[3] + 1:
            for it in d["items"]:
                if it[0] == "l" and min(abs(it[1][0] - it[-1][0]), abs(it[1][1] - it[-1][1])) >= 1.0:
                    short.append((it[1], it[-1]))
    if len(short) < 6:
        return False
    n = [math.dist(p, q) for p, q in short]
    if max(n) > 1.3 * min(n) and sum(v < 0.75 * max(n) for v in n) > 0.25 * len(n):
        return False
    d = lines[:, 2:] - lines[:, :2]
    straight = np.minimum(np.abs(d[:, 0]), np.abs(d[:, 1])) <= 0.5
    edge = lines[straight & (np.hypot(d[:, 0], d[:, 1]) >= 1.2 * max(n))]
    if not len(edge):
        return False
    lo, hi = np.minimum(edge[:, :2], edge[:, 2:]), np.maximum(edge[:, :2], edge[:, 2:])

    def on(p) -> bool:
        return bool((np.hypot(*np.maximum(np.maximum(lo - p, np.array(p) - hi), 0.0).T) <= 0.8).any())
    return sum(on(p) != on(q) for p, q in short) >= 0.8 * len(short)


def _pointers(shapes: Sequence[dict], page) -> set:
    """The filled corners round a section bubble: a plain circle with a sheet's number in it."""
    said = [((x0 + x1) / 2, (top + bot) / 2) for t, x0, top, x1, bot, _d in page.directed_word_boxes if sheet_ref(t)]
    bubbles = [s for s in shapes if s["shape"] == "round" and any(_in_shape(s, x, y) and y > _centre(s["box"])[1] for x, y in said)]
    out = set()
    for k, s in enumerate(shapes):
        if not (s.get("filled") or s["dark"]):
            continue
        # a pointer is the corner that a circle leaves of a square or a triangle: it fills little of its own box, and a column fills it
        q, full = s["polygon"], max((s["box"][2] - s["box"][0]) * (s["box"][3] - s["box"][1]), 1e-6)
        if "patch" not in s and abs(sum(q[i - 1][0] * q[i][1] - q[i][0] * q[i - 1][1] for i in range(len(q)))) / 2.0 > 0.7 * full:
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
    second, again, past = set(views.copies), set(views.again), set(views.past)
    keep = []
    for i, c in enumerate(plan["columns"]):
        k = views.at[i]
        title = views.titles.get(k)
        x, y = c["at"]
        over = next((t for t, b in views.under if -20 <= b[1] - y <= 200 and b[0] - 130 <= x <= b[2] + 130), None)
        sample = any(0 <= y - b[3] <= 110 and b[0] - 90 <= x <= b[2] + 90 for b in samples)
        q = c["box"]
        said = any(0 <= b[0] - q[2] <= 60 and b[1] - 6 <= y <= b[3] + 6 for b in explained)
        if k in own and i not in second and i not in again and i not in past and not sample and not over and not said:
            keep.append(dict(c, view=k) if several else c)
            continue
        why = ("the same marks stand in the same arrangement elsewhere on the sheet: a second print of the floor" if i in second else
               f"{c['mark']} is drawn twice where each mark names one place: one of the two may be a drawing of the other" if i in again else
               "stands beyond the last labelled grid line with no slab edge round it: another drawing may begin there" if i in past and k in own else
               "stands right under the heading of a legend or key: a sample, or a column" if sample and k in own else
               "has words beside it that explain a column, as a sample in a legend has" if said and k in own else
               f"stands right over the title {over}, which names another plan" if over and k in own else
               views.alone[i] if i in views.alone else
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
            if norm_mark(u) not in marks and any(u != m and u.startswith(m) for m in lettered):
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
    """The schedule has this mark under the floor and not from it upwards. Nothing ends where a size of the mark stands at a floor that was not read."""
    row = schedule["cells"].get(mark, {})
    if any(g["mark"] == mark and g.get("level") is None for g in schedule["gaps"]):
        return False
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
    second = False
    for n in plan["named"]:
        facts = [f for f in n["facts"] if scale["held"] or f not in SCALED_FACTS]
        if n.get("empty") and plan.get("set_solid") and not n.get("speaks"):
            facts.append("unfilled")
        # the number in a cell of a table or of the title block names no column
        if n.get("k") is not None and n.get("mark") and not n.get("solid") and not set(facts) & {"elsewhere", "title_block", "in_table", "other_table"} \
                and ends_at(schedule, n["mark"], level):
            facts.append("schedule_ends")
        if n.get("speaks"):
            facts = []
        second = second or bool(n.get("second")) and not CERT.excluded(facts)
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
            if any(c["mark"] == m for c in plan["columns"]):           # its mark is counted, and the number is at no outline
                continue
            named.append({"kind": "number_not_taken_as_mark", "mark": m, "at": ws[0]["at"], "facts": ws[0]["facts"],
                          "why": f"the number {ws[0]['printed']!r} is printed {n} time{'s' if n > 1 else ''}, "
                                 f"{CERT.words(ws[0]['facts'])}: not taken as a column mark"})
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
        elif r.get("ends_here") and c.get("box") and any(q is not c and q["mark"] != c["mark"] and q.get("box") and INK._in_box(q["box"], c["box"], 1.0)
                                                         and q.get("drawn_in") and c.get("drawn_in") and q["drawn_in"][1] < 0.8 * c["drawn_in"][1]
                                                         for q in plan["columns"]):
            z = schedule["cells"].get(c["mark"], {}).get(stories_at(schedule, level)[0])       # the outline is another column's too: its size is not this one's
            named.append({"kind": "ends_here", "mark": c["mark"], "at": c["at"], "facts": ["schedule_ends", "holds"],
                          "size": size_text(z) + " by the schedule" if z else "size not read",
                          "why": f"the schedule ends {c['mark']} below the {the_floor(level)}, and the outline its mark stands in holds another column"})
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
            if ends_at(schedule, m, level):                            # the schedule stops it below and the plan shows no such mark: they agree
                ended.append(m)
                continue
            it = _at_its_place(plan, under, schedule, level, m)
            if it:
                named.append({"kind": "scheduled_not_found" if must else "scheduled_one_side_not_found", "mark": m, "at": it["at"], "facts": facts,
                              "size": it.get("size"), "why": f"no mark could be read at the outline that stands where the floor below has {m}: it may be {m}"})
                continue
            named.append({"kind": "scheduled_not_found" if must else "scheduled_one_side_not_found", "mark": m, "at": None, "facts": facts,
                          "why": f"the schedule has {m} {'under and over' if must else 'under or over'} "
                                 f"the {the_floor(level)} and no confirmed outline carries it on the plan"})
    # an outline with no answer may still be one of these: it keeps the floor open by itself, under its own proof
    for m in ended:
        named.append({"kind": "scheduled_one_side_not_found", "mark": m, "at": None, "ends": True, "facts": ["schedule_ends", "not_shown"] +
                      (["drawn_broken_here"] if m in seen_below else []),
                      "why": f"the schedule ends {m} below the {the_floor(level)} and the plan does not show it"})
    if not plan["ppi"] and confirmed:
        named.append({"kind": "sizes_not_checked", "mark": None, "at": None, "why": scale["said"] + ", sizes not checked"
                      if "sizes" not in scale["said"] else "no scale on this sheet, sizes not checked"})
    gaps = [g for g in schedule["gaps"] if g.get("level") is None]
    for n in named:
        n["open"] = CERT.is_open(n)
    open_ = [n for n in named if n["open"]]
    off = [n for n in open_ if n["kind"] in SCHEDULE_KINDS]
    odd = [n for n in open_ if n["kind"] not in SCHEDULE_KINDS + ("sizes_not_checked",)]
    lost = [q for q in plan.get("ledger") or [] if q["what"] == "outline" and (q["state"] not in ("counted", "named", "part") or
                                                                               q["state"] == "part" and q["why"] not in (_PART_OF, _TAG_OF))]
    at_floor = sorted({m for m in schedule["marks"] if above is not None and above in schedule["cells"].get(m, {})}, key=_natural)
    found = {c["mark"] for c in confirmed}
    if found != set(at_floor) and not off:
        off = [{"mark": m} for m in sorted(found ^ set(at_floor), key=_natural)]
    one = list(plan["one"]) + (["outlines of a column's size stand in more than one drawing on this sheet"] if second else [])
    cert = [
        CERT.proof(CERT.ONE_DRAWING, not one, "; ".join(one) or
                   (f"all {len(confirmed)} stand in the one plan drawn on the sheet" if confirmed else "the sheet draws one plan")),
        CERT.proof(CERT.NOTHING_LEFT_OUT, not odd and not lost and not plan.get("pasted"),
                   "; ".join(([_count_words(odd)] if odd else []) + ([f"{len(lost)} outlines with no answer"] if lost else []) + list(plan.get("pasted") or [])[:3])
                   if odd or lost or plan.get("pasted") else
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
            "columns": confirmed, "named": named, "left_out": _grouped(left) + _long_walls(plan) + _unseen(plan), "certificate": cert}


def _long_walls(plan: dict) -> List[dict]:
    """The ink longer than a column can be, with its places, so that nothing filled goes unsaid. It is called concrete only where the ink fills
    the piece's own area and the piece stands in the slab; anything else is said as what was measured."""
    by: Dict[tuple, list] = defaultdict(list)
    for x, y, w, h, way, inside in plan.get("walls") or []:
        size = f"{min(w, h) / plan['ppi']:.0f}x{max(w, h) / plan['ppi']:.0f} in over all" if plan.get("ppi") else None
        off = ", outside the plan" if inside is False else ""
        longer = f"longer than {INK.LONG_MAX_IN / 12:g} ft"
        why = (f"{longer}, as a wall is" if way == "body" and inside else f"a dark strip {longer}{off}" if way == "body" else
               f"a speckled area {longer}{off}" if way == "area" else f"dark ink {longer} over all, with open spaces in it{off}")
        by[why, size, way == "body" and bool(inside)].append([x, y])
    return [{"why": why, "size": z, "n": len(at), "at": at[:PLACES_KEPT], "solid": True, "walls": wall, **({} if wall else {"ink": True})}
            for (why, z, wall), at in sorted(by.items(), key=lambda t: str(t[0]))]


def _unseen(plan: dict) -> List[dict]:
    """What the file holds at a column's size and the print does not show: under a white patch, white on white, or cut off."""
    ppi, by = plan.get("ppi"), defaultdict(dict)
    for b in plan.get("hidden") or ():
        w, h = sorted((b[2] - b[0], b[3] - b[1]))
        if ppi and (w < INK.SIDE_MIN_IN * ppi or h > INK.LONG_MAX_IN * ppi) or not ppi and (w < PLAN_MIN_PT or h > INK.INKED_MAX_PT):
            continue
        by[f"about {round(w / ppi)}x{round(h / ppi)} in" if ppi else None][round((b[0] + b[2]) / 2), round((b[1] + b[3]) / 2)] = True
    return [{"why": "it cannot be seen on the print", "size": z, "n": len(at), "at": [list(p) for p in at][:PLACES_KEPT], "solid": False, "unseen": True}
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


def takes_sheet(page: dict) -> bool:
    """A sheet read_set may open: every structural sheet (any of them may print the schedule or hold a plan), and an architect's
    sheet titled for a floor (_architect_of)."""
    return K.is_discipline(page, "S") or bool(K.is_discipline(page, "A") and levels_of(page.get("sheet_title")))


def read_set(pages: Sequence[dict], open_page: Callable[[dict], Any], tick: Optional[Callable[[int, int], None]] = None) -> Optional[Dict[str, Any]]:
    """The column schedule and every floor's columns of one set, or None when no sheet claims to print a column schedule.
    `pages`/`open_page` are plan_structural.run_track's contract. Floors come from sheet TITLES only; a typical plan counts once
    per floor it names. A sheet that fails to read is named and never takes the others with it.
    `tick(sheets read, sheets in all)` after each one."""
    struct = [p for p in pages if K.is_discipline(p, "S")]
    found, unread = [], []
    on_sheet: Dict[tuple, dict] = {}
    wall_marks: set = set()
    other_marks: set = set()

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
                walls_, others_ = marks_of_tables(pg)
                wall_marks.update(walls_)
                other_marks.update(others_)
                g = read_schedule(pg)
                return g, not g and claims_schedule(pg, title) and (_may_hold_a_schedule(pg) or None)
            got, claims = opened(p, look)
        except FATAL:                                                    # no file, no memory: not this sheet's fault
            raise
        except Exception:                                                # noqa: BLE001 - said below, never silent
            log.exception("columns by mark: the schedule search failed on %s", sn)
            got, claims = None, True
        if got:
            found.append((sn, got))
            on_sheet[_key(p)] = got
        elif claims or claims is None:
            unread.append({"sheet": sn, "title": title, "empty": claims is None})
    schedule = merge_schedules(found, building_levels(pages) + [lv for p in struct for lv in levels_of(p.get("sheet_title"))])
    # the notes that go with a schedule are no second one where the schedule itself was read
    unread = [{k: v for k, v in u.items() if k != "empty"} for u in unread if not (schedule and u["empty"])]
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
    plainly = {lv for p in struct for lv in K.floors_of(_whole_words(p.get("sheet_title")))}
    for p in struct:
        sn, title = p.get("sheet_number"), p.get("sheet_title")
        levels, read_as = levels_of(title), plain_title(title)
        if not K.floors_of(_whole_words(title)) and set(levels) & plainly:   # beside the floor's own plan it is a second sheet of it
            levels, read_as = (), title
        why = K.not_whole_why(sn, read_as) or K.other_purpose_why(sn, read_as)
        if not (levels and not why and "DETAIL" not in str(title or "").upper()):
            skipped.append({"sheet": sn, "title": title, "why": why or (f"the title {title!r} names no floor to count" if not levels else
                                                                                  "its title names details beside the plan, so which of its drawings "
                                                                                  "is the floor's plan is not proven"),
                            "levels": list(levels), "open": False})
            skipped_pages.append(p)
            continue
        for lv in levels:
            claims_[lv].append(p)
    plans: Dict[tuple, Any] = {}
    reads: List[tuple] = []
    refs = frozenset(r for r in (sheet_ref(p.get("sheet_number")) for p in pages) if r)

    def plan_of(p, forms: Sequence[dict] = ()) -> Optional[dict]:
        """The sheet's reading, or None when it failed (said where it is used)."""
        k = _key(p)
        if k not in plans:
            t = on_sheet.get(k) or {}
            try:
                plans[k] = opened(p, lambda pg: read_plan(
                    pg, schedule, refs=refs, tables=t.get("tables", ()), proven=t.get("proven", True), heads=t.get("heads", ()),
                    levels=levels_of(p.get("sheet_title")), title=p.get("sheet_title"), forms=forms, wall_marks=walls, number=p.get("sheet_number"),
                    other_marks=frozenset(other_marks - set(schedule["marks"]))))
            except FATAL:                                                    # no file, no memory: not this sheet's fault
                raise
            except Exception:                                            # noqa: BLE001 - said below, never silent
                log.exception("columns by mark: %s could not be read", p.get("sheet_number"))
                plans[k] = None
            reads.append(k)
            if tick:
                own = {_key(q) for ps in claims_.values() for q in ps} | {_key(q) for q in skipped_pages} | {k}
                tick(len(reads), len(reads) + len(own - set(plans)))
        return plans[k]

    filled: Dict[tuple, Optional[int]] = {}

    def filled_marks(p) -> Optional[int]:
        """How many filled outlines of this sheet have a mark of the schedule in them or beside them, at the most; None when it could not be read."""
        k = _key(p)
        if k not in filled:
            try:
                filled[k] = opened(p, lambda pg: _filled_marks(pg, schedule, refs))
            except FATAL:                                                    # no file, no memory: not this sheet's fault
                raise
            except Exception:                                            # noqa: BLE001 - its whole reading says why
                filled[k] = None
        return filled[k]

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
        named_sheet = _goes_on(got, p, lv, struct, plan_of)
        if named_sheet:
            _withdraw(res, CERT.ONE_DRAWING, named_sheet)
        others = [x for x in levels_of(p.get("sheet_title")) if x != lv]
        if others and not got["views"]:
            res["typical"] = sorted([lv] + others, key=_level_rank)
        if res["count"] is not None:
            res["architect"] = _architect_of(pages, p, lv, res, plan_of, filled_marks)
        floors[lv] = res
        sheets[_key(p)] = got
    # a sheet that could be a plan and was not read, by the floor its title names (else it stands for the set)
    for u in skipped:
        for lv in u["levels"] if u["open"] else ():
            f = floors.setdefault(lv, dict(_bare(lv, "", "unread_sheet"), named=[]))
            if f["count"] is None and u["sheet"] not in str(f["sheet"] or "").split(", "):       # the sheet nobody read is named
                f["sheet"] = ", ".join(x for x in (f["sheet"], u["sheet"]) if x)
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


#: a schedule of something that is no column, by its heading: the whole heading, not a sentence that speaks of one
_OF_WALLS = re.compile(r"^(?:[A-Z.]+ ){0,3}WALLS? (?:REINF[A-Z.]* )?SCHED(?:ULES?|\.)?$")
_OF_OTHERS = re.compile(r"^(?:[A-Z.]+ ){0,3}(?:BEAMS?|GIRDERS?|JOISTS?|FOOTINGS?|FTGS?|PADS?|LINTELS?|DOORS?|WINDOWS?|SLABS?|STRAPS?) (?:REINF[A-Z.]* )?SCHED(?:ULES?|\.)?$")


def marks_of_tables(page) -> Tuple[set, set]:
    """(the marks of a wall schedule printed on this page, those of its beam, footing, lintel, door schedules). A wall's mark (SW, W, FW) on
    the page of a wall schedule is one of its marks; any other is one only where it stands under the schedule's own heading in one column with
    the first mark, or beside it in one line. None where no heading says so."""
    walls, others = set(), set()
    marks = [(norm_mark(u), b[1], (b[2] + b[4]) / 2, b[4] - b[2]) for b in page.directed_word_boxes for u in (str(b[0]).strip(":,().").upper(),)
             if _MARK.match(u) and not u[0].isdigit()]
    for p in phrases(page):
        text, box = p["text"].upper().strip(" :."), p["box"]
        wall = _OF_WALLS.match(text)
        if not (wall or _OF_OTHERS.match(text)) or re.search(r"\b(COL(UMN)?S?|PIERS?|POSTS?|SEE|PER|REFER|TO|ON|FOR)\b", text):
            continue
        if wall:
            walls.update(m[0] for m in marks if is_wall_mark(m[0]))
        h = max(box[3] - box[1], 6.0)
        under = [m for m in marks if box[3] <= m[2] <= box[3] + 700.0 and box[0] - 40 * h <= m[1] <= box[2] + 40 * h]
        if not under:
            continue
        first = min(under, key=lambda m: m[2])
        own = [m for m in under if abs(m[1] - first[1]) <= 1.5 * first[3] or abs(m[2] - first[2]) <= 0.5 * first[3]]
        if len(own) >= 2:
            (walls if wall else others).update(m[0] for m in own)
    return walls, others


def _withdraw(floor: dict, name: str, why: str) -> None:
    """One proof of a floor's certificate taken back; a reason it already lacks stays said."""
    floor["certificate"] = [CERT.proof(name, False, why if p["held"] else f"{p['said']}; {why}") if p["proof"] == name else p for p in floor["certificate"]]


def _goes_on(plan: dict, page_row: dict, level: str, struct: Sequence[dict], plan_of) -> Optional[str]:
    """Why another structural sheet named by the words on a plan may hold a part of this floor: it is not in the set, could not be read, or
    is not shown to be something else (a section, details, notes, a schedule, or the plan of another floor)."""
    own = _whole_ref(page_row.get("sheet_number"))
    letters = own.split("-")[0]
    by = {_whole_ref(q.get("sheet_number")) or str(q.get("sheet_number")): q for q in struct}
    for ref, text in plan.get("points") or []:
        whole, text = text, text[:60]
        ref = f"{letters}-{ref[1:]}" if ref.startswith("#") else ref
        if ref == own or ref.split("-")[0] != letters:
            continue
        q = by.get(ref)
        if q is None:
            # what the words name it for holds no part of a floor: "SEE S-001 FOR GENERAL NOTES"
            if whole and _FOR_NOTES.search(whole.upper()) and len(_sheet_like(page_row.get("sheet_number")).findall(whole.upper())) == 1:
                continue
            return f"the plan says {text!r}, and {ref} is not in the set"
        there = plan_of(q)
        if there is None or not there["drawn_things"] or len(there["words"]) < 5:
            return f"the plan says {text!r}, and {ref} could not be read"
        lv = levels_of(q.get("sheet_title"))
        if level in lv:
            return f"the plan says {text!r}, and {ref} is titled for this floor too"
        if not lv and K.role_of(q) not in ("notes", "details", "sections", "schedule", "wall_elevations"):
            return f"the plan says {text!r}, and {ref} ({q.get('sheet_title')!r}) is not shown to be something else than a part of this floor"
    return None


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


def _filled_marks(page, schedule: dict, refs: frozenset) -> int:
    """How many marks of the schedule have a filled outline of their own size, all at one scale, round them, beside them or on a leader."""
    page = SHOWN.only(page)
    ours, _other, _alias = plan_word_marks(page, schedule["marks"], refs)
    of = {m: {z for z in row.values() if z} for m, row in schedule["cells"].items()}
    ours = [w for w in ours if any(of.get(m) for m in w.get("marks") or [w["mark"]])]
    if not ours:
        return 0
    shapes = [s for s in INK.raw_shapes(INK.Ink(page)) if INK.inked(s)]
    if not shapes:
        return 0
    boxes = np.array([s["box"] for s in shapes], dtype=float)
    ends = _Ends([(*it[1], *it[2]) for d in page.drawings for it in d["items"] if it[0] == "l" and 3.0 <= math.dist(it[1], it[2]) <= 200.0])

    def close(b, reach: float) -> List[dict]:
        gap = np.hypot(np.maximum(np.maximum(boxes[:, 0] - b[2], b[0] - boxes[:, 2]), 0.0), np.maximum(np.maximum(boxes[:, 1] - b[3], b[1] - boxes[:, 3]), 0.0))
        return [shapes[int(i)] for i in np.nonzero(gap <= reach)[0]]
    scales: List[Tuple[float, int]] = []
    for n, w in enumerate(ours):
        near = close(w["box"], BESIDE_H * w["h"]) + [s for p in ends.led_to(w["box"], w["h"]) for s in close((*p, *p), 2.0)]
        for z in {z for m in w.get("marks") or [w["mark"]] for z in of.get(m, ())}:
            for s in near:
                a, b = s["sides"][0] / z[1], s["sides"][1] / z[-1]
                if max(a, b) <= 1.25 * min(a, b) and PLAN_PPI[0] <= a <= PLAN_PPI[1]:
                    scales.append((math.sqrt(a * b), n))
    return max([len({n for v, n in scales if v0 <= v <= 1.1 * v0}) for v0 in sorted({v for v, _n in scales})] or [0])


def _architect_of(pages, p, lv, res, plan_of, filled_marks) -> dict:
    """This floor's count against the architect's plan of it, or why there is no comparing them."""
    own = [q for q in pages if K.is_discipline(q, "A") and lv in levels_of(q.get("sheet_title"))]
    base = "BULKHEAD" if lv in _ABOVE_ROOF else lv
    a, why = K.plan_for(own, "A", base)
    if a:
        n = filled_marks(a)                                            # looked at first: a sheet with nothing to compare is not read whole
        if n is not None and not 2 * res["count"] <= 3 * n <= 4 * res["count"]:
            return {"compared": False, "why": f"{a.get('sheet_number')} was not compared: "
                    + (f"{n} of the schedule's marks stand at a filled outline of their size on it, against {res['count']} columns here: which of them are columns is not settled"
                       if n else "it shows no filled column of its size carrying a mark of the schedule")}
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
    outlines = [(SC._poly_box(e["polygon"]), e) for e in elements if e.get("element") == "column" and same(e)]
    # the floors this sheet's own title names, in this module's words: an elevator bulkhead is its own level
    own = levels_of(page_row.get("sheet_title"))
    known = K.floors_of(page_row.get("sheet_title"))
    as_level = {known[0]: own[0]} if len(own) == len(known) == 1 and own != known else {}
    views = plan.get("views") or {}
    for c, box in zip(plan["columns"], boxes):
        was = next((e for b, e in outlines if all(abs(b[i] - box[i]) <= 2.0 for i in range(4))), None)
        # its measured sides: the comparison with the architect's plan takes the scale of the sheet from them
        sides = {k: (was.get("attrs") or {}).get(k) for k in ("thickness_in", "length_in")} if was else \
            dict(zip(("thickness_in", "length_in"), sorted(c["drawn_in"]))) if c.get("drawn_in") else {}
        ev = {"mark_is": c["by"], "printed": c["printed"], "column_by_mark": {k: v for k, v in c.items() if k not in ("k", "view", "box", "witness", "fill")},
              "schedule": colset["schedule"]["sheets"]}
        if as_level:
            ev["level_is"] = as_level
        if views:
            ev["only_levels"] = [lv for lv, i in views.items() if i == c.get("view")]
        out.append({"element": "column", "polygon": c["polygon"], "tag": c["mark"],
                    "attrs": {"system": "concrete_column", "material": "concrete", "mark": c["mark"], "drawn_as": "at_level", "shape": c["shape"],
                              "drawn_in": c["drawn_in"], "size_from": "column schedule", **{k: v for k, v in sides.items() if v}},
                    "evidence": ev, **({"outline": was} if was else {})})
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


def outline_on(element: dict, level: str) -> Optional[dict]:
    """The drawn outline of a column by mark whose mark this floor contradicts: it is in no count, and it still stands on the
    drawing, so what runs into it is looked at. None where no outline was read, or it stands on another floor's drawing."""
    only = (element.get("evidence") or {}).get("only_levels")
    return None if only is not None and level not in only else element.get("outline")


__all__ = ["read_schedule", "read_plan", "takes_sheet", "read_set", "report", "merge", "for_floor", "outline_on", "floor_result", "resolve", "parse_size",
           "floor_label", "norm_mark", "levels_of"]
