"""Cast-in-place concrete structure, read from a framing plan that has NO layer names.

plan_structural reads the cold-formed-steel framing of a layered set. A concrete
building's framing plan is a different drawing: the columns, the shear walls, the
beams and the slab openings are plain strokes on a sheet whose PDF carries no layer
names at all, over an architectural underlay in light grey. This module reads that
drawing from its geometry alone. Nothing here looks at a layer name or a colour
number: a stroke is "ink" when it is dark, "underlay" when it is light, and a
shape is concrete when its OWN drawing says so.

── WHAT THE PLAN DRAWS (Baily, ST S-200..S-206; measured) ────

  column      a closed rectangle (or a skewed one: a few degrees off the sheet
              axes along a skewed facade) in the heavy outline pen, with the
              concrete speckle (tiny triangles, hairline pen) inside. 12x24 and
              12x30 in. A column that stops under this slab is drawn dashed with
              a diagonal hatch: `drawn_as` "below".
  wall        a closed rectilinear outline in the same pen, speckled, often one
              outline around a whole core (a U or a ring: three or four walls
              drawn as ONE closed path). Split into its limbs here, one row each.
  beam        a dashed rectangle (dashes are filled slivers, not pen dashes), its
              ends hatched where it bears on what is below.
  opening     a closed rectangle in the light pen crossed by both diagonals
              (STAIR OPNG., ELEV OPNG., OPNG.).
  rebar       heavy lines running across and through members. NEVER a member:
              only a CLOSED outline with concrete texture inside is read.
  text        stroke lettering, not text. The marks (SW-1A, CB-7, the column
              bubble numbers) are therefore NOT READ: `tag` is None and the
              attrs say why. A tag is never guessed.

── WHAT IS NEVER GUESSED ─────────────────────────────────────────────────────

  A member is stored only when its OWN outline closes and its OWN texture is
  there. A closed outline without texture, a rectangle that is neither column
  nor wall by its measured size, a polygon that is not rectilinear in any one
  rotation: left out and COUNTED in `skipped` with the reason, never silently.

Pure: a PlanPage in, rows out. No database, no network.
"""
from __future__ import annotations

import math
import re
from collections import defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from lib import plan_explained
from lib import plan_fill_styles
from lib import plan_scheduled_beams
from lib import plan_unread
from lib.plan_member_marks import census as member_census, parse_mark, _dist_to

#: a stroke/fill is ink when its mean channel is at most this (0-255)
DARK_MAX = 90.0
#: ... underlay when it is between these (light grey; white is a mask, not ink)
UNDERLAY_MIN, UNDERLAY_MAX = 200.0, 250.0
#: outline pen: a member's outline is at least this wide (pt); hairline detail is not an outline
OUTLINE_MIN_PT = 0.5
#: concrete speckle: a hairline piece no larger than this (pt) - measured 0.1-1.7pt
SPECKLE_MAX_PT = 3.0
SPECKLE_PEN_MAX = 0.2
#: a closed outline needs this many speckle pieces inside to be concrete (a 12x24 in column
#: holds 6-40; a note box and a dimension box hold none)
SPECKLE_MIN = 3
#: a hatch stroke: hairline, mid grey
HATCH_LUM = (100.0, 200.0)
HATCH_MIN = 3
#: corners meet within this (pt); an edge is straight within this
CLOSE_PT = 0.5
#: a round member: at least this many straight sides, corners on one radius within the tolerance, no boundary point
#: further inside than this share of the radius (the chord of a 12-sided polygon is 0.966)
ROUND_MIN_SIDES = 12
ROUND_TOL_PT = 0.4
ROUND_TOL_SHARE = 0.02
ROUND_CHORD = 0.96
#: the points of the circle a round member is stored and clashed as
#: texture pieces this far apart (inches; points when the sheet prints no scale) are one patch of concrete texture
SPECKLE_LINK_IN = 8.0
SPECKLE_LINK_PT = 9.0
#: a skipped shape accounts for the texture within it only when no longer than this; a longer one (a frame, a slab) is also
TEXTURE_ACCOUNT_MAX_IN = 60.0
#: an unread area: this far round each of its pieces, rastered in cells of AREA_CELL_IN
AREA_PAD_IN = 4.0
#: a dotted line: all dots, this thin, where at least this share of the sheet's pieces are not dots
DOTTED_MIXED_SHARE = 0.2
#: a dotted line has ONE row of dots: across its own direction they stand within this. Two rows are a width, and a width between long
#: edges is a wall
DOTTED_ROW_IN = 1.0
AREA_CELL_IN = 2.0
#: a kind of piece is concrete fill when the sheet's read members hold at least KIND_MIN of it, and this share of theirs
KIND_MIN = 3
KIND_SHARE = 0.003
KIND_SAMPLE_MIN = 12
ROUND_POINTS = 32
STRAIGHT_PT = 0.15
#: edges are square to each other within this many degrees
SQUARE_DEG = 1.2
#: a member smaller than this in either side (real inches) is not a member
MIN_SIDE_IN = 4.0
#: COLUMN: both sides at most this many real inches and the long side at most this
#: many times the short (measured: columns 12x24, 12x30 = 2.0 and 2.5; walls start at 12.9)
COLUMN_MAX_IN = 48.0
COLUMN_ASPECT_MAX = 4.0
#: WALL: the long side at least this many times the thickness, thickness at most this
WALL_ASPECT_MIN = 4.0
WALL_THICK_MAX_IN = 30.0
#: an opening's diagonals are drawn over at least this share of their length (a label sits on
#: the middle of each one)
DIAG_COVER_MIN = 0.4
DIAG_ON_PT = 0.8

_SCALE = re.compile(r"^(\d+)(?:/(\d+))?\"(=1?.*)?$")


# ══════════════════════════════════════════════════════════════════════════
# scale
# ══════════════════════════════════════════════════════════════════════════

#: the scales a drawing is made at (inches of paper to the foot), and each one's note with its stroke lost by the PDF's text (`316" = 1'-0"`).
#: No other number is a scale. 12 is not told apart (1/2 or full size)
_KNOWN_SCALES = {(n, d) for n, d in ((1, 1), (3, 1), (6, 1), (12, 1), (3, 4), (1, 2), (3, 8), (1, 4), (3, 16), (1, 8), (3, 32), (1, 16), (3, 64), (1, 32), (1, 64))}
_NO_STROKE = {int(f"{n}{d}"): (n, d) for n, d in _KNOWN_SCALES if d > 1 and (n, d) != (1, 2)}


def printed_scales(page) -> set:
    """The different scales the sheet prints ('3/16"' '=' "1'-0\""), as page points per real inch."""
    words = list(page.directed_words)
    seen = set()
    for i, (t, *_r) in enumerate(words):
        m = _SCALE.match(t)
        if not m:
            continue
        # `3/16" = 1'-0"`, `1/4" =1'-0"` and `1/4"=1'-0"` are one note, however the words were cut
        if not m.group(3) and not any(w[0] == "=" or re.match(r"=1'", w[0]) for w in words[i + 1:i + 4]):
            continue
        num, den = int(m.group(1)), int(m.group(2) or 1)
        if not m.group(2):
            num, den = _NO_STROKE.get(num, (num, den))
        if (num, den) in _KNOWN_SCALES:
            seen.add(72.0 * (num / den) / 12.0 * getattr(page, "scale_k", 1.0))
    return seen


def sheet_pt_per_in(page) -> Optional[float]:
    """Page points per REAL inch, from the scale the sheet prints. None when the sheet prints none or prints two different
    ones: sizes are then unknown."""
    seen = printed_scales(page)
    return seen.pop() if len(seen) == 1 else None


# ══════════════════════════════════════════════════════════════════════════
# geometry
# ══════════════════════════════════════════════════════════════════════════

def _lum(c) -> float:
    return float(sum(c[:3]) / 3.0) if c else 255.0


def _loop(d: dict) -> Optional[List[Tuple[float, float]]]:
    """The vertices of a path that is ONE closed run of straight segments, else None."""
    items = d["items"]
    if len(items) < 3 or any(it[0] != "l" for it in items):
        return None
    pts = [tuple(items[0][1])]
    for it in items:
        if math.dist(it[1], pts[-1]) > CLOSE_PT:
            return None
        pts.append(tuple(it[2]))
    if math.dist(pts[0], pts[-1]) > CLOSE_PT:
        return None
    return pts[:-1]


#: the ends of an outline that miss each other by this much (inches on the building), and by no more than this share of its shorter side, are one
#: corner drawn a little short or a little long
NEARLY_IN, NEARLY_SHARE = 4.0, 0.34


def _run_points(d: dict) -> Optional[List[Tuple[float, float]]]:
    """The points of a path that is one unbroken run of three straight lines or more, its start and its end both; else None."""
    items = d["items"]
    if len(items) < 3 or any(it[0] != "l" for it in items):
        return None
    pts = [tuple(items[0][1])]
    for it in items:
        if math.dist(it[1], pts[-1]) > CLOSE_PT:
            return None
        pts.append(tuple(it[2]))
    return pts


def _nearly_closed(d: dict, ppi: Optional[float]) -> Optional[List[Tuple[float, float]]]:
    """The vertices of an outline whose two ends miss each other by a little (_loop takes only one that closes): its two end lines are drawn on, or cut
    back, to the corner where they cross. None when the gap is not small, or the shape closed that way is not square in any one rotation."""
    pts = _run_points(d)
    if pts is None or ppi is None:
        return None
    x0, y0, x1, y1 = _poly_box(pts)
    gap = math.dist(pts[0], pts[-1])
    if not CLOSE_PT < gap <= min(NEARLY_IN * ppi, NEARLY_SHARE * min(x1 - x0, y1 - y0)):
        return None
    (ax, ay), (bx, by), (cx, cy), (ex, ey) = pts[0], pts[1], pts[-1], pts[-2]              # the first line runs a-b, the last e-c
    ux, uy, vx, vy = bx - ax, by - ay, cx - ex, cy - ey
    cross = ux * vy - uy * vx
    if abs(cross) > 0.2 * math.hypot(ux, uy) * math.hypot(vx, vy):
        t = ((ex - ax) * vy - (ey - ay) * vx) / cross
        corner = (ax + t * ux, ay + t * uy)
        if math.dist(corner, pts[0]) > gap + CLOSE_PT or math.dist(corner, pts[-1]) > gap + CLOSE_PT:
            return None
        ring = [corner] + pts[1:-1]
    else:
        ring = pts                                                    # both end lines lie on the same side of the shape
    return ring if len(simplify(ring)) >= 4 and rect_angle(simplify(ring)) is not None else None


def _closed_runs(d: dict) -> List[dict]:
    """Every closed run of a path, straight or curved: {"vertices", "samples" (boundary points, curves and edge middles
    included), "curved"}. A path may hold several. A run that does not return to its start is not an outline."""
    runs: List[list] = []
    end = None
    for it in d["items"]:
        if it[0] not in ("l", "c"):
            continue
        if end is None or math.dist(it[1], end) > CLOSE_PT:
            runs.append([])
        runs[-1].append(it)
        end = it[-1]
    out = []
    for run in runs:
        if len(run) < 2 or math.dist(run[0][1], run[-1][-1]) > CLOSE_PT:
            continue
        vertices, samples, curved = [], [], False
        for it in run:
            vertices.append((float(it[1][0]), float(it[1][1])))
            if it[0] == "l":
                samples += [vertices[-1], ((it[1][0] + it[2][0]) / 2.0, (it[1][1] + it[2][1]) / 2.0)]
            else:
                curved = True
                for k in range(8):
                    t = k / 8.0
                    w = ((1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t ** 3)
                    samples.append(tuple(sum(w[i] * it[i + 1][a] for i in range(4)) for a in (0, 1)))
        if area(samples) > 1.0:
            out.append({"vertices": vertices, "samples": samples, "curved": curved})
    return out


def _circle_of(run: dict) -> Optional[Tuple[float, float, float]]:
    """(cx, cy, r) when the run is a clean circle: curves, or at least ROUND_MIN_SIDES straight sides, every corner on one
    radius and no part of the boundary cutting inside it by more than the chord of such a polygon. Else None."""
    pts = run["samples"]
    if not run["curved"] and len(run["vertices"]) < ROUND_MIN_SIDES:
        return None
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    cx, cy = (min(xs) + max(xs)) / 2.0, (min(ys) + max(ys)) / 2.0
    on = run["samples"] if run["curved"] else run["vertices"]
    rs = [math.hypot(x - cx, y - cy) for x, y in on]
    r = max(rs)
    tol = max(ROUND_TOL_PT, ROUND_TOL_SHARE * r)
    if r - min(rs) > (max(tol, 0.04 * r) if run["curved"] else tol):
        return None
    if min(math.hypot(x - cx, y - cy) for x, y in pts) < ROUND_CHORD * r - tol:
        return None
    # a curved circle's radius is its box's (an arc drawn as one curve bulges a little); a polygon's is its corners'
    return cx, cy, ((max(xs) - min(xs)) + (max(ys) - min(ys))) / 4.0 if run["curved"] else sum(rs) / len(rs)


def _run_box(run: dict) -> Tuple[float, float, float, float]:
    return _poly_box(run["samples"])


def simplify(pts: Sequence[Tuple[float, float]]) -> List[Tuple[float, float]]:
    """Drop repeated vertices and vertices that lie on the line between their neighbours."""
    out = [tuple(p) for p in pts]
    changed = True
    while changed and len(out) > 3:
        changed = False
        for i in range(len(out)):
            a, b, c = out[i - 1], out[i], out[(i + 1) % len(out)]
            if math.dist(a, b) < CLOSE_PT:
                del out[i]
                changed = True
                break
            ac = math.dist(a, c)
            if ac > 1e-9 and abs((c[0] - a[0]) * (a[1] - b[1]) - (a[0] - b[0]) * (c[1] - a[1])) / ac <= STRAIGHT_PT:
                del out[i]
                changed = True
                break
    return out


def area(pts) -> float:
    a = 0.0
    for i in range(len(pts)):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % len(pts)]
        a += x1 * y2 - x2 * y1
    return abs(a) / 2.0


