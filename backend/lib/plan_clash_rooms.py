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

WHERE A PIPE STANDS (place_of_pipe). "In a wall" and "in a shaft" are said only on PROOF, because such a pipe is not mentioned again:
    a wall    two long parallel faces a wall apart with the pipe between them, each ending at another line, not one of a row of equally
              spaced lines (treads, tile, stripes), not the head lines of an opening, not the rim of a fixture; or a filled wall shape
    a shaft   a closed space with walls (two lines) all round it, or one with the word SHAFT printed in it
    open      a body fits through the narrowest gap at the pipe (the equally spaced lines of a floor or a stair taken away)
    anything else, a tub without a drain, a counter, a closet front, one line of furniture beside a wall: not decided, and named

WHAT IS SAID. That the pipe is DRAWN in the open: never that it will block the floor. Most such pipes turn at the ceiling, and the
sheet often says so ("CW UP"): then the item says that too and asks to check it on site. A pipe the sheet runs down through the
floor in a corridor, a doorway or a fixture goes to the engineer. Pipes in other open rooms are one line for the whole set, every
place in its details; a pipe outside a wall but close beside it is one of those places, with its distance.

Limits are inches on the building. Pure of the database; nothing here writes."""
from __future__ import annotations

import bisect
import logging
import math
import re
from collections import Counter, defaultdict
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np

from lib import plan_clash_ceiling as CE
from lib import plan_clash_more as M
from lib import plan_floor_order as FO
from lib import plan_riser_tags as RT

log = logging.getLogger(__name__)

KIND_PIPES = "pipes_in_open_floor"
KIND_WIDTH = "exit_width"
KIND_MARKED = "pipes_in_marked_structure"
#: a wall mark or a column mark printed on a plumbing sheet, and a layer named for the structure
WALL_MARK = re.compile(r"(?:C?SW|S\.W\.|RCW|CONC\.?W)-?\d{0,3}[A-Z]?")
COLUMN_MARK = re.compile(r"(?:C|COL\.?)-?\d{1,3}[A-Z]?")
STRUCT_LAYER = re.compile(r"(?<![A-Z])(?:SHEAR|CONC(?:RETE)?|S[-_ ](?:COLS?|WALLS?|BEAMS?)|STRUCT(?:URAL|URE)?)(?![A-Z])", re.I)
#: how far along a wall its mark may stand from the pipe, and how thick such a wall or column is at most (in)
MARK_FAR_IN, MARK_THICK_IN = 240.0, 36.0

#: the two faces of a wall stand this far apart (thinnest partition; a double wall between two baths, or 12 in of concrete with finishes)
WALL_THIN_IN, WALL_THICK_IN = 3.0, 18.0
#: over this a pair of lines is as likely one line of furniture before a wall: then it must be long, and stand clear of any other wall
WALL_PLAIN_IN = 10.0
#: how far along a wall its ends are looked for
WALL_ALONG_IN = 240.0
#: lines of a floor or a stair: at least this many at one spacing within these limits
ROW_LINES, ROW_PITCH_IN = 4, (6.0, 27.0)
#: a stair's treads
TREAD_IN, TREADS = (9.0, 13.0), 5
#: a person's body passes a gap this wide: from here on the pipe stands in the open
OPEN_GAP_IN = 30.0
#: a pipe centre this close to a line is ON the line (its own radius): not decided
ON_LINE_IN = 2.0
#: a closed space no larger than this (square feet) is looked at as a shaft; one without walls all round and smaller than SMALL_SF is a
#: fixture, a counter or a closet and is not decided
SHAFT_SF, SMALL_SF = 120.0, 16.0
#: the share of a shaft's sides, seen from the pipe, that must be walls
SHAFT_WALLED = 0.9
#: both sides of an elevator's hoistway are at least this
HOISTWAY_IN = 54.0
#: a pipe whose centre is this close to a wall face can be boxed in against the wall
AGAINST_WALL_IN = 12.0
#: a passage: walls on both sides, no wider than this and at least this long
PASSAGE_MIN_IN, PASSAGE_MAX_IN, PASSAGE_LONG_IN = 24.0, 96.0, 120.0
#: a passage wider than PASSAGE_NARROW_IN is only called one when it is this long (a room can be eight feet wide)
PASSAGE_NARROW_IN, HALL_LONG_IN = 72.0, 240.0
#: a lobby is measured up to this width; past PASSAGE_MAX_IN it is listed only when less than WIDE_LEFT_IN is left
LOBBY_MAX_IN, WIDE_LEFT_IN = 240.0, 60.0
#: a room is only called a corridor or lobby by its printed name; a passage by its shape. A foyer is an apartment's unless it says otherwise
EXIT_NAME = re.compile(r"\b(CORRIDOR|HALL|HALLWAY|LOBBY|VESTIBULE|PASSAGE|PASSAGEWAY|EGRESS|(?:PUBLIC|MAIN|RESIDENTIAL) FOYER)\b")
#: names printed within this of a point, or twice as far as the nearest, may all be the name of where it is
NAMES_NEAR_IN = 144.0
#: a door leaf, and how near its opening a pipe is "at the door"
DOOR_IN = (22.0, 50.0)
AT_DOOR_DEEP_IN, AT_DOOR_SIDE_IN = 18.0, 6.0
#: a pipe this near the line the shut leaf stands in is IN the opening (a wall and half a pipe); further out it stands in front of it
IN_OPENING_IN = 8.0
#: a bathtub's outline
TUB_SHORT_IN, TUB_LONG_IN = (26.0, 38.0), (52.0, 74.0)
#: the flat rim between a tub's outline and its basin is no wider than this
TUB_DECK_IN = 9.0
#: a tub's basin, its straight sides without the rounded corners
BASIN_SHORT_IN, BASIN_LONG_IN = (18.0, 36.0), (36.0, 72.0)
#: how deep a counter, a vanity or a tank is
CABINET_IN = (12.0, 30.0)
#: before a whole wall, a line shorter than this that does not go on past a crossing wall (CROSSING_IN thick at most) is the side of something set
#: against the wall or standing beside it: an elevator's car, a heater, a cover, a vanity
OBJECT_IN, CROSSING_IN = 150.0, 11.0
#: the lines across a door opening, off its leaf's hinge (in), on which an outline's reach into it is measured; a reach no more than this, and no
#: more than the sheets can be off, is the frame's own play
DOOR_WALL_IN = 12.5                                                # a face of the wall a door stands in is this near its hinge; a rail or a wall farther off is another thing
DOOR_CUTS_IN, DOOR_STOP_IN = (-6.0, -3.0, 0.0, 3.0, 6.0), 3.0
#: two leaves hinged at the two jambs are one opening when they meet within this (in) and shut towards each other within this (degrees); the wall of
#: an opening is read so far beside its jambs, and lies no further from the hinges than this (in)
PAIR_MEET_IN, PAIR_DEG, JAMB_IN, HINGE_OFF_IN = 4.0, 8.0, 4.0, 2.0
#: a pattern on the slant: at least so many lines at one spacing (in), so far askew of the walls (degrees), looked for so far round a member (in)
HATCH_LINES, HATCH_IN, HATCH_ASKEW, HATCH_NEAR_IN = 3, (2.0, 72.0), 8.0, 300.0
#: circles this close stand together and are one place
TOGETHER_IN = 24.0
#: concrete that takes less than this from a passage is not listed
WIDTH_MIN_IN = 4.0
#: but where less than TIGHT_IN is left, a loss of this much is
WIDTH_SMALL_IN, TIGHT_IN = 2.0, 44.0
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
TURNED = "the sheet is drawn turned a quarter or more against the architect's plan, and its pipes are not followed that way yet"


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
    solid: List[np.ndarray] = []
    for d in p_page.drawings:
        if d.get("filled"):
            solid += filled_wall(d, ppi)
        elif d.get("colour"):
            by[_pen(d)].append(d)
    poche = np.vstack(solid) if solid else np.zeros((0, 4))
    if not by and wall_feet(poche, ppi) < WALL_FEET:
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
    raw = S if S is not None else np.zeros((0, 4))
    S = without_scraps(raw, ppi)
    if len(poche):                                                 # walls drawn as a solid fill have faces too
        S = np.vstack([S, poche])
        basis = basis if len(raw) else "walls drawn as solid fills"
    if not len(S) or wall_feet(S, ppi) < WALL_FEET:
        return {"lines": None, "why": NO_PEN}
    return {"lines": S, "why": None, "basis": basis, "small": raw, "solid": solid}


def filled_wall(d: dict, ppi: float) -> List[np.ndarray]:
    """The outline of a filled shape that is a wall by its form: at least 24 in long and, on average, 3 to 18 in thick. Lettering, arrow
    heads, hatching pieces, tinted floors and white masks are not."""
    c, r = d.get("colour"), d.get("rect")
    if not c or _light(c) > 245.0 or not r or max(r[2] - r[0], r[3] - r[1]) < 24.0 * ppi:
        return []
    if any(it[0] != "l" for it in d["items"]):
        return []
    E: List[tuple] = []
    first = None
    for it in d["items"]:                                          # every part of the path closed, drawn so or not
        (x0, y0), (x1, y1) = it[1], it[2]
        if E and math.dist(E[-1][2:], (x0, y0)) > 0.01:
            E.append((*E[-1][2:], *first))
            first = None
        first = first or (x0, y0)
        E.append((x0, y0, x1, y1))
    if len(E) < 3:
        return []
    E = np.array(E + [(*E[-1][2:], *first)], dtype=float)
    E = E[_lengths(E) > 1e-6]
    area = abs(float((E[:, 0] * E[:, 3] - E[:, 2] * E[:, 1]).sum())) / 2.0
    around = float(_lengths(E).sum())
    thick = 2.0 * area / around / ppi if around else 0.0
    return [E] if WALL_THIN_IN * 0.8 <= thick <= WALL_THICK_IN else []


# ══════════════════════════════════════════════════════════════════════════
# round a point
# ══════════════════════════════════════════════════════════════════════════

RAYS = 180


def _near(S: np.ndarray, x: float, y: float, reach: float) -> np.ndarray:
    return S[(np.minimum(S[:, 0], S[:, 2]) <= x + reach) & (np.maximum(S[:, 0], S[:, 2]) >= x - reach)
             & (np.minimum(S[:, 1], S[:, 3]) <= y + reach) & (np.maximum(S[:, 1], S[:, 3]) >= y - reach)]


def cast(S: np.ndarray, x: float, y: float, degs: np.ndarray, *, all_hits: bool = False):
    """The distance from (x, y) to the first line in each direction (inf: none), and which line it is (-1)."""
    if all_hits or len(degs) <= 4 or len(S) * len(degs) <= 20000:
        return _cast(S, x, y, degs, all_hits)
    # the nearest lines first; a line further off than what a ray has already met cannot stop it sooner, so it is not looked at
    dx, dy = S[:, 2] - S[:, 0], S[:, 3] - S[:, 1]
    t = np.clip(((x - S[:, 0]) * dx + (y - S[:, 1]) * dy) / np.maximum(dx * dx + dy * dy, 1e-12), 0.0, 1.0)
    off = np.hypot(S[:, 0] + t * dx - x, S[:, 1] + t * dy - y) - 1e-6
    order = np.argsort(off, kind="stable")
    degs = np.asarray(degs, dtype=float)
    d, j = np.full(len(degs), np.inf), np.full(len(degs), -1)
    at, size = 0, 150
    while at < len(order):
        ray = np.flatnonzero(d >= off[order[at]])
        if not len(ray):
            break
        some = np.sort(order[at:at + size])
        e, k = _cast(S[some], x, y, degs[ray], False)
        k = np.where(k >= 0, some[k], -1)
        better = (e < d[ray]) | ((e == d[ray]) & (k >= 0) & (k < j[ray]))
        d[ray[better]], j[ray[better]] = e[better], k[better]
        at, size = at + size, size * 3
    return d, j


def _cast(S: np.ndarray, x: float, y: float, degs: np.ndarray, all_hits: bool):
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


def _rows(S: np.ndarray, x: float, y: float, ppi: float, base: float, half: float, both: bool = False,
          ang: Optional[np.ndarray] = None) -> List[Tuple[float, List[Tuple[float, float]]]]:
    """The lines running along `base` degrees, seen from the point: [(offset, [(from, to), ...])] in inches, offsets rising, pieces of one
    line joined over gaps up to 3 in, only offsets up to `half`. The longest line sets its row: a chain of small dashes (the dots of a
    concrete hatch) never runs two faces together. `both`: the caller only wants rows that pass the point on both of its sides; where no line comes
    near enough for that on one side, there is nothing to put together and the answer is empty. `ang`: the lines' angles, where they are known."""
    c, s = math.cos(math.radians(base)), math.sin(math.radians(base))
    q = S[np.abs(((_angles(S) if ang is None else ang) - base + 90.0) % 180.0 - 90.0) <= 2.0]
    if not len(q):
        return []
    u0, u1 = ((q[:, 0] - x) * c + (q[:, 1] - y) * s) / ppi, ((q[:, 2] - x) * c + (q[:, 3] - y) * s) / ppi
    v = (-(q[:, 0] + q[:, 2] - 2 * x) * s + (q[:, 1] + q[:, 3] - 2 * y) * c) / 2.0 / ppi
    on = np.abs(v) <= half
    v, lo, hi = v[on], np.minimum(u0, u1)[on], np.maximum(u0, u1)[on]
    if not len(v):
        return []
    if both:                                                       # a run passes the point when it covers it within 1 in, and joins gaps up to 3 in
        here = (lo <= 4.1) & (hi >= -4.1)
        if not (here & (v <= 0.46)).any() or not (here & (v >= -0.46)).any():
            return []
    o = np.argsort(lo - hi, kind="stable")
    v, lo, hi = v[o].tolist(), lo[o].tolist(), hi[o].tolist()
    by_v = np.argsort(v, kind="stable").tolist()                   # a hatch has hundreds of rows: each looks only at the offsets beside its own
    vs = [v[k] for k in by_v]
    out, used = [], [False] * len(v)
    for first, v0 in enumerate(v):
        if used[first]:
            continue
        idx = [k for k in by_v[bisect.bisect_left(vs, v0 - 0.46):bisect.bisect_right(vs, v0 + 0.46)] if not used[k] and abs(v[k] - v0) <= 0.45]
        for k in idx:
            used[k] = True
        idx.sort(key=lambda k: (lo[k], k))
        runs = [[lo[idx[0]], hi[idx[0]]]]
        for k in idx[1:]:
            if lo[k] <= runs[-1][1] + 3.0:
                runs[-1][1] = max(runs[-1][1], hi[k])
            else:
                runs.append([lo[k], hi[k]])
        out.append((v0, [(a, b) for a, b in runs]))
    return sorted(out)


def _bases(S: np.ndarray, long_in: float, ppi: float, most: int = 6) -> List[float]:
    """The directions of the lines at least `long_in` long, the longest first."""
    L = _lengths(S) / ppi if len(S) else np.zeros(0)
    out: List[float] = []
    long_ = np.flatnonzero(L >= long_in)
    if not len(long_):
        return out
    long_ = long_[np.argsort(-L[long_], kind="stable")]
    for a in _angles(S[long_]).tolist():
        if len(out) >= most:
            break
        if all(abs((a - b + 90.0) % 180.0 - 90.0) > 2.0 for b in out):
            out.append(a)
    return out


def _at(rows, long_in: float) -> List[Tuple[float, Tuple[float, float]]]:
    """The rows that pass the point (their run covers it), at least `long_in` long: (offset, run)."""
    got = ((v, next((r for r in runs if r[0] <= 1.0 and r[1] >= -1.0), None)) for v, runs in rows)
    return [(v, r) for v, r in got if r and r[1] - r[0] >= long_in]


def in_wall(S: np.ndarray, x: float, y: float, ppi: float) -> Optional[Dict[str, float]]:
    """PROOF that the point is in a wall: {"thick_in", "deg"} of its two faces, or None. See the head of this file for what is refused.
    In the corner where two walls meet it has no two faces beside it: there both walls must be reached from it with no line between."""
    got = _in_run(S, x, y, ppi)
    if got:
        return got
    close = _near(S, x, y, WALL_THICK_IN * ppi)
    for base in _bases(close, 10.0, ppi, 2):
        degs = np.array([base, base + 90.0, base + 180.0, base + 270.0])
        free, _j = cast(close, x, y, degs)
        if (free <= WALL_PLAIN_IN * ppi).sum() != 2:                # the corner is closed on its two outer sides, open along both walls
            continue
        arms = []
        for k in np.flatnonzero(free > WALL_PLAIN_IN * ppi):
            a = math.radians(float(degs[k]))
            for step in (3.0, 6.0, 9.0):
                arm = _in_run(S, x + math.cos(a) * step * ppi, y + math.sin(a) * step * ppi, ppi)
                if arm and arm["thick_in"] <= WALL_PLAIN_IN and abs((arm["deg"] - degs[k] + 90.0) % 180.0 - 90.0) <= 3.0:
                    arms.append((int(k), arm))
                    break
        if len(arms) == 2 and (arms[0][0] - arms[1][0]) % 2:
            return max((w for _k, w in arms), key=lambda w: w["long_in"])
    return None


def _in_run(S: np.ndarray, x: float, y: float, ppi: float) -> Optional[Dict[str, float]]:
    """`in_wall` for a point beside both faces of one straight run of wall."""
    close = _near(S, x, y, (WALL_THICK_IN + 1.0) * ppi)
    near = None
    ang = _angles(close)
    for base in _bases(close, 10.0, ppi):
        # quickly, from the lines beside it only: is there a pair at all?
        at = _at(_rows(close, x, y, ppi, base, WALL_THICK_IN + 1.0, True, ang), 10.0)
        if not any(v <= 0.0 for v, _r in at) or not any(v >= 0.0 for v, _r in at):
            continue
        if near is None:
            near = _near(S, x, y, (WALL_ALONG_IN + 20.0) * ppi)
            far = _angles(near)
        rows = _rows(near, x, y, ppi, base, TUB_LONG_IN[1] + 2.0, False, far)
        at = _at(rows, 12.0)
        cross = near[np.abs((far - base + 90.0) % 180.0 - 90.0) > 10.0]
        pairs = [(a, b) for a in at if a[0] <= 0.0 for b in at if b[0] >= 0.0 and WALL_THIN_IN <= b[0] - a[0] <= WALL_THICK_IN]
        for a, b in sorted(pairs, key=lambda p: p[1][0] - p[0][0]):
            if _is_wall(cross, x, y, ppi, base, at, a, b) and not _before_a_wall(cross, x, y, ppi, base, rows, at, a, b):
                return {"thick_in": b[0] - a[0], "deg": base, "long_in": min(a[1][1], b[1][1]) - max(a[1][0], b[1][0])}
    return None


def _before_a_wall(cross: np.ndarray, x: float, y: float, ppi: float, base: float, rows, at, a, b) -> bool:
    """The strip between the faces `a` and `b` is the gap between a whole wall and the side of something else (an elevator's car in its shaft, a
    heater, a radiator cover, a vanity), not a wall: past one of the two lines stands that wall's own other face, and the other line stops short
    without going on as a wall does. A room no longer than OBJECT_IN along a wall of three lines looks the same: such a pipe is not decided."""
    c, s = math.cos(math.radians(base)), math.sin(math.radians(base))
    at_ = lambda u, v: (x + (u * c - v * s) * ppi, y + (u * s + v * c) * ppi)
    for w, o in ((a, b), (b, a)):
        if o[1][1] - o[1][0] < OBJECT_IN and _opens(cross, at_, ppi, base, w, o):
            return True
    for w, o in ((a, b), (b, a)):
        sg = 1.0 if o[0] > w[0] else -1.0
        run = o[1]
        if w[1][1] - w[1][0] < run[1] - run[0] + 2.0:
            continue
        back = [(v, r) for v, r in at if WALL_THIN_IN <= sg * (w[0] - v) <= WALL_THICK_IN and r[0] <= run[0] + 1.0 and r[1] >= run[1] - 1.0]
        if not back:
            continue
        mid = (w[0] + max(back, key=lambda q: sg * q[0])[0]) / 2.0
        moved = [(v - mid, r) for v, r in at]
        px, py = x - mid * s * ppi, y + mid * c * ppi
        if not any(_is_wall(cross, px, py, ppi, base, moved, *sorted(((v - mid, r), (w[0] - mid, w[1])), key=lambda q: q[0])) for v, r in back):
            continue
        same = [r for v, rs in rows if abs(v - o[0]) <= 1.0 for r in rs if r != run and r[1] - r[0] >= 6.0]
        if any(0.0 <= r[0] - run[1] <= CROSSING_IN or 0.0 <= run[0] - r[1] <= CROSSING_IN for r in same):
            continue                                               # it goes on past a crossing wall: a wall's face, room after room
        if run[1] - run[0] < OBJECT_IN:
            return True
        for e, out in ((run[0], -1.0), (run[1], 1.0)):             # a long cover: at its end a line leads back to the wall and nothing goes on
            if nearest(cross, *at_(e, (w[0] + o[0]) / 2.0))[0] <= 1.5 * ppi and nearest(cross, *at_(e, o[0] + sg * 3.0))[0] > 1.5 * ppi \
                    and w[1][0 if out < 0 else 1] * out > e * out + 6.0:
                return True
    return False


