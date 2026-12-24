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
least one of the two is the inner walls or the grid names: the columns, the
outline and the corners drawn on them are one frame, the same on every floor and
on the building next door), no kind prefers another by that margin, the support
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

import functools
import logging
import math
import re
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np
from scipy.spatial import cKDTree

from lib import plan_registration as reg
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
#: linework this close to the edge of the other sheet's drawing is its outline
OUTLINE_BAND_IN = 36.0
#: a segment this long (share of the paper) or this near its edge is the sheet's frame, not the building
FRAME_SHARE, FRAME_MARGIN_PT = 0.8, 54.0
MIN_COLUMN_SHARE = 0.30
#: the search: candidates are first read on every COARSE_STEP-th sample; per turn the KEEP_EACH best by columns, linework
#: and corners are read in full, if they reach KEEP_SHARE of the best of any turn
COARSE_STEP = 4
KEEP_EACH = 8
KEEP_SHARE = 0.4
#: after one standard ratio passes, another is read in full when its candidates explain this share of as much
RIVAL_RATIO_SHARE = 0.6
#: a vote lattice up to this many cells is counted in place; a larger one is sorted (the same peaks either way)
DENSE_CELLS = 40_000_000
#: the vote cells looked at first for the best peaks
PEAKS_READ = 2000
#: threads for the nearest-line searches (the same answers as one)
WORKERS = 1
#: the scale assumed to read the census' own offset when neither sheet's is proven (1/4" = 1'-0")
DEFAULT_PPI = 1.5
#: the matches must span this much of the other sheet's structure, both ways
MIN_SPREAD = reg.MIN_ANCHOR_SPREAD_FRAC
CANDIDATES_PER_SOURCE = 12

#: of the kinds of evidence, those that tell one floor or building from another on the same columns and outline
OWN_KINDS = frozenset(("grid", "walls"))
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
#: meets and DRIFT_MORE_IN more of it, and refuses the pair from DRIFT_REFUSE_GAIN. A run-off within DRIFT_SAID_IN of the
#: residual already stated is the same answer
DRIFT_LINE_IN, DRIFT_OVERLAP_IN, DRIFT_REACH_IN = 20.0, 8.0, 16.0
MAX_DRIFT, MAX_TURN, DRIFT_STEP = 0.015, 0.008, 0.0005
DRIFT_GAIN, DRIFT_REFUSE_GAIN, DRIFT_MORE_IN, DRIFT_SAID_IN = 1.10, 1.25, 200.0, 0.25
#: a stretch of at least SECOND_PLAN_PART of the other sheet that hardly meets here and stands on the plan
#: SECOND_PLAN_SHARE elsewhere, SECOND_PLAN_TIMES as much as here and SECOND_PLAN_IN inches of it, is another drawing
#: on the same paper (a few lines of a thin sheet find a place anywhere)
SECOND_PLAN_IN = 1500.0
SECOND_PLAN_PART, SECOND_PLAN_SHARE, SECOND_PLAN_TIMES, SECOND_PLAN_REACH_IN = 0.15, 0.40, 3.0, 240.0
#: a sheet under this share of the plan both ways draws one part of it (a stair, a core); another place at least
#: REPEAT_APART_IN away that explains this share as much is the same part drawn twice in the building
FRAGMENT_SHARE, REPEAT_SHARE, REPEAT_APART_IN = 0.55, 0.50, 36.0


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
    k = float(registration.get("ratio") or 1.0)
    q = quarter(np.array([[x, y]]), int(registration.get("rotation") or 0))[0] * k
    return float(q[0] - registration["dx"]), float(q[1] - registration["dy"])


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
    for pos, lo, hi in S[order]:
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
    out = []
    for i, (pos, lo, hi) in enumerate(lines):
        n = max(int((hi - lo) / SAMPLE_IN), 1)
        t = lo + (np.arange(n) + 0.5) * (hi - lo) / n
        out.append(np.stack([np.full(n, pos), t, np.full(n, i)], 1))
    return np.vstack(out) if out else np.zeros((0, 3))


def dashed(lines: np.ndarray) -> np.ndarray:
    """A broken line (a lot line, a line above) joined into one: DASH_COUNT or
    more short pieces on one line, each within DASH_GAP_IN of the next. Two
    drawings dash the same line at different phases, so only the whole compares."""
    if not len(lines):
        return lines
    out: List[Tuple[float, float, float]] = []
    chain: List[np.ndarray] = []

    def close():
        if len(chain) >= DASH_COUNT:
            out.append((float(np.median([c[0] for c in chain])), chain[0][1], max(c[2] for c in chain)))
        else:
            out.extend(tuple(c) for c in chain)
        chain.clear()

    for row in lines[np.lexsort((lines[:, 1], np.round(lines[:, 0] / 0.5)))]:
        short = row[2] - row[1] <= DASH_MAX_IN
        if chain and not (short and abs(row[0] - chain[-1][0]) <= 0.5 and 0 <= row[1] - chain[-1][2] <= DASH_GAP_IN):
            close()
        if short:
            chain.append(row)
        else:
            out.append(tuple(row))
    close()
    return np.array(out, dtype=float).reshape(-1, 3)