def rect_angle(pts) -> Optional[float]:
    """The one angle (deg, 0-90) every edge of a rectilinear polygon lies at or square to; None
    when the polygon is not rectilinear in any single rotation."""
    n = len(pts)
    if n < 4 or n % 2:
        return None
    edges = [(pts[(i + 1) % n][0] - pts[i][0], pts[(i + 1) % n][1] - pts[i][1]) for i in range(n)]
    lens = [math.hypot(*e) for e in edges]
    k = max(range(n), key=lambda i: lens[i])
    th = math.degrees(math.atan2(edges[k][1], edges[k][0])) % 90.0
    for e, L in zip(edges, lens):
        if L < CLOSE_PT:
            continue
        d = (math.degrees(math.atan2(e[1], e[0])) - th) % 90.0
        if min(d, 90.0 - d) > SQUARE_DEG:
            return None
    return th


def _rot(pts, th_deg, inv=False):
    c, s = math.cos(math.radians(th_deg)), math.sin(math.radians(th_deg))
    if inv:
        s = -s
    return [(x * c + y * s, -x * s + y * c) for x, y in pts]


def inside(poly: Sequence[Tuple[float, float]], pts: np.ndarray) -> np.ndarray:
    """Even-odd point-in-polygon for an (n, 2) array."""
    if not len(pts):
        return np.zeros(0, dtype=bool)
    x, y = pts[:, 0], pts[:, 1]
    res = np.zeros(len(pts), dtype=bool)
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if y1 == y2:
            continue
        cond = ((y1 > y) != (y2 > y)) & (x < (x2 - x1) * (y - y1) / (y2 - y1) + x1)
        res ^= cond
    return res


def split_rectilinear(pts, th_deg, tol: float = 0.6) -> List[Tuple[float, float, float, float]]:
    """A rectilinear polygon as non-overlapping rectangles in the frame rotated by th, longest
    first: the limbs of a U, an L or a ring. (x0, y0, x1, y1) in the ROTATED frame."""
    r = _rot(pts, th_deg)
    def uniq(vs):
        vs = sorted(vs)
        out = [vs[0]]
        for v in vs[1:]:
            if v - out[-1] > tol:
                out.append(v)
        return out
    xs, ys = uniq([p[0] for p in r]), uniq([p[1] for p in r])
    nx, ny = len(xs) - 1, len(ys) - 1
    if nx < 1 or ny < 1 or nx * ny > 400:
        return []
    cells = np.zeros((nx, ny), dtype=bool)
    for i in range(nx):
        cx = np.array([[(xs[i] + xs[i + 1]) / 2, (ys[j] + ys[j + 1]) / 2] for j in range(ny)])
        cells[i] = inside(r, cx)
    out = []
    while cells.any():
        best = None
        for i0 in range(nx):
            for j0 in range(ny):
                if not cells[i0, j0]:
                    continue
                for i1 in range(i0, nx):
                    for j1 in range(j0, ny):
                        if not cells[i0:i1 + 1, j0:j1 + 1].all():
                            break
                        w, h = xs[i1 + 1] - xs[i0], ys[j1 + 1] - ys[j0]
                        key = (max(w, h), w * h)
                        if best is None or key > best[0]:
                            best = (key, i0, j0, i1, j1)
        _k, i0, j0, i1, j1 = best
        cells[i0:i1 + 1, j0:j1 + 1] = False
        out.append((xs[i0], ys[j0], xs[i1 + 1], ys[j1 + 1]))
    return out


# ══════════════════════════════════════════════════════════════════════════
# the page's ink, once
# ══════════════════════════════════════════════════════════════════════════

def _piece_kind(d: dict) -> tuple:
    """What one hairline piece is: how many strokes, whether they close, and its size (the longer side, to half a point)."""
    it = d["items"]
    x0, y0, x1, y1 = d["rect"]
    closed = len(it) >= 3 and it[0][0] == "l" and math.dist(it[0][1], it[-1][-1]) <= CLOSE_PT
    return (min(len(it), 4), bool(closed), int(round(2 * max(x1 - x0, y1 - y0))))


#: a layer whose name says it holds the concrete columns or walls of this level, and layers that never hold a member
_CONC_LAYER = re.compile(r"CONC(?:RETE)?(?![A-Z])")
_MEMBER_LAYER = re.compile(r"COLUMN|WALL|(?<![A-Z])COLS?(?![A-Z])")
_NO_MEMBER_LAYER = re.compile(r"BELOW|ABOVE|DEMO|(?<![A-Z])EXIST|SECTION|REBAR|FOOT|FNDN|FOUNDATION|HATCH|TEXT|DIM|ANNO|TAG|MARK|SCHED|EDGE|SLAB|OPEN")
_OTHER_INK = re.compile(r"TEXT|DIM(?![A-Z])|DIMENSION|ANNO|PROPERTY|ADJ_|ADJACENT|REBAR|STRESS|TITLE|TTLB|(?<![A-Z])GRID|COORDINATE|VIEWPORT|VPORT|SYMBOL|LEADER")


def _bare_layer(name) -> str:
    return re.sub(r"[_\-.\s]+", "_", str(name or "").split("|")[-1].upper())


def names_concrete_members(layer) -> bool:
    b = _bare_layer(layer)
    return bool(_CONC_LAYER.search(b) and _MEMBER_LAYER.search(b) and not _NO_MEMBER_LAYER.search(b))


class _Members:
    """A layered sheet without the ink its layers call lettering, dimensions, bars, grid and property lines."""

    def __init__(self, page):
        self._page = page
        self.drawings = [d for d in page.drawings if not _OTHER_INK.search(_bare_layer(d.get("layer")))]

    def __getattr__(self, name):
        return getattr(self._page, name)


def _ink(page, by_layer: bool = True) -> Dict[str, Any]:
    """Everything the readers below ask of the drawing, gathered in one pass."""
    named: Dict[tuple, str] = {}
    outlines, speckle, hatch, segs = [], [], [], []
    rounds, unread, kinds, left_open, tiny = [], [], [], [], []
    ppi = sheet_pt_per_in(page) if hasattr(page, "directed_words") else None
    for d in page.drawings:
        col = d.get("colour")
        lum = _lum(col)
        w = d.get("width")
        filled = d.get("filled")
        items = d["items"]
        x0, y0, x1, y1 = d["rect"]
        if lum <= DARK_MAX and w and not filled:
            if w <= SPECKLE_PEN_MAX and max(x1 - x0, y1 - y0) <= SPECKLE_MAX_PT:
                speckle.append(((x0 + x1) / 2, (y0 + y1) / 2))
                kinds.append(_piece_kind(d))
            elif w >= OUTLINE_MIN_PT:
                lp = _loop(d) or _nearly_closed(d, ppi)
                runs = _closed_runs(d)
                circle = _circle_of(runs[0]) if len(runs) == 1 else None
                if circle is not None:
                    rounds.append((circle, w, _run_box(runs[0])))
                elif lp is not None:
                    outlines.append((simplify(lp), w, d["rect"]))
                    if by_layer and names_concrete_members(d.get("layer")):
                        named[tuple(d["rect"])] = d["layer"]
                else:
                    unread += [(r, _run_box(r), "curves" if r["curved"] else "one of several outlines in one path") for r in runs]
                    if by_layer and not runs and names_concrete_members(d.get("layer")) and (_run_points(d) or ()):
                        left_open.append(_run_points(d))
            for it in items:
                if it[0] == "l" and (w >= 0.3 or math.dist(it[1], it[2]) >= 3.0):
                    segs.append((it[1][0], it[1][1], it[2][0], it[2][1]))
        elif HATCH_LUM[0] <= lum <= HATCH_LUM[1] and w and w <= SPECKLE_PEN_MAX and not filled:
            for it in items:
                if it[0] == "l" and math.dist(it[1], it[2]) >= 2.0:
                    hatch.append((it[1][0], it[1][1], it[2][0], it[2][1]))
    if by_layer:                     # the dots of a fill may lie on the layer of the lettering: every small piece of the sheet
        for d in (page._page if isinstance(page, _Members) else page).drawings:
            x0, y0, x1, y1 = d["rect"]
            if d.get("width") and not d.get("filled") and max(x1 - x0, y1 - y0) <= SPECKLE_MAX_PT:
                tiny.append(((x0 + x1) / 2, (y0 + y1) / 2))
    for d in page.drawings:          # closed shapes in a pen the reader does not take as a concrete outline
        w = d.get("width")
        if _lum(d.get("colour")) <= DARK_MAX and w and not d.get("filled") and w >= OUTLINE_MIN_PT:
            continue
        unread += [(r, _run_box(r), "a pen the reader does not take as a concrete outline (thin, light or filled)")
                   for r in _closed_runs(d)]
    return {"named": named, "kinds": kinds, "rounds": rounds, "unread": unread, "left_open": left_open, "tiny": np.array(tiny, dtype=float).reshape(-1, 2), "outlines": outlines, "speckle": np.array(speckle, dtype=float).reshape(-1, 2),
            "hatch": np.array(hatch, dtype=float).reshape(-1, 4),
            "segs": np.array(segs, dtype=float).reshape(-1, 4)}


def _count_inside(poly, arr: np.ndarray, mids: bool = False) -> int:
    if not len(arr):
        return 0
    xs, ys = (arr[:, 0], arr[:, 1]) if not mids else ((arr[:, 0] + arr[:, 2]) / 2, (arr[:, 1] + arr[:, 3]) / 2)
    lo = np.min(poly, axis=0)
    hi = np.max(poly, axis=0)
    sel = (xs >= lo[0]) & (xs <= hi[0]) & (ys >= lo[1]) & (ys <= hi[1])
    if not sel.any():
        return 0
    p = np.stack([xs[sel], ys[sel]], 1)
    return int(inside(poly, p).sum())


# ══════════════════════════════════════════════════════════════════════════
# members
# ══════════════════════════════════════════════════════════════════════════

TAG_WHY = ("printed as stroke lettering (the sheet has no text layer for it): not read, "
           "never guessed")


def _sides(rect_rot) -> Tuple[float, float]:
    x0, y0, x1, y1 = rect_rot
    return x1 - x0, y1 - y0


def _member_row(kind: str, poly, th: float, ppi: Optional[float], *, speckle: int, hatch: int,
                width: float, drawn_as: str = "at_level", extra: Optional[dict] = None) -> dict:
    xs = _rot(poly, th)
    a, b = _sides((min(p[0] for p in xs), min(p[1] for p in xs), max(p[0] for p in xs), max(p[1] for p in xs)))
    L, T = max(a, b), min(a, b)
    inch = (lambda v: round(v / ppi, 1)) if ppi else (lambda v: None)
    attrs = {"material": "concrete", "drawn_as": drawn_as, "length_in": inch(L), "thickness_in": inch(T),
             "skew_deg": round(th if th <= 45 else th - 90, 2), "tag_reason": TAG_WHY}
    if kind == "column":
        attrs.update(size_in=f"{inch(T):g}x{inch(L):g}" if ppi else None)
    if extra:
        attrs.update(extra)
    return {"element": kind, "polygon": [[round(x, 2), round(y, 2)] for x, y in poly], "tag": None,
            "attrs": attrs,
            "evidence": {"layer": None, "speckle_pieces": speckle, "hatch_strokes": hatch,
                         "outline_pen_pt": width}}


def _box_size(box, ppi) -> dict:
    """The `box` ([x0, y0, x1, y1], the sheet's own coordinates) and `size_in` ([w, h] inches at the verified scale, None when
    the sheet prints none) of a skipped entry. A box is None only where the reader never saw a shape."""
    if box is None:
        return {"box": None, "size_in": None}
    b = [round(float(v), 1) for v in box]
    return {"box": b, "size_in": ([round((b[2] - b[0]) / ppi, 1), round((b[3] - b[1]) / ppi, 1)] if ppi else None)}


def _shape(poly) -> dict:
    """The drawn outline of a skipped shape, kept with its box: what it covers is its own shape, not the box round it."""
    return {"shape": [[round(float(x), 1), round(float(y), 1)] for x, y in poly]}


def _poly_box(poly):
    return (min(p[0] for p in poly), min(p[1] for p in poly), max(p[0] for p in poly), max(p[1] for p in poly))


