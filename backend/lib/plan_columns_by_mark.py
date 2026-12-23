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
_DEFERRED = re.compile(r"\b(SEE\s*(PLAN|DWG|DETAIL|ARCH|NOTE)|VARIES|VAR\.|TBD|T\.B\.D)")


# ══════════════════════════════════════════════════════════════════════════
# text
# ══════════════════════════════════════════════════════════════════════════

def norm_mark(t: str) -> str:
    """"C-01" -> "C1", "01" -> "1": the separator and leading zeros are not part of a mark."""
    m = re.match(r"^([A-Z]*)-?0*(\d+)([A-Z]?)$", t.upper().strip())
    return (m.group(1) + m.group(2) + m.group(3)) if m else t.upper().strip()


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
        got = _read_oriented(boxes, vr if flip else hr, flip)
        if got and (best is None or got["score"] > best["score"]):
            best = got
    return best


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
    for k, i in col_of.items():
        text, b = sizes[k]
        x, y = _centre(b)
        size = parse_size(text)
        top, bot = cell_extent(k)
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
    return {"marks": marks, "levels": levels, "cells": {m: dict(cells.get(m, {})) for m in marks}, "gaps": gaps,
            "score": (score[0], len(levels)), "labels_on_lines": on_lines, "transposed": flip}


def _natural(m: str):
    g = re.match(r"^([A-Z]*)(\d+)([A-Z]?)$", m)
    return (g.group(1), int(g.group(2)), g.group(3)) if g else (m, 0, "")


def _level_rank(level: str) -> float:
    fixed = {"FOUNDATION": -3, "SUB_CELLAR": -2, "CELLAR": -1, "BASEMENT": -1, "ROOF": 100, "BULKHEAD": 101,
             "BULKHEAD_ROOF": 102, "ELEVATOR_BULKHEAD": 103}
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
                                "dark": False, "filled": False, "hint": False, "dashed": False, "texture": 0}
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
        s["dashed"] = any(all(abs(b[k] - r[k]) <= 1.5 for k in range(4)) for r in dashed)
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


