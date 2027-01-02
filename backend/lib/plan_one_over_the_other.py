"""Do two drawings on a sheet show the same part of a floor?

Two titles can be understood to the last word and still be of two halves: the finish plan of the east half beside the construction plan of the west
half. So a drawing is taken for the same floor again only when it lies on the floor's plan: moved there, and brought to its scale, it has the same outer
walls on every side, the same walls inside, and no other number or letter where the plan prints one. Where both have the building's grid lines
(lib.plan_grid_lines), the grid says it: every line of the drawing is a line of the plan, by its name and its place on both axes, every outer wall of it
is on the plan, and the rooms inside may have changed (the floor before an alteration); any other grid is another place. Whatever cannot be shown is not assumed: a drawing without walls that are
read here (a scan, walls drawn as one line), or with other rooms inside and no grid, is not proven."""
from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from scipy.spatial import cKDTree

#: a wall is two lines this far apart, and this long or longer (feet)
THICK_FT, LONG_FT = (0.2, 1.6), 1.5
#: points along a wall's lines, how near one is to the other drawing's, and the strips in which the outermost one is taken (feet)
STEP_FT, NEAR_FT, STRIP_FT, INSIDE_FT = 1 / 3, 5 / 12, 2.0, 1.5
#: how much of the outer walls and of the walls inside is found again, in each of the two drawings
OUTER, INNER = 0.85, 0.6
#: fewer points than these prove nothing (the outer walls, the walls inside)
LEAST_OUTER, LEAST_INNER = 40, 30
_LABEL = re.compile(r"[A-Z]{0,2}-?\d{1,4}[A-Z]?|[A-Z]")


def _inside(box, x: float, y: float) -> bool:
    return box[0] - 1 <= x <= box[2] + 1 and box[1] - 1 <= y <= box[3] + 1


def _wall_lines(page, box, ppf: float) -> np.ndarray:
    """The lines of `box` where they have another beside them as a wall's two faces have, (n, 4) in feet on paper's own axes. Only the length that the two
    run together: a grid line or a dimension line along a wall goes on past the building."""
    segs = [(*it[1], *it[2]) for d in page.drawings for it in d["items"] if it[0] == "l" and _inside(box, *it[1]) and _inside(box, *it[2])]
    s = np.asarray(segs, float).reshape(-1, 4) / ppf
    d = s[:, 2:] - s[:, :2]
    long = np.hypot(d[:, 0], d[:, 1]) >= LONG_FT
    s, d = s[long], d[long]
    if not len(s):
        return s
    way = np.rint(np.degrees(np.arctan2(d[:, 1], d[:, 0])) % 180.0).astype(int) % 180
    out: Dict[tuple, List[float]] = {}
    for w in np.unique(way):
        at = np.flatnonzero(way == w)
        u = np.array([math.cos(math.radians(w)), math.sin(math.radians(w))])
        n = np.array([-u[1], u[0]])
        off = s[at][:, :2] @ n
        ends = np.sort(np.stack([s[at][:, :2] @ u, s[at][:, 2:] @ u], 1), 1)
        order = np.argsort(off)
        at, off, ends = at[order], off[order], ends[order]
        for i in range(len(at)):
            j = slice(*np.searchsorted(off, (off[i] + THICK_FT[0], off[i] + THICK_FT[1])))
            lo, hi = np.maximum(ends[j, 0], ends[i, 0]), np.minimum(ends[j, 1], ends[i, 1])
            for k in np.flatnonzero((hi - lo >= 0.5 * np.minimum(ends[j, 1] - ends[j, 0], ends[i, 1] - ends[i, 0])) & (hi - lo >= 0.5 * LONG_FT)):
                for v in (off[i], off[j][k]):
                    a, b = u * lo[k] + n * v, u * hi[k] + n * v
                    out[(int(w), *np.round((*a, *b), 2))] = [*a, *b]
    return np.asarray(list(out.values()), float).reshape(-1, 4)


def _points(s: np.ndarray) -> np.ndarray:
    out = [a + (b - a) * np.linspace(0, 1, max(int(math.dist(a, b) / STEP_FT) + 1, 2))[:, None] for a, b in ((r[:2], r[2:]) for r in s)]
    return np.concatenate(out) if out else np.zeros((0, 2))


def _outermost(p: np.ndarray) -> np.ndarray:
    """which points are the first met from the left, the right, above and below"""
    out = np.zeros(len(p), bool)
    for i in (0, 1):
        strip = np.floor(p[:, 1 - i] / STRIP_FT)
        for v in np.unique(strip):
            at = np.flatnonzero(strip == v)
            out[at[[int(p[at, i].argmin()), int(p[at, i].argmax())]]] = True
    return out


def _labels(page, box, ppf: float) -> Tuple[List[str], np.ndarray]:
    got = [(str(t).strip().upper(), ((x0 + x1) / 2, (y0 + y1) / 2)) for t, x0, y0, x1, y1, *_ in getattr(page, "directed_word_boxes", None) or ()]
    got = [(t, c) for t, c in got if _LABEL.fullmatch(t) and _inside(box, *c)]
    return [t for t, _c in got], np.asarray([c for _t, c in got], float).reshape(-1, 2) / ppf


