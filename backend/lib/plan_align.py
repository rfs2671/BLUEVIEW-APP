"""Lay one sheet over another when their scales, shifts or quarter turns differ.

plan_sheet.register_offset only SHIFTS. A structural plan drawn at 3/16" over
an architect's plan at 1/4" can never line up that way, and a sheet with few
drawn corners loses the corner census to chance. This module works in REAL
INCHES and decides on evidence that does not come from one count.

THE CONVENTION. `ratio` = arch pt-per-inch / other pt-per-inch (1/4" over
3/16" is 4/3), `rotation` = the quarter turn of the other sheet, and

    arch = ratio * turn(other) - (dx, dy)

so ratio 1 / rotation 0 is exactly register_offset's `other = arch + d`.

THE RATIO is never fitted. It is the quotient of the two sheets' PROVEN scales;
with only one proven, standard drawing scales are tried and exactly one of them
must pass. The ratio is then re-estimated from the matched features and a
disagreement over MAX_SCALE_DEV refuses.

EVIDENCE, each its own reading of the drawings:
    grid     grid lines with the same bubble name on both sheets
    columns  closed rectangles of column size: same size, same place
    outline  straight linework at the edge of the drawing (slab edge, exterior
             walls, lot line): same place
    walls    straight linework inside it (core, stair, elevator, partitions)
    corners  drawn corners (what register_offset counts)
What two placements both explain says nothing about which is right (repeated
bays, mirrored apartments, a slab edge that fits at any position along it), so
each kind compares only what one placement explains and the other does not.
An alignment is accepted only when two kinds of evidence each prefer it that way
over every truly different placement by plan_registration_confidence.MIN_MARGIN (at
least one of the two is the inner walls: the grid, the columns, the outline and
the corners drawn on them are one frame, the same on every floor and on the next
building with these bays), no kind prefers another by that margin, the support
spreads over the plan, and a part of the matches held out of the fit lands
within MAX_HOLDOUT_IN. Anything else is refused.

WHAT IS LOOKED AT BEYOND THE MATCHES. A count of what fits says nothing of what
does not, so every accepted offset is also asked: do the columns both sheets
draw meet (columns_apart); does a part of the sheet stand somewhere else
(second_plan); does a sheet of one stair or core fit another one as well
(repeated_part); do the lines run away from each other towards the edges, as
on a sheet plotted off scale or askew (drift).
"""
from __future__ import annotations

import bisect
import functools
import logging
import math
import weakref
import re
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np
from scipy.spatial import cKDTree

from lib import plan_parts as PARTS
from lib import plan_registration as reg
from lib.plan_lineup import scale_of
from lib.plan_once import Once, digest
from lib.plan_registration_confidence import MIN_MARGIN
from lib.plan_sheet import PT_PER_INCH

log = logging.getLogger(__name__)

#: 1/S" = 1'-0" as pt per real inch = 6/S.  The plan scales a set is drawn at.
STANDARD_PPI = tuple(6.0 * s for s in (1 / 16, 3 / 32, 1 / 8, 3 / 16, 1 / 4, 5 / 16, 3 / 8, 1 / 2))
#: the ratio re-estimated from matched features may differ by this from the proven one
MAX_SCALE_DEV = 0.003
#: two sheets' own linework may be square to each other within this (deg)
MAX_SKEW_DEG = reg.FLAG_ROTATION_DEG
MAX_HOLDOUT_IN = 1.0
#: a column's centre matches within this and each side within COLUMN_SIZE_IN
COLUMN_MATCH_IN = 1.5
COLUMN_SIZE_IN = 2.0
COLUMN_MIN_IN, COLUMN_MAX_IN = 6.0, 60.0
#: linework matches within this; only lines at least LINE_MIN_IN long vote for a
#: shift, pieces at least PIECE_MIN_IN long are compared, sampled every SAMPLE_IN
LINE_MATCH_IN = 0.75
LINE_MIN_IN = 48.0
PIECE_MIN_IN = 8.0
SAMPLE_IN = 2.0
#: linework is explained only where an unbroken stretch this long lies on the arch
#: sheet's lines (a shorter overlap is chance on a busy plan)
RUN_MIN_IN = 20.0
#: see dashed()
DASH_COUNT, DASH_MAX_IN, DASH_GAP_IN = 4, 60.0, 60.0
#: two placements this far apart (real inches) or in another turn are DIFFERENT
DISTINCT_IN = 6.0
#: the least each kind needs before it says anything
MIN_COLUMNS = 4
#: of the other sheet's linework, each way (an engineer's plan is mostly its own
#: reinforcement, so this is a floor against chance, not a score)
MIN_WALL_SHARE = 0.10
MIN_WALL_IN = 240.0
#: what a placement must explain that the next one does not, per kind
MIN_ONLY = {"grid": 1, "columns": 3, "outline": int(MIN_WALL_IN / SAMPLE_IN), "walls": int(MIN_WALL_IN / SAMPLE_IN),
            "corners": reg.MIN_ANCHORS}
#: linework this close to the edge of the building drawn on the sheet is its outline (see building_runs, outline_of)
OUTLINE_BAND_IN = 36.0
#: the building is where at least MASS_SHARE as many lines are crossed as in its busy parts, in strips MASS_BIN_IN wide: a
#: dimension string, a witness tick or a lot line beside it is crossed alone. A second stretch with MASS_SECOND of the
#: longest one's linework is a second plan on the paper. The outline follows the building in strips OUTLINE_BIN_IN wide
MASS_SHARE, MASS_BIN_IN, MASS_SECOND, OUTLINE_BIN_IN = 0.35, 12.0, 0.30, 24.0
#: PATTERN_LINES or more like lines at one pitch up to PATTERN_PITCH_IN (treads, pavers, a hatch, bars) are a pattern: they fit
#: again one pitch along and say nothing of the place, the scale or the turn. Even to PATTERN_EVEN_IN, alike when they
#: share PATTERN_LIKE of their length
PATTERN_LINES, PATTERN_PITCH_IN, PATTERN_EVEN_IN, PATTERN_LIKE = 5, 48.0, 0.3, 0.7
#: a line through the centres of columns, or this near a line that ends at a grid bubble, is the grid
GRID_LINE_IN = 1.5
#: THE INNER WALLS SAY WHERE (walls_hold): of all shifts within WALLS_REACH_IN, more of them must meet at the place itself than
#: MIN_MARGIN times any shift over DISTINCT_IN, in both directions, and WALLS_LEAST_IN of them at least
WALLS_REACH_IN, WALLS_LEAST_IN = 120.0, 60.0
#: one long wall (a corridor) says no more than this much of it: many walls decide, not one
WALL_SAYS_IN = 120.0
#: a sheet is refused as turned or mirrored when this share of its inner linework stands on the plan only so
OTHERWISE_SHARE = 0.15
#: where the inner walls stand as well another way, all that is drawn in the building says which, by this ratio
WHOLE_SAYS = 2.0
#: a segment this long (share of the paper) or this near its edge is the sheet's frame, not the building
FRAME_SHARE, FRAME_MARGIN_PT = 0.8, 54.0
MIN_COLUMN_SHARE = 0.30
#: the search: candidates are first read on every COARSE_STEP-th sample; per turn the KEEP_EACH best by columns, linework
#: and corners are read in full, if they reach KEEP_SHARE of the best of any turn
COARSE_STEP = 4
KEEP_EACH = 8
#: the map the candidates are ranked on: inches a cell across a line and along it, and the most cells of one (bytes)
MAP_CELLS, MAP_MOST = np.array([0.25, 1.0]), 6.0e7
KEEP_SHARE = 0.4
#: the most cells of the ground looked at before a search for the nearest line or corner (bytes)
GROUND_MOST = 8.0e6
#: after one standard ratio passes, another is read in full when its candidates explain this share of as much
RIVAL_RATIO_SHARE = 0.6
#: a vote lattice up to this many cells is counted in place; a larger one is sorted (the same peaks either way)
DENSE_CELLS = 40_000_000
#: the vote cells looked at first for the best peaks, and then
PEAKS_READ = (128, 2000)
#: so many votes are worked through at a time
VOTES_AT_ONCE = 1 << 15
#: threads for the nearest-line searches (the same answers as one)
WORKERS = 1
#: the scale assumed to read the census' own offset when neither sheet's is proven (1/4" = 1'-0")
DEFAULT_PPI = 1.5
#: the matches must span this much of the other sheet's structure, both ways
MIN_SPREAD = reg.MIN_ANCHOR_SPREAD_FRAC
CANDIDATES_PER_SOURCE = 12

#: of the kinds of evidence, those that tell one floor or building from another on the same columns and outline
OWN_KINDS = frozenset(("walls",))
#: columns that do not meet are overruled only by inner walls that stand on the plan's: this share of them, in this
#: share of the ZONES x ZONES parts of the sheet. Measured: right roofs 0.44 and up in 0.88 and up of the parts;
#: unrelated buildings on a like stair core 0.33 at most, in 0.75 at most
WALLS_OVERRULE_SHARE, WALLS_OVERRULE_ZONES = 0.40, 0.80
#: ... or by inner walls and the outline together in this share of the parts (a like core alone brings no outline)
SHELL_OVERRULE_ZONES = 0.70
ZONES, ZONE_REACH_IN, ZONE_BEATS, ZONE_MIN_IN = 3, 48.0, 0.90, 96.0
#: drift(): parallel lines at least DRIFT_LINE_IN long that run beside each other for DRIFT_OVERLAP_IN, up to
#: DRIFT_REACH_IN apart, are one line drawn twice or chance; the scale and the turn that bring the most of them
#: together are looked for up to MAX_DRIFT and MAX_TURN. It is believed from DRIFT_GAIN times the length that already
#: meets and DRIFT_MORE_IN more of it, and refuses the pair from DRIFT_REFUSE_GAIN. Scales that
#: bring DRIFT_AS_LIKELY of the most together are as likely as the best one
DRIFT_LINE_IN, DRIFT_OVERLAP_IN, DRIFT_REACH_IN = 20.0, 8.0, 16.0
MAX_DRIFT, MAX_TURN, DRIFT_STEP = 0.015, 0.008, 0.0005
DRIFT_GAIN, DRIFT_REFUSE_GAIN, DRIFT_MORE_IN, DRIFT_AS_LIKELY = 1.10, 1.25, 200.0, 0.95
#: lines that run ENDS_LONG of the drawing's depth with ENDS_HELD of them on the plan's, at each of two sides ENDS_APART of
#: the drawing apart, hold that direction's scale (_held_ends)
ENDS_LONG, ENDS_HELD, ENDS_APART, ENDS_COLUMNS = 0.4, 0.5, 0.6, 3
#: of the lines that lie on the plan's to a hair, a sheet off scale has at least this share in the strip it was fitted at
STRIP_SHARE = 0.6
#: a stretch of at least SECOND_PLAN_PART of the other sheet that hardly meets here and stands on the plan
#: SECOND_PLAN_SHARE elsewhere, SECOND_PLAN_TIMES as much as here and SECOND_PLAN_IN inches of it, is another drawing
#: on the same paper (a few lines of a thin sheet find a place anywhere)
SECOND_PLAN_IN = 1500.0
SECOND_PLAN_PART, SECOND_PLAN_SHARE, SECOND_PLAN_TIMES, SECOND_PLAN_REACH_IN = 0.15, 0.40, 3.0, 240.0
#: another place at least REPEAT_APART_IN away, with the sheet still on the plan (to REPEAT_ROOM_IN), that explains this
#: share as much is the same part drawn twice in the building
REPEAT_SHARE, REPEAT_APART_IN, REPEAT_ROOM_IN = 0.50, 36.0, 12.0


#: WHOSE WALLS A SHEET DRAWS (traced). A plumbing or mechanical sheet is drawn over the architect's plan of its floor, so the walls
#: inside the building that it shows are that plan's. A wall is a line with another one TRACED_FACES_IN beside it. With at least
#: TRACED_LEAST_IN of them it is asked how many parts of the building agree (plan_parts.of_the_plan): one flat drawn on an
#: earlier plan is that flat's, not the sheet's. A share of them on the plan's lines under TRACED_SAID is said with the position
TRACED_FACES_IN, TRACED_RUN_IN, TRACED_LEAST_IN, TRACED_SAID = (3.0, 16.0), 20.0, 720.0, 0.65
#: A PART THAT STANDS SOMEWHERE ELSE (moved_part): lines of the sheet that lie on nothing and are, whole and one for one, lines of
#: the plan that nothing lies on, all moved alike by MOVED_REACH_IN at most: end on end within MOVED_ALONG_IN, and across within
#: MOVED_ACROSS_IN, a finish either way - so a move within DISTINCT_IN is not told from a finish. MOVED_LEAST_IN of them in
#: MOVED_LINES lines, and MOVED_TIMES what any move MOVED_OTHER_IN from it brings (the two faces of a wall echo each other), are a
#: core or a flat that one of the two drawings has elsewhere. Only what is built says so (_building): the label of a flat is set where
#: there is room, and lines that hang together over less than SYMBOL_IN are a label, a table or a loose symbol
MOVED_REACH_IN, MOVED_LEAST_IN, MOVED_LINES, MOVED_TIMES = 132.0, 360.0, 5, 2.0
MOVED_ALONG_IN, MOVED_ACROSS_IN, MOVED_OTHER_IN, SYMBOL_IN = 1.0, 4.5, 18.0, 84.0

#: a lot both sheets draw (lots_of): no side shorter than LOT_LEAST_IN, its lines end on each other within LOT_ENDS_IN (a mark
#: or a survey note may cover a corner), and the two are of one size within LOT_SAME_IN
LOT_LEAST_IN, LOT_ENDS_IN, LOT_SAME_IN = 240.0, 30.0, 1.0


def quarter(pts: np.ndarray, rotation: int) -> np.ndarray:
    """`pts` turned by a quarter turn about the origin (display frame, y down)."""
    p = np.asarray(pts, dtype=float).reshape(-1, 2)
    r = int(rotation) % 360
    if r == 0:
        return p.copy()
    x, y = p[:, 0], p[:, 1]
    if r == 90:
        return np.stack([-y, x], 1)
    if r == 180:
        return np.stack([-x, -y], 1)
    if r == 270:
        return np.stack([y, -x], 1)
    raise ValueError(f"not a quarter turn: {rotation}")


def to_arch_point(x: float, y: float, registration: dict) -> Tuple[float, float]:
    """A point of the other sheet in the architectural sheet's frame."""
    k = scale_of(registration)
    q = quarter(np.array([[x, y]]), int(registration.get("rotation") or 0))[0] * k
    return float(q[0] - registration["dx"]), float(q[1] - registration["dy"])


def to_sheet_point(x: float, y: float, registration: dict) -> Tuple[float, float]:
    """The way back: a point of the architectural sheet in the other sheet's frame."""
    q = np.array([[x + float(registration["dx"]), y + float(registration["dy"])]]) / scale_of(registration)
    q = quarter(q, -int(registration.get("rotation") or 0))[0]
    return float(q[0]), float(q[1])


# ── features ───────────────────────────────────────────────────────────────

def _axis_segments(segs, tol=0.12):
    """(horizontal [(y, x0, x1)], vertical [(x, y0, y1)]) in pt."""
    a = np.asarray(segs, dtype=float).reshape(-1, 4)
    if not len(a):
        e = np.zeros((0, 3))
        return e, e
    dx, dy = a[:, 2] - a[:, 0], a[:, 3] - a[:, 1]
    h = (np.abs(dy) <= tol) & (np.abs(dx) > tol)
    v = (np.abs(dx) <= tol) & (np.abs(dy) > tol)
    H = np.stack([(a[h, 1] + a[h, 3]) / 2, np.minimum(a[h, 0], a[h, 2]), np.maximum(a[h, 0], a[h, 2])], 1)
    V = np.stack([(a[v, 0] + a[v, 2]) / 2, np.minimum(a[v, 1], a[v, 3]), np.maximum(a[v, 1], a[v, 3])], 1)
    return H, V


def skew_of(segs, min_len: float) -> float:
    """The length-weighted median angle (deg, within +/-2) of the long lines
    off the sheet's own axes."""
    a = np.asarray(segs, dtype=float).reshape(-1, 4)
    if not len(a):
        return 0.0
    dx, dy = a[:, 2] - a[:, 0], a[:, 3] - a[:, 1]
    length = np.hypot(dx, dy)
    ang = (np.degrees(np.arctan2(dy, dx)) + 45.0) % 90.0 - 45.0
    ok = (length >= min_len) & (np.abs(ang) <= 2.0)
    if not ok.any():
        return 0.0
    order = np.argsort(ang[ok])
    w = np.cumsum(length[ok][order])
    return float(ang[ok][order][np.searchsorted(w, w[-1] / 2)])


def lines_of(S: np.ndarray, gap: float, min_len: float) -> np.ndarray:
    """Collinear pieces joined into lines at least `min_len` long: [(pos, lo, hi)]."""
    if not len(S):
        return np.zeros((0, 3))
    out: List[Tuple[float, float, float]] = []
    order = np.lexsort((S[:, 1], np.round(S[:, 0] / 0.2)))
    cur = None
    for pos, lo, hi in S[order].tolist():
        if cur is not None and abs(pos - cur[0]) <= 0.2 and lo <= cur[2] + gap:
            cur[2] = max(cur[2], hi)
            continue
        if cur is not None and cur[2] - cur[1] >= min_len:
            out.append(tuple(cur))
        cur = [pos, lo, hi]
    if cur is not None and cur[2] - cur[1] >= min_len:
        out.append(tuple(cur))
    return np.array(out, dtype=float).reshape(-1, 3)


def samples_of(lines: np.ndarray) -> np.ndarray:
    """[(pos, along, line number)] every SAMPLE_IN along each line."""
    if not len(lines):
        return np.zeros((0, 3))
    pos, lo, hi = np.asarray(lines, dtype=float).T
    n = np.maximum(((hi - lo) / SAMPLE_IN).astype(np.int64), 1)
    line = np.repeat(np.arange(len(n)), n)
    k = np.arange(len(line)) - np.repeat(np.cumsum(n) - n, n)
    return np.stack([pos[line], lo[line] + (k + 0.5) * (hi - lo)[line] / n[line], line.astype(float)], 1)


def dashed(lines: np.ndarray) -> np.ndarray:
    """A broken line (a lot line, a line above) joined into one: DASH_COUNT or
    more short pieces on one line, each within DASH_GAP_IN of the next. Two
    drawings dash the same line at different phases, so only the whole compares."""
    if not len(lines):
        return lines
    out: List[Tuple[float, float, float]] = []
    chain: List[List[float]] = []

    def close():
        if len(chain) >= DASH_COUNT:
            out.append((float(np.median([c[0] for c in chain])), chain[0][1], max(c[2] for c in chain)))
        else:
            out.extend(tuple(c) for c in chain)
        chain.clear()

    for row in lines[np.lexsort((lines[:, 1], np.round(lines[:, 0] / 0.5)))].tolist():
        short = row[2] - row[1] <= DASH_MAX_IN
        if chain and not (short and abs(row[0] - chain[-1][0]) <= 0.5 and 0 <= row[1] - chain[-1][2] <= DASH_GAP_IN):
            close()
        if short:
            chain.append(row)
        else:
            out.append(tuple(row))
    close()
    return np.array(out, dtype=float).reshape(-1, 3)


