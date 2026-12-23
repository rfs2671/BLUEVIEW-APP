"""PIPES WHERE PEOPLE WALK, AND CONCRETE THAT NARROWS A PASSAGE.

    pipes_in_open_floor   an upright pipe drawn on a plumbing plan that is in no wall, chase or shaft of the plan under it
    exit_width            a structural column or wall that stands further into a corridor than the plan draws, and the
                          clear width it leaves

THE PLAN USED IS THE ONE THE PLUMBING SHEET ITSELF DRAWS UNDER ITS PIPES. The plumbing engineer traces the architect's walls,
doors and fixtures in a pen of their own and draws the pipes over them, so pipe and wall are on ONE sheet: no line-up between
two sheets stands between them, and none of the architect's dimension strings, tags and tile lines are in the way. Which pen that is
is found out, not assumed (background):
    lined up with the architect's plan   the pens whose lines lie on the architect's own lines
    not lined up                         the one lighter pen that draws the walls (pairs of parallel lines a wall apart)
A sheet with no such pen is not checked, and is named.

WHERE A PIPE STANDS (place_of_pipe). From the pipe's centre the plan is looked at all the way round:
    the narrowest gap between two lines through the pipe is a wall thickness   -> in a wall
    it stands in a closed space smaller than a small closet                    -> in a chase or shaft
    a body fits through the narrowest gap                                      -> in the open
    anything between                                                           -> not decided, and counted
A line too many (furniture, a note) can only move a pipe from "open" to "not decided". It never invents an open pipe.

WHAT IS SAID. That the pipe is DRAWN in the open: never that it will block the floor. Most such pipes turn at the ceiling, and the
sheet often says so ("CW UP"): then the item says that too and asks to check it on site. A pipe the sheet runs down through the
floor in a corridor, a doorway or a fixture goes to the engineer. Pipes in other open rooms are one line per floor. A pipe against
a wall can be boxed in and is only counted.

Limits are inches on the building. Pure of the database; nothing here writes."""
from __future__ import annotations

import logging
import math
import re
from collections import defaultdict
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np

from lib import plan_clash_more as M

log = logging.getLogger(__name__)

KIND_PIPES = "pipes_in_open_floor"
KIND_WIDTH = "exit_width"

#: the narrowest gap through a pipe that is still a wall (a 12 in concrete wall with finishes on both faces)
WALL_GAP_IN = 18.0
#: a person's body passes a gap this wide: from here on the pipe stands in the open
OPEN_GAP_IN = 30.0
#: a pipe centre this close to a line is ON the line (its own radius): not decided
ON_LINE_IN = 2.0
#: a closed space smaller than this (square feet) is a chase or a shaft
CHASE_SF = 16.0
#: a pipe whose centre is this close to a wall face can be boxed in against the wall
AGAINST_WALL_IN = 12.0
#: a passage: walls on both sides, no wider than this and at least this long
PASSAGE_MIN_IN, PASSAGE_MAX_IN, PASSAGE_LONG_IN = 24.0, 96.0, 120.0
#: a room is only called a corridor or lobby by its printed name; a passage by its shape
EXIT_NAME = re.compile(r"\b(CORRIDOR|HALL|HALLWAY|LOBBY|VESTIBULE|PASSAGE|PASSAGEWAY|FOYER|EGRESS)\b")
#: names printed within this of a point, or twice as far as the nearest, may all be the name of where it is
NAMES_NEAR_IN = 144.0
#: a door leaf, and how near its opening a pipe is "at the door"
DOOR_IN = (22.0, 50.0)
AT_DOOR_DEEP_IN, AT_DOOR_SIDE_IN = 18.0, 6.0
#: a bathtub's outline
TUB_SHORT_IN, TUB_LONG_IN = (26.0, 38.0), (52.0, 74.0)
#: the flat rim between a tub's outline and its basin is no wider than this
TUB_DECK_IN = 9.0
#: circles this close stand together and are one place
TOGETHER_IN = 24.0
#: concrete that takes less than this from a passage is not listed
WIDTH_MIN_IN = 4.0
#: lettering and dashes: a connected scrap of line no larger than this
SCRAP_IN = 14.0
#: how far round a pipe its surroundings are read
REACH_IN = 480.0
#: a pen is the plan's when this share of its lines lies on the architect's lines
SAME_LINES, LINE_TOL_IN = 0.6, 2.0
#: a pen that draws a plan has at least this many feet of wall (parallel pairs a wall apart)
WALL_FEET = 60.0

NO_PEN = "the sheet's walls could not be told from its pipes"
NO_SCALE = "the scale of the sheet could not be read"


# ══════════════════════════════════════════════════════════════════════════
# lines
# ══════════════════════════════════════════════════════════════════════════

def segments(drawings: Iterable[dict]) -> np.ndarray:
    """Every straight piece of the drawings' outlines, curves cut into eight: (n, 4)."""
    out: List[tuple] = []
    ts = np.linspace(0.0, 1.0, 9)
    for d in drawings:
        for it in d["items"]:
            if it[0] == "l":
                out.append((it[1][0], it[1][1], it[2][0], it[2][1]))
            elif it[0] == "c":
                p = np.array(it[1:5], dtype=float)
                q = ((1 - ts) ** 3)[:, None] * p[0] + (3 * (1 - ts) ** 2 * ts)[:, None] * p[1] \
                    + (3 * (1 - ts) * ts ** 2)[:, None] * p[2] + (ts ** 3)[:, None] * p[3]
                out += [(*a, *b) for a, b in zip(q[:-1], q[1:])]
    S = np.array(out, dtype=float).reshape(-1, 4)
    return S[np.isfinite(S).all(1)] if len(S) else S


def _lengths(S: np.ndarray) -> np.ndarray:
    return np.hypot(S[:, 2] - S[:, 0], S[:, 3] - S[:, 1])


def _angles(S: np.ndarray) -> np.ndarray:
    return np.degrees(np.arctan2(S[:, 3] - S[:, 1], S[:, 2] - S[:, 0])) % 180.0