def read_plan(page, schedule: dict, *, dashed: Optional[Sequence[tuple]] = None,
              refs: frozenset = frozenset()) -> Dict[str, Any]:
    """Columns of one plan by mark. {"columns": [...], "named": [...], "ppi", "alias"}; floor-independent."""
    ppi = sheet_scale(page)
    from lib import plan_cells as pc
    from lib import plan_sheet as PS
    segments = PS.display_segments(page)
    edge = pc.title_block_edge(segments, page.width, page.height)
    ours, other, alias = plan_word_marks(page, schedule["marks"], refs)
    ours = [w for w in ours if _centre(w["box"])[0] < edge]
    other = [w for w in other if _centre(w["box"])[0] < edge]
    shapes = column_shapes(page, ppi, _dashed_rects(page) if dashed is None else dashed)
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

    def name(kind, why, at, mark=None):
        named.append({"kind": kind, "mark": mark, "at": [round(at[0], 1), round(at[1], 1)], "why": why})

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
        inner = [k for k, s in enumerate(shapes[:drawn_closed]) if _in_shape(s, x, y)] \
            or [k for k, s in enumerate(shapes) if k >= drawn_closed and _in_shape(s, x, y)]
        if inner:
            k = min(inner, key=lambda k: shapes[k]["sides"][0] * shapes[k]["sides"][1])
            sh = shapes[k]
            evidence = sh["texture"] >= SC.SPECKLE_MIN or sh["dark"] or sh.get("filled") or sh["hint"]
            if not w["in_text"] or evidence and not any(not x["in_text"] for x in held[k]):
                held[k].append(w)
            continue
        box = _segment_box(segs_h, segs_v, x, y, ppi, w["box"])
        if box is not None and box["box"][2] - box["box"][0] >= w["box"][2] - w["box"][0]:
            dup = next((k for k, s in enumerate(shapes) if all(abs(s["box"][i] - box["box"][i]) <= 1.5 for i in range(4))), None)
            if dup is None:
                shapes.append(box)
                dup = len(shapes) - 1
            if not w["in_text"]:
                held[dup].append(w)
            continue
        if not w["in_text"]:
            free.append(w)
    # ── 2. the mark beside one ──
    pairs = []
    for i, w in enumerate(free):
        for k, s in enumerate(shapes):
            if k not in held and (s["texture"] >= SC.SPECKLE_MIN or s["dark"] or s.get("filled") or s["hint"]):
                g = _box_gap(w["box"], s["box"])
                if g <= BESIDE_H * w["h"]:
                    pairs.append((g, i, k))
    used_w, beside = set(), {}
    for g, i, k in sorted(pairs):
        if i not in used_w and k not in beside:
            beside[k] = i
            used_w.add(i)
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
            # a mark that is not in the schedule, standing in something drawn as a column
            w = ws[0]
            if s["texture"] >= SC.SPECKLE_MIN or s["dark"] or s["hint"]:
                if not is_wall_mark(w["mark"]):
                    name("mark_not_in_schedule", f"{w['printed']!r} stands in a column-shaped outline and is not in the column "
                                                 "schedule", (cx, cy), w["mark"])
            continue
        w = min(known, key=lambda w: math.dist(_centre(w["box"]), (cx, cy)))
        if len({x["mark"] for x in known}) > 1:
            name("two_marks", "one outline holds " + " and ".join(sorted({x["mark"] for x in known})), (cx, cy), w["mark"])
            continue
        walls = [o for o in other if is_wall_mark(o["mark"]) and _in_shape(s, *_centre(o["box"]))]
        if walls:
            name("shear_wall", f"the outline is marked {walls[0]['printed']} too: a wall, not a column", (cx, cy), w["mark"])
            continue
        if s["shape"] == "round":
            if not _has_round(schedule, w["mark"]) or _leader_out(diag, s):
                name("bubble", "a mark in a circle and the schedule gives this column no round size there: a grid, detail or view "
                               "bubble, not counted", (cx, cy), w["mark"])
                continue
        col = {"mark": w["mark"], "printed": w["printed"], "polygon": s["polygon"], "shape": s["shape"], "by": by,
               "at": [round(cx, 1), round(cy, 1)], "h": w["h"], "solid": s["dark"] or s.get("filled", False),
               "drawn_in": ([round(s["sides"][0] / ppi, 1), round(s["sides"][1] / ppi, 1)] if ppi else None)}
        if s["dashed"]:
            name("dashed", "the outline is dashed: a column below or above this slab, not counted", (cx, cy), w["mark"])
            continue
        columns.append(col)
    # ── 3. marks with no outline, outlines with no mark ──
    heights = [c["h"] for c in columns]
    stray = Counter()
    for i, w in enumerate(free):
        if i in used_w or w not in ours:
            continue
        x, y = _centre(w["box"])
        numeric = w["printed"].strip(".:,()").isdigit()
        if numeric and (not heights or abs(w["h"] - median(heights)) > 0.3 * median(heights)):
            stray[w["mark"]] += 1
            continue
        name("mark_without_outline", f"{w['printed']!r} is a column mark with no column outline at it", (x, y), w["mark"])
    sizes = [s for row in schedule["cells"].values() for s in row.values() if s]
    layers_hinted = any(c_s["hint"] for c_s in shapes)
    for k, s in enumerate(shapes):
        if k in held or k in beside:
            continue
        looks = s["texture"] >= SC.SPECKLE_MIN or s["dark"] or (s["hint"] and layers_hinted)
        if not looks or (ppi and not any(_size_agrees(z, s["sides"][0] / ppi, s["sides"][1] / ppi, s["shape"]) for z in sizes)):
            continue
        cx, cy = _centre(s["box"])
        name("outline_without_mark", "drawn like a column of a schedule size and carries no mark", (cx, cy))
    return {"columns": columns, "named": named, "ppi": ppi, "alias": alias, "numbers_elsewhere": dict(stray)}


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
    """One drawn column on one floor: {"confirmed", "size", "why"}. A contradiction is never confirmed; a size that cannot be
    settled leaves the column counted with no size and says why."""
    mark = col["mark"]
    row = schedule["cells"].get(mark, {})
    below, above = stories_at(schedule, level)
    here = [s for s in (below, above) if s is not None and s in row]
    if not here:
        return {"confirmed": False, "size": None,
                "why": f"contradiction: the column schedule has no {mark} under or over {level}"}
    if rising and ends_at(schedule, mark, level):
        return {"confirmed": False, "size": None, "ends_here": True,
                "why": f"the schedule ends {mark} at {level} and this set's plans show the columns that rise from a floor: "
                       "counted on the floor below, not again here"}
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
            return {"confirmed": False, "size": None,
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
OPEN_KINDS = ("contradiction", "two_marks", "mark_not_in_schedule", "mark_without_outline", "outline_without_mark")
SIZE_OPEN = "size not settled"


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
            confirmed.append(dict(c, size=r["size"]))
            if r["why"]:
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
            "by_size": dict(Counter(c["size"] or SIZE_OPEN for c in confirmed)),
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


def read_set(pages: Sequence[dict], open_page: Callable[[dict], Any]) -> Optional[Dict[str, Any]]:
    """The column schedule and every floor's columns of one set, or None when no sheet prints a column schedule.
    `pages`/`open_page` are plan_structural.run_track's contract. Floors come from sheet TITLES only; a typical plan counts
    once per floor it names."""
    struct = [p for p in pages if K.is_discipline(p, "S")]
    found = []
    for p in struct:
        pg = open_page(p)
        try:
            got = read_schedule(pg)
        finally:
            pg.close()
        if got:
            found.append((p.get("sheet_number"), got))
    schedule = merge_schedules(found)
    if not schedule:
        return None
    sheets: Dict[tuple, dict] = {}
    floors: Dict[str, dict] = {}
    skipped: List[dict] = []
    claims: Dict[str, list] = defaultdict(list)
    for p in struct:
        sn, title = p.get("sheet_number"), p.get("sheet_title")
        if sn in schedule["sheets"]:
            continue
        levels = K.floors_of(title)
        why = K.not_whole_why(sn, title) or K.other_purpose_why(sn, title)
        if not levels or why or "SCHEDULE" in str(title or "").upper() or "DETAIL" in str(title or "").upper():
            skipped.append({"sheet": sn, "why": why or f"the title {title!r} names no floor to count"})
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
                plans[k] = read_plan(pg, schedule, refs=refs)
            finally:
                pg.close()
        return plans[k]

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
        a, why = K.plan_for(pages, "A", lv)
        res["architect"] = architect_check(res, plan_of(a) if a else None, str(p.get("sheet_number")),
                                           str(a.get("sheet_number")) if a else str(why))
        floors[lv] = res
        sheets[_key(p)] = got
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
