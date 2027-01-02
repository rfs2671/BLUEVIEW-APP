"""STAIRS, READ FROM THE DRAWING ITSELF: where a stair is, how big it is, and its tread lines.

    read_page(page, scale_sheet=None) -> {"stairs": [...], "refused": [...], "patterns": n, ...}
    stair_rows(result, page, track=...) -> the rows the glyph pass stores (collection plan_stairs)

WHAT IS PROVEN HERE, AND WHAT IS NOT
  A FLIGHT is a run of at least three parallel, evenly spaced (within 10%) tread lines of one length, whose
  spacing is a plausible stair tread at the viewport's VERIFIED scale (TREAD_GOING_IN) and whose length is a
  plausible stair width (TREAD_LEN_IN). It is read from the sheet's vector ink; no layer name is trusted
  (a layer called "stairs" is only listed as corroboration).
  A STAIR is one or more flights that touch, WITH a printed label beside one of them: a stair name ("STAIR 1",
  "EXIT STAIR A") or an UP / DN direction label ("UP 16"). Parallel hatching, joists, tile or paving lines with
  no label beside them are not stairs: they are counted (`patterns`) and never become a row.
  Its OUTLINE is the footprint of its flights - the rectangle from the first tread line to the last, across the
  tread length - one rectangle per flight. It is never the enclosure, a landing or a stair wall: none of those
  is read, so none is claimed. A stair label with no flight beside it is a LABEL-ONLY stair (a position, no
  outline); an UP / DN label with no flight beside it is not a stair at all and is refused with that reason.

DRAWN, NOT BUILT
  Tread lines are the lines the sheet draws. A flight cut by a break line is two runs of lines (the break symbol
  is not a tread): they are one flight when they continue each other (same ends, same spacing, a gap of at most
  MERGE_GAP_TREADS). The number of lines is a count of drawn lines, not of risers.

WHERE THE BOUNDS COME FROM
  NYC Building Code 1011.5.2 (the model code's stair treads): treads at least 11 in, risers at most 7.75 in.
  1011.2: stair width at least 36 in where the occupant load is small (44 in is the usual width), and 1011.8:
  no flight rises more than 12 ft between landings. TREAD_GOING_IN is the drawn nosing-to-nosing spacing:
  its floor is 9 in, two inches under the code's 11, on purpose - 588 Boyland draws its core stair at 10.0 in
  (a 15 pt box at 1/4" = 1'-0"), which a code-minimum floor would refuse, and the node says the measured
  spacing so an under-code tread shows rather than hides. Its ceiling is 12.5 in: past that a run is more
  likely joists, tile or paving than treads.
"""
from __future__ import annotations

import math
import re
from collections import defaultdict
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np

from lib import plan_stair_direction

COLLECTION = "plan_stairs"
RECORD_TYPE = "stair"
#: 1 (2026-12-15): first version.
STAIRS_VERSION = 1

#: a run needs this many tread lines to be a flight (operator brief: three or more)
MIN_LINES = 3
#: no flight rises more than 12 ft between landings (BC 1011.8); at the smallest riser any code allows
#: (4 in) that is 36 risers, so a longer run is a floor pattern, not one flight.
MAX_LINES = 36
#: drawn tread spacing, inches at the viewport's verified scale (see the module note)
TREAD_GOING_IN = (9.0, 12.5)
#: drawn tread LENGTH (the width of the flight). 588 Boyland's duplex stairs are drawn 45 pt wide at
#: 1/4" = 1'-0": 30.0 in, under the 36 in a stair is usually required to be wide (BC 1011.2), so the floor is
#: 28 in - a drawn width, which reads a little short of the clear width - and the top is 12 ft, wider than any
#: stair on a floor plan.
TREAD_LEN_IN = (28.0, 144.0)
#: the tread lines of one flight are evenly spaced within this fraction of their median spacing
EVEN_TOL = 0.10
#: tread lines of one flight end on common lines: their ends agree within this many inches
END_TOL_IN = 2.0
#: two runs of one flight (a break line between them) continue each other across at most this many treads
MERGE_GAP_TREADS = 5.0
#: a label belongs to a flight when it sits within this many feet of the flight's rectangle
LABEL_REACH_FT = 6.0
#: flights of one stair touch (a scissor stair's two flights, a switchback's, a turn): their rectangles are at
#: most this many feet apart where they meet; a landing between two straight flights may be this deep
GROUP_GAP_FT = 1.0
LANDING_FT = 4.0
#: a printed stair NAME belongs to a stair within this many feet of its outline
NAME_REACH_FT = 12.0
#: an axis-aligned tread line is within this many points of straight
STRAIGHT_PT = 0.5
#: layers that carry floor patterns, never treads
PATTERN_LAYER = re.compile(r"tile|hatch|pattern|joist|framing|ceil|grid|paving|pavement|landscape|site", re.I)
STAIR_LAYER = re.compile(r"stair", re.I)

STAIR_NAME = re.compile(
    r"^(?:(?P<exit>EXIT)\s+)?(?P<word>STAIR(?:WAY|CASE)?S?)\s*(?:NO\.?\s*|#\s*)?(?P<id>(?![A-Z]\d{1,2}[A-Z]$)[A-Z]?\d{0,2}[A-Z]?)$", re.I)
DIRECTION = re.compile(r"^(UP|DN|DOWN)$", re.I)
# A stair's id is a number ("2"), a number and letter ("2A"), a letter and number ("B1") or one letter ("A"). Letter-digit-letter
# ("P1B") is a partition or wall-type tag - a diamond that happens to sit on the same line - and is never an id.
_ID_TOKEN = re.compile(r"^(?:NO\.?|#)?(?![A-Z]\d{1,2}[A-Z]$)[A-Z]?\d{1,2}[A-Z]?$|^[A-Z]$", re.I)
_TAG_TOKEN = re.compile(r"^[A-Z]\d{1,2}[A-Z]$", re.I)          # "P1B": a tag, not a word of prose and not an id
_NUM = re.compile(r"^\d{1,2}$")

def enabled() -> bool:
    """THE KILL SWITCH: STAIRS_ENABLED=0 (or false / no / off) stops the glyph pass reading stairs and the 3D model
    route reading the stored stair rows. Read at call time, so it needs no restart. On by default."""
    import os
    return os.environ.get("STAIRS_ENABLED", "1").strip().lower() not in ("0", "false", "no", "off")


Seg = Tuple[float, float, float, float]
Rect = Tuple[float, float, float, float]