def _opens(cross: np.ndarray, at_, ppi: float, base: float, w, o) -> bool:
    """Past one end of the line `o` the strip lies open to the room while its other line `w` runs on: no line crosses it, `o` does not go on
    past a crossing wall, and no other face stands on that side within a wall's thickness. A wall ends in a cap, a jamb or another wall."""
    sg = 1.0 if o[0] > w[0] else -1.0
    wide = abs(o[0] - w[0])
    mid = (w[0] + o[0]) / 2.0
    for e, out in ((o[1][0], -1.0), (o[1][1], 1.0)):
        if (w[1][0] if out < 0 else w[1][1]) * out < e * out + WALL_THICK_IN + 6.0:
            continue
        ahead = cast(cross, *at_(e - out * 1.0, mid), np.array([base if out > 0 else base + 180.0]))[0][0] / ppi
        if ahead <= WALL_THICK_IN + 3.0:
            continue
        side = np.array([base + 90.0 * sg])
        if all(cast(cross, *at_(e + out * u, mid), side)[0][0] / ppi > max(WALL_THICK_IN, wide) - wide / 2.0 for u in (3.0, 8.0, 13.0, 18.0)):
            return True
    return False


def _is_wall(cross: np.ndarray, x: float, y: float, ppi: float, base: float, at, a, b) -> bool:
    t = b[0] - a[0]
    lo, hi = max(a[1][0], b[1][0]), min(a[1][1], b[1][1])
    if hi - lo < max(12.0, (2.0 if t <= WALL_PLAIN_IN else 4.0) * t):
        return False
    vs = [v for v, _r in at]
    if any(a[0] + WALL_THIN_IN <= v <= -ON_LINE_IN / 2 or ON_LINE_IN / 2 <= v <= b[0] - WALL_THIN_IN for v in vs):
        return False                                               # the wall is on the far side of a line between: the point is before it
    same = max(0.4, 0.06 * t)
    row = 2                                                        # lines at one spacing: treads, tile, stripes
    for sg, cur in ((1.0, b[0]), (-1.0, a[0])):
        while row < 4:
            step = [sg * (v - cur) for v in vs if sg * (v - cur) > 0.8]
            if not step or abs(min(step) - t) > same:
                break
            cur, row = cur + sg * min(step), row + 1
    if row >= 4:
        return False
    if t > WALL_PLAIN_IN and any(WALL_THIN_IN <= g <= 8.0 for v in vs for g in (a[0] - v, v - b[0])):
        return False                                               # a line of furniture or a rail before a wall looks just so
    # the last line of a tiled or striped floor before a wall: a floor line on one side, the wall's own two faces on the other
    for sg, (end, run), face in ((-1.0, a, b[0]), (1.0, b, a[0])):
        out = sorted(sg * (v - end) for v, r in at if sg * (v - end) > 0.8 and abs(r[0] - run[0]) <= 3.0 and abs(r[1] - run[1]) <= 3.0)
        if len(out) >= 2 and ROW_PITCH_IN[0] <= out[0] <= ROW_PITCH_IN[1] and abs(out[1] - 2 * out[0]) <= max(0.6, 0.06 * out[0]) \
                and any(WALL_THIN_IN <= abs(v - face) <= WALL_THICK_IN and sg * v < 0.0 for v in vs):
            return False
    long_ = max(a[1], b[1], key=lambda r: r[1] - r[0])
    ok = lambda v, r: r[0] <= v <= r[1]
    if (ok(long_[1] - long_[0], TUB_SHORT_IN) or ok(long_[1] - long_[0], TUB_LONG_IN)) and min(lo - long_[0], long_[1] - hi) >= 1.5 \
            and max(lo - long_[0], long_[1] - hi) <= 1.5 * TUB_DECK_IN \
            and any((ok(abs(v - w), TUB_SHORT_IN) or ok(abs(v - w), TUB_LONG_IN)) and (v - w) * (w - o) < 0.0
                    and abs(r[0] - long_[0]) <= 3.0 and abs(r[1] - long_[1]) <= 3.0
                    for w, o in ((a[0], b[0]) if a[1] == long_ else (b[0], a[0]),) for v, r in at):
        return False                                               # the rim of a tub, round its basin
    # a wall's face and the side of a basin set against it: past the basin its other side, alike, and past the face the wall's other face
    for w, o in ((a, b), (b, a)):
        size = o[1][1] - o[1][0]
        mates = [BASIN_SHORT_IN] * (BASIN_LONG_IN[0] <= size <= BASIN_LONG_IN[1]) + [BASIN_LONG_IN] * (BASIN_SHORT_IN[0] - 8.0 <= size <= BASIN_SHORT_IN[1])
        sg = 1.0 if o[0] > w[0] else -1.0
        if mates and t <= TUB_DECK_IN and any(WALL_THIN_IN <= sg * (w[0] - v) <= WALL_THICK_IN for v in vs) \
                and any(ok(sg * (v - o[0]), m) and abs(r[0] - o[1][0]) <= 3.0 and abs(r[1] - o[1][1]) <= 3.0 for v, r in at for m in mates):
            return False
    # the gap between a wall and the side of a cabinet or a fixture: that side is no longer than a counter is deep, and past the long face stands the
    # wall's own other face
    for w, o in ((a, b), (b, a)):
        sg = 1.0 if o[0] > w[0] else -1.0
        deep = o[1][1] - o[1][0]
        if CABINET_IN[0] <= deep <= CABINET_IN[1] and w[1][1] - w[1][0] >= 1.5 * deep \
                and any(WALL_THIN_IN <= sg * (w[0] - v) <= WALL_PLAIN_IN + 1.0 and r[1] - r[0] >= 1.5 * deep for v, r in at):
            return False
    c, s = math.cos(math.radians(base)), math.sin(math.radians(base))
    at_ = lambda u, v: (x + (u * c - v * s) * ppi, y + (u * s + v * c) * ppi)
    for i, e in ((0, lo), (1, hi)):                                # where the first face stops, another line meets it
        if abs(e) < WALL_ALONG_IN - 5.0 and not any(abs(q[1][i] - e) <= 1.0 and nearest(cross, *at_(q[1][i], q[0]))[0] <= 1.5 * ppi for q in (a, b)):
            return False
    # two lines right across it, a door or a window apart, with the wall going on past both: the head of an opening
    if len(cross):
        cv = np.stack([-(cross[:, i] - x) * s + (cross[:, i + 1] - y) * c for i in (0, 2)], 1) / ppi
        cu = np.stack([(cross[:, i] - x) * c + (cross[:, i + 1] - y) * s for i in (0, 2)], 1) / ppi
        over = (np.abs(cu[:, 0] - cu[:, 1]) <= 0.6) & (cv.min(1) <= a[0] + 0.6) & (cv.max(1) >= b[0] - 0.6) & (cv.min(1) >= a[0] - 1.0) & (cv.max(1) <= b[0] + 1.0)
        u = cu[over].mean(1)
        left, right = u[u < 0.0], u[u > 0.0]
        if len(left) and len(right):
            l, r = float(left.max()), float(right.min())
            if 22.0 <= r - l <= 76.0 and lo < l - 4.0 and hi > r + 4.0:
                return False
    return True


def in_marked(S: np.ndarray, marks: Sequence[Tuple[str, float, float]], on_layer: np.ndarray, x: float, y: float, ppi: float) -> Optional[Dict[str, Any]]:
    """The structural wall or column the sheet itself draws round the point: a wall or column mark printed in the same strip or box, with no
    line between, or two faces on a layer whose name is the structure's. {"mark", "what": "wall" | "column", "in_wall"} or None."""
    near = _near(S, x, y, (MARK_FAR_IN + 24.0) * ppi)

    def thick(px, py, deg):
        t, _j = cast(near, px, py, np.array([deg + 90.0, deg - 90.0]))
        return float(t.sum()) / ppi
    for t, mx, my in sorted(marks, key=lambda q: math.dist(q[1:], (x, y))):
        d = math.dist((mx, my), (x, y)) / ppi
        wall = bool(WALL_MARK.fullmatch(t))
        if d > (MARK_FAR_IN if wall else MARK_THICK_IN):
            break
        a = math.degrees(math.atan2(my - y, mx - x))
        for deg in _bases(near, 24.0, ppi, 3):
            off = abs(math.sin(math.radians(a - deg))) * d
            w = thick(x, y, deg)
            if off > MARK_THICK_IN or w > MARK_THICK_IN or w < WALL_THIN_IN:
                continue
            s = 1.0 if math.cos(math.radians(a - deg)) >= 0 else -1.0
            far = abs(math.cos(math.radians(a - deg))) * d
            free = float(cast(near, x, y, np.array([deg if s > 0 else deg + 180.0]))[0][0]) / ppi
            if free < far - 0.7 * MARK_THICK_IN:                   # the mark's own letters may be drawn as lines: they are not looked through
                continue
            # the strip keeps its width half way to the mark, and the mark's middle lies between its two faces
            c, si = math.cos(math.radians(deg)) * s, math.sin(math.radians(deg)) * s
            half = min(far / 2.0, max(far - 0.7 * MARK_THICK_IN, 0.0))
            if abs(thick(x + c * half * ppi, y + si * half * ppi, deg) - w) > 2.0:
                continue
            up, _j = cast(near, x, y, np.array([deg + 90.0, deg - 90.0]))
            v = (-(mx - x) * math.sin(math.radians(deg)) + (my - y) * math.cos(math.radians(deg)))
            if not -up[1] <= v <= up[0]:
                continue
            long_ = float(cast(near, x, y, np.array([deg, deg + 180.0]))[0].sum()) / ppi
            if not wall and long_ > 2.0 * MARK_THICK_IN:
                continue
            return {"mark": t, "what": "wall" if wall else "column", "in_wall": bool(in_wall(near, x, y, ppi))}
    if len(on_layer) and in_wall(_near(on_layer, x, y, WALL_ALONG_IN * ppi), x, y, ppi):
        return {"mark": None, "what": "wall", "in_wall": True}
    return None


def marked_items(read: Sequence[Dict[str, Any]], track: Any) -> List[dict]:
    """One item for each structural wall or column of the plumbing sheets that pipes are drawn in, over all its floors."""
    from lib.plan_clash import floors_words
    by: Dict[Tuple[Any, Any], List[Tuple[dict, dict]]] = defaultdict(list)
    for sh in read:
        for q in sh.get("marked") or []:
            key = (q["what"], q["mark"]) if q["mark"] else (q["what"], RT.number(q["row"].get("tag_id")) or (round(q["row"]["_xy"][0] / 40), round(q["row"]["_xy"][1] / 40)))
            by[key].append((sh, q))
    out = []
    for (what, _k), hits in by.items():
        mark = hits[0][1]["mark"]
        first = hits[0][0]
        here = [q["row"] for sh, q in hits if sh is first]
        floors = list(dict.fromkeys(f for sh, _q in hits for f in sh["floors"]))
        most = max(Counter(id(sh) for sh, _q in hits).values())
        tags = list(dict.fromkeys(str(q["row"]["tag_id"]) for _sh, q in hits if q["row"].get("tag_id")))
        xs, ys = [r["_xy"][0] for r in here], [r["_xy"][1] for r in here]
        nos = list(dict.fromkeys(_sheet_of(sh["page"]) for sh, _q in hits))
        name = f"{what} {mark}" if mark else f"structural {what}"
        n = "1 pipe" if most == 1 else f"{most} pipes"
        out.append(M.item(kind=KIND_MARKED, key=(what, mark or _k, ",".join(sorted(tags))), track=track, floors=floors, sheets=nos,
                          title=f"{n} drawn inside {name}", place=f"In {name} of the plumbing plan" + (f", at {tags[0] if len(tags) == 1 else ' and '.join(tags[:2]) if len(tags) == 2 else tags[0] + ' and others'}" if tags else ""),
                          story=[f"As drawn on the plumbing plan, {'this pipe stands' if most == 1 else 'these pipes stand'} inside {name}, which the plan marks as part of the structure.",
                                 "This was not checked against the structural plan. Flag for engineer review before the work is built."],
                          status=M.FLAG, rank=M.STRUCTURE, tag=", ".join(tags) or None,
                          crop=M.picture(first["page"]["page_id"], nos[0], sum(xs) / len(xs), sum(ys) / len(ys), marks=[(*r["_xy"], max(float(r.get("stack_radius_pt") or 3.0) * 2.0, 6.0)) for r in here]),
                          detail=[("Drawn on", f"{_names(nos)}, {floors_words(floors)}"), ("How it is known", f"the mark {mark} is printed in the {what}" if mark else f"the {what} is drawn on a layer named for the structure")]))
    return out


def in_solid(solid: Sequence[np.ndarray], x: float, y: float) -> bool:
    """The point is inside a filled wall shape."""
    for E in solid:
        up = (E[:, 1] > y) != (E[:, 3] > y)
        if up.any():
            e = E[up]
            if int((e[:, 0] + (y - e[:, 1]) / (e[:, 3] - e[:, 1]) * (e[:, 2] - e[:, 0]) > x).sum()) % 2:
                return True
    return False


def floor_lines(S: np.ndarray, x: float, y: float, ppi: float, least: int = ROW_LINES) -> Optional[Dict[str, Any]]:
    """The equally spaced lines the point stands among (stair treads, tile, stripes): at least `least` lines of one length and one spacing
    with nothing else between them. {"pitch_in", "lines", "both_ways", "rest" (S without them)} or None. Walls never make such a row:
    their faces stand near and far by turns."""
    near = _near(S, x, y, REACH_IN * ppi)
    beside = _near(S, x, y, (ROW_PITCH_IN[1] + 2.0) * ppi)
    ang_ = _angles(near)

    def row(base, want, pitch=None):
        at = [(v, r) for v, r in _at(_rows(near, x, y, ppi, base, REACH_IN, True, ang_), 16.0)]
        best = None
        i0 = max((i for i, (v, _r) in enumerate(at) if v <= 0.0), default=None)
        if i0 is None or i0 + 1 >= len(at):
            return None
        g = at[i0 + 1][0] - at[i0][0]
        if not ROW_PITCH_IN[0] <= g <= ROW_PITCH_IN[1] or (pitch and abs(g - pitch) > 0.8):
            return None
        tol = max(0.5, 0.05 * g)
        alike = lambda r, q: abs(r[0] - q[0]) <= 3.0 and abs(r[1] - q[1]) <= 3.0
        if not alike(at[i0][1], at[i0 + 1][1]):
            return None
        a, b = i0, i0 + 1
        while a > 0 and abs(at[a][0] - at[a - 1][0] - g) <= tol and alike(at[a - 1][1], at[i0][1]):
            a -= 1
        while b + 1 < len(at) and abs(at[b + 1][0] - at[b][0] - g) <= tol and alike(at[b + 1][1], at[i0][1]):
            b += 1
        if b - a + 1 < want:
            return None
        take = list(range(a, b + 1))
        for end, step in ((a, -1), (b, 1)):                        # the last line may be a wall's face: it stays
            nx = end + step
            if 0 <= nx < len(at) and WALL_THIN_IN <= abs(at[nx][0] - at[end][0]) <= 14.0 \
                    and not (0 <= nx + step < len(at) and WALL_THIN_IN <= abs(at[nx + step][0] - at[nx][0]) <= WALL_PLAIN_IN):    # those two are the wall
                take.remove(end)
        best = {"pitch_in": g, "lines": b - a + 1, "base": base, "at": [at[k] for k in take]}
        return best
    for base in _bases(beside, 16.0, ppi):
        got = row(base, least)
        if not got:
            continue
        rows = [got]
        other = row((base + 90.0) % 180.0, 3, got["pitch_in"])
        if other:
            rows.append(other)
        drop = np.zeros(len(S), dtype=bool)
        ang = _angles(S)
        for g in rows:
            c, s = math.cos(math.radians(g["base"])), math.sin(math.radians(g["base"]))
            par = np.abs((ang - g["base"] + 90.0) % 180.0 - 90.0) <= 2.0
            v = (-(S[:, 0] + S[:, 2] - 2 * x) * s + (S[:, 1] + S[:, 3] - 2 * y) * c) / 2.0 / ppi
            um = ((S[:, 0] + S[:, 2] - 2 * x) * c + (S[:, 1] + S[:, 3] - 2 * y) * s) / 2.0 / ppi
            for off, run in g["at"]:
                drop |= par & (np.abs(v - off) <= 0.7) & (um >= run[0] - 0.5) & (um <= run[1] + 0.5)
        return {"pitch_in": got["pitch_in"], "lines": got["lines"], "both_ways": bool(other), "rest": S[~drop]}
    return None


def sees_stair(S: np.ndarray, x: float, y: float, ppi: float, reach_in: float = 180.0) -> bool:
    """A flight of stairs is drawn in sight of the point: a row of at least TREADS treads whose first line nothing hides."""
    near = _near(S, x, y, reach_in * 2 * ppi)
    d, j = cast(near, x, y, np.arange(RAYS) * (360.0 / RAYS))
    L = _lengths(near) / ppi if len(near) else np.zeros(0)
    seen: Dict[int, int] = {}
    for k in np.argsort(d, kind="stable"):
        if j[k] < 0 or d[k] > reach_in * ppi or len(seen) >= 16:
            break
        if 28.0 <= L[j[k]] <= 84.0:
            seen.setdefault(int(j[k]), int(k))
    for line, k in seen.items():
        q = near[line]
        a = math.radians(k * 360.0 / RAYS)
        n = np.array([-(q[3] - q[1]), q[2] - q[0]]) / (L[line] * ppi)
        n = n if n[0] * math.cos(a) + n[1] * math.sin(a) > 0 else -n
        mx, my = (q[0] + q[2]) / 2 + n[0] * 4.0 * ppi, (q[1] + q[3]) / 2 + n[1] * 4.0 * ppi
        got = floor_lines(near, mx, my, ppi, TREADS)
        if got and TREAD_IN[0] <= got["pitch_in"] <= TREAD_IN[1] and not got["both_ways"]:
            return True
    return False


def closed_space(S: np.ndarray, x: float, y: float, ppi: float, limit_sf: float = SHAFT_SF) -> Optional[Tuple[float, np.ndarray]]:
    """The closed space round the point: (square feet, its cells of one inch, the point in the middle one), or None when it is larger than
    `limit_sf` or not closed. An opening narrower than 8 in is a gap in the drawing, not a way out."""
    from scipy import ndimage
    half = max(96.0, math.sqrt(limit_sf) * 12.0 * 1.5)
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
    return (sf, r) if sf <= limit_sf else None


def without_cross(S: np.ndarray, x: float, y: float, ppi: float) -> np.ndarray:
    """The lines without the two diagonals of the rectangle the point is in (the X of a shaft)."""
    near = np.flatnonzero((np.minimum(S[:, 0], S[:, 2]) <= x) & (np.maximum(S[:, 0], S[:, 2]) >= x) & (np.minimum(S[:, 1], S[:, 3]) <= y)
                          & (np.maximum(S[:, 1], S[:, 3]) >= y) | (np.hypot((S[:, 0] + S[:, 2]) / 2 - x, (S[:, 1] + S[:, 3]) / 2 - y) <= 100.0 * ppi))
    L, a = _lengths(S[near]) / ppi, _angles(S[near])
    near, a, L = near[(L >= 17.0) & (L <= 200.0)], a[(L >= 17.0) & (L <= 200.0)], L[(L >= 17.0) & (L <= 200.0)]
    m = (S[near, :2] + S[near, 2:]) / 2
    for i in range(len(near) if len(near) <= 400 else 0):
        k = np.flatnonzero((np.hypot(*(m - m[i]).T) <= 1.5 * ppi) & (np.abs(L - L[i]) <= 2.0) & (np.abs((a - a[i] + 90.0) % 180.0 - 90.0) > 15.0))
        for q in k[k > i]:
            box = [(S[near[i], 0], S[near[i], 1]), (S[near[q], 0], S[near[q], 1]), (S[near[i], 2], S[near[i], 3]), (S[near[q], 2], S[near[q], 3])]
            from lib.plan_clash import point_in_poly
            if point_in_poly((x, y), box):
                return np.delete(S, [near[i], near[q]], axis=0)
    return S