def read_members(page, ink: Optional[dict] = None) -> Dict[str, Any]:
    """Columns and shear walls drawn solid at this level, from closed textured outlines.
    {"elements": [...], "skipped": [{"what", "why", "at"}]}."""
    ink = ink or _ink(page)
    ppi = sheet_pt_per_in(page)
    els: List[dict] = []
    skipped: List[dict] = []
    seen = {}
    joined: Dict[str, list] = {}
    for poly, w, rect in ink["outlines"]:
        n = len(poly)
        sp = _count_inside(poly, ink["speckle"])
        layer = (ink.get("named") or {}).get(tuple(rect))      # its layer's name says concrete column or wall: no texture is needed to say so
        if n < 4 or n > 24:
            if sp >= SPECKLE_MIN or layer:
                skipped.append({"what": "concrete outline", "why": f"a textured closed outline of {n} sides: not read",
                                "at": [round((rect[0] + rect[2]) / 2, 1), round((rect[1] + rect[3]) / 2, 1)],
                                **_box_size(rect, ppi), **_shape(poly)})
            continue
        if sp < SPECKLE_MIN and not layer:
            continue                       # no concrete texture inside: a box, a symbol, a note
        th = rect_angle(poly)
        cx, cy = (rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2
        if th is None:
            skipped.append({"what": "concrete outline", "why": "not rectilinear in any one rotation",
                            "at": [round(cx, 1), round(cy, 1)], **_box_size(rect, ppi), **_shape(poly)})
            continue
        if ppi is None:
            skipped.append({"what": "concrete outline", "why": "the sheet prints no single scale: sizes unknown",
                            "at": [round(cx, 1), round(cy, 1)], **_box_size(rect, ppi), **_shape(poly)})
            continue
        key = (round(cx), round(cy), round(rect[2] - rect[0]), round(rect[3] - rect[1]))
        if key in seen:
            seen[key]["evidence"]["outline_pens_pt"] = sorted({w, *seen[key]["evidence"].get("outline_pens_pt", [])})
            continue
        hatch = _count_inside(poly, ink["hatch"], mids=True)
        parts = [poly] if n == 4 else None
        if parts is None:
            rects = split_rectilinear(poly, th)
            if not rects:
                skipped.append({"what": "concrete outline", "why": "could not be split into rectangles",
                                "at": [round(cx, 1), round(cy, 1)], **_box_size(rect, ppi), **_shape(poly)})
                continue
            parts = [_rot([(r[0], r[1]), (r[2], r[1]), (r[2], r[3]), (r[0], r[3])], th, inv=True) for r in rects]
            bw = [max(_sides((r[0], r[1], r[2], r[3]))) for r in rects]
        group = f"{round(cx)}:{round(cy)}"
        if len(parts) > 1:
            joined[group] = [[round(x, 2), round(y, 2)] for x, y in poly]
        made = []
        for i, pp in enumerate(parts):
            rr = _rot(pp, th)
            a, b = _sides((min(p[0] for p in rr), min(p[1] for p in rr), max(p[0] for p in rr), max(p[1] for p in rr)))
            L, T = max(a, b) / ppi, min(a, b) / ppi
            if T < MIN_SIDE_IN:
                skipped.append({"what": "concrete outline part", "why": f"thinner than {MIN_SIDE_IN:g} in",
                                "at": [round(cx, 1), round(cy, 1)], **_box_size(_poly_box(pp), ppi), **_shape(pp)})
                continue
            if len(parts) > 1 and not layer:
                # the outline as a whole is textured; each LIMB must be too (a notch of a stair
                # outline is no wall: it has no concrete texture of its own)
                pc = _count_inside(pp, ink["speckle"])
                if pc < SPECKLE_MIN:
                    pcx, pcy = (sum(q[0] for q in pp) / len(pp), sum(q[1] for q in pp) / len(pp))
                    skipped.append({"what": "concrete outline part", "why": f"{T:.0f}x{L:.0f} in part of an outline has "
                                    f"{pc} concrete-texture pieces of its own (needs {SPECKLE_MIN}): not a member",
                                    "at": [round(pcx, 1), round(pcy, 1)], **_box_size(_poly_box(pp), ppi), **_shape(pp)})
                    continue
            if L <= COLUMN_MAX_IN and L / T <= COLUMN_ASPECT_MAX and len(parts) == 1:
                kind = "column"
            elif L / T >= WALL_ASPECT_MIN and T <= WALL_THICK_MAX_IN:
                kind = "shear_wall"
            elif len(parts) > 1 and L <= COLUMN_MAX_IN and L / T <= COLUMN_ASPECT_MAX:
                kind = "column"
            else:
                skipped.append({"what": "concrete outline", "why": f"{T:.0f}x{L:.0f} in is neither a column "
                                f"(sides <= {COLUMN_MAX_IN:g} in, aspect <= {COLUMN_ASPECT_MAX:g}) nor a wall "
                                f"(aspect >= {WALL_ASPECT_MIN:g}, thickness <= {WALL_THICK_MAX_IN:g} in)",
                                "at": [round(cx, 1), round(cy, 1)], **_box_size(rect, ppi), **_shape(poly)})
                continue
            extra = {"system": "concrete_wall"} if kind == "shear_wall" else {"system": "concrete_column"}
            if len(parts) > 1:
                extra.update(outline_group=group, outline_part=i + 1, outline_parts=len(parts))
            row = _member_row(kind, pp, th, ppi, speckle=sp, hatch=hatch, width=w, extra=extra)
            row["evidence"]["layer"] = layer
            made.append(row)
        for r in made:
            els.append(r)
        if made and len(parts) == 1:
            seen[key] = made[0]
    around: List[dict] = []
    els += _round_members(ink, ppi, skipped, els + [{"polygon": p} for p in joined.values()], around)
    els = [e for e in els if not any(e is a["square"] for a in around)]
    before = list(els)
    els, skipped = _drop_containers(els, skipped, ppi)
    strips = _strip_walls([e for e in before if not any(e is k for k in els)], els, ink, ppi)
    els += strips
    # a wall read whole, between and with the members that stand in it, was not left out
    skipped = [k for k in skipped if not (k.get("box") and strips and _covers_box(k["box"], [e["polygon"] for e in els if e["element"] in ("column", "shear_wall")], strips))]
    # the JOINED outline of a shape read as several parts, stored once (on the first part kept): one column, one perimeter
    for e in els:
        g = e["attrs"].get("outline_group")
        if g in joined:
            e["attrs"]["outline_polygon"] = joined.pop(g)
    return {"elements": els, "skipped": skipped, "ppi": ppi,
            "around": [{"polygon": a["square"]["polygon"], "round": a["round"]} for a in around]}


#: a square outline with a circle centred in it: sides within this ratio, centres within this many inches
SQUARE_ASPECT_MAX = 1.15
CENTRED_IN = 2.0


def _square_round(e: dict, cx: float, cy: float, r: float, ppi: Optional[float]) -> bool:
    """`e` is a roughly square outline with this circle centred in it: a pedestal or drop panel round a column, or a column with a
    circle drawn on it - which one cannot be told."""
    P = np.array(e["polygon"], dtype=float)
    if not ppi or len(P) != 4 or e["element"] != "column" or e["attrs"].get("shape") == "round":
        return False
    sides = np.hypot(*(np.roll(P, -1, axis=0) - P).T)
    return bool(sides.max() <= SQUARE_ASPECT_MAX * sides.min() and math.dist(P.mean(axis=0), (cx, cy)) <= CENTRED_IN * ppi
                and 2 * r <= sides.min() + 1.5)


def _within(poly, outer, tol: float = 1.5) -> bool:
    """Every corner of `poly` inside `outer` or within `tol` points of its edge."""
    P = np.array(poly, dtype=float)
    hit = inside(outer, P)
    if hit.all():
        return True
    A = np.array(outer, dtype=float)
    B = np.roll(A, -1, axis=0)
    AB = B - A
    L2 = np.maximum((AB ** 2).sum(1), 1e-9)
    for p in P[~hit]:
        t = np.clip(((p - A) * AB).sum(1) / L2, 0.0, 1.0)
        if np.min(np.hypot(*(A + AB * t[:, None] - p).T)) > tol:
            return False
    return True


def _round_members(ink: dict, ppi: Optional[float], skipped: List[dict], taken: Sequence[dict] = (),
                   around_out: Optional[List[dict]] = None) -> List[dict]:
    """Columns drawn as circles (curves or many sides), from the same textured outlines as the rectangular ones. The member
    is its true circle; a circle that is no column is recorded. A circle that stands inside a column or wall (`taken`, or a
    bigger circle) is recorded and is no member of its own: it never replaces what it stands in. A circle's texture is its
    own: pieces that lie in a bigger member do not count."""
    out, seen = [], set()
    for (cx, cy, r), w, box in sorted(ink["rounds"], key=lambda c: -c[0][2]):
        ring = [(cx + r * math.cos(2 * math.pi * k / ROUND_POINTS), cy + r * math.sin(2 * math.pi * k / ROUND_POINTS))
                for k in range(ROUND_POINTS)]
        sp = _count_inside(ring, ink["speckle"])
        key = (round(cx), round(cy), round(r))
        if sp < SPECKLE_MIN or key in seen:
            continue
        seen.add(key)
        at = [round(cx, 1), round(cy, 1)]
        square = next((e for e in taken if "element" in e and _square_round(e, cx, cy, r, ppi)), None)
        if square is not None and around_out is not None and r * 2 / ppi >= MIN_SIDE_IN:
            around_out.append({"square": square, "round": [cx, cy, r]})
            taken = [e for e in taken if e is not square]
        around = [e["polygon"] for e in [*taken, *out] if area(e["polygon"]) > area(ring)]
        if any(_within(ring, p) for p in around):
            skipped.append({"what": "concrete outline", "why": "circle inside a column or wall", "at": at,
                            **_box_size(box, ppi), **_shape(ring)})
            continue
        if around:
            S = ink["speckle"]
            own = inside(ring, S)
            for p in around:
                own &= ~inside(p, S)
            if int(own.sum()) < SPECKLE_MIN:
                skipped.append({"what": "concrete outline", "why": "round outline with no concrete texture of its own",
                                "at": at, **_box_size(box, ppi), **_shape(ring)})
                continue
        d_in = None if ppi is None else round(2 * r / ppi, 1)
        why = None
        if ppi is None:
            why = "round outline; the sheet prints no single scale: sizes unknown"
        elif d_in > COLUMN_MAX_IN:
            why = f"round outline, diameter {d_in:g} in: larger than a column ({COLUMN_MAX_IN:g} in)"
        elif d_in < MIN_SIDE_IN:
            why = f"round outline, diameter {d_in:g} in: thinner than {MIN_SIDE_IN:g} in"
        if why:
            skipped.append({"what": "concrete outline", "why": why, "at": at, **_box_size(box, ppi), **_shape(ring)})
            continue
        row = _member_row("column", ring, 0.0, ppi, speckle=sp, hatch=_count_inside(ring, ink["hatch"], mids=True), width=w,
                          extra={"system": "concrete_column", "shape": "round"})
        row["attrs"].update(diameter_in=d_in, length_in=d_in, thickness_in=d_in, size_in=None,
                            perimeter_in=round(math.pi * d_in, 1))
        out.append(row)
    return out


def _unread_outlines(ink: dict, ppi: Optional[float], read: Sequence[dict], skipped: Sequence[dict]) -> List[dict]:
    """Every other closed, textured shape that no reader above took and no entry records yet."""
    def key(b):
        return tuple(int(round(v / 3.0)) for v in b)
    have = {key(_bbox_of(e["polygon"])) for e in read}
    have |= {key(e["attrs"]["outline_polygon"] and _bbox_of(e["attrs"]["outline_polygon"])) for e in read
             if e["attrs"].get("outline_polygon")}
    have |= {key(k["box"]) for k in skipped if k.get("box")}
    solid = [_bbox_of(e["polygon"]) for e in read if e["element"] in ("column", "shear_wall")]
    out = []
    least = MIN_SIDE_IN * ppi if ppi else SPECKLE_MAX_PT
    S_ = ink["speckle"]
    texture = [S_[g] for g in _groups(S_, ppi) if len(g) >= SPECKLE_MIN] if len(S_) else []
    for run, box, how in ink["unread"]:
        if min(box[2] - box[0], box[3] - box[1]) < least or key(box) in have:
            continue
        if _count_inside(run["samples"], ink["speckle"]) < SPECKLE_MIN or not _own_texture(box, texture):
            continue
        # wholly within a column or wall already read: the same concrete, recorded as that member (a shape that reaches
        # past it is recorded)
        if any(b[0] - 1.5 <= box[0] and b[1] - 1.5 <= box[1] and box[2] <= b[2] + 1.5 and box[3] <= b[3] + 1.5 for b in solid):
            continue
        have.add(key(box))
        out.append({"what": "closed outline", "why": f"textured, drawn with {how}: not read",
                    "at": [round((box[0] + box[2]) / 2, 1), round((box[1] + box[3]) / 2, 1)], **_box_size(box, ppi),
                    **_shape(run["samples"])})
    return out


def _open_outlines(ink: dict, ppi: Optional[float], read: Sequence[dict], skipped: Sequence[dict]) -> List[dict]:
    """The outlines on a layer named for concrete columns and walls that do not close, so that nothing could be read from them: named, with their place."""
    solid = [_bbox_of(e["polygon"]) for e in read if e["element"] in ("column", "shear_wall")] + [tuple(k["box"]) for k in skipped if k.get("box")]
    least, out = MIN_SIDE_IN * (ppi or 1.0), []
    for pts in ink.get("left_open") or ():
        b = _poly_box(pts)
        if min(b[2] - b[0], b[3] - b[1]) < least or area(pts) < least * least:
            continue
        if any(s[0] - 1.5 <= b[0] and s[1] - 1.5 <= b[1] and b[2] <= s[2] + 1.5 and b[3] <= s[3] + 1.5 for s in solid):
            continue
        out.append({"what": "open outline", "why": "drawn on the layer of the concrete columns and walls, but its two ends do not meet: not read",
                    "at": [round((b[0] + b[2]) / 2, 1), round((b[1] + b[3]) / 2, 1)], **_box_size(b, ppi), **_shape(pts)})
    return out


#: a group of texture belongs to a shape when this share of its pieces stands inside the shape's box
OWN_SHARE = 0.8


def _own_texture(box, texture: Sequence[np.ndarray], tol: float = 4.0) -> bool:
    """The shape holds a texture group OF ITS OWN: not the edge of a wall strip it straddles, not stray pieces of a patch that
    goes on far outside it. Such a patch is listed as texture itself (_texture_left)."""
    for P in texture:
        inn = ((P[:, 0] >= box[0] - tol) & (P[:, 0] <= box[2] + tol) & (P[:, 1] >= box[1] - tol) & (P[:, 1] <= box[3] + tol))
        if int(inn.sum()) >= SPECKLE_MIN and float(inn.mean()) >= OWN_SHARE:
            return True
    return False


#: a note symbol is small
NOTE_SYMBOL_MAX_IN = 40.0


def note_symbols(page, ink: dict, ppi: Optional[float]) -> List[tuple]:
    """The boxes of note symbols: a small textured blob with a CURVED, IRREGULAR outline (not a circle, not straight sides)
    that a leader line ENDS IN. It takes both: an irregular outline alone may be any fill, and a line may end at any column.
    The outline may be drawn as one path or as several arcs."""
    S = np.asarray(ink["speckle"], dtype=float).reshape(-1, 2)
    if not ppi or len(S) < SPECKLE_MIN:
        return []
    curves, lines = [], []
    for d in page.drawings:
        for it in d["items"]:
            if it[0] == "l":
                lines.append((it[1][0], it[1][1], it[2][0], it[2][1]))
            elif it[0] == "c" and not d.get("filled") and _lum(d.get("colour")) <= DARK_MAX:   # not the faint door swings
                curves.append((it[1][0], it[1][1], it[-1][0], it[-1][1]))
    if not curves or not lines:
        return []
    Q, L = np.array(curves, dtype=float), np.array(lines, dtype=float)
    out = []
    for g in _groups(S, ppi):
        if len(g) < SPECKLE_MIN:
            continue
        x0, y0 = S[g].min(axis=0)
        x1, y1 = S[g].max(axis=0)
        w, h = x1 - x0, y1 - y0
        if min(w, h) <= 0 or max(w, h) / ppi > NOTE_SYMBOL_MAX_IN:
            continue
        pad = 0.35 * max(w, h)

        def within(P, p=pad):
            return (P[:, 0] >= x0 - p) & (P[:, 0] <= x1 + p) & (P[:, 1] >= y0 - p) & (P[:, 1] <= y1 + p)

        mine = Q[within(Q[:, :2]) & within(Q[:, 2:])]
        if len(mine) < 4:
            continue
        ends = np.vstack([mine[:, :2], mine[:, 2:]])
        r = np.hypot(*(ends - ends.mean(axis=0)).T)
        if r.min() <= 0 or r.max() / r.min() < 1.12:          # a round column's own circle is regular
            continue
        centre = np.array([(x0 + x1) / 2, (y0 + y1) / 2])

        def far(P):                             # the other end stands well clear: a leader, not a line of the blob itself
            return np.hypot(*(P - centre).T) > 2 * max(w, h)

        A, B = L[:, :2], L[:, 2:]
        if bool(((within(A, 0.0) & far(B)) | (within(B, 0.0) & far(A))).any()):
            box = np.vstack([ends, S[g]])
            out.append(tuple(float(v) for v in [*box.min(axis=0), *box.max(axis=0)]))
    return out


def _in_boxes(pts: np.ndarray, boxes: Sequence[tuple], tol: float = 2.0) -> np.ndarray:
    hit = np.zeros(len(pts), dtype=bool)
    for b in boxes:
        hit |= (pts[:, 0] >= b[0] - tol) & (pts[:, 0] <= b[2] + tol) & (pts[:, 1] >= b[1] - tol) & (pts[:, 1] <= b[3] + tol)
    return hit


def _solid_members(els: Sequence[dict]) -> List[list]:
    """The outlines that account for the texture in them: every read member but a beam (a beam accounts for none)."""
    return [e["polygon"] for e in els if e.get("element") != "beam"]


def _in_members(pts: np.ndarray, polys: Sequence[list], tol: float = 2.0) -> np.ndarray:
    """Which points lie in one of the outlines, or within the line's width of one."""
    hit = np.zeros(len(pts), dtype=bool)
    for p in polys:
        b = _bbox_of(p)
        near = (pts[:, 0] >= b[0] - tol) & (pts[:, 0] <= b[2] + tol) & (pts[:, 1] >= b[1] - tol) & (pts[:, 1] <= b[3] + tol)
        idx = np.nonzero(near & ~hit)[0]
        if not len(idx):
            continue
        Q = pts[idx]
        got = inside(p, Q)
        A = np.array(p, dtype=float)
        for a, c in zip(A, np.roll(A, -1, axis=0)):
            d = c - a
            t = np.clip(((Q - a) @ d) / max(float(d @ d), 1e-9), 0.0, 1.0)
            got |= np.hypot(*(a + t[:, None] * d - Q).T) <= tol
        hit[idx[got]] = True
    return hit


def concrete_pieces(ink: dict, els: Sequence[dict]) -> np.ndarray:
    """The texture pieces of a sheet that are CONCRETE fill, judged by what each piece is: its shape and size must be one
    the sheet draws inside the columns and walls read on it (lettering is made of other strokes). A sheet with no member
    to learn from keeps every piece: listing too much is the safe side."""
    S = np.asarray(ink["speckle"], dtype=float).reshape(-1, 2)
    kinds = ink.get("kinds")
    if kinds is not None and len(kinds) == len(S):
        S = np.column_stack([S, [1.0 if _is_dot(k) else 0.0 for k in kinds]])
    else:
        return np.column_stack([S, np.zeros(len(S))])
    walls = [e["polygon"] for e in els if e.get("element") in ("column", "shear_wall")]
    inner = _in_members(S[:, :2], walls, 0.0)
    learned: Dict[Any, int] = defaultdict(int)
    for k in np.nonzero(inner)[0]:
        learned[kinds[k]] += 1
    n = int(inner.sum())
    if n < KIND_SAMPLE_MIN:
        return S
    fill = {k for k, v in learned.items() if v >= max(KIND_MIN, KIND_SHARE * n)}
    return S[np.array([k in fill for k in kinds], dtype=bool)]


def _is_dot(kind) -> bool:
    return kind[2] == 0


def _dotted_line(Q: np.ndarray, ppi: float, mixed: bool) -> bool:
    """A group that is a DOTTED LINE, not fill: nothing but dots, in ONE row, on a sheet whose concrete fill is dots mixed with
    other pieces (a section cut or a hidden edge drawn as dots)."""
    if not mixed or not Q[:, 2].all() or len(Q) < 2:
        return False
    X = Q[:, :2] - Q[:, :2].mean(axis=0)
    across = X @ np.linalg.svd(X, full_matrices=False)[2][-1]          # each dot's distance off the row's own direction
    return float(np.ptp(across)) <= DOTTED_ROW_IN * ppi


def _mixed_fill(P: np.ndarray) -> bool:
    return bool(len(P)) and float((P[:, 2] == 0).mean()) >= DOTTED_MIXED_SHARE


def _groups(pts: np.ndarray, ppi: Optional[float]) -> List[List[int]]:
    """The points grouped by nearness (SPECKLE_LINK_IN)."""
    from scipy.spatial import cKDTree
    parent = list(range(len(pts)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for i, j in cKDTree(pts).query_pairs(SPECKLE_LINK_IN * ppi if ppi else SPECKLE_LINK_PT):
        parent[find(i)] = find(j)
    groups = defaultdict(list)
    for i in range(len(pts)):
        groups[find(i)].append(i)
    return list(groups.values())


def _hull_cells(P: np.ndarray, ppi: float) -> List[List[float]]:
    """A group's OWN hull, as boxes: everywhere within AREA_PAD_IN of one of its pieces, and between pieces that stand near
    one another. A strip of texture round a floor covers the strip, never the floor inside it."""
    from scipy.spatial import Delaunay, cKDTree
    pad, cell, edge = AREA_PAD_IN * ppi, AREA_CELL_IN * ppi, 2 * SPECKLE_LINK_IN * ppi
    x0, y0 = P.min(axis=0) - pad
    x1, y1 = P.max(axis=0) + pad
    nx, ny = max(int(math.ceil((x1 - x0) / cell)), 1), max(int(math.ceil((y1 - y0) / cell)), 1)
    gx, gy = np.meshgrid(x0 + (np.arange(nx) + 0.5) * cell, y0 + (np.arange(ny) + 0.5) * cell)
    C_ = np.stack([gx.ravel(), gy.ravel()], 1)
    hit = cKDTree(P).query(C_, distance_upper_bound=pad)[0] <= pad
    if len(P) >= 4:
        try:
            tri = Delaunay(P)
            V = P[tri.simplices]
            short = np.all([np.hypot(*(V[:, i] - V[:, (i + 1) % 3]).T) <= edge for i in range(3)], axis=0)
            where = tri.find_simplex(C_)
            hit |= (where >= 0) & short[np.maximum(where, 0)]
        except Exception:                      # all on one line: the pads cover them
            pass
    hit = hit.reshape(ny, nx)
    open_: Dict[Tuple[int, int], list] = {}
    out = []
    for j in range(ny + 1):
        runs = set()
        i = 0
        while j < ny and i < nx:
            if not hit[j, i]:
                i += 1
                continue
            i0 = i
            while i < nx and hit[j, i]:
                i += 1
            runs.add((i0, i))
        for key in list(open_):
            if key not in runs:
                out.append(open_.pop(key))
        for key in runs:
            box = open_.get(key)
            if box is None:
                open_[key] = [round(float(x0 + key[0] * cell), 1), round(float(y0 + j * cell), 1),
                              round(float(x0 + key[1] * cell), 1), round(float(y0 + (j + 1) * cell), 1)]
            else:
                box[3] = round(float(y0 + (j + 1) * cell), 1)
    return out


def _around_areas(around: Sequence[dict], ppi: Optional[float]) -> List[dict]:
    """The squares round a round column, as areas to test against: kept beside the column, never a member."""
    out = []
    for a in around:
        box = [round(float(v), 1) for v in _poly_box(a["polygon"])]
        out.append({"box": box, "size_in": [round((box[2] - box[0]) / ppi), round((box[3] - box[1]) / ppi)], "cells": [box], "pieces": 0,
                    "round": [round(float(v), 2) for v in a["round"]],
                    "square": [[round(float(x), 2), round(float(y), 2)] for x, y in a["polygon"]]})
    return out


def unread_concrete(pieces, ppi: Optional[float], els: Sequence[dict]) -> List[dict]:
    """THE CONCRETE THE APP COULD NOT READ: every concrete-texture piece that lies in no member, grouped by nearness. Each
    group's own hull is the area ({"box", "size_in", "cells", "pieces"}). No outline round it is ever the obstacle."""
    P = np.asarray(pieces, dtype=float)
    if ppi is None or len(P) < SPECKLE_MIN:
        return []
    if P.shape[1] == 2:
        P = np.column_stack([P, np.zeros(len(P))])
    mixed = _mixed_fill(P)
    P = P[~_in_members(P[:, :2], _solid_members(els))]
    if len(P) < SPECKLE_MIN:
        return []
    out = []
    for g in _groups(P[:, :2], ppi):
        if len(g) < SPECKLE_MIN or _dotted_line(P[g], ppi, mixed):
            continue
        Q = P[g][:, :2]
        cells = _hull_cells(Q, ppi)
        box = (Q[:, 0].min(), Q[:, 1].min(), Q[:, 0].max(), Q[:, 1].max())
        out.append({**_box_size(box, ppi), "cells": cells, "pieces": len(g)})
    return sorted(out, key=lambda k: (k["box"][1], k["box"][0]))


def _texture_left(ink: dict, ppi: Optional[float], right_edge: float, els: Sequence[dict], skipped: Sequence[dict]) -> List[dict]:
    """Every patch of concrete texture in the drawing (left of the title strip) that no member and no recorded shape
    accounts for: a column drawn as open strokes has texture and no closed outline."""
    P3 = concrete_pieces(ink, els)
    P3 = P3[P3[:, 0] < right_edge]
    mixed = _mixed_fill(P3)
    S = P3[:, :2]
    if len(S) < SPECKLE_MIN:
        return []
    covered = np.zeros(len(S), dtype=bool)
    boxes = []
    shapes = [e["polygon"] for e in els if e.get("element") != "beam"]        # a beam accounts for no texture
    for k in skipped:
        b = k.get("box")
        # a recorded shape accounts for the texture within its own drawn outline, and only while it is small: a longer
        # one (a frame, a cloud, a slab) would hide a column drawn inside it
        if not b or (ppi is not None and max(b[2] - b[0], b[3] - b[1]) / ppi > TEXTURE_ACCOUNT_MAX_IN):
            continue
        shapes.append(k.get("shape") or [(b[0], b[1]), (b[2], b[1]), (b[2], b[3]), (b[0], b[3])])
    for p in shapes:
        b = _bbox_of(p)
        if abs(area(p) - (b[2] - b[0]) * (b[3] - b[1])) <= 0.05 * area(p):
            boxes.append(b)                        # square to the page: its box, with the line's width
        else:
            covered |= inside(p, S)                # turned or stepped: its outline, never the big box round it
    for b in boxes:
        covered |= (S[:, 0] >= b[0] - 2.0) & (S[:, 0] <= b[2] + 2.0) & (S[:, 1] >= b[1] - 2.0) & (S[:, 1] <= b[3] + 2.0)
    free = S[~covered]
    if len(free) < SPECKLE_MIN:
        return []
    groups = _groups(free, ppi)
    out = []
    for g in groups:
        if len(g) < SPECKLE_MIN or (ppi and _dotted_line(P3[~covered][g], ppi, mixed)):
            continue
        P = free[g]
        box = (P[:, 0].min(), P[:, 1].min(), P[:, 0].max(), P[:, 1].max())
        out.append({"what": "concrete texture", "why": "concrete texture with no closed outline",
                    "at": [round(float(box[0] + box[2]) / 2, 1), round(float(box[1] + box[3]) / 2, 1)], **_box_size(box, ppi)})
    return sorted(out, key=lambda k: (k["at"][1], k["at"][0]))


def _centroid(poly) -> Tuple[float, float]:
    return (sum(p[0] for p in poly) / len(poly), sum(p[1] for p in poly) / len(poly))


def _drop_containers(els: List[dict], skipped: List[dict], ppi: Optional[float] = None) -> Tuple[List[dict], List[dict]]:
    """Members do not overlap: a textured outline that ENCLOSES another member is a band or an
    envelope (an edge-of-slab strip, a hatched facade body), not a member itself. It is refused
    and counted, never stored."""
    keep, out = [], list(skipped)
    for i, e in enumerate(els):
        grp = e["attrs"].get("outline_group")
        inner = 0
        for j, f in enumerate(els):
            if i == j or (grp is not None and f["attrs"].get("outline_group") == grp) or f["attrs"].get("shape") == "round":
                continue                  # a circle never displaces the column or wall it stands in
            c = _centroid(f["polygon"])
            if _count_inside(e["polygon"], np.array([c], dtype=float)) and area(f["polygon"]) < 0.9 * area(e["polygon"]):
                inner += 1
        if inner:
            cx, cy = _centroid(e["polygon"])
            out.append({"what": "concrete outline", "why": f"it encloses {inner} other concrete member(s): a band "
                        "or an envelope around them, not a member", "at": [round(cx, 1), round(cy, 1)],
                        **_box_size(_poly_box(e["polygon"]), ppi),
                        **_shape(e["polygon"])})
        else:
            keep.append(e)
    return keep, out


def _covers_box(box, polys: Sequence[Sequence[Sequence[float]]], strips: Sequence[dict]) -> bool:
    """Whether the members read fill a box whole, a strip of wall among them."""
    from shapely.geometry import Polygon, box as rect
    from shapely.ops import unary_union
    b = rect(*box)
    if not any(Polygon(s["polygon"]).buffer(0).intersection(b).area > 0.5 * Polygon(s["polygon"]).buffer(0).area for s in strips):
        return False
    return unary_union([g for g in (Polygon(p).buffer(0) for p in polys if len(p) >= 3) if g.intersects(b)]).intersection(b).area >= 0.95 * b.area


def _strip_walls(containers: Sequence[dict], members: Sequence[dict], ink: dict, ppi: Optional[float]) -> List[dict]:
    """A long thin textured outline that was refused because members stand in it: what is left between them is concrete wall
    with no mark when its texture runs unbroken from end to end between the outline's two parallel edges, so at one width, or, on a layer
    named for concrete columns and walls, the dots of any pen do.
    Where any of the three does not agree nothing is read (the texture stays listed as unread)."""
    out: List[dict] = []
    if not ppi:
        return out
    for e in containers:
        P = np.array(e["polygon"], dtype=float)
        lo, hi = P.min(axis=0), P.max(axis=0)
        if len(P) != 4 or abs(area(e["polygon"]) - float(np.prod(hi - lo))) > 0.02 * area(e["polygon"]):
            continue                                          # two parallel edges, square to the page
        u = int(np.argmax(hi - lo))                           # along the strip
        v = 1 - u
        L, T = (hi - lo)[u] / ppi, (hi - lo)[v] / ppi
        if not (MIN_SIDE_IN <= T <= WALL_THICK_MAX_IN and L / T >= WALL_ASPECT_MIN):
            continue
        taken = []
        for m in members:
            Q = np.array(m["polygon"], dtype=float)
            a, b = Q.min(axis=0), Q.max(axis=0)
            if m.get("element") == "slab_opening" or b[v] <= lo[v] + 1.0 or a[v] >= hi[v] - 1.0 or b[u] <= lo[u] or a[u] >= hi[u]:
                continue
            taken.append((a[u], b[u]))
        if not taken:
            continue
        at = float(lo[u])
        for a, b in sorted(taken) + [(float(hi[u]), float(hi[u]))]:
            if (a - at) / ppi >= WALL_ASPECT_MIN * T:
                box = [[0.0, 0.0], [0.0, 0.0]]
                box[0][u], box[1][u], box[0][v], box[1][v] = at, float(a), float(lo[v]), float(hi[v])
                poly = [(box[0][0], box[0][1]), (box[1][0], box[0][1]), (box[1][0], box[1][1]), (box[0][0], box[1][1])]
                sp = _count_inside(poly, ink["speckle"])
                inn = ink["speckle"][inside(poly, ink["speckle"])] if sp else ink["speckle"][:0]
                along = np.sort(np.concatenate([[at], inn[:, u], [float(a)]])) if sp else np.array([at, float(a)])
                read = sp >= SPECKLE_MIN and float(np.diff(along).max()) <= SPECKLE_LINK_IN * ppi
                if not read and (e.get("evidence") or {}).get("layer"):
                    # on a layer named for concrete the texture may be drawn in any pen; a strip with none is a beam between columns, and stays unread
                    dots = ink["tiny"][inside(poly, ink["tiny"])] if len(ink["tiny"]) else ink["tiny"]
                    along = np.sort(np.concatenate([[at], dots[:, u], [float(a)]]))
                    read = len(dots) >= SPECKLE_MIN and float(np.diff(along).max()) <= SPECKLE_LINK_IN * ppi
                if read:
                    out.append(_member_row("shear_wall", poly, 0.0, ppi, speckle=sp,
                                           hatch=_count_inside(poly, ink["hatch"], mids=True), width=0.0,
                                           extra={"system": "concrete_wall", "no_mark": True}))
            at = max(at, float(b))
    return out


def _hatched_ends(skipped: List[dict], ppi: Optional[float]) -> List[dict]:
    """A compact patch of hatch that touches a long band is that band's end (a wall drawn below), never a column."""
    if not ppi:
        return skipped

    def long_(k):
        b = k.get("box")
        if not b:
            return False
        L, T = max(b[2] - b[0], b[3] - b[1]), min(b[2] - b[0], b[3] - b[1])
        return L / ppi > COLUMN_MAX_IN and L >= WALL_ASPECT_MIN * T

    bands = [k["box"] for k in skipped if long_(k)]
    out = []
    for k in skipped:
        b = k.get("box")
        if k.get("what") == "hatched area" and b and max(b[2] - b[0], b[3] - b[1]) / ppi <= COLUMN_MAX_IN and any(
                b[0] <= z[2] + 2.0 and b[2] >= z[0] - 2.0 and b[1] <= z[3] + 2.0 and b[3] >= z[1] - 2.0 for z in bands):
            k = dict(k, what="end of a hatched wall", why="the end of a long hatched band (a wall drawn below), not a column")
        out.append(k)
    return out


_FAMILY_KIND = {"column": "column", "shear_wall": "shear wall", "beam": "beam"}


def _untied_marks(page, elements: Sequence[dict], ppi: Optional[float]) -> List[dict]:
    """The member marks printed on the plan that no member answers to, from the page's own TEXT. (A plan whose lettering is
    drawn as outlines has no text here; nothing is claimed for it.) The kind is the kind of the members the family is tied to."""
    words = [{"text": t, "x": x, "y": y} for t, x, y in (getattr(page, "words", None) or [])]
    got = member_census(words, elements, ppi)
    kinds: Dict[str, str] = {}
    members = [e for e in elements if e.get("element") in _FAMILY_KIND]
    for f in got["tied"]:
        if members:
            near = min(members, key=lambda e: math.dist((f["x"], f["y"]), np.mean(np.array(e["polygon"], dtype=float), axis=0)))
            kinds.setdefault(f["family"], _FAMILY_KIND[near["element"]])
    return [{"mark": f["mark"], "kind": kinds.get(f["family"], "member"), "at": [round(f["x"], 1), round(f["y"], 1)]}
            for f in got["untied"]]


#: a shear wall's mark as engineers print it: SW1, SW-2, SW-3B, CSW4
WALL_MARK = re.compile(r"(?:C?SW|S\.W\.|RCW)-?\d{1,3}[A-Z]?")
#: a mark is a wall's when it is printed on it, or beside it within this (inches) and along it; any other wall or column then stands this much farther off
MARK_BESIDE_IN, MARK_ALONE_IN = 10.0, 36.0


def wall_marks(page, elements: Sequence[dict], ppi: Optional[float]) -> Dict[int, str]:
    """{the place of a wall in `elements`: the mark printed at it}, only where the mark surely belongs to that wall: it stands on it or close along it, no other
    column or wall is nearly as near, it is printed once on the sheet, and no second mark stands there."""
    if not ppi:
        return {}
    seen: Dict[str, List[Tuple]] = defaultdict(list)
    for b in getattr(page, "directed_word_boxes", None) or []:
        t = str(b[0]).strip().upper()
        if WALL_MARK.fullmatch(t):
            seen[t].append(b)
    solid = [(n, np.array(e["polygon"], dtype=float)) for n, e in enumerate(elements) if e.get("element") in ("shear_wall", "column") and e.get("polygon")]
    given: Dict[int, List[str]] = defaultdict(list)
    for t, bs in seen.items():
        if len(bs) != 1 or not solid:
            continue
        x, y, stands = (bs[0][1] + bs[0][3]) / 2, (bs[0][2] + bs[0][4]) / 2, len(bs[0]) > 5 and bs[0][5] in ("btt", "ttb")
        far = []
        for n, P in solid:
            sides = np.roll(P, -1, axis=0) - P
            u = sides[int(np.argmax(np.hypot(*sides.T)))]
            u = u / (np.hypot(*u) or 1.0)
            along, across = (P - (x, y)) @ u, (P - (x, y)) @ np.array([-u[1], u[0]])
            gap = lambda v: max(v.min(), -v.max(), 0.0) / ppi        # noqa: E731
            far.append((math.hypot(gap(along), gap(across)), n, gap(along), abs(u[1]) > abs(u[0])))
        far.sort()
        off, n, past, upright = far[0]
        if elements[n]["element"] != "shear_wall" or past > 0 or off > MARK_BESIDE_IN or off > 0 and upright != stands or len(far) > 1 and far[1][0] - off < MARK_ALONE_IN:
            continue
        given[n].append(t)
    return {n: ts[0] for n, ts in given.items() if len(ts) == 1}


def read_openings(page, ink: Optional[dict] = None, taken: Sequence[dict] = ()) -> Dict[str, Any]:
    """Slab openings: a closed rectangle in the plain pen with BOTH diagonals drawn across it."""
    ink = ink or _ink(page)
    ppi = sheet_pt_per_in(page)
    segs = ink["segs"]
    out, skipped = [], []
    if not len(segs):
        return {"elements": out, "skipped": skipped}
    have = {tuple(round(v) for v in _bbox_of(e["polygon"])) for e in taken}
    seen = set()
    for poly, w, rect in ink["outlines"]:
        if len(poly) not in (4, 6, 8, 10, 12):
            continue
        th = rect_angle(poly)
        if th is None:
            continue
        bb = tuple(round(v) for v in rect)
        if bb in have or bb in seen:
            continue
        if len(poly) == 4:
            # the diagonals: corner to opposite corner
            # (in a long thin wall the diagonal runs almost along the sides: a bar drawn along the wall, or the side itself, is none.
            # A stroke counts only when its direction is nearer to the diagonal's than to the side's)
            s1, s2 = math.dist(poly[0], poly[1]), math.dist(poly[1], poly[2])
            off = min(8.0, math.degrees(math.atan2(min(s1, s2), max(s1, s2))) / 2)
            cov = []
            for a, b in ((poly[0], poly[2]), (poly[1], poly[3])):
                cov.append(_cover(segs, a, b, off_deg=off))
            if min(cov) < DIAG_COVER_MIN:
                continue
        else:
            # a stepped outline (a stair whose flights are offset): it is an opening only when
            # long diagonal strokes of BOTH slopes lie inside it, one per flight at least
            cov = _stepped_diagonals(poly, th, segs)
            if cov is None:
                continue
        seen.add(bb)
        if ppi is None:
            skipped.append({"what": "opening", "why": "the sheet prints no single scale: sizes unknown",
                            "at": [round((rect[0] + rect[2]) / 2, 1), round((rect[1] + rect[3]) / 2, 1)], **_box_size(rect, ppi)})
            continue
        rr = _rot(poly, th)
        a, b = _sides((min(p[0] for p in rr), min(p[1] for p in rr), max(p[0] for p in rr), max(p[1] for p in rr)))
        if min(a, b) / ppi < MIN_SIDE_IN:
            continue
        row = _member_row("slab_opening", poly, th, ppi, speckle=0, hatch=0, width=w,
                           extra={"system": "slab_opening", "diagonal_cover": [round(c, 2) for c in cov]})
        row["attrs"]["opening_kind"] = None
        if len(poly) > 4:
            row["attrs"]["stepped_outline"] = len(poly)
        out.append(row)
    return {"elements": out, "skipped": skipped}


#: a box with its two diagonals is a column, not a hole, when a column's mark names it: the sides of a column (in), and how far from it its mark stands
CROSSED_COLUMN_IN = (8.0, 48.0)
CROSSED_MARK_IN = 14.0


def _stands_in(poly, box) -> bool:
    """Whether a real part of `poly`, or of `box`, lies in the other: more than two outlines that only touch share."""
    a, b = _bbox_of(poly), _bbox_of(box)
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return False
    nx, ny = max(int(w), 8), max(int(h), 8)
    x, y = np.meshgrid(max(a[0], b[0]) + w * (np.arange(nx) + 0.5) / nx, max(a[1], b[1]) + h * (np.arange(ny) + 0.5) / ny)
    pts = np.stack([x.ravel(), y.ravel()], 1)
    both = (inside(poly, pts) & inside(box, pts)).mean() * w * h
    return bool(both > 0.1 * min(area(poly), area(box)))


def _crossed_columns(page, ink: dict, openings: Sequence[dict], members: Sequence[dict], ppi: Optional[float]) -> List[Tuple[dict, str]]:
    """[(the opening's row, the mark)]: the crossed boxes a column's mark names. A cross in a box is a hole's sign on one office's plans and a column's on
    another's: the mark beside it says which. A mark names a box when nothing else that is drawn closed stands nearer to it, and it is a column's when its
    letters are those of the marks beside the columns that were read, or the plain C."""
    lo, hi = CROSSED_COLUMN_IN
    size = lambda e: ((e["attrs"].get("thickness_in") or 0.0), (e["attrs"].get("length_in") or 0.0))
    boxes = [e for e in openings if len(e["polygon"]) == 4 and lo <= size(e)[0] and size(e)[1] <= hi]
    # a column or a wall that was read inside the box, or partly in it, stands in a hole of the slab: no column is drawn in a column, and the mark is that one's
    boxes = [e for e in boxes if not any(_stands_in(m["polygon"], e["polygon"]) for m in members if m.get("element") in ("column", "shear_wall"))]
    if not boxes or not ppi:
        return []
    words = [{"text": t, "x": float(x), "y": float(y)} for t, x, y in (getattr(page, "words", None) or [])]
    families = {f["family"] for f in member_census(words, [e for e in members if e.get("element") == "column"], ppi)["tied"]} | {"C"}
    marks = [(p, w["x"], w["y"]) for w in words for p in [parse_mark(w["text"])] if p and p[0] in families]
    if not marks:
        return []
    boxed = [_bbox_of(e["polygon"]) for e in boxes]
    other = [q for q in [e["polygon"] for e in members] + [poly for poly, _w, _r in ink["outlines"] if len(poly) >= 4]
             if not any(all(abs(a - b) <= 1.5 for a, b in zip(_bbox_of(q), bb)) for bb in boxed)]
    out: Dict[int, str] = {}
    for (_family, mark), x, y in marks:
        d, k = min((_dist_to(e["polygon"], x, y), k) for k, e in enumerate(boxes))
        if d > CROSSED_MARK_IN * ppi or k in out:
            continue
        # (a tag's own bubble or frame round the mark is no rival: it holds the lettering and is no column's size)
        rivals = [q for q in other if _dist_to(q, x, y) < d and max(np.ptp(np.array(q, dtype=float), axis=0)) >= lo * ppi
                  and not (_dist_to(q, x, y) == 0.0 and _dist_to(q, *np.mean(np.array(boxes[k]["polygon"], dtype=float), axis=0)) > 0.0
                           and max(np.ptp(np.array(q, dtype=float), axis=0)) <= 40.0)]
        if not [q for q in rivals if _dist_to(q, *np.mean(np.array(boxes[k]["polygon"], dtype=float), axis=0)) > 0.0]:       # what stands round both is a room or the slab
            out[k] = mark
    return [(boxes[k], m) for k, m in sorted(out.items())]


#: a stepped opening needs this many long diagonal strokes inside it, with both slopes present
STEP_DIAG_MIN = 3
STEP_DIAG_LEN_PT = 25.0


def _stepped_diagonals(poly, th: float, segs: np.ndarray) -> Optional[List[float]]:
    """Lengths (pt) of the long diagonal strokes lying wholly inside a stepped outline, or None
    when there are fewer than STEP_DIAG_MIN or they all lean one way."""
    if not len(segs):
        return None
    lo, hi = np.min(poly, axis=0), np.max(poly, axis=0)
    m = ((segs[:, [0, 2]].min(1) >= lo[0] - 1) & (segs[:, [0, 2]].max(1) <= hi[0] + 1)
         & (segs[:, [1, 3]].min(1) >= lo[1] - 1) & (segs[:, [1, 3]].max(1) <= hi[1] + 1))
    s = segs[m]
    if not len(s):
        return None
    dx, dy = s[:, 2] - s[:, 0], s[:, 3] - s[:, 1]
    ln = np.hypot(dx, dy)
    ang = (np.degrees(np.arctan2(dy, dx)) - th) % 90.0
    ok = (ln >= STEP_DIAG_LEN_PT) & (np.minimum(ang, 90.0 - ang) >= 15.0)
    s, dx, dy, ln = s[ok], dx[ok], dy[ok], ln[ok]
    if len(s) < STEP_DIAG_MIN:
        return None
    probes = []
    for t in (0.25, 0.5, 0.75):
        probes.append(np.stack([s[:, 0] + t * dx, s[:, 1] + t * dy], 1))
    inside_all = np.ones(len(s), dtype=bool)
    for pr in probes:
        inside_all &= inside(poly, pr)
    s, dx, dy, ln = s[inside_all], dx[inside_all], dy[inside_all], ln[inside_all]
    if len(s) < STEP_DIAG_MIN:
        return None
    # the slope's sign in the outline's own frame
    c, sn = math.cos(math.radians(th)), math.sin(math.radians(th))
    u, v = dx * c + dy * sn, -dx * sn + dy * c
    if not ((u * v > 0).any() and (u * v < 0).any()):
        return None
    return [round(float(x), 1) for x in ln]


def _bbox_of(poly):
    xs = [p[0] for p in poly]
    ys = [p[1] for p in poly]
    return (min(xs), min(ys), max(xs), max(ys))


def _cover(segs: np.ndarray, a, b, n: int = 40, off_deg: float = 8.0) -> float:
    """The share of the line a-b lying within DIAG_ON_PT of a drawn stroke that runs along it
    (the stroke's direction within `off_deg` of the line's, so a side of the box never counts)."""
    ax, ay = a
    bx, by = b
    L = math.hypot(bx - ax, by - ay)
    if L < 1e-6:
        return 0.0
    ux, uy = (bx - ax) / L, (by - ay) / L
    lo = np.array([min(ax, bx) - 1.5, min(ay, by) - 1.5])
    hi = np.array([max(ax, bx) + 1.5, max(ay, by) + 1.5])
    m = ((segs[:, [0, 2]].min(1) >= lo[0]) & (segs[:, [0, 2]].max(1) <= hi[0])
         & (segs[:, [1, 3]].min(1) >= lo[1]) & (segs[:, [1, 3]].max(1) <= hi[1]))
    s = segs[m]
    if not len(s):
        return 0.0
    dx, dy = s[:, 2] - s[:, 0], s[:, 3] - s[:, 1]
    ln = np.hypot(dx, dy)
    ok = ln > 1e-6
    cosang = np.abs((dx * ux + dy * uy) / np.where(ok, ln, 1))
    s = s[ok & (cosang >= math.cos(math.radians(off_deg)))]
    if not len(s):
        return 0.0
    hit = 0
    for t in np.linspace(0.02, 0.98, n):
        px, py = ax + t * (bx - ax), ay + t * (by - ay)
        sx, sy = s[:, 2] - s[:, 0], s[:, 3] - s[:, 1]
        l2 = np.maximum(sx * sx + sy * sy, 1e-9)
        u = np.clip(((px - s[:, 0]) * sx + (py - s[:, 1]) * sy) / l2, 0, 1)
        d = np.hypot(px - (s[:, 0] + u * sx), py - (s[:, 1] + u * sy))
        if (d <= DIAG_ON_PT).any():
            hit += 1
    return hit / n


# ══════════════════════════════════════════════════════════════════════════
# dashed rectangles: beams, and members that stop under this slab
# ══════════════════════════════════════════════════════════════════════════

#: a dash is a filled sliver this thin (pt) and between these lengths (pt)
DASH_THICK_MAX_PT = 3.2
DASH_LEN_PT = (2.5, 40.0)
#: pieces of one dashed line are at most this far apart (pt); measured period 10pt, dash 7pt
DASH_GAP_PT = 6.0
#: ... or this many times the longer of the two dashes (a long-dash line: 14pt dash, 10pt gap)
DASH_GAP_RATIO = 1.25
#: a dashed line this long is fitted to its own dash centres, and may differ from its group's angle by FIT_MAX_DEG
FIT_MIN_PT = 20.0
FIT_MAX_DEG = 4.0
#: a dashed side must hold at least this many dashes
DASH_MIN_PIECES = 2
#: the two long sides of a dashed box are this far apart (real inches)
BOX_WIDTH_IN = (MIN_SIDE_IN, 60.0)
#: a closing side lies within this of a long side's end (pt) and spans at least this share
CLOSE_END_PT = 3.0
CLOSE_SPAN = 0.6
#: an open dashed pair is only worth reporting when it runs at least this far (real inches)
OPEN_PAIR_MIN_IN = 48.0
#: an open pair BEARS on a member when both its lines end within this of one edge of it (pt) and
#: its spacing is that edge's length within this share
BEARS_ON_PT = 2.5
BEARS_ON_SPAN = 0.15
#: a beam is at least this many times as long as it is wide; a shorter dashed box is a column below
BEAM_ASPECT_MIN = 2.5


def _dash_pieces(page) -> np.ndarray:
    """(n, 5): centre x, y, direction angle (deg, 0-180), length, thickness for every dark
    filled sliver that is a dash (four corners, thin, short)."""
    out = []
    for d in page.drawings:
        if not d.get("filled") or _lum(d.get("colour")) > DARK_MAX:
            continue
        x0, y0, x1, y1 = d["rect"]
        if max(x1 - x0, y1 - y0) > DASH_LEN_PT[1] + 1:
            continue
        pts = {}
        for it in d["items"]:
            if it[0] != "l":
                pts = None
                break
            for p in (it[1], it[2]):
                pts[(round(p[0], 1), round(p[1], 1))] = p
        if not pts or len(pts) != 4:
            continue
        P = np.array(list(pts.values()), dtype=float)
        c = P.mean(0)
        _u, _s, vt = np.linalg.svd(P - c)
        ax = vt[0]
        ln = float(np.ptp((P - c) @ ax))
        th = float(np.ptp((P - c) @ np.array([-ax[1], ax[0]])))
        if th > DASH_THICK_MAX_PT or not (DASH_LEN_PT[0] <= ln <= DASH_LEN_PT[1]) or ln < 1.5 * th:
            continue
        out.append((c[0], c[1], math.degrees(math.atan2(ax[1], ax[0])) % 180.0, ln, th))
    return np.array(out, dtype=float).reshape(-1, 5)


def _chains(pieces: np.ndarray) -> List[dict]:
    """Collinear dashes joined into dashed lines: {"theta", "a", "b", "n"} (end points, page pt)."""
    chains: List[dict] = []
    if not len(pieces):
        return chains
    order = list(np.argsort(pieces[:, 2]))
    groups: List[List[int]] = []
    for i in order:
        if groups and pieces[i, 2] - pieces[groups[-1][-1], 2] <= 0.8:
            groups[-1].append(i)
        else:
            groups.append([i])
    if len(groups) > 1 and pieces[groups[0][0], 2] + 180.0 - pieces[groups[-1][-1], 2] <= 0.8:
        groups[0] = groups[-1] + groups[0]
        groups.pop()
    for g in groups:
        sub = pieces[g]
        th = float(np.degrees(np.angle(np.exp(2j * np.radians(sub[:, 2])).mean())) / 2.0) % 180.0
        u = np.array([math.cos(math.radians(th)), math.sin(math.radians(th))])
        nrm = np.array([-u[1], u[0]])
        s = sub[:, :2] @ u
        t = sub[:, :2] @ nrm
        lines: List[List[int]] = []
        for i in np.argsort(t):
            if lines and t[i] - t[lines[-1][-1]] <= 0.9:
                lines[-1].append(i)
            else:
                lines.append([i])
        for ln in lines:
            ln = sorted(ln, key=lambda i: s[i])
            runs, cur = [], [ln[0]]
            for i in ln[1:]:
                gap = (s[i] - sub[i, 3] / 2) - (s[cur[-1]] + sub[cur[-1], 3] / 2)
                if gap <= max(DASH_GAP_PT, DASH_GAP_RATIO * max(sub[i, 3], sub[cur[-1], 3])):
                    cur.append(i)
                else:
                    runs.append(cur)
                    cur = [i]
            runs.append(cur)
            for r in runs:
                if len(r) < DASH_MIN_PIECES:
                    continue
                # THE LINE'S OWN ANGLE. The angle groups above chain neighbour to neighbour, so on a sheet with dashes at
                # many angles a skewed line lands in the group of the sheet's axis: it is fitted to its own dash centres.
                lu, ln_, lth = u, nrm, th
                C_ = sub[r, :2]
                if len(r) >= 3 and float(np.ptp(C_ @ u)) >= FIT_MIN_PT:
                    ax = np.linalg.svd(C_ - C_.mean(0))[2][0]
                    ax = ax if float(ax @ u) >= 0 else -ax
                    if float(ax @ u) >= math.cos(math.radians(FIT_MAX_DEG)):
                        lu, ln_ = ax, np.array([-ax[1], ax[0]])
                        lth = math.degrees(math.atan2(ax[1], ax[0])) % 180.0
                tm = float(np.mean(C_ @ ln_))
                s0 = float(min(sub[i, :2] @ lu - sub[i, 3] / 2 for i in r))
                s1 = float(max(sub[i, :2] @ lu + sub[i, 3] / 2 for i in r))
                chains.append({"theta": lth, "a": s0 * lu + tm * ln_, "b": s1 * lu + tm * ln_, "n": len(r)})
    return chains


def dashed_rectangles(page, ppi: float) -> List[dict]:
    """Closed dashed rectangles: two parallel dashed long sides W apart, each end shut by a dashed
    side across (any rotation: a skewed facade skews what runs along it).
    ([{"poly", "theta", "L_pt", "W_pt"}], open pairs): two parallel dashed lines a box width apart
    whose ends are not drawn."""
    ch = _chains(_dash_pieces(page))
    out = []
    open_pairs = []
    used = set()
    for i, a in enumerate(ch):
        th = a["theta"]
        u = np.array([math.cos(math.radians(th)), math.sin(math.radians(th))])
        nrm = np.array([-u[1], u[0]])
        a_s = sorted((a["a"] @ u, a["b"] @ u))
        a_t = float(a["a"] @ nrm)
        for j, b in enumerate(ch):
            if j <= i or abs(((a["theta"] - b["theta"]) + 90.0) % 180.0 - 90.0) > 1.0:
                continue
            b_s = sorted((b["a"] @ u, b["b"] @ u))
            b_t = float(b["a"] @ nrm)
            w = abs(b_t - a_t)
            if not (BOX_WIDTH_IN[0] * ppi <= w <= BOX_WIDTH_IN[1] * ppi):
                continue
            lo_ov, hi_ov = max(a_s[0], b_s[0]), min(a_s[1], b_s[1])
            if hi_ov - lo_ov < 0.6 * min(a_s[1] - a_s[0], b_s[1] - b_s[0]):
                continue
            left, right = min(a_s[0], b_s[0]), max(a_s[1], b_s[1])
            t_lo, t_hi = sorted((a_t, b_t))
            ok = {left: False, right: False}
            for k, c in enumerate(ch):
                if k in (i, j) or abs(((c["theta"] - th) % 180.0) - 90.0) > 1.0:
                    continue
                ca, cb = float(c["a"] @ u), float(c["b"] @ u)
                if abs(ca - cb) > CLOSE_END_PT:
                    continue                      # not across
                pos = (ca + cb) / 2
                tt = sorted((float(c["a"] @ nrm), float(c["b"] @ nrm)))
                if min(tt[1], t_hi + 1.0) - max(tt[0], t_lo - 1.0) < CLOSE_SPAN * (t_hi - t_lo):
                    continue
                for e in ok:
                    if abs(pos - e) <= CLOSE_END_PT:
                        ok[e] = True
            if not all(ok.values()):
                if hi_ov - lo_ov >= OPEN_PAIR_MIN_IN * ppi:
                    open_pairs.append({"theta": th % 90.0, "s0": lo_ov, "s1": hi_ov, "t_lo": t_lo, "t_hi": t_hi,
                                       "u": u, "n": nrm})
                continue
            used.add((i, j))
            corners = [left * u + t_lo * nrm, right * u + t_lo * nrm, right * u + t_hi * nrm, left * u + t_hi * nrm]
            out.append({"poly": [tuple(map(float, p)) for p in corners], "theta": th % 90.0,
                        "L_pt": float(right - left), "W_pt": float(t_hi - t_lo)})
    uniq = []
    for r in out:
        c = np.mean(r["poly"], axis=0)
        if any(np.hypot(*(np.mean(q["poly"], axis=0) - c)) < 2.0 and abs(q["L_pt"] - r["L_pt"]) < 3 for q in uniq):
            continue
        uniq.append(r)
    return uniq, open_pairs


def _beam_row(poly, th, ppi, hatch, L, W, short_) -> dict:
    row = _member_row("beam", poly, th, ppi, speckle=0, hatch=hatch, width=0.0,
                      extra={"system": "concrete_beam", "line_style": "dashed", "size": None,
                             "size_from": None, "width_in": round(short_, 1),
                             "orient": "h" if abs(th) < 45 and L >= W else "v"})
    return row


def _open_pair_poly(o):
    u, n = o["u"], o["n"]
    return [tuple(map(float, p)) for p in (o["s0"] * u + o["t_lo"] * n, o["s1"] * u + o["t_lo"] * n,
                                            o["s1"] * u + o["t_hi"] * n, o["s0"] * u + o["t_hi"] * n)]


def _bearing_member(o, taken) -> Optional[str]:
    """Does an end of this open pair lie on one edge of a member already read? Both lines must end
    on that edge and the lines' spacing must be the edge's length."""
    u, n = o["u"], o["n"]
    for e in taken:
        poly = e["polygon"]
        for k in range(len(poly)):
            a, b = np.array(poly[k], float), np.array(poly[(k + 1) % len(poly)], float)
            edge = float(np.linalg.norm(b - a))
            if edge < 1e-6 or abs(edge - (o["t_hi"] - o["t_lo"])) > BEARS_ON_SPAN * edge:
                continue
            for s_end in (o["s0"], o["s1"]):
                p1, p2 = s_end * u + o["t_lo"] * n, s_end * u + o["t_hi"] * n
                if (_pt_seg(p1, a, b) <= BEARS_ON_PT and _pt_seg(p2, a, b) <= BEARS_ON_PT
                        and _pt_seg(a, p1, p2) <= BEARS_ON_PT and _pt_seg(b, p1, p2) <= BEARS_ON_PT):
                    return e["element"]
    return None


def _pt_seg(p, a, b) -> float:
    ab = b - a
    t = float(np.clip(((p - a) @ ab) / max(float(ab @ ab), 1e-9), 0.0, 1.0))
    return float(np.linalg.norm(p - (a + t * ab)))


def read_dashed(page, ink: Optional[dict] = None, taken: Sequence[dict] = ()) -> Dict[str, Any]:
    """Dashed rectangles as beams (long) or members that stop under this slab (short, hatched)."""
    ink = ink or _ink(page)
    ppi = sheet_pt_per_in(page)
    if ppi is None:
        return {"elements": [], "skipped": [{"what": "dashed rectangles", "why":
                "the sheet prints no single scale: sizes unknown", "at": None, **_box_size(None, None)}]}
    els, skipped = [], []
    rects, opens = dashed_rectangles(page, ppi)
    for r in rects:
        poly = r["poly"]
        L, W = r["L_pt"] / ppi, r["W_pt"] / ppi
        long_, short_ = max(L, W), min(L, W)
        hatch = _count_inside(poly, ink["hatch"], mids=True)
        cx, cy = np.mean(poly, axis=0)
        th = r["theta"]
        if long_ / short_ >= BEAM_ASPECT_MIN and long_ > COLUMN_MAX_IN:
            els.append(_beam_row(poly, th, ppi, hatch, L, W, short_))
        elif long_ <= COLUMN_MAX_IN and long_ / short_ <= COLUMN_ASPECT_MAX and hatch >= HATCH_MIN:
            els.append(_member_row("column", poly, th, ppi, speckle=0, hatch=hatch, width=0.0,
                                   drawn_as="below", extra={"system": "concrete_column", "line_style": "dashed"}))
        else:
            skipped.append({"what": "dashed rectangle", "why": f"{short_:.0f}x{long_:.0f} in with {hatch} hatch strokes "
                            "is neither a beam nor a hatched column below", "at": [round(float(cx), 1), round(float(cy), 1)],
                            **_box_size(_poly_box(poly), ppi), **_shape(poly)})
    # open pairs: a beam only when it BEARS on a member read solid (both lines start on one edge)
    seen_open = []
    for o in opens:
        poly, side = _open_pair_poly(o), None
        cx, cy = np.mean(poly, axis=0)
        if any(math.dist((cx, cy), q) < 3.0 for q in seen_open):
            continue
        seen_open.append((float(cx), float(cy)))
        host = _bearing_member(o, taken)
        W = (o["t_hi"] - o["t_lo"]) / ppi
        L = (o["s1"] - o["s0"]) / ppi
        if host is not None and L / W >= BEAM_ASPECT_MIN:
            row = _beam_row(poly, o["theta"], ppi, 0, L, W, W)
            row["attrs"]["end_open"] = True
            row["attrs"]["bears_on"] = host
            els.append(row)
        else:
            skipped.append({"what": "open dashed pair", "why": f"two dashed lines {W:.0f} in apart over {L:.0f} in, "
                            "no end drawn and no member for them to start on", "at": [round(float(cx), 1), round(float(cy), 1)],
                            **_box_size(_poly_box(poly), ppi), **_shape(poly)})
    return {"elements": els, "skipped": skipped}


# ══════════════════════════════════════════════════════════════════════════
# members that stop under this slab: a hatched box with a dashed hairline outline
# ══════════════════════════════════════════════════════════════════════════

#: hatch strokes of one box are linked when their midpoints are within this many times the
#: median nearest-neighbour distance (measured: 5.1pt spacing across the hatch)
HATCH_LINK = 1.8
#: a dashed outline covers at least this share of the box's perimeter
OUTLINE_COVER_MIN = 0.5
OUTLINE_ON_PT = 0.4
#: ... and EVERY side of it at least this much (a hatched strip with one solid edge is not a box)
OUTLINE_SIDE_MIN = 0.3


def _min_area_rect(P: np.ndarray):
    best = None
    for th in np.arange(0.0, 90.0, 0.25):
        c, s = math.cos(math.radians(th)), math.sin(math.radians(th))
        x = P[:, 0] * c + P[:, 1] * s
        y = -P[:, 0] * s + P[:, 1] * c
        a = (x.max() - x.min()) * (y.max() - y.min())
        if best is None or a < best[0] - 1e-9:
            best = (a, th, x.min(), y.min(), x.max(), y.max())
    _a, th, x0, y0, x1, y1 = best
    poly = _rot([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], th, inv=True)
    return poly, th


def _perimeter_cover(poly, segs: np.ndarray) -> Tuple[float, float]:
    """(overall share, the worst side's share) of the perimeter within OUTLINE_ON_PT of a stroke."""
    lo = np.min(poly, axis=0) - 2.0
    hi = np.max(poly, axis=0) + 2.0
    m = ((segs[:, [0, 2]].max(1) >= lo[0]) & (segs[:, [0, 2]].min(1) <= hi[0])
         & (segs[:, [1, 3]].max(1) >= lo[1]) & (segs[:, [1, 3]].min(1) <= hi[1]))
    s = segs[m]
    if not len(s):
        return 0.0, 0.0
    hit = tot = 0
    worst = 1.0
    for i in range(4):
        h0 = t0 = 0
        a, b = np.array(poly[i]), np.array(poly[(i + 1) % 4])
        n = max(int(np.linalg.norm(b - a) / 0.5), 2)
        for t in np.linspace(0.0, 1.0, n):
            q = a + t * (b - a)
            sx, sy = s[:, 2] - s[:, 0], s[:, 3] - s[:, 1]
            l2 = np.maximum(sx * sx + sy * sy, 1e-9)
            u = np.clip(((q[0] - s[:, 0]) * sx + (q[1] - s[:, 1]) * sy) / l2, 0, 1)
            d = np.hypot(q[0] - (s[:, 0] + u * sx), q[1] - (s[:, 1] + u * sy))
            t0 += 1
            h0 += bool((d <= OUTLINE_ON_PT).any())
        tot, hit = tot + t0, hit + h0
        worst = min(worst, h0 / max(t0, 1))
    return hit / max(tot, 1), worst


def read_below(page, ink: Optional[dict] = None, solid: Sequence[dict] = ()) -> Dict[str, Any]:
    """Columns and walls that stop under this slab: a box full of diagonal hatch whose outline is
    a dashed hairline. A box already read solid is not read again."""
    from scipy.spatial import cKDTree
    ink = ink or _ink(page)
    ppi = sheet_pt_per_in(page)
    H = ink["hatch"]
    els, skipped = [], []
    if len(H) < HATCH_MIN:
        return {"elements": els, "skipped": skipped}
    if ppi is None:
        return {"elements": els, "skipped": [{"what": "hatched boxes", "why":
                "the sheet prints no single scale: sizes unknown", "at": None, **_box_size(None, None)}]}
    mid = np.stack([(H[:, 0] + H[:, 2]) / 2, (H[:, 1] + H[:, 3]) / 2], 1)
    tree = cKDTree(mid)
    nn = tree.query(mid, k=2)[0][:, 1]
    link = HATCH_LINK * float(np.median(nn[np.isfinite(nn)]))
    parent = list(range(len(H)))
    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for i, j in tree.query_pairs(link):
        parent[find(i)] = find(j)
    groups = defaultdict(list)
    for i in range(len(H)):
        groups[find(i)].append(i)
    solid_boxes = [(_bbox_of(e["polygon"]), e["polygon"]) for e in solid]
    for g in groups.values():
        if len(g) < HATCH_MIN:
            continue
        P = np.vstack([H[g][:, :2], H[g][:, 2:]])
        poly, th = _min_area_rect(P)
        cx, cy = np.mean(poly, axis=0)
        a = math.dist(poly[0], poly[1]) / ppi
        b = math.dist(poly[1], poly[2]) / ppi
        L, T = max(a, b), min(a, b)
        if T < MIN_SIDE_IN:
            continue
        if any(sb[0] <= cx <= sb[2] and sb[1] <= cy <= sb[3] for sb, _p in solid_boxes):
            continue                                   # drawn solid at this level
        enclosed = sum(1 for _sb, sp in solid_boxes
                       if _count_inside(poly, np.array([_centroid(sp)], dtype=float))
                       and area(sp) < 0.9 * area(poly))
        if enclosed:
            skipped.append({"what": "hatched dashed box", "why": f"it encloses {enclosed} member(s) drawn solid on this "
                            "sheet: a hatched body around them, not one member",
                            "at": [round(float(cx), 1), round(float(cy), 1)], **_box_size(_poly_box(poly), ppi), **_shape(poly)})
            continue
        cov, worst = _perimeter_cover(poly, ink["segs"])
        if cov < OUTLINE_COVER_MIN or worst < OUTLINE_SIDE_MIN:
            # hatched but not outlined on every side: not a member, but recorded
            skipped.append({"what": "hatched area", "why": "not outlined on every side: not read",
                            "at": [round(float(cx), 1), round(float(cy), 1)], **_box_size(_poly_box(poly), ppi), **_shape(poly)})
            continue
        if L <= COLUMN_MAX_IN and L / T <= COLUMN_ASPECT_MAX:
            kind = "column"
        elif L / T >= WALL_ASPECT_MIN and T <= WALL_THICK_MAX_IN:
            kind = "shear_wall"
        else:
            skipped.append({"what": "hatched dashed box", "why": f"{T:.0f}x{L:.0f} in is neither a column nor a wall",
                            "at": [round(float(cx), 1), round(float(cy), 1)], **_box_size(_poly_box(poly), ppi), **_shape(poly)})
            continue
        row = _member_row(kind, poly, th, ppi, speckle=0, hatch=len(g), width=0.0, drawn_as="below",
                          extra={"system": "concrete_wall" if kind == "shear_wall" else "concrete_column",
                                 "line_style": "dashed", "outline_cover": round(cov, 2)})
        els.append(row)
    return {"elements": els, "skipped": skipped}


# ══════════════════════════════════════════════════════════════════════════
# registering a layerless structural sheet onto its architectural plan
# ══════════════════════════════════════════════════════════════════════════

UNDERLAY_BASIS = ("S sheet's architectural underlay (its light ink) registered to the A plan by the "
                  "shared offset rule: the S sheet's own structure and notes are not the architect's "
                  "drawing and are left out of the corners")
#: dark architectural linework stands in for a wall layer when the A plan has none: a stroke at
#: least this long (pt), sampled every this many pt
INK_MIN_LEN_PT = 8.0
INK_STEP_PT = 1.0


def underlay_sheet(page) -> Optional[dict]:
    """The sheet dict plan_sheet.register_offset takes, built from the S sheet's UNDERLAY only
    (light grey ink): the architectural plan the engineer drew over. Registering the whole sheet
    to the A plan counts the structure's own rebar, notes and legend as corners that are not on
    the A plan; measured on Baily S-201/A-102: 337 of 5545 corners (0.06) and a wrong best peak,
    against 3029 of 3159 (0.96) on the underlay. None when the sheet has no underlay."""
    from lib import plan_sheet as PS
    segs = []
    for d in page.drawings:
        lum = _lum(d.get("colour"))
        if d.get("width") and UNDERLAY_MIN <= lum < UNDERLAY_MAX:
            for it in d["items"]:
                if it[0] == "l":
                    segs.append((it[1][0], it[1][1], it[2][0], it[2][1]))
    if not segs:
        return None
    return {"corners": PS.viewport(PS.corners(segs), page.width, PS.display_segments(page), page.height), "segs": segs}


def dark_ink_points(page) -> np.ndarray:
    """Points along the dark architectural linework (strokes at least INK_MIN_LEN_PT long)."""
    pts = []
    for d in page.drawings:
        if not d.get("width") or _lum(d.get("colour")) > DARK_MAX:
            continue
        for it in d["items"]:
            if it[0] != "l":
                continue
            (x1, y1), (x2, y2) = it[1], it[2]
            L = math.hypot(x2 - x1, y2 - y1)
            if L < INK_MIN_LEN_PT:
                continue
            t = np.linspace(0.0, 1.0, max(int(L / INK_STEP_PT), 1) + 1)
            pts.append(np.stack([x1 + t * (x2 - x1), y1 + t * (y2 - y1)], 1))
    return np.vstack(pts) if pts else np.zeros((0, 2))


def ink_left(got: Dict[str, Any], els: Sequence[dict]) -> List[dict]:
    """The drawn things no reader named, on the members as they STAND: the place of one that was dropped is such a thing again."""
    if got.get("ink_areas") is None:
        return []
    key = lambda p: tuple(round(float(v), 1) for q in p for v in q)
    now = {key(e["polygon"]) for e in els if e.get("polygon")}
    ppi = (got.get("evidence") or {}).get("ppi") or 1.0
    out = list(got["ink_areas"])
    for p in got.get("ink_named") or []:
        if key(p) not in now:
            xs, ys = [float(q[0]) for q in p], [float(q[1]) for q in p]
            out.append({"ink": "outline", "box": [round(v, 2) for v in (min(xs), min(ys), max(xs), max(ys))],
                        "size_in": [round((max(xs) - min(xs)) / ppi), round((max(ys) - min(ys)) / ppi)],
                        "polys": [[[round(float(x), 2), round(float(y), 2)] for x, y in p]]})
    return out


def read_concrete(page, by_layer: bool = True, of_set: Any = None) -> Dict[str, Any]:
    """Every concrete element on one framing plan, in ITS display space (the shape
    plan_structural.read_elements returns)."""
    if any(d.get("layer") for d in page.drawings):
        page = _Members(page)
    ink = _ink(page, by_layer)
    mem = read_members(page, ink)
    opn = read_openings(page, ink, mem["elements"])
    for e, mark in _crossed_columns(page, ink, opn["elements"], mem["elements"], mem.get("ppi")):
        opn["elements"] = [o for o in opn["elements"] if o is not e]
        th = float(e["attrs"].get("skew_deg") or 0.0) % 90.0
        mem["elements"].append(_member_row("column", e["polygon"], th, mem["ppi"], speckle=0, hatch=0, width=e["evidence"]["outline_pen_pt"],
                                           extra={"crossed_box": True, "mark_beside": mark}))
    blw = read_below(page, ink, mem["elements"])
    # a beam may bear on a member read solid OR on one that stops under this slab (a roof beam
    # lands on the columns below it)
    dsh = read_dashed(page, ink, mem["elements"] + blw["elements"])
    plan_scheduled_beams.into(dsh, page, mem.get("ppi"), dsh["elements"], mem["elements"] + blw["elements"],
                              lambda P, th, L, W: _beam_row(P, th, mem["ppi"], 0, L, W, W), of_set)
    # a closed outline that is also an opening is the opening's: not a second, unread member
    ob = [_bbox_of(e["polygon"]) for e in opn["elements"]]
    # (the SAME outline only: a different, bigger shape around an opening stays recorded)
    mem["skipped"] = [k for k in mem["skipped"] if not (k.get("box") and any(
        all(abs(k["box"][i] - b[i]) <= 1.5 for i in range(4)) for b in ob))]
    els = mem["elements"] + opn["elements"] + dsh["elements"] + blw["elements"]
    squares = _around_areas(mem.get("around") or [], mem.get("ppi"))
    skipped = mem["skipped"] + opn["skipped"] + dsh["skipped"] + blw["skipped"]
    # (a member that was read is never a note symbol, whatever lines and arcs stand round it)
    notes = [b for b in note_symbols(page, ink, mem.get("ppi"))
             if not any(e.get("element") != "slab_opening" and _count_inside(e["polygon"], np.array(
                 [[(b[0] + b[2]) / 2, (b[1] + b[3]) / 2]])) for e in els)]
    # a note symbol is not concrete: its pieces count nowhere, and it is named as what it is
    skipped = [k for k in skipped if not (k.get("box") and any(all(abs(k["box"][i] - b[i]) <= 3.0 for i in range(4))
                                                                for b in notes))]
    skipped += [{"what": "note symbol", "why": "note symbol, not checked as concrete",
                 "at": [round((b[0] + b[2]) / 2, 1), round((b[1] + b[3]) / 2, 1)], **_box_size(b, mem.get("ppi"))} for b in notes]
    if notes:
        keep = ~_in_boxes(ink["speckle"], notes)
        ink = dict(ink, speckle=ink["speckle"][keep], kinds=[k for k, f in zip(ink["kinds"], keep) if f],
                   unread=[u for u in ink["unread"] if not any(all(abs(u[1][i] - b[i]) <= 3.0 for i in range(4)) for b in notes)])
    skipped += _unread_outlines(ink, mem.get("ppi"), els, skipped)
    skipped += _open_outlines(ink, mem.get("ppi"), els, skipped)
    from lib import plan_sheet as PS
    edge = PS.pc.drawing_edge(PS.display_segments(page), page.width, page.height)
    skipped += _texture_left(ink, mem.get("ppi"), edge, els, skipped)
    skipped = _hatched_ends(skipped, mem.get("ppi"))
    # what it is called is one thing, what the drawing proves another: only a proven one is not asked about (lib.plan_column_proof)
    solid = [e["polygon"] for e in els if e.get("element") in ("column", "shear_wall")]
    for k in skipped:
        if k.get("box") and (k["what"] == "note symbol" and plan_explained.note_symbol(page, k["box"])
                             or k["what"] == "end of a hatched wall" and plan_explained.wall_end(ink, k["box"], mem.get("ppi"), solid)):
            k["proven"] = True
    pieces = concrete_pieces(ink, els)
    pieces = pieces[pieces[:, 0] < edge]
    if squares:
        pieces = pieces[~_in_members(pieces[:, :2], [a["square"] for a in squares])]
    unread = unread_concrete(pieces, mem.get("ppi"), els)
    fills = plan_fill_styles.fill_areas(page, mem.get("ppi"), els, unread + squares, ink["segs"], _min_area_rect, edge)
    # what else is surely drawn as something solid, in a style no reader knows (lib.plan_unread). The whole sheet: no pipe goes
    # through a title block, and a line taken for its edge by mistake must not hide a piece of the plan
    named = [e["polygon"] for e in els if e.get("polygon")]
    seen: List[Any] = []
    more = [a["square"] for a in squares] + [f["poly"] for f in fills] \
        + [[[c[0], c[1]], [c[2], c[1]], [c[2], c[3]], [c[0], c[3]]] for u in unread for c in u["cells"]]
    left = plan_unread.areas(page, mem.get("ppi"), named + more,
                             [e["polygon"] for e in els if e.get("polygon") and e.get("element") != "slab_opening"] + more, seen)
    if left is not None:
        fills = plan_fill_styles.drawn(fills, seen)
    for n, mark in wall_marks(page, els, mem.get("ppi")).items():
        els[n]["attrs"]["wall_mark"] = mark
    return {"elements": els, "unassigned_tags": [], "fill_areas": fills, "ink_areas": left, "ink_named": named,
            "skipped": skipped,
            "viewport": [0.0, 0.0, round(float(edge), 1), round(float(page.height), 1)],
            "texture_pieces": pieces.round(2).tolist(),
            "unread_areas": unread,
            "around_areas": squares,
            "note_symbols": len(notes),
            "printed_scales": len(printed_scales(page)),
            "untied_marks": [m for m in _untied_marks(page, els, mem.get("ppi")) if plan_scheduled_beams.name_of(m["mark"]) not in dsh["beams_told"]],
            "beams_refused": dsh["beams_refused"],
            # marks printed as text are checked here; outlined lettering is read later, from the picture (plan_member_marks)
            "marks_checked": bool(member_census([{"text": t, "x": x, "y": y} for t, x, y in (getattr(page, "words", None) or [])],
                                                els, mem.get("ppi"))["tied"]),
            "evidence": {"reader": "concrete", "ppi": mem.get("ppi"), "outlines": len(ink["outlines"])}}


__all__ = ["underlay_sheet", "dark_ink_points", "UNDERLAY_BASIS", "read_concrete", "read_members", "read_openings", "sheet_pt_per_in", "simplify",
           "rect_angle", "split_rectilinear"]
