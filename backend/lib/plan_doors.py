"""Doors and openings for the 3D model, read from what a plan DRAWS.

The model holds walls; a wall row says nothing about a door. Only a few door
tags are printed on a floor (most interior doors carry none), so a door can
only come from the drawn geometry:

  A DOOR IS A DRAWN SWING AT A GAP IN THE WALLS. The leaf of an open door is a
  thin panel drawn at an angle, hinged on a jamb (the end of a wall piece), and
  its swing is a thin arc round the hinge. A door is found where such a leaf
  stands on the end of a wall piece and the wall runs on past the leaf's reach:
  the opening is the gap between that wall end and the next thing the wall
  line meets. Hinge side and swing side are the DRAWN ones (which end the leaf
  stands on, which side of the wall it opens to).

  AN OPENING IS A GAP WITH NO DRAWN SWING. Two wall ends that face each other
  across a doorway-sized gap, with no wall drawn in the gap and no swing: a
  cased opening. No leaf is drawn and it is never called a door.

  A GAP THAT IS NEITHER IS LEFT ALONE: too narrow or too wide to be a doorway,
  not in line, or with wall drawn across it.

Nothing here invents a wall and nothing here changes any quantity: the wall
rows are read, never written, and the output is only for the 3D picture.

Pure of the database and of R2. Nothing here writes.
"""
from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

#: a leaf is a thin drawn panel: length and thickness, inches of real door
LEAF_LEN_IN = (14.0, 60.0)
LEAF_THICK_IN = (0.1, 2.6)
#: how far past the leaf's drawn end the hinge is looked for (inches): the drawn
#: leaf panel is a little shorter than the door it belongs to
HINGE_REACH_IN = 16.0
#: a doorway is a gap this wide (inches); a leaf's gap may be a little wider
DOOR_GAP_IN = (14.0, 120.0)
#: a door is drawn open at most this far from closed (degrees), and its leaf is about the width of its gap
MAX_OPEN_DEG = 85.0
#: a leaf drawn within this many degrees of its own gap is not a swing: it is the glass of a window or a sash line
MIN_OPEN_DEG = 15.0
#: how far (points) a leaf's hinge end may lie off the end of its jamb piece: a door frame draws a small cap past the wall end
HINGE_TOL_PT = 6.0
LEAF_TO_GAP = (0.9, 2.4)
OPENING_GAP_IN = (24.0, 96.0)
#: a leaf drawn this close to an axis is a wall piece, not a swung leaf (degrees)
AXIS_SNAP_DEG = 3.0
#: two ends are "in line" when their centre lines are within this many wall thicknesses
LINE_TOL_T = 1.5
#: the nominal door height drawn when no label prints one (inches)
NOMINAL_DOOR_IN = 80.0
#: the height words a label may print for a door (inches): anything else is a window or a sign
DOOR_HEIGHT_IN = (72.0, 108.0)


def _unit(v):
    n = math.hypot(v[0], v[1]) or 1.0
    return (v[0] / n, v[1] / n)


def _axis_of(r) -> str:
    return "h" if (r[2] - r[0]) >= (r[3] - r[1]) else "v"


def _inside(p, r, tol) -> bool:
    return r[0] - tol <= p[0] <= r[2] + tol and r[1] - tol <= p[1] <= r[3] + tol


# ── leaves ─────────────────────────────────────────────────────────────────