def shaft_at(S: np.ndarray, x: float, y: float, ppi: float, doors: Sequence[dict] = (), named: Sequence[Tuple[float, float]] = (),
             lifts: Sequence[Tuple[float, float]] = ()) -> Tuple[Optional[str], Optional[float]]:
    """(PROOF that the point is in a shaft: "name", "cross" or "walls"; "elevator" where that word stands in it (`lifts`); "large" for an X in a space as large as a
    hoistway without a name; else None; the square feet of the closed space it is in). A shaft is closed, has no door, and either has the
    word printed in it (`named`: where such words stand) or has walls of two lines all round: larger than SMALL_SF only with an X in it."""
    T = without_cross(S, x, y, ppi)
    got = closed_space(T, x, y, ppi)
    if got is None:
        return None, None
    sf, cells = got
    half = cells.shape[0] // 2

    def inside(px, py, near_in):
        i, j = int(round((py - y) / ppi)) + half, int(round((px - x) / ppi)) + half
        k = int(near_in)
        return bool(cells[max(0, i - k):max(0, i + k + 1), max(0, j - k):max(0, j + k + 1)].any())
    if any(inside((d["hinge"][0] + d["shut"][0]) / 2, (d["hinge"][1] + d["shut"][1]) / 2, 10) for d in doors):
        return None, None                                         # it has a door: a room or a closet, and open to one
    if any(inside(px, py, 0) for px, py in lifts):
        return "elevator", sf
    if any(inside(px, py, 0) for px, py in named):
        return "name", sf
    if sf > SMALL_SF and len(T) == len(S):
        return None, sf
    r_, c_ = np.nonzero(cells)
    if len(T) < len(S) and min(np.ptp(r_), np.ptp(c_)) + 1 >= HOISTWAY_IN:
        return "large", sf                                         # an X in a space as large as a hoistway, and no name: an elevator or a shaft
    near = _near(T, x, y, 300.0 * ppi)
    degs = np.arange(RAYS) * (360.0 / RAYS)
    t = cast(near, x, y, degs, all_hits=True) / ppi
    ang = _angles(near)
    j = t.argmin(1)
    first = t[np.arange(len(degs)), j]
    square = np.abs(np.sin(np.radians(degs - ang[j])))              # the ray meets the side at this slant
    walled = 0
    for k in np.flatnonzero(np.isfinite(first)):
        behind = (t[k] - first[k]) * square[k]
        par = np.abs((ang - ang[j[k]] + 90.0) % 180.0 - 90.0) <= 4.0
        walled += bool((par & (behind >= WALL_THIN_IN) & (behind <= WALL_THICK_IN)).any()) or square[k] < 0.2
    return ("cross" if len(T) < len(S) else "walls") if walled >= SHAFT_WALLED * len(degs) else None, sf


def passage_at(S: np.ndarray, x: float, y: float, ppi: float, most_in: float = PASSAGE_MAX_IN) -> Optional[Dict[str, float]]:
    """The passage the point stands in: lines on both sides running the same way, PASSAGE_MIN_IN to `most_in` apart, for at
    least PASSAGE_LONG_IN. {"width_in", "deg" (its direction), "long_in"} or None."""
    degs = np.arange(RAYS) * (360.0 / RAYS)
    S = _near(S, x, y, (REACH_IN + most_in + 12.0) * ppi)
    side = _near(S, x, y, most_in * ppi)                           # its two sides are no further off than that
    d, j = cast(side, x, y, degs)
    h = RAYS // 2
    gap = (d[:h] + d[h:]) / ppi
    k = int(np.argmin(gap))
    if not (PASSAGE_MIN_IN <= gap[k] <= most_in) or j[k] < 0 or j[k + h] < 0:
        return None
    # square to the nearer of the two sides that is a long line
    for i in sorted((k, k + h), key=lambda i: d[i]):
        along = float(_angles(side[j[i]][None])[0])
        if _lengths(side[j[i]][None])[0] / ppi >= 24.0:
            break
    ang = _angles(S)
    across = along + 90.0
    ux, uy = math.cos(math.radians(along)), math.sin(math.radians(along))

    def width(px, py):
        a, b = cast(S, px, py, np.array([across, across + 180.0]))
        if b[0] < 0 or b[1] < 0:
            return None
        if any(abs((ang[q] - along + 90.0) % 180.0 - 90.0) > 6.0 for q in b):
            return None
        return float(a.sum()) / ppi, float(a[0] - a[1]) / 2.0
    walled = [False, False]

    def look_behind(px, py):
        """A side of a passage is a wall: a second line runs along it a wall's thickness behind the first. A line painted on the floor has none."""
        for i, deg in enumerate((across, across + 180.0)):
            if not walled[i]:
                t = cast(S, px, py, np.array([deg]), all_hits=True)[0] / ppi
                behind = t - t.min()
                walled[i] = bool(((np.abs((ang - along + 90.0) % 180.0 - 90.0) <= 6.0) & (behind >= WALL_THIN_IN) & (behind <= WALL_THICK_IN + 2.0)).any())
    w0 = width(x, y)
    if w0 is None or not PASSAGE_MIN_IN <= w0[0] <= most_in:
        return None
    # walk its middle both ways while the sides keep their distance; a doorway or a recess may break it once in a while
    nx, ny = math.cos(math.radians(across)), math.sin(math.radians(across))
    mx, my = x + nx * w0[1], y + ny * w0[1]
    look_behind(mx, my)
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
            look_behind(qx, qy)
    if sum(run) < max(PASSAGE_LONG_IN, 1.5 * w0[0]) or not all(walled):
        return None
    return {"width_in": w0[0], "deg": along, "long_in": sum(run)}


