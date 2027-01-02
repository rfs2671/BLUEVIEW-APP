"""One architectural or mechanical sheet, read from its PDF page.

Everything the space and takeoff steps need from a page, in DISPLAY space
(the page rotation applied), from lib.plan_page - never PyMuPDF (AGPL):
segments, segments with their PDF attributes (layer, width, dash, colour),
perpendicular corners, the plan viewport, words, and the unit tags printed on
the plan. Plus the raster helpers both space builders share, and the
corner-matching registration between an architectural and a mechanical sheet.

No database access: the caller hands in the page and the unit tags.
"""
from __future__ import annotations

import logging
import math
import os
import re
from collections import defaultdict, deque
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from scipy.spatial import cKDTree

from lib import plan_registration as reg

log = logging.getLogger(__name__)

#: 1/4" = 1'-0": one real inch is 1.5pt.
PT_PER_INCH = 72.0 / (12.0 * reg.PLAN_SCALE_DENOM)
#: raster resolution of every space grid
CELL_IN = 2.0
#: a length compared to a threshold is equal to it within this
LEN_TOL_PT = 1e-3
#: wall materials the legend names after a thickness (6" STUD, 12" CONCRETE)
WALL_WORDS = ("STUD", "STUD,", "CONCRETE", "CMU", "BRICK", "BLOCK")


def _pts(inch: float) -> float:
    return inch * PT_PER_INCH


def inches(pt: float) -> float:
    return pt / PT_PER_INCH


def display_segments(page):
    """Every straight segment on the page, in display space (plan_page)."""
    return [(p[0], p[1], q[0], q[1]) for d in page.drawings
            for it in d["items"] if it[0] == "l" for p, q in (it[1:3],)]

def attributed_segments(page):
    """Same list, same order as display_segments, each with its CAD layer."""
    return [((p[0], p[1], q[0], q[1]), d["layer"]) for d in page.drawings
            for it in d["items"] if it[0] == "l" for p, q in (it[1:3],)]

def symbol_objects(page):
    """[{"points", "layer", "colour"}] - ONE PER SUBPATH, one pen-down run,
    for plan_symbols.symbol_at_label. A CAD export puts thousands of
    unrelated strokes in one path operator; taken whole, "the object beside
    the label" was half the sheet."""
    out = []
    for d in page.drawings:
        run = []
        for it in d["items"]:
            pts = list(it[1:])
            if run and (abs(run[-1][0] - pts[0][0]) > 1e-6
                        or abs(run[-1][1] - pts[0][1]) > 1e-6):
                out.append({"points": run, "layer": d["layer"],
                            "colour": d.get("colour")})
                run = []
            run.extend(pts if not run else pts[1:])
        if run:
            out.append({"points": run, "layer": d["layer"],
                        "colour": d.get("colour")})
    return out


def corners(segs, min_len_pt=1.5, snap=0.25):
    """Endpoints where two segments meet near-perpendicular.

    min_len_pt is 1.5pt = ONE INCH at 1/4" = 1'-0", a length CAD draws
    constantly, so segments sit exactly ON the threshold and float noise
    (1.4999999 vs 1.5000000) decided them - 593 corners on A-103.00 flipped
    between two PDF readers. Hence the tolerance: a drawn inch is kept."""
    inc = defaultdict(list)
    for x1, y1, x2, y2 in segs:
        if math.hypot(x2 - x1, y2 - y1) < min_len_pt - LEN_TOL_PT:
            continue
        a = math.atan2(y2 - y1, x2 - x1)
        inc[(round(x1 / snap), round(y1 / snap))].append(a)
        inc[(round(x2 / snap), round(y2 / snap))].append(
            math.atan2(y1 - y2, x1 - x2))
    out = []
    for (kx, ky), angs in inc.items():
        if len(angs) < 2:
            continue
        found = False
        for i in range(len(angs)):
            for j in range(i + 1, len(angs)):
                d = abs(angs[i] - angs[j]) % math.pi
                d = min(d, math.pi - d)
                if math.radians(70) <= d <= math.radians(110):
                    found = True
                    break
            if found:
                break
        if found:
            out.append((kx * snap, ky * snap))
    return np.array(out, dtype=float)

#: a fire rating printed straight after a thickness: 2HR, 3HRS, 1-1/2HR
_RATING = re.compile(r"(?:\d+(?:[-/.]\d+)*)-?HRS?\.?", re.I)
#: a legend line's words sit this far apart vertically (pt) and still share a line
_LINE_DY = 2.5
#: how far right (pt) a legend entry's description runs: two legend columns
#: sit about 145pt apart on a sheet that prints "12" 2HR F.R. MTL FRAME ..."
_ENTRY_W = 125.0
#: how far below (pt) the continuation lines of one entry run
_ENTRY_H = 30.0
#: a word in an entry's text that says what the line is: a wall
_WALL_EVIDENCE = frozenset("""WALL WALLS PARTITION PARTITIONS STUD STUDS CMU CONCRETE MASONRY BRICK BLOCK
FURRING GYP GYPSUM DRYWALL CHASE SHAFT""".split())
#: a word that says the line is NOT a wall (a rated door, a sleeve, a penetration)
_NOT_WALL = frozenset("""DOOR DOORS WINDOW WINDOWS DAMPER DAMPERS SLEEVE SLEEVES PENETRATION PENETRATIONS
FIRESTOP FIRESTOPPING GLAZING PIPE PIPES DUCT DUCTS CABLE CABLES CONDUIT""".split())


def _bare(t):
    return re.sub(r"[^A-Z0-9\-]", "", t.upper())