def leaf_pairs(drawings: Sequence[dict], ppi: float, theta: float = 0.0, square: bool = False) -> List[Dict[str, Any]]:
    """The door leaves drawn open: a leaf is two dark parallel lines a leaf's thickness apart, standing at an
    angle to both axes of the frame. A door drawn open a full quarter turn stands square to
    its wall: it cannot be told from the thin line pairs of a fixture or a cabinet, so it is not read here. `theta` turns the frame
    (degrees) for a wing drawn off the page's axes. [{"a": end, "b": end, "len": points}]: the ends are on the
    leaf's own centre line, in the turned frame."""
    th = math.radians(theta)
    ct, st = math.cos(th), math.sin(th)

    def fr(p):                              # page -> frame
        return (p[0] * ct + p[1] * st, -p[0] * st + p[1] * ct)

    lines = []
    for d in drawings:
        if d.get("filled") or (d.get("width") or 0) < 0.2:
            continue
        c = d.get("colour")
        if not c or max(c) > 90:
            continue
        for it in d["items"]:
            if it[0] != "l":
                continue
            ln = math.dist(it[1], it[2])
            if not (LEAF_LEN_IN[0] * ppi * 0.6 <= ln <= LEAF_LEN_IN[1] * ppi):
                continue
            a, b = fr(it[1]), fr(it[2])
            ang = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 180.0
            on_axis = min(ang % 90.0, 90.0 - ang % 90.0) < AXIS_SNAP_DEG
            if on_axis != square:           # `square`: only the leaves standing square to their wall (a quarter turn)
                continue
            lines.append((a, b, ang, ln))
    # neighbours by a coarse grid over the line middles: a leaf's two edges lie within a few points of each other
    cell = 6.0
    grid: Dict[Tuple[int, int], List[int]] = {}
    for i, (a, b, _g, _l) in enumerate(lines):
        grid.setdefault((int((a[0] + b[0]) / 2 // cell), int((a[1] + b[1]) / 2 // cell)), []).append(i)
    out, used = [], set()
    thick = (LEAF_THICK_IN[0] * ppi, LEAF_THICK_IN[1] * ppi)
    for i, (a1, b1, g1, l1) in enumerate(lines):
        gx, gy = int((a1[0] + b1[0]) / 2 // cell), int((a1[1] + b1[1]) / 2 // cell)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for j in grid.get((gx + dx, gy + dy), ()):
                    if j <= i:
                        continue
                    a2, b2, g2, l2 = lines[j]
                    dg = abs(g1 - g2)
                    if min(dg, 180.0 - dg) > 2.0 or abs(l1 - l2) > 0.15 * max(l1, l2) + 1.0:
                        continue
                    u = (math.cos(math.radians(g1)), math.sin(math.radians(g1)))
                    nrm = (-u[1], u[0])
                    sep = abs((a2[0] - a1[0]) * nrm[0] + (a2[1] - a1[1]) * nrm[1])
                    if not (thick[0] <= sep <= thick[1]):
                        continue
                    p1 = sorted(((x[0] * u[0] + x[1] * u[1]) for x in (a1, b1)))
                    p2 = sorted(((x[0] * u[0] + x[1] * u[1]) for x in (a2, b2)))
                    if min(p1[1], p2[1]) - max(p1[0], p2[0]) < 0.75 * min(l1, l2):
                        continue
                    lo, hi = max(p1[0], p2[0]), min(p1[1], p2[1])
                    mid = ((a1[0] + a2[0]) / 2, (a1[1] + a2[1]) / 2)
                    m_al = mid[0] * u[0] + mid[1] * u[1]
                    A = (mid[0] + u[0] * (lo - m_al), mid[1] + u[1] * (lo - m_al))
                    B = (mid[0] + u[0] * (hi - m_al), mid[1] + u[1] * (hi - m_al))
                    key = (round(A[0] / 2), round(A[1] / 2), round(B[0] / 2), round(B[1] / 2))
                    if key in used:
                        continue
                    used.add(key)
                    out.append({"a": A, "b": B, "len": hi - lo})
    return out


# ── what the walls do around a point ───────────────────────────────────────

class _Walls:
    """The wall rectangles of one page (points), with the questions the door
    finder asks of them. Every wall that was read is here, proven or not: a door
    stands in the walls that were drawn, not only the ones whose length is
    confirmed."""

    def __init__(self, rects: Sequence[Sequence[float]]):
        self.r = [tuple(float(z) for z in r) for r in rects if r and r[2] > r[0] and r[3] > r[1]]
        # most thick-and-long enough to be a wall piece, as the reader stores them
        self.ax = [_axis_of(r) for r in self.r]

    def hit(self, p, tol: float = 0.8) -> Optional[int]:
        best, bd = None, 1e9
        for i, r in enumerate(self.r):
            if _inside(p, r, tol):
                d = abs((r[0] + r[2]) / 2 - p[0]) + abs((r[1] + r[3]) / 2 - p[1])
                if d < bd:
                    best, bd = i, d
        return best

    def thickness(self, i: int) -> float:
        r = self.r[i]
        return min(r[2] - r[0], r[3] - r[1])

    def cast(self, axis: str, start: float, c: float, t: float, sign: int, limit: float, skip: Sequence[int] = ()):
        """First wall piece the centre line (`axis`, cross coordinate `c`) meets going from `start` in
        `sign` direction within `limit` points: (distance, index) or None."""
        best = None
        for i, r in enumerate(self.r):
            if i in skip:
                continue
            if axis == "h":
                if not (r[1] <= c + t * 0.25 and r[3] >= c - t * 0.25):
                    continue
                a0, a1 = r[0], r[2]
            else:
                if not (r[0] <= c + t * 0.25 and r[2] >= c - t * 0.25):
                    continue
                a0, a1 = r[1], r[3]
            d = (a0 - start) if sign > 0 else (start - a1)
            if d < -0.4:       # behind the start, or already inside the piece
                if (a0 - 0.4 <= start <= a1 + 0.4):
                    continue
                continue
            if d <= limit and (best is None or d < best[0]):
                best = (max(d, 0.0), i)
        return best


# ── the finder ─────────────────────────────────────────────────────────────

def _opening_from_end(walls: _Walls, ji: int, end_sign: int, ppi: float, skip=()):
    """The gap that starts at the free end of wall piece `ji` facing `end_sign` (+1 = toward larger
    coordinates): {"axis","c","t","a0","a1","partner"} or None. `a0 < a1` along the wall axis."""
    r = walls.r[ji]
    ax = walls.ax[ji]
    t = walls.thickness(ji)
    c = (r[1] + r[3]) / 2 if ax == "h" else (r[0] + r[2]) / 2
    a_end = (r[2] if end_sign > 0 else r[0]) if ax == "h" else (r[3] if end_sign > 0 else r[1])
    probe = (a_end + end_sign * 1.0, c) if ax == "h" else (c, a_end + end_sign * 1.0)
    other = walls.hit(probe, 0.0)
    if other is not None and other != ji:
        return None                          # the wall runs on past this end: it is not a free end
    got = walls.cast(ax, a_end, c, t, end_sign, DOOR_GAP_IN[1] * ppi, skip=(ji,) + tuple(skip))
    if got is None:
        return None
    dist, pi = got
    if dist < DOOR_GAP_IN[0] * ppi:
        return None
    a0, a1 = (a_end, a_end + end_sign * dist) if end_sign > 0 else (a_end - dist, a_end)
    return {"axis": ax, "c": c, "t": t, "a0": a0, "a1": a1, "partner": pi, "jamb": ji}


def _frame_fns(theta: float):
    th = math.radians(theta)
    ct, st = math.cos(th), math.sin(th)
    return (lambda p: (p[0] * ct + p[1] * st, -p[0] * st + p[1] * ct)), (lambda p: (p[0] * ct - p[1] * st, p[0] * st + p[1] * ct))


def body_rects(drawings: Sequence[dict], max_pt: float, theta: float = 0.0) -> List[Tuple[float, float, float, float]]:
    """The wall-coloured bodies drawn on the page (a jamb return, a short wall piece the wall reader
    did not keep as a wall): the bounding rectangle of each closed filled subpath of the wall fill's colour
    with square corners in the frame turned by `theta`, small enough to be a jamb or a wall piece (`max_pt`
    on its long side)."""
    from lib.plan_walls_unlayered import _is_tan, subpath_rects
    fr, _back = _frame_fns(theta)
    out = []
    for d in drawings:
        c = d.get("colour")
        if not (d.get("filled") and c and len(c) == 3):
            continue
        # wall fill (tan) or the dark grey of a fire-rated door frame / jamb block (equal channels, dark)
        if not (bool(_is_tan(np.array([[c]], dtype=np.uint8))[0, 0]) or (c[0] == c[1] == c[2] and c[0] <= 140)):
            continue
        its = []
        ok = True
        for it in d["items"]:
            if it[0] != "l":
                ok = False
                break
            a, b = fr(it[1]), fr(it[2])
            # a wall body has square corners: a panel drawn at an angle (a door leaf's own fill) is not a jamb
            if abs(a[0] - b[0]) > 0.2 and abs(a[1] - b[1]) > 0.2:
                ok = False
                break
            its.append(("l", a, b))
        if not ok:
            continue
        for r in subpath_rects({"items": its}):
            if max(r[2] - r[0], r[3] - r[1]) <= max_pt and min(r[2] - r[0], r[3] - r[1]) > 0.5:
                out.append(tuple(float(z) for z in r))
    if theta == 0.0:
        out += _concrete_bodies(drawings)
    return out


def _concrete_bodies(drawings: Sequence[dict], min_marks: int = 12) -> List[Tuple[float, float, float, float]]:
    """Concrete drawn as a grey filled body with black stipple marks inside it (a pier, a core wall): the same
    reading the wall reader makes (CONCRETE_MARKS). A door may hang on one."""
    marks = np.array([((d["rect"][0] + d["rect"][2]) / 2, (d["rect"][1] + d["rect"][3]) / 2)
                      for d in drawings
                      if d.get("colour") == (0, 0, 0) and not d.get("filled") and len(d["items"]) <= 3
                      and d["rect"][2] - d["rect"][0] < 5 and d["rect"][3] - d["rect"][1] < 5], dtype=float).reshape(-1, 2)
    out = []
    if not len(marks):
        return out
    for d in drawings:
        c = d.get("colour")
        if not (d.get("filled") and c and len(c) == 3 and c[0] == c[1] == c[2] and 150 <= c[0] <= 235):
            continue
        a, b, c2, e = d["rect"]
        if not (c2 - a <= 200 and e - b <= 200 and c2 - a >= 6 and e - b >= 6):
            continue
        n = int(((marks[:, 0] >= a) & (marks[:, 0] <= c2) & (marks[:, 1] >= b) & (marks[:, 1] <= e)).sum())
        if n >= min_marks:
            out.append((float(a), float(b), float(c2), float(e)))
    return out


def _partner(rects: Sequence[Sequence[float]], ax: str, sign: int, h_a: float, h_c: float, ppi: float,
             lo_in: float = DOOR_GAP_IN[0], hi_in: float = DOOR_GAP_IN[1]):
    """The wall piece (or jamb body) a door hinged at (`h_a` along, `h_c` across) closes against going `sign`
    along the axis: its near end lies the door's width away and the hinge sits within its band.
    (distance, rect) of the nearest, or None."""
    best = None
    for r in rects:
        w, h = r[2] - r[0], r[3] - r[1]
        if ax == "h":
            if h > 1.4 * w and h > 2.5 * ppi * 12:     # a long upright piece is not a piece of a horizontal wall
                continue
            t = h
            c0, c1, a_lo, a_hi = r[1], r[3], r[0], r[2]
        else:
            if w > 1.4 * h and w > 2.5 * ppi * 12:
                continue
            t = w
            c0, c1, a_lo, a_hi = r[0], r[2], r[1], r[3]
        if abs(h_c - (c0 + c1) / 2) > t / 2 + 3.0:         # the hinge sits ON this wall's line (its jamb face)
            continue
        near = a_lo if sign > 0 else a_hi
        g = (near - h_a) * sign
        if g < lo_in * ppi or g > hi_in * ppi:
            continue
        if best is None or g < best[0]:
            best = (g, r)
    return best


def skew_frames(quad_rows: Sequence[Sequence[Sequence[float]]], min_walls: int = 3) -> Dict[float, List[Tuple[float, float, float, float]]]:
    """{theta degrees: [rect in that frame]}: the wall quads (four corner points each, page points) grouped by the
    angle their long edge makes with the page's axes (to the nearest degree; the group's mean is the frame). A group of fewer than `min_walls` is
    dropped: one odd wall is not a wing drawn off the axes."""
    groups: Dict[float, List[Sequence[Sequence[float]]]] = {}
    for q in quad_rows:
        pts = [tuple(p) for p in q]
        if len(pts) != 4:
            continue
        e = max(((pts[i], pts[(i + 1) % 4]) for i in range(4)), key=lambda ab: math.dist(*ab))
        ang = math.degrees(math.atan2(e[1][1] - e[0][1], e[1][0] - e[0][0])) % 90.0
        ang = ang - 90.0 if ang > 45.0 else ang
        if abs(ang) < 0.75:
            continue
        groups.setdefault(round(ang), []).append((ang, pts))
    out = {}
    for _k, members in groups.items():
        if len(members) < min_walls:
            continue
        th = round(sum(a for a, _p in members) / len(members) * 4) / 4.0
        qs = [p for _a, p in members]
        fr, _b = _frame_fns(th)
        rects = []
        for pts in qs:
            f = [fr(p) for p in pts]
            rects.append((min(x for x, _ in f), min(y for _, y in f), max(x for x, _ in f), max(y for _, y in f)))
        out[th] = rects
    return out


def find_doors(drawings: Sequence[dict], wall_rects: Sequence[Sequence[float]], ppi: float,
               labels: Sequence[Tuple[float, float, float, float]] = (),
               skewed: Optional[Dict[float, Sequence[Sequence[float]]]] = None) -> Dict[str, Any]:
    """Doors and openings on one page. `wall_rects` are every axis-aligned wall piece read from the page
    (x0, y0, x1, y1, points, any status). `skewed` = {theta: rects in that turned frame} for a wing drawn off the
    axes (skew_frames). `labels` = [(x, y, width_in, height_in)] the size labels printed beside openings.
    Returns {"doors": [...], "openings": [...], "leaves": n_leaf_panels, "leaves_unplaced": [...]};
    a door or opening carries `frame_deg` (0 = the page's own axes) and its numbers are in that frame."""
    lines = _Lines(drawings)
    res = _find_in_frame(drawings, wall_rects, ppi, 0.0, lines)
    for th, rects in sorted((skewed or {}).items()):
        got = _find_in_frame(drawings, rects, ppi, th, None)
        res["doors"] += got["doors"]
        res["leaves"] += got["leaves"]
        res["leaves_unplaced"] += got["leaves_unplaced"]
    # a leaf seen in two frames is one door: keep the frame whose walls it stands in (the first found)
    res["doors"] = _dedupe_frames(res["doors"], ppi)
    _attach_labels(res["doors"], labels, ppi)
    return res


def _centre_page(d: dict) -> Tuple[float, float]:
    _fr, back = _frame_fns(d.get("frame_deg", 0.0))
    mid = (d["a0"] + d["a1"]) / 2
    return back((mid, d["c"]) if d["axis"] == "h" else (d["c"], mid))


def _dedupe_frames(doors: List[dict], ppi: float) -> List[dict]:
    out: List[dict] = []
    for d in doors:
        c = _centre_page(d)
        if any(o is not d and math.dist(_centre_page(o), c) < 6.0 * ppi and abs(o["width_in"] - d["width_in"]) < 6.0 for o in out):
            continue
        out.append(d)
    return out


def _find_in_frame(drawings, wall_rects, ppi, theta, lines) -> Dict[str, Any]:
    fr, back = _frame_fns(theta)
    walls = _Walls(wall_rects)
    leaves = leaf_pairs(drawings, ppi, theta)
    square_leaves = leaf_pairs(drawings, ppi, theta, square=True)
    bodies = [r for r in walls.r] + body_rects(drawings, 90.0 * ppi, theta)
    doors: List[Dict[str, Any]] = []
    unplaced: List[Dict[str, Any]] = []

    def body_hit(p, tol=2.0):
        best, bd = None, 1e9
        for r in bodies:
            if _inside(p, r, tol):
                d = abs((r[0] + r[2]) / 2 - p[0]) + abs((r[1] + r[3]) / 2 - p[1])
                if d < bd:
                    best, bd = r, d
        return best

    for q, sq in [(q, False) for q in leaves] + [(q, True) for q in square_leaves]:
        A, B = q["a"], q["b"]
        mid = ((A[0] + B[0]) / 2, (A[1] + B[1]) / 2)
        ja, jb = body_hit(A, HINGE_TOL_PT), body_hit(B, HINGE_TOL_PT)
        # the leaf stands on a jamb at ONE end; the other end swings free in the room
        if (ja is None) == (jb is None):
            if ja is None:
                unplaced.append({"at": [round(mid[0], 1), round(mid[1], 1)], "why": "the leaf stands on no wall end"})
            continue                      # both ends in walls: a window unit or a frame, not a swung leaf
        if ja is not None:
            jr, hp, free = ja, A, B
        else:
            jr, hp, free = jb, B, A
        if body_hit(free, 0.6) is not None or body_hit(((free[0] + hp[0]) / 2, (free[1] + hp[1]) / 2), 0.0) is not None:
            continue
        L = math.dist(hp, free) or 1.0
        leaf_len = L
        lead = ((free[0] - hp[0]) / L, (free[1] - hp[1]) / L)      # from the hinge toward the free end
        m = mid
        best = None
        for ax in ("h", "v"):
            k = 0 if ax == "h" else 1
            sign = 1 if lead[k] > 0 else -1       # the closed leaf lies this way along the axis
            dev = math.degrees(math.acos(min(1.0, abs(lead[k]))))
            if sq:
                if dev < 87.0 or theta != 0.0:      # a square leaf is square to the wall axis it hangs in
                    continue
                arc = _quarter_arc(drawings, hp, free, leaf_len, ppi)
                if arc is None:
                    continue
                sign = 1 if arc[k] > 0 else -1       # the swing is drawn on the closed side
            elif dev > MAX_OPEN_DEG or dev < MIN_OPEN_DEG:
                continue
            j_lo, j_hi = (jr[0], jr[2]) if ax == "h" else (jr[1], jr[3])
            h_a = j_hi if sign > 0 else j_lo      # the jamb's face toward the opening
            if sq:
                # the door is as wide as its leaf; the wall it closes against ends within a frame's width of there
                got = None
                for r2 in bodies:
                    lo2, hi2, c0, c1 = (r2[0], r2[2], r2[1], r2[3]) if ax == "h" else (r2[1], r2[3], r2[0], r2[2])
                    if not (c0 - 3.0 <= hp[1 - k] <= c1 + 3.0):
                        continue
                    e = lo2 if sign > 0 else hi2
                    if abs(e - (h_a + sign * leaf_len)) <= 0.6 * leaf_len and (e - h_a) * sign > 0.5 * leaf_len:
                        d2 = abs(e - (h_a + sign * leaf_len))
                        if got is None or d2 < got[2]:
                            got = (leaf_len, r2, d2)
                if got is None:
                    continue
                got = got[:2]
            else:
                got = _partner(bodies, ax, sign, h_a, hp[1 - k], ppi)
            if got is None:
                continue
            g, pr = got
            if not (LEAF_TO_GAP[0] <= g / leaf_len <= LEAF_TO_GAP[1]):
                continue
            # the leaf's hinge end sits ON the wall line the door is in (its jamb face), not a wall's width off it:
            # a leaf standing 17 pt from the wall it was matched to belongs to another wall
            tp = min(pr[2] - pr[0], pr[3] - pr[1])
            cp = (pr[1] + pr[3]) / 2 if ax == "h" else (pr[0] + pr[2]) / 2
            if abs(hp[1 - k] - cp) > tp / 2 + 3.0:
                continue
            score = dev + 0.002 * g
            if best is None or score < best[0]:
                best = (score, ax, sign, h_a, g, pr, dev)
        if best is None:
            unplaced.append({"at": [round(m[0], 1), round(m[1], 1)],
                             "why": "no wall piece closes the gap at the leaf's hinge"})
            continue
        _sc, ax, sign, h_a, g, r, dev = best
        k = 0 if ax == "h" else 1
        t = min(r[2] - r[0], r[3] - r[1])
        c = (r[1] + r[3]) / 2 if ax == "h" else (r[0] + r[2]) / 2
        a0, a1 = (h_a, h_a + g) if sign > 0 else (h_a - g, h_a)
        side = 1 if (free[1 - k] - c) > 0 else -1
        hinge_at = "a0" if sign > 0 else "a1"          # the leaf closes toward `sign`: the hinge is the other end
        gap_in = g / ppi
        open_deg = round(math.degrees(math.acos(min(1.0, abs(lead[k])))), 1)
        hx, hy = (h_a, c) if ax == "h" else (c, h_a)
        doors.append({"kind": "door", "axis": ax, "c": c, "t": t, "a0": a0, "a1": a1, "frame_deg": theta,
                      "hinge": hinge_at, "swing_side": side, "open_deg": open_deg,
                      "leaf_free": [round(free[0], 2), round(free[1], 2)],
                      "width_in": round(gap_in, 1), "leaf_in": round(leaf_len / ppi, 1), "leaves": 1, "swing": "drawn",
                      "arc": _arc_seen(drawings, back((hx, hy)), g, ppi)})
    doors = _one_per_gap(doors)
    openings = _openings(walls, ppi, drawings, doors, (), lines) if lines is not None else []
    # a window's jambs are often wall-fill pieces or a concrete pier the wall reader did not keep as a wall
    windows = _windows(_Walls([b for b in bodies if min(b[2] - b[0], b[3] - b[1]) >= 3.0]), ppi, drawings, doors, lines) if lines is not None else []
    return {"doors": doors, "openings": openings, "windows": windows, "leaves": len(leaves), "leaves_unplaced": unplaced}


def _one_per_gap(doors: List[dict]) -> List[dict]:
    """Two leaves on one gap, hinged at its two ends, are one pair of doors; two panels of the same leaf
    (the plan and its overlay) are one. Keeps the first of a duplicate, merges a pair into leaves=2."""
    out: List[dict] = []
    for d in doors:
        same = next((o for o in out if o["axis"] == d["axis"] and abs(o["c"] - d["c"]) < 1.5
                     and abs(o["a0"] - d["a0"]) < 2.0 and abs(o["a1"] - d["a1"]) < 2.0), None)
        if same is None:
            out.append(d)
        elif same["hinge"] != d["hinge"]:
            same["leaves"] = 2
            same["hinge"] = "both"
        # same hinge: the same leaf seen twice - nothing to add
    # a door leaf is as long as the door is wide: one leaf must be about the gap's width, each of a pair about
    # half of it. A leaf that is far off either is not this gap's door (a window sash, a fixture line, the wrong
    # far wall): it is left out, never drawn as a door of the wrong width.
    keep = []
    for d in out:
        r = d["width_in"] / max(d["leaf_in"], 0.1)
        lo, hi = (1.7, 2.4) if d["leaves"] == 2 else (0.9, 1.3)
        widest = 72.0 if d["leaves"] == 2 else 48.0          # wider than that is a window or a storefront, not this
        # a single leaf is the door; the gap between the jambs is the leaf plus the frames (up to 10 in in all)
        single_ok = d["leaves"] == 1 and d["leaf_in"] * 0.9 <= d["width_in"] <= d["leaf_in"] + 10.0
        if (single_ok or lo <= r <= hi and d["leaves"] == 2) and d["width_in"] <= widest:
            keep.append(d)
    return keep


_SEG_CACHE: Dict[str, Any] = {"key": None, "val": None}


def _segments(drawings: Sequence[dict]):
    """Every thin unfilled stroke or curve of the page as arrays (cached for the page last asked about):
    (x0, y0, x1, y1, width, box long side, length). What a swing arc or a stipple is made of."""
    key = (id(drawings), len(drawings))
    if _SEG_CACHE["key"] == key:
        return _SEG_CACHE["val"]
    rows = []
    for d in drawings:
        if d.get("filled"):
            continue
        w = d.get("width") or 0.0
        if w > 0.6:
            continue
        x0, y0, x1, y1 = d["rect"]
        long_side = max(x1 - x0, y1 - y0)
        for it in d["items"]:
            if it[0] in ("l", "c"):
                a, b = it[1], it[-1]
                rows.append((a[0], a[1], b[0], b[1], w, long_side, math.dist(a, b)))
    arr = np.array(rows, dtype=float).reshape(-1, 7)
    _SEG_CACHE["key"], _SEG_CACHE["val"] = key, arr
    return arr


def _on_circle(arr, hinge, radius: float, tol: float):
    """Mask of the segments whose two ends both lie on the circle round `hinge`."""
    hx, hy = hinge
    d0 = np.hypot(arr[:, 0] - hx, arr[:, 1] - hy)
    d1 = np.hypot(arr[:, 2] - hx, arr[:, 3] - hy)
    return (np.abs(d0 - radius) <= tol) & (np.abs(d1 - radius) <= tol)


def _arc_seen(drawings: Sequence[dict], hinge, radius: float, ppi: float) -> bool:
    """Is the leaf's swing arc drawn: at least three pieces of thin line (each short: a dashed arc) whose ends
    both lie on the circle round the hinge (radius = the opening, within a few inches)."""
    arr = _segments(drawings)
    if not len(arr):
        return False
    tol = max(1.6, 2.5 * ppi)
    m = _on_circle(arr, hinge, radius, tol) & (arr[:, 4] <= 0.5) & (arr[:, 5] <= 12.0) & (arr[:, 6] >= 0.5)
    return int(m.sum()) >= 3


def _quarter_arc(drawings: Sequence[dict], hinge, tip, radius: float, ppi: float):
    """Is a quarter-turn swing drawn: pieces of thin line or curve whose ends lie on the circle round the hinge
    (radius = the leaf), starting at the leaf's tip and running about a quarter turn to the closed position?
    Returns the mean direction of the arc from the hinge (which side the door closes to), or None."""
    arr = _segments(drawings)
    if not len(arr) or radius < 30.0 * ppi:
        return None
    tol = max(1.8, 2.8 * ppi)
    hx, hy = hinge
    m = _on_circle(arr, hinge, radius, tol) & (arr[:, 6] >= 2.5)
    if not m.any():
        return None
    a = arr[m]
    phi = math.atan2(tip[1] - hy, tip[0] - hx)
    pts = np.concatenate([a[:, 0:2], a[:, 2:4]]) - np.array([hx, hy])
    ang = np.degrees(np.arctan2(pts[:, 1], pts[:, 0]) - phi)
    ang = np.abs((ang + 180.0) % 360.0 - 180.0)
    keep = ang <= 115.0          # past the closed position: another mark on that circle, not this swing
    ang, pts = ang[keep], pts[keep]
    # a real swing is a long run of pieces over a leaf's length: the burners of a range and the small circles of
    # fixtures are short and draw no run over a quarter turn
    if len({int(round(v / 6.0)) for v in ang}) < 10:
        return None
    if not (ang.min() <= 15.0 and 70.0 <= ang.max() <= 110.0 and int(((ang >= 25.0) & (ang <= 65.0)).sum()) >= 2):
        return None
    return (float(pts[:, 0].mean()), float(pts[:, 1].mean()))


def opening_size_labels(boxes: Sequence[tuple]) -> List[Tuple[float, float, float, float]]:
    """[(x, y, width_in, height_in)]: the size labels printed beside a door or window - 36" x 84" -
    with BOTH figures. `boxes` are (text, x0, y0, x1, y1, direction) words."""
    fig = [(b, float(b[0][:-1])) for b in boxes if re.match(r'^\d{1,3}"$', b[0])]
    out = []
    for b in boxes:
        if b[0].lower() != "x":
            continue
        cx, cy = (b[1] + b[3]) / 2, (b[2] + b[4]) / 2
        first = second = None
        for f, v in fig:
            if f[5] != b[5]:
                continue
            fx, fy = (f[1] + f[3]) / 2, (f[2] + f[4]) / 2
            if b[5] == "ltr":
                d1, d2, off = cx - fx, fx - cx, abs(fy - cy)
            elif b[5] == "btt":
                d1, d2, off = fy - cy, cy - fy, abs(fx - cx)
            else:
                d1, d2, off = cy - fy, fy - cy, abs(fx - cx)
            if off > 4:
                continue
            if 0 < d1 <= 16 and (first is None or d1 < first[0]):
                first = (d1, v)
            if 0 < d2 <= 16 and (second is None or d2 < second[0]):
                second = (d2, v)
        if first and second:
            out.append((cx, cy, first[1], second[1]))
    return out


def _centre(d: dict) -> Tuple[float, float]:
    mid = (d["a0"] + d["a1"]) / 2
    return (mid, d["c"]) if d["axis"] == "h" else (d["c"], mid)


def _attach_labels(doors: List[dict], labels, ppi: float) -> None:
    """A printed size label that names this door's width (within 2 in of the gap) and a door-sized height
    gives its printed height. Each label is spent on the nearest door."""
    if not labels:
        return
    taken: Dict[int, Tuple[float, int]] = {}
    for li, (lx, ly, w, h) in enumerate(labels):
        if not (DOOR_HEIGHT_IN[0] <= h <= DOOR_HEIGHT_IN[1]):
            continue
        best = None
        for di, d in enumerate(doors):
            if abs(d["width_in"] - w) > 3.0:
                continue
            cx, cy = _centre_page(d)
            dist = math.hypot(lx - cx, ly - cy)
            if dist <= (d["a1"] - d["a0"]) / 2 + 30.0 and (best is None or dist < best[0]):
                best = (dist, di)
        if best and (best[1] not in taken or best[0] < taken[best[1]][0]):
            taken[best[1]] = (best[0], li)
    for di, (_dist, li) in taken.items():
        doors[di]["height_in"] = labels[li][3]
        doors[di]["width_label_in"] = labels[li][2]


class _Lines:
    """The dark axis-aligned strokes of a page, as arrays: what a wall's faces and end caps are drawn with."""

    def __init__(self, drawings: Sequence[dict]):
        H, V = [], []
        for d in drawings:
            if d.get("filled"):
                continue
            c = d.get("colour")
            if not c or max(c) > 170:
                continue
            for it in d["items"]:
                if it[0] != "l":
                    continue
                (x0, y0), (x1, y1) = it[1], it[2]
                if abs(y1 - y0) < 0.15 and abs(x1 - x0) >= 0.3:
                    H.append((y0, min(x0, x1), max(x0, x1)))
                elif abs(x1 - x0) < 0.15 and abs(y1 - y0) >= 0.3:
                    V.append((x0, min(y0, y1), max(y0, y1)))
        self.h = np.array(H, dtype=float).reshape(-1, 3)
        self.v = np.array(V, dtype=float).reshape(-1, 3)

    def _of(self, axis: str):
        return self.h if axis == "h" else self.v

    def across(self, axis: str, a: float, c0: float, c1: float, tol: float = 1.3) -> float:
        """Share (0..1) of the cross span [c0, c1] covered by strokes that run ACROSS an `axis` wall at along-coordinate `a`
        (the wall's end cap)."""
        L = self._of("v" if axis == "h" else "h")        # a cap of a horizontal wall is a vertical stroke
        if not len(L):
            return 0.0
        m = np.abs(L[:, 0] - a) <= tol
        if not m.any():
            return 0.0
        segs = sorted((max(lo, c0), min(hi, c1)) for _x, lo, hi in L[m] if min(hi, c1) > max(lo, c0))
        cov, cur = 0.0, c0
        for lo, hi in segs:
            lo = max(lo, cur)
            if hi > lo:
                cov += hi - lo
                cur = hi
        return cov / max(c1 - c0, 1e-6)

    def along(self, axis: str, c0: float, c1: float, a0: float, a1: float) -> float:
        """Share (0..1) of the gap [a0, a1] covered by strokes that run ALONG the wall at cross-coordinate c0..c1
        (a face line drawn through the gap: a wall nobody read)."""
        L = self._of(axis)
        if not len(L):
            return 0.0
        m = (L[:, 0] >= c0) & (L[:, 0] <= c1)
        segs = sorted((max(lo, a0), min(hi, a1)) for _y, lo, hi in L[m] if min(hi, a1) > max(lo, a0))
        cov, cur = 0.0, a0
        for lo, hi in segs:
            lo = max(lo, cur)
            if hi > lo:
                cov += hi - lo
                cur = hi
        return cov / max(a1 - a0, 1e-6)


def _openings(walls: _Walls, ppi: float, drawings: Sequence[dict], doors: Sequence[dict], labels,
              lines: Optional[_Lines] = None) -> List[dict]:
    """Gaps between two facing wall ends in line, doorway sized, with nothing drawn across them and no swing.
    A cased opening is drawn as two wall ends with a finished end each (a stroke across the wall's thickness)
    and NOTHING between them: no face line, no fill. A gap whose ends are not finished, or that has a face line
    or a filled body drawn through it, is a wall or a space nobody read - left alone."""
    lines = lines or _Lines(drawings)
    out, seen = [], set()
    for ji in range(len(walls.r)):
        for sign in (1, -1):
            op = _opening_from_end(walls, ji, sign, ppi)
            if op is None:
                continue
            pj = op["partner"]
            if walls.ax[pj] != op["axis"]:
                continue                      # an opening is between two ends of the same wall line
            tj, tp = op["t"], walls.thickness(pj)
            rp = walls.r[pj]
            cp = (rp[1] + rp[3]) / 2 if op["axis"] == "h" else (rp[0] + rp[2]) / 2
            t = max(tj, tp)
            if abs(cp - op["c"]) > LINE_TOL_T * t:
                continue
            gin = (op["a1"] - op["a0"]) / ppi
            if not (OPENING_GAP_IN[0] <= gin <= OPENING_GAP_IN[1]):
                continue
            key = (op["axis"], round(op["a0"] / 3), round(op["a1"] / 3), round(op["c"] / 3))
            if key in seen:
                continue
            seen.add(key)
            if any(d["axis"] == op["axis"] and abs(d["c"] - op["c"]) < 1.5 * t
                   and abs(d["a0"] - op["a0"]) < 3 and abs(d["a1"] - op["a1"]) < 3 for d in doors):
                continue
            c0, c1 = op["c"] - t / 2, op["c"] + t / 2
            # both ends finished
            if lines.across(op["axis"], op["a0"], c0, c1) < 0.6 or lines.across(op["axis"], op["a1"], c0, c1) < 0.6:
                continue
            # nothing drawn through the gap
            inset = 0.2 * (op["a1"] - op["a0"])
            if lines.along(op["axis"], c0 - 1.0, c1 + 1.0, op["a0"] + 0.5, op["a1"] - 0.5) > 0.25:
                continue
            mid = ((op["a0"] + op["a1"]) / 2, op["c"]) if op["axis"] == "h" else (op["c"], (op["a0"] + op["a1"]) / 2)
            if _wall_fill_at(drawings, mid, ppi):
                continue
            ends = [((op["a0"], op["c"]) if op["axis"] == "h" else (op["c"], op["a0"])),
                    ((op["a1"], op["c"]) if op["axis"] == "h" else (op["c"], op["a1"]))]
            if _swing_near(drawings, ends, op["a1"] - op["a0"], ppi):
                continue          # a swing is drawn here: a door this reader cannot place, never an opening
            out.append({"kind": "opening", "axis": op["axis"], "c": op["c"], "t": t,
                        "a0": op["a0"], "a1": op["a1"], "width_in": round(gin, 1)})
    return out


def _swing_near(drawings: Sequence[dict], ends, gap: float, ppi: float) -> bool:
    """Is anything drawn that looks like a door swing at either end of a gap: a curve (an arc) from the
    gap's width round an end, a run of short strokes on that circle, or a straight leaf stroke leaving an end
    about as long as the gap? A gap with any of these is a door: it is never called an opening."""
    tol = max(2.0, 4.0 * ppi)
    for e in ends:
        if _arc_seen(drawings, e, gap, ppi):
            return True
        for d in drawings:
            x0, y0, x1, y1 = d["rect"]
            if x1 < e[0] - gap * 1.4 or x0 > e[0] + gap * 1.4 or y1 < e[1] - gap * 1.4 or y0 > e[1] + gap * 1.4:
                continue
            for it in d["items"]:
                if it[0] == "c":
                    a, b = it[1], it[-1]
                    if abs(math.dist(a, e) - gap) <= tol * 2 and abs(math.dist(b, e) - gap) <= tol * 2:
                        return True
                elif it[0] == "l":
                    a, b = it[1], it[2]
                    ln = math.dist(a, b)
                    if 0.6 * gap <= ln <= 1.3 * gap and (math.dist(a, e) <= tol or math.dist(b, e) <= tol) \
                            and not _stroke_along(a, b, ends):
                        return True       # a leaf leaves the wall line: a stroke along it is only the wall's face
    return False


def _stroke_along(a, b, ends) -> bool:
    """A stroke that lies along the line through the two gap ends (the wall's own face), not leaving it."""
    ux, uy = ends[1][0] - ends[0][0], ends[1][1] - ends[0][1]
    ln = math.hypot(ux, uy) or 1.0
    ux, uy = ux / ln, uy / ln
    sx, sy = b[0] - a[0], b[1] - a[1]
    sl = math.hypot(sx, sy) or 1.0
    return abs((sx * ux + sy * uy) / sl) > 0.97


WINDOW_GAP_IN = (20.0, 150.0)


def _windows(walls: _Walls, ppi: float, drawings: Sequence[dict], doors: Sequence[dict],
             lines: "_Lines") -> List[dict]:
    """Windows at a gap between two facing wall ends in line: the gap has both ends finished and SASH LINES drawn
    through it - four or more strokes along the wall, each running over nearly the whole gap - and no wall fill, no
    door. A gap with no sash line is a doorway or a space nobody read, never a window."""
    out, seen = [], set()
    for ji in range(len(walls.r)):
        for sign in (1, -1):
            op = _opening_from_end(walls, ji, sign, ppi)
            if op is None:
                continue
            pj = op["partner"]
            t = max(walls.thickness(ji), walls.thickness(pj))
            if t < 11.5:       # a window is in an outside wall (a foot thick), never a thin partition or a chase
                continue
            rp = walls.r[pj]
            if walls.ax[pj] == op["axis"]:
                cp = (rp[1] + rp[3]) / 2 if op["axis"] == "h" else (rp[0] + rp[2]) / 2
                if abs(cp - op["c"]) > LINE_TOL_T * t:
                    continue
            else:
                # the window ends at a cross wall (a corner or a T): the cross wall's face is the gap's far end,
                # and it must cover the whole wall line
                lo, hi = (rp[1], rp[3]) if op["axis"] == "h" else (rp[0], rp[2])
                if not (lo <= op["c"] - t / 2 + 1.0 and hi >= op["c"] + t / 2 - 1.0):
                    continue
            gin = (op["a1"] - op["a0"]) / ppi
            if not (WINDOW_GAP_IN[0] <= gin <= WINDOW_GAP_IN[1]):
                continue
            key = (op["axis"], round(op["a0"] / 3), round(op["a1"] / 3), round(op["c"] / 3))
            if key in seen:
                continue
            seen.add(key)
            if any(d["axis"] == op["axis"] and abs(d["c"] - op["c"]) < 1.5 * t
                   and abs(d["a0"] - op["a0"]) < 3 and abs(d["a1"] - op["a1"]) < 3 for d in doors):
                continue
            c0, c1 = op["c"] - t / 2, op["c"] + t / 2
            if lines.across(op["axis"], op["a0"], c0, c1) < 0.6 or lines.across(op["axis"], op["a1"], c0, c1) < 0.6:
                continue
            mid = ((op["a0"] + op["a1"]) / 2, op["c"]) if op["axis"] == "h" else (op["c"], (op["a0"] + op["a1"]) / 2)
            pts = [(op["a0"] + f * (op["a1"] - op["a0"]), op["c"]) for f in (0.2, 0.35, 0.5, 0.65, 0.8)]
            pts = pts if op["axis"] == "h" else [(y, x) for x, y in pts]
            if sum(1 for q in pts if _wall_fill_at(drawings, q, ppi, tan_only=True)) >= 1:
                continue
            # the sash lines: distinct strokes along the wall, each over more than half of the gap (the frame is narrower than the gap between the wall ends)
            L = lines._of(op["axis"])
            tb = min(t, 14.5)          # the frame lies in the wall's own thickness, not in a thick block beside it
            m = (L[:, 0] >= op["c"] - tb / 2 - 0.8) & (L[:, 0] <= op["c"] + tb / 2 + 0.8)
            span = op["a1"] - op["a0"]
            offs = sorted({round(float(y), 1) for y, lo, hi in L[m]
                           if min(hi, op["a1"]) - max(lo, op["a0"]) >= 0.55 * span})
            n_lines = 0
            last = None
            for y in offs:
                if last is None or y - last >= 0.6:
                    n_lines += 1
                    last = y
            if n_lines < 4:         # a window draws its frame, sash and sill: four lines or more
                continue
            out.append({"kind": "window", "axis": op["axis"], "c": op["c"], "t": t, "a0": op["a0"], "a1": op["a1"],
                        "width_in": round(gin, 1), "sash_lines": n_lines})
    return out


COLUMN_MAX_IN = 60.0


def apartment_boxes(boxes: Sequence[tuple]) -> List[Dict[str, Any]]:
    """The apartment names a plan prints in boxes, "APT # 2M": from the page's own text layer, an "APT" word with
    a "#" word beside it and a name word (digits and letters, "2M", or "5M,6M,7M" on a typical plan) beside or just
    under. [{"name", "x0", "y0", "x1", "y1"}] in page points (the box round those words). A page that prints
    none gives none: no name is ever guessed."""
    words = [b for b in boxes if len(b) >= 6 and b[5] == "ltr"]
    out, seen = [], set()
    for a in words:
        if str(a[0]).upper() != "APT":
            continue
        hs = [b for b in words if b[0] == "#" and abs(b[2] - a[2]) < 4 and 0 < b[1] - a[1] < 40]
        if not hs:
            continue
        h = min(hs, key=lambda b: b[1])
        names = [b for b in words if re.fullmatch(r"[0-9]{1,2}[A-Z](,[0-9]{1,2}[A-Z])*", str(b[0]))
                 and -4 < b[2] - a[2] < 18 and a[1] - 15 < b[1] < h[3] + 60]
        if not names:
            continue
        n = min(names, key=lambda b: (b[2] - a[2]) + abs(b[1] - h[3]) * 0.1)
        key = (n[0], round(a[1]), round(a[2]))
        if key in seen:
            continue
        seen.add(key)
        out.append({"name": str(n[0]), "x0": min(a[1], n[1]), "y0": min(a[2], n[2]),
                    "x1": max(h[3], n[3]), "y1": max(a[4], n[4])})
    return out


def free_columns(wall_pieces: Sequence[Tuple[Any, Sequence[Tuple[float, float, float, float]]]],
                 drawings: Sequence[dict], ppi: float) -> List[Any]:
    """The ids of wall rows that are free-standing concrete columns: a row of ONE small rectangle (no side over
    5 ft) that lies inside a closed concrete body drawn with its stipple (CONCRETE hatch), with no other wall piece
    touching it. A piece that does not meet all of that stays a wall. [(row id, [rect, ...])] -> [row id, ...]"""
    bodies = [b for b in _concrete_bodies(drawings) if max(b[2] - b[0], b[3] - b[1]) <= COLUMN_MAX_IN * ppi]
    if not bodies:
        return []
    out = []
    pieces = [(i, r) for i, rs in wall_pieces for r in rs]
    for rid, rs in wall_pieces:
        if len(rs) != 1:
            continue
        r = rs[0]
        if max(r[2] - r[0], r[3] - r[1]) > COLUMN_MAX_IN * ppi:
            continue
        cx, cy = (r[0] + r[2]) / 2, (r[1] + r[3]) / 2
        body = next((b for b in bodies if b[0] - 1.0 <= cx <= b[2] + 1.0 and b[1] - 1.0 <= cy <= b[3] + 1.0
                     and (min(r[2], b[2]) - max(r[0], b[0])) * (min(r[3], b[3]) - max(r[1], b[1]))
                     >= 0.6 * (r[2] - r[0]) * (r[3] - r[1])), None)
        if body is None:
            continue
        # free of other walls: nothing else touches the body's outline
        grown = (body[0] - 1.5, body[1] - 1.5, body[2] + 1.5, body[3] + 1.5)
        if any(i != rid and q[0] < grown[2] and q[2] > grown[0] and q[1] < grown[3] and q[3] > grown[1]
               for i, q in pieces):
            continue
        # nor a wall's tan fill the wall reader did not keep: a concrete pier standing out of a wall is not a column
        if any(d.get("filled") and d.get("colour") and d["colour"][0] - d["colour"][2] > 20
               and d["rect"][0] < grown[2] and d["rect"][2] > grown[0] and d["rect"][1] < grown[3]
               and d["rect"][3] > grown[1] for d in drawings):
            continue
        out.append(rid)
    return out


def _wall_fill_at(drawings: Sequence[dict], p, ppi: float, tan_only: bool = False) -> bool:
    """Is a filled body (a wall's fill, a column) drawn over this point? A gap with a drawn body across
    it is a wall nobody read, not an opening."""
    for d in drawings:
        if not d.get("filled"):
            continue
        x0, y0, x1, y1 = d["rect"]
        if not (x0 <= p[0] <= x1 and y0 <= p[1] <= y1):
            continue
        if (x1 - x0) * (y1 - y0) > 4000 * ppi * ppi:
            continue
        c = d.get("colour")
        if not c or len(c) != 3:
            continue
        # a pale fill: wall fill (tan), concrete grey, white would be the paper itself
        if min(c) >= 250:
            continue
        if tan_only and c[0] - c[2] <= 20:       # a window's own frame and sill are grey: only a wall's tan counts
            continue
        if _point_in_items(p, d["items"]):
            return True
    return False


def _point_in_items(p, items) -> bool:
    pts = [tuple(it[1]) for it in items if it[0] == "l"]
    if len(pts) < 3:
        return False
    x, y, inside = p[0], p[1], False
    n = len(pts)
    for i in range(n):
        (x1, y1), (x2, y2) = pts[i], pts[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / ((y2 - y1) or 1e-12) + x1:
            inside = not inside
    return inside