def place_of_pipe(S: np.ndarray, x: float, y: float, ppi: float, solid: Sequence[np.ndarray] = (), doors: Sequence[dict] = (),
                  shafts: Sequence[Tuple[float, float]] = (), lifts: Sequence[Tuple[float, float]] = ()) -> Dict[str, Any]:
    """{"where": "wall" | "chase" | "open" | "unknown", "gap_in", "clear_in" (to the nearest line), "floor" (the equally spaced lines it
    stands on, floor_lines)}."""
    if in_solid(solid, x, y) or in_wall(S, x, y, ppi):
        return {"where": "wall", "gap_in": 0.0, "clear_in": 0.0}
    near = _near(S, x, y, REACH_IN * ppi)
    lines = floor_lines(near, x, y, ppi)
    if lines:
        near = lines["rest"]
    d, _j = cast(near, x, y, np.arange(RAYS) * (360.0 / RAYS))
    gap = float((d[:RAYS // 2] + d[RAYS // 2:]).min()) / ppi
    clear = nearest(near, x, y)[0] / ppi
    out: Dict[str, Any] = {"gap_in": gap, "clear_in": clear, "where": "unknown"}
    if lines:
        out["floor"] = {k: v for k, v in lines.items() if k != "rest"}
    if not math.isfinite(gap):
        return out                                                 # nothing drawn round it: not on the plan
    proof, sf = shaft_at(near, x, y, ppi, doors, shafts, lifts)
    if proof == "elevator" or not proof and _beside_a_car(near, x, y, ppi, lifts):
        out.update(where="open", closed_sf=sf, lift=True)
    elif proof == "large":
        pass                                                       # not told: it is named, with its reason
    elif proof:
        out.update(where="chase", by=proof)
    elif clear >= ON_LINE_IN and gap >= OPEN_GAP_IN and (sf is None or sf > SMALL_SF):
        out["where"] = "open"
        out["closed_sf"] = sf
    return out


def _beside_a_car(S: np.ndarray, x: float, y: float, ppi: float, lifts: Sequence[Tuple[float, float]]) -> bool:
    """The word for an elevator stands in a box and the point beside that box with no other line between: it is in the elevator's shaft, beside the car."""
    for lx, ly in lifts:
        if math.dist((lx, ly), (x, y)) > SHAFT_SF * ppi:           # an elevator's shaft is no longer than ten feet
            continue
        got = closed_space(without_cross(S, lx, ly, ppi), lx, ly, ppi)
        if got is None:
            continue
        r, c = np.nonzero(got[1])
        half = got[1].shape[0] // 2
        cx, cy = lx + (c - half) * ppi, ly + (r - half) * ppi
        d = np.hypot(cx - x, cy - y)
        k = int(d.argmin())
        far = float(d[k]) / ppi
        if far <= 0.5:
            return True
        if far > WALL_THICK_IN + 2.0:
            continue
        t, _j = cast(_near(S, x, y, d[k] + ppi), x, y, np.array([math.degrees(math.atan2(cy[k] - y, cx[k] - x))]))
        if t[0] >= d[k] - 2.5 * ppi:
            return True
    return False


def against_wall(S: np.ndarray, x: float, y: float, ppi: float) -> Optional[float]:
    """The distance (in) to a WALL the pipe can be boxed in against: a line within AGAINST_WALL_IN with another line running the same way
    3 to 14 in behind it, the two of them a wall by the same proof as a wall a pipe stands in (`in_wall`), and no box standing alone. None: no wall that near."""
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
        back = behind[par & (behind >= 3.0) & (behind <= 14.0)]
        if not len(back) or (best is not None and t[k, j] >= best):
            continue
        a, far = math.radians(degs[k]), (float(t[k, j]) + float(back.min()) / 2.0) * ppi
        px, py = x + math.cos(a) * far, y + math.sin(a) * far
        if in_wall(S, px, py, ppi) and not stands_alone(S, px, py, ppi):
            best = float(t[k, j])
    return best


#: a box of lines no longer than this that touches nothing else is a bench, a planter or a machine as well as it is a piece of wall
ALONE_IN = 120.0


def stands_alone(S: np.ndarray, x: float, y: float, ppi: float) -> bool:
    """The lines round the point touch no other line of the plan and end within ALONE_IN of one another: a box standing by itself."""
    from scipy import ndimage
    half = int(ALONE_IN) + 12
    near = _near(S, x, y, half * ppi)
    px, py, _i = _along(near, 0.6 * ppi)
    gx, gy = np.round((px - x) / ppi).astype(int) + half, np.round((py - y) / ppi).astype(int) + half
    n = 2 * half + 1
    ok = (gx >= 0) & (gy >= 0) & (gx < n) & (gy < n)
    m = np.zeros((n, n), dtype=bool)
    m[gy[ok], gx[ok]] = True
    lab, _k = ndimage.label(m, np.ones((3, 3)))
    d, j = nearest(near, x, y)
    if j < 0:
        return False
    q = near[j]
    mine = {int(lab[int(round((q[i + 1] - y) / ppi)) + half, int(round((q[i] - x) / ppi)) + half]) for i in (0, 2)
            if abs(q[i] - x) < half * ppi - ppi and abs(q[i + 1] - y) < half * ppi - ppi}
    if len(mine) != 1 or 0 in mine:
        return False
    it = lab == mine.pop()
    r, c = np.nonzero(it)
    if min(r.min(), c.min()) <= 1 or max(r.max(), c.max()) >= n - 2:
        return False                                               # it runs on out of sight
    if max(np.ptp(r), np.ptp(c)) + 1 > ALONE_IN or min(np.ptp(r), np.ptp(c)) < 2:
        return False
    from scipy.spatial import ConvexHull
    full = ndimage.binary_fill_holes(it)
    r, c = np.nonzero(full)
    # one plain box: a corner or a tee of walls is no box
    return bool(full[half, half]) and full.sum() >= 0.85 * (ConvexHull(np.stack([r, c], 1)).volume + (np.ptp(r) + np.ptp(c)))


# ══════════════════════════════════════════════════════════════════════════
# doors and bathtubs, from the same lines
# ══════════════════════════════════════════════════════════════════════════

#: a swing drawn shorter than this is a door drawn half open: which end of it is the leaf is looked at
HALF_OPEN_DEG = 75.0
#: a door drawn open by less than this has a swing that a few stray lines can look like
SHORT_SWING_DEG = 45.0


def _goes_on_elsewhere(bits: np.ndarray, k: np.ndarray, R: float) -> np.ndarray:
    """Which of the pieces `k` of a possible swing belong to something else: a joined run of them that covers under 12 degrees and goes on, at both
    its ends, into pieces that are not of the swing. That is the edge of a small circle or a letter; a dash ends in nothing, a swing at its jamb."""
    P = bits[k].reshape(-1, 2, 2)
    n = len(k)
    home = list(range(n))

    def top(a):
        while home[a] != a:
            a = home[a]
        return a
    meets = lambda p, Q: np.hypot(Q[:, :, 0] - p[0], Q[:, :, 1] - p[1]).min(1) <= 0.2
    for a in range(n):
        for e in (0, 1):
            for b in np.nonzero(meets(P[a, e], P))[0]:
                home[top(int(b))] = top(a)
    rest = np.delete(bits, k, axis=0).reshape(-1, 2, 2)
    span = np.hypot(*(rest[:, 1] - rest[:, 0]).T) if len(rest) else np.zeros(0)                    # the pieces of one small circle are of a size
    ends: Dict[int, int] = defaultdict(int)
    long_: Dict[int, float] = defaultdict(float)
    for a in range(n):
        g = top(a)
        long_[g] += math.dist(P[a, 0], P[a, 1])
        size = math.dist(P[a, 0], P[a, 1])
        ends[g] += sum(bool(len(rest)) and bool((meets(P[a, e], rest) & (span >= 0.5 * size) & (span <= 2.0 * size)).any()) for e in (0, 1))
    return np.array([ends[top(a)] >= 2 and math.degrees(long_[top(a)] / R) < 12.0 for a in range(n)], dtype=bool)


def _swing_of_chords(dots: np.ndarray, hinge: Tuple[float, float], tip: Tuple[float, float], ppi: float) -> Optional[Dict[str, Any]]:
    """A swing drawn as 3 to 8 straight strokes, end to end, from the leaf's free end to the closing jamb, a quarter turn away and a leaf from the
    hinge. {"shut", "turn", "far" (the farthest corner, in leaf lengths), "n"}. Two strokes are the corner of a box, one is a line."""
    hx, hy = hinge
    R = math.dist(hinge, tip)
    span = _lengths(dots)
    some = dots[(span >= 0.1 * R) & (span <= 1.1 * R)]
    if len(some) < 3:
        return None
    A = np.concatenate([some, some[:, [2, 3, 0, 1]]])
    t0 = math.atan2(tip[1] - hy, tip[0] - hx)
    turn = np.degrees((np.arctan2(A[:, 3] - hy, A[:, 2] - hx) - t0 + math.pi) % (2 * math.pi) - math.pi)
    far = np.hypot(A[:, 2] - hx, A[:, 3] - hy) / R
    mid = np.hypot((A[:, 0] + A[:, 2]) / 2 - hx, (A[:, 1] + A[:, 3]) / 2 - hy) / R
    fits = (far >= 0.93) & (far <= 1.2) & (mid >= 0.88) & (mid <= 1.12)
    for sg in (1.0, -1.0):
        at, reach, last, n, top, got = tip, 2.5 * ppi, 0.0, 0, 1.0, None
        while n < 8:
            ok = np.nonzero(fits & (np.hypot(A[:, 0] - at[0], A[:, 1] - at[1]) <= reach) & (turn * sg >= last + 5.0) & (turn * sg <= 100.0))[0]
            if not len(ok):
                break
            i = int(ok[np.argmin(turn[ok] * sg)])
            at, reach, last, n, top = (float(A[i, 2]), float(A[i, 3])), 0.5, float(turn[i] * sg), n + 1, max(top, float(far[i]))
            if n >= 3 and last >= 80.0 and abs(far[i] - 1.0) * R <= 2.5 * ppi:
                k = R / math.dist(at, hinge)                         # the shut leaf is as long as the open one, however far out its swing is drawn
                got = {"shut": (hx + (at[0] - hx) * k, hy + (at[1] - hy) * k), "turn": last, "far": top, "n": n}
        if got:
            return got
    return None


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
    if not len(leaf) or len(dots) < 3:
        return []
    mid = (bits[:, :2] + bits[:, 2:]) / 2
    ba = _angles(bits)
    blen = _lengths(bits)
    out: List[Dict[str, Any]] = []
    for ln in leaf:
        for hx, hy, tx, ty in ((ln[0], ln[1], ln[2], ln[3]), (ln[2], ln[3], ln[0], ln[1])):
            R = math.hypot(tx - hx, ty - hy)
            few = _swing_of_chords(dots, (float(hx), float(hy)), (float(tx), float(ty)), ppi)
            if few is not None:
                out.append({"hinge": (float(hx), float(hy)), "leaf_in": R / ppi, "open": (float(tx), float(ty)), **few})
                continue
            r = np.hypot(mid[:, 0] - hx, mid[:, 1] - hy)
            th = np.degrees(np.arctan2(mid[:, 1] - hy, mid[:, 0] - hx))
            off = np.abs((ba - th) % 180.0 - 90.0)
            # a straight line that leaves the circle where it starts (a jamb across the wall at the end of the swing, a stop) runs square to the radius
            # at its own end; a piece of the swing runs square to the radius at its middle
            ends = np.stack([np.abs((ba - np.degrees(np.arctan2(bits[:, i + 1] - hy, bits[:, i] - hx))) % 180.0 - 90.0) for i in (0, 2)]).min(0)
            straight = (blen >= 1.5 * ppi) & (ends < 0.35 * off)
            tangent = (off <= 8.0) & ~straight
            on = tangent & (np.abs(r - R) <= max(1.6, 2.5 * ppi))
            if on.sum() < 3:
                continue
            t0 = math.degrees(math.atan2(ty - hy, tx - hx))
            rel = (th[on] - t0 + 180.0) % 360.0 - 180.0
            for sg in (1.0, -1.0):
                side = (rel * sg > -4.0) & (rel * sg <= 112.0)
                if side.sum() < 3:
                    continue
                # a swing is one circle: its pieces share a radius to a pen's width, whatever the leaf's own length. The tops of small circles
                # (pipes, taps) that happen to stand about a leaf away do not
                rr, tol = r[on], max(0.6, 0.6 * ppi)
                bins = np.floor(rel * sg / 4.0)
                turns = {round(float(q), 1): len(set(bins[side & (np.abs(rr - q) <= tol)].tolist())) for q in rr[side]}
                mid_r = max(turns, key=lambda q: (turns[q], -abs(q - R)))              # the radius that most of the turn is drawn at: a jamb's lines stand at one angle
                one = side & (np.abs(rr - mid_r) <= tol + 0.05)
                a = np.sort(rel[one] * sg)
                a = a[a <= 112.0]
                if len(a) < 3 or a[0] > 14.0:
                    continue
                # the swing runs on from the leaf without a hole wider than a dash
                stop = a[0]
                for v in a[1:]:
                    if v - stop > 14.0:
                        break
                    stop = v
                part = one & (rel * sg <= stop + 0.1)
                drawn = float(np.degrees(blen[on][part].sum() / R))
                if stop < 25.0 or drawn < 0.35 * stop:
                    continue
                if stop > 100.0:                                   # runs on past a door's quarter turn: a turning circle
                    continue
                k = np.nonzero(on)[0][part]
                if stop < SHORT_SWING_DEG:                         # a straight line that is a good part of so short a swing is a leader, not a bend
                    bend = 4.0 * np.degrees(blen[k] / R) <= stop
                    bent = 0.0
                    for v in np.sort((rel * sg)[part][bend]):
                        if v - bent > 14.0:
                            break
                        bent = max(bent, float(v))
                    if bent < 25.0:
                        continue
                own = ~_goes_on_elsewhere(bits, k, R)
                if float(np.degrees(blen[k][own].sum() / R)) < 0.35 * stop:
                    continue
                # the leaf shuts where the curve ends; one drawn square to its wall shuts at a quarter turn
                e_ = np.degrees(np.arctan2(bits[k][:, [1, 3]] - hy, bits[k][:, [0, 2]] - hx))
                last = max(stop, min(stop + 14.0, float((((e_ - t0 + 180.0) % 360.0 - 180.0) * sg).max())))
                s = math.radians(t0 + sg * (90.0 if abs(last - 90.0) <= 8.0 else last))
                shut = (hx + R * math.cos(s), hy + R * math.sin(s))
                out.append({"hinge": (float(hx), float(hy)), "leaf_in": R / ppi, "open": (float(tx), float(ty)), "shut": shut, "turn": stop, "n": int(on.sum())})
    out = [_leaf_and_opening(q, near, leaf, ppi) for q in out]
    out.sort(key=lambda q: -q["n"])
    keep: List[Dict[str, Any]] = []
    for q in out:
        if all(math.dist(q["hinge"], k["hinge"]) > 8.0 * ppi for k in keep):
            keep.append(q)
    return keep


def _leaf_and_opening(q: Dict[str, Any], near: np.ndarray, leaf: np.ndarray, ppi: float) -> Dict[str, Any]:
    """A door drawn half open has a line at each end of its swing: the leaf, and what lies in the opening (a sill, a stair's edge). The
    opening runs the way the walls run: when the line taken for the leaf does and the one at the other end does not, they change places."""
    if q["turn"] >= HALF_OPEN_DEG or not len(leaf):
        return q
    long_ = near[_lengths(near) >= DOOR_IN[0] * ppi]
    if not len(long_):
        return q
    way = np.exp(4j * np.radians(_angles(long_)))                                    # four quarter turns are one direction of building
    axis = math.degrees(float(np.angle((way * _lengths(long_)).sum()))) / 4.0
    off = lambda a: abs((a - axis + 45.0) % 90.0 - 45.0)
    hx, hy = q["hinge"]
    R = q["leaf_in"] * ppi
    turned = lambda p: math.degrees(math.atan2(p[1] - hy, p[0] - hx))
    end = turned(q["shut"])
    if off(turned(q["open"])) > 5.0 or off(end) <= 10.0:
        return q
    for a, b in ((leaf[:, :2], leaf[:, 2:]), (leaf[:, 2:], leaf[:, :2])):
        far = np.degrees(np.arctan2(b[:, 1] - hy, b[:, 0] - hx))
        ok = (np.hypot(a[:, 0] - hx, a[:, 1] - hy) <= 4.0 * ppi) & (np.abs(np.hypot(b[:, 0] - hx, b[:, 1] - hy) - R) <= 0.15 * R) \
            & (np.abs((far - end + 180.0) % 360.0 - 180.0) <= 8.0)
        for i in np.nonzero(ok)[0]:
            if off(float(np.degrees(np.arctan2(b[i, 1] - a[i, 1], b[i, 0] - a[i, 0])))) > 10.0:
                return dict(q, open=(float(b[i, 0]), float(b[i, 1])), shut=q["open"])
    return q


def clash_doors(plan: np.ndarray, ink: np.ndarray, x: float, y: float, ppi: float) -> List[Dict[str, Any]]:
    """door_swings, each door shut in the wall it stands in (_shut_in_its_wall)."""
    doors = door_swings(plan, ink, x, y, ppi)
    if not doors:
        return doors
    near = _near(plan, x, y, (2.0 * DOOR_IN[1] + 60.0) * ppi)
    return [_shut_in_its_wall(d, near, ppi) for d in doors]


def _shut_in_its_wall(d: Dict[str, Any], near: np.ndarray, ppi: float) -> Dict[str, Any]:
    """A door drawn wide open over a sill has a line of its own length at each end of its swing, and either could be the leaf. It shuts where the wall
    goes on: past the hinge and past the free end. Only when the wall goes on both ways along the one and not past the free end of the other do the two
    change places; anything else stays as it was read."""
    hx, hy = d["hinge"]
    R = d["leaf_in"] * ppi
    A, B = near[:, :2] - (hx, hy), near[:, 2:] - (hx, hy)

    def wall(end: Sequence[float]) -> Tuple[bool, bool, bool]:
        """Along the line from the hinge to `end`: is it drawn, does the wall go on behind the hinge, does it go on past the end."""
        ux, uy = (end[0] - hx) / R, (end[1] - hy) / R
        U = np.stack([A[:, 0] * ux + A[:, 1] * uy, B[:, 0] * ux + B[:, 1] * uy], 1) / ppi
        V = np.stack([-A[:, 0] * uy + A[:, 1] * ux, -B[:, 0] * uy + B[:, 1] * ux], 1) / ppi
        lo, hi = U.min(1), U.max(1)
        flat = np.abs(V[:, 1] - V[:, 0]) <= 0.05 * np.maximum(hi - lo, 1e-9)
        drawn = flat & (np.abs(V).max(1) <= JAMB_IN) & (np.abs(lo) <= JAMB_IN) & (np.abs(hi - d["leaf_in"]) <= 0.15 * d["leaf_in"])
        face = flat & (np.abs(V).max(1) <= DOOR_WALL_IN)
        return (bool(drawn.any()), bool((face & (lo <= -2.0 * JAMB_IN) & (hi >= -JAMB_IN)).any()),
                bool((face & (hi >= d["leaf_in"] + 2.0 * JAMB_IN) & (lo <= d["leaf_in"] + JAMB_IN)).any()))
    shut, opened = wall(d["shut"]), wall(d["open"])
    if shut[0] and not shut[2] and all(opened):
        return dict(d, open=(float(d["shut"][0]), float(d["shut"][1])), shut=(float(d["open"][0]), float(d["open"][1])))
    return d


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
            ok &= (r <= max(1.06, d.get("far", 1.0) + 0.02) * R) & ((r <= 0.12 * R) | ((th >= -8.0) & (th <= d["turn"] + 1.0)))
            far = np.maximum(far, r)
        keep &= ~(ok & (far > 0.12 * R))
    return S[keep]


def at_door(doors: Sequence[dict], x: float, y: float, ppi: float) -> Optional[Dict[str, Any]]:
    """The door the point is at: inside its swing, or in front of its opening on either side (AT_DOOR_DEEP_IN deep, AT_DOOR_SIDE_IN past
    the jambs). {"door", "how": "swing" | "opening" (within the wall) | "front" | "beside", "beside_in", "front_in" (from the door's line)}."""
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
            front = abs(b) / ppi
            cand = (1, {"door": d, "how": "opening", "beside_in": 0.0}) if front <= IN_OPENING_IN else (2, {"door": d, "how": "front", "beside_in": 0.0, "front_in": front})
        elif abs(b) <= AT_DOOR_DEEP_IN * ppi and -AT_DOOR_SIDE_IN * ppi <= a <= R + AT_DOOR_SIDE_IN * ppi:
            cand = (3, {"door": d, "how": "beside", "beside_in": max(-a, a - R) / ppi})
        else:
            continue
        if best is None or cand[0] < best[0]:
            best = cand
    return best[1] if best else None


def tub_at(S: np.ndarray, x: float, y: float, ppi: float, small: Optional[np.ndarray] = None, size_only: bool = False) -> Optional[Dict[str, Any]]:
    """The bathtub the point is in: an outline of a tub's size with one rounded basin and no line right across drawn inside it,
    or with a straight-sided basin and the drain drawn at one end (`small`: the lines with the small circles still in). {"outline", "size_in"}
    or None. A shaft of that size has straight lines or a cross in it, never a basin or a drain. `size_only`: any closed outline of a tub's
    size will do, to tell where a small shaft and an unread tub look alike."""
    near = _near(S, x, y, 80.0 * ppi)
    if not len(near):
        return None
    L = _lengths(near) / ppi
    ang = _angles(near)
    long_ = near[L >= 20.0]
    if len(near) - len(long_) < 8 and small is None and not size_only:
        return None
    drains = _drains(small, x, y, ppi) if small is not None else []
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
        if size_only and cands:
            return {"outline": None}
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
            back = lambda u, v: [float(x + (u * c - v * s) * ppi), float(y + (u * s + v * c) * ppi)]
            found = {"outline": [back(x0, y0), back(x1, y0), back(x1, y1), back(x0, y1)], "size_in": [min(x1 - x0, y1 - y0), max(x1 - x0, y1 - y0)]}
            # the point (0, 0) is in the basin, or on the rim with no wall or tub side between it and the basin
            split = lambda rows, a, b, e0, e1: any((e1 < v < 0.0 or 0.0 < v < e0) and cover(sp, a, b) >= 0.6 for v, sp in rows.items())
            basin = _straight_tub(rot(np.array(drains)) if drains else np.zeros((0, 2)), hs, vs, (x0, y0, x1, y1))
            if basin and not split(vs, y0, y1, basin[0] - 0.5, basin[2] + 0.5) and not split(hs, x0, x1, basin[1] - 0.5, basin[3] + 0.5):
                return {**found, "straight": True}
            bend = inside & curved
            if bend.sum() < 8 or len({int(v // 22.5) for v in ang[bend]}) < 4:
                continue
            ext = m[bend].max(0) - m[bend].min(0)
            if max(ext) < 0.55 * max(x1 - x0, y1 - y0) or min(ext) < 0.5 * min(x1 - x0, y1 - y0):
                continue
            if (m[bend].min(0) - (x0, y0)).max() > TUB_DECK_IN or ((x1, y1) - m[bend].max(0)).max() > TUB_DECK_IN:
                continue
            lo_, hi_ = m[bend].min(0), m[bend].max(0)
            if split(vs, y0, y1, lo_[0], hi_[0]) or split(hs, x0, x1, lo_[1], hi_[1]):
                continue
            return found
    return None


def _drains(small: np.ndarray, x: float, y: float, ppi: float) -> List[Tuple[float, float]]:
    """The middles of the small circles (1 to 5 in across) drawn in the plan's pen near the point."""
    q = _near(small, x, y, 80.0 * ppi)
    q = q[(_lengths(q) / ppi <= 2.5) & (_lengths(q) > 0)]
    if not 8 <= len(q) <= 6000:
        return []
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    from scipy.spatial import cKDTree
    n = len(q)
    pairs = cKDTree(np.vstack([q[:, :2], q[:, 2:]])).query_pairs(0.03 * ppi + 0.02, output_type="ndarray") % n
    _k, lab = connected_components(coo_matrix((np.ones(len(pairs)), (pairs[:, 0], pairs[:, 1])) if len(pairs) else (([], ([], []))), shape=(n, n)), directed=False)
    out = []
    for k in np.flatnonzero(np.bincount(lab) >= 8):
        p = (q[lab == k, :2] + q[lab == k, 2:]) / 2
        lo, hi = p.min(0), p.max(0)
        w, mid = (hi - lo) / ppi, (lo + hi) / 2
        r = np.hypot(*(p - mid).T) / ppi
        if 1.0 <= w.min() and w.max() <= 5.0 and w.max() - w.min() <= 0.15 * w.max() and r.max() - r.min() <= 0.15 * r.max():
            out.append((float(mid[0]), float(mid[1])))
    return out


def _straight_tub(drains: np.ndarray, hs: Dict[float, list], vs: Dict[float, list], box: Tuple[float, float, float, float]) -> Optional[Tuple[float, float, float, float]]:
    """The basin (x0, y0, x1, y1) of a tub drawn with straight lines: a drain on the middle line near one end, and the basin's two long sides within TUB_DECK_IN of the
    outline's, alike, and both stopping inside the outline (a counter with a sink has a wall or its own edge there, which runs on)."""
    x0, y0, x1, y1 = box
    tall = y1 - y0 >= x1 - x0
    a0, a1, b0, b1 = (y0, y1, x0, x1) if tall else (x0, x1, y0, y1)   # a: along the tub, b: across it
    ends = lambda d: min(d[0] - a0, a1 - d[0])
    p = [(d[1], d[0]) if tall else (d[0], d[1]) for d in drains]
    if not any(3.0 <= ends(d) <= 20.0 and abs(d[1] - (b0 + b1) / 2) <= 6.0 for d in p):
        return None
    rows = vs if tall else hs

    def side(lo, hi):
        for v, sp in rows.items():
            if lo <= v <= hi:
                on = [(p_, q) for p_, q in sp if q > a0 and p_ < a1]
                if on:
                    f, t = min(p_ for p_, _q in on), max(q for _p, q in on)
                    if a0 + 0.8 <= f <= a0 + 2 * TUB_DECK_IN and a1 - 2 * TUB_DECK_IN <= t <= a1 - 0.8 and sum(q - p_ for p_, q in on) >= 0.8 * (t - f):
                        yield v, f, t
    for v, f, t in side(b0 + 1.0, b0 + TUB_DECK_IN):
        for w, g, u in side(b1 - TUB_DECK_IN, b1 - 1.0):
            if abs(f - g) <= 6.0 and abs(t - u) <= 6.0:
                return (v, min(f, g), w, max(t, u)) if tall else (min(f, g), v, max(t, u), w)
    return None


# ══════════════════════════════════════════════════════════════════════════
# rooms
# ══════════════════════════════════════════════════════════════════════════

#: what a printed room name may be made of: anything else on the line makes it a note
_NAME_WORDS = {"MAIN", "ROOM", "RM", "AREA", "SPACE", "INDOOR", "OUTDOOR", "PRIVATE", "PUBLIC", "COMMON", "BIKE", "BICYCLE", "PACKAGE", "PARKING",
               "GARAGE", "REFUSE", "RECYCLING", "METER", "SERVICE", "ELEVATOR", "EXIT", "ENTRY", "ENTRANCE", "TENANT", "HALLWAY", "PASSAGE",
               "PASSAGEWAY", "EGRESS", "FIRE", "RATED", "COMPACTOR", "TRASH", "DWELLING", "OPEN", "BOILER", "PUMP", "WATER", "GAS", "ROOF", "TERRACE", "LOT", "&", "/",
               "MASTER", "PRIMARY", "GUEST", "FACILITY", "SUITE", "CL", "CLO", "CLOS", "WALK-IN", "TEL", "DATA", "MACHINE", "CHUTE", "DECK", "STORE"}
#: names that need a second word: alone each is a machine, a trade or a word of a note
_ROOM_OF = {"ROOM", "RM", "CLOSET", "CL", "CLO", "SPACE", "AREA", "LOUNGE"}
_NOT_ALONE = {"POWDER", "PUMP", "COMPACTOR", "TELECOM", "JANITOR", "JANITOR'S", "AMENITY", "ELECTRICAL"}


def clean_name(text: Any) -> str:
    """A printed name without its area and its room number ("CORRIDOR 101", "LOBBY 1", "BATHROOM 38 SF")."""
    t = re.sub(r"\s+\d+\s?SF$", "", str(text or "").upper()).strip(" .,:-")
    t = re.sub(r"\s+#?\d{1,4}[A-Z]?$", "", t).strip(" .,:-")
    t = re.sub(r"(?:\s+(?:AND|OR|OF|THE|TO|FOR|WITH|&))+$", "", t).strip(" .,:-&")            # the first line of a longer note
    return re.sub(r"\b(STAIRS?|CORRIDOR|ELEVATOR|ELEV|LOBBY)\.?\s+[\"'(]?[A-H][\"')]?$", r"\1", t)


def is_room_name(name: str) -> bool:
    from lib.plan_sleeves import ROOM_WORDS
    words = [w for w in (v.strip(".,") for v in re.split(r"[\s/&]+", name.upper().strip(" .,:-"))) if w]
    if len(words) == 1 and words[0] in _NOT_ALONE:
        return False
    known = {str(w).upper() for w in ROOM_WORDS}
    return bool(words) and all(w in known or w in _NAME_WORDS for w in words) and any(w in known and (w not in _NOT_ALONE or _ROOM_OF & set(words)) or EXIT_NAME.search(w) or w in ("GARAGE", "PARKING") for w in words) \
        and words[0] not in ("APT", "UNIT")


def names_seen(S: np.ndarray, x: float, y: float, labels: Sequence[dict], ppi: float) -> List[str]:
    """The printed room names with nothing drawn between them and the point, the nearest first. Never an apartment letter. A small room's name is
    often printed outside its door, and a note may use a room's word: so where several different names are seen near one another, none of
    them is taken to be the room (room_of)."""
    got: List[Tuple[float, str]] = []
    named = [(clean_name(l.get("text")), l["x"], l["y"]) for l in labels]
    for l in labels:
        name = clean_name(l.get("text"))
        if not is_room_name(name):
            continue
        if any(len(o) > len(name) and set(name.split()) <= set(o.split()) and abs(oy - l["y"]) <= 3 and abs(ox - l["x"]) <= 12.0 * len(o) and is_room_name(o) for o, ox, oy in named):
            continue                                               # "STORAGE" of the printed "REFUSE STORAGE" is no second room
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


def part_of_sheet(x: float, y: float, size: Optional[Sequence[float]]) -> str:
    """"upper left", "middle", ... : the third of the sheet the point is in, as it lies in front of a person."""
    if not size or not size[0] or not size[1]:
        return ""
    row = ("upper", "", "lower")[min(2, max(0, int(3 * y / size[1])))]
    col = ("left", "middle", "right")[min(2, max(0, int(3 * x / size[0])))]
    return f"{row} {col}".strip()


def _words(names: Sequence[str]) -> str:
    names = [n for n in names if not any(o != n and set(n.split()) <= set(o.split()) for o in names)]
    q = [f'"{n.lower()}"' for n in names[:2]]
    return f"near the word{'s' if len(q) > 1 or ' ' in (names or [''])[0] else ''} {' and '.join(q)} on the plan" if q else ""


# ══════════════════════════════════════════════════════════════════════════
# pipes
# ══════════════════════════════════════════════════════════════════════════

#: what a note that only names pipes, sizes and a direction is made of. "FROM", "RISER", "DROP" and the like say something else
_NOTE_PIPES = {"CW", "HW", "HWR", "HWC", "DCW", "DHW", "DHWR", "RHW", "S", "SAN", "SANITARY", "SOIL", "W", "WASTE", "V", "VENT", "ST", "SD", "STORM", "RD",
               "G", "GAS", "PIPE", "PIPES", "WATER", "COLD", "HOT", "&", "AND"}
_NOTE_UP, _NOTE_DOWN = {"UP", "RISE", "RISES"}, {"DN", "DOWN"}
#: a fixture's own mark beside a pipe ("BT-1", "LAV-1") says nothing about the pipe
_NOTE_MARKS = {"BT", "KS", "WC", "LAV", "FD", "DHWS", "GPM", "MBH", "SQFT", "SEE"}
_NOTE_SIZE = re.compile(r"^\d+(?:[-.]?\d*/?\d*)?[\"\u201d\u2033']*$")


def note_way(note: Any) -> str:
    """"up", "down" (also "up and down") for a note made only of pipe names, sizes and UP or DN; "" for every other note."""
    t = re.sub(r"\([^)]*\)", " ", str(note or "").upper()).replace("&", " & ")
    words = [w for w in re.split(r"[\s,/]+", re.sub(r"(\d)\s*/\s*(\d)", r"\1.\2", t).replace("/", " ")) if w.strip(".")]
    words = [w.strip(".") for w in words]
    if not words or not all(w in _NOTE_PIPES or w in _NOTE_UP or w in _NOTE_DOWN or _NOTE_SIZE.match(w) for w in words):
        return ""
    return "down" if any(w in _NOTE_DOWN for w in words) else "up" if any(w in _NOTE_UP for w in words) else ""


#: one note for one pipe that goes both ways (the reader takes "&" for an 8 now and then)
_BOTH = re.compile(r"\b(?:UP|RISES?)\s*(?:&|8|\+|/|AND)\s*(?:DN|DOWN)\b|\b(?:DN|DOWN)\s*(?:&|8|\+|/|AND)\s*(?:UP|RISES?)\b")


def ocr_said(row: dict) -> List[str]:
    """The direction words read from the picture of this pipe's note, as they stand there: ["UP", "DN"]."""
    note = row.get("note_ocr")
    if row.get("_sign") == "down" and ocr_way(row) == "down" and ocr_way(dict(row, _sign=None)) != "down":
        return ["DN"]
    text = " ".join(str(t or "").upper() for t in (note.values() if isinstance(note, dict) else [note] if note else ()))
    return ["UP"] * any(w in _NOTE_UP for w in re.findall(r"[A-Z]+", text)) + ["DN"] * any(w in _NOTE_DOWN for w in re.findall(r"[A-Z]+", text))


def ocr_way(row: dict) -> str:
    """"up", "down" (also UP & DN) or "unclear" from a note that is drawn, not lettered, and was read from its picture (`note_ocr`: the text left and right of the pipe).
    Sizes and stray marks are read badly there, UP and DN are not: only a side that holds one of them counts, and only when it holds no other
    word (FROM, TO, RISER, VTR ...). A side that holds both, not joined by "&", and two sides that disagree may be two pipes' notes: which word
    is this pipe's is not told ("unclear")."""
    note = row.get("note_ocr")
    got = set()
    for t in (note.values() if isinstance(note, dict) else [note] if note else ()):
        plain = re.sub(r"\([^)]*\)", " ", str(t or "").upper())
        words = re.findall(r"[A-Z]+", plain)
        up, down = any(w in _NOTE_UP for w in words), any(w in _NOTE_DOWN for w in words)
        if not up and not down:
            continue
        if any(w not in _NOTE_PIPES | _NOTE_UP | _NOTE_DOWN and (len(w) > 2 or w in ("TO", "FR", "BE")) and w not in _NOTE_MARKS for w in words):
            return ""
        got.add("unclear" if up and down and not _BOTH.search(plain) else "down" if down else "up")
    if len(got) > 1 or "unclear" in got:
        return "down" if row.get("_sign") == "down" else "unclear"  # both words stand there, and the circle is the set's own sign for a pipe going down
    if got == {"up"} and row.get("_below"):                        # the same tag stands on a lower floor: a DN beside this UP was not read
        return ""
    return got.pop() if len(got) == 1 else ""


def _from_picture(row: dict) -> bool:
    """The pipe has no lettered note, and the picture of its note was read."""
    return not notes_of([row]) and bool(ocr_way(row))


def notes_of(rows: Sequence[dict]) -> List[str]:
    return list(dict.fromkeys(str(t).strip() for r in rows for t in (r.get("note_lines") or []) if str(t).strip()))


def way(rows: Sequence[dict]) -> str:
    """What the notes of these pipes plainly say: "up" (all of them, from this floor), "down" (all of them, through it), "some" (at least
    one of them down through it), "unclear" (UP and DN were both read, and which one belongs to a pipe was not told), "" when they say neither plainly or were not read."""
    got = [note_way(t) for t in notes_of(rows)] + [ocr_way(r) for r in rows if _from_picture(r)]
    if got and all(g == "down" for g in got):
        return "down"
    if "down" in got:
        return "some"
    if "unclear" in got:
        return "unclear"
    return "up" if got and all(g == "up" for g in got) else ""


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


def read_group(S: np.ndarray, ink: Any, rows: Sequence[dict], labels: Sequence[dict], ppi: float, solid: Sequence[np.ndarray] = (),
               small: Optional[np.ndarray] = None) -> Dict[str, Any]:
    """Where one group of pipes stands. {"where": "in" | "open" | "unknown", "kind": "door" | "tub" | "corridor" | "stair" | "passage" | "room", ...};
    "unsure": the pipes nothing could be said of. `ink`: all the sheet's lines, or a function that gives them (most groups never need them)."""
    from lib.plan_clash import point_in_poly
    whole = S
    walls = {id(r): None if in_solid(solid, *r["_xy"]) else in_wall(S, *r["_xy"], ppi) or False for r in rows}
    for r in rows:                                                 # the leaf of an open door beside a wall is no face of a wall
        w = walls[id(r)]
        if w and w["long_in"] <= DOOR_IN[1]:
            near_doors = clash_doors(S, ink() if callable(ink) else ink, *r["_xy"], ppi)
            if near_doors:
                walls[id(r)] = in_wall(without_doors(S, near_doors, ppi), *r["_xy"], ppi) or False
    alone = {id(r) for r in rows if walls[id(r)] and walls[id(r)]["long_in"] <= ALONE_IN and stands_alone(whole, *r["_xy"], ppi)}
    proof = {k: w is not False for k, w in walls.items()}
    # two lines no longer than a tub may be its rim
    short = [r for r in rows if walls[id(r)] and walls[id(r)]["long_in"] <= TUB_LONG_IN[1]]
    pts = [r["_xy"] for r in rows]
    c = (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))
    out: Dict[str, Any] = {"rows": list(rows), "centre": c, "way": way(rows), "unsure": [], "ppi": ppi}
    walled = {"where": "wall", "gap_in": 0.0, "clear_in": 0.0}
    look = [r for r in rows if not proof[id(r)]] + short
    tub = next((t for t in (tub_at(whole, *p, ppi, small) for p in _one_per_foot([r["_xy"] for r in look], ppi)) if t), None)
    in_tub = [r for r in (look if tub and tub.get("straight") else rows) if tub and point_in_poly(r["_xy"], [tuple(q) for q in tub["outline"]])
              and (tub.get("straight") or not proof[id(r)])]
    proof = {k: v and not any(id(r) == k for r in in_tub) for k, v in proof.items()}
    boxed = [r for r in rows if proof[id(r)] and id(r) in alone]
    if all(proof.values()):
        out.update(where="unknown" if boxed else "in", places=[dict(walled, where="unknown") if any(r is q for q in boxed) else walled for r in rows], unsure=boxed)
        return out
    loose = [r for r in rows if not proof[id(r)]]
    # most pipes stand in a wall: doors and tubs are looked for only round the others
    doors = clash_doors(S, ink() if callable(ink) else ink, *loose[0]["_xy"], ppi)
    S = without_doors(S, doors, ppi) if doors else S
    shafts = [(l["x"], l["y"]) for l in labels if re.fullmatch(r"(?:\w+ )?(?:SHAFT|CHASE)", clean_name(l.get("text")))]
    lifts = [(l["x"], l["y"]) for l in labels if re.fullmatch(r"(?:\w+ )?(?:ELEVATORS?|ELEV|LIFT|HOISTWAY)(?: (?:SHAFT|HOISTWAY|PIT|CAR|[A-Z]))?", clean_name(l.get("text")))
             and not re.search(r"MACHINE|LOBBY|VEST", clean_name(l.get("text")))]
    pl = [(r, dict(walled, where="unknown" if id(r) in alone else "wall") if proof[id(r)] else place_of_pipe(S, *r["_xy"], ppi, solid, doors, shafts, lifts)) for r in rows]
    for r, p in pl:                                                # a tub nobody could make out and a small shaft with walls round it look alike
        if p["where"] == "chase" and p.get("by") == "walls" and tub_at(whole, *r["_xy"], ppi, size_only=True):
            p["where"] = "unknown"
    out["places"] = [p for _r, p in pl]
    if in_tub and 2 * len(in_tub) >= len(rows):
        out.update(where="open", kind="tub", open_rows=in_tub, outline=tub["outline"])
        out["names"] = names_seen(S, *c, labels, ppi)
        out["unsure"] = [r for r, p in pl if p["where"] == "unknown" and r not in in_tub]
        return out
    opened = [r for r, p in pl if p["where"] == "open"]
    out["unsure"] = [r for r, p in pl if p["where"] == "unknown"]
    if not opened:
        out["where"] = "unknown" if out["unsure"] else "in"
        return out
    clear = {id(r): p["clear_in"] for r, p in pl}
    lifted = [r for r, p in pl if p.get("lift")]
    if lifted:
        out.update(where="open", open_rows=lifted, names=["ELEVATOR"], kind="elevator", clear_in=min(clear[id(r)] for r in lifted), unsure=out["unsure"] + [r for r in opened if not any(r is q for q in lifted)])
        return out
    mid = sorted(opened, key=lambda r: math.dist(r["_xy"], c))[0]
    names = None
    under = next((p["floor"] for r, p in pl if r is mid and p.get("floor")), None)
    if under:
        got = floor_lines(S, *mid["_xy"], ppi)
        S = got["rest"] if got else S
    shut = np.vstack([S] + [np.array([[*d["hinge"], *d["shut"]]]) for d in doors])
    names = names_seen(shut, *mid["_xy"], labels, ppi)
    if len(names) == 1 and re.fullmatch(r"SHAFT|CHASE|DUCT|ELEVATORS?", names[0]) or len(opened) < len(out["unsure"]):
        out["where"] = "unknown"                                   # a name says it is no floor, or only a few of the group stand clear
        out["unsure"] = out["unsure"] + opened
        return out
    out.update(where="open", open_rows=opened, names=names, floor=under)
    out["clear_in"] = min(clear[id(r)] for r in opened)
    # a name is not read through an open doorway: every door near the pipe is shut first
    hits = [(r, at_door(doors, *r["_xy"], ppi)) for r in opened]
    hits = [(r, h) for r, h in hits if h]
    order = {"swing": 0, "opening": 1, "front": 2, "beside": 3}
    if len(names) == 1 and EXIT_NAME.search(names[0]):
        out["room"] = names[0]
    if under and not under["both_ways"] and TREAD_IN[0] <= under["pitch_in"] <= TREAD_IN[1]:
        out["kind"] = "stair"
        return out
    if hits:
        r, h = min(hits, key=lambda q: (order[q[1]["how"]], q[1]["beside_in"], q[1].get("front_in", 0.0)))
        out.update(kind="door", door=h, door_rows=[q for q, _h in hits], door_all=len(opened) == sum(q["how"] == h["how"] for _r, q in hits), stair=not names and sees_stair(S, *mid["_xy"], ppi))
        return out
    sealed = next(p.get("closed_sf") for r, p in pl if r is mid) is not None
    psg = None if sealed else passage_at(S, *mid["_xy"], ppi)
    if psg:
        out["passage"] = psg
    if out.get("room"):
        out["kind"] = "corridor"
    elif psg and (psg["width_in"] <= PASSAGE_NARROW_IN or psg["long_in"] >= HALL_LONG_IN and not names):
        out["kind"] = "passage"
        out["stair"] = not names and sees_stair(S, *mid["_xy"], ppi)
    else:
        out["kind"] = "room"
        w = [against_wall(S, *r["_xy"], ppi) for r in opened]
        out["beside_in"] = max(w) if all(v is not None for v in w) else None
        out["stair"] = (not names or any(re.search(r"\bSTAIRS?\b", n) for n in names)) and sees_stair(S, *mid["_xy"], ppi)
    return out


def _ft(v: float) -> str:
    n = int(round(v))
    f, i = divmod(n, 12)
    return f"{i} in" if not f else f"{f} ft {i} in" if i else f"{f} ft"


def _n(n: int, one: str = "pipe") -> str:
    return f"{n} {one}" if n == 1 else f"{n} {one}s"


def _tags(rows: Sequence[dict]) -> str:
    return ", ".join(dict.fromkeys(str(r["tag_id"]) for r in rows if r.get("tag_id")))


#: a pipe line that meets a circle shows a turn only when it goes on for this much (in)
TURN_LONG_IN = 12.0
#: the room a pipe line leaves for its own letters ("- CW -"), at most (in)
LETTERS_IN = 18.0
#: two pieces of one line meet within this many points
JOINED_PT = 0.6


def _quote(notes: Sequence[str]) -> str:
    return ", ".join(f'"{t}"' for t in notes[:4]) + (" and more" if len(notes) > 4 else "")


def _way_words(w: str, n: int, notes: Sequence[str], picture: Sequence[str] = (), turned: bool = False) -> str:
    """The note in its own words, and only what a plain UP or DN says. `picture`: UP and DN read from the picture of drawn notes. `turned`: every one
    of the pipes is met by a pipe drawn sideways."""
    if notes:
        says = ("The note says " if len(notes) == 1 else "The notes say ") + _quote(notes)
    else:
        says = f"The note{'' if n == 1 else 's'} read{'s' if n == 1 else ''} " + _names(picture) if picture else ""
    it, they = ("it", "the pipe goes") if n == 1 else ("they", "the pipes go")
    if w == "up" and turned:
        return f"{says}, and {'a pipe drawn sideways meets it' if n == 1 else 'pipes drawn sideways meet them'}: {they} up from here, with no hole in this floor. Check on site that {it} turn{'s' if n == 1 else ''} at the ceiling, not at the floor."
    if w == "up":
        return f"{says}: {they} up from here, so {it} may turn at the ceiling. Check on site that nothing stands in the way."
    if w == "unclear":
        return f"UP and DN were both read near {'this pipe' if n == 1 else 'these pipes'}; which one belongs to {'it' if n == 1 else 'each'} could not be told. Check on site."
    if w == "down" and (any(_BOTH.search(str(t).upper()) for t in notes) if notes else "UP" in picture):
        return f"{says}: {they} up and down through this floor. Ask the engineer and the architect where the wall round {'it' if n == 1 else 'them'} is."
    if w == "down":
        return f"{says}: {they} down through this floor. Ask the engineer and the architect where the wall round {'it' if n == 1 else 'them'} is."
    if w == "some" and n == 1:                                     # one note for the two ends of a pipe that moves over
        return f"{says}, for more than one pipe: this pipe may be the one that goes down through this floor. Ask the engineer and the architect where the wall round it is."
    if w == "some":
        return f"{says}: at least one pipe of this group goes down through this floor. Ask the engineer and the architect where the wall round it is."
    if says:
        return f"{says}. That does not say plainly whether {it} turn{'s' if n == 1 else ''} at the ceiling. Check on site."
    return f"Whether {it} turn{'s' if n == 1 else ''} at the ceiling could not be read from the sheet. Check on site."


def _sheet_of(p: dict) -> str:
    return M._no(p.get("sheet_number") or p.get("sheet_title") or "the plumbing plan")


def _count(grp: Sequence[dict]) -> Tuple[int, int]:
    """The fewest and the most pipes of one place on one floor: the sheets of one floor (water, drains) together."""
    by: Dict[Any, int] = defaultdict(int)
    for f in grp:
        by[tuple(f["sheet"].get("floors") or ()) or id(f)] += len(f["g"]["open_rows"])
    return min(by.values()), max(by.values())


def _pipes(lo: int, hi: int) -> str:
    return _n(hi) if lo == hi else f"{lo} to {hi} pipes"


def _floors_of(grp: Sequence[dict]) -> List[str]:
    return list(dict.fromkeys(fl for f in grp for fl in f["sheet"].get("floors") or []))


def exit_names(names: Sequence[str]) -> List[str]:
    return [v for v in names or [] if EXIT_NAME.search(v) or re.search(r"\bSTAIRS?\b", v)]


def pipe_item(grp: Sequence[Dict[str, Any]], track: Any) -> dict:
    """One place of the list, over every sheet and floor it is drawn on: pipes in a doorway, a corridor, a passage, on a stair, in a
    bathtub, or in the open near a corridor's or lobby's name."""
    f = max(grp, key=lambda q: len(q["g"]["open_rows"]))           # the picture and the measures are this one's
    g, page = f["g"], f["sheet"]["page"]
    lo, n = _count(grp)
    # the pipes this place is about: a neighbour of the same group that stands in a wall has a note of its own, which says nothing of these
    every = [r for q in grp for r in q["g"]["open_rows"]]
    tags, notes, going = _tags(every), notes_of(every), way(every)
    picture = sorted({w for r in every if _from_picture(r) for w in ocr_said(r)}, reverse=True)      # UP before DN
    turned = all(r.get("_turned") for q in grp for r in q["g"]["open_rows"])
    # a pipe that only goes up from here does not come through this floor
    up = going == "up"
    sheets = list(dict.fromkeys(_sheet_of(q["sheet"]["page"]) for q in grp))
    room = g["room"].lower() if g.get("room") else None
    by = _words(g.get("names") or [])
    by = ", " + by if by else ""
    word = _pipes(lo, n)
    detail: List[Tuple[str, str]] = []
    hits: List[Any] = []
    psg = g.get("passage")
    long_ = bool(psg and psg["long_in"] >= HALL_LONG_IN and not g.get("names"))
    part = part_of_sheet(*g["centre"], f["sheet"].get("size"))
    exit_ = bool(room or exit_names(g.get("names")) or g.get("stair") or g["kind"] == "stair" or long_)
    rank = M.EXIT if exit_ else M.FIXTURE                          # a door or passage inside an apartment comes after the way out
    spot = f"{'away from the walls' if up else 'on the open floor'}, with no wall or shaft found around {'it' if n == 1 else 'them'}"
    if g["kind"] == "door":
        h = g["door"]
        d = h["door"]
        near = len(g["door_rows"])
        where = {"swing": "in the swing of a door", "opening": "in a door opening", "front": "right in front of a door opening", "beside": "right beside a door opening"}[h["how"]]
        if h["how"] != "beside" and not all(q["g"].get("door_all", True) for q in grp):
            where += " or beside it"                              # one of a row stands there, not every one
        title = f"{word} drawn {where}"
        place = f"In the {room}, at a door" if room else "At a door" + (" in sight of a stair" if g.get("stair") else "") + by
        if h["how"] == "beside":
            detail.append(("From the door opening", f"about {max(1, round(h['beside_in']))} in"))
        if h["how"] == "front":
            detail.append(("From the line of the door", f"about {round(h['front_in'])} in out"))
        if near < len(g["open_rows"]):
            detail.append(("At the door", _n(near)))
        detail.append(("Door drawn", f"about {round(d['leaf_in'])} in wide"))
        hits = [[d["hinge"], d["open"], d["shut"]]]
    elif g["kind"] == "tub":
        title, place, rank = f"{word} drawn in a bathtub", "In a bathtub" + by, M.FIXTURE
        hits = [g["outline"]]
        spot = f"inside the outline of a bathtub, with no wall found around {'it' if n == 1 else 'them'}"
    elif g["kind"] == "stair":
        title, place = f"{word} drawn on stair treads or stripes", (f"In the {room}" if room else "On lines spaced like stair treads" + by)
        spot = f"on a row of lines about {round(g['floor']['pitch_in'])} in apart, as stair treads or ramp stripes are drawn, in no wall or shaft"
    elif g["kind"] == "elevator":
        title, place, rank = f"{word} drawn in the elevator shaft", "In the elevator shaft", M.EXIT
        spot = "in the space the plan names as the elevator, where no pipe may stand"
    elif g["kind"] == "corridor":
        title, place = f"{word} drawn in the open in the {room}", f"In the {room}"
    elif g["kind"] == "passage":
        title, place = f"{word} drawn in a passage {_ft(psg['width_in'])} wide", "In a passage" + (" in sight of a stair" if g.get("stair") else "") + by
        if long_:
            detail.append(("Passage length", f"at least {_ft(psg['long_in'])}"))
    elif g.get("stair"):
        title, place = f"{word} drawn in the open by a stair", "In sight of a flight of stairs" + by
    else:
        nowhere = f"{part.capitalize()} of sheet {_sheet_of(page)}, where the app could not tell the room" if part else "Where the app could not tell the room"
        title, place = f"{word} drawn in the open", by.lstrip(", ").capitalize() or nowhere
        if not exit_:
            rank = M.OTHER if g.get("names") else M.FIXTURE        # without a name it may be the way out as well as a room
        if g.get("beside_in") is not None:
            at = f"{max(1, round(g['beside_in']))} in from a wall"
            place += f", about {at}"
            spot = f"about {at}, outside it, with no shaft found around {'it' if n == 1 else 'them'}"
    if part and not room and not by and " of sheet " not in place:
        place += f", {part} of sheet {_sheet_of(page)}"            # a door or a tub without a room name: where on the sheet to look
    if psg:
        detail.append(("Passage width", _ft(psg["width_in"])))
    if g["kind"] != "tub":
        detail.append(("Nearest line of the plan", f"{round(g['clear_in'])} in from the middle of the nearest pipe"))
    if g["kind"] in ("door", "passage", "stair", "room") and not g.get("names"):
        detail.append(("Room name", "the app could not tell it: check whether this is the way out"))
    detail.append(("What the pipe note says", " / ".join(notes) or (_names(picture) + " (read from the picture of the drawing)" if picture else "not read")))
    named = tags
    if not tags:
        detail.append(("Pipe tag", "could not be read"))
    elif any(not r.get("tag_id") for q in grp for r in q["g"]["open_rows"]):
        k = max(sum(1 for r in q["g"]["open_rows"] if not r.get("tag_id")) for q in grp)
        detail.append(("Pipe tag", f"of {_n(k)} here could not be read" if k else "could not be read on one of the floors"))
        if k:                                                      # "these pipes (S-1)" of two pipes would call the other one S-1 too
            named = f"{tags}, and {'a tag' if k == 1 else f'{k} tags'} that could not be read"
    if len(grp) > 1:
        detail.append(("Picture", _sheet_of(page)))
    story = [f"{_names(sheets)} draw{'s' if len(sheets) == 1 else ''} {'this pipe' if n == 1 else 'these pipes'}{' (' + named + ')' if tags else ''} {spot}.",
             _way_words(going, n, notes, picture, turned)]
    it = M.item(kind=KIND_PIPES, key=(page.get("page_id"), round(g["centre"][0] / 12), round(g["centre"][1] / 12)), track=track, floors=_floors_of(grp),
                  sheets=sheets, tag=tags or None, title=title, place=place, story=story,
                  status=M.FLAG if going in ("down", "some") and way([dict(r, note_ocr=None) for r in every]) in ("down", "some") else M.SITE, rank=rank,
                  crop=M.picture(page["page_id"], _sheet_of(page), *g["centre"],
                                 marks=[[*r["_xy"], max(6.0, 1.6 * float(r.get("stack_radius_pt") or 3.0))] for r in g["open_rows"]], hits=hits),
                  detail=detail)
    # the same pipes on the architect's plan: the comparison with the concrete marks them there
    on_arch = [[str(r["arch_page_id"]), round(float(r["at_arch"][0]), 1), round(float(r["at_arch"][1]), 1), round(float(r.get("stack_radius_pt") or 3.0), 1)]
               for q in grp for r in q["g"]["open_rows"] if r.get("at_arch") and r.get("arch_page_id")]
    if on_arch:
        it["at_arch"] = on_arch
    return dict(it, goes_up=True) if up else it


# ══════════════════════════════════════════════════════════════════════════
# concrete in a passage
# ══════════════════════════════════════════════════════════════════════════

def _spans(P: np.ndarray, u: float) -> List[Tuple[float, float]]:
    """Where the outline (corners in a frame) is on the line at `u`: [(from, to)] across it."""
    a, b = P, np.roll(P, -1, axis=0)
    cut_ = (a[:, 0] > u) != (b[:, 0] > u)
    v = np.sort(a[cut_, 1] + (u - a[cut_, 0]) / (b[cut_, 0] - a[cut_, 0]) * (b[cut_, 1] - a[cut_, 1]))
    return [(float(v[i]), float(v[i + 1])) for i in range(0, len(v) - 1, 2)]


#: an opening in a wall (a door, an elevator's doors, a niche) no deeper and no wider than this: the wall's face is carried on across it
RECESS_IN, RECESS_WIDE_IN = 18.0, 144.0


def _carried(a: np.ndarray, b: np.ndarray, level: np.ndarray, u: float, cell: Tuple[float, float]) -> Tuple[float, float]:
    """The two sides of a passage at `u`, from wall face to wall face: where the line met there is the back of a recess (a door set back in its wall),
    the wall's own face, drawn on both sides of the recess, is carried on across it."""
    lo, hi = cell
    A = np.minimum(a[level, 0], b[level, 0])
    B = np.maximum(a[level, 0], b[level, 0])
    v = (a[level, 1] + b[level, 1]) / 2
    long_ = B - A >= 6.0
    A, B, v = A[long_], B[long_], v[long_]

    def face(at: float, way: float) -> float:
        best = at
        deep = (v - at) * way
        for f in np.unique(np.round(v[(deep > 0.5) & (deep <= RECESS_IN)], 1)):
            same = np.abs(v - f) <= 0.5
            left, right = B[same & (B <= u + 0.5)], A[same & (A >= u - 0.5)]
            if len(left) and len(right) and right.min() - left.max() <= RECESS_WIDE_IN and (f - best) * way > 0:
                best = float(f)
        return best
    lo2, hi2 = face(lo, 1.0), face(hi, -1.0)
    return (lo2, hi2) if hi2 - lo2 >= PASSAGE_MIN_IN else cell


def narrowing(S: np.ndarray, poly: Sequence[Sequence[float]], ppi: float, others: Sequence[Sequence[Sequence[float]]] = ()) -> Optional[Dict[str, Any]]:
    """What a structural outline takes from the passage it stands in or reaches into. The passage is cut across every 2 in along the
    outline: from line to line of the plan is the width the plan draws; what the outline and every other structural outline leave of it, in
    one piece, is the width left. {"drawn_in", "left_in", "takes_in", "from", "to" (the ends of the clear width left), "mid", "deg",
    "how": "side" | "free" (stands clear of both sides) | "shut" (nothing passes), "with": other outlines that take part}, or {"how": "wide", "mid"}
    (enough is left of a wide space) or {"how": "small", "mid"} (it takes less than WIDTH_MIN_IN) or {"how": "agreed"} (the plan too draws a wall across), or None: no passage could be measured there."""
    P = np.array(poly, dtype=float)
    if len(P) < 3:
        return None
    lo, hi = P.min(0), P.max(0)
    mid = (lo + hi) / 2
    big = float((hi - lo).max()) / 2
    near = _near(S, *mid, big + (LOBBY_MAX_IN + 240.0) * ppi)
    if not len(near):
        return None
    round_ = [np.array(o, dtype=float) for o in others if len(o) >= 3]
    round_ = [(k, o) for k, o in enumerate(round_) if not (o.min(0) > hi + LOBBY_MAX_IN * ppi).any() and not (o.max(0) < lo - LOBBY_MAX_IN * ppi).any()]
    found: List[Dict[str, Any]] = []
    verdict = None
    for along in _bases(_near(near, *mid, big + 100.0 * ppi), 24.0, ppi, 4):
        c, s = math.cos(math.radians(along)), math.sin(math.radians(along))
        fr = lambda q: np.stack([((q[:, 0] - mid[0]) * c + (q[:, 1] - mid[1]) * s) / ppi, (-(q[:, 0] - mid[0]) * s + (q[:, 1] - mid[1]) * c) / ppi], 1)
        back = lambda u, v: (float(mid[0] + (u * c - v * s) * ppi), float(mid[1] + (u * s + v * c) * ppi))
        F = fr(P)
        rest = [(k, fr(o)) for k, o in round_]
        a, b = fr(near[:, :2]), fr(near[:, 2:])
        u0, u1 = float(F[:, 0].min()), float(F[:, 0].max())
        k_ = max(3, min(60, int((u1 - u0) / 2.0)))
        cuts = []
        du = b[:, 0] - a[:, 0]
        level = np.abs(b[:, 1] - a[:, 1]) <= math.tan(math.radians(8.0)) * np.abs(du)
        for z in range(k_):
            u = u0 + (z + 0.5) * (u1 - u0) / k_
            mine = _spans(F, u)
            on = (np.minimum(a[:, 0], b[:, 0]) <= u) & (np.maximum(a[:, 0], b[:, 0]) >= u) & (np.abs(du) > 1e-9)
            if not mine or on.sum() < 2:
                continue
            v = a[on, 1] + (u - a[on, 0]) / du[on] * (b[on, 1] - a[on, 1])
            o = np.argsort(v)
            v, lv = v[o], level[on][o]
            for p0, p1 in mine:
                for i in range(max(0, int(np.searchsorted(v, p0)) - 1), len(v) - 1):
                    if v[i] >= p1:
                        break
                    w = float(v[i + 1] - v[i])
                    if min(p1, v[i + 1]) - max(p0, v[i]) < WIDTH_SMALL_IN or not PASSAGE_MIN_IN <= w <= LOBBY_MAX_IN or not (lv[i] and lv[i + 1]):
                        continue
                    blocks, with_ = [(p0, p1)], []
                    for k, G in rest:
                        for q0, q1 in _spans(G, u):
                            if min(q1, v[i + 1]) - max(q0, v[i]) >= 1.0:
                                blocks.append((q0, q1))
                                with_.append(k)
                    cur, best = float(v[i]), (0.0, 0.0, 0.0)
                    for q0, q1 in sorted(blocks) + [(float(v[i + 1]), float(v[i + 1]))]:
                        if min(q0, v[i + 1]) - cur > best[0]:
                            best = (float(min(q0, v[i + 1]) - cur), cur, float(min(q0, v[i + 1])))
                        cur = max(cur, q1)
                    cuts.append({"u": u, "w": w, "cell": (float(v[i]), float(v[i + 1])), "left": best, "with": with_,
                                 "free": p0 - v[i] > WIDTH_MIN_IN and v[i + 1] - p1 > WIDTH_MIN_IN})
        tried: List[Tuple[float, float]] = []
        for q in sorted(cuts, key=lambda q: q["left"][0]):
            if any(abs(t[0] - q["cell"][0]) <= 1.0 and abs(t[1] - q["cell"][1]) <= 1.0 for t in tried):
                continue                                           # the same two sides, and they are no passage
            # seen on two cuts, so no stray line makes it; and it is a passage, here or just past the concrete
            if sum(abs(r["left"][0] - q["left"][0]) <= 2.0 and abs(r["w"] - q["w"]) <= 2.0 for r in cuts) < 2:
                continue
            tried.append(q["cell"])
            m = sum(q["cell"]) / 2
            psg = None
            for u in (q["u"], u0 - 15.0, u1 + 15.0):
                got = passage_at(near, *back(u, m), ppi, LOBBY_MAX_IN)
                if got and abs((got["deg"] - along + 90.0) % 180.0 - 90.0) <= 8.0 and (abs(got["width_in"] - q["w"]) <= 2.0 or u != q["u"] and got["width_in"] >= q["w"] - 2.0):
                    psg = got
                    break
            if psg is None:
                continue
            if q["left"][0] < PASSAGE_MIN_IN:                      # the plan's own wall may cross here as well
                cr = (np.abs(b[:, 0] - a[:, 0]) <= math.tan(math.radians(8.0)) * np.abs(b[:, 1] - a[:, 1])) & (a[:, 0] >= u0 - 8.0) & (a[:, 0] <= u1 + 8.0)
                run = float((np.minimum(np.maximum(a[cr, 1], b[cr, 1]), q["cell"][1]) - np.maximum(np.minimum(a[cr, 1], b[cr, 1]), q["cell"][0])).clip(0).sum())
                if run >= 0.8 * q["w"]:
                    verdict = verdict or {"how": "agreed"}
                    break
            left = q["left"][0]
            faces = _carried(a, b, level, q["u"], q["cell"])
            if faces != q["cell"]:                                 # measured from wall face to wall face, not from the back of a doorway
                f0, f1 = max(q["left"][1], faces[0]), min(q["left"][2], faces[1])
                wide = faces[1] - faces[0]
                if wide - max(0.0, f1 - f0) < WIDTH_SMALL_IN:
                    verdict = verdict or {"how": "small", "mid": back(q["u"], m)}
                    break
                q = dict(q, w=wide, cell=faces, left=(max(0.0, f1 - f0), f0, f1))
                left = q["left"][0]
            if q["w"] > PASSAGE_MAX_IN and left >= WIDE_LEFT_IN:
                verdict = verdict or {"how": "wide", "mid": back(q["u"], m)}
                break
            if q["w"] - left < WIDTH_MIN_IN and left >= TIGHT_IN:
                verdict = verdict or {"how": "small", "mid": back(q["u"], m)}
                break
            found.append({"drawn_in": q["w"], "left_in": left, "takes_in": q["w"] - left, "from": back(q["u"], q["left"][1]), "to": back(q["u"], q["left"][2]),
                          "mid": back(q["u"], m), "deg": along, "long_in": psg["long_in"], "with": sorted(set(q["with"])), "narrower": psg["width_in"] > q["w"] + WIDTH_MIN_IN,
                          "how": "shut" if left < 2.0 else "free" if q["free"] else "side"})
            break
    return min(found, key=lambda q: q["left_in"]) if found else verdict


def without_floor(S: np.ndarray, poly: np.ndarray, ppi: float) -> np.ndarray:
    """The lines without the tile, stripes or treads the outline stands on: looked for just outside each of its sides and at its corners."""
    lo, hi = poly.min(0), poly.max(0)
    mid, off = (lo + hi) / 2, 5.0 * ppi
    for x, y in ((lo[0] - off, mid[1]), (hi[0] + off, mid[1]), (mid[0], lo[1] - off), (mid[0], hi[1] + off),
                 (lo[0] - off, lo[1] - off), (hi[0] + off, lo[1] - off), (lo[0] - off, hi[1] + off), (hi[0] + off, hi[1] + off)):
        got = floor_lines(S, float(x), float(y), ppi, 3)
        if got:
            S = got["rest"]
    return without_hatch(S, float(mid[0]), float(mid[1]), ppi, float((hi - lo).max()) / 2.0 / ppi + HATCH_NEAR_IN)


def without_hatch(S: np.ndarray, x: float, y: float, ppi: float, reach_in: float) -> np.ndarray:
    """The lines without a pattern drawn on the slant: HATCH_LINES or more lines at one angle and one spacing, HATCH_IN apart, with nothing at that
    angle between them, that stand askew (over HATCH_ASKEW degrees) to the long lines there. Their ends follow the edges of the
    room, so unlike a stair's treads they are not alike in length. Walls are never such a row: their faces stand near and far by turns."""
    near = _near(S, x, y, reach_in * ppi)
    if len(near) < HATCH_LINES:
        return S
    L, ang = _lengths(near) / ppi, _angles(near)
    turn = np.radians(4.0 * ang)                                   # the plan's two square ways are one way at four times the angle
    straight = math.degrees(math.atan2(float((L * np.sin(turn)).sum()), float((L * np.cos(turn)).sum()))) / 4.0
    walls_ = _bases(near, 60.0, ppi, 3) or [straight]
    keep = np.ones(len(S), dtype=bool)
    all_ang = _angles(S)
    tried: List[float] = []
    for base in sorted({round(float(a)) % 180 for a in ang[L >= 8.0]}):
        if any(abs((base - t + 90.0) % 180.0 - 90.0) <= 2.0 for t in tried):
            continue
        par = (np.abs((ang - base + 90.0) % 180.0 - 90.0) <= 1.5) & (L >= 6.0)
        if par.sum() < HATCH_LINES:
            continue
        base = float(ang[par][np.argmax(L[par])])
        tried.append(base)
        fam = float(L[par].sum())
        rest = L[~par & (np.abs((ang - base) % 90.0 - 45.0) < 45.0 - HATCH_ASKEW)]
        if rest.sum() < 0.25 * fam and any(abs((base - w + 45.0) % 90.0 - 45.0) <= HATCH_ASKEW for w in walls_):
            continue                                               # nothing here runs another way: these are the walls themselves
        if not any(abs((base - w + 45.0) % 90.0 - 45.0) > HATCH_ASKEW for w in walls_ + [straight]):
            continue
        c, s = math.cos(math.radians(base)), math.sin(math.radians(base))
        off = lambda T: (-(T[:, 0] + T[:, 2] - 2 * x) * s + (T[:, 1] + T[:, 3] - 2 * y) * c) / 2.0 / ppi
        v = np.sort(off(near[par]))
        rows_: List[float] = []
        for q in v:
            if not rows_ or q - rows_[-1] > 1.0:
                rows_.append(float(q))
        r = np.array(rows_)
        if len(r) < HATCH_LINES:
            continue
        gap = np.diff(r)
        ok = (gap >= HATCH_IN[0]) & (gap <= HATCH_IN[1])
        take = np.zeros(len(r), dtype=bool)
        for i in range(len(gap) - HATCH_LINES + 2):
            g = gap[i:i + HATCH_LINES - 1]
            if ok[i:i + HATCH_LINES - 1].all() and np.ptp(g) <= max(1.0, 0.06 * float(g.mean())):
                take[i:i + HATCH_LINES] = True
        if not take.any():
            continue
        o = off(S)
        same = np.abs((all_ang - base + 90.0) % 180.0 - 90.0) <= 1.5
        inside = _near_mask(S, x, y, reach_in * ppi)
        for q in r[take]:
            keep &= ~(same & inside & (np.abs(o - q) <= 0.8))
    return S[keep]


def _near_mask(S: np.ndarray, x: float, y: float, reach: float) -> np.ndarray:
    return (np.minimum(S[:, 0], S[:, 2]) <= x + reach) & (np.maximum(S[:, 0], S[:, 2]) >= x - reach) & (np.minimum(S[:, 1], S[:, 3]) <= y + reach) & (np.maximum(S[:, 1], S[:, 3]) >= y - reach)


def stands_in_named(S: np.ndarray, poly: Sequence[Sequence[float]], labels: Sequence[dict], ppi: float) -> Optional[str]:
    """The corridor or lobby whose printed name is seen from inside the outline: a patch of it at least WIDTH_MIN_IN wide and deep stands on
    that room's floor. None when no such name is seen."""
    from lib.plan_clash import point_in_poly
    P = np.array(poly, dtype=float)
    lo, hi = P.min(0), P.max(0)
    names = [(clean_name(l.get("text")), l["x"], l["y"]) for l in labels]
    names = [q for q in names if is_room_name(q[0]) and EXIT_NAME.search(q[0]) and math.dist(q[1:], (lo + hi) / 2) <= REACH_IN * ppi]
    if not names:
        return None
    near = _near(S, *((lo + hi) / 2), (REACH_IN + float((hi - lo).max()) / ppi) * ppi)
    step = max(2.0, float((hi - lo).max()) / ppi / 24.0) * ppi
    pts = [(x, y) for x in np.arange(lo[0] + step / 2, hi[0], step) for y in np.arange(lo[1] + step / 2, hi[1], step) if point_in_poly((x, y), [tuple(q) for q in P])]
    for name, lx, ly in names:
        # from the name outwards: which of the outline's points does it see?
        if not pts:
            break
        q = np.array(pts)
        t, _j = cast(near, lx, ly, np.degrees(np.arctan2(q[:, 1] - ly, q[:, 0] - lx)))
        ok = q[t >= np.hypot(q[:, 0] - lx, q[:, 1] - ly) - 0.5 * ppi]
        if len(ok) >= 4 and (np.ptp(ok, axis=0) + step >= WIDTH_MIN_IN * ppi * 1.5).all():
            return name
    return None


def on_open_floor(S: np.ndarray, poly: Sequence[Sequence[float]], ppi: float) -> Optional[Tuple[float, float]]:
    """A place of the outline that stands on the floor: in no drawn wall and in nothing the plan draws there itself (a column's own box, a
    shaft, a closet no bigger than SMALL_SF). None when the plan draws a wall or a box wherever the outline is."""
    from lib.plan_clash import point_in_poly
    P = np.array(poly, dtype=float)
    lo, hi = P.min(0), P.max(0)
    ring = [tuple(q) for q in P]
    pts = [(float(lo[0] + (hi[0] - lo[0]) * i), float(lo[1] + (hi[1] - lo[1]) * j)) for i, j in ((0.5, 0.5), (0.1, 0.1), (0.9, 0.9), (0.1, 0.9), (0.9, 0.1))]
    pts = [p for p in pts if point_in_poly(p, ring)]
    near = _near(S, *((lo + hi) / 2), float((hi - lo).max()) / 2 + (WALL_ALONG_IN + 24.0) * ppi)
    close = _near(near, *((lo + hi) / 2), float((hi - lo).max()) / 2 + 60.0 * ppi)
    out = []
    for p in pts:
        t, _j = cast(close, *p, np.arange(36) * 10.0)
        if float((t[:18] + t[18:]).min()) <= (WALL_THICK_IN + 2.0) * ppi and in_wall(near, *p, ppi):
            continue                                               # between two lines, and they are a wall's
        shut = closed_space(near, *p, ppi, SMALL_SF) if np.isfinite(t).all() else None
        if shut is None or shut[0] > SMALL_SF:
            out.append(p)
            if len(out) == 2:                                      # one point just off a wall's face is the drawing's own play
                return out[0]
    return None


def in_door(doors: Sequence[dict], poly: Sequence[Sequence[float]], ppi: float) -> Optional[Dict[str, Any]]:
    """What an outline takes from a drawn door opening, from jamb to jamb: {"door", "drawn_in", "left_in" (the widest clear piece), "takes_in",
    "from", "to", "at"} of the door it takes the most from, or None. The opening is as deep as the wall it stands in."""
    P = np.array(poly, dtype=float)
    best = None
    for d in doors:
        hx, hy = d["hinge"]
        R = d["leaf_in"] * ppi
        ux, uy = (d["shut"][0] - hx) / R, (d["shut"][1] - hy) / R
        F = np.stack([-(P[:, 0] - hx) * uy + (P[:, 1] - hy) * ux, (P[:, 0] - hx) * ux + (P[:, 1] - hy) * uy], 1) / ppi
        for deep in DOOR_CUTS_IN:                                  # the wall stands on one side or the other of the leaf's hinge
            blocks = sorted((max(a, 0.0), min(b, d["leaf_in"])) for a, b in _spans(F, deep + 1e-6) if min(b, d["leaf_in"]) - max(a, 0.0) > 0)
            if not blocks:
                continue
            cur, piece = 0.0, (0.0, 0.0, 0.0)
            for a, b in blocks + [(d["leaf_in"], d["leaf_in"])]:
                piece = max(piece, (a - cur, cur, a))
                cur = max(cur, b)
            takes = d["leaf_in"] - piece[0]
            if takes >= WIDTH_SMALL_IN and (best is None or takes > best["takes_in"]):
                to = lambda u: (float(hx + ux * u * ppi), float(hy + uy * u * ppi))
                best = {"door": d, "drawn_in": float(d["leaf_in"]), "left_in": float(piece[0]), "takes_in": float(takes),
                        "past_both": bool(F[:, 1].min() < -3.0 and F[:, 1].max() > d["leaf_in"] + 3.0), "from": to(piece[1]), "to": to(piece[2]),
                        "mid": to(d["leaf_in"] / 2.0)}
    return best


def whole_opening(hit: Dict[str, Any], S: np.ndarray, ink: np.ndarray, poly: Sequence[Sequence[float]], ppi: float) -> Dict[str, Any]:
    """`hit` (in_door) measured in the whole opening and in its wall. Two leaves that shut against each other are ONE opening, from hinge to hinge:
    one leaf alone is half of it, and half of its width is not what is left. And the opening is as deep as the wall it stands in: "deep_in" is how far
    the outline would have to move to be out of it, 0 or less when it stands before or behind the wall; None when no wall is read at the jambs."""
    d = hit["door"]
    (hx, hy), (tx, ty) = d["hinge"], d["shut"]
    way = math.degrees(math.atan2(ty - hy, tx - hx))
    for q in clash_doors(S, ink, float(tx), float(ty), ppi):
        (ax, ay), (bx, by) = q["hinge"], q["shut"]
        turned = (math.degrees(math.atan2(by - ay, bx - ax)) - way) % 360.0
        off = math.degrees(math.atan2(ay - hy, ax - hx)) - way
        if math.dist((bx, by), (tx, ty)) <= PAIR_MEET_IN * ppi and abs(turned - 180.0) <= PAIR_DEG and abs((off + 180.0) % 360.0 - 180.0) <= PAIR_DEG:
            both = in_door([{**d, "shut": (ax, ay), "leaf_in": math.dist((hx, hy), (ax, ay)) / ppi, "leaves": 2}], poly, ppi)
            hit = both or hit
            break
    d = hit["door"]
    R = d["leaf_in"] * ppi
    ux, uy = (d["shut"][0] - hx) / R, (d["shut"][1] - hy) / R
    faces: List[Tuple[float, float]] = []
    for u in (-JAMB_IN, d["leaf_in"] + JAMB_IN):
        got = []
        for v in np.arange(-WALL_THICK_IN - 1.0, WALL_THICK_IN + 1.5, 1.0):
            w = in_wall(S, float(hx + (ux * u - uy * v) * ppi), float(hy + (uy * u + ux * v) * ppi), ppi)
            if w and abs((w["deg"] - math.degrees(math.atan2(uy, ux)) + 90.0) % 180.0 - 90.0) <= 10.0:
                got.append((float(v), w["thick_in"]))
        for run in ([got[k] for k in ks] for ks in _runs_of([v for v, _t in got])):
            if run[0][0] - 1.0 - HINGE_OFF_IN <= 0.0 <= run[-1][0] + 1.0 + HINGE_OFF_IN:
                mid, thick = (run[0][0] + run[-1][0]) / 2.0, max(t for _v, t in run)
                faces.append((mid - thick / 2.0, mid + thick / 2.0))
                break
    if not faces:
        return {**hit, "deep_in": None}
    P = np.array(poly, dtype=float)
    # only the part of the outline before the opening counts: a long wall may lie beside it too
    U, V = ((P[:, 0] - hx) * ux + (P[:, 1] - hy) * uy) / ppi, (-(P[:, 0] - hx) * uy + (P[:, 1] - hy) * ux) / ppi
    v = _between(U, V, 0.0, d["leaf_in"])
    if not len(v):
        return {**hit, "deep_in": None}
    return {**hit, "deep_in": float(min(v.max() - min(a for a, _b in faces), max(b for _a, b in faces) - v.min()))}


def _runs_of(vs: Sequence[float]) -> List[List[int]]:
    """The indexes of values one apart, run by run."""
    out: List[List[int]] = []
    for i, v in enumerate(vs):
        if out and v - vs[i - 1] <= 1.01:
            out[-1].append(i)
        else:
            out.append([i])
    return out


def _between(U: np.ndarray, V: np.ndarray, lo: float, hi: float) -> np.ndarray:
    """The V of an outline's corners with U in lo..hi, and of its sides where they pass lo and hi."""
    out = [float(b) for a, b in zip(U, V) if lo <= a <= hi]
    for a0, b0, a1, b1 in zip(U, V, np.roll(U, -1), np.roll(V, -1)):
        for c in (lo, hi):
            if (a0 - c) * (a1 - c) < 0:
                out.append(float(b0 + (b1 - b0) * (c - a0) / (a1 - a0)))
    return np.array(out)


def door_item(g: Sequence[Dict[str, Any]], track: Any, status: str, err_in: float, proven: bool) -> dict:
    """One door opening that structural outlines reach into, on every floor it is so."""
    f = min(g, key=lambda q: q["left_in"])
    page, p_no = f["sheet"]["page"], _sheet_of(f["sheet"]["page"])
    kinds = {"column" if "col" in str(r.get("element") or "") else "wall" for r in f["rows"]}
    what = kinds.pop() if len(kinds) == 1 else "column and a wall"
    left, drawn = _ft(f["left_in"]), _ft(f["drawn_in"])
    shut = f["left_in"] < WIDTH_SMALL_IN
    room = f"In a door of the {f['room'].lower()}" if f.get("room") else "In a door opening"
    tags = ", ".join(dict.fromkeys(str(r["tag"]) for r in f["rows"] if r.get("tag")))
    end = ("Ask the architect and the engineer which of the two has to move before pouring." if status == M.FLAG else
           f"The two sheets can be off by about {round(err_in)} in where they are laid over each other. Check on site." if proven else
           "The app could not fully prove how these two sheets line up, so measure the opening on site. Check on site.")
    c = f["at"]
    if f.get("behind"):
        # it stands before the wall or behind it: the opening keeps its width, and what the column takes is the floor at the door
        return M.item(kind=KIND_WIDTH, key=(page.get("page_id"), "door", round(f["mid"][0] / 12), round(f["mid"][1] / 12)), track=track, floors=[q["floor"] for q in g],
                      sheets=[(f["rows"][0].get("s_sheet") or {}).get("sheet_number"), f.get("arch_sheet"), p_no],
                      title=f"A {what} stand{'' if ' and ' in what else 's'} just behind a door opening", place=room.replace("In a door", "At a door"),
                      story=[f"The structural plan draws a {what} close behind this door opening, which is about {drawn} wide on {p_no}. It is not in the opening, but it covers about {_ft(f['takes_in'])} of it from behind.",
                             "See whether the door and the way through it still work. Check on site."],
                      status=M.SITE, rank=M.EXIT, crop=M.picture(page["page_id"], p_no, *c, member=f["poly"], members=f["more"], runs=[]),
                      detail=[(f"Door drawn on {p_no}", "about " + drawn), ("Structural " + what, tags or "no mark read"),
                              ("The sheets can be off by", f"about {round(err_in)} in" if math.isfinite(err_in) else "not known")])
    return M.item(kind=KIND_WIDTH, key=(page.get("page_id"), "door", round(f["mid"][0] / 12), round(f["mid"][1] / 12)), track=track, floors=[q["floor"] for q in g],
                  sheets=[(f["rows"][0].get("s_sheet") or {}).get("sheet_number"), f.get("arch_sheet"), p_no],
                  title=f"A {what} closes a door opening" if shut else f"A {what} narrows a door opening to about {left}", place=room,
                  story=[f"The structural plan draws a {what} in this door opening, which is about {drawn} wide on {p_no}: " + ("nothing of it is left." if shut else f"about {left} is left."), end],
                  status=status, rank=M.EXIT, crop=M.picture(page["page_id"], p_no, *c, member=f["poly"], members=f["more"], runs=[[f["from"], f["to"]]] if not shut else []),
                  detail=[(f"Door drawn on {p_no}", "about " + drawn), ("Width left", "none" if shut else "about " + left), ("Structural " + what, tags or "no mark read"),
                          ("The sheets can be off by", f"about {round(err_in)} in" if math.isfinite(err_in) else "not known")])


def width_item(f: Dict[str, Any], page: dict, track: Any, floors: Sequence[str], status: str, err_in: float, proven: bool = True) -> dict:
    p_no = _sheet_of(page)
    ref = f["row"].get("s_sheet") or {}
    s_no = ref.get("sheet_number")
    rows = [f["row"]] + [q["row"] for q in f.get("mates") or []]
    kinds = ["column" if "col" in str(r.get("element") or "") else "wall" for r in rows]
    what = kinds[0]
    many = len(rows) > 1
    whole = f"{len(rows)} {kinds[0]}s" if len(set(kinds)) == 1 else "Columns and walls"
    room = f["room"].lower()
    left, drawn = _ft(f["left_in"]), _ft(f["drawn_in"])
    if f["how"] == "shut":
        title = f"{whole} close the {room}" if many else f"A {what} closes the {room}"
        first = f"The structural plan draws {'these ' + whole if many else 'this ' + what} right across the {room}, {drawn} wide on {p_no}, and no opening there was read."
    elif many:
        title = f"{whole} narrow the {room} to about {left}"
        first = f"The structural plan draws {whole} here in the {room}: together they leave about {left} of the {drawn} drawn on {p_no}."
    elif f["how"] == "free":
        title = f"A {what} in the {room} leaves about {left}"
        first = f"The structural plan draws a {what} standing clear in the {room}: the wider side of it is about {left}, of {drawn} drawn on {p_no}."
    else:
        title = f"A {what} narrows the {room} to about {left}"
        first = f"The structural plan draws this {what} {_ft(f['takes_in'])} further into the {room} than {p_no} does: about {left} is left of {drawn}."
    story = [first,
             ("Ask the architect and the engineer whether this width is enough before pouring." if status == M.FLAG else
              f"The two sheets can be off by about {round(err_in)} in where they are laid over each other. Check on site." if proven else
              "The app could not fully prove how these two sheets line up, so measure the width on site. Check on site.")]
    tags = ", ".join(dict.fromkeys(str(r["tag"]) for r in rows if r.get("tag")))
    member = {} if many or not f["row"].get("polygon_a") else {"member_at": [str((f["row"].get("a_sheet") or {}).get("page_id")), [[round(float(q[0]), 1), round(float(q[1]), 1)] for q in f["row"]["polygon_a"]]]}
    return dict(M.item(kind=KIND_WIDTH, key=(page.get("page_id"), round(f["at"][0] / 12), round(f["at"][1] / 12)), track=track, floors=floors,
                  sheets=[s_no, f.get("arch_sheet"), p_no],
                  title=title[:1].upper() + title[1:], place=f"In the {room}" + (", where the plan already draws it narrower" if f.get("narrower") else ""), story=story, status=status, rank=M.EXIT,
                  crop=M.picture(page["page_id"], p_no, *f["at"], member=f["poly"], members=[q["poly"] for q in f.get("mates") or []],
                                 runs=[[f["from"], f["to"]]] if f["left_in"] >= 2.0 else []),
                  detail=[(f"Width drawn on {p_no}", "about " + drawn), ("Width left", "about " + left if f["left_in"] >= 2.0 else "none"),
                          ("Measured on", f"{p_no}, on the plan traced under the pipes" + (f". Compare {M._no(f['arch_sheet'])}, which may be newer" if f.get("arch_sheet") else "")),
                          ("Structural " + (what if not many else "members"), tags or "no mark read"), ("The sheets can be off by", f"about {round(err_in)} in" if math.isfinite(err_in) else "not known")]), **member)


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
    if offset and int(reg.get("rotation") or 0):
        return {**out, "why": TURNED}
    from lib.plan_lineup import scale_of
    from lib.plan_pipe_layers import named
    pg = ctx.open_page(page_row)
    layers = {str(l) for r in rows for l in (r.get("pipe_layers") or [])}
    if layers and not any(str(d.get("layer") or "") in layers for d in pg.drawings):
        pg = named(pg, ("bound", "short"))                         # the stacks reader read these pipes by the usual names of their layers
    k = scale_of(reg) if offset else 1.0
    if k != 1.0:                                                   # a sheet drawn at another scale is read at the architect's
        from lib.plan_lineup import ScaledPage
        pg = ScaledPage(pg, k)
        ctx.page_scale[str(page_row.get("page_id"))] = k
        rows = [dict(r, stack_at=[v * k for v in r["stack_at"]], stack_radius_pt=float(r.get("stack_radius_pt") or 3.0) * k) if r.get("stack_at") else r for r in rows]
    try:
        ppi = SC.sheet_pt_per_in(pg) or (ctx.scales.get(arch_id) if offset else None)
        if not ppi and len(SC.printed_scales(pg)) == 0:
            ppi = scale_from_doors(pg.drawings)
            out["scale_from"] = "doors"
        if not ppi:
            from lib.plan_sheet_pieces import apart_of, told
            return {**out, "why": next((told(a["said"]) for a in map(apart_of, rows) if a and told(a["said"])), None) or NO_SCALE}
        out["ppi"] = ppi = float(ppi)
        pens = {_pen(d) for d in pg.drawings if d.get("colour") and str(d.get("layer") or "") in layers} or [("", (0, 0, 0))]
        bg = background(pg, sorted(pens, key=str), ppi=ppi)
        if bg["why"] and offset and arch_id in pages:
            ar = ctx.open_page(pages[arch_id])
            if ar is not None:
                try:
                    bg = background(pg, sorted(pens, key=str), ar, offset, ppi)
                finally:
                    ar.close()
        if bg["why"]:
            return {**out, "why": bg["why"]}
        S = out["lines"] = bg["lines"]
        out["size"] = (getattr(pg, "width", None), getattr(pg, "height", None))
        labels = list(SL.sheet_labels([("", [page_row])], lambda _p: _Open(pg), [page_row["page_id"]]).get(str(page_row["page_id"])) or [])
        if offset:
            labels += [dict(l, x=l["x"] + offset[0], y=l["y"] + offset[1]) for l in ((ctx.facts or {}).get("labels") or {}).get(arch_id) or []]
        out["labels"] = labels
        kept: List[np.ndarray] = []

        def ink():                                                 # all the sheet's lines, made once and only if a door is looked for
            if not kept:
                kept.append(segments(pg.drawings))
            return kept[0]
        solid: Dict[str, List[np.ndarray]] = {"in_concrete": [], "in_steel": []}
        if offset:
            for m in (ctx.gated or {}).get("structure") or []:
                if m.get("polygon_a") and str((m.get("a_sheet") or {}).get("page_id")) == arch_id and re.search(r"col|wall|pier", str(m.get("element") or "")):
                    solid["in_concrete" if (m.get("attrs") or {}).get("material") == "concrete" else "in_steel"].append(np.array(m["polygon_a"], dtype=float) + np.array(offset))
        todo = [dict(r, _xy=(float(r["stack_at"][0]), float(r["stack_at"][1]))) for r in rows]
        from lib.plan_clash import point_in_poly
        for key, polys in solid.items():                           # a pipe in the engineer's wall or column is not on the open floor
            stay = [r for r in todo if not any(point_in_poly(r["_xy"], [tuple(q) for q in c]) for c in polys)] if polys else todo
            out[key] = len(todo) - len(stay)
            todo = stay
        runs = segments([d for d in pg.drawings if layers and str(d.get("layer") or "") in layers])
        if not len(runs):                                          # a sheet without layers: the pipe lines as the stacks reader took them from the ink
            runs = np.array([[v * k for v in q[:4]] for w in ctx.plumbing if w.get("record_type") == "pipe_segments" and str(w.get("plumbing_page_id")) == str(page_row.get("page_id"))
                             and w.get("track") == rows[0].get("track") for q in w.get("segments_p") or []], dtype=float).reshape(-1, 4)
        runs = without_circles(runs, [(*r["_xy"], float(r.get("stack_radius_pt") or 3.0)) for r in todo])
        for r in todo:
            r["_met"] = met_sideways(runs, r["_xy"], float(r.get("stack_radius_pt") or 3.0), ppi)
            r["_turned"] = r["_met"] and way([r]) == "up"
        if out["arch"] and any(m.get("polygon_a") and str((m.get("a_sheet") or {}).get("page_id")) == arch_id for m in (ctx.gated or {}).get("structure") or []):
            out["ink"] = ink()                                     # the doors beside the structural members are looked for in it
        out["groups"] = [read_group(S, ink, g, labels, ppi, bg["solid"], bg["small"]) for g in together(todo, ppi)]
        for g in out["groups"]:                                    # some of them may turn out to hang under the ceiling (plan_clash_ceiling): the others are then read alone
            if g["where"] == "open" and len({r["_turned"] for r in g["rows"]}) == 2:
                beside_ = _near(ink(), *g["centre"], (REACH_IN / 2 + TOGETHER_IN * len(g["rows"])) * ppi)
                g["_again"] = lambda rows_, beside_=beside_: read_group(S, beside_, rows_, labels, ppi, bg["solid"], bg["small"])
        # no engineer's plan lies under this sheet: a wall or a column the sheet itself marks as the structure's is still told
        out["marked"] = []
        if not any(solid.values()):
            marks = [(str(t).strip().upper(), float(x), float(y)) for t, x, y in (getattr(pg, "words", None) or [])]
            marks = [q for q in marks if WALL_MARK.fullmatch(q[0]) or COLUMN_MARK.fullmatch(q[0])]
            on_layer = segments([d for d in pg.drawings if STRUCT_LAYER.search(str(d.get("layer") or "")) and str(d.get("layer") or "") not in layers])
            for g in out["groups"]:
                for r, p in zip(g["rows"], g["places"]):
                    got = p["where"] != "open" and in_marked(S, marks, on_layer, *r["_xy"], ppi)
                    if got:
                        out["marked"].append({"row": r, **got})
            told = {id(q["row"]) for q in out["marked"]}
            for g in out["groups"]:
                g["unsure"] = [r for r in g["unsure"] if id(r) not in told]
                if g["where"] == "unknown" and not g["unsure"]:
                    g["where"] = "in"
        wall_marked = {id(q["row"]) for q in out["marked"] if q["in_wall"]}
        out["in_walls"] = sum(p["where"] in ("wall", "chase") and id(r) not in wall_marked and not any(r is q for q in g["unsure"])
                              for g in out["groups"] for r, p in zip(g["rows"], g["places"]))
    finally:
        pg.close()
    return out


def without_circles(runs: np.ndarray, circles: Sequence[Tuple[float, float, float]]) -> np.ndarray:
    """The pipe lines without the pieces that draw the pipes' own circles: two circles that touch are no line from one to the other."""
    keep = np.ones(len(runs), dtype=bool)
    for x, y, r in circles:
        e = np.stack([np.hypot(runs[:, i] - x, runs[:, i + 1] - y) for i in (0, 2)])
        keep &= ~(np.abs(e - r).max(0) <= 0.35)
    return runs[keep]


def met_sideways(runs: np.ndarray, at: Tuple[float, float], r: float, ppi: float) -> bool:
    """A pipe line of the plan ends at the circle and goes on until it is TURN_LONG_IN away: the pipe turns here. It may go round a corner on the way,
    begin with the short piece before a fitting, and be broken by its own letters."""
    runs = without_circles(runs, [(*at, r)]) if len(runs) else runs
    if not len(runs):
        return False
    P = runs.reshape(-1, 2, 2) - np.array(at)
    ends = np.hypot(P[:, :, 0], P[:, :, 1])
    want = r + TURN_LONG_IN * ppi
    todo = [(k, int(ends[k, 1] >= ends[k, 0])) for k in np.flatnonzero((np.abs(ends.min(1) - r) <= 1.5) | (ends.min(1) < r))]
    seen = {k for k, _i in todo}
    while todo:
        k, i = todo.pop()                                          # the line k is followed to its end i
        if ends[k, i] >= want:
            return True
        here = P[k, i]
        on = [(int(n), 1 - int(m)) for n, m in zip(*np.nonzero(np.hypot(*(P - here).transpose(2, 0, 1)) <= JOINED_PT)) if int(n) not in seen]
        u = here - P[k, 1 - i]                                     # and the next pieces of the same line, after a gap for the letters
        if ends[k, i] > ends[k, 1 - i] and np.hypot(*u) >= 1.0:
            u = u / np.hypot(*u)
            rel = P - here
            along, side = rel @ u, np.abs(rel[:, :, 0] * u[1] - rel[:, :, 1] * u[0]).max(1)
            near = np.flatnonzero((side <= 0.75) & (along.max(1) > 0.5) & (along.min(1) <= LETTERS_IN * ppi))
            on += [(int(n), int(along[n, 1] >= along[n, 0])) for n in near if int(n) not in seen]
        for n, m in on:
            seen.add(n)
            todo.append((n, m))
    return False


def _one_frame(a: Dict[str, Any], b: Dict[str, Any]) -> Optional[Tuple[float, float]]:
    """How a point of sheet `a` moves onto sheet `b` when the plan both draw is one plan: the lines of the one lie on the lines of the
    other (SAME_LINES of them), as they stand or moved by what each was moved onto the architect's plan. None: not shown."""
    if abs(a["ppi"] - b["ppi"]) > 1e-6:
        return None
    moves = [(0.0, 0.0)]
    if a["offset"] and b["offset"]:
        moves.append((b["offset"][0] - a["offset"][0], b["offset"][1] - a["offset"][1]))
    T = a["lines"][::max(1, len(a["lines"]) // 2000)]
    for mv in dict.fromkeys(moves):
        if on_lines(T + np.array([*mv, *mv]), b["lines"], LINE_TOL_IN * a["ppi"]) >= SAME_LINES:
            return mv
    return None


def _over_floors(found: List[Dict[str, Any]]) -> List[List[Dict[str, Any]]]:
    """The same place on several sheets (floors, or the water and the drain sheet of one floor): the same kind, within TOGETHER_IN of one
    spot of a plan both sheets draw."""
    out: List[List[Dict[str, Any]]] = []
    frames: Dict[Tuple[int, int], Any] = {}

    def move(a, b):
        k = (id(a), id(b))
        if k not in frames:
            frames[k] = _one_frame(a, b)
        return frames[k]
    for f in found:
        for g in out:
            if g[0]["g"]["kind"] != f["g"]["kind"] or any(q["sheet"] is f["sheet"] for q in g):
                continue
            mv = move(f["sheet"], g[0]["sheet"])
            if mv is None:
                continue
            at = lambda q, m=(0.0, 0.0): [(r["_xy"][0] + m[0], r["_xy"][1] + m[1]) for r in q["g"]["open_rows"]]
            if min(math.dist(p, q) for p in at(f, mv) for q in at(g[0])) <= TOGETHER_IN * f["sheet"]["ppi"]:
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
    lowest: Dict[Any, int] = {}                                    # (set, tag) -> the lowest floor whose plan draws it
    floor_no = lambda r: min((FO.rank(f) for f in X.floors_of(pages[str(r["plumbing_page_id"])].get("sheet_title"))), default=99)
    for t_, by_ in by_track.items():
        for r in (r for rs in by_.values() for r in rs if r.get("tag_id")):
            lowest[(t_, RT.number(r["tag_id"]))] = min(lowest.get((t_, RT.number(r["tag_id"])), 99), floor_no(r))
    for t_, by_ in by_track.items():
        for k, rs in by_.items():
            # a second circle of the same tag on this sheet is the other end of a pipe that moves over here: the UP is then the whole note of this one
            moved = lambda r: any(q is not r and RT.same(q.get("tag_id"), r["tag_id"]) and math.dist(q["stack_at"], r["stack_at"]) > 6.0 * float(r.get("stack_radius_pt") or 3.0) for q in rs)
            by_[k] = [dict(r, _below=lowest[(t_, RT.number(r["tag_id"]))] < floor_no(r) and not moved(r)) if r.get("tag_id") else r for r in rs]
        every = [r for rs in by_.values() for r in rs]
        if CE.signs_proven(every):
            for k, rs in by_.items():
                by_[k] = [dict(r, _sign={"open": "down", "closed": "not down"}.get(r.get("pipe_drawn"))) if len(r.get("pipe_layers") or []) <= 1 else r for r in rs]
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
        hung = CE.settle(ctx, track, read, lambda r: way([r]))
        found, unsure, inside, framed = [], defaultdict(list), 0, 0
        for sh in read:
            inside += sh.get("in_concrete") or 0
            framed += sh.get("in_steel") or 0
            for g in sh["groups"]:
                if g["unsure"]:
                    unsure[_sheet_no(sh["page"])] += g["unsure"]
                if g["where"] == "open":
                    found.append({"g": g, "sheet": sh})
        for grp in _over_floors(found):                             # each its own picture; the reader's list folds the many open rooms into one line
            items.append(pipe_item(grp, track))
        items += marked_items(read, track)
        if unsure:
            n = sum(len(v) for v in unsure.values())
            lines.append(M.not_compared(KIND_PIPES, track=track, what=_n(n) + ": " + "; ".join(f"{len(v)} on {k} ({_tags(v) or 'tag not read'})" for k, v in unsure.items()),
                                        why=f"it could not be told whether {'it stands' if n == 1 else 'they stand'} in a wall, a shaft, a fixture or on the open floor"))
        if read:
            t = f"every {'other ' if unsure else ''}pipe placed on {_names([_sheet_no(q['page']) for q in read])}, against the walls, doors and rooms drawn under it"
            t += CE.words(hung, _sheet_no)
            if framed:
                t += f"; {_n(framed)} inside a steel wall or post of the structural plan {'is' if framed == 1 else 'are'} not on the open floor and not listed here"
            against = any(c.get("track") == track and any((c.get("counts") or {}).get(k) for k in ("columns", "shear_walls")) for c in (ctx.result or {}).get("coverage") or [])
            if inside and not against:
                lines.append(M.not_compared(KIND_PIPES, track=track, what=f"{_n(inside)} inside a concrete column or wall", why="the check of pipes against the concrete was not made on this set"))
            elif inside:
                t += f"; {_n(inside)} inside a concrete column or wall {'is' if inside == 1 else 'are'} left to the check of pipes against concrete"
            blind = [q for q in read if not (q.get("in_concrete") or q.get("in_steel")) and not any(m.get("polygon_a") and str((m.get("a_sheet") or {}).get("page_id")) == q.get("arch")
                                                                                                for m in (ctx.gated or {}).get("structure") or [])]
            n_in = sum(q.get("in_walls") or 0 for q in blind)
            if n_in:
                t += (f"; {_n(n_in)} on {_names([_sheet_no(q['page']) for q in blind if q.get('in_walls')])} {'stands' if n_in == 1 else 'stand'} in a wall or a shaft, and whether "
                      f"{'that wall is' if n_in == 1 else 'those walls are'} concrete or steel was not checked, because no structural plan is lined up with the sheet")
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
    solid = "columns and concrete walls" if any((m.get("attrs") or {}).get("material") == "concrete" for m in members) or not members else "steel posts and walls"
    want = f"Clear width of corridors beside {solid}"
    if not members:
        return {"items": [], "lines": [M.not_compared(KIND_WIDTH, track=track, what=want, why="no structural plan is lined up with the architect's plan")]}
    by_arch = {q["arch"]: q for q in read if q["arch"]}
    found, seen, missed, floors_done, unnamed, unmeasured, wide, roomy, small = [], set(), set(), [], [], [], 0, 0, 0
    in_rooms = told = 0
    same_place: Dict[Tuple, Tuple[np.ndarray, List[dict]]] = {}    # a typical plan stands for several floors: its lines are read once
    in_doors: List[dict] = []
    nameless: List[tuple] = []
    beside: Dict[Tuple[str, str], List[dict]] = defaultdict(list)
    for m in members:
        beside[(str((m.get("a_sheet") or {}).get("page_id")), X.floor_of_level(m.get("level")))].append(m)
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
        mates = [q for q in beside[(str(ref.get("page_id")), fl)] if q is not m]
        shift = np.array(sh["offset"])
        others = [(np.array(q["polygon_a"], dtype=float) + shift).tolist() for q in mates]
        err = _err_in(m.get("registration"), sh["ppi"]) + _err_in(sh["reg"], sh["ppi"])
        ink = sh.get("ink")
        if key[:1] + key[2:] in same_place:
            L, doors = same_place[key[:1] + key[2:]]
        else:
            L = without_floor(sh["lines"], poly, sh["ppi"])        # a line of tile or a stripe is no side of a corridor
            doors = clash_doors(sh["lines"], ink if ink is not None else sh["lines"], *poly.mean(0).tolist(), sh["ppi"]) if np.ptp(poly, axis=0).max() <= 120.0 * sh["ppi"] else _doors_along(sh, poly)
            same_place[key[:1] + key[2:]] = (L, doors)
        hit = in_door(doors, poly.tolist(), sh["ppi"])
        if hit and _told_already(ctx, track, str(ref.get("page_id")), poly - np.array(sh["offset"]), hit, sh["ppi"]):
            told += 1                                              # the comparison of the two plans has this very door
        elif hit:
            hit = whole_opening(hit, sh["lines"], ink if ink is not None else sh["lines"], poly.tolist(), sh["ppi"])
            in_doors.append({**hit, "behind": hit["deep_in"] is not None and hit["deep_in"] <= 0.0, "sure_deep": hit["deep_in"] is None or hit["deep_in"] > err, "rows": [m], "polys": [poly.tolist()], "sheet": sh, "floor": fl, "err": err, "arch_sheet": ref.get("sheet_number")})
        w = narrowing(L, poly.tolist(), sh["ppi"], others)
        if not w and hit:
            continue                                               # measured in the door
        if not w:
            name = stands_in_named(L, poly.tolist(), sh["labels"], sh["ppi"])
            if name:
                unmeasured.append((fl, m, name, sh))
            else:
                p = on_open_floor(L, poly.tolist(), sh["ppi"])
                if p:                                              # it stands on some floor and no passage was measured: is it a room, by name?
                    shut = np.vstack([L] + [np.array([[*d["hinge"], *d["shut"]]]) for d in doors])
                    names = names_seen(shut, *p, sh["labels"], sh["ppi"])
                    if not names or any(EXIT_NAME.search(q) for q in names):
                        nameless.append((fl, m, sh))
                    else:
                        in_rooms += 1
            continue
        room = room_of(L, *w["mid"], sh["labels"], sh["ppi"]) if w.get("mid") else None
        if "left_in" not in w:
            if hit:
                continue                                           # it stands in a door: that is its place, and it is not also harmless
            named = bool(room and EXIT_NAME.search(room))
            wide += w["how"] == "wide" and named
            roomy += w["how"] == "wide" and not named
            small += w["how"] == "small" and named
            continue
        if not (room and EXIT_NAME.search(room)):                  # a passage nobody calls a corridor or a lobby may be furniture
            unnamed.append(fl)
            continue
        c = poly.mean(0)
        found.append({**w, "with": [mates[k] for k in w["with"]], "row": m, "sheet": sh, "poly": poly.tolist(), "at": (float(c[0]), float(c[1])), "room": room, "floor": fl, "ppi": sh["ppi"],
                      "arch_sheet": ref.get("sheet_number"), "spot": (float(c[0] - sh["offset"][0]), float(c[1] - sh["offset"][1])),
                      "err": err})
    # two members that together leave one width are one place
    alone: List[dict] = []
    for f in sorted(found, key=lambda q: q["left_in"]):
        if any(f["row"] is q for k in alone for q in k["with"]):
            continue
        f["mates"] = [{"row": q, "poly": (np.array(q["polygon_a"], dtype=float) + np.array(f["sheet"]["offset"])).tolist()} for q in f["with"]]
        alone.append(f)
    groups: List[List[dict]] = []
    for f in alone:
        g = next((g for g in groups if all(q["floor"] != f["floor"] for q in g) and math.dist(g[0]["spot"], f["spot"]) <= TOGETHER_IN * f["ppi"]
                  and g[0]["how"] == f["how"] and len(g[0]["mates"]) == len(f["mates"]) and abs(g[0]["left_in"] - f["left_in"]) <= 2.0), None)
        if g is None:
            groups.append([f])
        else:
            g.append(f)
    for g in groups:
        f = min(g, key=lambda q: q["left_in"])
        proven = all(M.lined_up(ctx, track, q["floor"]) for q in g)
        sure = proven and all(q["takes_in"] > q["err"] for q in g)
        items.append(dict(width_item(f, f["sheet"]["page"], track, sorted((q["floor"] for q in g), key=FO.rank), M.FLAG if sure else M.SITE, f["err"], proven),
                          _spot=(f["sheet"]["arch"], *f["spot"])))
    slight = 0
    widths = list(zip(items, [{id(r) for q in g for r in [q["row"], *(m["row"] for m in q["mates"])]} for g in groups]))
    for g in _doors_over_floors(in_doors, beside, track):
        proven = all(M.lined_up(ctx, track, q["floor"]) for q in g)
        worst = max(q["err"] for q in g)
        if all(q["takes_in"] <= min(q["err"], DOOR_STOP_IN) for q in g):
            slight += len(g)                                       # less than a door's own frame, and less than the sheets can be off
            continue
        it = dict(door_item(g, track, M.FLAG if proven and all(q["takes_in"] > q["err"] and q["sure_deep"] for q in g) else M.SITE, worst, proven),
                  _spot=(g[0]["sheet"]["arch"], *g[0]["spot"]))
        near = next((w for w, rows in widths if {id(r) for q in g for r in q["rows"]} <= rows and set(it["floors"]) <= set(w["floors"])), None)
        if near is None:
            items.append(it)
            continue
        # one column in a passage and in the door of it is one place: the passage's line says the door too
        near["detail"].append({"label": "Also at this place", "value": f"{it['title']}. {it['story'][0]}"})
        near["note"] = f"{near.get('note') or ''} Also at this place: {it['title']}. {it['story'][0]}".strip()
        near["status"] = M.FLAG if M.FLAG in (near["status"], it["status"]) else near["status"]
    if nameless:
        n = len(nameless)
        tags = ", ".join(dict.fromkeys(str(m["tag"]) for _fl, m, _s in nameless if m.get("tag")))
        on = _names([M._no(v) for v in dict.fromkeys([(m.get("s_sheet") or {}).get("sheet_number") for _fl, m, _s in nameless] + [_sheet_of(s["page"]) for *_q, s in nameless]) if v])
        lines.append(M.not_compared(KIND_WIDTH, track=track, what=f"{'1 column or wall' if n == 1 else str(n) + ' columns or walls'} standing on the floor of a space with no name{' (' + tags + ')' if tags else ''}, "
                                    f"{_floors({q[0] for q in nameless})}, {on}", why="the width beside " + ("it" if n == 1 else "them") + " could not be measured on the plan"))
    if unnamed:
        n = len(unnamed)
        lines.append(M.not_compared(KIND_WIDTH, track=track, what=f"{_n(n, 'column or wall') if n == 1 else str(n) + ' columns or walls'} that may narrow a passage, {_floors(set(unnamed))}",
                                    why="no single printed name says whether the passage is a corridor"))
    if unmeasured:
        n = len(unmeasured)
        tags = ", ".join(dict.fromkeys(str(m["tag"]) for _fl, m, _r, _s in unmeasured if m.get("tag")))
        rooms_ = _names([f"the {r.lower()}" for _fl, _m, r, _s in unmeasured])
        on = _names([M._no(v) for v in dict.fromkeys([(m.get("s_sheet") or {}).get("sheet_number") for _fl, m, _r, _s in unmeasured] + [_sheet_of(s["page"]) for *_q, s in unmeasured]) if v])
        lines.append(M.not_compared(KIND_WIDTH, track=track, what=f"{'1 column or wall' if n == 1 else str(n) + ' columns or walls'} reaching into {rooms_} or a door of it{' (' + tags + ')' if tags else ''}, {_floors({q[0] for q in unmeasured})}, {on}",
                                    why="the width beside it could not be measured on the plan"))
    loose = [fl for fl in floors_done if not M.lined_up(ctx, track, fl)]
    floors_done = [fl for fl in floors_done if fl not in loose]
    if loose:
        lines.append(M.not_compared(KIND_WIDTH, track=track, what=f"{want}, {_floors(loose)}",
                                    why="the app could not fully prove how the sheets line up there; a place found there is to be checked on site"))
    if floors_done:
        lines.append(M.compared(KIND_WIDTH, track=track, text=("the other " if unnamed or unmeasured or nameless else "") + solid + " against the width of the named corridors and lobbies and of the drawn doors, " +
                                _floors(floors_done) + f"; a loss under {WIDTH_MIN_IN:g} in that leaves {_ft(TIGHT_IN)} or more is not listed" + (f" ({small} here)" if small else "")
                                + (f"; {wide} standing in a corridor or lobby wider than {_ft(PASSAGE_MAX_IN)} leaving {_ft(WIDE_LEFT_IN)} or more not listed" if wide else "")
                                + (f"; {roomy} standing in a wide space that no name calls a corridor or a lobby, leaving {_ft(WIDE_LEFT_IN)} or more, not listed" if roomy else "")
                                + (f"; {slight} reaching into a door opening by {DOOR_STOP_IN:g} in or less, which is less than the sheets can be off, not listed" if slight else "")
                                + (f"; {told} standing in a door opening left to the comparison of the structural plan with the architect's" if told else "")
                                + (f"; {in_rooms} standing in rooms the plan names, with no corridor beside them" if in_rooms else ""), page_ids=[q["page"]["page_id"] for q in by_arch.values()]))
    left = [f for f in missed if f not in floors_done + loose]
    if left:
        lines.append(M.not_compared(KIND_WIDTH, track=track, what=f"{want}, {_floors(left)}", why="no plumbing plan of the floor shows the walls lined up with the architect's plan"))
    return {"items": items, "lines": lines}


def _told_already(ctx: "M.Ctx", track: Any, arch_page: str, poly: np.ndarray, hit: Dict[str, Any], ppi: float) -> bool:
    """The comparison of the structural plan with the architect's was made on this architect's sheet, and it is the one that speaks here: of a
    wall drawn on past both jambs (a door drawn through a solid wall), or of a column it lists for the engineer."""
    pd = [r for r in (ctx.result or {}).get("plan_differences") or [] if r.get("track") == track]
    if not any(r.get("status") == "plan_compared" and arch_page in {str(p) for p in r.get("page_ids") or []} for r in pd):
        return False
    if hit.get("past_both"):
        return True
    c = poly.mean(0)
    return any(r.get("status") == M.FLAG and str((r.get("crop") or {}).get("page_id")) == arch_page and
               any(math.dist(np.array(q, dtype=float).mean(0), c) <= 6.0 * ppi for q in (r.get("crop") or {}).get("members") or []) for r in pd)


def _doors_along(sh: Dict[str, Any], poly: np.ndarray) -> List[Dict[str, Any]]:
    """The doors beside a long outline: looked for at every few feet of it."""
    S, ppi = sh["lines"], sh["ppi"]
    ink = sh.get("ink") if sh.get("ink") is not None else S
    out: List[Dict[str, Any]] = []
    for a, b in zip(poly, np.roll(poly, -1, axis=0)):
        n = max(1, int(math.dist(a, b) / (60.0 * ppi)))
        for k in range(n + 1):
            x, y = (a + (b - a) * k / n).tolist()
            for d in clash_doors(S, ink, x, y, ppi):
                if all(math.dist(d["hinge"], q["hinge"]) > 8.0 * ppi for q in out):
                    out.append(d)
    return out


def _doors_over_floors(hits: Sequence[Dict[str, Any]], beside: Dict[Tuple[str, str], List[dict]], track: Any) -> List[List[Dict[str, Any]]]:
    """One entry per door and floor (every outline that reaches into it together), and the same door on several floors as one place."""
    one: List[Dict[str, Any]] = []
    for h in hits:
        same = next((q for q in one if q["floor"] == h["floor"] and q["sheet"] is h["sheet"] and q.get("behind") == h.get("behind") and math.dist(q["mid"], h["mid"]) <= 12.0 * h["sheet"]["ppi"]), None)
        if same is None:
            one.append(h)
            continue
        rows, polys = same["rows"] + h["rows"], same["polys"] + h["polys"]
        both = max((same, h), key=lambda q: q["takes_in"])
        same.update({k: both[k] for k in ("door", "drawn_in", "left_in", "takes_in", "from", "to", "mid", "err")}, sure_deep=same["sure_deep"] or h["sure_deep"], rows=rows, polys=polys)
    groups: List[List[Dict[str, Any]]] = []
    for f in one:
        sh = f["sheet"]
        f["poly"], f["more"] = f["polys"][0], f["polys"][1:]
        f["at"] = f["mid"]
        f["spot"] = (f["mid"][0] - sh["offset"][0], f["mid"][1] - sh["offset"][1])
        if "room" not in f:
            hx, hy = f["door"]["hinge"]
            shut = np.vstack([sh["lines"], np.array([[*f["door"]["hinge"], *f["door"]["shut"]]])])
            ux, uy = (f["door"]["shut"][0] - hx) / (f["door"]["leaf_in"] * sh["ppi"]), (f["door"]["shut"][1] - hy) / (f["door"]["leaf_in"] * sh["ppi"])
            names = [n for sg in (1.0, -1.0) for n in names_seen(shut, f["mid"][0] - sg * uy * 18.0 * sh["ppi"], f["mid"][1] + sg * ux * 18.0 * sh["ppi"], sh["labels"], sh["ppi"])]
            f["room"] = next((n for n in names if EXIT_NAME.search(n)), None)
        g = next((g for g in groups if g[0].get("behind") == f.get("behind") and all(q["floor"] != f["floor"] for q in g) and math.dist(g[0]["spot"], f["spot"]) <= TOGETHER_IN * sh["ppi"] and abs(g[0]["left_in"] - f["left_in"]) <= 2.0), None)
        groups.append([f]) if g is None else g.append(f)
    return groups


def _floors(fl: Iterable[str]) -> str:
    from lib.plan_clash import floors_words
    return floors_words([str(f) for f in fl])


__all__ = ["KIND_PIPES", "KIND_WIDTH", "background", "place_of_pipe", "passage_at", "door_swings", "at_door", "tub_at", "against_wall",
           "room_of", "read_group", "together", "way", "note_way", "pipe_item", "segments", "without_scraps", "narrowing", "check",
           "check_width", "read_sheet", "in_wall", "shaft_at", "floor_lines", "sees_stair"]
