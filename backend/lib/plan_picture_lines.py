"""THE LINES OF A PLAN THAT IS A PICTURE: an architect's sheet can be put out as pictures with only its notes drawn over them, or be a scan. Its walls are then no
lines that can be read from the file, and nothing can be laid on it. Here the straight dark strokes of the picture are traced, across and up the sheet, and the
corners where two of them meet: the same linework and corners lib.plan_sheet.load_sheet gives of a drawn plan, for the same line-up and the same floors of proof.

Only WHERE the plan stands is asked of these lines; no wall, room or size is read from them."""
from __future__ import annotations

from typing import Any, Dict

import numpy as np

from lib.plan_run_clock import tick

PX = 3.0                # picture elements to a point
MOST_PX = 90_000_000    # and of a whole sheet (36 x 48 in at PX): a larger one is traced at fewer to a point
LEAST_PX = 1.5          # with fewer than this to a point a wall's two lines are one
MOST_STROKES = 200_000  # more than this is a hatch or a photograph, no plan
BAND_PT = 288.0         # the sheet is rendered in bands of this height, so that a large one is never held whole in colour
DARK = 110              # a wall's outline, not its fill
LONG_PT = 7.0           # shorter than this is lettering
THICK_PT = 2.0          # thicker than this is a filled bar: its two sides are lines
MEET_PT = 1.2


class TooMuch(ValueError):
    """A picture that is not traced; it says why."""


def _dark(page: Any, px: float) -> np.ndarray:
    w, h = int(round(page.width * px)), int(round(page.height * px))
    out = np.zeros((h, w), bool)
    y = 0.0
    while y < page.height:
        im = np.asarray(page.render((0.0, y, float(page.width), min(y + BAND_PT, float(page.height))), int(round(72 * px))).convert("L"))
        tick()
        at = int(round(y * px))
        part = im[:h - at, :w]
        out[at:at + part.shape[0], :part.shape[1]] = part < DARK
        y += BAND_PT
    return out


def _strokes(m: np.ndarray, px: float) -> np.ndarray:
    """[[across, from, to]] in picture elements: the long runs of the rows of `m`, those of neighbouring rows that touch taken as one stroke."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    runs, one, two = [], [], []
    n, above = 0, None                                     # how many runs so far; (their first number, from, to) of the row above
    for r in range(m.shape[0]):
        tick()
        d = np.diff(m[r].astype(np.int8), prepend=0, append=0)
        a, b = np.flatnonzero(d == 1), np.flatnonzero(d == -1)
        keep = b - a >= int(LONG_PT * px)
        a, b = a[keep], b[keep]
        if len(a) and above:
            i, j = np.nonzero((above[1][:, None] <= b[None]) & (a[None] <= above[2][:, None]))
            one.append(i + above[0])
            two.append(j + n)
        above = (n, a, b) if len(a) else None
        runs.append(np.column_stack([np.full(len(a), r), a, b]))
        n += len(a)
        if n > 20 * MOST_STROKES:
            raise TooMuch("it is a picture with too many lines on it to tell its walls")
    if not n:
        return np.zeros((0, 3))
    R = np.concatenate(runs)
    i, j = (np.concatenate(v) if v else np.zeros(0, int) for v in (one, two))
    k, of = connected_components(coo_matrix((np.ones(len(i), bool), (i, j)), (n, n)), directed=False)
    lo, hi = np.full((k, 3), np.inf), np.full((k, 3), -np.inf)
    np.minimum.at(lo, of, R)
    np.maximum.at(hi, of, R)
    top, end, x0, x1 = lo[:, 0], hi[:, 0] + 1, lo[:, 1], hi[:, 2]
    thick = end - top > THICK_PT * px
    out = [np.column_stack([(top + end)[~thick] / 2.0, x0[~thick], x1[~thick]])]
    out += [np.column_stack([v[thick], x0[thick], x1[thick]]) for v in (top + 0.5, end - 0.5)]
    return np.concatenate(out)


def _corners(H: np.ndarray, V: np.ndarray) -> np.ndarray:
    """Where the end of a stroke across the sheet meets the end of one up the sheet."""
    from scipy.spatial import cKDTree
    if not len(H) or not len(V):
        return np.zeros((0, 2))
    h = np.concatenate([H[:, [1, 0]], H[:, [2, 0]]])
    v = np.concatenate([V[:, [0, 1]], V[:, [0, 2]]])
    near = cKDTree(h).query_ball_point(v, MEET_PT, p=np.inf)
    got = {(round(x * 4) / 4, round(h[i][1] * 4) / 4) for (x, _y), hits in zip(v.tolist(), near) for i in hits}
    return np.array(sorted(got), float).reshape(-1, 2)


def with_lines(sheet: Dict[str, Any], page: Any) -> Dict[str, Any]:
    """`sheet` (load_sheet's of this `page`) with the lines and corners of its picture in place of the few that are drawn over it."""
    px = min(PX, (MOST_PX / max(page.width * page.height, 1.0)) ** 0.5)
    if px < LEAST_PX:
        raise TooMuch("it is a picture on too large a sheet to trace its walls")
    m = _dark(page, px)
    H, V = _strokes(m, px) / px, _strokes(m.T, px) / px
    if len(H) + len(V) > MOST_STROKES:
        raise TooMuch("it is a picture with too many lines on it to tell its walls")
    segs = [(a, y, b, y) for y, a, b in H.tolist()] + [(x, a, x, b) for x, a, b in V.tolist()]
    return dict(sheet, segs=segs, corners=_corners(H, V))


__all__ = ["TooMuch", "with_lines"]