def _rated_wall_thicknesses(words):
    """[(inches, rating word)] for legend lines printed `NN" 2HR ...`,
    `PROPOSED 6" 2HRS` - a thickness followed by a fire rating, whose entry
    (that line and the lines under it, in its own column, down to the next
    thickness) names a wall. Measured on Baily A-101 (AR.pdf p14): `12" 2HR
    F.R. MTL FRAME / W/ STUCCO EXT. WALL`, `10" 3HRS FIRE RATED - CONCRETE W/
    STUCCO EXT. WALL`, `PROPOSED 6" 2HRS / FIRE RATED / INTERIOR WALL`: no
    wall material word follows the thickness, a rating does.

    A number is taken only when ALL hold: the token is exactly NN" (a door
    size 3'-0" or a note's 2"x4" is not); a rating is the next word on the
    same line; the entry carries a wall word and no word of a rated door,
    sleeve, damper, penetration or pipe. A rating alone is no wall."""
    out = []
    heads = []                       # (index, inches) of every NN" token
    for i, (t, _x, _y) in enumerate(words):
        m = re.fullmatch(r'(\d+(?:\.\d+)?)"', t)
        if m:
            heads.append((i, float(m.group(1))))
    for k, (i, inches) in enumerate(heads):
        _t, x, y = words[i]
        same = [w for w in words if abs(w[2] - y) <= _LINE_DY]
        right = sorted((w for w in same if w[1] > x), key=lambda w: w[1])
        if not right or not _RATING.fullmatch(right[0][0]) or right[0][1] - x > 45.0:
            continue
        left = [w for w in same if w[1] < x and x - w[1] <= 70.0]
        col0 = min([w[1] for w in left] + [x]) - 60.0 if left else x - 8.0
        col1 = x + _ENTRY_W
        # the entry stops above the next thickness that starts in this column
        stop = y + _ENTRY_H
        for _j, _in in heads[k + 1:]:
            _tj, xj, yj = words[_j]
            if yj > y + _LINE_DY and col0 <= xj <= col1:
                stop = min(stop, yj - _LINE_DY)
        entry = [w[0] for w in words
                 if col0 <= w[1] <= col1 and (
                     (abs(w[2] - y) <= _LINE_DY and w[1] > right[0][1])
                     or (y + _LINE_DY < w[2] <= stop))]
        bare = {_bare(t) for t in entry}
        if bare & _NOT_WALL or not bare & _WALL_EVIDENCE:
            continue
        out.append((inches, right[0][0]))
    return out


def legend_wall_thicknesses(words):
    """[(inches, 'next word')] for a wall type the sheet's legend prints:
    a thickness like 12" followed by a wall material (6" STUD), or by a fire
    rating on a line that names a wall (12" 2HR F.R. MTL FRAME ... EXT. WALL)."""
    toks = [t for t, _x, _y in words]
    out = []
    for i, t in enumerate(toks[:-1]):
        m = re.fullmatch(r'(\d+(?:\.\d+)?)"', t)
        if m and toks[i + 1].upper() in WALL_WORDS:
            out.append((float(m.group(1)), toks[i + 1]))
    seen = set(out)
    for r in _rated_wall_thicknesses(words):
        if r not in seen:
            out.append(r)
    return out

def thickest_legend_wall_in(words):
    t = legend_wall_thicknesses(words)
    if not t:
        raise ValueError("no wall types found in the sheet legend")
    return max(v for v, _ in t)

def rasterise(segs, lo, hi, cell_pt):
    """Boolean barrier grid. True where a wall passes."""
    w = int((hi[0] - lo[0]) / cell_pt) + 1
    h = int((hi[1] - lo[1]) / cell_pt) + 1
    g = np.zeros((h, w), dtype=bool)
    for x1, y1, x2, y2 in segs:
        n = int(max(abs(x2 - x1), abs(y2 - y1)) / (cell_pt * 0.5)) + 2
        for t in np.linspace(0.0, 1.0, n):
            px = int((x1 + t * (x2 - x1) - lo[0]) / cell_pt)
            py = int((y1 + t * (y2 - y1) - lo[1]) / cell_pt)
            if 0 <= px < w and 0 <= py < h:
                g[py, px] = True
    return g

def fill(grid, seed, blocked=None):
    """4-connected flood from `seed`, stopped by grid and by `blocked`."""
    h, w = grid.shape
    sy, sx = seed
    if not (0 <= sy < h and 0 <= sx < w) or grid[sy, sx]:
        return None
    seen = np.zeros_like(grid)
    q = deque([(sy, sx)])
    seen[sy, sx] = True
    n = 0
    while q:
        y, x = q.popleft()
        n += 1
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            ny, nx = y + dy, x + dx
            if 0 <= ny < h and 0 <= nx < w and not seen[ny, nx] \
                    and not grid[ny, nx] \
                    and (blocked is None or not blocked[ny, nx]):
                seen[ny, nx] = True
                q.append((ny, nx))
    return seen

def net_by_tag(words, tag_pos):
    """{tag: printed NET sq ft} from the sheet's own NET boxes, or {}.

    Each "NET:" word takes the next numeric token as its value and belongs to
    the plan tag nearest to it (the NET box is printed beside its APT tag).
    """
    import re as _re
    out, best = {}, {}
    for i, (t, x, y) in enumerate(words):
        if t.upper() != "NET:":
            continue
        val = next((w[0] for w in words[i + 1:i + 4]
                    if _re.fullmatch(r"[\d,]+", w[0])), None)
        if val is None or not tag_pos:
            continue
        tag, (tx, ty) = min(tag_pos.items(),
                            key=lambda kv: (kv[1][0] - x) ** 2 + (kv[1][1] - y) ** 2)
        d = (tx - x) ** 2 + (ty - y) ** 2
        if tag not in best or d < best[tag]:
            best[tag], out[tag] = d, int(val.replace(",", ""))
    return out

def room_names(lab, words, to_cell):
    """{closed-door region label: its printed room name} - the first line of
    purely alphabetic words inside the region (e.g. "BIKE ROOM")."""
    import re as _re
    per = {}
    for t, x, y in words:
        # A ROOM LABEL IS PURELY ALPHABETIC: no digits, no punctuation.
        # "No." (from "No. 586", a neighbouring-building note) named the
        # outdoors "NO" on A-101.00 (operator ruling 2026-09-21).
        if not _re.fullmatch(r"[A-Z]{2,}", t.upper()):
            continue
        r, c = to_cell(x, y)
        if 0 <= r < lab.shape[0] and 0 <= c < lab.shape[1] and lab[r, c]:
            per.setdefault(int(lab[r, c]), []).append((y, x, t.upper()))
    out = {}
    for L, ws in per.items():
        ws.sort()
        y0 = ws[0][0]
        out[L] = " ".join(t for y, x, t in sorted(w for w in ws
                                                    if abs(w[0] - y0) <= 2.0)
                          if True)
    return out