def _along(S: np.ndarray, step: float) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Points every `step` along the segments: (x, y, index of the segment)."""
    if not len(S):
        return np.zeros(0), np.zeros(0), np.zeros(0, dtype=int)
    n = np.maximum(1, np.ceil(_lengths(S) / step).astype(int)) + 1
    idx = np.repeat(np.arange(len(S)), n)
    t = (np.arange(len(idx)) - (np.cumsum(n) - n)[idx]) / (n[idx] - 1)
    return S[idx, 0] + t * (S[idx, 2] - S[idx, 0]), S[idx, 1] + t * (S[idx, 3] - S[idx, 1]), idx


def without_scraps(S: np.ndarray, ppi: float) -> np.ndarray:
    """The lines without lettering, dashes and the line drawn under a printed name: connected scraps no larger than SCRAP_IN,
    and a lone straight line with at least two such scraps standing on it."""
    from scipy import ndimage
    if not len(S):
        return S
    cell = ppi / 2.0
    lo = S.reshape(-1, 2).min(0) - 2 * cell
    x, y, _i = _along(S, cell * 0.7)
    gx, gy = ((x - lo[0]) / cell).astype(int), ((y - lo[1]) / cell).astype(int)
    m = np.zeros((gy.max() + 2, gx.max() + 2), dtype=bool)
    m[gy, gx] = True
    lab, _n = ndimage.label(m, np.ones((3, 3)))
    boxes = ndimage.find_objects(lab)
    ext = np.array([(o[1].start, o[0].start, o[1].stop, o[0].stop) for o in boxes], dtype=float) / 2.0      # inches from lo
    w, h = ext[:, 2] - ext[:, 0], ext[:, 3] - ext[:, 1]
    small = np.maximum(w, h) <= SCRAP_IN
    drop = small.copy()
    cx, cy = (ext[:, 0] + ext[:, 2]) / 2, (ext[:, 1] + ext[:, 3]) / 2
    for k in np.flatnonzero(~small & (h <= 2.0) & (w <= 160.0)):
        on = small & (cx > ext[k, 0] - 2) & (cx < ext[k, 2] + 2) & (cy < ext[k, 1]) & (cy > ext[k, 1] - SCRAP_IN)
        drop[k] = int(on.sum()) >= 2
    mine = lab[((S[:, 1] - lo[1]) / cell).astype(int), ((S[:, 0] - lo[0]) / cell).astype(int)]
    return S[~drop[np.maximum(mine, 1) - 1]]


def _pen(d: dict) -> Tuple[str, Any]:
    return str(d.get("layer") or ""), tuple(d["colour"]) if d.get("colour") else None


def _light(c) -> float:
    return sum(c[:3]) / 3.0 if c else 0.0


def on_lines(P: np.ndarray, A: np.ndarray, tol: float) -> float:
    """The share of P's length that lies on A's lines, running the same way (within `tol` points)."""
    if not len(P) or not len(A):
        return 0.0
    bins = 6
    ax, ay, ai = _along(A, tol)
    px, py, pi = _along(P, tol * 2)
    aa, pa = _angles(A)[ai], _angles(P)[pi]
    hit = np.zeros(len(px), dtype=bool)
    for b in range(bins):
        c = 180.0 * b / bins
        near = lambda v, half: np.abs((v - c + 90.0) % 180.0 - 90.0) <= half
        m, q = near(aa, 15.0 + 8.0), near(pa, 15.0)
        if not m.any() or not q.any():
            continue
        have = np.unique((np.floor(ax[m] / tol).astype(np.int64) << 24) + np.floor(ay[m] / tol).astype(np.int64) + (1 << 22))
        ok = np.zeros(int(q.sum()), dtype=bool)
        qx, qy = np.floor(px[q] / tol).astype(np.int64), np.floor(py[q] / tol).astype(np.int64)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                key = ((qx + dx) << 24) + qy + dy + (1 << 22)
                j = np.minimum(np.searchsorted(have, key), len(have) - 1)
                ok |= have[j] == key
        hit[q] |= ok
    return float(hit.mean())


def wall_feet(S: np.ndarray, ppi: float) -> float:
    """Feet of line with a parallel partner a wall thickness away (3 to 14 in), measured at up to 3,000 points."""
    if not len(S):
        return 0.0
    L = _lengths(S)
    keep = S[L >= 12.0 * ppi]
    if len(keep) < 4:
        return 0.0
    x, y, i = _along(keep, 6.0 * ppi)
    ang = _angles(keep)
    step = max(1, len(x) // 1500)
    n = 0
    tested = range(0, len(x), step)
    for k in tested:
        a = math.radians(ang[i[k]])
        nx, ny = -math.sin(a), math.cos(a)
        par = np.abs((ang - ang[i[k]] + 90.0) % 180.0 - 90.0) <= 2.0
        q = keep[par]
        off = np.abs((q[:, 0] - x[k]) * nx + (q[:, 1] - y[k]) * ny) / ppi
        s0 = (q[:, 0] - x[k]) * -ny * -1 + (q[:, 1] - y[k]) * nx * -1
        s1 = (q[:, 2] - x[k]) * -ny * -1 + (q[:, 3] - y[k]) * nx * -1
        n += bool(((off >= 3.0) & (off <= 14.0) & (np.minimum(s0, s1) <= 0) & (np.maximum(s0, s1) >= 0)).any())
    return n * step * 6.0 / 12.0


def scale_from_doors(drawings: Iterable[dict]) -> Optional[float]:
    """Points per real inch of a sheet that prints no scale, from its door swings (an arc with the door's leaf drawn from its centre to
    one of its ends): the ONE usual drawing scale at which they are of a door's size (at least 8, four in five between 22 and 38 in, the middle one 29 to 37 in). Usual scales are a third apart or more, so
    the middle door fits one of them at most. None: no scale, or two."""
    rad: List[float] = []
    arcs: List[Tuple[float, float, float, float, float]] = []
    drawings = list(drawings)
    for d in drawings:
        for it in d["items"]:
            if it[0] != "c":
                continue
            (x0, y0), (x1, y1), (x2, y2), (x3, y3) = it[1:5]
            turn = abs((math.atan2(y3 - y2, x3 - x2) - math.atan2(y1 - y0, x1 - x0) + math.pi) % (2 * math.pi) - math.pi)
            if math.radians(20.0) <= turn <= math.radians(95.0):
                R = math.hypot(x3 - x0, y3 - y0) / (2.0 * math.sin(turn / 2.0))
                n = math.hypot(x1 - x0, y1 - y0) or 1.0
                for sg in (1.0, -1.0):                             # the centre is square to the arc's start, on the side of its end
                    cx, cy = x0 - sg * (y1 - y0) / n * R, y0 + sg * (x1 - x0) / n * R
                    if abs(math.hypot(x3 - cx, y3 - cy) - R) <= 0.03 * R:
                        arcs += [(cx, cy, x0, y0, R), (cx, cy, x3, y3, R)]
    L = segments({"items": [it for it in d["items"] if it[0] == "l"]} for d in drawings)
    L = L[_lengths(L) >= 8.0]
    for k in range(0, len(arcs), 2):
        for cx, cy, tx, ty, R in arcs[k:k + 2]:
            tol = 0.06 * R
            a = (np.hypot(L[:, 0] - cx, L[:, 1] - cy) <= tol) & (np.hypot(L[:, 2] - tx, L[:, 3] - ty) <= tol)
            b = (np.hypot(L[:, 2] - cx, L[:, 3] - cy) <= tol) & (np.hypot(L[:, 0] - tx, L[:, 1] - ty) <= tol)
            if (a | b).any():
                rad.append(R)
                break
    fits = []
    for eighths in (0.75, 1.0, 1.5, 2.0, 3.0, 4.0):                # 3/32, 1/8, 3/16, 1/4, 3/8, 1/2 in to the foot
        ppi = 72.0 * eighths / 8.0 / 12.0
        door = sorted(v / ppi for v in rad if 20.0 <= v / ppi <= 72.0)
        if len(door) >= 8 and 29.0 <= door[len(door) // 2] <= 37.0 and sum(22.0 <= v <= 38.0 for v in door) >= 0.8 * len(door):
            fits.append(ppi)
    return fits[0] if len(fits) == 1 else None


def background(p_page, pipe_pens: Sequence[Tuple[str, Any]] = (), arch_page=None, offset: Optional[Tuple[float, float]] = None,
               ppi: float = 1.0) -> Dict[str, Any]:
    """The lines of the plan the plumbing sheet draws under its pipes: {"lines": (n, 4) in the plumbing sheet's points without
    lettering, "why": None, "basis"} or {"lines": None, "why"}. `offset` is (dx, dy) with architect = plumbing - offset."""
    by: Dict[Tuple[str, Any], List[dict]] = defaultdict(list)
    for d in p_page.drawings:
        if not d.get("filled") and d.get("colour"):
            by[_pen(d)].append(d)
    if not by:
        return {"lines": None, "why": NO_PEN}
    pipe_col = [c for _l, c in pipe_pens if c is not None] or [(0, 0, 0)]
    dark = min(_light(c) for c in pipe_col)
    colours: Dict[Any, List[tuple]] = defaultdict(list)
    for pen in by:
        colours[pen[1]].append(pen)
    note = re.compile(r"TEXT|DIM|NOTE|SYMB|HATCH|ANNO|IDEN|PROP|ADJ|CENTER", re.I)
    own = lambda pen: bool(note.search(pen[0].split("|")[-1]))
    S = None
    if arch_page is not None and offset is not None:
        A = segments(d for d in arch_page.drawings if d.get("colour") != (255, 255, 255)) + np.array([*offset, *offset], dtype=float)
        keep: List[dict] = []
        for col, pens in colours.items():
            if col in pipe_col and all(not p[0] for p in pens):
                continue                                                    # the pipes' own pen on a sheet without layers
            for grp in ([pens] if col not in pipe_col else [[p] for p in pens]):
                ds = [d for p in grp for d in by[p] if not own(p)]
                T = segments(ds)
                if len(T) and on_lines(T[::max(1, len(T) // 6000)], A, LINE_TOL_IN * ppi) >= SAME_LINES:
                    keep += ds
        if keep:
            S = segments(keep)
            basis = "the pen whose lines lie on the architect's lines"
    if S is None:
        best = None
        share = lambda T: wall_feet(T, ppi)
        for col, pens in colours.items():
            if _light(col) < dark + 60.0 or _light(col) > 245.0:
                continue
            T = segments(d for p in pens if not own(p) for d in by[p])
            total = share(T)
            if best is None or total > best[0]:
                best = (total, T)
        if best is not None:
            S, basis = best[1], "the lighter pen under the pipes"
    if S is None or not len(S):
        return {"lines": None, "why": NO_PEN}
    S = without_scraps(S, ppi)
    if wall_feet(S, ppi) < WALL_FEET:
        return {"lines": None, "why": NO_PEN}
    return {"lines": S, "why": None, "basis": basis}


# ══════════════════════════════════════════════════════════════════════════
# round a point
# ══════════════════════════════════════════════════════════════════════════

RAYS = 180


def _near(S: np.ndarray, x: float, y: float, reach: float) -> np.ndarray:
    return S[(np.minimum(S[:, 0], S[:, 2]) <= x + reach) & (np.maximum(S[:, 0], S[:, 2]) >= x - reach)
             & (np.minimum(S[:, 1], S[:, 3]) <= y + reach) & (np.maximum(S[:, 1], S[:, 3]) >= y - reach)]


def cast(S: np.ndarray, x: float, y: float, degs: np.ndarray, *, all_hits: bool = False):
    """The distance from (x, y) to the first line in each direction (inf: none), and which line it is (-1)."""
    a = np.radians(np.asarray(degs, dtype=float))
    ux, uy = np.cos(a)[:, None], np.sin(a)[:, None]
    if not len(S):
        return np.full(len(a), np.inf), np.full(len(a), -1)
    x1, y1 = S[:, 0] - x, S[:, 1] - y
    dx, dy = S[:, 2] - S[:, 0], S[:, 3] - S[:, 1]
    den = ux * dy - uy * dx
    with np.errstate(divide="ignore", invalid="ignore"):
        t = (x1 * dy - y1 * dx) / den
        s = (x1 * uy - y1 * ux) / den
    t = np.where((np.abs(den) > 1e-9) & (s >= -1e-6) & (s <= 1 + 1e-6) & (t > 1e-9), t, np.inf)
    if all_hits:
        return t
    j = t.argmin(1)
    d = t[np.arange(len(a)), j]
    return d, np.where(np.isfinite(d), j, -1)


def nearest(S: np.ndarray, x: float, y: float) -> Tuple[float, int]:
    """The distance to the nearest line, and which line."""
    if not len(S):
        return math.inf, -1
    dx, dy = S[:, 2] - S[:, 0], S[:, 3] - S[:, 1]
    L2 = np.maximum(dx * dx + dy * dy, 1e-12)
    t = np.clip(((x - S[:, 0]) * dx + (y - S[:, 1]) * dy) / L2, 0.0, 1.0)
    d = np.hypot(S[:, 0] + t * dx - x, S[:, 1] + t * dy - y)
    j = int(d.argmin())
    return float(d[j]), j


def closed_space_sf(S: np.ndarray, x: float, y: float, ppi: float, limit_sf: float = CHASE_SF) -> Optional[float]:
    """The square feet of the closed space round the point, or None when it is larger than `limit_sf` (or not closed). An opening
    narrower than 8 in is a gap in the drawing, not a way out."""
    from scipy import ndimage
    half = math.sqrt(limit_sf) * 12.0 * 2.0                       # a chase up to four times as long as it is wide
    c = 1.0                                                        # inch per cell
    n = int(half / c) * 2 + 1
    near = _near(S, x, y, half * ppi * 1.05)
    m = np.zeros((n, n), dtype=bool)
    px, py, _i = _along(near, 0.6 * c * ppi)
    gx, gy = np.round((px - x) / ppi / c).astype(int) + n // 2, np.round((py - y) / ppi / c).astype(int) + n // 2
    ok = (gx >= 0) & (gy >= 0) & (gx < n) & (gy < n)
    m[gy[ok], gx[ok]] = True
    walls = ndimage.binary_closing(np.pad(m, 8), structure=np.ones((3, 3)), iterations=4)[8:-8, 8:-8] | m
    free = ~walls
    mid = (n // 2, n // 2)
    if not free[mid]:
        free = ~m
        if not free[mid]:
            return None
    lab, _k = ndimage.label(free)
    r = lab == lab[mid]
    if r[0].any() or r[-1].any() or r[:, 0].any() or r[:, -1].any():
        return None
    sf = float(r.sum()) * c * c / 144.0
    return sf if sf <= limit_sf else None


def passage_at(S: np.ndarray, x: float, y: float, ppi: float) -> Optional[Dict[str, float]]:
    """The passage the point stands in: lines on both sides running the same way, PASSAGE_MIN_IN to PASSAGE_MAX_IN apart, for at
    least PASSAGE_LONG_IN. {"width_in", "deg" (its direction), "long_in"} or None."""
    degs = np.arange(RAYS) * (360.0 / RAYS)
    d, j = cast(S, x, y, degs)
    h = RAYS // 2
    gap = (d[:h] + d[h:]) / ppi
    k = int(np.argmin(gap))
    if not (PASSAGE_MIN_IN <= gap[k] <= PASSAGE_MAX_IN) or j[k] < 0 or j[k + h] < 0:
        return None
    ang = _angles(S)
    # square to the nearer of the two sides that is a long line
    for side in sorted((k, k + h), key=lambda i: d[i]):
        along = float(ang[j[side]])
        if _lengths(S[j[side]][None])[0] / ppi >= 24.0:
            break
    across = along + 90.0
    ux, uy = math.cos(math.radians(along)), math.sin(math.radians(along))

    def width(px, py):
        a, b = cast(S, px, py, np.array([across, across + 180.0]))
        if b[0] < 0 or b[1] < 0:
            return None
        if any(abs((ang[q] - along + 90.0) % 180.0 - 90.0) > 6.0 for q in b):
            return None
        return float(a.sum()) / ppi, float(a[0] - a[1]) / 2.0
    w0 = width(x, y)
    if w0 is None or not PASSAGE_MIN_IN <= w0[0] <= PASSAGE_MAX_IN:
        return None
    # walk its middle both ways while the sides keep their distance; a doorway or a recess may break it once in a while
    nx, ny = math.cos(math.radians(across)), math.sin(math.radians(across))
    mx, my = x + nx * w0[1], y + ny * w0[1]
    run = [0.0, 0.0]
    widths = [w0[0]]
    for s, sg in enumerate((1.0, -1.0)):
        miss = 0
        for step in range(1, 81):
            t = step * 6.0
            qx, qy = mx + sg * ux * t * ppi, my + sg * uy * t * ppi
            blocked, _q = cast(S, qx - sg * ux * 6.0 * ppi, qy - sg * uy * 6.0 * ppi, np.array([along if sg > 0 else along + 180.0]))
            if blocked[0] < 6.0 * ppi:
                break
            w = width(qx, qy)
            if w is None or abs(w[0] - w0[0]) > 0.25 * w0[0]:
                miss += 1
                if miss > 8:                                       # four feet without two sides: it is no passage any more
                    break
                continue
            miss = 0
            run[s] = t
            widths.append(w[0])
    if sum(run) < max(PASSAGE_LONG_IN, 1.5 * w0[0]):
        return None
    return {"width_in": w0[0], "deg": along, "long_in": sum(run)}


def place_of_pipe(S: np.ndarray, x: float, y: float, ppi: float) -> Dict[str, Any]:
    """{"where": "wall" | "chase" | "open" | "unknown", "gap_in", "clear_in" (to the nearest line)}."""
    for reach in (WALL_GAP_IN * 1.5, REACH_IN):                    # most pipes stand in a wall, and need no more than the lines beside them
        near = _near(S, x, y, reach * ppi)
        d, _j = cast(near, x, y, np.arange(RAYS) * (360.0 / RAYS))
        gap = float((d[:RAYS // 2] + d[RAYS // 2:]).min()) / ppi
        if gap <= WALL_GAP_IN:
            break
    clear = nearest(near, x, y)[0] / ppi
    out = {"gap_in": gap, "clear_in": clear, "where": "unknown"}
    if not math.isfinite(gap):
        out["where"] = "unknown"                                   # nothing drawn round it: not on the plan
    elif gap <= WALL_GAP_IN:
        out["where"] = "wall"
    elif clear < ON_LINE_IN:
        out["where"] = "unknown"
    elif closed_space_sf(near, x, y, ppi) is not None:
        out["where"] = "chase"
    elif gap >= OPEN_GAP_IN:
        out["where"] = "open"
    return out


def against_wall(S: np.ndarray, x: float, y: float, ppi: float) -> Optional[float]:
    """The distance (in) to a WALL the pipe can be boxed in against: a line within AGAINST_WALL_IN with another line running the same way
    3 to 14 in behind it. None: no wall that near."""
    near = _near(S, x, y, 40.0 * ppi)
    if not len(near):
        return None
    degs = np.arange(RAYS) * (360.0 / RAYS)
    t = cast(near, x, y, degs, all_hits=True) / ppi
    ang = _angles(near)
    best = None
    for k in np.flatnonzero(t.min(1) <= AGAINST_WALL_IN):
        j = int(t[k].argmin())
        if abs((degs[k] - ang[j]) % 180.0 - 90.0) > 6.0:
            continue
        behind = t[k] - t[k, j]
        par = np.abs((ang - ang[j] + 90.0) % 180.0 - 90.0) <= 4.0
        if (par & (behind >= 3.0) & (behind <= 14.0)).any() and (best is None or t[k, j] < best):
            best = float(t[k, j])
    return best


# ══════════════════════════════════════════════════════════════════════════
# doors and bathtubs, from the same lines
# ══════════════════════════════════════════════════════════════════════════

def door_swings(plan: np.ndarray, ink: np.ndarray, x: float, y: float, ppi: float) -> List[Dict[str, Any]]:
    """The doors drawn within reach of the point: a swing (pieces of one circle, a door leaf in radius, over 25 to 110 degrees) with the
    leaf standing at one end of it. {"hinge", "leaf_in", "open", "shut" (the leaf's free end, open and shut), "opening": rectangle ends}.
    The leaf is one of the plan's lines; its swing may be dashed and in any pen, so it is looked for in all the sheet's `ink`."""
    reach = (DOOR_IN[1] + 30.0) * ppi
    near, dots = _near(plan, x, y, reach), _near(ink, x, y, reach)
    if not len(near) or not len(dots):
        return []
    L, Lb = _lengths(near) / ppi, _lengths(dots) / ppi
    leaf = near[(L >= DOOR_IN[0] * 0.8) & (L <= DOOR_IN[1])]
    bits = dots[(Lb >= 0.4) & (Lb <= 14.0)]
    if not len(leaf) or len(bits) < 3:
        return []
    mid = (bits[:, :2] + bits[:, 2:]) / 2
    ba = _angles(bits)
    blen = _lengths(bits)
    out: List[Dict[str, Any]] = []
    for ln in leaf:
        for hx, hy, tx, ty in ((ln[0], ln[1], ln[2], ln[3]), (ln[2], ln[3], ln[0], ln[1])):
            R = math.hypot(tx - hx, ty - hy)
            r = np.hypot(mid[:, 0] - hx, mid[:, 1] - hy)
            th = np.degrees(np.arctan2(mid[:, 1] - hy, mid[:, 0] - hx))
            tangent = np.abs((ba - th) % 180.0 - 90.0) <= 8.0
            on = tangent & (np.abs(r - R) <= max(1.6, 2.5 * ppi))
            if on.sum() < 3:
                continue
            t0 = math.degrees(math.atan2(ty - hy, tx - hx))
            rel = (th[on] - t0 + 180.0) % 360.0 - 180.0
            for sg in (1.0, -1.0):
                a = np.sort(rel[(rel * sg) > -4.0] * sg)
                a = a[a <= 112.0]
                if len(a) < 3 or a[0] > 14.0:
                    continue
                # the swing runs on from the leaf without a hole wider than a dash
                stop = a[0]
                for v in a[1:]:
                    if v - stop > 14.0:
                        break
                    stop = v
                part = (rel * sg >= -4.0) & (rel * sg <= stop + 0.1)
                drawn = float(np.degrees(blen[on][part].sum() / R))
                if stop < 25.0 or drawn < 0.35 * stop:
                    continue
                if stop > 100.0:                                   # runs on past a door's quarter turn: a turning circle
                    continue
                s = math.radians(t0 + sg * (stop + 2.0))
                shut = (hx + R * math.cos(s), hy + R * math.sin(s))
                out.append({"hinge": (float(hx), float(hy)), "leaf_in": R / ppi, "open": (float(tx), float(ty)), "shut": shut, "turn": stop, "n": int(on.sum())})
    out.sort(key=lambda q: -q["n"])
    keep: List[Dict[str, Any]] = []
    for q in out:
        if all(math.dist(q["hinge"], k["hinge"]) > 8.0 * ppi for k in keep):
            keep.append(q)
    return keep


def without_doors(S: np.ndarray, doors: Sequence[dict], ppi: float) -> np.ndarray:
    """The lines without the door leaves and the swings: a door stands there only now and then, and its swing is floor."""
    keep = np.ones(len(S), dtype=bool)
    for d in doors:
        hx, hy = d["hinge"]
        R = d["leaf_in"] * ppi
        a0 = math.atan2(d["open"][1] - hy, d["open"][0] - hx)
        side = 1.0 if math.sin(math.atan2(d["shut"][1] - hy, d["shut"][0] - hx) - a0) >= 0 else -1.0
        ok = np.ones(len(S), dtype=bool)
        far = np.zeros(len(S))
        for i in (0, 2):
            x, y = S[:, i] - hx, S[:, i + 1] - hy
            r = np.hypot(x, y)
            th = np.degrees((np.arctan2(y, x) - a0) * side)
            th = (th + 180.0) % 360.0 - 180.0
            ok &= (r <= 1.06 * R) & ((r <= 0.12 * R) | ((th >= -8.0) & (th <= d["turn"] + 1.0)))
            far = np.maximum(far, r)
        keep &= ~(ok & (far > 0.12 * R))
    return S[keep]


def at_door(doors: Sequence[dict], x: float, y: float, ppi: float) -> Optional[Dict[str, Any]]:
    """The door the point is at: inside its swing, or in front of its opening on either side (AT_DOOR_DEEP_IN deep, AT_DOOR_SIDE_IN past
    the jambs). {"door", "how": "swing" | "opening" | "beside", "beside_in"}."""
    best = None
    for d in doors:
        hx, hy = d["hinge"]
        R = d["leaf_in"] * ppi
        ux, uy = (d["shut"][0] - hx) / R, (d["shut"][1] - hy) / R
        a, b = (x - hx) * ux + (y - hy) * uy, -(x - hx) * uy + (y - hy) * ux
        ox, oy = (d["open"][0] - hx) / R, (d["open"][1] - hy) / R
        side = 1.0 if (-ox * uy + oy * ux) >= 0 else -1.0
        r = math.hypot(x - hx, y - hy)
        th = math.degrees(math.atan2(b * side, a))
        if r <= R and 0.0 <= th <= 90.0:
            cand = (0, {"door": d, "how": "swing", "beside_in": 0.0})
        elif abs(b) <= AT_DOOR_DEEP_IN * ppi and 0.0 <= a <= R:
            cand = (1, {"door": d, "how": "opening", "beside_in": 0.0})
        elif abs(b) <= AT_DOOR_DEEP_IN * ppi and -AT_DOOR_SIDE_IN * ppi <= a <= R + AT_DOOR_SIDE_IN * ppi:
            cand = (2, {"door": d, "how": "beside", "beside_in": max(-a, a - R) / ppi})
        else:
            continue
        if best is None or cand[0] < best[0]:
            best = cand
    return best[1] if best else None


def tub_at(S: np.ndarray, x: float, y: float, ppi: float) -> Optional[Dict[str, Any]]:
    """The bathtub the point is in: an outline of a tub's size with one rounded basin and no line right across drawn inside it. {"outline", "size_in"} or None. A
    shaft of that size has straight lines or a cross in it, never a basin."""
    near = _near(S, x, y, 80.0 * ppi)
    if not len(near):
        return None
    L = _lengths(near) / ppi
    ang = _angles(near)
    long_ = near[L >= 20.0]
    if len(near) - len(long_) < 8:
        return None
    seen: List[float] = []
    for a in _angles(long_):
        a = float(a) % 90.0
        if all(min(abs(a - s), 90.0 - abs(a - s)) > 2.0 for s in seen):
            seen.append(a)
    for base in seen[:6]:
        c, s = math.cos(math.radians(base)), math.sin(math.radians(base))
        rot = lambda q: np.stack([(q[:, 0] - x) * c + (q[:, 1] - y) * s, -(q[:, 0] - x) * s + (q[:, 1] - y) * c], 1) / ppi
        p, q = rot(near[:, :2]), rot(near[:, 2:])
        flat = np.abs((ang - base + 45.0) % 180.0 - 45.0) <= 2.0
        up = np.abs((ang - base - 45.0) % 180.0 - 45.0) <= 2.0
        # sides as lines: position -> spans
        def sides(mask, at, run):
            rows: Dict[float, List[Tuple[float, float]]] = {}
            for v, lo, hi in sorted(zip(((p[mask][:, at] + q[mask][:, at]) / 2).tolist(), np.minimum(p[mask][:, run], q[mask][:, run]).tolist(),
                                        np.maximum(p[mask][:, run], q[mask][:, run]).tolist())):
                k = next((r for r in rows if abs(r - v) <= 0.8), None)
                rows.setdefault(v if k is None else k, []).append((lo, hi))
            return {v: sp for v, sp in rows.items() if sum(b - a for a, b in sp) >= 0.7 * TUB_SHORT_IN[0]}
        hs, vs = sides(flat, 1, 0), sides(up, 0, 1)

        def cover(spans, a, b):
            if sum(v - u for u, v in spans) < 0.6 * (b - a):
                return 0.0
            tot, cur = 0.0, a
            for lo, hi in sorted(spans):
                lo, hi = max(lo, cur), min(hi, b)
                if hi > lo:
                    tot += hi - lo
                    cur = hi
            return tot / (b - a)
        ok = lambda v, r: r[0] <= v <= r[1]
        cands = []
        for x0 in (v for v in vs if -75.0 <= v <= 1.0):
            for x1 in (v for v in vs if -1.0 <= v <= 75.0 and v > x0):
                w = x1 - x0
                if not (ok(w, TUB_SHORT_IN) or ok(w, TUB_LONG_IN)):
                    continue
                for y0 in (v for v in hs if -75.0 <= v <= 1.0):
                    for y1 in (v for v in hs if -1.0 <= v <= 75.0 and v > y0):
                        h = y1 - y0
                        if not ((ok(w, TUB_SHORT_IN) and ok(h, TUB_LONG_IN)) or (ok(h, TUB_SHORT_IN) and ok(w, TUB_LONG_IN))):
                            continue
                        if min(cover(vs[x0], y0, y1), cover(vs[x1], y0, y1), cover(hs[y0], x0, x1), cover(hs[y1], x0, x1)) >= 0.7:
                            cands.append((w * h, x0, y0, x1, y1))
        curved = None
        for _a, x0, y0, x1, y1 in sorted(cands):
            # a line right across it parts the tub from a wall or a counter from a stove: the point is then not simply in a tub
            whole = lambda rows, a, b, lo, hi: any(lo + 1.5 < v < hi - 1.5 and min(t[0] for t in sp) <= a + 1.2 and max(t[1] for t in sp) >= b - 1.2
                                                   and cover(sp, a, b) >= 0.9 for v, sp in rows.items())
            if whole(vs, y0, y1, x0, x1) or whole(hs, x0, x1, y0, y1):
                continue
            m = (p + q) / 2
            inside = (m[:, 0] > x0 + 0.5) & (m[:, 0] < x1 - 0.5) & (m[:, 1] > y0 + 0.5) & (m[:, 1] < y1 - 0.5)
            if curved is None:                                     # pieces of a curve: joined to another piece that turns a little (hatching is not)
                curved = np.zeros(len(near), dtype=bool)
                w = np.flatnonzero(~flat & ~up & (L <= 14.0))
                if len(w) <= 6000 and len(w):
                    from scipy.spatial import cKDTree
                    E2, own = np.vstack([p[w], q[w]]), np.concatenate([w, w])
                    pairs = cKDTree(E2).query_pairs(0.3, output_type="ndarray")
                    if len(pairs):
                        u, v = own[pairs[:, 0]], own[pairs[:, 1]]
                        turn = np.abs((ang[u] - ang[v] + 90.0) % 180.0 - 90.0)
                        good = (u != v) & (turn >= 1.0) & (turn <= 50.0)
                        curved[u[good]] = curved[v[good]] = True
            bend = inside & curved
            if bend.sum() < 8 or len({int(v // 22.5) for v in ang[bend]}) < 4:
                continue
            ext = m[bend].max(0) - m[bend].min(0)
            if max(ext) < 0.55 * max(x1 - x0, y1 - y0) or min(ext) < 0.5 * min(x1 - x0, y1 - y0):
                continue
            if (m[bend].min(0) - (x0, y0)).max() > TUB_DECK_IN or ((x1, y1) - m[bend].max(0)).max() > TUB_DECK_IN:
                continue
            # the point (0, 0) is in the basin, or on the rim with no wall or tub side between it and the basin
            lo_, hi_ = m[bend].min(0), m[bend].max(0)
            split = lambda rows, a, b, e0, e1: any((e1 < v < 0.0 or 0.0 < v < e0) and cover(sp, a, b) >= 0.6 for v, sp in rows.items())
            if split(vs, y0, y1, lo_[0], hi_[0]) or split(hs, x0, x1, lo_[1], hi_[1]):
                continue
            back = lambda u, v: [float(x + (u * c - v * s) * ppi), float(y + (u * s + v * c) * ppi)]
            return {"outline": [back(x0, y0), back(x1, y0), back(x1, y1), back(x0, y1)],
                    "size_in": [min(x1 - x0, y1 - y0), max(x1 - x0, y1 - y0)]}
    return None


# ══════════════════════════════════════════════════════════════════════════
# rooms
# ══════════════════════════════════════════════════════════════════════════

#: what a printed room name may be made of: anything else on the line makes it a note
_NAME_WORDS = {"MAIN", "ROOM", "RM", "AREA", "SPACE", "INDOOR", "OUTDOOR", "PRIVATE", "PUBLIC", "COMMON", "BIKE", "BICYCLE", "PACKAGE", "PARKING",
               "GARAGE", "REFUSE", "RECYCLING", "METER", "SERVICE", "ELEVATOR", "EXIT", "ENTRY", "ENTRANCE", "TENANT", "HALLWAY", "PASSAGE",
               "PASSAGEWAY", "EGRESS", "COMPACTOR", "TRASH", "DWELLING", "OPEN", "BOILER", "PUMP", "WATER", "GAS", "ROOF", "TERRACE", "&", "/"}


def is_room_name(name: str) -> bool:
    from lib.plan_sleeves import ROOM_WORDS
    words = [w for w in re.split(r"[\s/&]+", name.upper().strip(" .,:-")) if w]
    known = {str(w).upper() for w in ROOM_WORDS}
    return bool(words) and all(w in known or w in _NAME_WORDS for w in words) and any(w in known or EXIT_NAME.search(w) or w in ("GARAGE", "PARKING") for w in words) \
        and words[0] not in ("APT", "UNIT")


def names_seen(S: np.ndarray, x: float, y: float, labels: Sequence[dict], ppi: float) -> List[str]:
    """The printed room names with nothing drawn between them and the point, the nearest first. Never an apartment letter. A small room's name is
    often printed outside its door, and a note may use a room's word: so where several different names are seen near one another, none of
    them is taken to be the room (room_of)."""
    got: List[Tuple[float, str]] = []
    for l in labels:
        name = re.sub(r"\s+\d+\s?SF$", "", str(l.get("text") or "").upper()).strip()
        if not is_room_name(name):
            continue
        d = math.hypot(l["x"] - x, l["y"] - y)
        if d > REACH_IN * ppi or d < 1e-6:
            continue
        t, _j = cast(_near(S, x, y, d + ppi), x, y, np.array([math.degrees(math.atan2(l["y"] - y, l["x"] - x))]))
        if t[0] >= d - 1.0 * ppi:
            got.append((d, name))
    got.sort()
    if not got:
        return []
    reach = max(NAMES_NEAR_IN * ppi, 2.0 * got[0][0])
    return list(dict.fromkeys(n for d, n in got if d <= reach))


def room_of(S: np.ndarray, x: float, y: float, labels: Sequence[dict], ppi: float) -> Optional[str]:
    """The room the point is in: the one printed name seen from it, or None when several different ones are seen."""
    n = names_seen(S, x, y, labels, ppi)
    return n[0] if len(n) == 1 else None


def _words(names: Sequence[str]) -> str:
    q = [f'"{n.lower()}"' for n in names[:2]]
    return f"near the word{'s' if len(q) > 1 or ' ' in (names or [''])[0] else ''} {' and '.join(q)} on the plan" if q else ""


# ══════════════════════════════════════════════════════════════════════════
# pipes
# ══════════════════════════════════════════════════════════════════════════

_UP = re.compile(r"\b(UP|RISE|RISER|RISES)\b")
_DOWN = re.compile(r"\b(DN|DOWN|DROP|DROPS)\b")


def way(rows: Sequence[dict]) -> str:
    """"up": every note of these pipes says they go up from this floor, none that they go down; "down": some go down through it;
    "" when the sheet's notes were not read."""
    text = " | ".join(str(t).upper() for r in rows for t in (r.get("note_lines") or []))
    if _DOWN.search(text):
        return "down"
    return "up" if _UP.search(text) else ""


def together(rows: Sequence[dict], ppi: float) -> List[List[dict]]:
    """The pipes as places: circles standing within TOGETHER_IN of one another."""
    left, out = list(rows), []
    while left:
        grp, todo = [], [left.pop(0)]
        while todo:
            r = todo.pop()
            grp.append(r)
            near = [q for q in left if math.dist(q["_xy"], r["_xy"]) <= TOGETHER_IN * ppi]
            for q in near:
                left.remove(q)
            todo += near
        out.append(grp)
    return out


def _one_per_foot(pts: Sequence[Tuple[float, float]], ppi: float) -> List[Tuple[float, float]]:
    out: List[Tuple[float, float]] = []
    for p in pts:
        if all(math.dist(p, q) > 12.0 * ppi for q in out):
            out.append(p)
    return out


def read_group(S: np.ndarray, ink: np.ndarray, rows: Sequence[dict], labels: Sequence[dict], ppi: float) -> Dict[str, Any]:
    """Where one group of pipes stands. {"where": "in" | "open" | "unknown", "kind": "door" | "tub" | "corridor" | "passage" | "wall" (against
    one) | "room", ...}."""
    from lib.plan_clash import point_in_poly
    whole = S
    doors = door_swings(S, ink, *rows[0]["_xy"], ppi)
    S = without_doors(S, doors, ppi) if doors else S
    pl = [(r, place_of_pipe(S, *r["_xy"], ppi)) for r in rows]
    pts = [r["_xy"] for r in rows]
    tub = next((t for t in (tub_at(whole, *p, ppi) for p in _one_per_foot(pts, ppi)) if t), None)
    in_tub = [r for r in rows if tub and point_in_poly(r["_xy"], [tuple(q) for q in tub["outline"]])]
    c = (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))
    out: Dict[str, Any] = {"rows": list(rows), "centre": c, "way": way(rows), "places": [p for _r, p in pl]}
    if 2 * len(in_tub) >= len(rows):
        out.update(where="open", kind="tub", open_rows=in_tub, outline=tub["outline"])
        out["names"] = names_seen(S, *c, labels, ppi)
        return out
    opened = [r for r, p in pl if p["where"] == "open"]
    if not opened:
        out["where"] = "in" if all(p["where"] in ("wall", "chase") for _r, p in pl) else "unknown"
        return out
    if 2 * len(opened) < len(rows):
        out["where"] = "unknown"
        return out
    out.update(where="open", open_rows=opened)
    clear = {id(r): p["clear_in"] for r, p in pl}
    mid = sorted(opened, key=lambda r: math.dist(r["_xy"], c))[0]
    out["clear_in"] = min(clear[id(r)] for r in opened)
    # a name is not read through an open doorway: every door near the pipe is shut first
    shut = np.vstack([S] + [np.array([[*d["hinge"], *d["shut"]]]) for d in doors])
    hits = [(r, at_door(doors, *r["_xy"], ppi)) for r in opened]
    hits = [(r, h) for r, h in hits if h]
    order = {"swing": 0, "opening": 1, "beside": 2}
    out["names"] = names_seen(shut, *mid["_xy"], labels, ppi)
    if len(out["names"]) == 1 and EXIT_NAME.search(out["names"][0]):
        out["room"] = out["names"][0]
    if hits:
        r, h = min(hits, key=lambda q: (order[q[1]["how"]], q[1]["beside_in"]))
        out.update(kind="door", door=h, door_rows=[q for q, _h in hits])
        return out
    psg = passage_at(S, *mid["_xy"], ppi)
    if psg:
        out["passage"] = psg
    if out.get("room"):
        out["kind"] = "corridor"
    elif psg and psg["width_in"] <= 72.0:
        out["kind"] = "passage"
    else:
        w = [against_wall(S, *r["_xy"], ppi) for r in opened]
        out["kind"] = "wall" if all(v is not None for v in w) else "room"
    return out


def _ft(v: float) -> str:
    n = int(round(v))
    f, i = divmod(n, 12)
    return f"{i} in" if not f else f"{f} ft {i} in" if i else f"{f} ft"


def _n(n: int, one: str = "pipe") -> str:
    return f"{n} {one}" if n == 1 else f"{n} {one}s"


def _tags(rows: Sequence[dict]) -> str:
    return ", ".join(dict.fromkeys(str(r["tag_id"]) for r in rows if r.get("tag_id")))


def _way_words(w: str, n: int) -> str:
    it, they = ("It", "it") if n == 1 else ("They", "they")
    if w == "up":
        return (f"The note says {they} go{'es' if n == 1 else ''} up from here, so {they} may turn at the ceiling. "
                "Check on site that nothing stands in the way.")
    if w == "down":
        return f"The note says {they} go{'es' if n == 1 else ''} down through this floor. Ask the engineer and the architect where the wall round {'it' if n == 1 else 'them'} is."
    return f"Whether {they} turn{'s' if n == 1 else ''} at the ceiling could not be read from the sheet. Check on site."


def pipe_item(g: Dict[str, Any], page: dict, track: Any, floors: Sequence[str], ppi: float) -> dict:
    """One place of the list, for a group in a doorway, a corridor, a passage or a bathtub."""
    rows = g["open_rows"]
    n, tags = len(rows), _tags(g["rows"])
    sheet = page.get("sheet_number") or page.get("sheet_title") or "the plumbing plan"
    room = g["room"].lower() if g.get("room") else None
    by = _words(g.get("names") or [])
    by = ", " + by if by else ""
    word = _n(n)
    detail: List[Tuple[str, str]] = []
    hits: List[Any] = []
    exit_ = bool(room) or any(re.search(EXIT_NAME.pattern + r"|\bSTAIRS?\b", v) for v in g.get("names") or [])
    rank = M.EXIT if exit_ else M.FIXTURE                          # a door or passage inside an apartment comes after the way out
    if g["kind"] == "door":
        h = g["door"]
        d = h["door"]
        near = len(g["door_rows"])
        where = {"swing": "in the swing of a door", "opening": "in a door opening", "beside": "right beside a door opening"}[h["how"]]
        title = f"{word} drawn {where}"
        place = f"In the {room}, at a door" if room else "At a door" + by
        if h["how"] == "beside":
            detail.append(("From the door opening", f"about {max(1, round(h['beside_in']))} in"))
        if near < n:
            detail.append(("At the door", _n(near)))
        detail.append(("Door drawn", f"about {round(d['leaf_in'])} in wide"))
        hits = [[d["hinge"], d["open"], d["shut"]]]
    elif g["kind"] == "tub":
        title, place, rank = f"{word} drawn in a bathtub", "In a bathtub" + by, M.FIXTURE
        hits = [g["outline"]]
    elif g["kind"] == "corridor":
        title, place = f"{word} drawn in the open in the {room}", f"In the {room}"
    else:
        title, place = f"{word} drawn in a passage {_ft(g['passage']['width_in'])} wide", "In a passage" + by
    if g.get("passage"):
        detail.append(("Passage width", _ft(g["passage"]["width_in"])))
    if g["kind"] != "tub":
        detail.append(("Nearest line of the plan", f"{round(g['clear_in'])} in from the middle of the nearest pipe"))
    detail.append(("What the pipe note says", " / ".join(dict.fromkeys(str(t) for r in g["rows"] for t in (r.get("note_lines") or []))) or "not read"))
    if not tags:
        detail.append(("Pipe tag", "could not be read"))
    spot = "inside the outline of a bathtub, in no wall" if g["kind"] == "tub" else "on the open floor, in no wall or shaft"
    story = [f"{M._no(sheet)} draws {'this pipe' if n == 1 else 'these pipes'}{' (' + tags + ')' if tags else ''} {spot}.",
             _way_words(g["way"], n)]
    return M.item(kind=KIND_PIPES, key=(page.get("page_id"), round(g["centre"][0] / 12), round(g["centre"][1] / 12)), track=track, floors=floors,
                  sheets=[sheet], tag=tags or None, title=title, place=place, story=story,
                  status=M.FLAG if g["way"] == "down" else M.SITE, rank=rank,
                  crop=M.picture(page["page_id"], sheet, *g["centre"], marks=[[*r["_xy"], max(6.0, 1.6 * float(r.get("stack_radius_pt") or 3.0))] for r in rows], hits=hits),
                  detail=detail)


def rooms_item(gs: Sequence[Dict[str, Any]], page: dict, track: Any, floors: Sequence[str], ppi: float) -> dict:
    """The pipes in other open rooms of one sheet: one line, every place named in the details, one picture round them all."""
    sheet = page.get("sheet_number") or page.get("sheet_title") or "the plumbing plan"
    n = sum(len(g["open_rows"]) for g in gs)
    xs = [r["_xy"][0] for g in gs for r in g["open_rows"]]
    ys = [r["_xy"][1] for g in gs for r in g["open_rows"]]
    half = (max(190.0, (max(xs) - min(xs)) / 2 + 60.0), max(140.0, (max(ys) - min(ys)) / 2 + 60.0))
    detail = []
    for i, g in enumerate(gs, 1):
        t = _tags(g["rows"])
        w = {"up": "note: goes up", "down": "note: goes down", "": "no direction read"}[g["way"]]
        detail.append((f"Place {i}", ", ".join(q for q in (t or "tag not read", _n(len(g["open_rows"])), _words((g.get("names") or [])[:1]), w) if q)))
    up = all(g["way"] == "up" for g in gs)
    down = any(g["way"] == "down" for g in gs)
    title = f"{_n(n)} drawn in open rooms, in {_n(len(gs), 'place')}"
    place = "In open rooms, away from the walls"
    second = ("The notes say they go up from here, so they may turn at the ceiling. Check on site." if up else
              "Some go down through this floor. Check on site where they will be boxed in." if down else
              "Whether they turn at the ceiling could not be read from the sheet. Check on site.")
    return M.item(kind=KIND_PIPES, key=(page.get("page_id"), "rooms"), track=track, floors=floors, sheets=[sheet], title=title, place=place,
                  story=[f"{M._no(sheet)} draws these pipes on the open floor, in no wall or shaft.", second], status=M.SITE, rank=M.OTHER,
                  crop=M.picture(page["page_id"], sheet, (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, half=half,
                                 marks=[[*r["_xy"], 7.0] for g in gs for r in g["open_rows"]]),
                  detail=detail)


# ══════════════════════════════════════════════════════════════════════════
# concrete in a passage
# ══════════════════════════════════════════════════════════════════════════

def narrowing(S: np.ndarray, poly: Sequence[Sequence[float]], ppi: float) -> Optional[Dict[str, Any]]:
    """What a structural outline takes from the passage in front of it. Straight out from each face, every 3 in: the first line of the plan
    outside is the far side of the passage, the first line met going back in is the face the plan draws. {"drawn_in" (the passage as
    the plan draws it), "left_in", "takes_in", "from", "to" (the ends of the clear width left), "deg"} of the narrowest place, or None."""
    P = np.array(poly, dtype=float)
    if len(P) < 3:
        return None
    lo, hi = P.min(0), P.max(0)
    near = _near(S, *((lo + hi) / 2), float((hi - lo).max()) / 2 + (PASSAGE_MAX_IN + 240.0) * ppi)
    if not len(near):
        return None
    E = np.hstack([P, np.roll(P, -1, axis=0)])
    x0, y0 = E[:, 0], E[:, 1]
    turn = 1.0 if float((x0 * E[:, 3] - E[:, 2] * y0).sum()) > 0 else -1.0
    found: List[Dict[str, Any]] = []
    for e in E:
        n = math.hypot(e[2] - e[0], e[3] - e[1])
        if n < 4.0 * ppi:
            continue
        ux, uy = (e[2] - e[0]) / n, (e[3] - e[1]) / n
        nx, ny = uy * turn, -ux * turn                            # out of the concrete
        out = math.degrees(math.atan2(ny, nx))
        # the lines in the frame of this face: along it, and out from it
        a, b = (near[:, 0] - e[0]) * ux + (near[:, 1] - e[1]) * uy, (near[:, 2] - e[0]) * ux + (near[:, 3] - e[1]) * uy
        on = (np.minimum(a, b) <= n) & (np.maximum(a, b) >= 0.0) & (np.abs(b - a) > 1e-9)
        a, b = a[on], b[on]
        va, vb = (near[on, 0] - e[0]) * nx + (near[on, 1] - e[1]) * ny, (near[on, 2] - e[0]) * nx + (near[on, 3] - e[1]) * ny
        if not len(a):
            continue
        level = np.abs(vb - va) <= math.tan(math.radians(8.0)) * np.abs(b - a)
        k = max(3, int(n / ppi / 3.0))
        q = ((np.arange(k) + 0.5) / k * n)[:, None]
        t = (q - a) / (b - a)
        v = np.where((t >= 0.0) & (t <= 1.0), va + t * (vb - va), np.nan)
        fwd, back = np.where(v > 0.0, v, np.inf), np.where(v <= 0.0, -v, np.inf)
        jf, jb = fwd.argmin(1), back.argmin(1)
        hits = []
        for z in range(k):
            left, takes = float(fwd[z, jf[z]]) / ppi, float(back[z, jb[z]]) / ppi
            if not (math.isfinite(left) and math.isfinite(takes)) or takes < WIDTH_MIN_IN or not PASSAGE_MIN_IN <= left + takes <= PASSAGE_MAX_IN:
                continue
            if not (level[jf[z]] and level[jb[z]]):
                continue
            px, py = float(e[0] + ux * q[z, 0]), float(e[1] + uy * q[z, 0])
            depth = float(cast(E, px + nx * -0.05, py + ny * -0.05, np.array([out + 180.0]))[0][0])
            if takes * ppi > depth + 1.0 * ppi:                    # the plan draws no face of it here
                continue
            hits.append((left, takes, px, py))
        if len(hits) < 2:
            continue
        left, takes, px, py = min(hits)
        same = [h for h in hits if abs(h[0] - left) <= 1.0 and abs(h[1] - takes) <= 1.0]
        if len(same) < 2:
            continue
        m = (left - takes) / 2.0 * ppi                            # the middle of the passage as the plan draws it
        psg = passage_at(near, px + nx * m, py + ny * m, ppi)
        if psg is None or abs((psg["deg"] - out) % 180.0 - 90.0) > 8.0 or abs(psg["width_in"] - left - takes) > 2.0:
            continue
        found.append({"drawn_in": left + takes, "left_in": left, "takes_in": takes, "from": (px, py), "to": (px + nx * left * ppi, py + ny * left * ppi),
                      "mid": (px + nx * m, py + ny * m), "deg": psg["deg"], "long_in": psg["long_in"]})
    return min(found, key=lambda q: q["left_in"]) if found else None


def width_item(f: Dict[str, Any], page: dict, track: Any, floors: Sequence[str], status: str, err_in: float, proven: bool = True) -> dict:
    sheet = page.get("sheet_number") or page.get("sheet_title") or "the plan"
    ref = f["row"].get("s_sheet") or {}
    s_no = ref.get("sheet_number")
    what = "column" if "col" in str(f["row"].get("element") or "") else "wall"
    room = f["room"].lower()
    story = [f"The structural plan draws this {what} {_ft(f['takes_in'])} further into the {room} than the architect does: about {_ft(f['left_in'])} is left of {_ft(f['drawn_in'])}.",
             ("Ask the architect and the engineer whether this width is enough before pouring." if status == M.FLAG else
              f"The two sheets can be off by about {round(err_in)} in where they are laid over each other. Check on site." if proven else
              "Nothing second proves how the sheets of this floor lie over each other. Check on site.")]
    tag = f["row"].get("tag")
    return M.item(kind=KIND_WIDTH, key=(page.get("page_id"), round(f["at"][0] / 12), round(f["at"][1] / 12)), track=track, floors=floors, sheets=[s_no, f.get("arch_sheet")],
                  title=f"A {what} narrows the {room} to about {_ft(f['left_in'])}", place=f"In the {room}", story=story, status=status, rank=M.EXIT,
                  crop=M.picture(page["page_id"], sheet, *f["at"], member=f["poly"], runs=[[f["from"], f["to"]]]),
                  detail=[("Width the architect draws", "about " + _ft(f["drawn_in"])), ("Width left", "about " + _ft(f["left_in"])),
                          (f"Structural {what}", str(tag) if tag else "no mark read"), ("The sheets can be off by", f"about {round(err_in)} in")])


# ══════════════════════════════════════════════════════════════════════════
# the check
# ══════════════════════════════════════════════════════════════════════════

class _Open:
    """A page already open, handed to a reader that closes what it opens."""

    def __init__(self, page):
        self._p = page

    def __getattr__(self, k):
        return getattr(self._p, k)

    def close(self):
        pass


def _err_in(reg: Optional[dict], ppi: float) -> float:
    """The worst the two sheets are off, in real inches (the registration counts in 1/8 in = 1 ft inches)."""
    from lib.plan_structure_vs_arch import REG_PT_PER_IN
    if not reg:
        return math.inf
    v = reg.get("max_in")
    v = float(v) if v is not None else 2.0 * float(reg["rms_in"]) if reg.get("rms_in") is not None else math.inf
    return v * REG_PT_PER_IN / ppi


def read_sheet(page_row: dict, rows: Sequence[dict], ctx: "M.Ctx") -> Dict[str, Any]:
    """One plumbing sheet: {"why": None or the reason it was not read, "lines", "ppi", "offset", "groups", "arch"}."""
    from lib import plan_structural_concrete as SC
    from lib import plan_sleeves as SL
    pages = {str(p.get("page_id")): p for p in ctx.pages}
    arch_id = next((str(r["arch_page_id"]) for r in rows if r.get("arch_page_id") and r.get("at_arch")), None)
    reg = next((r.get("registration") for r in rows if r.get("at_arch") and r.get("registration")), None)
    offset = (float(reg["dx"]), float(reg["dy"])) if arch_id and reg and reg.get("usable") else None
    out: Dict[str, Any] = {"why": None, "page": page_row, "arch": arch_id if offset else None, "offset": offset, "reg": reg, "groups": [], "lines": None}
    pg = ctx.open_page(page_row)
    try:
        ppi = SC.sheet_pt_per_in(pg) or (ctx.scales.get(arch_id) if offset else None)
        if not ppi and len(SC.printed_scales(pg)) == 0:
            ppi = scale_from_doors(pg.drawings)
            out["scale_from"] = "doors"
        if not ppi:
            return {**out, "why": NO_SCALE}
        out["ppi"] = ppi = float(ppi)
        layers = {str(l) for r in rows for l in (r.get("pipe_layers") or [])}
        pens = {_pen(d) for d in pg.drawings if d.get("colour") and str(d.get("layer") or "") in layers} or [("", (0, 0, 0))]
        bg = background(pg, sorted(pens, key=str), ppi=ppi)
        if bg["why"] and offset and arch_id in pages:
            ar = ctx.open_page(pages[arch_id])
            try:
                bg = background(pg, sorted(pens, key=str), ar, offset, ppi)
            finally:
                ar.close()
        if bg["why"]:
            return {**out, "why": bg["why"]}
        S = out["lines"] = bg["lines"]
        labels = list(SL.sheet_labels([("", [page_row])], lambda _p: _Open(pg), [page_row["page_id"]]).get(str(page_row["page_id"])) or [])
        if offset:
            labels += [dict(l, x=l["x"] + offset[0], y=l["y"] + offset[1]) for l in ((ctx.facts or {}).get("labels") or {}).get(arch_id) or []]
        out["labels"] = labels
        ink = segments(pg.drawings)
        concrete = []
        if offset:
            concrete = [np.array(m["polygon_a"], dtype=float) + np.array(offset) for m in (ctx.gated or {}).get("structure") or []
                        if m.get("polygon_a") and str((m.get("a_sheet") or {}).get("page_id")) == arch_id]
        todo = [dict(r, _xy=(float(r["stack_at"][0]), float(r["stack_at"][1]))) for r in rows]
        if concrete:                                               # a pipe in the engineer's concrete is not on the open floor
            from lib.plan_clash import point_in_poly
            todo = [r for r in todo if not any(point_in_poly(r["_xy"], [tuple(q) for q in c]) for c in concrete)]
        out["groups"] = [read_group(S, ink, g, labels, ppi) for g in together(todo, ppi)]
    finally:
        pg.close()
    return out


def _over_floors(found: List[Dict[str, Any]], near_in: float) -> List[List[Dict[str, Any]]]:
    """The same place on several sheets: what stands at one spot of the building ("spot", in the architect's points) and is the same kind."""
    out: List[List[Dict[str, Any]]] = []
    for f in found:
        for g in out:
            h = g[0]
            if f["spot"] and h["spot"] and f["same"] == h["same"] and f["sheet"] is not h["sheet"] and math.dist(f["spot"], h["spot"]) <= near_in * f["ppi"]:
                g.append(f)
                break
        else:
            out.append([f])
    return out


def _sheet_no(p: dict) -> str:
    return M._no(p.get("sheet_number") or p.get("sheet_title") or "a plumbing plan")


def _names(ps: Sequence[str]) -> str:
    ps = list(dict.fromkeys(ps))
    return ps[0] if len(ps) == 1 else ", ".join(ps[:-1]) + " and " + ps[-1]


def check(ctx: "M.Ctx") -> Dict[str, List[dict]]:
    """Both kinds, for every track: {"items", "lines"} for plan_clash_more."""
    from lib import plan_clash_concrete as X
    items: List[dict] = []
    lines: List[dict] = []
    pages = {str(p.get("page_id")): p for p in ctx.pages}
    by_track: Dict[Any, Dict[str, List[dict]]] = defaultdict(lambda: defaultdict(list))
    for r in ctx.plumbing:
        if r.get("record_type", "stack") == "stack" and r.get("status") == "located" and r.get("stack_at") and str(r.get("plumbing_page_id")) in pages \
                and r.get("level") != "BELOW_SLAB":
            by_track[r.get("track")][str(r["plumbing_page_id"])].append(r)
    tracks = list(dict.fromkeys([r.get("track") for r in ctx.plumbing] + [r.get("track") for r in ctx.structure] + [t for t, _p in ctx.by_track or ()]))
    tracks = [t for t in tracks if t is not None] or tracks[:1]    # a summary row carries no track of its own
    what = "Pipes standing on the open floor, in corridors and in doorways"
    for track in tracks:
        sheets = by_track.get(track) or {}
        if not sheets:
            lines.append(M.not_compared(KIND_PIPES, track=track, what=what, why="no upright pipe could be placed on the plumbing plans"))
        elif ctx.open_page is None:
            lines.append(M.not_compared(KIND_PIPES, track=track, what=what, why="the drawings could not be opened"))
            sheets = {}
        read, bad, roof = [], defaultdict(list), False
        for pid, rows in sheets.items():
            if X.floors_of(pages[pid].get("sheet_title")) == ["roof"]:      # a pipe through the roof stands in the open on purpose
                roof = True
                continue
            try:
                got = read_sheet(pages[pid], rows, ctx)
            except Exception as e:
                log.exception("open floor: %s failed: %r", pid, e)
                got = {"why": "the sheet could not be read", "page": pages[pid]}
            if got["why"]:
                bad[got["why"]].append(got["page"])
            else:
                got["floors"] = X.floors_of(got["page"].get("sheet_title"))
                read.append(got)
        for why, ps in bad.items():
            lines.append(M.not_compared(KIND_PIPES, track=track, what="Pipes in open rooms on " + _names([_sheet_no(p) for p in ps]), why=why,
                                        page_id=ps[0].get("page_id"), sheet=ps[0].get("sheet_number")))
        found, against, unsure = [], 0, defaultdict(int)
        for sh in read:
            rooms = []
            for g in sh["groups"]:
                if g["where"] == "unknown":
                    unsure[_sheet_no(sh["page"])] += len(g["rows"])
                elif g["where"] != "open":
                    continue
                elif g["kind"] == "wall":
                    against += len(g["open_rows"])
                elif g["kind"] == "room":
                    rooms.append(g)
                else:
                    c = g["centre"]
                    found.append({"g": g, "sheet": sh, "ppi": sh["ppi"], "same": (g["kind"], g["way"], len(g["open_rows"])),
                                  "spot": (c[0] - sh["offset"][0], c[1] - sh["offset"][1]) if sh["offset"] else None})
            if rooms:
                items.append(rooms_item(rooms, sh["page"], track, sh["floors"], sh["ppi"]))
        for grp in _over_floors(found, TOGETHER_IN):
            f = grp[0]
            floors = list(dict.fromkeys(fl for q in grp for fl in q["sheet"]["floors"]))
            items.append(pipe_item(f["g"], f["sheet"]["page"], track, floors, f["ppi"]))
        if unsure:
            n = sum(unsure.values())
            lines.append(M.not_compared(KIND_PIPES, track=track, what=f"{_n(n)} on {_names(list(unsure))}",
                                        why=f"it could not be told whether {'it stands' if n == 1 else 'they stand'} in a wall or on the open floor"))
        if read:
            t = f"every pipe placed on {_names([_sheet_no(q['page']) for q in read])}, against the walls, doors and rooms drawn under it"
            if against:
                t += f" ({_n(against)} close beside a wall {'is' if against == 1 else 'are'} not listed)"
            if roof:
                t += "; pipes through the roof stand in the open on purpose and are not listed"
            lines.append(M.compared(KIND_PIPES, track=track, text=t, page_ids=[q["page"]["page_id"] for q in read]))
        got = check_width(ctx, track, read)
        items += got["items"]
        lines += got["lines"]
    return {"items": items, "lines": lines}


def check_width(ctx: "M.Ctx", track: Any, read: Sequence[Dict[str, Any]]) -> Dict[str, List[dict]]:
    """The structural columns and walls in the passages of the floors whose plumbing sheet lines up with the architect's plan."""
    from lib import plan_clash_concrete as X
    items: List[dict] = []
    lines: List[dict] = []
    members = [m for m in (ctx.gated or {}).get("structure") or [] if m.get("track") == track and m.get("polygon_a")
               and re.search(r"col|wall|pier", str(m.get("element") or ""))]
    want = "Clear width of corridors beside columns and concrete walls"
    if not members:
        return {"items": [], "lines": [M.not_compared(KIND_WIDTH, track=track, what=want, why="no structural plan is lined up with the architect's plan")]}
    by_arch = {q["arch"]: q for q in read if q["arch"]}
    found, seen, missed, floors_done, unnamed = [], set(), set(), [], []
    for m in members:
        ref = m.get("a_sheet") or {}
        fl = X.floor_of_level(m.get("level"))
        sh = by_arch.get(str(ref.get("page_id")))
        if sh is None:
            missed.add(fl)
            continue
        if fl not in floors_done:
            floors_done.append(fl)
        poly = np.array(m["polygon_a"], dtype=float) + np.array(sh["offset"])
        key = (sh["arch"], fl, tuple(np.round(poly.mean(0)).tolist()), tuple(np.round(np.ptp(poly, axis=0)).tolist()))
        if key in seen:
            continue
        seen.add(key)
        w = narrowing(sh["lines"], poly.tolist(), sh["ppi"])
        if not w:
            continue
        room = room_of(sh["lines"], *w["mid"], sh["labels"], sh["ppi"])
        if not (room and EXIT_NAME.search(room)):                  # a passage nobody calls a corridor or a lobby may be furniture
            unnamed.append(fl)
            continue
        c = poly.mean(0)
        found.append({**w, "row": m, "sheet": sh, "poly": poly.tolist(), "at": (float(c[0]), float(c[1])), "room": room, "floor": fl, "ppi": sh["ppi"],
                      "arch_sheet": ref.get("sheet_number"), "spot": (float(c[0] - sh["offset"][0]), float(c[1] - sh["offset"][1])),
                      "err": _err_in(m.get("registration"), sh["ppi"]) + _err_in(sh["reg"], sh["ppi"])})
    groups: List[List[dict]] = []
    for f in found:
        g = next((g for g in groups if all(q["floor"] != f["floor"] for q in g) and math.dist(g[0]["spot"], f["spot"]) <= TOGETHER_IN * f["ppi"]
                  and abs(g[0]["left_in"] - f["left_in"]) <= 2.0), None)
        if g is None:
            groups.append([f])
        else:
            g.append(f)
    for g in groups:
        f = min(g, key=lambda q: q["left_in"])
        proven = all(M.lined_up(ctx, track, q["floor"]) for q in g)
        sure = proven and all(q["takes_in"] > q["err"] for q in g)
        items.append(width_item(f, f["sheet"]["page"], track, [q["floor"] for q in g], M.FLAG if sure else M.SITE, f["err"], proven))
    if unnamed:
        n = len(unnamed)
        lines.append(M.not_compared(KIND_WIDTH, track=track, what=f"{_n(n, 'column or wall') if n == 1 else str(n) + ' columns or walls'} that may narrow a passage, {_floors(set(unnamed))}",
                                    why="no single printed name says whether the passage is a corridor"))
    loose = [fl for fl in floors_done if not M.lined_up(ctx, track, fl)]
    floors_done = [fl for fl in floors_done if fl not in loose]
    if loose:
        lines.append(M.not_compared(KIND_WIDTH, track=track, what=f"{want}, {_floors(loose)}",
                                    why="nothing second proves how the sheets lie over each other; a place found there is to be checked on site"))
    if floors_done:
        lines.append(M.compared(KIND_WIDTH, track=track, text="columns and concrete walls against the width of the named corridors and lobbies, " +
                                _floors(floors_done), page_ids=[q["page"]["page_id"] for q in by_arch.values()]))
    left = [f for f in missed if f not in floors_done + loose]
    if left:
        lines.append(M.not_compared(KIND_WIDTH, track=track, what=f"{want}, {_floors(left)}", why="no plumbing plan of the floor shows the walls lined up with the architect's plan"))
    return {"items": items, "lines": lines}


def _floors(fl: Iterable[str]) -> str:
    from lib.plan_clash import floors_words
    return floors_words(sorted((str(f) for f in fl), key=lambda v: (not v.isdigit(), int(v) if v.isdigit() else 0, v)))


__all__ = ["KIND_PIPES", "KIND_WIDTH", "background", "place_of_pipe", "passage_at", "door_swings", "at_door", "tub_at", "against_wall",
           "room_of", "read_group", "together", "way", "pipe_item", "rooms_item", "segments", "without_scraps", "narrowing", "check",
           "check_width", "read_sheet"]
