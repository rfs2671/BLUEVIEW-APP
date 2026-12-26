"""WOULD A SHIFT SHOW. A part of a sheet may be said to agree with the plan within N in only where the same ink, moved by more than N or
mirrored in its own place, would not agree as well: two faces of a corridor hold a bath to nothing along it, and three walls that run through
hold it nowhere. So everything both sheets draw there - walls, fixtures, doors, stairs, straight or slanting - is laid on each other as it is
and moved by every step up to REACH_IN each way, and what stands on the plan ONLY AS IT IS LAID is weighed against what stands there ONLY SO MOVED.
What stands on it both ways (a hatch, a long wall slid along itself) speaks for neither. A bath may stand farther off than that: whether its ink is
heard at a place up to FAR_IN away is asked as well, and where it is, nothing there is said to agree.

One measure for a part of a plumbing plan and for a wall of the structure (lib.plan_parts, lib.plan_structural). Lengths are real inches."""
from __future__ import annotations

from typing import Any, Dict, Optional, Sequence, Tuple

import numpy as np

#: the moves that are tried, and how near a line of the plan must run to carry the sheet's: PIXEL_IN to twice that
REACH_IN, PIXEL_IN = 24, 0.5
#: how far off ink is still listened for: a bath drawn in the next room
FAR_IN = 60
#: a move would show where this much ink stands on the plan only as laid, and SHOWS_TIMES what stands on it only so moved
SHOWS_IN, SHOWS_TIMES = 60.0, 2.0
#: a move fits clearly better where this much stands on the plan only so moved, and BETTER_TIMES what stands on it only as laid
BETTER_IN, BETTER_TIMES = 120.0, 1.25
#: nothing shorter is ink: letters
STROKE_IN = 1.5


def moves(reach: int = REACH_IN) -> np.ndarray:
    """Every inch to 8, every other from there."""
    a = np.unique(np.r_[np.arange(0, min(reach, 8) + 1), np.arange(8, reach + 1, 2)])
    a = np.unique(np.r_[-a, a])
    return np.stack(np.meshgrid(a, a, indexing="ij"), -1).reshape(-1, 2)


def _points(segs: np.ndarray, step: float) -> Tuple[np.ndarray, np.ndarray]:
    """Points along the lines, and which of four directions each line runs in."""
    d = segs[:, 2:] - segs[:, :2]
    size = np.hypot(*d.T)
    k = size >= STROKE_IN
    segs, d, size = segs[k], d[k], size[k]
    n = np.maximum((size / step).astype(int), 1)
    line = np.repeat(np.arange(len(size)), n)
    t = (np.arange(len(line)) - np.repeat(np.cumsum(n) - n, n) + 0.5) / n[line]
    way = np.round(np.degrees(np.arctan2(d[:, 1], d[:, 0])) / 45).astype(int) % 4
    return segs[line, :2] + d[line] * t[:, None], way[line]


#: a direction seen in a mirror: level and upright stay, the two slants change places
_SEEN = np.array([0, 3, 2, 1])