def rectangles(H: np.ndarray, V: np.ndarray, lo: float, hi: float, snap: float) -> np.ndarray:
    """Closed axis rectangles with both sides in [lo, hi]: [(cx, cy, w, h)].
    Each side must be drawn (one segment covering it)."""
    if not len(H) or not len(V):
        return np.zeros((0, 4))
    H = H[(H[:, 2] - H[:, 1] >= lo - snap) & (H[:, 2] - H[:, 1] <= hi + snap)]
    V = V[(V[:, 2] - V[:, 1] >= lo - snap) & (V[:, 2] - V[:, 1] <= hi + snap)]
    vx = np.argsort(V[:, 0])
    Vs = V[vx]
    groups: Dict[Tuple[int, int], List[Tuple[float, float, float]]] = {}
    for y, x0, x1 in H:
        groups.setdefault((int(round(x0 / snap)), int(round(x1 / snap))), []).append((y, x0, x1))

    def side(x, y0, y1) -> bool:
        i = np.searchsorted(Vs[:, 0], x - snap)
        while i < len(Vs) and Vs[i, 0] <= x + snap:
            if Vs[i, 1] <= y0 + snap and Vs[i, 2] >= y1 - snap:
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
        H, V = _axis_segments(segs)
        self.corners = corners / ppi
        H, V = H / ppi, V / ppi
        # a segment's snapping is paper precision, never more than an inch
        snap = min(1.0, 0.6 / ppi)
        R = rectangles(H, V, COLUMN_MIN_IN, COLUMN_MAX_IN, snap)
        self.columns = R
        self.lines = {"x": lines_of(V, 2.0, LINE_MIN_IN), "y": lines_of(H, 2.0, LINE_MIN_IN)}
        self.pieces = {"x": dashed(lines_of(V, 2.0, PIECE_MIN_IN)), "y": dashed(lines_of(H, 2.0, PIECE_MIN_IN))}
        self.samples = {ax: samples_of(self.pieces[ax]) for ax in ("x", "y")}
        # which samples lie at the edge of the drawing
        every = np.vstack([np.stack([self.samples["x"][:, 0], self.samples["x"][:, 1]], 1),
                           np.stack([self.samples["y"][:, 1], self.samples["y"][:, 0]], 1)])
        if len(every):
            lo, hi = every.min(0), every.max(0)
        else:
            lo = hi = np.zeros(2)
        self.edge = {}
        for i, ax in enumerate(("x", "y")):
            P = self.samples[ax]
            xy = P[:, :2] if i == 0 else P[:, [1, 0]]
            self.edge[ax] = (((xy - lo) <= OUTLINE_BAND_IN) | ((hi - xy) <= OUTLINE_BAND_IN))[:, i]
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

    def line_tree(self, ax: str):
        """The samples of one direction, the across-line axis stretched so that a
        square search is LINE_MATCH_IN across and SAMPLE_IN along."""
        if ax not in self._line_trees:
            P = self.samples[ax][:, :2]
            self._line_trees[ax] = cKDTree(P * np.array([SAMPLE_IN / LINE_MATCH_IN, 1.0])) if len(P) else None
        return self._line_trees[ax]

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


def _features(sheet: dict, ppi: float, rotation: int) -> Features:
    """Features(), read once per sheet, scale and turn (the standard scales are
    tried one after another on the same two sheets)."""
    cache = sheet.setdefault("_features", {})
    key = (round(float(ppi), 9), int(rotation))
    if key not in cache:
        cache[key] = Features(sheet, ppi, rotation)
    return cache[key]


# ── candidate placements: t with  other = arch + t  (inches) ───────────────