def edge_regions(lab):
    """OUTDOORS = the regions connected to the page edge. Nothing else
    (operator ruling 2026-09-22). The bounding-box clause (a region whose box
    holds every unit tag) classified A-100.01's lobby as outdoors because the
    lobby wraps all four studios."""
    return {int(L) for L in np.unique(np.concatenate(
        [lab[0], lab[-1], lab[:, 0], lab[:, -1]]))} - {0}

def _seed(A, B):
    """The offset between bounding-box centres, which is within a few feet
    even when the annotation differs: the centre of every search window."""
    return (B.min(0) + B.max(0)) / 2 - (A.min(0) + A.max(0)) / 2


def _match_counts(tree, A, offsets, r):
    """For each (dx, dy) in `offsets`: how many of A land within r of a
    corner of the tree's sheet."""
    offsets = np.asarray(offsets, dtype=float).reshape(-1, 2)
    from lib.plan_lineup import matched
    return matched(tree, A, offsets, r)


def _coarse_scan(tree, A, seed, grid, r):
    """(count, (x, y)) of the offset on the grid that holds the most anchors:
    the first one in column order (x outer, y inner) when several tie. One
    batched KD query per column - the whole grid, every anchor, every time."""
    best, bxy = -1, (seed[0], seed[1])
    for gx in grid:
        offs = np.stack([np.full(len(grid), seed[0] + gx), seed[1] + grid], 1)
        c = _match_counts(tree, A, offs, r)
        k = int(np.argmax(c))
        if c[k] > best:
            best, bxy = int(c[k]), (float(offs[k, 0]), float(offs[k, 1]))
    return best, bxy


#: how far past the match radius the pair enumeration looks (pt): float noise
#: between two ways of writing one distance, nothing the drawing means
_COARSE_SLOP_PT = 1e-6


def _within(xs: Sequence[np.ndarray], ys: Sequence[np.ndarray], r: float):
    """(i, j, where np.hypot(xs[i], ys[j]) <= r) for every pair of the two lists: the squares are made once, and the slow
    function is asked only where they are too near each other to say."""
    xx, yy = [x * x for x in xs], [y * y for y in ys]
    sure, may = r * r * (1.0 - 1e-9), r * r * (1.0 + 1e-9)
    for i, x2 in enumerate(xx):
        for j, y2 in enumerate(yy):
            q = x2 + y2
            at = np.flatnonzero(q <= may)
            close = np.flatnonzero(q[at] > sure)
            if len(close):
                at = np.delete(at, close[np.hypot(xs[i][at[close]], ys[j][at[close]]) > r])
            yield i, j, at