# ══════════════════════════════════════════════════════════════════════════
# flights
# ══════════════════════════════════════════════════════════════════════════

def _group(vals: Sequence[float], tol: float) -> List[List[int]]:
    """Single-link clusters of indices of `vals` (sorted order) whose neighbours differ by at most tol."""
    order = sorted(range(len(vals)), key=lambda i: vals[i])
    out: List[List[int]] = []
    for i in order:
        if out and vals[i] - vals[out[-1][-1]] <= tol:
            out[-1].append(i)
        else:
            out.append([i])
    return out


def _runs(cs: Sequence[float], lo: float, hi: float) -> List[List[float]]:
    """Maximal runs of at least MIN_LINES values of sorted `cs`, evenly spaced (every gap within EVEN_TOL of the
    run's median gap) at a median gap in [lo, hi]."""
    out: List[List[float]] = []
    n, i = len(cs), 0
    while i < n - 1:
        d0 = cs[i + 1] - cs[i]
        if not lo <= d0 <= hi:
            i += 1
            continue
        run = [cs[i], cs[i + 1]]
        j = i + 1
        while j + 1 < n:
            gaps = [b - a for a, b in zip(run, run[1:])]
            med = float(np.median(gaps))
            d = cs[j + 1] - cs[j]
            if abs(d - med) <= EVEN_TOL * med:
                run.append(cs[j + 1])
                j += 1
            else:
                break
        gaps = [b - a for a, b in zip(run, run[1:])]
        med = float(np.median(gaps))
        ok = (len(run) >= MIN_LINES and lo <= med <= hi
              and all(abs(g - med) <= EVEN_TOL * med for g in gaps))
        if ok:
            out.append(run)
            i = j
        else:
            i += 1
    return out


#: one drawn edge can be stored as several strokes end to end (Baily AR p15: a tread edge cut where the "STAIRS 69SF"
#: label sits, five pieces that touch). Strokes on one line (within 0.3 pt) that touch or overlap (gap at most this
#: many points - a drawn gap wider than that is a real gap) are ONE edge. Two edges on different lines never join.
PIECE_GAP_PT = 0.6
PIECE_ACROSS_PT = 0.15


def _join_pieces(items: Sequence[tuple], min_len: float) -> List[tuple]:
    """(c, a, b, layer) strokes -> the same with the SHORT ones (under `min_len`, a tread's shortest length) that lie on
    one line and touch joined into one stroke. A stroke already a tread long is never joined to anything: a tread
    line that meets a wall or a landing line on the same row of ink stays the tread line it was."""
    out: List[tuple] = [it for it in items if it[2] - it[1] >= min_len]
    short = [it for it in items if it[2] - it[1] < min_len]
    # strokes of one line share their cross coordinate: a cluster is anchored on its first member (no chaining of
    # near-equal coordinates into a long cluster of different lines)
    order = sorted(short, key=lambda it: it[0])
    clusters: List[List[tuple]] = []
    for it in order:
        if clusters and it[0] - clusters[-1][0][0] <= PIECE_ACROSS_PT:
            clusters[-1].append(it)
        else:
            clusters.append([it])
    for grp in clusters:
        pieces = sorted(grp, key=lambda it: it[1])
        cur = pieces[0]
        for it in pieces[1:]:
            if it[1] <= cur[2] + PIECE_GAP_PT:
                cur = (cur[0], cur[1], max(cur[2], it[2]), cur[3] or it[3])
            else:
                out.append(cur)
                cur = it
        out.append(cur)
    return out


def find_flights(segs: Sequence[Seg], ppi: float, layers: Optional[Sequence[str]] = None) -> List[dict]:
    """Every flight in `segs` (line segments, display points) at `ppi` points per real inch.

    {"axis": "h" | "v" (the direction the tread lines run), "rect": (x0, y0, x1, y1), "lines": [(x0, y0, x1, y1)],
     "n": tread line count, "spacing_in", "len_in", "layers": [...]}. Nothing here looks at a label: a run with
    no label beside it is still a flight here, and `read_stairs` refuses it."""
    flights: List[dict] = []
    if not segs or not ppi or ppi <= 0:
        return flights
    lo_g, hi_g = TREAD_GOING_IN[0] * ppi, TREAD_GOING_IN[1] * ppi
    lo_l, hi_l = TREAD_LEN_IN[0] * ppi, TREAD_LEN_IN[1] * ppi
    end_tol = END_TOL_IN * ppi
    for axis in ("h", "v"):
        items = []     # (c, a, b, layer)
        for k, (x0, y0, x1, y1) in enumerate(segs):
            lay = layers[k] if layers is not None else ""
            if lay and PATTERN_LAYER.search(lay):
                continue
            if axis == "h" and abs(y1 - y0) <= STRAIGHT_PT:
                items.append(((y0 + y1) / 2.0, min(x0, x1), max(x0, x1), lay))
            elif axis == "v" and abs(x1 - x0) <= STRAIGHT_PT:
                items.append(((x0 + x1) / 2.0, min(y0, y1), max(y0, y1), lay))
        items = [it for it in _join_pieces(items, lo_l) if lo_l <= it[2] - it[1] <= hi_l]
        if len(items) < MIN_LINES:
            continue
        # the tread lines of a flight end on two common lines: one cluster per (start, end)
        for ga in _group([it[1] for it in items], end_tol):
            for gb in _group([items[i][2] for i in ga], end_tol):
                grp = [items[ga[i]] for i in gb]
                if len(grp) < MIN_LINES:
                    continue
                grp.sort(key=lambda it: it[0])
                uniq: List[tuple] = []
                for it in grp:                      # the same line drawn twice (a box's shared edge)
                    if uniq and it[0] - uniq[-1][0] <= 0.3:
                        continue
                    uniq.append(it)
                runs = _runs([u[0] for u in uniq], lo_g, hi_g)
                by_c = {u[0]: u for u in uniq}
                # runs of one flight, cut by a break line: join the ones that continue each other
                joined: List[List[float]] = []
                for run in sorted(runs):
                    if joined:
                        prev = joined[-1]
                        g_prev = float(np.median(np.diff(prev)))
                        g_run = float(np.median(np.diff(run)))
                        gap = run[0] - prev[-1]
                        if (abs(g_prev - g_run) <= EVEN_TOL * g_prev and gap <= MERGE_GAP_TREADS * g_prev):
                            joined[-1] = prev + run
                            continue
                    joined.append(list(run))
                for run in joined:
                    ls = [by_c[c] for c in run]
                    if len(ls) > MAX_LINES:
                        continue
                    a0, b0 = min(l[1] for l in ls), max(l[2] for l in ls)
                    cs = [l[0] for l in ls]
                    gaps = np.diff(cs)
                    runs_med = [float(np.median(np.diff(r))) for r in runs if r[0] >= run[0] and r[-1] <= run[-1]]
                    spacing = float(np.median(runs_med)) if runs_med else float(np.median(gaps))
                    rect = (a0, min(cs), b0, max(cs)) if axis == "h" else (min(cs), a0, max(cs), b0)
                    lines = [((a0, c, b0, c) if axis == "h" else (c, a0, c, b0)) for c in cs]
                    flights.append({"axis": axis, "rect": tuple(float(v) for v in rect),
                                    "lines": [tuple(float(v) for v in ln) for ln in lines], "n": len(cs),
                                    "spacing_in": round(spacing / ppi, 2), "len_in": round((b0 - a0) / ppi, 1),
                                    "layers": sorted({l[3] for l in ls if l[3]})})
    # THE SAME INK READ TWICE. Overlapping drawings of one flight (a second layer of nosing or finish lines over the
    # same treads) give a second, smaller run of lines inside the first; it is not a second flight and its lines are not
    # extra treads. The flight with more lines (then the larger one) is kept.
    def area(f):
        r = f["rect"]
        return (r[2] - r[0]) * (r[3] - r[1])
    keep: List[dict] = []
    for f in sorted(flights, key=lambda f: (-f["n"], -area(f))):
        r = f["rect"]
        dup = False
        for g in keep:
            if g["axis"] != f["axis"]:
                continue
            q = g["rect"]
            inter = max(0.0, min(r[2], q[2]) - max(r[0], q[0])) * max(0.0, min(r[3], q[3]) - max(r[1], q[1]))
            if area(f) > 0 and inter / area(f) >= 0.8:
                dup = True
                break
        if not dup:
            keep.append(f)
    flights = keep
    flights.sort(key=lambda f: (f["rect"][1], f["rect"][0]))
    return flights