class Laid:
    """The ink of a sheet laid over the ink of the plan, both in the plan's frame: `cells` (x, y) of `cell` in from `lo`."""

    def __init__(self, plan: np.ndarray, sheet: np.ndarray, lo: Sequence[float], cells: Tuple[int, int], cell: float):
        self.lo, self.cells, self.cell = np.asarray(lo, dtype=float), tuple(cells), cell
        self.pad = 3 * REACH_IN + 4
        self.size = tuple(int((n * cell + 2 * self.pad) / PIXEL_IN) for n in cells)
        ink = np.zeros((4, *self.size), dtype=bool)
        at, way = self._pixels(np.asarray(plan, dtype=float), 0.9 * PIXEL_IN)
        ink[way, at[:, 0], at[:, 1]] = True
        for k in range(4):
            for ax in (0, 1):
                a, b = ([slice(None)] * 2 for _ in range(2))
                a[ax], b[ax] = slice(1, None), slice(None, -1)
                was = ink[k].copy()
                ink[k][tuple(a)] |= was[tuple(b)]
                ink[k][tuple(b)] |= was[tuple(a)]
        self.ink = ink.ravel()
        at, way = self._pixels(np.asarray(sheet, dtype=float), PIXEL_IN)
        inside = ((at >= self.pad / PIXEL_IN) & (at < np.array(self.size) - self.pad / PIXEL_IN)).all(1)
        key = np.unique(self._key(way[inside], at[inside, 0], at[inside, 1]))
        way, at = key // (self.size[0] * self.size[1]), np.stack([key // self.size[1] % self.size[0], key % self.size[1]], 1)
        along = np.where(way == 0, at[:, 0], np.where(way == 2, at[:, 1], at.sum(1)))
        keep = along % int(2 / PIXEL_IN) == 0                           # every second inch of a line
        self.way, self.at = way[keep], at[keep]
        self.key = self._key(self.way, self.at[:, 0], self.at[:, 1])
        self.of = (((self.at * PIXEL_IN - self.pad) // cell).astype(int) * [cells[1], 1]).sum(1)
        self.here = self.ink[self.key]
        self.moves, self._sums = moves(), {}

    def _pixels(self, segs, step):
        P, way = _points(segs.reshape(-1, 4), step)
        at = np.floor((P - self.lo + self.pad) / PIXEL_IN).astype(int)
        ok = ((at >= 0) & (at < self.size)).all(1)
        return at[ok], way[ok]

    def _key(self, way, i, j):
        return (way * self.size[0] + i) * self.size[1] + j

    def _count(self, mask, of) -> np.ndarray:
        return np.bincount(of[mask], minlength=self.cells[0] * self.cells[1]).astype(np.float32) * 2

    def weigh(self) -> Tuple[np.ndarray, np.ndarray]:
        """(inches that stand on the plan only as laid, only so moved), for every move and cell."""
        if "moved" not in self._sums:
            out = np.zeros((2, len(self.moves), self.cells[0] * self.cells[1]), dtype=np.float32)
            for n, (x, y) in enumerate(self.moves):
                so = self.ink[self.key + int(x / PIXEL_IN) * self.size[1] + int(y / PIXEL_IN)]
                out[0, n], out[1, n] = self._count(self.here & ~so, self.of), self._count(so & ~self.here, self.of)
            self._sums["moved"] = out.reshape(2, -1, *self.cells)
        return self._sums["moved"]

    def heard_far(self) -> np.ndarray:
        """The cells round which so much ink stands on the plan only as moved by one step of REACH_IN to FAR_IN that it has a voice (HEARD_IN, HEARD)."""
        v = np.arange(-FAR_IN, FAR_IN + 1, 2)
        far = np.stack(np.meshgrid(v, v, indexing="ij"), -1).reshape(-1, 2)
        far = far[np.abs(far).max(1) > REACH_IN]
        n, out = self.cells[0] * self.cells[1], np.zeros(self.cells, dtype=bool)
        steps = ((far / PIXEL_IN).astype(int) * [self.size[1], 1]).sum(1)
        for k in range(0, len(steps), 64):
            so = self.ink[self.key[None] + steps[k:k + 64, None]]
            at = self.of[None] + np.arange(len(so))[:, None] * n
            S, W = (window((np.bincount(at[m], minlength=len(so) * n) * 2.0).reshape(-1, *self.cells), WIDES[0]) for m in (so & ~self.here, self.here & ~so))
            out |= ((S >= HEARD_IN) & (S >= HEARD * W)).any(0)
        return out

    def _in(self, box) -> np.ndarray:
        P = self.at * PIXEL_IN - self.pad + self.lo
        return ((P >= box[:2]) & (P <= box[2:])).all(1)

    def farther(self, box: Sequence[float], reach: int) -> Tuple[np.ndarray, float]:
        """(the move of up to `reach` in that lays the ink in the box best, inches of it then on the plan)."""
        key, best = self.key[self._in(box)], (np.zeros(2, dtype=int), -1.0)
        for step, tries in ((2, np.arange(-reach, reach + 1, 2)), (1, np.arange(-1, 2))):
            c = best[0] if step == 1 else np.zeros(2, dtype=int)
            for x in tries:
                for y in tries:
                    n = 2.0 * int(np.count_nonzero(self.ink[key + int((c[0] + x) / PIXEL_IN) * self.size[1] + int((c[1] + y) / PIXEL_IN)]))
                    if n > best[1]:
                        best = (np.array([c[0] + x, c[1] + y]), n)
        return best

    def stands(self, way: str, at: Optional[Sequence[float]], box: Sequence[float], tries: Optional[Sequence] = None) -> float:
        """Inches of the ink in `box` (the plan's frame) that stand on the plan moved by the best of all moves (`way` ""; of `tries`), or seen in the mirror `way` that
        lays a point p at way * p - at."""
        k = self._in(box)
        P = self.at * PIXEL_IN - self.pad + self.lo
        if not way:
            return 2.0 * max((int(self.ink[self.key[k] + int(x / PIXEL_IN) * self.size[1] + int(y / PIXEL_IN)].sum()) for x, y in (self.moves if tries is None else tries)), default=0)
        s = np.array([-1 if "left" in way or "turned" in way else 1, -1 if "top" in way or "turned" in way else 1])
        best = 0
        for d in np.stack(np.meshgrid((-1, 0, 1), (-1, 0, 1)), -1).reshape(-1, 2):
            to = np.floor((s * P[k] - np.asarray(at) + d - self.lo + self.pad) / PIXEL_IN).astype(int)
            ok = ((to >= 0) & (to < self.size)).all(1)
            best = max(best, int(self.ink[self._key((_SEEN if s.prod() < 0 else np.arange(4))[self.way[k][ok]], to[ok, 0], to[ok, 1])].sum()))
        return 2.0 * best

    def mirrored(self, wides: Sequence[int] = (3,)) -> Dict[str, np.ndarray]:
        """The same for the ink round each cell seen in a mirror that stands within a cell of the middle of it, of the mirror that fits best: {"mirrored
        left to right": [[inches as laid, only so mirrored, where the mirror stands] per window of `wides` cells], ...}."""
        out, most = {}, max(wides) // 2 + 1
        for ax, name in ((0, "mirrored left to right"), (1, "mirrored top to bottom")):
            n, m = self.cells[ax], self.cells[1 - ax]
            got = np.zeros((len(wides), 3, n, m), dtype=np.float32)
            best = np.full((len(wides), n, m), -np.inf)
            order = np.argsort(self.at[:, ax], kind="stable")
            pos, other = self.at[order], self.at[order, 1 - ax]
            across = (other * PIXEL_IN - self.pad) // self.cell
            mine, here, seen = (pos[:, ax] * PIXEL_IN - self.pad) // self.cell, self.here[order], _SEEN[self.way[order]]
            first = np.searchsorted(mine, np.arange(n + 1))
            for half in range(2 * n):                            # the mirrors that stand in one half of a cell, at every half inch: the two cells next to it
                C = half * self.cell / 2 + np.arange(0, self.cell / 2, PIXEL_IN)
                k0, k1 = max((half - 1) // 2, 0), min((half - 1) // 2 + 2, n)
                g0, g1 = max(k0 - most, 0), min(k1 + most, n)
                k = slice(first[g0], first[g1])
                if k.start == k.stop:
                    continue
                to = np.round(2 * (C + self.pad) / PIXEL_IN).astype(int)[:, None] - 1 - pos[k, ax][None]
                ok = (to >= 0) & (to < self.size[ax])
                to = np.where(ok, to, 0)
                on = ok & self.ink[self._key(seen[k][None], *((to, other[k][None]) if ax == 0 else (other[k][None], to)))]
                size = (g1 - g0) * m
                cell = ((mine[k] - g0) * m + across[k]).astype(int)[None] + np.arange(len(C))[:, None] * size
                sums = [np.pad(np.bincount(cell[q], minlength=len(C) * size).reshape(len(C), g1 - g0, m) * 2.0,
                               ((0, 0), (g0 - k0 + most, k1 + most - g1), (most, most))) for q in (here[k][None] & ~on, on & ~here[k][None])]
                for w, wide in enumerate(wides):
                    a, b = (window(Z, wide)[:, most:-most, most:-most] for Z in sums)
                    pick = (b - a).argmax(0)
                    a, b = (np.take_along_axis(v, pick[None], 0)[0] for v in (a, b))
                    more = b - a > best[w, k0:k1]
                    best[w, k0:k1] = np.where(more, b - a, best[w, k0:k1])
                    for q, v in enumerate((a, b, C[pick] + self.lo[ax])):
                        got[w, q, k0:k1] = np.where(more, v, got[w, q, k0:k1])
            out[name] = got if ax == 0 else got.transpose(0, 1, 3, 2)
        return out


def window(M: np.ndarray, wide: int) -> np.ndarray:
    """What lies in the `wide` cells round each, for every layer of M."""
    a, b = wide // 2 + 1, wide // 2
    Z = np.pad(M, ((0, 0), (a, b), (a, b))).cumsum(1, dtype=np.float64).cumsum(2)
    return (Z[:, wide:, wide:] - Z[:, :-wide, wide:] - Z[:, wide:, :-wide] + Z[:, :-wide, :-wide]).astype(np.float32)


#: the windows a part is read in, in cells: the smallest that holds enough ink to tell. In a wider one a small part that stands elsewhere is
#: outvoted by what stands right round it, so none is asked where such a part has a voice in the smallest: HEARD_IN on the plan only so moved
WIDES, HEARD_IN, HEARD = (3, 5, 7), 100.0, 0.5
#: "agrees within" at most, and what is far enough to be drawn elsewhere
WITHIN_IN, APART_IN = 6, 5
NO_MOVE = 99


def told(laid: Laid) -> Dict[str, np.ndarray]:
    """What the ink says of each cell: {"within": every move of more than so many inches would show (NO_MOVE: some move of any size, or a mirror, would
    not, or the ink is heard farther off), "least": the smallest size from which every move would show (NO_MOVE: none), "better": the move that fits clearly better, its number in
    laid.moves (-1: none), "won" and "so": what stands on the plan only as laid and only moved so, "mirror": {name: (whether so mirrored it fits clearly
    better, where the mirror stands, inches as laid, inches so mirrored)}}."""
    size = np.abs(laid.moves).max(1)
    won, so = laid.weigh()
    seen = laid.mirrored(WIDES)
    within, least = np.full(laid.cells, NO_MOVE), np.full(laid.cells, NO_MOVE)
    heard = np.zeros(laid.cells, dtype=bool)
    out: Dict[str, Any] = {}
    for k, wide in enumerate(WIDES):
        W, S = window(won, wide), window(so, wide)
        from_ = np.where(shows(W, S), 0, size[:, None, None]).max(0)
        both = np.logical_and.reduce([shows(v[k, 0], v[k, 1]) for v in seen.values()])
        ok = (within == NO_MOVE) & ~heard & both & (from_ <= WITHIN_IN)
        within[ok] = from_[ok]
        from_ = np.where(from_ >= REACH_IN, NO_MOVE, from_)
        least = np.where(within < NO_MOVE, within, np.minimum(least, np.where(both, from_, NO_MOVE)))
        if k == 0:
            far = size >= APART_IN
            net = S - W
            rest = net[~far].max(0)
            heard = ((S[far] >= HEARD_IN) & (S[far] >= HEARD * W[far])).any(0)
            best = np.flatnonzero(far)[net[far].argmax(0)]
            i, j = np.indices(laid.cells)
            ok = better(W, S)[best, i, j] & (net[best, i, j] >= rest + SHOWS_IN)
            out["better"] = np.where(ok, best, -1)
            out["won"], out["so"] = W, S
            out["mirror"] = {n: (better(v[0, 0], v[0, 1]) & (v[0, 1] - v[0, 0] >= np.maximum(rest, net[far].max(0)) + SHOWS_IN), v[0, 2], v[0, 0], v[0, 1])
                             for n, v in seen.items()}
    away = laid.heard_far()
    within[away] = least[away] = NO_MOVE
    # where the ink is heard at another place too, a small move shows and that one would not: no size says it
    return {**out, "within": within, "least": np.where((within == NO_MOVE) & (least <= WITHIN_IN), NO_MOVE, least)}


def shows(won: np.ndarray, so: np.ndarray) -> np.ndarray:
    """Whether a move would show: enough stands on the plan only as laid, and far more than only so moved."""
    return (won - so >= SHOWS_IN) & (won >= SHOWS_TIMES * so)


def better(won: np.ndarray, so: np.ndarray) -> np.ndarray:
    return (so >= BETTER_IN) & (so >= BETTER_TIMES * won)


__all__ = ["REACH_IN", "FAR_IN", "WITHIN_IN", "NO_MOVE", "Laid", "moves", "window", "shows", "better", "told"]