def _coarse_peak(tree, A, B, seed, grid, r, step, pairs: int = 250_000, batch: int = 256):
    """_coarse_scan's answer, found without querying the whole grid.

    ON GRAIN: the grid search asks, of every one of its (2k+1)^2 offsets
    (231,361 on a +/-360pt span), how many of the A corners land within r of
    a corner of B - one KD query per corner per offset, 1.1e9 queries, 820 s
    of Baily's 2337 s stacks stage on 5 plan pairs. An offset can only match
    an A corner a to a B corner b if it lies within r of b - a, and the grid
    is r apart: each pair (a, b) names at most a handful of offsets. Counting
    those pairs, per offset, with each A corner counted once, gives an UPPER
    BOUND on that offset's match count (a pair the KD query would find is
    always among them: the radius is widened by a float-noise slop and every
    lattice point within it is tried). The bound is then spent as ordering:
    offsets are asked EXACTLY (_match_counts, the same function, the same r)
    from the highest bound down, and the search stops when the next bound is
    below the best exact count - nothing it skipped can tie it. The answer
    is the first, in column order, of the offsets holding that best count:
    what _coarse_scan returns, to the last bit, because the offset
    coordinates are written the same way (seed + grid[i])."""
    nA, nB, G = len(A), len(B), len(grid)
    if nA == 0 or nB == 0 or G * G < 4096 or not step > 0:
        return _coarse_scan(tree, A, seed, grid, r)
    centre = (G - 1) // 2                                       # grid[centre] == 0
    reach = r + _COARSE_SLOP_PT
    width = int(math.floor(2 * reach / step)) + 1               # lattice points within reach, per axis
    span = float(max(abs(grid[0]), abs(grid[-1]))) + reach
    # A drawing so dense that every corner has more neighbours in the window
    # than the grid has offsets to share them among gains nothing from
    # counting pairs: the scan it replaces is then the cheaper one.
    probe = A[::max(1, nA // 8)][:8]
    near_b = (np.abs(B[None, :, :] - probe[:, None, :] - seed) <= span).all(-1).sum(1).mean()
    if near_b * width * width > G * G / 3:
        return _coarse_scan(tree, A, seed, grid, r)
    chunk = max(1, pairs // nB)

    A_, x_order = A[np.argsort(A[:, 0], kind="stable")], np.argsort(B[:, 0], kind="stable")
    Bx, By = B[x_order, 0], B[x_order, 1]

    def tally(votes, s0):
        # the corners of B this chunk of A can meet at all: a strip of the sheet, then the pairs near each other both ways
        a = A_[s0:s0 + chunk]
        i0, i1 = np.searchsorted(Bx, (a[:, 0].min() + seed[0] - span - 1.0, a[:, 0].max() + seed[0] + span + 1.0))
        dx = Bx[None, i0:i1] - a[:, 0, None] - seed[0]          # b - a, from the seed
        dy = By[None, i0:i1] - a[:, 1, None] - seed[1]
        near = np.flatnonzero(((np.abs(dx) <= span) & (np.abs(dy) <= span)).ravel())
        if not len(near):
            return
        who = near // (i1 - i0)
        ways = []
        for d in (dx.ravel()[near], dy.ravel()[near]):
            lo = np.ceil((d - reach) / step).astype(np.int64)   # first lattice index within reach
            hi = np.floor((d + reach) / step).astype(np.int64)
            of = []
            for k in range(width):                              # (grid index, whether it is one, how far off)
                g = lo + k + centre
                of.append((g, (g - centre <= hi) & (g >= 0) & (g < G), grid[np.clip(g, 0, G - 1)] - d))
            ways.append(of)
        key = []
        for i, j, at in _within([v for _g, _in, v in ways[0]], [v for _g, _in, v in ways[1]], reach):
            (gx, in_x, _v), (gy, in_y, _w) = ways[0][i], ways[1][j]
            at = at[in_x[at] & in_y[at]]
            key.append((who[at] * G + gx[at]) * G + gy[at])
        # each A corner counts once per offset: sort the (corner, offset) keys
        key = np.concatenate(key).astype(np.int32 if chunk * G * G < 2 ** 31 else np.int64)
        if len(key):
            key.sort()
            first = np.empty(len(key), dtype=bool)
            first[0] = True
            np.not_equal(key[1:], key[:-1], out=first[1:])
            np.add.at(votes, key[first] % (G * G), 1)
    bound = _tally_chunks(range(0, nA, chunk), tally, G * G)
    if int(bound.max()) == 0:
        return _coarse_scan(tree, A, seed, grid, r)
    order = np.argsort(-bound, kind="stable")
    best, first = -1, None
    for s0 in range(0, len(order), batch):
        idx = order[s0:s0 + batch]
        idx = idx[bound[idx] >= best]
        if not len(idx):
            break
        offs = np.stack([seed[0] + grid[idx // G], seed[1] + grid[idx % G]], 1)
        c = _match_counts(tree, A, offs, r)
        top = int(c.max())
        here = int(idx[c == top].min())
        if top > best:
            best, first = top, here
        elif top == best:
            first = min(first, here)
        if s0 + batch >= len(order) or bound[order[s0 + batch]] < best:
            break
    gx, gy = divmod(first, G)
    return best, (float(seed[0] + grid[gx]), float(seed[1] + grid[gy]))


def best_translation(A, B, coarse_pt=None, span_pt=360.0, radius_in=1.0, seed=None):
    """Exhaustive (dx, dy) by match count. Coarse pass, then 1pt refine.

    THE COARSE STEP IS NEVER WIDER THAN THE MATCH RADIUS (ruling
    2026-10-10). Every peak measured on 588 Boyland is NARROW: 2pt off the
    true offset, the count falls to 4-16% of its height. A 4pt grid samples
    a peak up to 2.8pt off its top, so a sheet's true alignment lost to a
    coincidental one whenever its peak was not tall enough to win from
    there: A-105.01/M-105.00 (the roof) registered 21.8in off with 108
    anchors against the true 239, and A-103.00/S-104.00 30in off with 95
    against 204 - both reported usable. At a step of one match radius every
    offset is within the radius of a sample, so the sample nearest the true
    offset catches the anchors the true offset catches. `coarse_pt` is
    accepted only so a test can run the old step."""
    tree = cKDTree(B)
    r = _pts(radius_in)
    step = r if coarse_pt is None else coarse_pt
    seed = _seed(A, B) if seed is None else np.asarray(seed, dtype=float)
    steps = int(span_pt / step)
    grid = np.arange(-steps, steps + 1) * step
    best, bxy = _coarse_peak(tree, A, B, seed, grid, r, step)
    # THE REFINE STEP IS THE RESIDUAL FLOOR. A 0.75pt grid is 0.5 real
    # inches, so a coarse refine makes the reported RMS a measurement of the
    # SEARCH rather than of the drawings. Two passes: 0.75pt to place it,
    # then 0.05pt (0.033in) so the grid is an order of magnitude finer than
    # anything being reported.
    for fine, rng_ in ((0.75, 7), (0.05, 16)):
        g = np.arange(-rng_, rng_ + 1) * fine
        offs = np.array([(bxy[0] + i, bxy[1] + j) for i in g for j in g])
        c = _match_counts(tree, A, offs, r)
        k = int(np.argmax(c))
        if c[k] > best:
            best, bxy = int(c[k]), (float(offs[k, 0]), float(offs[k, 1]))
    # ── COUNT DOES NOT LOCALISE THE TRANSLATION. ────────────────────────
    #
    # Maximising matches is FLAT inside the capture radius: a translation
    # that is 0.8in off catches the same anchors as the exact one, so the
    # grid search stops anywhere in that basin. The tell was p50 == p90 ==
    # p99 in the first run — every pair sharing one residual is one constant
    # offset, not a distribution of disagreement.
    #
    # So close it with a least-squares translation on the matched set: take
    # the MEAN RESIDUAL VECTOR and subtract it, then re-match. That is a
    # different objective (minimise residual, not maximise count) and it is
    # the one the reported number is supposed to answer.
    bxy = np.array(bxy, dtype=float)
    for _ in range(12):
        d, jj = tree.query(A + bxy, distance_upper_bound=r)
        ok = np.isfinite(d)
        if ok.sum() < 3:
            break
        shift = (B[jj[ok]] - (A[ok] + bxy)).mean(0)
        if np.hypot(*shift) < 1e-4:
            break
        bxy = bxy + shift
    d, jj = tree.query(A + bxy, distance_upper_bound=r)
    ok = np.isfinite(d)
    return tuple(bxy), A[ok], B[jj[ok]], d[ok]


def viewport(pts_arr, page, segs=None):
    """The plan viewport: drop the title strip, at the edge the sheet draws
    (lib.plan_sheet_edge), never a fixed fraction of the page."""
    from lib.plan_sheet_edge import of_page
    pts_arr = np.asarray(pts_arr, dtype=float).reshape(-1, 2)   # none -> (0, 2)
    where = of_page(page, segs)
    if where.side in (None, "right"):
        return pts_arr[pts_arr[:, 0] < where.box[2]]
    return pts_arr[[where.holds(x, y) for x, y in pts_arr.tolist()]]


def load_sheet(page) -> dict:
    """segs, attributed segs, viewport corners, words and page size, all in
    display space. `page` is a lib.plan_page.PlanPage."""
    segs = display_segments(page)
    return {"segs": segs, "att": attributed_segments(page),
            "corners": viewport(corners(segs), page, segs),
            "words": list(page.words), "page": (page.width, page.height),
            "rotation": page.rotation}


def plan_unit_tags(corners_arr, words, unit_tags: Sequence[str],
                   inside=None) -> Dict[str, Tuple[float, float]]:
    """The unit tags ON THE PLAN, not in the occupancy table.

    A-103.00 prints 4A-4D twice: on the plan and in the LIGHT & AIR /
    OCCUPANCY tables. The first occurrence inside the plan's corner extent
    (1st-99th percentile) is the plan's. A dict comprehension once kept the
    LAST - the table - and every placement came back 491-782in off.

    ── FIRST IN THE EXTENT WAS THE PLAN'S BY LAYOUT, NOT BY RULE ──────────

    Measured 2026-10-24 over every architectural plan sheet with unit tags
    (22 read, 15 tagged): on two - the filed mezzanine A-104.00 (AR 3.28.25)
    and the second set's A.1.5 - the occupancy table sits INSIDE the corner
    extent and comes first, so 4A-4D were "placed" in table cells outside
    the building and got no region (8 tags). So the caller that has the
    room map passes `inside(x, y)`: an occurrence in a room of the plan is
    preferred over one outdoors or on a wall. With no occurrence inside, or
    no predicate, the first in the extent stands, as before.
    """
    lo, hi = np.percentile(corners_arr, [1, 99], axis=0)
    wanted = set(unit_tags)
    first: Dict[str, Tuple[float, float]] = {}
    indoors: Dict[str, Tuple[float, float]] = {}
    for t, x, y in words:
        if t in wanted and lo[0] <= x <= hi[0] and lo[1] <= y <= hi[1]:
            first.setdefault(t, (x, y))
            if inside is not None and t not in indoors and inside(x, y):
                indoors[t] = (x, y)
    return {t: indoors.get(t, p) for t, p in first.items()}


def _tally_chunks(starts, tally, size: int):
    """The sum, over `starts`, of the int64 vote arrays `tally(votes, s)` adds into - the same
    integers whatever the order they are added in. The registration searches vote one chunk of the
    sheet's corners at a time, 100+ chunks of numpy work that lets go of the GIL; they are dealt
    to threads (PLAN_REG_THREADS, default min(8, cores); 1 = the plain loop), each adding into its
    own array, and the arrays are summed."""
    starts = list(starts)
    try:
        want = int(os.environ.get("PLAN_REG_THREADS") or min(8, os.cpu_count() or 1))
    except ValueError:
        want = 1
    workers = max(1, min(want, len(starts)))
    votes = np.zeros(size, dtype=np.int64)
    if workers == 1:
        for s in starts:
            tally(votes, s)
        return votes
    from concurrent.futures import ThreadPoolExecutor
    parts = [np.zeros(size, dtype=np.int64) for _ in range(workers)]

    def run(w):
        for s in starts[w::workers]:
            tally(parts[w], s)
    with ThreadPoolExecutor(max_workers=workers) as ex:
        list(ex.map(run, range(workers)))            # .map re-raises a worker's error here
    for part in parts:
        votes += part
    return votes


def offset_census(A, B, span_pt=360.0, radius_in=1.0, chunk=64):
    """(count, (dx, dy)): the best offset on a 1pt lattice over the same
    window best_translation searches, found ANOTHER WAY - each corner of A
    votes once for every lattice offset that would put it within the match
    radius of some corner of B. A cell's votes are exactly the anchors that
    offset matches; no sample is skipped, so no peak can be stepped over.

    It is the independent second reading the registration is checked
    against: a search that lands on a coincidental peak disagrees with it."""
    A, B = np.asarray(A, dtype=float), np.asarray(B, dtype=float)
    r = _pts(radius_in)
    seed = _seed(A, B)
    S = int(span_pt)
    n = 2 * S + 1
    # a lattice cell within r of d lies between floor(d) - floor(r) and
    # floor(d) + floor(1 + r), per axis
    k = np.arange(-int(math.floor(r)), int(math.floor(1 + r)) + 1)
    offs = np.array([(i, j) for i in k for j in k])
    def tally(votes, s):
        a = A[s:s + chunk]
        d = B[None, :, :] - a[:, None, :] - seed
        who = np.broadcast_to(np.arange(len(a))[:, None], d.shape[:2])
        near = (np.abs(d) <= S + r + 1).all(-1)
        d, who = d[near], who[near]
        cells = np.floor(d).astype(np.int64)[:, None, :] + offs[None, :, :]
        ok = (np.hypot(*(cells - d[:, None, :]).transpose(2, 0, 1)) <= r) \
            & (np.abs(cells) <= S).all(-1)
        cell = (cells[..., 0] + S) * n + (cells[..., 1] + S)
        # one vote per corner per cell, however many of B it is near there
        key = np.unique(np.broadcast_to(who[:, None], ok.shape)[ok] * (n * n)
                        + cell[ok])
        votes += np.bincount(key % (n * n), minlength=n * n)
    votes = _tally_chunks(range(0, len(A), chunk), tally, n * n)
    top = int(np.argmax(votes))
    i, j = divmod(top, n)
    return int(votes[top]), (float(seed[0] + i - S), float(seed[1] + j - S))


def plan_extent(sheet: dict):
    """(lo, hi) of the architectural sheet's WALL layer (plan_space_layers
    roles), or None when it has none.

    ANCHOR SPREAD IS MEASURED AGAINST THE PLAN, NOT THE VIEWPORT (ruling
    2026-10-10). The viewport's corners include the notes and the tables:
    against them every correct Boyland registration spanned 0.39 in y and
    plan_registration.MIN_ANCHOR_SPREAD_FRAC refused them all. Against the
    wall layer the correct pairs span 1.00 x 1.00 (the roof 1.00 x 0.68:
    A-105.01 draws the bulkhead plan beside the roof). Long segments were
    tried as a fallback and span 0.39 again - tables and dimension lines
    are long too - so a sheet with no wall layer has NO plan extent, and
    its spread is not measured (register records that; see there)."""
    from lib.plan_space_layers import ncs_role_of     # it imports this module
    walls = [s for s, layer in sheet.get("att") or () if ncs_role_of(layer) == "wall"]
    if not walls:
        return None
    a = np.asarray(walls, dtype=float).reshape(-1, 2)
    return a.min(0), a.max(0)


def register(arch: dict, mech: dict) -> dict:
    """Translation arch->mech by corner matching, and whether room membership
    may be decided on it (plan_registration tolerances, never changed here).

    A REGISTRATION IS THE BEST PEAK OR IT IS REFUSED (ruling 2026-10-10).
    Residuals cannot tell: they are taken over the anchors matched within
    ANCHOR_MATCH_RADIUS_IN, so for ANY offset the worst is under an inch, and
    the roof's wrong peak had the LOWER rms (0.03in vs 0.80in at the true
    one). So every registration records the anchors its offset holds and
    the best peak offset_census finds, and placement is refused when the
    offset holds under HALF the best - a comparison between two readings,
    not a constant fitted to the pairs measured. Count and spread
    (registration_verdict, against plan_extent) must hold too; spread is a
    condition, not the discriminator - it did not separate either failure.

    A SHEET WITH NO WALL LAYER HAS NO PLAN TO MEASURE SPREAD AGAINST, so
    spread is recorded as not measured and the other conditions still
    decide. Refusing instead would close the geometric pipeline, which
    exists for exactly those sheets and is ruled REPORTED, NOT GATED
    (operator 2026-10-06; test_a_unit_is_answered_or_refused_never_wrong)."""
    A = np.asarray(arch["corners"], dtype=float)
    B = np.asarray(mech["corners"], dtype=float)
    (dx, dy), matched, _b, dist = best_translation(
        A, B, radius_in=reg.ANCHOR_MATCH_RADIUS_IN)
    best_n, best_xy = offset_census(A, B, radius_in=reg.ANCHOR_MATCH_RADIUS_IN)
    n = int(len(dist))
    res = (np.array([inches(x) for x in dist]) if n else np.array([np.inf]))
    rms, mx = float(math.sqrt((res ** 2).mean())), float(res.max())
    refused = []
    if 2 * n < best_n:
        refused.append(f"the offset holds {n} anchors, under half the "
                       f"{best_n} of the best peak at ({best_xy[0]:.1f}, "
                       f"{best_xy[1]:.1f})")
    extent, spread = plan_extent(arch), None
    if extent is not None:
        lo, hi = extent
        if n:
            got = (np.minimum(matched.max(0), hi) - np.maximum(matched.min(0), lo))
            spread = np.clip(got / np.maximum(hi - lo, 1e-9), 0.0, 1.0)
        else:
            spread = np.zeros(2)
    # no wall layer: spread unmeasured, so the verdict judges count and
    # residuals only (a full span stands in for the missing measurement)
    sx, sy = (1.0, 1.0) if spread is None else (float(spread[0]), float(spread[1]))
    verdict, why = reg.registration_verdict(n, sx, sy, rms, mx)
    if verdict != "registered":
        refused.extend(why)
    if not reg.usable_for("room_membership", rms, max_residual_in=mx):
        refused.append(f"RMS {rms:.2f}in over the room-membership tolerance")
    return {"dx": float(dx), "dy": float(dy), "anchors": n,
            "rms_in": rms, "max_in": mx, "usable": not refused,
            "best_peak_anchors": best_n,
            "best_peak": [float(best_xy[0]), float(best_xy[1])],
            "spread": None if spread is None else [float(v) for v in spread],
            "refused": "; ".join(refused) or None}


# ══════════════════════════════════════════════════════════════════════════
# ONE OFFSET RULE FOR EVERY DISCIPLINE PAIR (operator ruling 2026-10-28)
# ══════════════════════════════════════════════════════════════════════════
#
#   "one function, T3's rule (single best peak agreeing with the exact 1pt
#   search, >=8 anchors) for all pairs, with each pair's margin shown on its
#   row. ... No tuned ratio threshold."
#   (superseded in part by Roy's pass-13 scope ruling (2026-11-04); see register_offset R4.)
#
# register_offset is that function, for S->A and P->A (lib.plan_structural,
# lib.plan_stacks). register() above is unchanged: the glyph pass's M->A
# placements keep the rule they were rebuilt under.

#: the second peak is the strongest cell farther than this from the best.
#: Every peak measured on Boyland is NARROW (2pt off, 4-16% of its height):
#: one peak's own shoulder lies within the match radius plus one lattice
#: cell (2.5pt), so 6pt (4 real inches) is beyond any one peak.
SECOND_PEAK_EXCL_PT = 6.0


def peak_census(A, B, span_pt: float = 360.0, radius_in: float = 1.0,
                chunk: int = 64, seed=None) -> dict:
    """offset_census's exact 1pt vote grid, read for its two strongest
    SEPARATED peaks: {"best": (n, (dx, dy)), "second": (n, (dx, dy))}."""
    A, B = np.asarray(A, dtype=float), np.asarray(B, dtype=float)
    r = _pts(radius_in)
    seed = _seed(A, B) if seed is None else np.asarray(seed, dtype=float)
    S = int(span_pt)
    n = 2 * S + 1
    k = np.arange(-int(math.floor(r)), int(math.floor(1 + r)) + 1)
    A = A[np.argsort(A[:, 0], kind="stable")]                 # neighbours are voted together: a chunk meets a narrow strip of B
    x_order = np.argsort(B[:, 0], kind="stable")
    Bx, By = B[x_order, 0], B[x_order, 1]
    room = S + r + 1

    def tally(votes, s):
        # the corners of B a chunk of A can meet at all: a strip of the sheet, then the pairs near each other both ways
        a = A[s:s + chunk]
        i0, i1 = np.searchsorted(Bx, (a[:, 0].min() + seed[0] - room - 1.0, a[:, 0].max() + seed[0] + room + 1.0))
        dx = Bx[None, i0:i1] - a[:, 0, None] - seed[0]
        dy = By[None, i0:i1] - a[:, 1, None] - seed[1]
        near = np.flatnonzero(((np.abs(dx) <= room) & (np.abs(dy) <= room)).ravel())
        who = near // max(i1 - i0, 1)
        dx, dy = dx.ravel()[near], dy.ravel()[near]
        cx, cy = np.floor(dx).astype(np.int64), np.floor(dy).astype(np.int64)
        base = (who * n + cx + S) * n + cy + S
        ex, ey = ([(c + i) - d for i in k] for c, d in ((cx, dx), (cy, dy)))
        in_x, in_y = ([np.abs(c + i) <= S for i in k] for c in (cx, cy))
        key = []
        for i, j, at in _within(ex, ey, r):
            at = at[in_x[i][at] & in_y[j][at]]
            key.append(base[at] + (k[i] * n + k[j]))
        # one vote per (corner, cell): the distinct (corner, cell) pairs, found
        # by sorting the keys once in the narrowest integer that holds them
        # (np.unique sorts 64-bit keys and returns more than is asked: 86 s of
        # Baily's stacks stage was that call)
        key = np.concatenate(key).astype(np.int32 if chunk * n * n < 2 ** 31 else np.int64)
        if len(key):
            key.sort()
            first = np.empty(len(key), dtype=bool)
            first[0] = True
            np.not_equal(key[1:], key[:-1], out=first[1:])
            np.add.at(votes, key[first] % (n * n), 1)
    votes = _tally_chunks(range(0, len(A), chunk), tally, n * n)
    g = votes.reshape(n, n)
    bi, bj = np.unravel_index(int(np.argmax(g)), g.shape)
    ii, jj = np.ogrid[:n, :n]
    masked = np.where(np.hypot(ii - bi, jj - bj) > SECOND_PEAK_EXCL_PT, g, -1)
    si, sj = np.unravel_index(int(np.argmax(masked)), g.shape)

    def at(i, j):
        return (float(seed[0] + i - S), float(seed[1] + j - S))
    return {"best": (int(g[bi, bj]), at(bi, bj)),
            "second": (max(int(masked[si, sj]), 0), at(si, sj))}


#: two drawings whose lines run this far apart in direction (degrees) are not drawn the same way round: at 0.1 degree the far end of a
#: 1000 pt plan is 1.7 pt off, more than the match radius
TILT_MAX_DEG = 0.1


def line_directions(segs) -> List[float]:
    """The directions (degrees, 0 to 90; square to it is the same) that each hold a quarter of a drawing's line length, the longest
    first; none when no direction leads. A plan filled with slanted hatching has two: its hatching's and its walls'."""
    s = np.asarray(segs if segs is not None else (), dtype=float).reshape(-1, 4)
    d = s[:, 2:] - s[:, :2]
    ln = np.hypot(d[:, 0], d[:, 1])
    ok = ln >= 6.0                              # a short stroke's direction is its rounding
    if int(ok.sum()) < 20:
        return []
    ang, w = np.degrees(np.arctan2(d[ok, 1], d[ok, 0])) % 90.0, ln[ok]
    h = np.bincount(np.rint(ang / 0.05).astype(int) % 1800, weights=w, minlength=1800)
    near = h + np.roll(h, 1) + np.roll(h, -1)
    out: List[float] = []
    for _ in range(4):
        k = int(np.argmax(near))
        if near[k] < 0.25 * w.sum():
            break
        off = (ang - k * 0.05 + 45.0) % 90.0 - 45.0
        m = np.abs(off) <= 0.1
        out.append(float((k * 0.05 + np.average(off[m], weights=w[m])) % 90.0))
        near[(k + np.arange(-20, 21)) % 1800] = 0.0         # the next one is another direction, a degree away or more
    return out


def register_offset(arch: dict, other: dict, *, coarse_pt: Optional[float] = None,
                    span_pt: float = 360.0) -> dict:
    """Translation arch -> other (other = arch + d) between two sheets
    ALREADY PAIRED BY TITLE (the fit never picks a floor), and whether it
    may be used. `arch` / `other` are load_sheet dicts ("corners").

    USABLE (one rule, any discipline; operator 2026-10-28):
      R1  the offset best_translation finds IS the exact census' best peak:
          within one match radius of it (the pre-#743 4pt search put S-104
          on A-103 45pt off, residuals under an inch - refused here)
      R2  that peak is SINGLE: the strongest cell beyond SECOND_PEAK_EXCL_PT
          holds fewer anchors (a tie is two placements the drawings support
          equally)
      R3  at least plan_registration.MIN_ANCHORS anchors
      R4  (lib.plan_registration_confidence, the one ratio rule) the best peak
          holds at least MIN_ANCHOR_FRACTION of the smaller sheet's corners
          and beats the second peak by MIN_MARGIN; a count or margin that
          cannot be measured FAILS CLOSED (refused). `margin` is still shown
          on every row. Residuals decide nothing.
      R5  best and second are the best and second of EVERY place where the two
          plans overlap (lib.plan_lineup), not of the window about their
          middles: a legend or a title strip moves a middle by feet
      R6  the plan as drawn fits clearly better (plan_lineup.clearly_more) than turned or
          mirrored, and its lines run the architect's way (TILT_MAX_DEG): else
          the sheet is refused and `turned` says how it is drawn
    No ratio threshold: `margin` (best / second) is reported, never compared.
    (superseded in part by Roy's pass-13 scope ruling (2026-11-04): R4 above.)
    Residuals are recorded and decide nothing (usable_for cannot fail: they
    are taken within ANCHOR_MATCH_RADIUS_IN).

    Returns {"dx", "dy", "anchors", "corners_arch", "corners_other",
    "anchor_fraction", "rms_in", "max_in", "best_peak_anchors",
    "best_peak": [x, y], "second_peak_anchors", "second_peak": [x, y],
    "margin", "offset_from_best_pt", "sweep", "usable", "refused"}.
    `coarse_pt` runs the old search (tests); `span_pt` narrows the window."""
    A = np.asarray(arch["corners"], dtype=float).reshape(-1, 2)
    B = np.asarray(other["corners"], dtype=float).reshape(-1, 2)
    out: Dict[str, Any] = {"dx": None, "dy": None, "anchors": 0, "usable": False,
                           "margin": None, "corners_arch": int(len(A)),
                           "corners_other": int(len(B)), "anchor_fraction": None}
    if len(A) < reg.MIN_ANCHORS or len(B) < reg.MIN_ANCHORS:
        out["refused"] = f"too few corners to register ({len(A)} / {len(B)})"
        return out
    kw = {} if coarse_pt is None else {"coarse_pt": coarse_pt}
    from lib import plan_lineup as LU
    from lib.plan_registration_confidence import MIN_ANCHOR_FRACTION, MIN_MARGIN
    r_pt = _pts(reg.ANCHOR_MATCH_RADIUS_IN)
    c = peak_census(A, B, span_pt=span_pt, radius_in=reg.ANCHOR_MATCH_RADIUS_IN)
    at = _seed(A, B)
    out_of = LU.places(A, B, r_pt, n=1, floor=c["second"][0], skip=(at, span_pt))
    if out_of and out_of[0][0] > c["best"][0]:              # the best place of all lies outside the window: the window goes there
        at = np.asarray(out_of[0][1], dtype=float)
        c = peak_census(A, B, span_pt=span_pt, radius_in=reg.ANCHOR_MATCH_RADIUS_IN, seed=at)
        out_of = LU.places(A, B, r_pt, n=1, floor=c["second"][0], skip=(at, span_pt))
        kw["seed"] = at
    (bn, bxy), (sn, sxy) = c["best"], c["second"]
    if out_of and out_of[0][0] > sn and math.dist(out_of[0][1], bxy) > SECOND_PEAK_EXCL_PT:
        sn, sxy = out_of[0]
    (dx, dy), _m, _b, dist = best_translation(A, B, span_pt=span_pt,
                                              radius_in=reg.ANCHOR_MATCH_RADIUS_IN, **kw)
    n = int(len(dist))
    res = np.array([inches(x) for x in dist]) if n else np.array([np.inf])
    off_best = float(math.hypot(dx - bxy[0], dy - bxy[1]))
    refused = []
    if off_best > _pts(reg.ANCHOR_MATCH_RADIUS_IN):
        refused.append(f"the offset ({dx:.1f}, {dy:.1f}) holds {n} anchors and is "
                       f"{off_best:.1f}pt from the best peak ({bxy[0]:.1f}, {bxy[1]:.1f}), "
                       f"which holds {bn}")
    if sn >= bn:
        refused.append(f"two peaks tie: {bn} anchors at ({bxy[0]:.1f}, {bxy[1]:.1f}) and "
                       f"{sn} at ({sxy[0]:.1f}, {sxy[1]:.1f})")
    if n < reg.MIN_ANCHORS:
        refused.append(f"only {n} anchors, need {reg.MIN_ANCHORS}")
    # R4: the conservative confidence pair (anchor fraction >= MIN_ANCHOR_FRACTION
    # AND margin >= MIN_MARGIN) refuses here, the one place every consumer
    # reads register_offset. Counts are recorded; a missing count or margin
    # FAILS CLOSED (confident False -> refused).
    from lib.plan_registration_confidence import confidence as _confidence
    _c = _confidence({"best_peak_anchors": bn, "second_peak_anchors": sn,
                      "margin": (bn / sn) if sn else None,   # unrounded: 1.2995 must not round up to the floor
                      "usable": not refused}, int(len(A)), int(len(B)))
    if not _c["confident"]:
        refused.extend("registration not confident: " + r for r in _c["reasons"])
    out["anchor_fraction"] = _c["fraction"]
    turned = None
    ta, tb = line_directions(arch.get("segs")), line_directions(other.get("segs"))
    apart = sorted((b - a) % 90.0 for a in ta for b in tb)
    slanted = [d for d in apart if TILT_MAX_DEG < d < 90.0 - TILT_MAX_DEG]
    # a sheet with hatching shares a direction with a plan that really is turned the hatching's way: laid out by each of those turns too
    tilts = [] if len(slanted) == len(apart) else [d for i, d in enumerate(slanted) if not i or d - slanted[i - 1] > TILT_MAX_DEG]
    wn, how = LU.other_ways(A, B, r_pt, floor=max(int(bn / 1.5), reg.MIN_ANCHORS), tilts=tilts)
    if how and wn >= MIN_MARGIN * bn and wn >= MIN_ANCHOR_FRACTION * min(len(A), len(B)):
        turned = how
    elif how and not refused and not LU.clearly_more(bn, wn):
        out["hand_open"] = True                     # the one thing that is open (plan_align.checked_shift, `picture`)
        refused.append(f"which way round the sheet is drawn is not proven: {bn} anchors as drawn, {wn} when it is {how}")
    if apart and len(slanted) == len(apart):
        turned = turned or "turned by a few degrees"
    if turned:
        out.pop("hand_open", None)
        refused.insert(0, f"the sheet is drawn {turned} against the architect's plan")
        out["turned"] = turned
    out.update({"dx": float(dx), "dy": float(dy), "anchors": n,
                "rms_in": float(math.sqrt((res ** 2).mean())), "max_in": float(res.max()),
                "best_peak_anchors": bn, "best_peak": [bxy[0], bxy[1]],
                "second_peak_anchors": sn, "second_peak": [sxy[0], sxy[1]],
                "margin": round(bn / sn, 3) if sn else None,
                "offset_from_best_pt": round(off_best, 2),
                "sweep": f"exact 1pt census of every place the plans overlap, radius "
                         f"{reg.ANCHOR_MATCH_RADIUS_IN}in",
                "usable": not refused, "refused": "; ".join(refused) or None})
    return out


def matched_anchors(arch: dict, mech: dict, registration: dict):
    """(arch corners, mech corners), pairwise: the anchors `registration`'s
    offset matches within ANCHOR_MATCH_RADIUS_IN - the same set register()
    and register_offset() took their residuals over (best_translation's
    final match)."""
    A = np.asarray(arch["corners"], dtype=float).reshape(-1, 2)
    B = np.asarray(mech["corners"], dtype=float).reshape(-1, 2)
    if not len(A) or not len(B):
        return A[:0], B[:0]
    d, jj = cKDTree(B).query(A + np.array([registration["dx"], registration["dy"]]),
                             distance_upper_bound=_pts(reg.ANCHOR_MATCH_RADIUS_IN))
    ok = np.isfinite(d)
    return A[ok], B[jj[ok]]