# ══════════════════════════════════════════════════════════════════════════
# labels
# ══════════════════════════════════════════════════════════════════════════

def _line_neighbours(i: int, boxes: Sequence[tuple]) -> Tuple[List[int], List[int]]:
    """Indices of the words on the same line as word i, to its left and to its right, nearest first (a gap of
    at most 1.5 of the line's height between neighbours)."""
    t, x0, y0, x1, y1, d = boxes[i]
    h = max(y1 - y0, 1.0)
    cy = (y0 + y1) / 2.0
    same = [j for j, b in enumerate(boxes)
            if j != i and b[5] == d and abs((b[2] + b[4]) / 2.0 - cy) <= 0.5 * h]
    right = sorted((j for j in same if boxes[j][1] >= x1 - 0.5 * h), key=lambda j: boxes[j][1])
    left = sorted((j for j in same if boxes[j][3] <= x0 + 0.5 * h), key=lambda j: -boxes[j][3])

    def chain(js, forward):
        out, edge = [], (x1 if forward else x0)
        for j in js:
            b = boxes[j]
            gap = (b[1] - edge) if forward else (edge - b[3])
            if gap > 1.5 * h:
                break
            out.append(j)
            edge = b[3] if forward else b[1]
        return out
    return chain(left, False), chain(right, True)


def read_labels(boxes: Sequence[tuple]) -> Dict[str, List[dict]]:
    """{"names": [...], "directions": [...]} from word boxes (text, x0, top, x1, bottom, direction).

    A NAME is a line that is only "STAIR", "STAIR 2", "EXIT STAIR A", "STAIRWAY 1": a line with more words after
    the id ("STAIR AREAS: 71 SQ. FT.") is prose. A DIRECTION is a line of "UP" / "DN" / "DOWN" and at most a riser
    count ("UP 16"): "UP" beside other words ("MAKE UP AIR") is prose."""
    names: List[dict] = []
    dirs: List[dict] = []
    for i, (t, x0, y0, x1, y1, d) in enumerate(boxes):
        if d not in ("ltr", "rtl"):
            continue
        word = str(t).strip()
        if STAIR_NAME.match(word) and not word.upper().startswith("EXIT") and word.upper().startswith("STAIR"):
            left, right = _line_neighbours(i, boxes)
            text, ident, boxes_used = word, None, [i]
            m = STAIR_NAME.match(word)
            if m.group("id"):
                ident = m.group("id").upper()
            rt = [boxes[j][0] for j in right]
            used: List[int] = []
            if not ident and rt and _ID_TOKEN.match(rt[0]):
                ident = re.sub(r"^(NO\.?|#)", "", rt[0], flags=re.I).upper()
                used = [right[0]]
                rt = rt[1:]
            # "NO." then the id
            if not ident and len(rt) >= 2 and re.match(r"^(NO\.?|#)$", rt[0], re.I) and _ID_TOKEN.match(rt[1]):
                ident = rt[1].upper()
                used = right[:2]
            ahead = [boxes[j][0] for j in right if j not in used]
            if any(re.search(r"[A-Za-z]", a) and not _TAG_TOKEN.match(str(a).strip()) for a in ahead):
                continue                                   # a sentence, not a label
            exit_ = bool(left and str(boxes[left[0]][0]).strip().upper() == "EXIT")
            before = [boxes[j][0] for j in left if str(boxes[j][0]).strip().upper() != "EXIT"]
            if before and any(re.search(r"[A-Za-z]{2,}", b) for b in before[:1]):
                continue                                   # "SERVICE STAIR": a different thing named in prose
            xs = [x0, x1] + [boxes[j][k] for j in used for k in (1, 3)] + ([boxes[left[0]][1]] if exit_ else [])
            names.append({"text": ("EXIT " if exit_ else "") + word.upper() + (" " + " ".join(boxes[j][0] for j in used) if used else ""),
                          "id": ident, "exit": exit_, "x": (min(xs) + max(xs)) / 2.0, "y": (y0 + y1) / 2.0,
                          "box": [min(xs), y0, max(xs), y1]})
        elif DIRECTION.match(word):
            left, right = _line_neighbours(i, boxes)
            others = [boxes[j][0] for j in left + right]
            nums = [o for o in (boxes[j][0] for j in right[:1]) if _NUM.match(str(o).strip())]
            rest = [o for o in others if not (_NUM.match(str(o).strip()) and nums and o == nums[0])]
            if any(re.search(r"[A-Za-z]", str(o)) for o in rest):
                continue
            dirs.append({"text": word.upper(), "direction": "down" if word.upper() in ("DN", "DOWN") else "up",
                         "risers": int(nums[0]) if nums else None,
                         "x": (x0 + x1) / 2.0, "y": (y0 + y1) / 2.0, "box": [x0, y0, x1, y1]})
    return {"names": names, "directions": dirs}