def patterned(lines: np.ndarray) -> np.ndarray:
    """Which of these lines [(pos, lo, hi)] of one direction belong to a pattern (PATTERN_LINES)."""
    n = len(lines)
    out = np.zeros(n, dtype=bool)
    if n < PATTERN_LINES:
        return out
    order = np.argsort(lines[:, 0], kind="stable")
    L = lines[order]
    size = L[:, 2] - L[:, 1]
    # every two like lines up to one pitch apart
    top = np.searchsorted(L[:, 0], L[:, 0] + PATTERN_PITCH_IN, side="right")
    I, J = [], []
    for a in range(0, n, 2000):                         # in blocks: a sheet of hatch has millions of neighbours
        i0 = np.arange(a, min(a + 2000, n))
        m = top[i0] - i0 - 1
        i = np.repeat(i0, m)
        j = np.arange(int(m.sum())) - np.repeat(np.cumsum(m) - m, m) + i + 1
        ok = (np.minimum(L[i, 2], L[j, 2]) - np.maximum(L[i, 1], L[j, 1]) >= PATTERN_LIKE * np.maximum(size[i], size[j]))
        ok &= L[j, 0] - L[i, 0] >= 2.0
        I.append(i[ok]), J.append(j[ok])
    i, j = np.concatenate(I), np.concatenate(J)
    if not len(i):
        return out
    pitch = np.round((L[j, 0] - L[i, 0]) / (PATTERN_EVEN_IN / 2)).astype(np.int64)
    key = lambda line, p: line * 1000 + p + 1           # noqa: E731

    def follows(start_i, live):
        """which steps go on: the line they end at starts another live step of the same pitch"""
        keys = np.unique(key(start_i[live], pitch[live]))
        return np.isin(key(j, pitch), keys) | np.isin(key(j, pitch - 1), keys) | np.isin(key(j, pitch + 1), keys)
    live = np.ones(len(i), dtype=bool)
    for _ in range(PATTERN_LINES - 2):
        live = live & follows(i, live)
    # `live` steps start a run of enough lines; every step reached from one belongs to it
    part = live.copy()
    for _ in range(PATTERN_LINES - 2):
        ends = np.unique(key(j[part], pitch[part]))
        part |= np.isin(key(i, pitch), ends) | np.isin(key(i, pitch - 1), ends) | np.isin(key(i, pitch + 1), ends)
    out[order[i[part]]] = True
    out[order[j[part]]] = True
    return out


def building_runs(across: np.ndarray) -> List[Tuple[float, float]]:
    """[(lo, hi)] of the building, or of each plan on the paper, along one direction. `across`: where along it the samples of
    the lines running that way lie, so a strip's count is the lines crossed there (MASS_SHARE)."""
    if not len(across):
        return []
    lo = float(across.min())
    c = np.bincount(((across - lo) / MASS_BIN_IN).astype(int)).astype(float)
    ok = c >= MASS_SHARE * np.percentile(c[c > 0], 80)
    at = np.flatnonzero(ok)
    if not len(at):
        return []
    cut = np.flatnonzero(np.diff(at) > 3)               # a gap of two strips is a gap in the lines, not between two plans
    parts = [(at[a], at[b]) for a, b in zip(np.r_[0, cut + 1], np.r_[cut, len(at) - 1])]
    mass = [c[a:b + 1].sum() for a, b in parts]
    return [(lo + a * MASS_BIN_IN, lo + (b + 1) * MASS_BIN_IN) for (a, b), m in zip(parts, mass) if m >= MASS_SECOND * max(mass)]


def outline_of(P: np.ndarray, runs_here: Sequence[Tuple[float, float]], runs_along: Sequence[Tuple[float, float]]) -> np.ndarray:
    """Which samples [(pos, along, ..)] of one direction lie at the building's outline or beside the building: within
    OUTLINE_BAND_IN of the first or the last line met on the way across it, strip by strip, so an L keeps its shape."""
    out = np.ones(len(P), dtype=bool)
    if not len(P):
        return out
    slack = MASS_BIN_IN
    along = np.zeros(len(P), dtype=bool)
    for lo, hi in runs_along:
        along |= (P[:, 1] >= lo - slack) & (P[:, 1] <= hi + slack)
    b = ((P[:, 1] - P[:, 1].min()) / OUTLINE_BIN_IN).astype(int)
    n = int(b.max()) + 1
    for lo, hi in runs_here:
        m = along & (P[:, 0] >= lo - slack) & (P[:, 0] <= hi + slack)
        if not m.any():
            continue
        first, last = np.full(n + 4, np.inf), np.full(n + 4, -np.inf)
        np.minimum.at(first, b[m] + 2, P[m, 0])
        np.maximum.at(last, b[m] + 2, P[m, 0])
        # a door or a window leaves a gap in the wall: the strips beside say where it runs
        first = np.min([first[i:n + i] for i in range(5)], axis=0)
        last = np.max([last[i:n + i] for i in range(5)], axis=0)
        out[m] = (P[m, 0] <= first[b[m]] + OUTLINE_BAND_IN) | (P[m, 0] >= last[b[m]] - OUTLINE_BAND_IN)
    return out


def rectangles(H: np.ndarray, V: np.ndarray, lo: float, hi: float, snap: float) -> np.ndarray:
    """Closed axis rectangles with both sides in [lo, hi]: [(cx, cy, w, h)].
    Each side must be drawn (one segment covering it)."""
    if not len(H) or not len(V):
        return np.zeros((0, 4))
    H = H[(H[:, 2] - H[:, 1] >= lo - snap) & (H[:, 2] - H[:, 1] <= hi + snap)]
    V = V[(V[:, 2] - V[:, 1] >= lo - snap) & (V[:, 2] - V[:, 1] <= hi + snap)]
    vx = np.argsort(V[:, 0])
    Vx, V0, V1 = (v.tolist() for v in V[vx, :3].T)
    groups: Dict[Tuple[int, int], List[Tuple[float, float, float]]] = {}
    for y, x0, x1 in H.tolist():
        groups.setdefault((int(round(x0 / snap)), int(round(x1 / snap))), []).append((y, x0, x1))

    def side(x, y0, y1) -> bool:
        i = bisect.bisect_left(Vx, x - snap)
        while i < len(Vx) and Vx[i] <= x + snap:
            if V0[i] <= y0 + snap and V1[i] >= y1 - snap:
                return True
            i += 1
        return False

    out = []
    for g in groups.values():
        g.sort()
        for i, (y0, x0, x1) in enumerate(g):
            for y1, _a, _b in g[i + 1:]:
                if y1 - y0 < lo - snap:
                    continue
                if y1 - y0 > hi + snap:
                    break
                if side(x0, y0, y1) and side(x1, y0, y1):
                    out.append(((x0 + x1) / 2, (y0 + y1) / 2, x1 - x0, y1 - y0))
                    break
    if not out:
        return np.zeros((0, 4))
    R = np.array(out)
    keep = np.ones(len(R), dtype=bool)
    for i, j in cKDTree(R[:, :2]).query_pairs(2 * snap):
        if keep[i] and np.abs(R[i, 2:] - R[j, 2:]).max() <= 2 * snap:
            keep[j] = False
    return R[keep]


_GRID_NAME = re.compile(r"^(?:[A-HJ-NP-Z]{1,2}|\d{1,2}|[A-Z]\.?\d{1,2}|\d{1,2}\.\d)$")


