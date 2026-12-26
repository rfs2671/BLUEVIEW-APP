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


def _tally(ink: np.ndarray, key: np.ndarray, step: int, many: int, start: np.ndarray) -> np.ndarray:
    """For each group of keys (from `start` on to the next) and each k under `many`: how many of ink[key + k * step] are True."""
    rows = np.lib.stride_tricks.as_strided(ink, (len(ink) - (many - 1) * step, many), (1, step), writeable=False)
    return np.add.reduceat(rows[key].view(np.uint8), start, axis=0, dtype=np.int32)


def _tally_within(ink: np.ndarray, row: np.ndarray, to: np.ndarray, step: int, many: int, start: np.ndarray, deep: int) -> np.ndarray:
    """_tally of ink[row + to + k * step], where a place before 0 or from `deep` on in a row is off the plan and counts nothing."""
    if to.min() >= 0 and to.max() + (many - 1) * step < deep:
        return _tally(ink, row + to, step, many, start)
    at = to[:, None] + np.arange(many) * step
    ok = (at >= 0) & (at < deep)
    return np.add.reduceat((ok & ink[row[:, None] + np.where(ok, at, 0)]).view(np.uint8), start, axis=0, dtype=np.int32)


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

    def _by_cell(self, pick: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        """(keys of the picked ink cell after cell, where each cell's start, those cells)."""
        at = np.flatnonzero(pick)
        at = at[np.argsort(self.of[at], kind="stable")]
        of = self.of[at]
        start = np.flatnonzero(np.r_[True, of[1:] != of[:-1]]) if len(of) else np.zeros(0, dtype=np.int64)
        return self.key[at], start, of[start]

    def _moved(self, ink: Tuple[np.ndarray, np.ndarray, np.ndarray], x: int, first: int, step: int, many: int) -> np.ndarray:
        """How much of the ink (_by_cell) stands on the plan moved x inches and `first` + k * `step` inches, for every k under `many`: a row
        per move, a column per cell. The moves that differ in the second inch only lie beside each other in the plan's ink, and are read together."""
        key, start, cells = ink
        out = np.zeros((many, self.cells[0] * self.cells[1]), dtype=np.int32)
        if len(key):
            out[:, cells] = _tally(self.ink, key + int(x / PIXEL_IN) * self.size[1] + int(first / PIXEL_IN), int(step / PIXEL_IN), many, start).T
        return out

    def weigh(self) -> Tuple[np.ndarray, np.ndarray]:
        """(inches that stand on the plan only as laid, only so moved), for every move and cell."""
        if "moved" not in self._sums:
            tries = np.unique(self.moves[:, 1])
            on, off = self._by_cell(self.here), self._by_cell(~self.here)
            all_ = np.bincount(self.of[self.here], minlength=self.cells[0] * self.cells[1])
            out = np.zeros((2, len(self.moves), self.cells[0] * self.cells[1]), dtype=np.float32)
            for n in range(0, len(self.moves), len(tries)):              # moves(): every first inch with every second one
                x = int(self.moves[n, 0])
                kept, so = (self._moved(k, x, int(tries[0]), 1, int(tries[-1] - tries[0]) + 1)[tries - tries[0]] for k in (on, off))
                out[0, n:n + len(tries)], out[1, n:n + len(tries)] = (all_ - kept) * 2, so * 2
            self._sums["moved"] = out.reshape(2, -1, *self.cells)
        return self._sums["moved"]

    def heard_far(self) -> np.ndarray:
        """The cells round which so much ink stands on the plan only as moved by one step of REACH_IN to FAR_IN that it has a voice (HEARD_IN, HEARD)."""
        v = np.arange(-FAR_IN, FAR_IN + 1, 2)
        out = np.zeros(self.cells, dtype=bool)
        layers = lambda c: c.reshape(-1, *self.cells)                    # noqa: E731
        n = self.cells[0] * self.cells[1]
        all_on, all_off = (np.bincount(self.of[m], minlength=n) for m in (self.here, ~self.here))
        could = window(layers(all_off) * 2.0, WIDES[0])[0] >= HEARD_IN   # moved off as it likes, the ink there is enough to be heard
        asked = None
        for x in v[np.argsort(np.abs(v), kind="stable")]:
            open_ = could & ~out
            if not open_.any():
                break
            if asked is None or open_.sum() <= 0.8 * asked:              # only the ink round the cells still asked about
                asked = open_.sum()
                round_ = (window(open_[None] * 1.0, WIDES[0])[0] > 0).ravel()[self.of]
                on, off = self._by_cell(self.here & round_), self._by_cell(~self.here & round_)
            far = np.ones(len(v), dtype=bool) if abs(x) > REACH_IN else np.abs(v) > REACH_IN
            kept, so = (layers(self._moved(k, int(x), int(v[0]), 2, len(v))[far]) for k in (on, off))
            S, W = window(so * 2.0, WIDES[0]), window((layers(all_on) - kept) * 2.0, WIDES[0])
            out |= ((S >= HEARD_IN) & (S >= HEARD * W)).any(0) & open_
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
            across, mine = ((self.at[:, k] * PIXEL_IN - self.pad) // self.cell for k in (1 - ax, ax))
            wide, deep = self.size[1 - ax], self.size[ax]
            ink = self.ink if ax else self.ink.reshape(4, *self.size).transpose(0, 2, 1).ravel()    # the places a mirror moves a point to lie in a row
            # the ink that stands on the plan as laid, and that does not: where its row starts, its own place in a row, cell after cell
            laid = []
            for q in (self.here, ~self.here):
                k = np.flatnonzero(q)
                k = k[np.lexsort((across[k], mine[k]))]
                laid.append((((_SEEN[self.way[k]] * wide + self.at[k, 1 - ax]) * deep), self.at[k, ax], (mine[k] * m + across[k]).astype(int),
                             np.searchsorted(mine[k], np.arange(n + 1))))
            for half in range(2 * n):                            # the mirrors that stand in one half of a cell, at every half inch: the two cells next to it
                C = half * self.cell / 2 + np.arange(0, self.cell / 2, PIXEL_IN)
                k0, k1 = max((half - 1) // 2, 0), min((half - 1) // 2 + 2, n)
                g0, g1 = max(k0 - most, 0), min(k1 + most, n)
                if all(first[g0] == first[g1] for *_q, first in laid):
                    continue
                to = np.round(2 * (C + self.pad) / PIXEL_IN).astype(int) - 1        # every other place of a row
                sums = []
                for as_laid, (row, pos, cell, first) in zip((True, False), laid):
                    k = slice(first[g0], first[g1])
                    got_ = np.zeros((len(C), (g1 - g0) * m), dtype=np.int64)
                    if k.stop > k.start:
                        c = cell[k] - g0 * m
                        start = np.flatnonzero(np.r_[True, c[1:] != c[:-1]])
                        on = _tally_within(ink, row[k], to[0] - pos[k], 2, len(C), start, deep).T
                        got_[:, c[start]] = np.diff(start, append=len(c))[None] - on if as_laid else on
                    sums.append(np.pad(got_.reshape(len(C), g1 - g0, m) * 2.0, ((0, 0), (g0 - k0 + most, k1 + most - g1), (most, most))))
                for w, wide_ in enumerate(wides):
                    a, b = (window(Z, wide_)[:, most:-most, most:-most] for Z in sums)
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