# ══════════════════════════════════════════════════════════════════════════
# stairs
# ══════════════════════════════════════════════════════════════════════════

def _dist_to_rect(x: float, y: float, r: Rect) -> float:
    dx = max(r[0] - x, 0.0, x - r[2])
    dy = max(r[1] - y, 0.0, y - r[3])
    return math.hypot(dx, dy)


def _iou_1d(a0: float, a1: float, b0: float, b1: float) -> float:
    inter = max(0.0, min(a1, b1) - max(a0, b0))
    union = max(a1, b1) - min(a0, b0)
    return inter / union if union > 0 else 0.0


def same_stair(fa: dict, fb: dict, ft: float) -> bool:
    """Do two flights belong to one stair? Only where the drawing CONTINUES one into the other: a turn (flights
    that run in different directions and touch) or a straight stair with a landing (flights end to end, as wide as
    each other, at most LANDING_FT apart). Two flights side by side are two stairs, never one: a scissor stair is
    two stairs in one shaft, and a duplex's stair beside its neighbour's looks the same on paper - nothing in the
    ink says they are one."""
    a, b = fa["rect"], fb["rect"]
    if fa["axis"] != fb["axis"]:
        # A turn CONTINUES the stair beyond the first flight. A few lines lying inside the flight's own outline (a break
        # symbol, a note's underline) continue nothing: they are not part of the stair and are not drawn as treads.
        inter = max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
        small = min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1]))
        if small > 0 and inter / small >= 0.8:
            return False
        return _rect_gap(a, b) <= GROUP_GAP_FT * ft
    r0, r1, t0, t1 = (1, 3, 0, 2) if fa["axis"] == "h" else (0, 2, 1, 3)    # run direction / tread direction
    wid_iou = _iou_1d(a[t0], a[t1], b[t0], b[t1])
    gap_r = max(a[r0] - b[r1], b[r0] - a[r1], 0.0)
    return wid_iou >= 0.8 and gap_r <= LANDING_FT * ft


def _rect_gap(a: Rect, b: Rect) -> float:
    dx = max(a[0] - b[2], b[0] - a[2], 0.0)
    dy = max(a[1] - b[3], b[1] - a[3], 0.0)
    return math.hypot(dx, dy)


#: THE PRINTED WIDTH. A drawn tread LINE stops short of the walls or rails on each side (Baily AR p15, 3/16" scale: the
#: lines measure 32.5 in where the plan prints 3'-0" between the wall faces, and a filled tread polygon behind them runs
#: the full 36.0 in). So the measured length of the lines is the length of the INK, not the width of the stair. Where a
#: dimension string printed beside the flight, running along its tread lines, states the width, it is compared:
#:   the printed width is 0.97 to 1.15 times the drawn lines  -> the lines stop short of the sides; the outline is the
#:                                                              printed width, centred on the lines, and the row says so
#:   no printed width within that window                       -> the stair is REFUSED (which number is its width is
#:                                                              not read); nothing is drawn or counted for it
#: A flight with no tread-parallel dimension printed inside it keeps the drawn length, said as drawn.
PRINTED_WIDTH_WINDOW = (0.97, 1.15)
PRINTED_WIDTH_REACH_FT = 1.0


def printed_widths(flight: dict, boxes: Sequence[tuple], ppi: float) -> List[float]:
    """Inches of every dimension string inside the flight's rectangle (and PRINTED_WIDTH_REACH_FT beyond it) that
    runs ALONG the tread lines - the strings that state how long a tread is - and is a plausible stair width."""
    from lib import plan_scale
    r = flight["rect"]
    reach = PRINTED_WIDTH_REACH_FT * 12.0 * ppi
    along = ("ttb", "btt") if flight["axis"] == "v" else ("ltr", "rtl")
    out: List[float] = []
    boxes = plan_scale.join_dimensions(boxes)
    for i, _txt, inches in plan_scale.dimension_words(boxes):
        t, x0, y0, x1, y1, d = boxes[i][:6]
        cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
        if d not in along:
            continue
        if not (r[0] - reach <= cx <= r[2] + reach and r[1] - reach <= cy <= r[3] + reach):
            continue
        if TREAD_LEN_IN[0] <= inches <= TREAD_LEN_IN[1]:
            out.append(float(inches))
    return sorted(set(out))


#: FILLED TREADS. A plan that fills each tread (Revit's tread polygons) draws the polygon the full clear width, wall face
#: to wall face, behind a tread line that stops short. A flight's filled width is read only where at least half its tread
#: cells (and three) each hold ONE filled rectangle that is one pitch wide (within 0.8 pt + 5%), covers the tread line's
#: ends, and agrees with the others on both ends within FILL_AGREE_PT.
FILL_AGREE_PT = 0.5
FILL_MIN_CELLS = 3