def bubbles_of(drawings) -> List[Tuple[float, float, float]]:
    """[(cx, cy, radius)] of every circle drawn in curves that is the size of a grid bubble."""
    bubbles = []
    for d in drawings or ():
        curves = [it for it in d.get("items") or () if it[0] == "c"]
        if len(curves) < 2:
            continue
        pts = np.array([p for it in curves for p in (it[1], it[4])], dtype=float)
        lo, hi = pts.min(0), pts.max(0)
        w, h = hi - lo
        if 12.0 <= w <= 60.0 and abs(w - h) <= 0.15 * w:
            bubbles.append(((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, w / 2))
    return bubbles


def grid_lines(sheet: dict, H: np.ndarray, V: np.ndarray) -> List[Tuple[str, str, float]]:
    """[(name, "x"|"y", pos pt)]: a long line that ends at a bubble (a circle
    drawn in curves) holding a grid name. "x" is a vertical line at x = pos."""
    words = sheet.get("words") or ()
    bubbles = sheet["bubbles"] if sheet.get("bubbles") is not None else bubbles_of(sheet.get("drawings"))
    if not words or not bubbles:
        return []
    out = {}
    long_v = V[V[:, 2] - V[:, 1] >= 144.0] if len(V) else V
    long_h = H[H[:, 2] - H[:, 1] >= 144.0] if len(H) else H
    for cx, cy, r in bubbles:
        names = [t for t, x, y in words if math.hypot(x - cx, y - cy) <= 0.7 * r and _GRID_NAME.match(t)]
        if len(names) != 1:
            continue
        for axis, L, c, along in (("x", long_v, cx, cy), ("y", long_h, cy, cx)):
            if not len(L):
                continue
            near = (np.abs(L[:, 0] - c) <= 1.5) & ((np.abs(L[:, 1] - along) <= 2 * r + 6) | (np.abs(L[:, 2] - along) <= 2 * r + 6))
            if near.any():
                out.setdefault((names[0], axis), float(L[near][0, 0]))
    return [(n, a, p) for (n, a), p in out.items()]


def _bubble_lines(sheet: dict, rotation: int, ppi: float) -> Dict[str, List[float]]:
    """Where the lines that end at a grid bubble run, named or not: {"x": [inches], "y": [inches]} on the turned sheet."""
    bubbles = sheet["bubbles"] if sheet.get("bubbles") is not None else bubbles_of(sheet.get("drawings"))
    out: Dict[str, List[float]] = {"x": [], "y": []}
    if not bubbles:
        return out
    H, V = _axis_segments(np.asarray(sheet.get("segs") or (), dtype=float).reshape(-1, 4))
    for cx, cy, r in bubbles:
        for axis, L, c, along in (("x", V, cx, cy), ("y", H, cy, cx)):
            if not len(L):
                continue
            near = (np.abs(L[:, 0] - c) <= 1.5) & (np.minimum(np.abs(L[:, 1] - along), np.abs(L[:, 2] - along)) <= 2 * r + 6)
            near &= L[:, 2] - L[:, 1] >= r
            if near.any():
                p = quarter(np.array([[c, 0.0] if axis == "x" else [0.0, c]]), rotation)[0] / ppi
                new = axis if rotation in (0, 180) else ("y" if axis == "x" else "x")
                out[new].append(float(p[0] if new == "x" else p[1]))
    return out


class Features:
    """One sheet's evidence in REAL INCHES at `ppi` pt per inch, turned by
    `rotation` quarter turns."""

    def __init__(self, sheet: dict, ppi: float, rotation: int = 0):
        segs = np.asarray(sheet.get("segs") or (), dtype=float).reshape(-1, 4)
        corners = np.asarray(sheet.get("corners"), dtype=float).reshape(-1, 2) if sheet.get("corners") is not None else np.zeros((0, 2))
        # the drawing area: where the sheet's own corners are (the title block is already cut)
        if len(segs) and len(corners):
            hi_x = corners[:, 0].max() + 1.0
            segs = segs[(segs[:, 0] <= hi_x) & (segs[:, 2] <= hi_x)]
        page = sheet.get("page")
        if len(segs) and page:
            W, H0 = page
            dx, dy = np.abs(segs[:, 2] - segs[:, 0]), np.abs(segs[:, 3] - segs[:, 1])
            near = ((np.maximum(segs[:, 0], segs[:, 2]) < FRAME_MARGIN_PT) | (np.minimum(segs[:, 0], segs[:, 2]) > W - FRAME_MARGIN_PT)
                    | (np.maximum(segs[:, 1], segs[:, 3]) < FRAME_MARGIN_PT) | (np.minimum(segs[:, 1], segs[:, 3]) > H0 - FRAME_MARGIN_PT))
            segs = segs[~(near | (dx > FRAME_SHARE * W) | (dy > FRAME_SHARE * H0))]
        if rotation:
            segs = np.hstack([quarter(segs[:, :2], rotation), quarter(segs[:, 2:], rotation)])
            corners = quarter(corners, rotation)
        self.ink = segs / ppi                             # every line it draws, straight or slanting (plan_shift)
        H, V = _axis_segments(segs)
        self.corners = corners / ppi
        H, V = H / ppi, V / ppi
        # a segment's snapping is paper precision, never more than an inch
        snap = min(1.0, 0.6 / ppi)
        R = rectangles(H, V, COLUMN_MIN_IN, COLUMN_MAX_IN, snap)
        self.columns = R
        self.lines = {"x": lines_of(V, 2.0, LINE_MIN_IN), "y": lines_of(H, 2.0, LINE_MIN_IN)}
        self.pieces = {"x": dashed(lines_of(V, 2.0, PIECE_MIN_IN)), "y": dashed(lines_of(H, 2.0, PIECE_MIN_IN))}
        self.pieces = {ax: L[~patterned(L)] for ax, L in self.pieces.items()}
        self.samples = {ax: samples_of(self.pieces[ax]) for ax in ("x", "y")}
        # which samples lie at the outline of the building (`edge`), and which are walls inside it (`own`): neither its
        # outline nor its grid, both of which are the frame again
        self.runs = {"x": building_runs(self.samples["y"][:, 1]), "y": building_runs(self.samples["x"][:, 1])}
        self.edge = {ax: outline_of(self.samples[ax], self.runs[ax], self.runs[other]) for ax, other in (("x", "y"), ("y", "x"))}
        at = _bubble_lines(sheet, rotation, ppi)
        self.own = {}
        for i, ax in enumerate(("x", "y")):
            L = self.pieces[ax]
            grid = np.zeros(len(L), dtype=bool)
            if len(at[ax]):
                grid |= np.abs(L[:, 0][:, None] - np.asarray(at[ax])[None, :]).min(1) <= GRID_LINE_IN if len(L) else False
            if len(R) and len(L):
                grid |= ((np.abs(L[:, 0][:, None] - R[None, :, i]) <= GRID_LINE_IN) & (L[:, 1][:, None] <= R[None, :, 1 - i])
                         & (L[:, 2][:, None] >= R[None, :, 1 - i])).sum(1) >= 2
            self.own[ax] = ~self.edge[ax] & ~(grid[self.samples[ax][:, 2].astype(int)] if len(L) else np.zeros(0, dtype=bool))
        self._line_trees: Dict[str, Any] = {}
        grids = []
        if sheet.get("words") and (sheet.get("drawings") or sheet.get("bubbles")):
            h0, v0 = _axis_segments(np.asarray(sheet.get("segs") or (), dtype=float).reshape(-1, 4))
            for name, axis, pos in grid_lines(sheet, h0, v0):
                p = quarter(np.array([[pos, 0.0] if axis == "x" else [0.0, pos]]), rotation)[0] / ppi
                new_axis = axis if rotation in (0, 180) else ("y" if axis == "x" else "x")
                grids.append((name, new_axis, float(p[0] if new_axis == "x" else p[1])))
        self.grids = grids
        self._tree = None
        self._column_tree = None
        self._column_sides = None

    def line_tree(self, ax: str):
        """The samples of one direction, the across-line axis stretched so that a
        square search is LINE_MATCH_IN across and SAMPLE_IN along."""
        if ax not in self._line_trees:
            P = self.samples[ax][:, :2]
            self._line_trees[ax] = cKDTree(P * np.array([SAMPLE_IN / LINE_MATCH_IN, 1.0])) if len(P) else None
        return self._line_trees[ax]

    def strokes(self, ax: str) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """The samples column by column: (pos, along, the line each is of), and how many samples each line has."""
        kept = self.__dict__.setdefault("_strokes", {})
        if ax not in kept:
            pos, along, line = (np.ascontiguousarray(v) for v in self.samples[ax].T)
            line = line.astype(int)
            kept[ax] = pos, along, line, np.bincount(line, minlength=len(self.pieces[ax]))
        return kept[ax]

    def coarse(self, ax: str) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        """(pos, along, line) of every COARSE_STEP-th sample."""
        kept = self.__dict__.setdefault("_coarse", {})
        if ax not in kept:
            kept[ax] = tuple(np.ascontiguousarray(v[::COARSE_STEP]) for v in self.strokes(ax)[:3])
        return kept[ax]

    def near(self, what: str, x: np.ndarray, y: np.ndarray, t: Sequence[float]) -> np.ndarray:
        """The points (x, y) - t that have a sample of the lines `what` ("x", "y": pos and along) or a corner ("corners") near enough for its
        search to find one, with a few that have none: most points of a sheet laid at a wrong place have none, and need no search."""
        kept = self.__dict__.setdefault("_grounds", {})
        if what not in kept:
            kept[what] = (_ground(self.corners, np.full(2, reg.ANCHOR_MATCH_RADIUS_IN)) if what == "corners" else
                          _ground(self.samples[what][:, :2], np.array([LINE_MATCH_IN, SAMPLE_IN])))
        lo, per, cells = kept[what]
        c = [np.clip((v * p - (l + d) * p).astype(np.int32), 0, n - 1) for v, l, d, p, n in zip((x, y), lo, t, per, cells.shape)]
        return np.flatnonzero(cells.ravel()[c[0] * cells.shape[1] + c[1]])      # the cells of the rim are never held

    @property
    def column_sides(self) -> Dict[str, np.ndarray]:
        """Which samples run along the sides of the sheet's columns."""
        if self._column_sides is None:
            self._column_sides = _sides_of(self.columns, self)
        return self._column_sides

    @property
    def column_tree(self):
        if self._column_tree is None:
            self._column_tree = cKDTree(self.columns[:, :2])
        return self._column_tree

    @property
    def tree(self):
        if self._tree is None:
            self._tree = cKDTree(self.corners) if len(self.corners) else None
        return self._tree


def _ground(P: np.ndarray, reach: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(corner, cells an inch, cells) of the ground round the points P, in cells a little over `reach` (or larger, GROUND_MOST of them at
    most): every place within `reach` of a point is in one that is True, which is the cell of the point or one beside it."""
    lo = P.min(0) - 3 * reach
    size = 1.001 * reach
    while float(np.prod((P.max(0) + 3 * reach - lo) / size + 2)) > GROUND_MOST:
        size = 2 * size
    cells = np.zeros(np.ceil((P.max(0) + 3 * reach - lo) / size).astype(int) + 2, dtype=bool)
    c = np.floor((P - lo) * (1.0 / size)).astype(np.int64)
    for u in (-1, 0, 1):
        for v in (-1, 0, 1):
            cells[np.maximum(c[:, 0] + u, 0), np.maximum(c[:, 1] + v, 0)] = True
    return lo, 1.0 / size, cells


def _features(sheet: dict, ppi: float, rotation: int) -> Features:
    """Features(), read once per sheet, scale and turn (the standard scales are
    tried one after another on the same two sheets)."""
    cache = sheet.setdefault("_features", {})
    key = (round(float(ppi), 9), int(rotation))
    if key not in cache:
        cache[key] = Features(sheet, ppi, rotation)
    return cache[key]


# ── candidate placements: t with  other = arch + t  (inches) ───────────────

class _Apart:
    """The votes b - a of every b with every a, row by row of b, without writing the millions of them out."""

    def __init__(self, b: np.ndarray, a: np.ndarray):
        self.b, self.a = np.ascontiguousarray(b), np.ascontiguousarray(a)

    def __len__(self):
        return len(self.b) * len(self.a)

    def ends(self) -> Tuple[float, float]:              # subtracting keeps the order, rounded or not
        return float(self.b.min() - self.a.max()), float(self.b.max() - self.a.min())

    def parts(self):
        step = max(1, VOTES_AT_ONCE // len(self.a))
        for k in range(0, len(self.b), step):
            yield k * len(self.a), (self.b[k:k + step, None] - self.a[None]).ravel()

    def at(self, k: np.ndarray) -> np.ndarray:
        return self.b[k // len(self.a)] - self.a[k % len(self.a)]


class _Listed:
    """The votes of a list."""

    def __init__(self, v: np.ndarray):
        self.v = np.ascontiguousarray(v)

    def __len__(self):
        return len(self.v)

    def ends(self) -> Tuple[float, float]:
        return float(self.v.min()), float(self.v.max())

    def parts(self):
        for k in range(0, len(self.v), VOTES_AT_ONCE):
            yield k, self.v[k:k + VOTES_AT_ONCE]

    def at(self, k: np.ndarray) -> np.ndarray:
        return self.v[k]


def _peaks(T, W: Optional[np.ndarray] = None, cell: float = 2.0,
           n: int = CANDIDATES_PER_SOURCE, sep: float = DISTINCT_IN) -> List[np.ndarray]:
    """The n best separated peaks of a cloud of shift votes: [(x, y)], or its columns one by one (millions are read faster so)."""
    V = [_Listed(T[:, i]) for i in range(T.shape[1])] if isinstance(T, np.ndarray) else [v if isinstance(v, _Apart) else _Listed(v) for v in T]
    if not len(V[0]):
        return []
    out: List[np.ndarray] = []
    # two half-offset lattices, so no peak is split by a cell edge: (each vote's cell, the held cells, what each holds)
    lattices, vals = [], []
    ends = [v.ends() for v in V]
    low = [math.floor(lo / cell) * cell for lo, _hi in ends]             # from here every vote is positive, and cutting off is rounding down
    for off in (0.0, cell / 2):
        # one integer per cell: sorting 2-D rows is many times slower. Written a stretch of votes at a time, which stays in the processor's cache
        key, size = np.empty(len(V[0]), dtype=np.int64), 1
        for i, (v, lo) in enumerate(zip(V, low)):
            base, per = lo - off, 1.0 / cell
            n_i = int((ends[i][1] - base) * per) + 1    # the cell of the farthest vote
            for k0, part in v.parts():
                k = ((part - base) * per).astype(np.int64)
                here = key[k0:k0 + len(k)]
                if i:
                    here *= n_i
                    here += k
                else:
                    here[:] = k
            size *= n_i
        if size <= min(DENSE_CELLS, 8 * len(key)):     # number the held cells in place: no sort of millions of votes
            count = np.bincount(key)
            cells = np.flatnonzero(count)
            s = (count if W is None else np.bincount(key, weights=W))[cells]
        else:
            _u, key = np.unique(key, return_inverse=True)
            key = key.ravel()
            s = np.bincount(key, weights=W)
            cells = np.arange(len(s))
        lattices.append((key, cells))
        vals.append(s.astype(float))
    S = np.concatenate(vals)
    first = len(vals[0])

    def centres(pick: np.ndarray) -> np.ndarray:
        """The mean vote of each picked cell (`pick` in order): only the votes in those cells are read."""
        C = np.zeros((len(pick), len(V)))
        for n_l, (key, cells) in enumerate(lattices):
            here = (pick < first) == (n_l == 0)
            if not here.any():
                continue
            mine = cells[pick[here] - (0 if n_l == 0 else first)]
            held = np.zeros(int(cells[-1]) + 1, dtype=bool)
            held[mine] = True
            at_v = np.concatenate([np.flatnonzero(held[key[k:k + VOTES_AT_ONCE]]) + k for k in range(0, len(key), VOTES_AT_ONCE)])
            slot = np.searchsorted(mine, key[at_v])
            w = np.ones(len(at_v)) if W is None else W[at_v]
            total = np.bincount(slot, weights=w, minlength=len(mine))
            C[here] = np.stack([np.bincount(slot, weights=w * v.at(at_v), minlength=len(mine)) / total for v in V], 1)
        return C
    # the best first, ties in cell order; the few best cells are nearly always enough, so the rest are sorted only if not
    for most in (*PEAKS_READ, len(S)):
        if most >= len(S):
            pick = np.arange(len(S))
        else:
            pick = np.flatnonzero(S >= np.partition(S, len(S) - most)[len(S) - most])
        C = centres(pick)
        order = np.argsort(-S[pick], kind="stable")
        C, out = C[order], []
        apart = np.ones(len(C), dtype=bool)              # farther than `sep` from every one taken
        while len(out) < n:
            i = int(apart.argmax())
            if not apart[i]:
                break
            out.append(C[i])
            apart &= np.abs(C - C[i]).max(1) > sep
        if len(out) >= n or len(pick) == len(S):
            break
    return out


def candidates(a: Features, o: Features) -> List[np.ndarray]:
    out: List[np.ndarray] = []
    # columns of the same size
    if len(a.columns) and len(o.columns):
        d = []
        for c in o.columns:
            same = np.abs(a.columns[:, 2:] - c[2:]).max(1) <= COLUMN_SIZE_IN
            d.append(c[:2] - a.columns[same, :2])
        out += _peaks(np.vstack(d))
    # wall lines, each axis by itself, then paired
    axis_peaks = {}
    for ax in ("x", "y"):
        A, B = a.lines[ax], o.lines[ax]
        if not len(A) or not len(B):
            axis_peaks[ax] = []
            continue
        W = np.minimum(B[:, None, 2] - B[:, None, 1], (A[:, 2] - A[:, 1])[None, :]).reshape(-1)
        axis_peaks[ax] = [p[0] for p in _peaks([_Apart(B[:, 0], A[:, 0])], W, cell=1.0, n=8)]
    out += [np.array([x, y]) for x in axis_peaks["x"] for y in axis_peaks["y"]]
    # drawn corners
    if len(a.corners) and len(o.corners):
        step = max(1, len(o.corners) // 1500)
        step_a = max(1, len(a.corners) // 4000)
        out += _peaks([_Apart(o.corners[::step, i], a.corners[::step_a, i]) for i in (0, 1)])
    # grid names: each shared name fixes one axis
    gx = [o_p - a_p for n, ax, o_p in o.grids for m, bx, a_p in a.grids if n == m and ax == bx == "x"]
    gy = [o_p - a_p for n, ax, o_p in o.grids for m, bx, a_p in a.grids if n == m and ax == bx == "y"]
    if gx and gy:
        out.append(np.array([float(np.median(gx)), float(np.median(gy))]))
    return out


# ── reading one placement ──────────────────────────────────────────────────

def match_columns(a: Features, o: Features, t, mask: Optional[list] = None) -> Tuple[np.ndarray, np.ndarray]:
    """(residual vectors o - (a + t), arch centres) of the columns matched one to
    one; with `mask` (a list) the other sheet's matched columns are marked in it."""
    if mask is not None:
        mask.append(np.zeros(len(o.columns), dtype=bool))
    if not len(a.columns) or not len(o.columns):
        return np.zeros((0, 2)), np.zeros((0, 2))
    tree = a.column_tree
    used, res, at = set(), [], []
    d, j = tree.query(o.columns[:, :2] - t, k=min(4, len(a.columns)), distance_upper_bound=COLUMN_MATCH_IN)
    d, j = d.reshape(len(o.columns), -1), j.reshape(len(o.columns), -1)
    order = np.argsort(d[:, 0], kind="stable")
    for i in order[np.isfinite(d[order, 0])]:           # the nearest first: a column with none near has no other either
        for dist, jj in zip(d[i].tolist(), j[i].tolist()):
            if not math.isfinite(dist) or jj in used:
                continue
            if np.abs(a.columns[jj, 2:] - o.columns[i, 2:]).max() > COLUMN_SIZE_IN:
                continue
            used.add(jj)
            if mask is not None:
                mask[-1][i] = True
            res.append(o.columns[i, :2] - t - a.columns[jj, :2])
            at.append(a.columns[jj, :2])
            break
    return np.array(res).reshape(-1, 2), np.array(at).reshape(-1, 2)


def runs(ok: np.ndarray, line: np.ndarray, least: int) -> np.ndarray:
    """`ok` kept only where at least `least` samples in a row of one line are ok."""
    if not len(ok):
        return ok
    at, long = _stretches(ok, line)
    return np.repeat(ok[at] & (long >= least), long)


def _stretches(ok: np.ndarray, line: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """(where each stretch of samples in a row of one line that are alike starts, how many it has)."""
    start = np.ones(len(ok), dtype=bool)
    np.not_equal(ok[1:], ok[:-1], out=start[1:])
    start[1:] |= line[1:] != line[:-1]
    at = np.flatnonzero(start)
    return at, np.diff(at, append=len(ok))


def _medians(v: np.ndarray, line: np.ndarray, start: np.ndarray, n: np.ndarray) -> np.ndarray:
    """The median of `v` over each picked line's samples (`start`, `n` in the order of `line`), all at once."""
    if not len(n):
        return np.zeros(0)
    s = v[np.lexsort((v, line))]
    return (s[start + (n - 1) // 2] + s[start + n // 2]) / 2


def _near_map(A: Optional[np.ndarray]) -> Optional[Tuple[np.ndarray, np.ndarray]]:
    """(corner, cells) of the ground within a line's match of the plan's samples of one direction, MAP_CELLS inches a cell:
    where hundreds of candidates are only ranked, looking up a cell does for a search."""
    if A is None or not len(A):
        return None
    P = A[:, :2]
    reach = np.array([LINE_MATCH_IN, SAMPLE_IN])
    lo = P.min(0) - 2 * reach
    shape = np.ceil((P.max(0) + 2 * reach - lo) / MAP_CELLS).astype(int) + 1
    if float(shape[0]) * float(shape[1]) > MAP_MOST:
        return None
    cells = np.zeros(int(shape[0] * shape[1]), dtype=bool)
    at = np.floor((P - lo) / MAP_CELLS).astype(np.int64)
    span = np.ceil(reach / MAP_CELLS).astype(int)
    for u in range(-span[0], span[0] + 1):
        for v in range(-span[1], span[1] + 1):
            c = at + (u, v)
            ok = (np.abs((c + 0.5) * MAP_CELLS + lo - P) <= reach).all(1)
            cells[c[ok, 0] * shape[1] + c[ok, 1]] = True
    return lo, cells.reshape(shape)


def screen(a: Features, o: Features, t, maps: Optional[Dict[str, Any]] = None) -> Tuple[int, float, int]:
    """(columns, inches of linework, corners) a candidate explains, read on every COARSE_STEP-th sample: it only says
    which candidates are worth reading properly. `maps`: the plan's _near_map of each direction."""
    cols = 0
    if len(a.columns) and len(o.columns):
        d, j = a.column_tree.query(o.columns[:, :2] - t, distance_upper_bound=COLUMN_MATCH_IN)
        ok = np.isfinite(d)
        cols = int(len(np.unique(j[ok][np.abs(a.columns[j[ok], 2:] - o.columns[ok, 2:]).max(1) <= COLUMN_SIZE_IN])))
    length = 0
    for i, ax in enumerate(("x", "y")):
        B, tree = o.samples[ax], a.line_tree(ax)
        if tree is None or not len(B):
            continue
        pos, along, line = o.coarse(ax)
        near = (maps or {}).get(ax)
        if near is not None:
            lo, cells = near
            c, r = (np.floor(((v - d) - l) / m) for v, d, l, m in zip((pos, along), (t[i], t[1 - i]), lo, MAP_CELLS))
            at = np.flatnonzero((c >= 0) & (c < cells.shape[0]) & (r >= 0) & (r < cells.shape[1]))
            on = np.zeros(len(pos), dtype=bool)
            on[at] = cells.ravel()[c[at].astype(np.int64) * cells.shape[1] + r[at].astype(np.int64)]
        else:
            q = np.stack([pos - t[i], along - t[1 - i]], 1)
            d, _j = tree.query(q * np.array([SAMPLE_IN / LINE_MATCH_IN, 1.0]), p=np.inf, distance_upper_bound=SAMPLE_IN,
                               workers=WORKERS)
            on = np.isfinite(d)
        at, long = _stretches(on, line)
        length += int(long[on[at] & (long >= math.ceil(RUN_MIN_IN / SAMPLE_IN / COARSE_STEP))].sum())
    return cols, length * SAMPLE_IN * COARSE_STEP, corner_count(a, o, t)[0]


#: the maps of the plan read last (weakly held): its four turns and the next scale ask for the same ones
_LAST_MAPS: Tuple[Any, Dict[str, Any]] = (lambda: None, {})


def _maps_of(a: Features) -> Dict[str, Any]:
    global _LAST_MAPS
    of, maps = _LAST_MAPS
    if of() is not a:
        maps = {ax: _near_map(a.samples[ax]) for ax in ("x", "y")}
        _LAST_MAPS = (weakref.ref(a, _forget_maps), maps)
    return maps


def _forget_maps(ref) -> None:
    global _LAST_MAPS
    if _LAST_MAPS[0] is ref:
        _LAST_MAPS = (lambda: None, {})


def screened(a: Features, o: Features) -> List[Tuple[np.ndarray, Tuple[int, float, int]]]:
    kept = o.__dict__.setdefault("_screened", {}).get(id(a))
    if kept is not None and kept[0]() is a:             # weakly: a sheet read once must not keep every plan it was tried on
        return kept[1]
    seen: List[np.ndarray] = []
    for t in candidates(a, o):
        if not any(np.abs(t - s).max() <= 1.0 for s in seen):
            seen.append(t)
    maps = _maps_of(a)
    got = [(t, screen(a, o, t, maps)) for t in seen]
    o._screened[id(a)] = (weakref.ref(a), got)
    return got


def match_lines(a: Features, o: Features, t) -> Dict[str, Any]:
    """Per axis: which samples of the other sheet's linework lie on the arch
    sheet's, and, per line with most of itself there, its residual."""
    out: Dict[str, Any] = {}
    for i, ax in enumerate(("x", "y")):
        B, tree = o.samples[ax], a.line_tree(ax)
        empty = {"res": np.zeros(0), "pos": np.zeros(0), "mid": np.zeros(0), "mask": np.zeros(len(B), dtype=bool),
                 "frame": np.zeros(len(B), dtype=bool), "share": 0.0, "length": 0.0, "n": 0}
        out[ax] = empty
        if tree is None or not len(B):
            continue
        pos_o, along_o, line_of, whole = o.strokes(ax)
        at = a.near(ax, pos_o, along_o, (t[i], t[1 - i]))
        q = np.stack([pos_o[at] - t[i], along_o[at] - t[1 - i]], 1)
        d, j = tree.query(q * np.array([SAMPLE_IN / LINE_MATCH_IN, 1.0]), p=np.inf,
                          distance_upper_bound=SAMPLE_IN, workers=WORKERS)
        found = np.isfinite(d)
        at, q, j = at[found], q[found], j[found]        # the samples that lie on one of the plan's, and which
        if not len(at):
            continue
        ok = np.zeros(len(B), dtype=bool)
        ok[at] = True
        A = a.samples[ax]
        line = line_of[at]
        r = q[:, 0] - A[j, 0]
        per = np.bincount(line, minlength=len(o.pieces[ax]))
        pick = np.nonzero((per >= whole / 2) & (per * SAMPLE_IN >= RUN_MIN_IN))[0]
        whole_there = np.zeros(len(per), dtype=bool)
        whole_there[pick] = True
        k = whole_there[line]                           # only the lines that lie there whole are asked for their middle
        starts = np.cumsum(per[pick]) - per[pick]
        res, pos, mid = (_medians(v[k], line[k], starts, per[pick]) for v in (r, A[j, 0], q[:, 1]))
        # only an unbroken stretch counts: a crossing or a hatch stroke that happens to lie there does not
        hit = runs(ok, line_of, int(RUN_MIN_IN / SAMPLE_IN))
        frame = np.zeros(len(B), dtype=bool)
        frame[at] = ~a.own[ax][j]
        out[ax] = {"res": res, "pos": pos, "mid": mid, "mask": hit, "frame": frame,
                   "share": float(hit.mean()), "length": float(hit.sum() * SAMPLE_IN), "n": len(res)}
    return out


def corner_count(a: Features, o: Features, t) -> Tuple[int, np.ndarray, np.ndarray]:
    if a.tree is None or not len(o.corners):
        return 0, np.zeros((0, 2)), np.zeros(len(o.corners), dtype=bool)
    at = a.near("corners", o.corners[:, 0], o.corners[:, 1], t)
    q = o.corners[at] - t
    d, j = a.tree.query(q, distance_upper_bound=reg.ANCHOR_MATCH_RADIUS_IN)
    found = np.isfinite(d)
    ok = np.zeros(len(o.corners), dtype=bool)
    ok[at[found]] = True
    return int(found.sum()), q[found] - a.corners[j[found]], ok


def grid_match(a: Features, o: Features, t) -> Tuple[int, int, List[float]]:
    """(names that agree, names that disagree, residuals)."""
    ag = bad = 0
    res = []
    for n, ax, p in o.grids:
        for m, bx, q in a.grids:
            if n == m and ax == bx:
                r = p - q - t[0 if ax == "x" else 1]
                if abs(r) <= COLUMN_MATCH_IN:
                    ag += 1
                    res.append(r)
                else:
                    bad += 1
    return ag, bad, res


def refine(a: Features, o: Features, t: np.ndarray) -> np.ndarray:
    """The shift the structural features themselves want (columns and walls;
    corners only where neither speaks)."""
    for _ in range(3):
        cres, _at = match_columns(a, o, t)
        L = match_lines(a, o, t)
        step = np.zeros(2)
        for i, ax in enumerate(("x", "y")):
            r = list(cres[:, i]) + list(L[ax]["res"])
            if not r:
                _n, kres, _m = corner_count(a, o, t)
                r = list(kres[:, i])
            if r:
                step[i] = float(np.median(r))
        t = t + step
        if np.abs(step).max() < 1e-3:
            break
    return t


def _sides_of(cols: np.ndarray, o: Features) -> Dict[str, np.ndarray]:
    """Which samples of the sheet's linework run along the sides of these of its columns."""
    out = {}
    for i, ax in enumerate(("x", "y")):
        B, on = o.samples[ax], np.zeros(len(o.samples[ax]), dtype=bool)
        for c in cols:
            on |= ((np.abs(np.abs(B[:, 0] - c[i]) - c[2 + i] / 2) <= 1.0) & (np.abs(B[:, 1] - c[1 - i]) <= c[3 - i] / 2 + 1.0))
        out[ax] = on
    return out


def read_placement(a: Features, o: Features, t: np.ndarray) -> Dict[str, Any]:
    cmask: list = []
    cres, cat = match_columns(a, o, t, cmask)
    L = match_lines(a, o, t)
    n_k, kres, kmask = corner_count(a, o, t)
    ag, bad, gres = grid_match(a, o, t)
    edge = np.concatenate([o.edge["x"], o.edge["y"]])
    hit = np.concatenate([L["x"]["mask"], L["y"]["mask"]])
    # the sides of a column that stands on the plan's column are that column again, never a wall as well
    sides = _sides_of(o.columns[cmask[0]], o)
    # ... and what lies on the plan's own outline or grid says no more than those do
    inner = {ax: L[ax]["mask"] & o.own[ax] & ~L[ax]["frame"] & ~sides[ax] for ax in ("x", "y")}
    wall = np.concatenate([inner["x"], inner["y"]])
    P = np.vstack([o.samples["x"][:, :2], o.samples["y"][:, [1, 0]]])
    return {"t": t, "columns": len(cres), "column_res": cres, "column_at": cat, "lines": L,
            "outline": int((hit & edge).sum()), "walls": int(wall.sum()), "inner": inner,
            "wall_share": min(L["x"]["share"], L["y"]["share"]),
            "corners": n_k, "corner_res": kres, "grid": ag - bad, "grid_bad": bad, "grid_res": gres,
            "sets": {"columns": o.columns[cmask[0], :2], "outline": P[hit & edge], "walls": P[wall], "sides": P[np.concatenate([sides["x"], sides["y"]])],
                     "corners": o.corners[kmask]}}


KINDS = ("grid", "columns", "outline", "walls", "corners")


def _speaks(kind: str, p: dict, o: Features) -> bool:
    """Has this placement enough of this kind of evidence to say anything?"""
    if kind == "grid":
        return p["grid"] >= 2 and not p["grid_bad"]
    if kind == "columns":
        return p["columns"] >= MIN_COLUMNS and p["columns"] >= MIN_COLUMN_SHARE * min(len(o.columns), 40)
    if kind in ("outline", "walls"):
        # enough of it, and it must hold in both directions: lines of one direction fix one axis only
        edge = {ax: o.edge[ax] if kind == "outline" else o.own[ax] for ax in ("x", "y")}
        got = {ax: int((p["lines"][ax]["mask"] & edge[ax] if kind == "outline" else p["inner"][ax]).sum()) for ax in ("x", "y")}
        return (min(got.values()) * SAMPLE_IN >= MIN_WALL_IN / 4
                and sum(got.values()) >= MIN_WALL_SHARE * max(int(edge["x"].sum() + edge["y"].sum()), 1))
    return p["corners"] >= reg.MIN_ANCHORS


def on_the_sheet(points: np.ndarray, rotation: int) -> np.ndarray:
    """Turned points as one number each for the place on the UNTURNED sheet, so
    that placements of different turns can be compared piece by piece."""
    p = np.round(quarter(points, -rotation) / SAMPLE_IN).astype(np.int64)
    return np.unique((p[:, 0] + (1 << 30)) * (1 << 31) + (p[:, 1] + (1 << 30)))


def only(kind: str, p: dict, q: dict) -> Tuple[int, int]:
    """(what `p` explains of the other sheet and `q` does not, the reverse)."""
    if kind == "grid":
        d = p["grid"] - q["grid"]
        return max(d, 0), max(-d, 0)
    a, b = p["explained"][kind], q["explained"][kind]
    if kind == "walls":     # the side of a column that stands on the plan's in one placement is no wall of the other
        a, b = (np.setdiff1d(x, y["explained"]["sides"], assume_unique=True) for x, y in ((a, q), (b, p)))
    both = len(np.intersect1d(a, b, assume_unique=True))
    return len(a) - both, len(b) - both


def holdout(best: dict) -> Optional[float]:
    """The matched columns and lines are split into two halves by where they
    lie; the shift fitted on one half is applied to the other. The worse of the
    two median disagreements, inches. None when either half cannot fix both axes."""
    worst = 0.0
    obs = {0: [], 1: []}          # axis -> [(across position, residual)]
    for (rx, ry), (x, y) in zip(best["column_res"], best["column_at"]):
        obs[0].append((x + 0.37 * y, rx))
        obs[1].append((y + 0.37 * x, ry))
    for i, ax in enumerate(("x", "y")):
        L = best["lines"][ax]
        for pos, mid, r in zip(L["pos"], L["mid"], L["res"]):
            obs[i].append((pos + 0.37 * mid, r))
    for i in (0, 1):
        v = sorted(obs[i])
        if len(v) < 4:
            return None
        # alternate blocks across the sheet: each half spans the whole plan
        block = max(1, len(v) // 8)
        first = [r for j, (_s, r) in enumerate(v) if (j // block) % 2 == 0]
        second = [r for j, (_s, r) in enumerate(v) if (j // block) % 2 == 1]
        if not first or not second:
            return None
        worst = max(worst, abs(float(np.median(first)) - float(np.median(second))))
        for part, fit in ((first, float(np.median(second))), (second, float(np.median(first)))):
            worst = max(worst, abs(float(np.median(np.array(part) - fit))))
    return float(worst)


def fitted_scale(best: dict) -> Optional[float]:
    """The scale the matched features want on top of the one applied, minus 1:
    the slope of residual against position, both axes together."""
    pos, res = {0: [], 1: []}, {0: [], 1: []}
    for (rx, ry), (x, y) in zip(best["column_res"], best["column_at"]):
        pos[0].append(x), res[0].append(rx), pos[1].append(y), res[1].append(ry)
    for i, ax in enumerate(("x", "y")):
        pos[i] += list(best["lines"][ax]["pos"])
        res[i] += list(best["lines"][ax]["res"])
    num = den = 0.0
    for i in (0, 1):
        if len(pos[i]) < 2:
            continue
        p = np.array(pos[i]) - np.mean(pos[i])
        r = np.array(res[i]) - np.mean(res[i])
        num += float((p * r).sum())
        den += float((p * p).sum())
    return num / den if den > 0 else None


def spread_of(best: dict, o: Features) -> float:
    pts = [p for p in best["column_at"]]
    for i, ax in enumerate(("x", "y")):
        L = best["lines"][ax]
        for pos, mid in zip(L["pos"], L["mid"]):
            pts.append((pos, mid) if i == 0 else (mid, pos))
    if len(pts) < 2:
        return 0.0
    got = np.ptp(np.array(pts), axis=0)
    whole = []
    if len(o.columns):
        whole += [c[:2] - best["t"] for c in o.columns]
    for i, ax in enumerate(("x", "y")):
        for p, lo, hi in o.lines[ax]:
            q, m = p - best["t"][i], (lo + hi) / 2 - best["t"][1 - i]
            whole.append((q, m) if i == 0 else (m, q))
    if not whole:
        return 0.0
    want = np.ptp(np.array(whole), axis=0)
    return float(np.min(got / np.maximum(want, 1e-9)))


def enough_kinds(kinds, floors: bool = False) -> bool:
    """Two kinds of evidence, one of them a floor's own (OWN_KINDS). Two floors of one building (`floors`) share no wall for
    certain: there the columns and the building's outline, each better here than anywhere else, fix the shift."""
    k = set(kinds or ())
    return (len(k) >= 2 and bool(OWN_KINDS & k)) or (floors and {"columns", "outline"} <= k)


# ── what the matches do not say ────────────────────────────────────────────

def _drawn(f: Features) -> np.ndarray:
    """Every linework sample of a sheet as (x, y)."""
    return np.vstack([f.samples["x"][:, :2], f.samples["y"][:, [1, 0]]])


def _inner_share(p: dict, o: Features) -> float:
    """How much of the sheet's linework inside the building stands on the plan's."""
    return p["walls"] / max(int(o.own["x"].sum() + o.own["y"].sum()), 1)


def _long(f: Features, own: bool = False) -> Dict[str, np.ndarray]:
    """The lines of a sheet long enough to be read beside another's; with `own` only those that are walls inside the building."""
    out = {}
    for ax in ("x", "y"):
        L = f.pieces[ax]
        keep = L[:, 2] - L[:, 1] >= DRIFT_LINE_IN
        if own and len(L):
            line = f.samples[ax][:, 2].astype(int)
            keep &= np.bincount(line, weights=f.own[ax] & ~f.column_sides[ax], minlength=len(L)) * 2 > np.bincount(line, minlength=len(L))
        out[ax] = L[keep]
    return out


def _beside(A: Dict[str, np.ndarray], O: Dict[str, np.ndarray], t, reach: float) -> Dict[str, np.ndarray]:
    """Per axis, every two lines of the two sheets (_long) that run beside each other, `reach` apart at most:
    [(how far apart, overlap, where the other's line is, the middle of the overlap)]."""
    out = {}
    for i, ax in enumerate(("x", "y")):
        P, Q = A[ax], O[ax]
        if not len(P) or not len(Q):
            out[ax] = np.zeros((0, 4))
            continue
        P = P[np.argsort(P[:, 0], kind="stable")]
        q = Q - np.array([t[i], t[1 - i], t[1 - i]])
        lo, hi = np.searchsorted(P[:, 0], q[:, 0] - reach), np.searchsorted(P[:, 0], q[:, 0] + reach)
        parts = [np.zeros((0, 4))]
        for a in range(0, len(q), 4000):                # in blocks, so that a dense sheet stays small in memory
            n = (hi - lo)[a:a + 4000]
            j = np.repeat(np.arange(a, a + len(n)), n)
            k = np.arange(int(n.sum())) - np.repeat(np.cumsum(n) - n, n) + np.repeat(lo[a:a + 4000], n)
            top, end = np.minimum(q[j, 2], P[k, 2]), np.maximum(q[j, 1], P[k, 1])
            ok = top - end >= DRIFT_OVERLAP_IN
            j, k = j[ok], k[ok]
            parts.append(np.stack([q[j, 0] - P[k, 0], (top - end)[ok], q[j, 0], (top + end)[ok] / 2], 1))
        out[ax] = np.vstack(parts)
    return out


def _meet(d: np.ndarray, w: np.ndarray, reach: float, cell: float = 0.25) -> np.ndarray:
    """The overlap that comes together within an inch, at every shift from -reach to reach."""
    n = int(2 * reach / cell)
    at = ((d + reach) / cell).astype(int)
    ok = (at >= 0) & (at < n)
    return np.convolve(np.bincount(at[ok], weights=w[ok], minlength=n), np.ones(4), "same")


def _held_ends(o: Features, p_lines: Dict[str, Any]) -> Dict[str, bool]:
    """Per direction: do the lines along each of two opposite sides of the sheet's drawing lie on the plan's? A sheet off
    scale that way, or turned, cannot hold both its lot lines or slab edges, whatever its other lines say. The lines of one
    side are read together, for a wall has several and a wrong scale brings one of them onto another."""
    out = {}
    for ax in ("x", "y"):
        S, hit = o.samples[ax], p_lines[ax]["mask"]
        out[ax] = False
        if len(S) < 2:
            continue
        depth, n = np.ptp(S[:, 1]), int(np.ptp(S[:, 0])) + 1
        at = (S[:, 0] - S[:, 0].min()).astype(int)      # the drawing in strips of an inch: a wall broken by windows is one line
        drawn, on = np.bincount(at, minlength=n), np.bincount(at, weights=hit, minlength=n)
        full = np.flatnonzero(drawn * SAMPLE_IN >= ENDS_LONG * depth)
        if not len(full) or full[-1] - full[0] < ENDS_APART * n:
            continue
        near = OUTLINE_BAND_IN
        out[ax] = all(on[g].sum() >= ENDS_HELD * drawn[g].sum() for g in (full[full <= full[0] + near], full[full >= full[-1] - near]))
    return out


def _held_columns(a: Features, columns: np.ndarray) -> Tuple[List[bool], bool]:
    """([across, up], turn): do ENDS_COLUMNS of the sheet's columns at each side of the building stand on the plan's, within
    half of what a line may be off? `columns` are the matched ones, [(x, y, how far off across, up)]. No scale but the one the
    sheet is laid at does that in the direction they are apart, and no turn where they are not moved across it either."""
    on = np.abs(columns[:, 2:]) <= LINE_MATCH_IN / 2

    def ends(i, ok):
        at, runs = np.sort(columns[ok, i]), a.runs["xy"[i]]
        return bool(runs) and len(at) >= 2 * ENDS_COLUMNS and at[-ENDS_COLUMNS] - at[ENDS_COLUMNS - 1] >= ENDS_APART * (runs[-1][1] - runs[0][0])
    return [ends(i, on[:, i]) for i in (0, 1)], any(ends(i, on.all(1)) for i in (0, 1))


def _exact_all_over(N: np.ndarray, e: float) -> bool:
    """Do the lines that lie on the plan's to a hair stand further apart than a sheet off scale by `e` lets them? Such a sheet
    has them in one strip where it was fitted, and a few by chance elsewhere. `N` is _beside's."""
    on = np.abs(N[:, 0]) <= LINE_MATCH_IN / 3
    pos, w = N[on, 2], N[on, 1]
    if not len(pos):
        return False
    order = np.argsort(pos)
    pos, sums = pos[order], np.r_[0.0, np.cumsum(w[order])]
    strip = sums[np.searchsorted(pos, pos + 2 * LINE_MATCH_IN / abs(e), side="right")] - sums[:-1]
    return bool(strip.max() < STRIP_SHARE * sums[-1])


def drift(a: Features, o: Features, t, lines: Optional[Dict[str, Any]] = None, columns: Optional[np.ndarray] = None) -> Dict[str, Any]:
    """How the other sheet's lines run away from the plan's towards the edges: {"scale", "scales" (across, up), "turn", "gain",
    "worst_in"}.

    A sheet plotted off scale, stretched one way or askew fits near one place only, and the features that still match say
    nothing of it. So every pair of lines running beside each other is read, matched or not, and the change of scale of each
    direction and the turn that bring the most of them together are found; `gain` is how much more meets with it than
    without in the direction where it says the most, `worst_in` how far it puts the farthest drawn point of the other sheet
    from where this placement has it."""
    none = {"scale": 0.0, "scales": [0.0, 0.0], "turn": 0.0, "gain": 1.0, "more_in": 0, "worst_in": 0.0}
    near = _beside(_long(a), _long(o), t, DRIFT_REACH_IN)
    P = _drawn(o) - t
    if not len(P) or not len(near["x"]) or not len(near["y"]):
        return none
    base = _drawn(a)
    ctr = np.median(base, 0)
    # only what lies on the plan counts: a note or a detail beside it is not placed by it
    P = P[((P >= np.percentile(base, 1, 0) - OUTLINE_BAND_IN) & (P <= np.percentile(base, 99, 0) + OUTLINE_BAND_IN)).all(1)]
    if not len(P):
        return none
    half = np.abs(P - ctr).max(0)
    sign = (1.0, -1.0)

    def read(i, e, th):
        """(what meets, at which shift) in direction i with its scale changed by e and the sheet turned by th"""
        N = near["xy"[i]]
        d = N[:, 0] - e * (N[:, 2] - ctr[i]) + sign[i] * th * (N[:, 3] - ctr[1 - i])
        c = _meet(d, N[:, 1], DRIFT_REACH_IN)
        # the place was fitted somewhere on the sheet, so its middle is off by no more than the change itself gives
        room = min(DRIFT_REACH_IN - 1.0, abs(e) * half[i] + abs(th) * half[1 - i] + 0.5)
        m, r = len(c) // 2, int(room / 0.25)
        k = m - r + int(c[m - r:m + r + 1].argmax())
        return float(c[k]), (k - m) * 0.25

    def scale_of(i, th, around=None):
        steps = (np.arange(-MAX_DRIFT, MAX_DRIFT + DRIFT_STEP / 2, DRIFT_STEP) if around is None
                 else around + np.arange(-4, 5) * DRIFT_STEP / 5)
        top = (read(i, 0.0 if around is None else around, th), 0.0 if around is None else around)
        for e in steps:
            g = read(i, float(e), th)
            if g[0] > top[0][0] * 1.0001:
                top = (g, float(e))
        return top
    here = [read(i, 0.0, 0.0)[0] for i in (0, 1)]
    if min(here) <= 0:
        return none
    held = _held_ends(o, lines or match_lines(a, o, t))
    turns = not held["x"] and not held["y"]             # a direction whose two ends lie on the plan's is on its scale
    free = [not held["x"], not held["y"]]
    if columns is not None:
        scales, turn = _held_columns(a, columns)
        free, turns = [f and not h for f, h in zip(free, scales)], turns and not turn
    es, th = [0.0, 0.0], 0.0
    for _ in range(2):
        es = [scale_of(i, th)[1] if free[i] else 0.0 for i in (0, 1)]
        if turns:
            top = sum(read(i, es[i], th)[0] for i in (0, 1))
            for v in np.arange(-MAX_TURN, MAX_TURN + DRIFT_STEP / 2, DRIFT_STEP):
                g = sum(read(i, es[i], float(v))[0] for i in (0, 1))
                if g > top * 1.0001:
                    top, th = g, float(v)
    es = [scale_of(i, th, es[i])[1] if free[i] else 0.0 for i in (0, 1)]
    for i in (0, 1):
        if (free[i] and abs(es[i]) * half[i] > LINE_MATCH_IN and read(i, es[i], th)[0] < DRIFT_REFUSE_GAIN * here[i]
                and _exact_all_over(near["xy"[i]], es[i])):
            free[i], es[i] = False, 0.0
    got = [read(i, es[i], th) for i in (0, 1)]
    m = [g[1] for g in got]
    # a direction whose own lines gain nothing by the change keeps its scale: only the one that speaks is fitted
    says = [free[i] and got[i][0] >= DRIFT_GAIN * here[i] and got[i][0] - here[i] >= DRIFT_MORE_IN / 2 for i in (0, 1)]
    k = max((0, 1), key=lambda i: (got[i][0] / here[i], got[i][0] - here[i]))
    # the change those lines want exactly: a least-squares fit of the pairs that meet with it: [shifts, scales, turn]
    rows, want, weight = [], [], []
    for i in (0, 1):
        N = near["xy"[i]]
        u, v = N[:, 2] - ctr[i], N[:, 3] - ctr[1 - i]
        left = N[:, 0] - es[i] * u + sign[i] * th * v - m[i]
        ok = np.abs(left) <= LINE_MATCH_IN
        cols = np.zeros((int(ok.sum()), 5))
        cols[:, i] = 1.0
        cols[:, 2 + i] = u[ok] if says[i] else 0.0
        cols[:, 4] = -sign[i] * v[ok] if turns else 0.0
        rows.append(cols)
        want.append(N[ok, 0])
        weight.append(np.sqrt(N[ok, 1]))
    M, y, w = np.vstack(rows), np.concatenate(want), np.concatenate(weight)
    if len(y) >= 8:
        fit, *_ = np.linalg.lstsq(M * w[:, None], y * w, rcond=None)
        m, es, th = [float(fit[0]), float(fit[1])], [float(fit[2]), float(fit[3])], float(fit[4])
    q = P - ctr
    off = np.stack([es[0] * q[:, 0] - th * q[:, 1] + m[0], es[1] * q[:, 1] + th * q[:, 0] + m[1]], 1)
    worst = float(np.hypot(off[:, 0], off[:, 1]).max())
    if says[k]:
        # scales that bring nearly as much together are as likely: the farthest any of them puts the sheet is what is known
        for e in np.arange(-MAX_DRIFT, MAX_DRIFT + DRIFT_STEP / 2, DRIFT_STEP):
            met, at = read(k, float(e), th)
            if met >= DRIFT_AS_LIKELY * got[k][0]:
                far = e * q[:, k] - sign[k] * th * q[:, 1 - k] + at
                worst = max(worst, float(np.hypot(far, off[:, 1 - k]).max()))
    big = max(es, key=abs)
    return {"scale": round(big, 5), "scales": [round(e, 5) for e in es], "turn": round(float(th), 5), "gain": round(got[k][0] / here[k], 3),
            "more_in": round(got[k][0] - here[k]), "worst_in": round(worst, 3)}


def _drift_of(a: Features, o: Features, p: dict) -> Dict[str, Any]:
    at, res = np.asarray(p["column_at"], dtype=float).reshape(-1, 2), np.asarray(p["column_res"], dtype=float).reshape(-1, 2)
    return dict(drift(a, o, p["t"], p["lines"], np.hstack([at, res])), columns_off_in=round(columns_off(a, o, p["t"]), 3))


def _believed(d: Dict[str, float], gain: float = DRIFT_GAIN) -> bool:
    return d["gain"] >= gain and d["more_in"] >= DRIFT_MORE_IN


def _skew(arch: dict, other: dict, ppi_a: float, ppi_o: float) -> float:
    """The angle between the two sheets' own long lines (degrees), read before the lines are sorted into straight across
    and straight up: a sheet turned by more than a hair has none left of either, and the evidence is silent about it."""
    return skew_of(other.get("segs") or (), 36.0 * ppi_o) - skew_of(arch.get("segs") or (), 36.0 * ppi_a)


def _skew_why(skew: float) -> Optional[str]:
    return f"one sheet is skewed {skew:+.2f} degrees to the other; a skew is not fitted" if abs(skew) > MAX_SKEW_DEG else None


def _with_skew(away: Dict[str, float], skew: float, a: Features, o: Features, t) -> Dict[str, float]:
    """`away`, or what the sheet's own skew does to it where the lines beside each other were too few to tell."""
    if _believed(away) or not skew:
        return away
    P = np.vstack([v for v in (_drawn(o) - t, o.corners - t) if len(v)] or [np.zeros((1, 2))])
    base = np.vstack([v for v in (_drawn(a), a.corners) if len(v)] or [np.zeros((1, 2))])
    P = P[((P >= np.percentile(base, 1, 0)) & (P <= np.percentile(base, 99, 0))).all(1)]
    run = float(np.hypot(*(P - np.median(P, 0)).T).max()) * abs(math.radians(skew)) if len(P) else 0.0
    if abs(skew) <= MAX_SKEW_DEG and run <= COLUMN_MATCH_IN / 2:
        return away                         # as close as the lines were matched
    return dict(away, scale=0.0, scales=[0.0, 0.0], turn=round(math.radians(skew), 5), gain=DRIFT_GAIN, more_in=DRIFT_MORE_IN, worst_in=round(run, 3))


def _drift_why(d: Dict[str, float]) -> Optional[str]:
    """Why a sheet that runs away from the plan is refused; None when it does not, or by no more than is allowed."""
    if not _believed(d, DRIFT_REFUSE_GAIN):
        return None
    if abs(d["scale"]) > MAX_SCALE_DEV:
        one = d.get("scales") and abs(d["scales"][0] - d["scales"][1]) > MAX_SCALE_DEV
        return (f"the sheet is drawn {d['scale']:+.2%} off the scale it is laid at{' in one direction' if one else ''}: its lines run up to {d['worst_in']:.0f}in "
                "away from the plan's")
    if abs(math.degrees(d["turn"])) > MAX_SKEW_DEG:
        return (f"the sheet is turned {math.degrees(d['turn']):+.2f} degrees to the plan: its lines run up to "
                f"{d['worst_in']:.0f}in away from the plan's")
    return None


def zones_held(a: Features, o: Features, t) -> float:
    """Of the ZONES x ZONES parts of the common area, each way, that have linework to compare: the share in which this
    offset brings more of it together than ZONE_BEATS of all the shifts within ZONE_REACH_IN."""
    P, Q = _drawn(o) - t, _drawn(a)
    if not len(P) or not len(Q):
        return 0.0
    lo = np.maximum(np.percentile(P, 1, 0), np.percentile(Q, 1, 0))
    size = np.maximum(np.minimum(np.percentile(P, 99, 0), np.percentile(Q, 99, 0)) - lo, 1.0)
    near = _beside(_long(a), _long(o), t, ZONE_REACH_IN)
    good = total = 0
    for i, ax in enumerate(("x", "y")):
        N = near[ax]
        cell = np.floor(np.stack([(N[:, 2] - lo[i]) / size[i], (N[:, 3] - lo[1 - i]) / size[1 - i]], 1) * ZONES).astype(int)
        for u in range(ZONES):
            for v in range(ZONES):
                m = (cell[:, 0] == u) & (cell[:, 1] == v)
                if not m.any():
                    continue
                c = _meet(N[m, 0], N[m, 1], ZONE_REACH_IN)
                if c.max() < ZONE_MIN_IN:
                    continue
                total += 1
                mid = len(c) // 2
                here = c[mid - 3:mid + 4].max()
                good += here > 0 and float((np.r_[c[8:mid - 8], c[mid + 8:-8]] < here).mean()) >= ZONE_BEATS
    return good / total if total else 0.0


def columns_apart(a: Features, o: Features, p: dict) -> Optional[str]:
    """Both sheets draw columns and next to none of them stands where the other's does: evidence against the placement,
    unless the outlines are not both columns, which the inner walls say by standing on the plan's all over the sheet (a
    roof plan's curbs and pads), or over most of it with the building's outline (under a sheet full of its own lines)."""
    few = min(len(a.columns), len(o.columns))
    if few < 2 * MIN_COLUMNS or p["columns"] >= MIN_COLUMNS or p["columns"] >= 0.1 * few:
        return None
    share, shell = _inner_share(p, o), _speaks("outline", p, o) and _speaks("walls", p, o)
    if share >= WALLS_OVERRULE_SHARE or shell:
        held = zones_held(a, o, p["t"])
        if held >= (WALLS_OVERRULE_ZONES if share >= WALLS_OVERRULE_SHARE else SHELL_OVERRULE_ZONES):
            return None
    return (f"of the plan's {len(a.columns)} and the sheet's {len(o.columns)} outlines of a column's size {p['columns'] or 'none'} "
            "stand on each other at this offset: it is not the place, or the plan leaves the structure's columns out, and "
            "nothing here says which")


def _faces(f: Features) -> Dict[str, np.ndarray]:
    """Which samples are the face of a wall inside the building: another line runs TRACED_FACES_IN beside them."""
    if "_wall_faces" in f.__dict__:
        return f.__dict__["_wall_faces"]
    out = {}
    lo, hi = TRACED_FACES_IN
    for ax in ("x", "y"):
        L, S = f.pieces[ax], f.samples[ax]
        got = np.zeros(len(S), dtype=bool)
        own = np.flatnonzero(f.own[ax] & ~f.column_sides[ax])
        if len(own):
            P, q = L[np.argsort(L[:, 0], kind="stable")], S[own]
            for side in (-1, 1):
                a, b = (q[:, 0] + lo, q[:, 0] + hi) if side > 0 else (q[:, 0] - hi, q[:, 0] - lo)
                i, end = np.searchsorted(P[:, 0], a), np.searchsorted(P[:, 0], b, side="right")
                left = np.arange(len(own))
                while len(left):
                    left = left[(i[left] < end[left]) & ~got[own[left]]]
                    j = i[left]
                    got[own[left]] = (P[j, 1] <= q[left, 1]) & (P[j, 2] >= q[left, 1])
                    i[left] += 1
        out[ax] = runs(got, S[:, 2].astype(int), int(TRACED_RUN_IN / SAMPLE_IN))
    f.__dict__["_wall_faces"] = out
    return out


def traced(o: Features, lines: Dict[str, Any]) -> Tuple[Optional[float], float]:
    """(the share of the sheet's own inner walls that stands on the plan's lines, inches of them); no share from too few."""
    faces = _faces(o)
    n, hit = (sum(int(v.sum()) for v in got) for got in (faces.values(), [faces[ax] & lines[ax]["mask"] for ax in ("x", "y")]))
    return (hit / n if n * SAMPLE_IN >= TRACED_LEAST_IN else None), n * SAMPLE_IN


def _traced_why(share: Optional[float], inches: float, parts: Optional[dict]) -> Optional[str]:
    """Why a sheet drawn over an architect's plan is not of this one: too few of its parts agree, or they are all in one corner."""
    if inches < TRACED_LEAST_IN or parts is None or PARTS.of_the_plan(parts):
        return None
    at = f"only {parts['agree']:.0%} of the parts of the building" if parts["agree"] < PARTS.OF_THE_PLAN else "only one side of the building"
    return (f"{at} that the sheet draws walls in agree with the plan's ({share:.0%} of its walls stand on the plan's), and a sheet drawn over this "
            "plan has most of them there: it is of another building or of an earlier plan, and nothing here says which")


def _building(f: Features) -> Dict[str, np.ndarray]:
    """Which lines are of the building: those that hang together over SYMBOL_IN - walls, and what stands against one."""
    if "_building" in f.__dict__:
        return f.__dict__["_building"]
    X, Y = f.pieces["x"], f.pieces["y"]
    spans = {ax: L[:, 2] - L[:, 1] if len(L) else np.zeros(0) for ax, L in (("x", X), ("y", Y))}
    if len(X) and len(Y):
        box = [np.stack([X[:, 0], X[:, 1], X[:, 0], X[:, 2]], 1), np.stack([Y[:, 1], Y[:, 0], Y[:, 2], Y[:, 0]], 1)]
        i, j = [], []
        for k in range(0, len(X), 500):
            q = X[k:k + 500, None]
            u, v = np.nonzero((q[..., 0] >= Y[:, 1] - 1) & (q[..., 0] <= Y[:, 2] + 1) & (Y[:, 0] >= q[..., 1] - 1) & (Y[:, 0] <= q[..., 2] + 1))
            i.append(u + k)
            j.append(v)
        i, j = np.concatenate(i), np.concatenate(j)
        for _ in range(8):                          # a symbol is reached all round in a few steps, a wall is long before
            for me, it, a, b in ((0, 1, i, j), (1, 0, j, i)):
                np.minimum.at(box[me][:, 0], a, box[it][b, 0])
                np.minimum.at(box[me][:, 1], a, box[it][b, 1])
                np.maximum.at(box[me][:, 2], a, box[it][b, 2])
                np.maximum.at(box[me][:, 3], a, box[it][b, 3])
        spans = {ax: np.maximum(b[:, 2] - b[:, 0], b[:, 3] - b[:, 1]) for ax, b in zip("xy", box)}
    out = f.__dict__["_building"] = {ax: s >= SYMBOL_IN for ax, s in spans.items()}
    return out


def moved_part(a: Features, o: Features, p: dict) -> Optional[Tuple[float, float]]:
    """(how far, inches of its lines) of a part of the sheet that the plan has in another place; None when there is none.
    What fits says nothing of it: a stair moved since the background was traced is a few lines among hundreds."""
    back = match_lines(o, a, -p["t"])
    votes, weight, who, room = [], [], [], []
    for i, ax in enumerate(("x", "y")):
        bare = []
        for f, mask in ((o, p["lines"][ax]["mask"]), (a, back[ax]["mask"])):
            L = f.pieces[ax]
            if not len(L):
                break
            line, n = f.samples[ax][:, 2].astype(int), len(L)
            whole = np.maximum(np.bincount(line, minlength=n), 1)
            bare.append(L[_building(f)[ax] & (L[:, 2] - L[:, 1] >= DRIFT_LINE_IN) & (np.bincount(line, weights=mask, minlength=n) < 0.5 * whole)
                          & (np.bincount(line, weights=f.own[ax], minlength=n) >= 0.5 * whole)])
        if len(bare) < 2 or not len(bare[0]) or not len(bare[1]):
            continue
        Q, P = bare[0] - np.array([p["t"][i], p["t"][1 - i], p["t"][1 - i]]), bare[1]
        for k in range(0, len(Q), 500):
            d = Q[k:k + 500, None] - P[None]
            u, v = np.nonzero((np.abs(d[..., 1] - d[..., 2]) <= MOVED_ALONG_IN) & (np.abs(d) <= MOVED_REACH_IN).all(-1))
            v2 = d[u, v]
            room.append(np.tile((MOVED_ACROSS_IN, MOVED_ALONG_IN) if i == 0 else (MOVED_ALONG_IN, MOVED_ACROSS_IN), (len(v2), 1)))
            votes.append(np.stack([v2[:, 0], (v2[:, 1] + v2[:, 2]) / 2], 1)[:, ::1 if i == 0 else -1])
            weight.append(np.minimum(Q[k + u, 2] - Q[k + u, 1], WALL_SAYS_IN))
            who.append(k + u + (0 if i == 0 else 10 ** 7))
    if not votes or not sum(map(len, votes)):
        return None
    V, w, who, room = np.vstack(votes), np.concatenate(weight), np.concatenate(who), np.vstack(room)
    far = np.hypot(*V.T) > DISTINCT_IN
    V, w, who, room = V[far], w[far], who[far], room[far]
    if not len(V):
        return None

    def brings(at):
        """(inches, lines) of the sheet that this one move puts on the plan's, each line once"""
        on = (np.abs(V - at) <= room).all(1)
        _u, first = np.unique(who[on], return_index=True)
        return float(w[on][first].sum()), len(first), np.median(V[on], 0) if on.any() else at
    tops = [(*brings(c), c) for p in _peaks(V, w, cell=2.0, n=40, sep=2.0) for c in (np.round(p), p)]
    tops.sort(key=lambda g: -g[0])
    got, n, mid, at = tops[0]
    if got < MOVED_LEAST_IN or n < MOVED_LINES or any(g[0] * MOVED_TIMES > got for g in tops[1:] if np.abs(g[3] - at).max() > MOVED_OTHER_IN):
        return None
    return (float(np.hypot(*mid)), got) if np.hypot(*mid) > DISTINCT_IN else None


def _moved_why(moved: Optional[Tuple[float, float]]) -> Optional[str]:
    if not moved:
        return None
    return (f"{moved[1] / 12:.0f} ft of the sheet's lines stand {_length(moved[0])} from where the plan draws the same part: one of the two is "
            "an earlier plan there, and one offset cannot place both")


def _length(inches: float) -> str:
    return f"{inches / 12:.1f} ft" if inches >= 24 else f"{inches:.0f} in"


#: a lot that lies this far from itself is said (right sheets of four sets: 0.6 in at most)
LOT_SAID_IN = 2.0
#: the kinds of evidence that lay the frame of a building
FRAME_KINDS = frozenset(("grid", "columns", "outline"))


def _lot_apart(lot: Optional[dict], rotation: int, support: Sequence[str]) -> Tuple[Optional[str], Optional[str]]:
    """(why the lot refuses the place, what it says of a place that stands). Both sheets draw one lot and at this place it does not
    lie on itself: laid turned, or by inner walls without the building's frame, that is a second reading against the place; a
    building whose frame and walls both lie on the plan's is only drawn elsewhere on its lot, and that is said."""
    if not lot or lot["off_in"] <= LOT_SAID_IN:
        return None, None
    text = f"the lot both sheets draw comes to lie {_length(lot['off_in'])} from itself"
    if lot["off_in"] > DISTINCT_IN and (rotation or not FRAME_KINDS & set(support or ())):
        return f"{text}: it speaks against this place", None
    return None, f"{text}: the two sheets do not agree on where the building stands on its lot"


def second_plan(a: Features, o: Features, p: dict) -> Optional[str]:
    """A part of the other sheet that hardly meets the plan here and stands on it elsewhere: a second drawing on the same
    paper at another spacing. What is drawn there would be placed wrong without a word."""
    hit = np.concatenate([p["lines"]["x"]["mask"], p["lines"]["y"]["mask"]])
    P = _drawn(o)
    if len(P) < 100:
        return None
    n_x = len(o.samples["x"])
    for i in (0, 1):
        order = np.argsort(P[:, i], kind="stable")
        got = np.cumsum(hit[order])
        n = len(order)
        for part in np.arange(0.5, SECOND_PLAN_PART - 0.01, -0.05):
            k = int(n * part)
            for idx, here, rest in ((order[:k], got[k - 1] / k, (got[-1] - got[k - 1]) / (n - k)),
                                    (order[n - k:], (got[-1] - got[n - k - 1]) / k, got[n - k - 1] / (n - k))):
                if here * SECOND_PLAN_TIMES > rest or here * SECOND_PLAN_TIMES > SECOND_PLAN_SHARE:
                    continue
                if k * SAMPLE_IN < SECOND_PLAN_IN:
                    continue
                there, shift = _stands_at(a, o, p["t"], idx, n_x)
                if (there >= max(SECOND_PLAN_SHARE, SECOND_PLAN_TIMES * here) and there * k * SAMPLE_IN >= SECOND_PLAN_IN
                        and np.abs(shift).max() > DISTINCT_IN):
                    side = (("left", "right"), ("top", "bottom"))[i][int(idx[0] == order[n - k])]
                    return (f"the {side} part of the sheet is another drawing: {there:.0%} of its lines stand on the plan "
                            f"{np.hypot(*shift) / 12:.1f} ft from this offset and {here:.0%} at it, so one offset cannot place both")
    return None


def _stands_at(a: Features, o: Features, t, idx: np.ndarray, n_x: int) -> Tuple[float, np.ndarray]:
    """(share, shift from `t`) of the place within SECOND_PLAN_REACH_IN where the most of the samples `idx` lie on the
    plan's lines: the best shifts of each axis by length, then read together."""
    tops = []
    for i, ax in enumerate(("x", "y")):
        mine = idx[idx < n_x] if i == 0 else idx[idx >= n_x] - n_x
        L = np.unique(o.samples[ax][mine, 2].astype(int))
        Q, A = o.pieces[ax][L], a.pieces[ax]
        Q, A = Q[Q[:, 2] - Q[:, 1] >= DRIFT_LINE_IN], A[A[:, 2] - A[:, 1] >= DRIFT_LINE_IN]
        if not len(Q) or not len(A):
            return 0.0, np.zeros(2)
        d = (Q[:, None, 0] - t[i] - A[None, :, 0]).ravel()
        w = np.minimum((Q[:, 2] - Q[:, 1])[:, None], (A[:, 2] - A[:, 1])[None, :]).ravel()
        c = _meet(d, w, SECOND_PLAN_REACH_IN)
        best: List[float] = []
        for k in np.argsort(-c, kind="stable"):
            v = (k - len(c) // 2) * 0.25
            if all(abs(v - b) > 2.0 for b in best):
                best.append(float(v))
                if len(best) == 6:
                    break
        tops.append(best)
    top = (0.0, np.zeros(2))
    for x in tops[0]:
        for y in tops[1]:
            q = t + np.array([x, y])
            L = match_lines(a, o, q)
            got = float(np.concatenate([L["x"]["mask"], L["y"]["mask"]])[idx].mean())
            if got > top[0]:
                top = (got, np.array([x, y]))
    return top


def walls_hold(a: Features, o: Features, t, support: Sequence[str] = ()) -> Dict[str, Tuple[float, float, float]]:
    """Per direction, (inches of the inner walls that meet at this place, the most at any shift over DISTINCT_IN from it, that
    shift). The frame is on the plan wherever the count put it, so the walls inside are asked by themselves: on another floor,
    or in another building on these bays, they meet no better here than a few feet along. A sheet whose own walls repeat (the
    two faces of a wall, two like shafts) meets the plan again at that distance because it meets it here: where the columns or
    the grid (`support`) say which of the two places it is, that echo is no other building and is taken off."""
    A, O = _long(a, True), _long(o, True)
    near, echo = _beside(A, O, t, WALLS_REACH_IN), None
    mid, far = int(WALLS_REACH_IN / 0.25), int(DISTINCT_IN / 0.25)
    out = {}

    def meet(N):
        return _meet(N[:, 0], np.minimum(N[:, 1], WALL_SAYS_IN), WALLS_REACH_IN)

    def most(c, here):
        c = c.copy()
        c[mid - far:mid + far + 1] = 0.0
        k = int(c.argmax())
        return here, float(c[k]), (k - mid) * 0.25
    for ax in ("x", "y"):
        c = meet(near[ax])
        out[ax] = most(c, float(c[mid - 3:mid + 4].max()))
        if {"columns", "grid"} & set(support or ()) and WALLS_LEAST_IN <= out[ax][0] < MIN_MARGIN * out[ax][1]:
            echo = echo or _beside(O, O, (0.0, 0.0), WALLS_REACH_IN)
            own = meet(echo[ax])
            here = out[ax][0]
            out[ax] = most(c - here * own / max(float(own[mid - 3:mid + 4].max()), 1.0), here)
    return out


def _walls_why(held: Dict[str, Tuple[float, float, float]]) -> Optional[str]:
    """Why the inner walls do not single this place out; None when they do."""
    loose = [ax for ax in ("x", "y") if held[ax][0] < WALLS_LEAST_IN or held[ax][0] < MIN_MARGIN * held[ax][1]]
    if not loose:
        return None
    say = {"x": "across the sheet", "y": "up the sheet"}
    return "the walls inside the building do not single out this place: " + "; ".join(
        f"{say[ax]} {held[ax][0] / 12:.0f} ft of them meet here"
        + (f" and {held[ax][1] / 12:.0f} ft with the sheet moved {abs(held[ax][2]) / 12:.1f} ft" if held[ax][1] else "") for ax in loose)


#: the same sheet seen turned or in a mirror: (x from this axis, sign, y from this axis, sign)
TURNED = {"turned half round": ("x", -1, "y", -1), "turned a quarter": ("y", -1, "x", 1), "turned a quarter the other way": ("y", 1, "x", -1)}
MIRRORED = {"drawn opposite hand": ("x", -1, "y", 1), "drawn opposite hand, top to bottom": ("x", 1, "y", -1)}


def lots_of(f: Features) -> np.ndarray:
    """The big rectangles a sheet draws, each of four whole lines that end on each other: a lot, or a building's plain outline.
    [(x0, y0, x1, y1)] in inches."""
    V, H = (L[L[:, 2] - L[:, 1] >= LOT_LEAST_IN] for L in (f.pieces["x"], f.pieces["y"]))
    out: List[np.ndarray] = []
    if len(V) < 2 or len(H) < 2 or len(V) > 2000:
        return np.zeros((0, 4))
    like = np.abs(V[:, None, 1:] - V[None, :, 1:]).max(-1) <= LOT_ENDS_IN
    for i, j in zip(*np.nonzero(np.triu(like, 1))):
        x0, x1 = sorted((V[i, 0], V[j, 0]))
        if x1 - x0 < LOT_LEAST_IN:
            continue
        spans = H[np.abs(H[:, 1:] - (x0, x1)).max(1) <= LOT_ENDS_IN, 0]
        ends = [spans[np.abs(spans - v) <= LOT_ENDS_IN] for v in (V[i, 1], V[i, 2])]
        if all(len(e) for e in ends):
            r = np.array([x0, *(e[np.abs(e - v).argmin()] for e, v in zip(ends, (V[i, 1], V[i, 2]))), x1])[[0, 1, 3, 2]]
            if not any(np.abs(r - s).max() <= 0.05 for s in out):
                out.append(r)
    return np.array(out).reshape(-1, 4)


def lot_agrees(a: Features, o: Features, t) -> Optional[Dict[str, Any]]:
    """The one lot both sheets draw, laid on itself: {"box": it on the plan in inches, "off_in": how far that puts the sheet
    from `t`}; None when the two share no rectangle of one size, or two that say different things. Whether it is a lot and
    not the walls it was laid by is for the reader who knows the walls (plan_structural.wall_check)."""
    A, O = lots_of(a), lots_of(o)
    if not len(A) or not len(O):
        return None
    size = lambda R: R[:, 2:] - R[:, :2]        # noqa: E731
    i, j = np.nonzero(np.abs(size(A)[:, None] - size(O)[None]).max(-1) <= LOT_SAME_IN)
    if not len(i):
        return None
    shift = (O[j, :2] + O[j, 2:]) / 2 - (A[i, :2] + A[i, 2:]) / 2
    # the largest is the lot; a smaller one inside it is the building or a court
    k = int(np.prod(size(A)[i], 1).argmax())
    same = np.abs(size(A)[i] - size(A)[i[k]]).max(1) <= LOT_ENDS_IN
    if np.abs(shift[same] - shift[k]).max() > LOT_SAME_IN:
        return None
    return {"box": [round(float(v), 2) for v in A[i[k]]], "off_in": round(float(np.hypot(*(shift[k] - t))), 3)}


def _lot_under(a: Features, o: Features, t) -> Optional[np.ndarray]:
    """[[x0, y0], [x1, y1]] of the plan's lot when the other sheet draws at least half of each of its four sides at `t`: its
    own lines are broken by pipes and leaders where the plan's are whole."""
    lots = lots_of(a)
    if not len(lots):
        return None
    lot = lots[int(np.prod(lots[:, 2:] - lots[:, :2], 1).argmax())].reshape(2, 2)
    for i, ax in enumerate(("x", "y")):
        S = o.samples[ax][:, :2] - (t[i], t[1 - i])
        S = S[(S[:, 1] >= lot[0][1 - i]) & (S[:, 1] <= lot[1][1 - i])]
        for side in lot[:, i]:
            drawn = np.unique((S[np.abs(S[:, 0] - side) <= LINE_MATCH_IN, 1] / SAMPLE_IN).astype(int))
            if len(drawn) * SAMPLE_IN < 0.5 * (lot[1][1 - i] - lot[0][1 - i]):
                return None
    return lot


def _box_of(f: Features) -> Optional[Tuple[np.ndarray, np.ndarray]]:
    if not f.runs["x"] or not f.runs["y"]:
        return None
    return (np.array([f.runs["x"][0][0], f.runs["y"][0][0]]), np.array([f.runs["x"][-1][1], f.runs["y"][-1][1]]))


def _seen_as(o: Features, how: Tuple[str, int, str, int]) -> Features:
    """The sheet's linework turned or mirrored, its samples in the order they had."""
    q = object.__new__(Features)
    q.samples, q.pieces, q.own, q.edge, sides = {}, {}, {}, {}, {}
    for new, (old, sign), (_o, along) in (("x", how[:2], how[2:]), ("y", how[2:], how[:2])):
        S, L = o.samples[old], o.pieces[old]
        q.samples[new] = S * np.array([sign, along, 1.0])
        ends = np.sort(L[:, 1:] * along, axis=1) if len(L) else L[:, 1:]
        q.pieces[new] = np.column_stack([L[:, 0] * sign, ends])
        q.own[new], q.edge[new], sides[new] = o.own[old], o.edge[old], o.column_sides[old]
    q._column_sides, q.columns = sides, np.zeros((0, 4))
    return q


def _said(hit: np.ndarray, line: np.ndarray, n: int) -> int:
    """The samples hit, no more than WALL_SAYS_IN of any one line."""
    return int(np.minimum(np.bincount(line[hit], minlength=n), int(WALL_SAYS_IN / SAMPLE_IN)).sum())


def _lies_at(plan: Dict[str, np.ndarray], lines: Dict[str, np.ndarray], t: np.ndarray, fixed: Sequence[bool], reach: float) -> List[np.ndarray]:
    """The places near `t` where the most of `lines` meet the plan's, one direction after the other; two when they tie."""
    out = [t.copy()]
    for i in ((0, 1, 0) if not any(fixed) else (0, 1)):
        if fixed[i]:
            continue
        ax = "xy"[i]
        got = []
        for q in out:
            N = _beside(plan, lines, q, reach)[ax]
            c = _meet(N[:, 0], np.minimum(N[:, 1], WALL_SAYS_IN), reach)
            k = int(c.argmax())
            rest = c.copy()
            rest[max(k - 24, 0):k + 25] = 0.0
            for v in (k, int(rest.argmax())) if rest.max() > 0.7 * c[k] and len(out) == 1 else (k,):
                s = q.copy()
                s[i] += (v - len(c) // 2) * 0.25
                got.append(s)
        out = got
    return out


def seen_otherwise(a: Features, o: Features, p: dict, ways: Dict[str, Tuple[str, int, str, int]]) -> Tuple[str, int, int]:
    """(way, inner linework that stands on the plan only so, only as it is laid) of the way that gains the most. The frame of a
    symmetrical building lies on the plan turned and mirrored as well: the sheet is seen each way over the same ground, and
    the walls inside say which is right. Two flats opposite hand have those both ways too: then everything drawn inside the
    building is asked, and a way it speaks against (WHOLE_SAYS) is left out; on a lot both sheets draw, everything on the
    lot, whose lines are not where a sheet drawn opposite hand has them."""
    box = _box_of(o)
    top = ("", 0, 0)
    if box is None:
        return top
    size = box[1] - box[0]
    centre = (box[0] + box[1]) / 2
    axes = ("x", "y")
    line = {ax: o.samples[ax][:, 2].astype(int) for ax in axes}
    mine = {ax: p["lines"][ax]["mask"] & ~p["lines"][ax]["frame"] & o.own[ax] & ~o.column_sides[ax] for ax in axes}
    plan = _long(a, True)
    ground = _lot_under(a, o, p["t"])
    if ground is not None:
        ground = ground + p["t"]
        box = (np.minimum(box[0], ground[0] - LINE_MATCH_IN), np.maximum(box[1], ground[1] + LINE_MATCH_IN))
    inside = {ax: ((o.samples[ax][:, :2] >= [box[0][i], box[0][1 - i]]) & (o.samples[ax][:, :2] <= [box[1][i], box[1][1 - i]])).all(1)
              for i, ax in enumerate(axes)}
    whole = {ax: p["lines"][ax]["mask"] & inside[ax] for ax in axes}
    for way, how in ways.items():
        if how[0] == "y" and abs(size[0] / max(size[1], 1.0) - 1) > 0.1:
            continue                                    # not as long as it is wide: its frame cannot lie on itself so
        q = _seen_as(o, how)
        at = {"x": centre[0], "y": centre[1]}
        t0 = np.array([at[how[0]] * how[1], at[how[2]] * how[3]]) - (centre - p["t"])
        fixed = (how[:2] == ("x", 1), how[2:] == ("y", 1))
        best = None
        for t in _lies_at(plan, _long(q, True), t0, fixed, max(WALLS_REACH_IN, 0.2 * float(size.max()))):
            L = match_lines(a, q, t)
            got = {old: L[new]["mask"] & ~L[new]["frame"] & q.own[new] & ~q.column_sides[new] for new, old in zip(axes, (how[0], how[2]))}
            n = sum(int(v.sum()) for v in got.values())
            if best is None or n > best[0]:
                best = (n, got, {old: L[new]["mask"] & inside[old] for new, old in zip(axes, (how[0], how[2]))})
        got = best[1]
        theirs = sum(_said(got[ax] & ~mine[ax], line[ax], len(o.pieces[ax])) for ax in axes)
        ours = sum(_said(mine[ax] & ~got[ax], line[ax], len(o.pieces[ax])) for ax in axes)
        if theirs >= MIN_ONLY["walls"] and theirs < MIN_MARGIN * ours and ours < MIN_MARGIN * theirs:
            so, here = (sum(_said(u[ax] & ~v[ax], line[ax], len(o.pieces[ax])) for ax in axes) for u, v in ((best[2], whole), (whole, best[2])))
            if here >= WHOLE_SAYS * so and here - so >= MIN_ONLY["walls"]:
                continue
        if (theirs >= MIN_ONLY["walls"], theirs - ours) > (top[1] >= MIN_ONLY["walls"], top[1] - top[2]) or not top[0]:
            top = (way, theirs, ours)
    return top


def _otherwise_why(seen: Tuple[str, int, int]) -> Optional[str]:
    """Why the sheet is not proven the way round it is laid: as much of its inner walls stand on the plan another way."""
    way, theirs, ours = seen
    if theirs < MIN_ONLY["walls"] or ours >= MIN_MARGIN * theirs:
        return None
    return (f"{theirs * SAMPLE_IN / 12:.0f} ft of the sheet's inner walls stand on the plan only if it is {way}, and "
            f"{ours * SAMPLE_IN / 12:.0f} ft only as it is laid")


def repeated_part(a: Features, o_of: Dict[int, Features], best: dict, reads: Sequence[dict], support) -> Optional[str]:
    """The sheet draws one part of the plan and that part stands in it more than once (two like stairs, one of a row of equal
    houses, one of two floors on the page): the lines that fit best say which one only as far as nothing was revised since."""
    if {"columns", "grid"} & set(support or ()):
        return None
    o = o_of[best["rotation"]]
    A, O = _drawn(a), _drawn(o)
    if len(A) < 2 or len(O) < 2:
        return None
    lo, hi = np.percentile(A, 1, 0) - REPEAT_ROOM_IN, np.percentile(A, 99, 0) + REPEAT_ROOM_IN
    mine = len(best["explained"]["walls"]) + len(best["explained"]["outline"])
    size = [np.ptp(np.percentile(f, (1, 99), 0), 0) for f in (A, O)]
    whole = bool((size[1] >= 0.9 * size[0]).all())      # no part: how it fits when turned, the walls inside are asked (decide)
    for q in reads:
        if whole and q["rotation"] != best["rotation"]:
            continue
        if q["rotation"] == best["rotation"] and np.abs(q["t"] - best["t"]).max() < REPEAT_APART_IN:
            continue
        P = _drawn(o_of[q["rotation"]]) - q["t"]
        # a sheet that covers the plan has no second place on it: moved, it sticks out
        if (np.percentile(P, 1, 0) < lo).any() or (np.percentile(P, 99, 0) > hi).any():
            continue
        if q["rotation"] == best["rotation"]:
            # moved along a wall it stays on it: only the lines across the move say whether it fits there as well
            hits = [[int((p["lines"][ax]["mask"] & (o.own[ax] | o.edge[ax])).sum()) for ax in ("x", "y")] for p in (q, best)]
            moved = np.abs(q["t"] - best["t"]) > DISTINCT_IN
            if any(m and h < REPEAT_SHARE * b for m, h, b in zip(moved, *hits)):
                continue
        if len(q["explained"]["walls"]) + len(q["explained"]["outline"]) >= REPEAT_SHARE * mine:
            return ("the sheet draws one part of the plan, and that part fits it in more than one place: "
                    + _elsewhere(q, best, "the next one is"))
    return None


def _same(p: dict, q: dict) -> bool:
    return p["rotation"] == q["rotation"] and float(np.abs(p["t"] - q["t"]).max()) <= DISTINCT_IN


def _dominated(q: dict, best: dict) -> bool:
    """`best` beats `q` by MIN_MARGIN on some structural kind (grid names,
    columns, inner walls) and `q` beats `best` so on none."""
    pairs = [(k, only(k, best, q)) for k in ("grid", "columns", "walls")]
    return (any(a >= MIN_ONLY[k] and a >= MIN_MARGIN * b for k, (a, b) in pairs)
            and not any(b >= MIN_ONLY[k] and b >= MIN_MARGIN * a for k, (a, b) in pairs))


TOO_FEW_KINDS = "two kinds of evidence do not agree on one placement"


def decide(reads: Sequence[dict], o_of: Dict[int, Features], floors: bool = False, a: Optional[Features] = None) -> Dict[str, Any]:
    """The one placement the evidence agrees on, or why none. With the plan `a`, inner walls that beat every other place by
    their ratio and not by their length (few of them run one way, and a rival a foot along the others keeps those) are
    asked each direction by itself (walls_hold)."""
    if not reads:
        return {"ok": False, "why": ["no placement has any evidence"], "best": None, "runner": None}

    top = {k: max((q[k] for q in reads), default=0) for k in KINDS}

    def rank(p):
        return sum(p[k] / top[k] for k in KINDS if top[k] > 0 and p[k] > 0)

    best = max(reads, key=rank)
    o = o_of[best["rotation"]]
    others = [q for q in reads if not _same(best, q)]
    support, against, margins = [], [], {}
    for k in KINDS:
        least = None
        beaten = short = True
        for q in others:
            # a turn that brings grid lines of one name apart is no rival: a symmetrical building has all the rest both ways
            if q["rotation"] != best["rotation"] and q["grid_bad"] and best["grid"] >= MIN_ONLY["grid"]:
                continue
            # where the frame alone lays the sheet, a rival the columns rule out is none of the outline's: a rectangle has two ways
            if floors and k == "outline" and "columns" in support:
                mine, theirs = only("columns", best, q)
                if mine >= MIN_ONLY["columns"] and mine >= MIN_MARGIN * theirs:
                    continue
            mine, theirs = only(k, best, q)
            if theirs > 0:
                ratio = mine / theirs
                least = ratio if least is None else min(least, ratio)
            beaten = beaten and mine >= MIN_ONLY[k] and mine >= MIN_MARGIN * theirs
            short = short and mine >= MIN_ONLY[k] / 4 and mine >= MIN_MARGIN * theirs
            # corners and the outline alone are what pick wrong peaks (a corner count, a lot line that
            # happens to fall on a wall): they speak against only for a placement the drawings' structure
            # (grid names, columns, inner walls) also supports
            # - and not at all for one the structure has already decisively answered
            credible = k not in ("corners", "outline") or (not _dominated(q, best) and any(
                _speaks(s, q, o_of[q["rotation"]]) for s in ("grid", "columns", "walls")))
            if (theirs >= MIN_ONLY[k] and theirs >= MIN_MARGIN * mine and _speaks(k, q, o_of[q["rotation"]])
                    and credible and k not in against and not (floors and k == "walls")):
                against.append(k)
        margins[k] = None if least is None else round(float(least), 3)
        if not beaten and short and k == "walls" and a is not None and best["rotation"] == 0 and _speaks(k, best, o):
            beaten = _walls_why(walls_hold(a, o, best["t"])) is None
        if _speaks(k, best, o) and beaten:
            support.append(k)
    why = []
    if best["grid_bad"]:
        why.append(f"{best['grid_bad']} grid line(s) of the same name do not meet")
    if against:
        why.append("the " + " and ".join(against) + " evidence points to another placement")
    if not enough_kinds(support, floors):
        why.append(TOO_FEW_KINDS + " (clear: "
                   + (", ".join(support) or "none") + "; margins over the next different placement: "
                   + ", ".join(f"{k} {margins[k]}" for k in KINDS if margins[k] is not None) + ")")
    runner = max(others, key=rank, default=None)
    return {"ok": not why, "why": why, "best": best, "runner": runner, "support": support,
            "margins": margins}


def columns_off(a: Features, o: Features, t) -> float:
    """How far those of the sheet's columns that miss the plan's stand from them, where they agree on it (inches): a sheet
    laid by flats traced from an older plan has its frame, its stairs and its shafts that far out."""
    if len(a.columns) < MIN_COLUMNS or len(o.columns) < MIN_COLUMNS:
        return 0.0
    q = o.columns[:, :2] - t
    near = a.column_tree.query_ball_point(q, DISTINCT_IN)
    j = np.array([k for ks in near for k in ks], dtype=int)
    i = np.repeat(np.arange(len(q)), [len(ks) for ks in near])
    like = np.abs(a.columns[j, 2:] - o.columns[i, 2:]).max(1) <= COLUMN_SIZE_IN / 2 if len(j) else np.zeros(0, dtype=bool)
    off, who = q[i[like]] - a.columns[j[like], :2], i[like]
    miss = ~np.isin(who, who[np.abs(off).max(1) <= LINE_MATCH_IN / 2])
    off = off[miss]
    if len(off) < MIN_COLUMNS:
        return 0.0
    votes = (np.abs(off[:, None] - off[None]).max(-1) <= LINE_MATCH_IN / 2).sum(1)
    k = int(votes.argmax())
    if votes[k] < max(MIN_COLUMNS, MIN_COLUMN_SHARE * min(len(a.columns), len(o.columns))):
        return 0.0
    return float(np.hypot(*off[np.abs(off - off[k]).max(1) <= LINE_MATCH_IN / 2].mean(0)))


def _widened(max_in: float, away: Dict[str, float]) -> float:
    """The residual with what the lines and the columns say: a sheet that runs off the plan is as far off as its worst point,
    one whose columns stand beside the plan's as far as those (inches)."""
    return max(max_in, away["worst_in"] if _believed(away) else 0.0, away.get("columns_off_in") or 0.0)


def worst_in(best: dict) -> float:
    """The worst disagreement of the matched features, as a distance in inches: what the clash check takes as its
    tolerance. A column's residual has both axes; lines and grid names fix one each, so their worst two are combined."""
    worst = [float(np.hypot(x, y)) for x, y in best["column_res"]]
    axis = [max((abs(float(v)) for v in best["lines"][ax]["res"]), default=0.0) for ax in ("x", "y")]
    worst.append(float(np.hypot(*axis)))
    worst += [abs(float(v)) for v in best["grid_res"]]
    return max(worst)


def placements(arch: dict, other: dict, ppi_a: float, ppi_o: float,
               rotations: Sequence[int] = (0, 90, 180, 270)) -> Tuple[List[dict], Dict[int, Features]]:
    a = _features(arch, ppi_a, 0)
    o_of = {rot: _features(other, ppi_o, rot) for rot in rotations}
    quick = {rot: screened(a, o) for rot, o in o_of.items()}
    every = [q for got in quick.values() for _t, q in got]
    best = [max((q[i] for q in every), default=0) for i in range(3)]
    reads: List[dict] = []
    for rot, got in quick.items():
        o = o_of[rot]
        keep = set()
        for i in (0, 1, 2):
            top = sorted(range(len(got)), key=lambda j: -got[j][1][i])[:KEEP_EACH]
            # a candidate far behind the best of every turn explains too little to decide or to contest anything
            keep.update(j for j in top if got[j][1][i] >= KEEP_SHARE * best[i] and got[j][1][i] > 0)
        refined: List[np.ndarray] = []
        for j in sorted(keep):
            t = refine(a, o, got[j][0])
            if any(np.abs(t - s).max() <= 0.05 for s in refined):
                continue
            refined.append(t)
            p = read_placement(a, o, t)
            p["rotation"] = rot
            p["explained"] = {k: on_the_sheet(v, rot) for k, v in p.pop("sets").items()}
            if not any(_same(p, q) and np.abs(p["t"] - q["t"]).max() <= 0.5 for q in reads):
                reads.append(p)
    return reads, o_of


def _score(arch: dict, other: dict, ppi_a: float, ppi_o: float) -> Tuple[int, float]:
    """The most columns and linework any candidate of this ratio explains, at any turn."""
    a = _features(arch, ppi_a, 0)
    got = [q for rot in (0, 90, 180, 270) for _t, q in screened(a, _features(other, ppi_o, rot))]
    return max((q[0] for q in got), default=0), max((q[1] for q in got), default=0.0)


def _said_beside(a: Features, o: Features, p: dict, lot: Optional[dict], support: Sequence[str], traces: bool,
                 walls_follow: bool = False, floors: bool = False) -> Dict[str, Any]:
    """What speaks beside the matches of a place: {"why": [against it], "says": [said of it], "share": traced's, "parts": the sheet
    held against the plan part by part (plan_parts.held)}. On a sheet drawn over the plan (`traces`) one flat that stands
    elsewhere is that flat's, and is said there; the place itself is in doubt when too little of the building agrees. On a
    sheet whose structure is compared with the plan's walls member by member (`walls_follow`) it is the background that is of an
    earlier plan: whether the structure itself stands elsewhere is that check's to find (plan_structural._moved_members)."""
    share, inches = traced(o, p["lines"])
    parts = None if floors else PARTS.held(a, o, p["t"], turned=not walls_follow)
    moved = None if floors or (parts and parts["elsewhere"]) else moved_part(a, o, p)
    if parts and not traces and not (walls_follow and parts["agree"] >= PARTS.OF_THE_PLAN):
        parts = PARTS.of_another_floor(parts)
    against, says = _lot_apart(lot, p["rotation"], support)
    why = [w for w in (_traced_why(share, inches, parts) if traces else None, None if walls_follow or traces else _moved_why(moved), against) if w]
    said = [says] if says else []
    if parts and parts["elsewhere"]:
        said += [f"{'the background the sheet is drawn over' if walls_follow else 'the sheet'} has one part {PARTS.way_words(g)}" for g in parts["elsewhere"]]
    elif moved and (walls_follow or traces):
        said.append(f"{moved[1] / 12:.0f} ft of the {'background the sheet is drawn over' if walls_follow else 'lines the sheet draws'} stand "
                    f"{_length(moved[0])} from where the plan draws the same part: that part is of an earlier plan there")
    if traces and share is not None and share < TRACED_SAID:
        said.append(f"{share:.0%} of the walls the sheet draws inside the building stand on the plan's")
    return {"why": why, "says": said, "moved": moved, "share": share, "parts": parts}


def _attempt(arch: dict, other: dict, ppi_a: float, ppi_o: float, ratio_from: str, walls_follow: bool = False, traces: bool = False) -> Dict[str, Any]:
    reads, o_of = placements(arch, other, ppi_a, ppi_o)
    d = decide(reads, o_of, walls_follow, _features(arch, ppi_a, 0))
    # the frame lays a sheet of the structure whose bars and beams hide its walls; which building and which way round it
    # is, its wall bodies say afterwards (plan_structural.wall_check), and until then nothing does
    frame = walls_follow and not enough_kinds(d.get("support"))
    lays = walls_follow and enough_kinds(set(d.get("support") or ()) - OWN_KINDS, True)
    k = ppi_a / ppi_o
    out: Dict[str, Any] = {"ratio": k, "ratio_from": ratio_from, "usable": False, "dx": None, "dy": None,
                           "rotation": 0, "proven_by": "evidence"}
    why = list(d["why"])
    best = d["best"]
    if best is None:
        out["refused"] = "; ".join(why)
        return out
    o = o_of[best["rotation"]]
    a = _features(arch, ppi_a, 0)
    ho = holdout(best)
    sd = fitted_scale(best)
    sp = spread_of(best, o)
    away = _drift_of(a, o, best)
    lot = lot_agrees(a, o, best["t"])
    beside = _said_beside(a, o, best, lot, d.get("support") or (), traces, walls_follow)
    seen = seen_otherwise(a, o, best, MIRRORED) if not why and (walls_follow or not frame) else None
    inside = [] if why or frame else [w for w in (_walls_why(walls_hold(a, o, best["t"], d.get("support"))), _otherwise_why(seen)) if w]
    if inside and lays:
        frame, inside = True, []
    # laid at a place the evidence does not decide on, what else the sheet draws says nothing of it
    why += beside["why"] if d["ok"] else []
    why += [w for w in (columns_apart(a, o, best), None if why else second_plan(a, o, best),
                        repeated_part(a, o_of, best, reads, d.get("support")),
                        # laid at a place the evidence does not decide on, its lines say nothing of the sheet's scale
                        _drift_why(away) if d["ok"] else None) if w] + inside
    # nothing speaks against the place, and the sheet by itself does not tell it from one near it: what is its own there, for by_sisters
    unsure = [w for w in why if w.startswith(TOO_FEW_KINDS)] + (inside if inside == [_walls_why(walls_hold(a, o, best["t"], d.get("support")))] else [])
    left = len(why) - len(unsure)
    skew = _skew(arch, other, ppi_a, ppi_o)
    if ho is None:
        why.append("too few matched columns and walls to hold any out and test the placement")
    elif ho > MAX_HOLDOUT_IN:
        why.append(f"the held-out matches disagree by {ho:.2f}in, over {MAX_HOLDOUT_IN}in")
    if sd is None or abs(sd) > MAX_SCALE_DEV:
        why.append("the matched points do not give a scale" if sd is None else
                   f"the matched points want a scale {sd:+.2%} from the printed scales' ratio {k:.4f}")
    if sp < MIN_SPREAD:
        why.append(f"the matches cover only {sp:.0%} of the plan in one direction")
    if _skew_why(skew):
        why.append(_skew_why(skew))
    if unsure and len(why) == len(unsure) and not left and not beside["why"] and not _drift_why(away):
        p_ = beside["parts"]
        out["open"] = {"ppi": ppi_a, "hand": _otherwise_why(seen or seen_otherwise(a, o, best, MIRRORED)), "lot_in": lot["off_in"] if lot else None,
                       "agree": round(p_["agree"], 3) if p_ else 0.0, "reach": round(float(min(p_["reach"])), 3) if p_ else 0.0}
    res = [abs(v) for v in best["column_res"].ravel()]
    res += [abs(v) for ax in ("x", "y") for v in best["lines"][ax]["res"]]
    res += [abs(v) for v in best["grid_res"]]
    res = np.array(res) if res else np.array([np.inf])
    t_pt = best["t"] * ppi_a
    # the next different placement of the SAME turn: the offset the structural wall check compares against
    runner = max((q for q in reads if q["rotation"] == best["rotation"] and not _same(best, q)),
                 key=lambda q: q["walls"], default=None)
    out.update({
        "rotation": best["rotation"], "dx": float(t_pt[0]), "dy": float(t_pt[1]),
        "skew_deg": round(float(skew), 4), "holdout_in": None if ho is None else round(ho, 3),
        "scale_check": None if sd is None else round(float(sd), 5), "spread": round(sp, 3),
        # in inches of a 1/4" sheet, the unit the census counts its residual in and every reader scales back
        "rms_in": float(math.sqrt((res ** 2).mean())) * ppi_a / PT_PER_INCH,
        "max_in": (_widened(worst_in(best), away) if np.isfinite(res).all() else float("inf")) * ppi_a / PT_PER_INCH,
        "drift": away, "lot": dict(lot, ppi=ppi_a) if lot else None,
        "evidence": {"kinds": d.get("support") or [], "margins": d.get("margins") or {},
                     "columns": best["columns"], "columns_on_sheet": int(len(o.columns)),
                     "wall_lines": int(best["lines"]["x"]["n"] + best["lines"]["y"]["n"]),
                     "wall_in": float(best["lines"]["x"]["length"] + best["lines"]["y"]["length"]),
                     "wall_share": round(float(best["wall_share"]), 3),
                     "outline_in": best["outline"] * SAMPLE_IN, "inner_wall_in": best["walls"] * SAMPLE_IN, "grid_names": max(best["grid"], 0),
                     "corners": best["corners"], "inner_share": round(_inner_share(best, o), 3),
                     "traced_share": None if beside["share"] is None else round(beside["share"], 3)},
        "remarks": beside["says"], "parts": PARTS.stored(beside["parts"], ppi_a), "other_way": list(seen) if seen and seen[0] else None,
        "second_peak": None if runner is None else [float(runner["t"][0] * ppi_a), float(runner["t"][1] * ppi_a)],
        "usable": not why, "refused": "; ".join(why) or None})
    if frame and not why:
        out["frame_only"] = True
    return out


def align(arch: dict, other: dict, *, ppi_arch: Optional[float] = None,
          ppi_other: Optional[float] = None, walls_follow: bool = False, traces: bool = False) -> Dict[str, Any]:
    """The placement of `other` on `arch` from their evidence. `ppi_*` are the
    sheets' PROVEN pt per real inch, None when not proven. `walls_follow`: the caller checks the sheet's wall bodies
    next, so that its frame may lay it (`frame_only` on the answer). `traces`: the sheet is drawn over the architect's plan of
    its floor (plumbing, mechanical), so the walls it shows must be that plan's (plan_parts)."""
    if not arch.get("segs") or not other.get("segs"):
        return {"usable": False, "refused": "a sheet has no linework to take evidence from"}
    if ppi_arch and ppi_other:
        return _attempt(arch, other, ppi_arch, ppi_other, "both sheets' proven scales", walls_follow, traces)
    known = ppi_arch or ppi_other
    if not known:
        return {"usable": False, "refused": "neither sheet's scale is proven, so the ratio between them is not known"}
    # the standard scale nearest first (a set usually shares one). Once one passes, another is read in full only when
    # its candidates explain nearly as much: it could pass too, and then the ratio is not known
    tried: List[dict] = []
    passed: Optional[Tuple[int, float]] = None
    for std in sorted(STANDARD_PPI, key=lambda s: abs(math.log(s / known))):
        if not 0.3 <= known / std <= 3.4:
            continue
        pa, po = (known, std) if ppi_arch else (std, known)
        if passed is not None:
            cols, length = _score(arch, other, pa, po)
            if cols < max(MIN_COLUMNS, RIVAL_RATIO_SHARE * passed[0]) and length < RIVAL_RATIO_SHARE * passed[1]:
                continue
        tried.append(_attempt(arch, other, pa, po, "one proven scale and one standard scale tried", walls_follow, traces))
        if passed is None and tried[-1]["usable"]:
            passed = _score(arch, other, pa, po)
    good = [r for r in tried if r["usable"]]
    if len(good) == 1:
        return good[0]
    if good:
        out = dict(good[0], usable=False)
        out["refused"] = ("more than one standard scale lines up (ratios "
                          + ", ".join(f"{r['ratio']:.3f}" for r in good) + "): the ratio is not known")
        return out
    best = max(tried, key=lambda r: (len((r.get("evidence") or {}).get("kinds") or []),
                                     (r.get("evidence") or {}).get("columns") or 0))
    out = dict(best)
    # the scale is hardly ever what is wrong: where the sheets come nearest to each other, that place's own reason is the reason
    out["refused"] = ("the scale of only one of the two sheets is proven, so every standard scale was tried and none is proven; nearest, at "
                      f"{ratio_words(best['ratio'])}: {best.get('refused')}")
    return out


def ratio_words(ratio: Any) -> str:
    return "one scale for both sheets" if abs(float(ratio) - 1) <= MAX_SCALE_DEV else f"{float(ratio):.3g} times its drawn size"


CONFIRMED, UNCONFIRMED, CONTRADICTED = "confirmed", "not independently confirmed", "contradicted"
#: the census anchor fraction from which unmatched column-sized outlines no longer contradict it. Measured: 37 pairs of
#: different buildings the shift-only rule accepted reach 0.153 at most; true pairs of 588 and Baily are 0.67 and up
COLUMNS_UNHEARD_SHARE = 0.5


#: the verdicts reached last, by what the two sheets hold: one pair is laid together by several stages of a pass
_VERDICTS = Once(400)


def _content(sheet: dict) -> str:
    """A digest of all a Features reads of a sheet."""
    page = sheet.get("page")
    return digest(np.asarray(sheet.get("segs") or (), dtype=float) if not isinstance(sheet.get("segs"), np.ndarray) else sheet["segs"],
                  np.asarray(sheet.get("corners"), dtype=float) if sheet.get("corners") is not None else None,
                  tuple(page) if page else None, sheet.get("words") or (),
                  sheet["bubbles"] if sheet.get("bubbles") is not None else bubbles_of(sheet.get("drawings")))


def confirm(arch: dict, other: dict, dx: float, dy: float, ppi: float,
            corner_share: Optional[float] = None, floors: bool = False, traces: bool = False, walls_follow: bool = False) -> Tuple[str, str, Dict[str, float]]:
    """`_confirm`, worked out once for the same two drawings at the same offset."""
    return _VERDICTS.get((_content(arch), _content(other), float(dx), float(dy), float(ppi), corner_share, floors, traces, walls_follow),
                         lambda: _confirm(arch, other, dx, dy, ppi, corner_share, floors, traces, walls_follow))


def _confirm(arch: dict, other: dict, dx: float, dy: float, ppi: float,
             corner_share: Optional[float] = None, floors: bool = False, traces: bool = False, walls_follow: bool = False) -> Tuple[str, str, Dict[str, float]]:
    """(verdict, why, drift - with what is said beside it, `says`, `against`, `other_way` and `parts`) of the evidence on the shift-only
    census' offset (A display pt), read at its own assumption of one scale.

    CONTRADICTED only on positive evidence: the drawings decide another placement; a different placement beats this one on
    grid names, columns or inner walls and loses on none of them; a shared grid name does not meet here; both sheets
    draw columns and next to none of them stands where the other's does; a part of the sheet is another drawing; the
    sheet draws a part the plan holds twice; or it runs off the plan's scale or turn. CONFIRMED when two kinds of evidence decide this
    placement. Anything else is thin evidence: UNCONFIRMED, and the census' answer stands.
    `floors`: the two sheets are two floors of one building in one set, whose inner walls need not stand on each other.
    `traces`: the sheet is drawn over the architect's plan; `walls_follow`: its walls are checked next (align)."""
    a, o0 = _features(arch, ppi, 0), _features(other, ppi, 0)
    t = np.array([dx, dy], dtype=float) / ppi
    here = refine(a, o0, t)
    if np.abs(here - t).max() > DISTINCT_IN:
        here = t
    p0 = read_placement(a, o0, here)
    p0["rotation"] = 0
    p0["explained"] = {k: on_the_sheet(v, 0) for k, v in p0.pop("sets").items()}
    skew = _skew(arch, other, ppi, ppi)
    away = _with_skew(_drift_of(a, o0, p0), skew, a, o0, here)

    def said(verdict, why):
        return verdict, why, away
    if p0["grid_bad"]:
        return said(CONTRADICTED, f"{p0['grid_bad']} grid line(s) of the same name do not meet at this offset")
    heard = corner_share is None or corner_share < COLUMNS_UNHEARD_SHARE
    why = (_skew_why(skew) if away["worst_in"] > COLUMN_MATCH_IN and _believed(away) else None) or (
        columns_apart(a, o0, p0) if heard else None) or _drift_why(away)
    if why:
        return said(CONTRADICTED, why)
    # the count only shifts, so its rivals are shifts; the sheet turned or in a mirror is seen over the same ground
    reads, o_of = placements(arch, other, ppi, ppi, rotations=(0,))
    reads = [p0] + [q for q in reads if not (q["rotation"] == 0 and np.abs(q["t"] - here).max() <= 0.5)]
    d = decide(reads, o_of, floors, a)
    best = d["best"]
    if d["ok"] and not _same(best, p0):
        return said(CONTRADICTED, _elsewhere(best, p0, "the drawings' evidence puts the sheet"))
    for q in reads:
        if _same(q, p0):
            continue
        beats, loses = [], []
        for k in ("grid", "columns", "walls"):
            mine, theirs = only(k, q, p0)
            if mine >= MIN_ONLY[k] and mine >= MIN_MARGIN * theirs and _speaks(k, q, o_of[q["rotation"]]):
                beats.append(k)
            if theirs >= MIN_ONLY[k] and theirs >= MIN_MARGIN * mine and _speaks(k, p0, o0):
                loses.append(k)
        if beats and not loses:
            return said(CONTRADICTED, _elsewhere(q, p0, f"the {' and '.join(beats)} evidence puts the sheet"))
    why = second_plan(a, o0, p0) or repeated_part(a, o_of, p0, reads, d.get("support") if _same(best, p0) else ())
    if why:
        return said(CONTRADICTED, why)
    if floors:                          # which walls stand inside says nothing of another floor
        return said(CONFIRMED if d["ok"] else UNCONFIRMED,
                    "; ".join(d["why"]) or "the " + " and ".join(d["support"]) + " evidence agrees")
    seen = seen_otherwise(a, o0, p0, {**TURNED, **MIRRORED})
    why = _otherwise_why(seen)
    if why and seen[1] >= max(MIN_MARGIN * seen[2], OTHERWISE_SHARE * (o0.own["x"].sum() + o0.own["y"].sum())):
        return said(CONTRADICTED, why)
    beside = _said_beside(a, o0, p0, lot_agrees(a, o0, here), d.get("support") if _same(best, p0) else (), traces, walls_follow, floors)
    away.update(says=beside["says"], against=beside["why"], parts=PARTS.stored(beside["parts"], ppi), other_way=list(seen) if seen[0] else None)
    d["why"] += [w for w in (why, _walls_why(walls_hold(a, o0, here, d.get("support"))) if d["ok"] else None) if w] + beside["why"]
    share = f"{_inner_share(p0, o0):.0%} of the sheet's lines inside the building stand on the plan's"
    if not d["why"]:
        return said(CONFIRMED, "the " + " and ".join(d["support"]) + f" evidence agrees; {share}")
    return said(UNCONFIRMED, "; ".join(d["why"] + [share]))


def _elsewhere(q: dict, p: dict, who: str) -> str:
    if q["rotation"] != p["rotation"]:
        return f"{who} turned {q['rotation']} degrees from this"
    x, y = q["t"] - p["t"]
    return f"{who} {math.hypot(x, y) / 12:.1f} ft from this offset"


#: what a stored row keeps of a placement the evidence decided, so the gates
#: that re-read the row (plan_registration_confidence) can check it again
ROW_KEYS = ("proven_by", "ratio", "ratio_from", "rotation", "skew_deg", "holdout_in", "scale_check",
            "spread", "evidence", "rms_in", "max_in", "drift", "remarks", "parts")


# ── the one entry point for a discipline pair ──────────────────────────────

def plan_ppi(page) -> Optional[float]:
    """The pt per real inch of a page's plan drawing, only when plan_scale
    PROVED it: the verified viewports that are not details, one value."""
    try:
        from lib import plan_scale as SC
        sheet = SC.read_sheet(page)
    except Exception:
        log.warning("plan_align: the page's scale could not be read", exc_info=True)
        return None
    try:
        page._scale_sheet = sheet                   # one_plan_scale asks the same page next
    except AttributeError:
        pass
    return ppi_of(sheet)


def one_plan_scale(page) -> Optional[tuple]:
    """The scale plan_scale proves for a sheet that draws ONE plan (its one_plan_scale): what a length may be stated at, where
    plan_ppi only says which sheets may be laid on each other. None when it is not proven or could not be read."""
    from lib import plan_scale as SC
    try:
        sheet = getattr(page, "_scale_sheet", None) or SC.read_sheet(page)
        return SC.one_plan_scale(sheet)
    except Exception:
        log.warning("plan_align: the page's scale could not be read", exc_info=True)
        return None


def ppi_of(sheet) -> Optional[float]:
    """plan_ppi of a page plan_scale.read_sheet already read."""
    got = []
    for v in sheet.viewports:
        if v.verified and v.pt_per_in:
            x0, y0, x1, y1 = v.drawing_bbox
            got.append(((x1 - x0) * (y1 - y0), v.pt_per_in))
    if not got:
        return None
    got.sort(reverse=True)
    biggest = got[0][1]
    # a second drawing of comparable size at another scale: which one is the plan is not decided here
    if any(abs(p / biggest - 1) > 0.01 and area >= 0.5 * got[0][0] for area, p in got[1:]):
        return None
    return float(biggest)


def _lazy(v) -> Optional[float]:
    return v() if callable(v) else v


def _names(arch: dict, other: dict) -> str:
    return f"{other.get('name') or 'the other sheet'} against {arch.get('name') or 'the architectural sheet'}"


def describe(sheet: dict, page, row: Optional[dict] = None) -> dict:
    """`sheet` (plan_sheet.load_sheet's) with what the evidence reads besides its linework: the grid bubbles of its page,
    its proven scale (read only if asked) and its sheet number for the words of a refusal."""
    sheet["bubbles"] = bubbles_of(getattr(page, "drawings", None))
    if row is not None:
        sheet.setdefault("name", str(row.get("sheet_number") or "a sheet"))
    sheet["pt_per_in"] = functools.lru_cache(1)(functools.partial(plan_ppi, page))
    return sheet


DIFFERENT_SCALES = "the two sheets are proven at different scales: a shift cannot line them up"


def _checked(old: dict, arch: dict, other: dict, floors: bool = False, traces: bool = False, walls_follow: bool = False,
             columns_heard: bool = True) -> Optional[dict]:
    """A usable shift-only registration `old`, read against the drawings' evidence; None when the two sheets' proven scales
    differ. The offset itself is never changed."""
    pa, po = _lazy(arch.get("pt_per_in")), _lazy(other.get("pt_per_in"))
    k = scale_of(old)
    if po and k != 1.0:
        po *= k                                     # the offset holds for the sheet brought to the plan's size (plan_lineup.at_one_scale)
    if pa and po and abs(pa / po - 1) > MAX_SCALE_DEV:
        return None
    if old.get("dx") is None:
        return old
    if arch.get("segs") and other.get("segs"):
        ppi = pa or po or DEFAULT_PPI
        if k != 1.0:
            other = _at_size(other, k)
        verdict, why, away = confirm(arch, other, old["dx"], old["dy"], ppi, old.get("anchor_fraction") if columns_heard else 1.0,
                                     floors, traces, walls_follow)
        away = dict(away)                           # the verdict is kept for the next stage that asks
        for key, name in (("says", "remarks"), ("against", "against"), ("other_way", "other_way"), ("parts", "parts")):
            got = away.pop(key, None)
            if got:
                old[name] = got
        if old.get("max_in") is not None:
            k = ppi / PT_PER_INCH                   # the census counts in inches of a 1/4" sheet
            wide = _widened(old["max_in"] / k, away)
            if wide > old["max_in"] / k:
                old.update(max_in=round(wide * k, 3), drift=away)
    else:
        verdict, why = UNCONFIRMED, "a sheet has no linework to take evidence from"
    old.update(independently_confirmed=verdict == CONFIRMED, confirmation=why)
    if verdict == CONTRADICTED:
        old.update(usable=False, refused=f"{_names(arch, other)}: the shift-only offset is not borne out: {why}")
    return old


def _at_size(sheet: dict, k: float) -> dict:
    """`sheet` as if it had been drawn `k` times as large."""
    out = {key: v for key, v in sheet.items() if key not in ("_features", "drawings")}
    out["segs"] = [tuple(v * k for v in s) for s in sheet["segs"]]
    if sheet.get("corners") is not None:
        out["corners"] = np.asarray(sheet["corners"], dtype=float) * k
    if sheet.get("page"):
        out["page"] = tuple(v * k for v in sheet["page"])
    out["words"] = [(w[0], w[1] * k, w[2] * k, *w[3:]) for w in sheet.get("words") or ()]
    held = sheet["bubbles"] if sheet.get("bubbles") is not None else bubbles_of(sheet.get("drawings"))
    out["bubbles"] = [tuple(v * k for v in b) for b in held]
    return out


def rechecked(registration: dict, arch: dict, other: dict) -> dict:
    """A usable placement another proof reached (the walls of the structure), asked what every other is asked: do the drawings say it lies elsewhere?
    Columns that stand on nothing of the plan are no evidence against a place the walls hold and hold nowhere else (WALLS_HOLD): the plan leaves them
    out, as a roof's does."""
    old = dict(registration)
    here, there = old.get("walls_here") or 0.0, old.get("walls_there") or 0.0
    got = _checked(old, arch, other, columns_heard=not (here >= WALLS_HOLD[0] and here >= WALLS_HOLD[1] * there))
    return dict(old, usable=False, refused=DIFFERENT_SCALES) if got is None else got


def lot_at(arch: dict, other: dict, rg: dict) -> Optional[Dict[str, Any]]:
    """The lot both sheets draw, at the offset of `rg`, as register_sheets gives it: whichever way a sheet was placed, the lot can speak for its place."""
    if not (arch.get("segs") and other.get("segs")) or rg.get("dx") is None or int(rg.get("rotation") or 0):
        return None
    k = scale_of(rg)
    ppi = _lazy(arch.get("pt_per_in")) or (_lazy(other.get("pt_per_in")) or 0) * k or None
    if not ppi:
        return None
    lot = lot_agrees(_features(arch, ppi, 0), _features(other if k == 1.0 else _at_size(other, k), ppi, 0), np.array([rg["dx"], rg["dy"]], dtype=float) / ppi)
    return dict(lot, ppi=ppi) if lot else None


def at_another_scale(arch: dict, other: dict, load: Callable[[Any], dict], *, census: Callable[..., dict]) -> Callable[[Any], dict]:
    """The `again` of plan_lineup.at_one_scale: `load` reads the sheet from its page brought to the plan's size, and the pair goes through the
    checked door like one drawn at one scale. A proven scale of `other` stays proven at that size, so a size it contradicts is refused."""
    def again(page) -> dict:
        sheet = load(page)
        if isinstance(sheet, dict):
            describe(sheet, page)
            po, k = _lazy(other.get("pt_per_in")), float(page.scale_k)
            sheet.update(name=other.get("name"), pt_per_in=po and po * k)
        return checked_shift(arch, sheet, census=census, keep_arch=True)
    return again


def checked_shift(arch: dict, other: dict, *, census: Callable[..., dict], keep_arch: bool = False, floors: bool = False,
                  traces: bool = False, picture: bool = False, **census_kw) -> Dict[str, Any]:
    """THE DOOR FOR A READER THAT ONLY SHIFTS (a mechanical sheet or a sleeve sheet over its plan, one floor's plan over
    another's): `census`'s answer, and when it is usable the same check register_sheets makes of it. It never places a pair
    the census refused, so the reader needs no ratio and no turn. `independently_confirmed` False means the position rests
    on the shift-only rule alone: the reader says so (not_proven) and lets no number stand on it. `keep_arch`: more sheets are
    laid on this same plan, so what was read from it is kept. `floors`: two floors of one building are laid on each other.
    `traces`: the sheet is drawn over this plan (align). `picture`: the floors are only stood on each other to be looked at. One set draws
    its floors one way round, so where a building as good as the same from the left and from the right leaves the hand open and
    nothing else, the floor is shown as it is drawn, and the position is said to be not proven."""
    old = dict(census(arch, other, **census_kw))
    hand = old.get("refused") if picture and floors and old.get("hand_open") and old.get("dx") is not None else None
    if hand:
        old.update(usable=True, refused=None)
    if not old.get("usable"):
        return old
    got = _checked(old, arch, other, floors, traces)
    if hand and got is not None and got.get("usable"):
        got.update(independently_confirmed=False, confirmation=hand)
    for s in ((other,) if keep_arch else (arch, other)):        # the verdict is kept (_VERDICTS); what it was read from is not needed again
        s.pop("_features", None)
    if got is None:
        old.update(usable=False, refused=DIFFERENT_SCALES)
        return old
    return got


def proven_shift(arch: dict, other: dict, *, census: Callable[..., dict], **census_kw) -> Dict[str, Any]:
    """checked_shift for a reader whose numbers stand on the position: one that is not proven is refused in those words."""
    got = checked_shift(arch, other, census=census, **census_kw)
    why = not_proven(got) if got.get("usable") else None
    if why:
        got.update(usable=False, refused=f"{_names(arch, other)}: {why}")
    return got


#: SHEETS OF ONE OFFICE LIE ON ONE PAGE ALIKE. A sheet whose own walls stand at a place, and which cannot tell that place from one a foot
#: along by itself, is settled by its sisters: SISTERS_ASKED of them that are proven by themselves lie on this same plan at this same
#: place, to SISTER_IN. They never prove it alone: the sheet's walls must be the plan's there (SISTER_AGREE of its parts, all over the
#: building). Laid on a sister itself (`through`), its lot falling on the plan's within SISTER_LOT_IN does with LOT_AGREE of its parts:
#: another building on this lot and core has had 0.44 to 0.49 of them agree, a right first-floor framing 0.58
SISTERS_ASKED, SISTER_IN, SISTER_AGREE, SISTER_REACH, SISTER_LOT_IN, LOT_AGREE = 2, 1.5, 0.60, 0.75, 0.5, 0.52
SISTER = "sister sheets"


def by_sisters(registration: dict, places: Sequence[dict], through: Optional[str] = None) -> dict:
    """The registration again where only its place was open and `places` - {"name", "dx", "dy", "ratio", "rotation"} of sheets proven by
    themselves - are the one it came nearest to itself; else as it was. Nothing is moved: the place is the sheet's own.
    `through`: the place is of one sister this sheet itself was laid on (the words for it). That says its hand as well, which a sheet
    that fits the plan both ways round does not."""
    rg, own = registration, registration.get("open")
    if rg.get("usable") or not own or rg.get("dx") is None:
        return rg
    turned = lambda r: (round(float(r.get("ratio") or 1.0), 3), int(r.get("rotation") or 0))                    # noqa: E731
    far = lambda r: max(abs(float(r["dx"]) - rg["dx"]), abs(float(r["dy"]) - rg["dy"])) / own["ppi"]             # noqa: E731
    same = {r["name"]: r for r in places if turned(r) == turned(rg) and far(r) <= SISTER_IN}
    lot = through and own["lot_in"] is not None and own["lot_in"] <= SISTER_LOT_IN and own["agree"] >= LOT_AGREE and own["reach"] >= SISTER_REACH
    if len(same) < (1 if through else SISTERS_ASKED) or (own["hand"] and not through) or not (lot or (own["agree"] >= SISTER_AGREE and own["reach"] >= SISTER_REACH)):
        return rg
    off = max(far(r) for r in same.values())
    names = sorted(same)
    how = (f"{own['agree']:.0%} of its parts agree with the plan here" + (", its lot falls on the plan's" if lot else "") + ", and "
           + (through or f"{' and '.join(names[:3])}{' and others' if len(names) > 3 else ''}, proven by themselves, lie on this plan at the same place"))
    out = {k: v for k, v in rg.items() if k not in ("open", "independently_confirmed", "confirmation", "against")}
    out.update(usable=True, refused=None, proven_by="evidence", witness=SISTER, witness_text=how,
               max_in=max(float(rg["max_in"]), off * own["ppi"] / PT_PER_INCH))
    return out


def settled_by_sisters(registration: Optional[dict]) -> bool:
    """Whether the row says that its sister sheets settled its place (by_sisters): it then has no two kinds of evidence of its own, no
    hold-out and no scale check, and is not asked for them - its ratio is the one its sisters were proven at."""
    rg = registration or {}
    return rg.get("proven_by") == "evidence" and rg.get("witness") == SISTER and bool(rg.get("witness_text")) and rg.get("max_in") is not None


def not_proven(registration: Optional[dict]) -> Optional[str]:
    """Why a usable registration's position is not proven, in words for the result that rests on it; None when a second,
    independent proof stands behind it: the drawings' evidence, or the structure standing in the architect's walls. A row
    that records neither verdict was stored before the proof was asked for: the count of that time says nothing of today's
    rules, so nothing says it is proven."""
    rg = registration or {}
    if rg.get("independently_confirmed") is True or rg.get("wall_check") is True:
        return None
    if rg.get("proven_by") == "evidence":
        return NOT_PROVEN + " (its frame lays it, and its walls were not checked)" if rg.get("frame_only") else None
    if "independently_confirmed" not in rg:         # a structure row that stored its shares and no verdict among them
        return PROOF_NOT_RECORDED
    return NOT_PROVEN + (f" ({rg['confirmation']})" if rg.get("confirmation") else "")


#: the walls hold a place by themselves: this share of their faces stands in the architect's, this many times what stands there at the runner-up
WALLS_HOLD = (0.6, 5.0)
#: how columns_apart ends: the one refusal by the drawings that the walls may answer
COLUMNS_APART = "the plan leaves the structure's columns out, and nothing here says which"

#: the proof a structural sheet borrows from the floor next to it (plan_structural.neighbour_position)
NEIGHBOUR = "neighbouring floor"
#: ... or from the lot both sheets draw around the building (lot_agrees)
LOT = "lot line"
NOT_PROVEN = "the position of this sheet over the plan is not proven by a second, independent reading"
PROOF_NOT_RECORDED = ("this row was stored before the position of a sheet was proven by a second reading: run the pass again")

#: what the titles decide and no drawing does, for every pair
FLOOR_BASIS = ("the floor is the one both printed titles name, in the series of the sheet numbers; no drawing check tells one "
               "floor from another like it")


def position_basis(registration: Optional[dict]) -> str:
    """What proves this pair, in words for a result that rests on it: the floor by the titles, the position by the reading
    that really stands behind this row."""
    return f"{FLOOR_BASIS}; the position is {position_words(registration)}" + "".join(f"; {r}" for r in (registration or {}).get("remarks") or ())


def position_words(registration: Optional[dict]) -> str:
    """The reading that stands behind the position alone, for the reader."""
    rg = registration or {}
    kind = str(rg.get("wall_check_kind") or "wall bodies").replace(" bodies", "s")
    if rg.get("witness") == NEIGHBOUR:
        how = f"proven through the next floor: {rg.get('witness_text') or 'its walls stand in the plan and the two sheets agree'}"
    elif rg.get("witness") == LOT:
        how = f"proven by the walls and by the lot, each by itself: {rg.get('witness_text')}"
    elif rg.get("witness") == SISTER:
        how = f"proven by the sheet's own lines and its sister sheets together: {rg.get('witness_text')}"
    elif rg.get("wall_check") is True:
        how = f"proven by the structure's {kind} standing in the architect's here and at no other place as well"
    elif rg.get("proven_by") == "evidence":
        how = "proven by the drawings: the " + " and ".join((rg.get("evidence") or {}).get("kinds") or ["linework"]) + " agree on it"
    elif rg.get("independently_confirmed") is True:
        how = "proven by a second reading of both drawings, apart from the corners it was found by"
    else:
        how = not_proven(rg) or "not proven"
    return how + (f" ({rg['lined_up']})" if rg.get("lined_up") else "")


def register_sheets(arch: dict, other: dict, *, census: Callable[..., dict],
                    census_arch: Optional[dict] = None, census_other: Optional[dict] = None, walls_follow: bool = False, traces: bool = False,
                    **census_kw) -> Dict[str, Any]:
    """The registration of a discipline pair.

    `census` is plan_sheet.register_offset (the translation rule). An offset it
    accepts is read again against the drawings' evidence (`confirm`): a
    contradiction refuses the pair by name, thin evidence keeps the answer and
    says `independently_confirmed` False. The offset itself is never changed;
    a refused pair is placed by the evidence only if it passes every rule there.
    Where the two sheets' proven scales differ a shift cannot line them up, and
    the evidence decides, at the ratio the proven scales give.
    `arch` / `other` may carry "pt_per_in" (a number or a function returning
    one) and "name". `census_arch` / `census_other` are the dicts the census
    reads when they differ (an underlay). `traces`: the sheet is drawn over this plan (align)."""
    old = dict(census(census_arch or arch, census_other or other, **census_kw))
    if old.get("usable"):
        got = _checked(old, arch, other, traces=traces, walls_follow=walls_follow)
        if got is not None and got.get("usable"):
            return got
        if got is None:
            old.update(usable=False, refused=DIFFERENT_SCALES)
        else:                           # contradicted: the drawings are asked where they put the sheet, by the same rules
            old = got
    if not arch.get("segs") or not other.get("segs"):
        return old                      # no linework to take evidence from: the census' refusal stands
    pa, po = _lazy(arch.get("pt_per_in")), _lazy(other.get("pt_per_in"))
    new = align(arch, other, ppi_arch=pa, ppi_other=po, walls_follow=walls_follow, traces=traces)
    if new.get("usable"):
        said = ("independently_confirmed", "confirmation", "drift", "scale", "turned", "remarks", "against", "other_way", "parts")      # of the census' offset
        out = {k: v for k, v in old.items() if k not in said}
        # the census' own numbers describe a translation that is not this placement
        out.update({k: None for k in ("best_peak_anchors", "second_peak_anchors", "margin", "anchor_fraction",
                                      "best_peak", "offset_from_best_pt", "sweep")})
        out.update(new)
        out["anchors"] = new["evidence"]["columns"] + new["evidence"]["wall_lines"]
        out["census_refused"] = old.get("refused")
        return out
    why = f"{_names(arch, other)}: {new.get('refused')}"
    near = (new.get("evidence") or {}).get("kinds") and new.get("dx") is not None
    corners = old.get("refused")
    # `evidence_refused` is the part of the refusal that the drawings' evidence adds: the rest is what the corners say (plan_structural reads that)
    if near:                                        # the place that came nearest is the drawings', not the corner count's: one place, one reason
        old["corners_at"] = {**{k: old.get(k) for k in ("dx", "dy", "rotation", "max_in", "rms_in", "scale")}, "ratio": scale_of(old), "refused": corners}
        old.update(usable=False, ratio=new.get("ratio", 1.0), evidence=new.get("evidence"))
        old.pop("scale", None)                      # ... and it is counted at the drawings' own ratio
        old.update({k: new.get(k) for k in ("dx", "dy", "rotation", "max_in", "rms_in")})
        old.update({k: new[k] for k in ("open", "parts", "lot", "remarks", "ratio_from", "drift") if new.get(k)})
        if abs(float(new.get("ratio") or 1) - 1) > MAX_SCALE_DEV:
            # the count of corners knows one scale only: what it found at its own place is no word about this sheet
            old["evidence_refused"] = old["refused"] = f"{why}; the count of corners only knows two sheets of one scale, and says nothing here"
        else:
            old["evidence_refused"] = why + ("; and by the count of corners: " if corners else "")
            old["refused"] = old["evidence_refused"] + (corners or "")
    else:                                           # `ratio` stays the one the refused offset itself was counted at (scale_of)
        old.update(usable=False, ratio=scale_of(old), evidence=new.get("evidence"))
        old["evidence_refused"] = f"; and by the drawings' evidence, {why}" if corners else why
        old["refused"] = (corners or "") + old["evidence_refused"]
    return old


__all__ = ["align", "register_sheets", "checked_shift", "proven_shift", "rechecked", "at_another_scale", "by_sisters", "describe", "not_proven", "position_basis", "position_words", "ppi_of", "to_arch_point", "quarter", "plan_ppi", "Features", "placements",
           "decide", "holdout", "fitted_scale", "MAX_SCALE_DEV", "MAX_HOLDOUT_IN", "DISTINCT_IN", "STANDARD_PPI"]