class _Alone:
    """The ink and the words of one drawing of a sheet."""

    def __init__(self, page, box):
        mid = lambda r: ((r[0] + r[2]) / 2, (r[1] + r[3]) / 2)      # noqa: E731
        self.drawings = [d for d in page.drawings if d.get("rect") and _inside(box, *mid(d["rect"]))]
        self.directed_word_boxes = [w for w in getattr(page, "directed_word_boxes", None) or () if _inside(box, *mid(w[1:5]))]


def _by_grid(page, plan: Any, other: Any, ppf: float, ppf_o: float) -> Tuple[Optional[bool], Optional[np.ndarray]]:
    """(whether the grid lines say that `other` is where the plan is, its move in feet), or (None, None) when one of the two has no proven grid"""
    from lib.plan_grid_lines import read_grids
    a, b = (read_grids(_Alone(page, v.drawing_bbox), f / 12.0) for v, f in ((plan, ppf), (other, ppf_o)))
    if a["status"] != "proven" or b["status"] != "proven":
        return None, None
    of = [{}, {}]
    for g, f, names in ((a, ppf, of[0]), (b, ppf_o, of[1])):
        for ln in g["lines"]:
            names.setdefault(ln["name"], []).append((np.asarray(ln["p1_pt"], float) / f, math.radians(ln["angle_deg"])))
    said = {ln["name"] for ln in (*a["lines"], *a["left_out"])}
    both = [n for n in of[1] if n in of[0]]
    if any(len(v) > 1 for n in both for v in (of[0][n], of[1][n])) or {ln["name"] for ln in (*b["lines"], *b["left_out"])} - said:
        return False, None
    rows, far, ways = [], [], []
    for n in both:
        (pa, wa), (pb, wb) = of[0][n][0], of[1][n][0]
        if abs(math.sin(wa - wb)) > 0.01:
            return False, None                                # (one of the two is turned)
        u = (-math.sin(wa), math.cos(wa))
        rows.append(u)
        far.append(float(np.dot(u, pa - pb)))
        ways.append(wa)
    across = [sum(abs(math.sin(w - ways[0])) <= 0.01 for w in ways), sum(abs(math.sin(w - ways[0])) > 0.01 for w in ways)] if ways else [0, 0]
    if min(across) < 2:                                       # (one line on an axis is where two halves meet)
        return False, None
    move = np.linalg.lstsq(np.asarray(rows), np.asarray(far), rcond=None)[0]
    return bool(np.abs(np.asarray(rows) @ move - far).max() <= NEAR_FT), move


def _points_per_foot(v: Any) -> Optional[float]:
    per = getattr(getattr(v, "note", None), "pt_per_in", None)
    return float(per) * 12.0 if per else None


def lies_on(page, plan: Any, other: Any) -> bool:
    """Whether `other` shows the part of the floor that `plan` shows (two of the sheet's viewports, lib.plan_scale)."""
    from lib.plan_lineup import places
    ppf, ppf_o = _points_per_foot(plan), _points_per_foot(other)
    if not ppf or not ppf_o:
        return False
    a, b = _wall_lines(page, plan.drawing_bbox, ppf), _wall_lines(page, other.drawing_bbox, ppf_o)
    if not len(a) or not len(b):
        return False
    by_grid, move = _by_grid(page, plan, other, ppf, ppf_o)
    if by_grid is False:
        return False
    if not by_grid:
        # (the search counts in points of the plan's own scale)
        got = places(b.reshape(-1, 2) * ppf, a.reshape(-1, 2) * ppf, r=max(NEAR_FT * ppf / 2, 1.0), n=1)
        if not got:
            return False
        move = np.asarray(got[0][1]) / ppf
    pa, pb = _points(a), _points(b) + move
    near = (cKDTree(pb).query(pa)[0] <= NEAR_FT, cKDTree(pa).query(pb)[0] <= NEAR_FT)
    # (what the drawing shows and the plan does not would be lost, so that way round is always asked; what only the plan has is read there)
    for p, found in list(zip((pa, pb), near))[1 if by_grid else 0:]:
        outer = _outermost(p)
        inner = cKDTree(p[outer]).query(p)[0] > INSIDE_FT
        if outer.sum() < LEAST_OUTER or found[outer].mean() < OUTER:
            return False
        if not by_grid and (inner.sum() < LEAST_INNER or found[inner].mean() < INNER):
            return False
    if by_grid:
        return True
    ta, ca = _labels(page, plan.drawing_bbox, ppf)
    tb, cb = _labels(page, other.drawing_bbox, ppf_o)
    if ta and tb:
        d, i = cKDTree(ca).query(cb + move)
        pairs = [(ta[k], t) for t, k, far in zip(tb, i, d) if far <= NEAR_FT]
        if sum(x != y for x, y in pairs) > sum(x == y for x, y in pairs) // 4:
            return False                                      # (the same walls with other numbers in them: the next apartment, the other wing)
    return True


__all__ = ["lies_on"]