def filled_extent(flight: dict, fills: Sequence[Rect], ppi: float) -> Optional[Tuple[float, float]]:
    """(start, end) along the tread lines of the filled treads behind `flight`, or None when they are not there or do
    not agree. `fills` are the page's filled rectangles (x0, y0, x1, y1)."""
    lines = flight.get("lines") or []
    if len(lines) < 2 or not fills:
        return None
    v = flight["axis"] == "v"
    cs = [ln[0] if v else ln[1] for ln in lines]
    a0, b0 = (lines[0][1], lines[0][3]) if v else (lines[0][0], lines[0][2])
    pitch = float(np.median(np.diff(cs)))
    ext: List[Tuple[float, float]] = []
    for c0, c1 in zip(cs, cs[1:]):
        hits = []
        for f in fills:
            f_lo, f_hi = (f[0], f[2]) if v else (f[1], f[3])          # across the lines
            t_lo, t_hi = (f[1], f[3]) if v else (f[0], f[2])          # along the lines
            if f_lo < c0 - 0.8 or f_hi > c1 + 0.8 or (f_hi - f_lo) < 0.8 * pitch:
                continue
            if t_lo <= a0 + 0.3 and t_hi >= b0 - 0.3:
                hits.append((t_lo, t_hi))
        if len(hits) == 1:
            ext.append(hits[0])
    if len(ext) < max(FILL_MIN_CELLS, (len(cs) - 1 + 1) // 2):
        return None
    lo, hi = float(np.median([e[0] for e in ext])), float(np.median([e[1] for e in ext]))
    if sum(1 for e in ext if abs(e[0] - lo) <= FILL_AGREE_PT and abs(e[1] - hi) <= FILL_AGREE_PT) < len(ext) * 0.8:
        return None
    return lo, hi


def _set_extent(flight: dict, lo: float, hi: float, ppi: float, basis: str) -> None:
    r = list(flight["rect"])
    if flight["axis"] == "v":
        r[1], r[3] = lo, hi
    else:
        r[0], r[2] = lo, hi
    flight["rect"] = tuple(float(x) for x in r)
    flight["len_in"] = round((hi - lo) / ppi, 1)
    flight["width_basis"] = basis


def apply_printed_width(flight: dict, boxes: Sequence[tuple], ppi: float,
                        fills: Sequence[Rect] = ()) -> Optional[str]:
    """Size `flight` by the clear width the plan shows, in place: the filled treads behind its lines, or the dimension
    string printed along them, each only inside the window of the drawn lines. None when it is fine (or nothing shows
    a width); else the reason the stair is refused. Adds drawn_len_in always, and printed_len_in / filled_len_in when
    found. Where both exist they must agree within 3%, or the stair is refused with both numbers."""
    flight["drawn_len_in"] = flight["len_in"]
    drawn = float(flight["len_in"])
    lo_w, hi_w = PRINTED_WIDTH_WINDOW
    cands = printed_widths(flight, boxes, ppi)
    fe = filled_extent(flight, fills, ppi)
    fill_in = None
    if fe is not None:
        fill_in = (fe[1] - fe[0]) / ppi
        flight["filled_len_in"] = round(fill_in, 1)
        if not lo_w <= fill_in / drawn <= hi_w:
            return (f"the tread lines measure {drawn:g} in long but the filled treads behind them measure "
                    f"{fill_in:.1f} in: which is the stair's width is not read, so the stair is not drawn")
    printed = None
    if cands:
        fits = [c for c in cands if lo_w <= c / drawn <= hi_w]
        if not fits:
            said = ", ".join(f"{c:g} in" for c in cands)
            return (f"the tread lines measure {drawn:g} in long but the plan prints {said} along them: which is the "
                    f"stair's width is not read, so the stair is not drawn")
        printed = min(fits, key=lambda c: abs(c - drawn))
        flight["printed_len_in"] = printed
    if printed is not None and fill_in is not None and abs(printed - fill_in) > 0.03 * printed:
        return (f"the plan prints {printed:g} in along the tread lines but the filled treads measure {fill_in:.1f} in: "
                f"which is the stair's width is not read, so the stair is not drawn")
    if fe is not None:
        if fe[1] - fe[0] > (drawn * ppi) * 1.01:
            _set_extent(flight, fe[0], fe[1], ppi, "printed, agrees with the filled treads" if printed is not None
                        else "drawn_treads_filled")
        else:
            flight["width_basis"] = "drawn, agrees with the filled treads"
    elif printed is not None:
        if printed > drawn * 1.01:
            a0, a1 = (flight["rect"][1], flight["rect"][3]) if flight["axis"] == "v" else (flight["rect"][0], flight["rect"][2])
            grow = (printed * ppi - (a1 - a0)) / 2.0
            _set_extent(flight, a0 - grow, a1 + grow, ppi, "printed")
            flight["len_in"] = round(printed, 1)
        else:
            flight["width_basis"] = "drawn, agrees with the printed width"
    return None


def read_stairs(segs: Sequence[Seg], boxes: Sequence[tuple], ppi: float,
                layers: Optional[Sequence[str]] = None, arrows: Optional[Sequence[tuple]] = None,
                fills: Sequence[Rect] = ()) -> Dict[str, Any]:
    """The stairs on one viewport's ink: {"stairs": [...], "refused": [...], "patterns": n}.

    `segs` line segments (display points), `boxes` word boxes, `ppi` points per real inch (the viewport's verified
    scale), `arrows` the centres (x, y) of arrowheads on the sheet (read_arrows), optional.

    A stair is a group of touching flights with a label within LABEL_REACH_FT of one of them. Each label belongs to
    its NEAREST flight only. A flight no label belongs to is a pattern and a flight whose label is an UP / DN
    beside nothing else does not matter: every refusal names its reason."""
    ft = ppi * 12.0
    flights = find_flights(segs, ppi, layers)
    lab = read_labels(boxes)
    out: Dict[str, Any] = {"stairs": [], "refused": [], "patterns": 0}
    reach = LABEL_REACH_FT * ft
    # which flight a label belongs to: its nearest, within reach
    owner: Dict[int, List[Tuple[str, dict]]] = defaultdict(list)
    for kind in ("directions", "names"):
        for lb in lab[kind]:
            best, bd = None, None
            for k, f in enumerate(flights):
                d = _dist_to_rect(lb["x"], lb["y"], f["rect"])
                if d <= reach and (bd is None or d < bd):
                    best, bd = k, d
            if best is None:
                continue
            owner[best].append((kind, dict(lb, distance_ft=round(bd / ft, 1))))
    # flights of one stair: touching (a scissor stair's two flights, a switchback's two runs)
    parent = list(range(len(flights)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for i in range(len(flights)):
        for j in range(i + 1, len(flights)):
            if same_stair(flights[i], flights[j], ft):
                parent[find(i)] = find(j)
    groups: Dict[int, List[int]] = defaultdict(list)
    for i in range(len(flights)):
        groups[find(i)].append(i)
    claimed_labels = set()
    for root in sorted(groups, key=lambda r: min(flights[i]["rect"][1] for i in groups[r])):
        ids = groups[root]
        owned = [(i, kind, lb) for i in ids for kind, lb in owner.get(i, [])]
        if not owned:
            out["patterns"] += 1
            continue
        fl = [flights[i] for i in ids]
        bad = [w for w in (apply_printed_width(f, boxes, ppi, fills) for f in fl) if w]
        if bad:
            for _i, kind, lb in owned:
                claimed_labels.add((kind, lb["text"], round(lb["x"]), round(lb["y"])))
            lb0 = owned[0][2]
            out["refused"].append({"kind": "width", "label": lb0["text"], "at": [round(lb0["x"], 1), round(lb0["y"], 1)],
                                   "why": bad[0]})
            continue
        xs = [v for f in fl for v in (f["rect"][0], f["rect"][2])]
        ys = [v for f in fl for v in (f["rect"][1], f["rect"][3])]
        stair = {"flights": fl, "bbox": [min(xs), min(ys), max(xs), max(ys)],
                 "directions": [lb for _i, kind, lb in owned if kind == "directions"],
                 "names": [lb for _i, kind, lb in owned if kind == "names"]}
        for _i, kind, lb in owned:
            claimed_labels.add((kind, lb["text"], round(lb["x"]), round(lb["y"])))
        out["stairs"].append(stair)
    # a printed NAME near a stair that no flight claimed by distance: the nearest stair outline within reach
    for lb in lab["names"]:
        if ("names", lb["text"], round(lb["x"]), round(lb["y"])) in claimed_labels:
            continue
        near = [(min(_dist_to_rect(lb["x"], lb["y"], f["rect"]) for f in s["flights"]), s) for s in out["stairs"] if s["flights"]]
        near = [(d, s) for d, s in near if d <= NAME_REACH_FT * ft]
        if near:
            d, s = min(near, key=lambda t: t[0])
            others = sorted(dd for dd, ss in near if ss is not s)
            if not others or d < 0.6 * others[0]:
                s["names"].append(dict(lb, distance_ft=round(d / ft, 1)))
                claimed_labels.add(("names", lb["text"], round(lb["x"]), round(lb["y"])))
                continue
            out["refused"].append({"kind": "name", "label": lb["text"], "at": [round(lb["x"], 1), round(lb["y"], 1)],
                                   "why": f"{lb['text']} is as near one stair as another: which it names is not read"})
            claimed_labels.add(("names", lb["text"], round(lb["x"]), round(lb["y"])))
            continue
        out["stairs"].append({"flights": [], "bbox": None, "directions": [], "names": [dict(lb, distance_ft=None)],
                              "label_only": True})
        claimed_labels.add(("names", lb["text"], round(lb["x"]), round(lb["y"])))
    for lb in lab["directions"]:
        if ("directions", lb["text"], round(lb["x"]), round(lb["y"])) in claimed_labels:
            continue
        out["refused"].append({"kind": "direction", "label": lb["text"] + (f" {lb['risers']}" if lb.get("risers") else ""),
                               "at": [round(lb["x"], 1), round(lb["y"], 1)],
                               "why": (f"the {lb['text']} label has no drawn flight (three or more evenly spaced tread "
                                       f"lines) within {LABEL_REACH_FT:g} ft: nothing proves a stair here")})
    # the arrows: an arrowhead within a label's reach
    for s in out["stairs"]:
        for lb in s["directions"]:
            lb["arrow"] = bool(arrows and any(math.hypot(ax - lb["x"], ay - lb["y"]) <= 2.2 * ft for ax, ay in arrows))
        s["layers"] = sorted({ly for f in s["flights"] for ly in f.get("layers", [])})
    return out


def read_arrows(drawings: Iterable[dict]) -> List[Tuple[float, float]]:
    """Centres of arrowheads: a small closed three-sided path (a filled triangle, 2 to 14 points on a side)."""
    out = []
    for d in drawings:
        its = d.get("items") or []
        if not (3 <= len(its) <= 4) or any(i[0] != "l" for i in its):
            continue
        x0, y0, x1, y1 = d["rect"]
        if not (1.0 <= x1 - x0 <= 14.0 and 1.0 <= y1 - y0 <= 14.0):
            continue
        pts = {(round(i[1][0], 1), round(i[1][1], 1)) for i in its} | {(round(i[2][0], 1), round(i[2][1], 1)) for i in its}
        if len(pts) != 3:
            continue
        sides = [math.dist(a, b) for a in pts for b in pts if a < b]
        if min(sides) < 1.0 or max(sides) > 16.0:
            continue
        (xa, ya), (xb, yb), (xc, yc) = list(pts)
        if abs((xb - xa) * (yc - ya) - (xc - xa) * (yb - ya)) < 2.0:      # a sliver, not a head
            continue
        out.append(((x0 + x1) / 2.0, (y0 + y1) / 2.0))
    return out


# ══════════════════════════════════════════════════════════════════════════
# a page
# ══════════════════════════════════════════════════════════════════════════

def page_segments(drawings: Iterable[dict], box: Optional[Rect] = None) -> Tuple[List[Seg], List[str]]:
    """Every straight stroke of the page's ink, with its layer; only those inside `box` when given."""
    segs: List[Seg] = []
    lays: List[str] = []
    for d in drawings:
        if box is not None:
            x0, y0, x1, y1 = d["rect"]
            if x1 < box[0] or x0 > box[2] or y1 < box[1] or y0 > box[3]:
                continue
        for it in d["items"]:
            if it[0] == "l":
                (xa, ya), (xb, yb) = it[1], it[2]
                segs.append((xa, ya, xb, yb))
                lays.append(d.get("layer") or "")
    return segs, lays


def page_fills(drawings: Iterable[dict], box: Optional[Rect] = None) -> List[Rect]:
    """(Needs a drawing's `filled` flag, which lib.plan_page sets.) The bounding rectangle of every FILLED drawing inside `box` that is small enough to be a tread (no side over
    12 ft at any scale a plan is drawn: 400 pt) - floors, hatches and backgrounds are far larger or not filled."""
    out: List[Rect] = []
    for d in drawings:
        if not d.get("filled"):
            continue
        x0, y0, x1, y1 = d["rect"]
        if box is not None and (x1 < box[0] or x0 > box[2] or y1 < box[1] or y0 > box[3]):
            continue
        if x1 - x0 <= 400.0 and y1 - y0 <= 400.0:
            out.append((float(x0), float(y0), float(x1), float(y1)))
    return out


class _FramedPage:
    """A page whose WORD boxes are moved into the frame its DRAWINGS are in.

    On a sheet whose media box does not start at (0, 0) the text layer reports positions from the media box's origin
    while the vector ink is reported from the page's corner: a label and the lines beside it then sit a whole sheet
    apart and nothing can be matched (found on the 3846 set: a 2592 x 1728 pt page with words at x = -948). The shift
    is applied only when it is PROVEN: the unshifted words fall outside the page and the shifted ones fall inside it."""

    def __init__(self, page, dx: float, dy: float):
        self._page = page
        self.dx, self.dy = dx, dy
        self.drawings = page.drawings
        self.width, self.height = page.width, page.height
        self.directed_word_boxes = [(b[0], b[1] + dx, b[2] + dy, b[3] + dx, b[4] + dy) + tuple(b[5:])
                                    for b in page.directed_word_boxes]

    def __getattr__(self, name):
        return getattr(self._page, name)


def framed(page):
    """`page` itself, or a _FramedPage when the text layer's frame is proven offset from the ink's (see above)."""
    try:
        mb = page._pg.get_mediabox()
        dx, dy = -float(mb[0]), float(mb[1])
    except Exception:
        return page
    if not (abs(dx) > 1.0 or abs(dy) > 1.0):
        return page
    boxes = list(page.directed_word_boxes)
    if not boxes:
        return page
    W, H = float(page.width), float(page.height)

    def inside(ox, oy):
        return sum(1 for b in boxes if 0 <= b[1] + ox and b[3] + ox <= W and 0 <= b[2] + oy and b[4] + oy <= H)
    if inside(dx, dy) > 0.9 * len(boxes) and inside(0.0, 0.0) < 0.5 * len(boxes):
        return _FramedPage(page, dx, dy)
    return page


def read_page(page, scale_sheet=None) -> Dict[str, Any]:
    """The stairs on one architectural plan (lib.plan_page.PlanPage), per drawing whose scale verified.

    {"refusal": str | None, "stairs": [...], "refused": [...], "patterns": n, "viewports": [...]}. A drawing whose
    scale did not verify is named and read no further: a tread's spacing is a length."""
    from lib import plan_scale
    out: Dict[str, Any] = {"refusal": None, "stairs": [], "refused": [], "patterns": 0, "viewports": []}
    fp = framed(page)
    if fp is not page:
        page, scale_sheet = fp, None            # the scale sheet read on the unshifted words would not match the ink
        out["frame_shift"] = [fp.dx, fp.dy]
    boxes = list(page.directed_word_boxes)
    drawings = page.drawings
    if not drawings:
        out["refusal"] = "the sheet carries no vector drawing (a picture): no tread line can be read"
        return out
    sheet = scale_sheet if scale_sheet is not None else plan_scale.read_sheet(page)
    arrows = read_arrows(drawings)
    heads = plan_stair_direction.read_heads(drawings)
    for v in sheet.viewports:
        bx = v.drawing_bbox
        in_vp_words = [b for b in boxes if bx[0] <= (b[1] + b[3]) / 2 <= bx[2] and bx[1] <= (b[2] + b[4]) / 2 <= bx[3]]
        has_label = any(DIRECTION.match(str(b[0]).strip()) or STAIR_NAME.match(str(b[0]).strip()) for b in in_vp_words)
        info = {"title": v.title, "scale": v.scale_text, "verified": bool(v.verified), "bbox": [round(z, 1) for z in bx]}
        out["viewports"].append(info)
        if not has_label:
            continue
        ppi, basis = None, None
        if v.verified and v.pt_per_in:
            ppi, basis = float(v.pt_per_in), "verified"
        elif v.note is not None and not v.note.nts and v.note.pt_per_in:
            # THE PRINTED SCALE, NOT BACKED BY DIMENSIONS (the sheet's dimension lines could not be measured). A
            # stair read at it must still pass the tread test (an even run at a plausible tread spacing and width at
            # THIS scale): a wrong scale breaks that, and the row says its size rests on the printed note alone.
            ppi, basis = float(v.note.pt_per_in), "printed note, not verified by the drawing's dimensions"
        if ppi is None:
            out["refused"].append({"kind": "viewport", "label": v.title or "", "at": [round(bx[0], 1), round(bx[1], 1)],
                                   "why": "scale not read: " + (v.refusal or "no scale") +
                                          " - a stair's tread spacing is a length, so none is read"})
            continue
        segs, lays = page_segments(drawings, bx)
        fills = page_fills(drawings, bx)
        got = read_stairs(segs, in_vp_words, ppi, lays, [a for a in arrows if bx[0] <= a[0] <= bx[2] and bx[1] <= a[1] <= bx[3]],
                          fills)
        plan_stair_direction.say_travel(got["stairs"], heads)
        for s in got["stairs"]:
            s["viewport"] = v.title
            s["scale_text"] = v.scale_text
            s["ppi"] = ppi
            s["scale_verified"] = basis == "verified"
            s["scale_basis"] = basis
        out["stairs"] += got["stairs"]
        out["refused"] += got["refused"]
        out["patterns"] += got["patterns"]
    return out


# ══════════════════════════════════════════════════════════════════════════
# rows
# ══════════════════════════════════════════════════════════════════════════

#: The page fields every row cites (plan_walls.CITE).
CITE = ("project_id", "company_id", "file_id", "file_hash", "file_name",
        "page_id", "page_number", "sheet_number", "sheet_title", "discipline")
STAIR, REFUSED_STAIR, REFUSED_SHEET = "stair", "stair_refused", "stair_refused_sheet"
PROVEN, LABEL_ONLY, REFUSED = "read", "label_only", "refused"


def rect_polygon(r: Rect) -> List[List[float]]:
    x0, y0, x1, y1 = r
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def evidence_of(s: dict) -> List[str]:
    """The plain list of what was read, in words."""
    ev: List[str] = []
    for f in s["flights"]:
        ev.append(f"{f['n']} tread lines, {f['spacing_in']:g} in apart, {f['len_in']:g} in long, in one run "
                  f"({'horizontal' if f['axis'] == 'h' else 'vertical'} lines)")
        if f.get("width_basis") == "printed":
            ev.append(f"the tread lines are {f['drawn_len_in']:g} in long and stop short of the sides; the plan prints "
                      f"{f['printed_len_in']:g} in along them, which is the width used")
        elif f.get("width_basis") in ("drawn_treads_filled", "printed, agrees with the filled treads"):
            ev.append(f"the tread lines are {f['drawn_len_in']:g} in long and stop short of the sides; the filled treads "
                      f"behind them measure {f['filled_len_in']:g} in, which is the width used"
                      + (f" (the plan prints {f['printed_len_in']:g} in)" if f.get("printed_len_in") else ""))
    for lb in s["directions"]:
        ev.append(f"label {lb['text']}" + (f" {lb['risers']}" if lb.get("risers") else "")
                  + (" with an arrowhead beside it" if lb.get("arrow") else ""))
    for lb in s["names"]:
        ev.append(f"printed name {lb['text']}")
    if s.get("scale_basis") and not s.get("scale_verified"):
        ev.append("size at the " + str(s.get("scale_text") or "printed") + " scale note, " + s["scale_basis"])
    if s.get("layers"):
        ev.append("drawn on layer " + ", ".join(s["layers"]) + " (not relied on)")
    return ev


def stair_rows(result: Dict[str, Any], page: Dict[str, Any], *, track: Optional[str] = None,
               beside: Sequence[Optional[str]] = ()) -> List[Dict[str, Any]]:
    """The rows one plan writes: `stair` (status read: outline and treads drawn; label_only: a printed name, no
    outline), `stair_refused` (a label with no flight, a name that names two stairs, a viewport whose scale did not
    verify) and `stair_refused_sheet` (the whole sheet). Every row says its track and cites its page."""
    from lib import plan_walls
    floor = plan_walls.floor_of(page.get("sheet_title"), beside)
    base = {k: page.get(k) for k in CITE}

    def row(kind, status, **payload):
        return {**base, "record_type": RECORD_TYPE, "unit": None, "status": status,
                "payload": {"kind": kind, "track": track, "floor": floor,
                            "drawing_track": page.get("drawing_track"),
                            "drawing_track_label": page.get("drawing_track_label"),
                            "stairs_version": STAIRS_VERSION, **payload}}
    out: List[Dict[str, Any]] = []
    if result.get("refusal"):
        out.append(row(REFUSED_SHEET, REFUSED, why=result["refusal"]))
    for s in result.get("stairs") or []:
        names = s.get("names") or []
        ids = sorted({n["id"] for n in names if n.get("id")})
        ident = ids[0] if len(ids) == 1 else None
        id_conflict = ("the stair's names disagree: " + ", ".join(n["text"] for n in names)) if len(ids) > 1 else None
        dirs = sorted({lb["direction"] for lb in s.get("directions") or []})
        if s.get("label_only"):
            n = names[0]
            out.append(row(STAIR, LABEL_ONLY, stair_id=n.get("id"), id_text=n["text"], outline=None, flights=[],
                           tread_lines=0, labels=[n], at=[round(n["x"], 2), round(n["y"], 2)], direction=None,
                           scale_text=None, viewport=None,
                           evidence=[f"printed name {n['text']}"],
                           basis=("a printed stair name with no drawn flight beside it: the position of the label "
                                  "is proven, its size is not read")))
            continue
        tread_lines = [[round(v, 2) for v in ln] for f in s["flights"] for ln in f["lines"]]
        out.append(row(STAIR, PROVEN, stair_id=ident, id_text=(names[0]["text"] if names else None),
                       id_conflict=id_conflict,
                       outline=[rect_polygon(tuple(f["rect"])) for f in s["flights"]],
                       bbox=[round(v, 2) for v in s["bbox"]],
                       flights=[{"axis": f["axis"], "rect": [round(v, 2) for v in f["rect"]], "n_lines": f["n"],
                                 "spacing_in": f["spacing_in"], "len_in": f["len_in"],
                                 "drawn_len_in": f.get("drawn_len_in", f["len_in"]),
                                 "printed_len_in": f.get("printed_len_in"),
                                 "filled_len_in": f.get("filled_len_in"),
                                 "width_basis": f.get("width_basis", "drawn")} for f in s["flights"]],
                       tread_lines=len(tread_lines), treads=tread_lines,
                       labels=[{k: lb.get(k) for k in ("text", "direction", "risers", "arrow", "x", "y", "distance_ft") + (("travel",) if lb.get("travel") else ())}
                               for lb in s.get("directions") or []] + [
                                  {k: n.get(k) for k in ("text", "id", "x", "y", "distance_ft")} for n in names],
                       direction=(dirs[0] if len(dirs) == 1 else ("both" if dirs else None)),
                       scale_text=s.get("scale_text"), viewport=s.get("viewport"), ppi=s.get("ppi"),
                       scale_verified=bool(s.get("scale_verified")), scale_basis=s.get("scale_basis"),
                       evidence=evidence_of(s),
                       basis=("at least three evenly spaced tread lines of one length, at a plausible stair tread "
                              "spacing for the viewport's verified scale, with a printed label beside the flight")))
    for r in result.get("refused") or []:
        out.append(row(REFUSED_STAIR, REFUSED, label=r.get("label"), at=r.get("at"), why=r["why"], what=r.get("kind")))
    for i, r in enumerate(out):
        r["ordinal"] = i
    return out


def floor_stair_rows(floors: Sequence[Dict[str, Any]], open_page, *, track: str = "filed",
                     others: Sequence[Dict[str, Any]] = ()) -> Tuple[List[Dict[str, Any]], List[str]]:
    """(stair rows, a line per plan) for every floor's architectural plan and each of `others`, each page once (each drawing of a sheet that draws several floors).
    One plan that fails never sinks the pass: it is said, and writes no row."""
    import logging
    log = logging.getLogger(__name__)
    rows: List[Dict[str, Any]] = []
    notes: List[str] = []
    seen = set()
    todo = [f["arch_p"] for f in floors] + list(others)
    for page in todo:
        key = (page.get("page_id") or (page.get("file_id"), page.get("page_number")), tuple(page.get("viewport_bbox") or ()))      # (a sheet of two floors is two plans)
        if key in seen:
            continue
        seen.add(key)
        sheet = page.get("sheet_number")
        pg = None
        try:
            pg = open_page(page)
            res = read_page(pg)
        except Exception as e:
            log.exception("stairs %s failed: %r", sheet, e)
            notes.append(f"{sheet}: stair read failed ({type(e).__name__}) - no stair rows")
            continue
        finally:
            if pg is not None and hasattr(pg, "close"):
                try:
                    pg.close()
                except Exception:
                    pass
        got = stair_rows(res, page, track=track, beside=[p.get("sheet_title") for p in todo])
        rows += got
        n_read = sum(1 for r in got if r["status"] == PROVEN)
        notes.append(f"{sheet}: {n_read} stair(s) read, {sum(1 for r in got if r['status'] == LABEL_ONLY)} label only, "
                     f"{sum(1 for r in got if r['status'] == REFUSED)} refused, {res.get('patterns', 0)} unlabelled pattern(s) not counted")
    for n in notes:
        log.info("glyph pass stairs: %s", n)
    return rows, notes


__all__ = ["COLLECTION", "RECORD_TYPE", "STAIRS_VERSION", "enabled", "MIN_LINES", "TREAD_GOING_IN", "TREAD_LEN_IN", "EVEN_TOL",
           "find_flights", "read_labels", "read_stairs", "read_arrows", "read_page", "stair_rows", "floor_stair_rows",
           "rect_polygon", "STAIR", "REFUSED_STAIR", "REFUSED_SHEET", "PROVEN", "LABEL_ONLY", "REFUSED"]