def _peaks(T: np.ndarray, W: Optional[np.ndarray] = None, cell: float = 2.0,
           n: int = CANDIDATES_PER_SOURCE, sep: float = DISTINCT_IN) -> List[np.ndarray]:
    """The n best separated peaks of a cloud of shift votes."""
    if not len(T):
        return []
    out: List[np.ndarray] = []
    # two half-offset lattices, so no peak is split by a cell edge: (each vote's cell, the held cells, what each holds)
    lattices, vals = [], []
    for off in (0.0, cell / 2):
        k = np.floor((T + off) / cell).astype(np.int64)
        # one integer per cell: sorting 2-D rows is many times slower
        key = k[:, 0] - k[:, 0].min()
        size = int(key.max()) + 1
        for i in range(1, k.shape[1]):
            n_i = int(np.ptp(k[:, i])) + 1
            key = key * n_i + (k[:, i] - k[:, i].min())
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
        C = np.zeros((len(pick), T.shape[1]))
        for n_l, (key, cells) in enumerate(lattices):
            here = (pick < first) == (n_l == 0)
            if not here.any():
                continue
            mine = cells[pick[here] - (0 if n_l == 0 else first)]
            at = np.full(int(cells[-1]) + 1, -1, dtype=np.int32)
            at[mine] = np.arange(len(mine), dtype=np.int32)
            slot = at[key]
            v = np.flatnonzero(slot >= 0)
            slot, w = slot[v], np.ones(len(v)) if W is None else W[v]
            total = np.bincount(slot, weights=w, minlength=len(mine))
            C[here] = np.stack([np.bincount(slot, weights=w * T[v, i], minlength=len(mine)) / total for i in range(T.shape[1])], 1)
        return C
    # the best first, ties in cell order; the few best cells are nearly always enough, so the rest are sorted only if not
    for most in (PEAKS_READ, len(S)):
        out = []
        pick = np.arange(len(S)) if most >= len(S) else np.flatnonzero(S >= np.partition(S, len(S) - most)[len(S) - most])
        C = centres(pick)
        for i in np.argsort(-S[pick], kind="stable"):
            if all(np.abs(C[i] - p).max() > sep for p in out):
                out.append(C[i])
                if len(out) >= n:
                    return out
        if len(pick) == len(S):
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
        T = (B[:, None, 0] - A[None, :, 0]).reshape(-1, 1)
        W = np.minimum(B[:, None, 2] - B[:, None, 1], (A[:, 2] - A[:, 1])[None, :]).reshape(-1)
        axis_peaks[ax] = [p[0] for p in _peaks(T, W, cell=1.0, n=8)]
    out += [np.array([x, y]) for x in axis_peaks["x"] for y in axis_peaks["y"]]
    # drawn corners
    if len(a.corners) and len(o.corners):
        step = max(1, len(o.corners) // 1500)
        step_a = max(1, len(a.corners) // 4000)
        T = (o.corners[::step, None, :] - a.corners[None, ::step_a, :]).reshape(-1, 2)
        out += _peaks(T)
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
    tree = cKDTree(a.columns[:, :2])
    used, res, at = set(), [], []
    d, j = tree.query(o.columns[:, :2] - t, k=min(4, len(a.columns)), distance_upper_bound=COLUMN_MATCH_IN)
    d, j = d.reshape(len(o.columns), -1), j.reshape(len(o.columns), -1)
    for i in np.argsort(d[:, 0], kind="stable"):
        for dist, jj in zip(d[i], j[i]):
            if not np.isfinite(dist) or jj in used:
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
    start = np.ones(len(ok), dtype=bool)
    start[1:] = (ok[1:] != ok[:-1]) | (line[1:] != line[:-1])
    group = np.cumsum(start) - 1
    return ok & (np.bincount(group)[group] >= least)


def _medians(v: np.ndarray, line: np.ndarray, start: np.ndarray, n: np.ndarray) -> np.ndarray:
    """The median of `v` over each picked line's samples (`start`, `n` in the order of `line`), all at once."""
    if not len(n):
        return np.zeros(0)
    s = v[np.lexsort((v, line))]
    return (s[start + (n - 1) // 2] + s[start + n // 2]) / 2


def screen(a: Features, o: Features, t) -> Tuple[int, float, int]:
    """(columns, inches of linework, corners) a candidate explains, read on every COARSE_STEP-th sample: it only says
    which candidates are worth reading properly."""
    cols = 0
    if len(a.columns) and len(o.columns):
        d, j = a.column_tree.query(o.columns[:, :2] - t, distance_upper_bound=COLUMN_MATCH_IN)
        ok = np.isfinite(d)
        cols = int(len(np.unique(j[ok][np.abs(a.columns[j[ok], 2:] - o.columns[ok, 2:]).max(1) <= COLUMN_SIZE_IN])))
    length = 0
    for i, ax in enumerate(("x", "y")):
        B, tree = o.samples[ax][::COARSE_STEP], a.line_tree(ax)
        if tree is None or not len(B):
            continue
        q = np.stack([B[:, 0] - t[i], B[:, 1] - t[1 - i]], 1)
        d, _j = tree.query(q * np.array([SAMPLE_IN / LINE_MATCH_IN, 1.0]), p=np.inf, distance_upper_bound=SAMPLE_IN,
                           workers=WORKERS)
        ok = runs(np.isfinite(d), B[:, 2].astype(int), math.ceil(RUN_MIN_IN / SAMPLE_IN / COARSE_STEP))
        length += int(ok.sum())
    return cols, length * SAMPLE_IN * COARSE_STEP, corner_count(a, o, t)[0]


def screened(a: Features, o: Features) -> List[Tuple[np.ndarray, Tuple[int, float, int]]]:
    seen: List[np.ndarray] = []
    for t in candidates(a, o):
        if not any(np.abs(t - s).max() <= 1.0 for s in seen):
            seen.append(t)
    return [(t, screen(a, o, t)) for t in seen]


def match_lines(a: Features, o: Features, t) -> Dict[str, Any]:
    """Per axis: which samples of the other sheet's linework lie on the arch
    sheet's, and, per line with most of itself there, its residual."""
    out: Dict[str, Any] = {}
    for i, ax in enumerate(("x", "y")):
        B, tree = o.samples[ax], a.line_tree(ax)
        empty = {"res": np.zeros(0), "pos": np.zeros(0), "mid": np.zeros(0), "mask": np.zeros(len(B), dtype=bool),
                 "share": 0.0, "length": 0.0, "n": 0}
        out[ax] = empty
        if tree is None or not len(B):
            continue
        q = np.stack([B[:, 0] - t[i], B[:, 1] - t[1 - i]], 1)
        d, j = tree.query(q * np.array([SAMPLE_IN / LINE_MATCH_IN, 1.0]), p=np.inf,
                          distance_upper_bound=SAMPLE_IN, workers=WORKERS)
        ok = np.isfinite(d)
        if not ok.any():
            continue
        A = a.samples[ax]
        line = B[ok, 2].astype(int)
        r = q[ok, 0] - A[j[ok], 0]
        per = np.bincount(line, minlength=len(o.pieces[ax]))
        whole = np.bincount(B[:, 2].astype(int), minlength=len(o.pieces[ax]))
        pick = np.nonzero((per >= whole / 2) & (per * SAMPLE_IN >= RUN_MIN_IN))[0]
        starts = np.concatenate([[0], np.cumsum(per)])
        res, pos, mid = (_medians(v, line, starts[pick], per[pick]) for v in (r, A[j[ok], 0], q[ok, 1]))
        # only an unbroken stretch counts: a crossing or a hatch stroke that happens to lie there does not
        hit = runs(ok, B[:, 2].astype(int), int(RUN_MIN_IN / SAMPLE_IN))
        out[ax] = {"res": res, "pos": pos, "mid": mid, "mask": hit,
                   "share": float(hit.mean()), "length": float(hit.sum() * SAMPLE_IN), "n": len(res)}
    return out


def corner_count(a: Features, o: Features, t) -> Tuple[int, np.ndarray, np.ndarray]:
    if a.tree is None or not len(o.corners):
        return 0, np.zeros((0, 2)), np.zeros(len(o.corners), dtype=bool)
    d, j = a.tree.query(o.corners - t, distance_upper_bound=reg.ANCHOR_MATCH_RADIUS_IN)
    ok = np.isfinite(d)
    return int(ok.sum()), o.corners[ok] - t - a.corners[j[ok]], ok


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
    inner = {ax: L[ax]["mask"] & ~o.edge[ax] & ~sides[ax] for ax in ("x", "y")}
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
        edge = {ax: o.edge[ax] if kind == "outline" else ~o.edge[ax] for ax in ("x", "y")}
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


def enough_kinds(kinds) -> bool:
    """Two kinds of evidence, one of them a floor's own (OWN_KINDS)."""
    return len(set(kinds or ())) >= 2 and bool(OWN_KINDS & set(kinds))


# ── what the matches do not say ────────────────────────────────────────────

def _drawn(f: Features) -> np.ndarray:
    """Every linework sample of a sheet as (x, y)."""
    return np.vstack([f.samples["x"][:, :2], f.samples["y"][:, [1, 0]]])


def _inner_share(p: dict, o: Features) -> float:
    return p["walls"] / max(int((~o.edge["x"]).sum() + (~o.edge["y"]).sum()), 1)


def _beside(a: Features, o: Features, t, reach: float) -> Dict[str, np.ndarray]:
    """Per axis, every two long lines of the two sheets that run beside each other, `reach` apart at most:
    [(how far apart, overlap, where the other's line is, the middle of the overlap)]."""
    out = {}
    for i, ax in enumerate(("x", "y")):
        P, Q = a.pieces[ax], o.pieces[ax]
        P, Q = P[P[:, 2] - P[:, 1] >= DRIFT_LINE_IN], Q[Q[:, 2] - Q[:, 1] >= DRIFT_LINE_IN]
        if not len(P) or not len(Q):
            out[ax] = np.zeros((0, 4))
            continue
        P = P[np.argsort(P[:, 0], kind="stable")]
        q = Q - np.array([t[i], t[1 - i], t[1 - i]])
        lo, hi = np.searchsorted(P[:, 0], q[:, 0] - reach), np.searchsorted(P[:, 0], q[:, 0] + reach)
        n = hi - lo
        j = np.repeat(np.arange(len(q)), n)
        k = np.arange(int(n.sum())) - np.repeat(np.cumsum(n) - n, n) + np.repeat(lo, n)
        top, end = np.minimum(q[j, 2], P[k, 2]), np.maximum(q[j, 1], P[k, 1])
        ok = top - end >= DRIFT_OVERLAP_IN
        j, k = j[ok], k[ok]
        out[ax] = np.stack([q[j, 0] - P[k, 0], (top - end)[ok], q[j, 0], (top + end)[ok] / 2], 1)
    return out


def _meet(d: np.ndarray, w: np.ndarray, reach: float, cell: float = 0.25) -> np.ndarray:
    """The overlap that comes together within an inch, at every shift from -reach to reach."""
    n = int(2 * reach / cell)
    at = ((d + reach) / cell).astype(int)
    ok = (at >= 0) & (at < n)
    return np.convolve(np.bincount(at[ok], weights=w[ok], minlength=n), np.ones(4), "same")


def drift(a: Features, o: Features, t) -> Dict[str, float]:
    """How the other sheet's lines run away from the plan's towards the edges: {"scale", "turn", "gain", "worst_in"}.

    A sheet plotted off scale or askew fits near one place only, and the features that still match say nothing of it.
    So every pair of lines running beside each other is read, matched or not, and the one change of scale and turn
    that brings the most of them together is found; `gain` is how much more meets with it than without, `worst_in`
    how far it puts the farthest drawn point of the other sheet from where this placement has it."""
    none = {"scale": 0.0, "turn": 0.0, "gain": 1.0, "more_in": 0, "worst_in": 0.0}
    near = _beside(a, o, t, DRIFT_REACH_IN)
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

    def read(e, th):
        got, at = 0.0, []
        for i, ax in enumerate(("x", "y")):
            N = near[ax]
            d = N[:, 0] - e * (N[:, 2] - ctr[i]) + (th if i == 0 else -th) * (N[:, 3] - ctr[1 - i])
            c = _meet(d, N[:, 1], DRIFT_REACH_IN)
            # the place was fitted somewhere on the sheet, so its middle is off by no more than the change itself gives
            room = min(DRIFT_REACH_IN - 1.0, abs(e) * half[i] + abs(th) * half[1 - i] + 0.5)
            m, r = len(c) // 2, int(room / 0.25)
            k = m - r + int(c[m - r:m + r + 1].argmax())
            got += float(c[k])
            at.append((k - m) * 0.25)
        return got, at
    here, at = read(0.0, 0.0)
    if here <= 0:
        return none
    best = (here, 0.0, 0.0, at)
    for _ in range(2):
        for e in np.arange(-MAX_DRIFT, MAX_DRIFT + DRIFT_STEP / 2, DRIFT_STEP):
            g, m = read(e, best[2])
            if g > best[0] * 1.0001:
                best = (g, float(e), best[2], m)
        for th in np.arange(-MAX_TURN, MAX_TURN + DRIFT_STEP / 2, DRIFT_STEP):
            g, m = read(best[1], th)
            if g > best[0] * 1.0001:
                best = (g, best[1], float(th), m)
    for e in best[1] + np.arange(-4, 5) * DRIFT_STEP / 5:
        g, m = read(e, best[2])
        if g > best[0] * 1.0001:
            best = (g, float(e), best[2], m)
    g, e, th, m = best
    # the change those lines want exactly: a least-squares fit of the pairs that meet with it, [x shift, y shift, scale, turn]
    rows, want, weight = [], [], []
    for i, ax in enumerate(("x", "y")):
        N = near[ax]
        u, v = N[:, 2] - ctr[i], N[:, 3] - ctr[1 - i]
        left = N[:, 0] - e * u + (th if i == 0 else -th) * v - m[i]
        ok = np.abs(left) <= LINE_MATCH_IN
        axis = np.zeros((int(ok.sum()), 2))
        axis[:, i] = 1.0
        rows.append(np.column_stack([axis, u[ok], (-v if i == 0 else v)[ok]]))
        want.append(N[ok, 0])
        weight.append(np.sqrt(N[ok, 1]))
    M, y, w = np.vstack(rows), np.concatenate(want), np.concatenate(weight)
    if len(y) >= 8:
        (m0, m1, e, th), *_ = np.linalg.lstsq(M * w[:, None], y * w, rcond=None)
        m = (float(m0), float(m1))
    q = P - ctr
    off = np.stack([e * q[:, 0] - th * q[:, 1] + m[0], e * q[:, 1] + th * q[:, 0] + m[1]], 1)
    return {"scale": round(float(e), 5), "turn": round(float(th), 5), "gain": round(g / here, 3), "more_in": round(g - here),
            "worst_in": round(float(np.hypot(off[:, 0], off[:, 1]).max()), 3)}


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
    if abs(skew) <= MAX_SKEW_DEG or _believed(away):
        return away
    P = np.vstack([v for v in (_drawn(o) - t, o.corners - t) if len(v)] or [np.zeros((1, 2))])
    base = np.vstack([v for v in (_drawn(a), a.corners) if len(v)] or [np.zeros((1, 2))])
    P = P[((P >= np.percentile(base, 1, 0)) & (P <= np.percentile(base, 99, 0))).all(1)]
    run = float(np.hypot(*(P - np.median(P, 0)).T).max()) * abs(math.radians(skew)) if len(P) else 0.0
    return {"scale": 0.0, "turn": round(math.radians(skew), 5), "gain": DRIFT_GAIN, "more_in": DRIFT_MORE_IN, "worst_in": round(run, 3)}


def _drift_why(d: Dict[str, float]) -> Optional[str]:
    """Why a sheet that runs away from the plan is refused; None when it does not, or by no more than is allowed."""
    if not _believed(d, DRIFT_REFUSE_GAIN):
        return None
    if abs(d["scale"]) > MAX_SCALE_DEV:
        return (f"the sheet is drawn {d['scale']:+.2%} off the scale it is laid at: its lines run up to {d['worst_in']:.0f}in "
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
    near = _beside(a, o, t, ZONE_REACH_IN)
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
    return (f"both sheets draw columns ({len(a.columns)} and {len(o.columns)} column-sized outlines) and "
            f"{p['columns']} stand on each other at this offset")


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


def repeated_part(a: Features, o_of: Dict[int, Features], best: dict, reads: Sequence[dict], support) -> Optional[str]:
    """The sheet draws one small part of the plan and that part stands in it more than once (two like stairs): the lines
    that fit best say which one only as far as nothing was revised since."""
    if {"columns", "grid"} & set(support or ()):
        return None
    A, O = _drawn(a), _drawn(o_of[best["rotation"]])
    if len(A) < 2 or len(O) < 2:
        return None
    lo, hi = np.percentile(A, 1, 0), np.percentile(A, 99, 0)
    if ((np.percentile(O, 99, 0) - np.percentile(O, 1, 0)) > FRAGMENT_SHARE * (hi - lo)).any():
        return None
    mine = len(best["explained"]["walls"]) + len(best["explained"]["outline"])
    for q in reads:
        if q["rotation"] == best["rotation"] and np.abs(q["t"] - best["t"]).max() < REPEAT_APART_IN:
            continue
        P = _drawn(o_of[q["rotation"]]) - q["t"]
        if ((P >= lo - 12.0) & (P <= hi + 12.0)).all(1).mean() < 0.9:
            continue
        if len(q["explained"]["walls"]) + len(q["explained"]["outline"]) >= REPEAT_SHARE * mine:
            return ("the sheet draws one small part of the plan, and that part fits it in more than one place: "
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


def decide(reads: Sequence[dict], o_of: Dict[int, Features]) -> Dict[str, Any]:
    """The one placement the evidence agrees on, or why none."""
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
        beaten = True
        for q in others:
            mine, theirs = only(k, best, q)
            if theirs > 0:
                ratio = mine / theirs
                least = ratio if least is None else min(least, ratio)
            beaten = beaten and mine >= MIN_ONLY[k] and mine >= MIN_MARGIN * theirs
            # corners and the outline alone are what pick wrong peaks (a corner count, a lot line that
            # happens to fall on a wall): they speak against only for a placement the drawings' structure
            # (grid names, columns, inner walls) also supports
            # - and not at all for one the structure has already decisively answered
            credible = k not in ("corners", "outline") or (not _dominated(q, best) and any(
                _speaks(s, q, o_of[q["rotation"]]) for s in ("grid", "columns", "walls")))
            if (theirs >= MIN_ONLY[k] and theirs >= MIN_MARGIN * mine and _speaks(k, q, o_of[q["rotation"]])
                    and credible and k not in against):
                against.append(k)
        margins[k] = None if least is None else round(float(least), 3)
        if _speaks(k, best, o) and beaten:
            support.append(k)
    why = []
    if best["grid_bad"]:
        why.append(f"{best['grid_bad']} grid line(s) of the same name do not meet")
    if against:
        why.append("the " + " and ".join(against) + " evidence points to another placement")
    if not enough_kinds(support):
        why.append("two kinds of evidence do not agree on one placement (clear: "
                   + (", ".join(support) or "none") + "; margins over the next different placement: "
                   + ", ".join(f"{k} {margins[k]}" for k in KINDS if margins[k] is not None) + ")")
    runner = max(others, key=rank, default=None)
    return {"ok": not why, "why": why, "best": best, "runner": runner, "support": support,
            "margins": margins}


def _widened(max_in: float, away: Dict[str, float]) -> float:
    """The residual with what the lines say: a sheet that runs off the plan is as far off as its worst point (inches)."""
    return away["worst_in"] if _believed(away) and away["worst_in"] > max_in + DRIFT_SAID_IN else max_in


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


def _attempt(arch: dict, other: dict, ppi_a: float, ppi_o: float, ratio_from: str) -> Dict[str, Any]:
    reads, o_of = placements(arch, other, ppi_a, ppi_o)
    d = decide(reads, o_of)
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
    away = drift(a, o, best["t"])
    why += [w for w in (columns_apart(a, o, best), None if why else second_plan(a, o, best),
                        repeated_part(a, o_of, best, reads, d.get("support")), _drift_why(away)) if w]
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
        "drift": away,
        "evidence": {"kinds": d.get("support") or [], "margins": d.get("margins") or {},
                     "columns": best["columns"], "columns_on_sheet": int(len(o.columns)),
                     "wall_lines": int(best["lines"]["x"]["n"] + best["lines"]["y"]["n"]),
                     "wall_in": float(best["lines"]["x"]["length"] + best["lines"]["y"]["length"]),
                     "wall_share": round(float(best["wall_share"]), 3),
                     "outline_in": best["outline"] * SAMPLE_IN, "inner_wall_in": best["walls"] * SAMPLE_IN, "grid_names": max(best["grid"], 0),
                     "corners": best["corners"]},
        "second_peak": None if runner is None else [float(runner["t"][0] * ppi_a), float(runner["t"][1] * ppi_a)],
        "usable": not why, "refused": "; ".join(why) or None})
    return out


def align(arch: dict, other: dict, *, ppi_arch: Optional[float] = None,
          ppi_other: Optional[float] = None) -> Dict[str, Any]:
    """The placement of `other` on `arch` from their evidence. `ppi_*` are the
    sheets' PROVEN pt per real inch, None when not proven."""
    if not arch.get("segs") or not other.get("segs"):
        return {"usable": False, "refused": "a sheet has no linework to take evidence from"}
    if ppi_arch and ppi_other:
        return _attempt(arch, other, ppi_arch, ppi_other, "both sheets' proven scales")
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
        tried.append(_attempt(arch, other, pa, po, "one proven scale and one standard scale tried"))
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
    out["refused"] = "no standard scale lines the sheets up; nearest: " + str(best.get("refused"))
    return out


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
            corner_share: Optional[float] = None) -> Tuple[str, str, Dict[str, float]]:
    """`_confirm`, worked out once for the same two drawings at the same offset."""
    return _VERDICTS.get((_content(arch), _content(other), float(dx), float(dy), float(ppi), corner_share),
                         lambda: _confirm(arch, other, dx, dy, ppi, corner_share))


def _confirm(arch: dict, other: dict, dx: float, dy: float, ppi: float,
             corner_share: Optional[float] = None) -> Tuple[str, str, Dict[str, float]]:
    """(verdict, why, drift) of the evidence on the shift-only census' offset (A display pt), read at its own assumption of one scale.

    CONTRADICTED only on positive evidence: the drawings decide another placement; a different placement beats this one on
    grid names, columns or inner walls and loses on none of them; a shared grid name does not meet here; both sheets
    draw columns and next to none of them stands where the other's does; a part of the sheet is another drawing; the
    sheet draws a part the plan holds twice; or it runs off the plan's scale or turn. CONFIRMED when two kinds of evidence decide this
    placement. Anything else is thin evidence: UNCONFIRMED, and the census' answer stands."""
    a, o0 = _features(arch, ppi, 0), _features(other, ppi, 0)
    t = np.array([dx, dy], dtype=float) / ppi
    here = refine(a, o0, t)
    if np.abs(here - t).max() > DISTINCT_IN:
        here = t
    p0 = read_placement(a, o0, here)
    p0["rotation"] = 0
    p0["explained"] = {k: on_the_sheet(v, 0) for k, v in p0.pop("sets").items()}
    skew = _skew(arch, other, ppi, ppi)
    away = _with_skew(drift(a, o0, here), skew, a, o0, here)

    def said(verdict, why):
        return verdict, why, away
    if p0["grid_bad"]:
        return said(CONTRADICTED, f"{p0['grid_bad']} grid line(s) of the same name do not meet at this offset")
    heard = corner_share is None or corner_share < COLUMNS_UNHEARD_SHARE
    why = (_skew_why(skew) if away["worst_in"] > COLUMN_MATCH_IN and _believed(away) else None) or (
        columns_apart(a, o0, p0) if heard else None) or _drift_why(away)
    if why:
        return said(CONTRADICTED, why)
    reads, o_of = placements(arch, other, ppi, ppi)
    reads = [p0] + [q for q in reads if not (q["rotation"] == 0 and np.abs(q["t"] - here).max() <= 0.5)]
    d = decide(reads, o_of)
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
    if d["ok"]:
        return said(CONFIRMED, "the " + " and ".join(d["support"]) + " evidence agrees")
    return said(UNCONFIRMED, "; ".join(d["why"]))


def _elsewhere(q: dict, p: dict, who: str) -> str:
    if q["rotation"] != p["rotation"]:
        return f"{who} turned {q['rotation']} degrees from this"
    x, y = q["t"] - p["t"]
    return f"{who} {math.hypot(x, y) / 12:.1f} ft from this offset"


#: what a stored row keeps of a placement the evidence decided, so the gates
#: that re-read the row (plan_registration_confidence) can check it again
ROW_KEYS = ("proven_by", "ratio", "ratio_from", "rotation", "skew_deg", "holdout_in", "scale_check",
            "spread", "evidence", "rms_in", "max_in", "drift")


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
    return ppi_of(sheet)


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


def _checked(old: dict, arch: dict, other: dict) -> Optional[dict]:
    """A usable shift-only registration `old`, read against the drawings' evidence; None when the two sheets' proven scales
    differ. The offset itself is never changed."""
    pa, po = _lazy(arch.get("pt_per_in")), _lazy(other.get("pt_per_in"))
    if pa and po and abs(pa / po - 1) > MAX_SCALE_DEV:
        return None
    if old.get("dx") is None:
        return old
    if arch.get("segs") and other.get("segs"):
        ppi = pa or po or DEFAULT_PPI
        verdict, why, away = confirm(arch, other, old["dx"], old["dy"], ppi, old.get("anchor_fraction"))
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


def checked_shift(arch: dict, other: dict, *, census: Callable[..., dict], keep_arch: bool = False, **census_kw) -> Dict[str, Any]:
    """THE DOOR FOR A READER THAT ONLY SHIFTS (a mechanical sheet or a sleeve sheet over its plan, one floor's plan over
    another's): `census`'s answer, and when it is usable the same check register_sheets makes of it. It never places a pair
    the census refused, so the reader needs no ratio and no turn. `independently_confirmed` False means the position rests
    on the shift-only rule alone: the reader says so (not_proven) and lets no number stand on it. `keep_arch`: more sheets are
    laid on this same plan, so what was read from it is kept."""
    old = dict(census(arch, other, **census_kw))
    if not old.get("usable"):
        return old
    got = _checked(old, arch, other)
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


def not_proven(registration: Optional[dict]) -> Optional[str]:
    """Why a usable registration's position is not proven, in words for the result that rests on it; None when a second,
    independent proof stands behind it: the drawings' evidence, or the structure standing in the architect's walls. A row
    that records neither was stored before the proof was asked for: nothing says it is proven."""
    rg = registration or {}
    if rg.get("independently_confirmed") is True or rg.get("wall_check") is True or rg.get("proven_by") == "evidence":
        return None
    if rg.get("wall_share_best") is not None and rg.get("wall_check") is not False:
        return None                                 # a stored structure row: its wall check is judged from its own numbers
    if "independently_confirmed" not in rg:
        return PROOF_NOT_RECORDED
    return NOT_PROVEN + (f" ({rg['confirmation']})" if rg.get("confirmation") else "")


#: the proof a structural sheet borrows from the floor next to it (plan_structural.neighbour_position)
NEIGHBOUR = "neighbouring floor"
NOT_PROVEN = "the position of this sheet over the plan is not proven by a second, independent reading"
PROOF_NOT_RECORDED = ("this row was stored before the position of a sheet was proven by a second reading: run the pass again")

#: what the titles decide and no drawing does, for every pair
FLOOR_BASIS = ("the floor is the one both printed titles name, in the series of the sheet numbers; no drawing check tells one "
               "floor from another like it")


def position_basis(registration: Optional[dict]) -> str:
    """What proves this pair, in words for a result that rests on it: the floor by the titles, the position by the reading
    that really stands behind this row."""
    rg = registration or {}
    kind = str(rg.get("wall_check_kind") or "wall bodies").replace(" bodies", "s")
    if rg.get("witness") == NEIGHBOUR:
        how = f"proven through the next floor: {rg.get('witness_text') or 'its walls stand in the plan and the two sheets agree'}"
    elif rg.get("wall_share_best") is not None and rg.get("wall_check") is not False:
        how = f"proven by the structure's {kind} standing in the architect's here and at no other place as well"
    elif rg.get("proven_by") == "evidence":
        how = "proven by the drawings: the " + " and ".join((rg.get("evidence") or {}).get("kinds") or ["linework"]) + " agree on it"
    elif rg.get("independently_confirmed") is True:
        how = "proven by a second reading of both drawings, apart from the corners it was found by"
    else:
        how = not_proven(rg) or "not proven"
    return f"{FLOOR_BASIS}; the position is {how}" + (f" ({rg['lined_up']})" if rg.get("lined_up") else "")


def register_sheets(arch: dict, other: dict, *, census: Callable[..., dict],
                    census_arch: Optional[dict] = None, census_other: Optional[dict] = None,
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
    reads when they differ (an underlay)."""
    old = dict(census(census_arch or arch, census_other or other, **census_kw))
    if old.get("usable"):
        got = _checked(old, arch, other)
        if got is not None and got.get("usable"):
            return got
        if got is None:
            old.update(usable=False, refused=DIFFERENT_SCALES)
        else:                           # contradicted: the drawings are asked where they put the sheet, by the same rules
            old = got
    if not arch.get("segs") or not other.get("segs"):
        return old                      # no linework to take evidence from: the census' refusal stands
    pa, po = _lazy(arch.get("pt_per_in")), _lazy(other.get("pt_per_in"))
    new = align(arch, other, ppi_arch=pa, ppi_other=po)
    if new.get("usable"):
        out = {k: v for k, v in old.items() if k not in ("independently_confirmed", "confirmation", "drift")}   # said of the census' offset
        # the census' own numbers describe a translation that is not this placement
        out.update({k: None for k in ("best_peak_anchors", "second_peak_anchors", "margin", "anchor_fraction",
                                      "best_peak", "offset_from_best_pt", "sweep")})
        out.update(new)
        out["anchors"] = new["evidence"]["columns"] + new["evidence"]["wall_lines"]
        out["census_refused"] = old.get("refused")
        return out
    why = f"{_names(arch, other)}: {new.get('refused')}"
    old.update(usable=False, ratio=new.get("ratio", 1.0), evidence=new.get("evidence"))
    old["refused"] = why if not old.get("refused") else f"{old['refused']}; and by the drawings' evidence, {why}"
    return old


__all__ = ["align", "register_sheets", "checked_shift", "proven_shift", "describe", "not_proven", "position_basis", "ppi_of", "to_arch_point", "quarter", "plan_ppi", "Features", "placements",
           "decide", "holdout", "fitted_scale", "MAX_SCALE_DEV", "MAX_HOLDOUT_IN", "DISTINCT_IN", "STANDARD_PPI"]
