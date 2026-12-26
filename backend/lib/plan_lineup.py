"""Where one plan can lie on another: EVERY place at which the two overlap, and every way round it could be drawn.

plan_sheet.register_offset reads the exact census about the two drawings' middles. Notes, a legend, a second drawing or a title strip move a middle by
feet, so the true place could lie outside that window, and a chance place inside it was then the "best". Here every offset is counted at once, by
correlation (scipy FFT) on a fine lattice, and the strongest places are then counted exactly. The same is done for the four quarter turns and their mirror images, so a sheet drawn turned is told from one drawn as
the architect's.

Pure numpy / scipy: no pages, no I/O."""
from __future__ import annotations

import math
from typing import Callable, List, Optional, Sequence, Tuple

import numpy as np
from scipy.fft import irfft2, next_fast_len, rfft2
from scipy.spatial import cKDTree

from lib.plan_once import digest

#: the eight ways a plan can be drawn: (name, 2x2 matrix in display points)
WAYS: Tuple[Tuple[str, Tuple[Tuple[int, int], Tuple[int, int]]], ...] = (
    ("as drawn", ((1, 0), (0, 1))), ("turned a quarter", ((0, -1), (1, 0))), ("turned upside down", ((-1, 0), (0, -1))),
    ("turned a quarter", ((0, 1), (-1, 0))), ("mirrored", ((-1, 0), (0, 1))), ("mirrored", ((1, 0), (0, -1))),
    ("mirrored and turned", ((0, 1), (1, 0))), ("mirrored and turned", ((0, -1), (-1, 0))))
#: the plan as drawn must hold this much more than turned or mirrored, and more than chance could add: a house that is nearly its own mirror image
#: still fits best the way it is drawn
WAY_MARGIN = 1.10


def clearly_more(a: float, b: float) -> bool:
    return a >= WAY_MARGIN * b and a - b >= 3.0 * math.sqrt(max(b, 1.0))


#: a corner farther than this (pt) from the middle of a drawing's corners is not on the drawing (the largest sheets are 5000 pt long)
FAR_PT = 5200.0
#: places looked at closely, strongest first
CLOSE_LOOKS = 40
#: corners used to rank those places; the places that lead are then counted with every corner
RANK_POINTS = 1500


def _votes(P: np.ndarray, Q: np.ndarray, r: float, h: float, kept: Optional[dict] = None):
    """(votes, origin, last): votes[i, j] ~ how many points of P come within r of a point of Q at the offset origin + (i, j) * h, both rounded to cells of
    h (indices past `last` are negative offsets). A true place loses little to the rounding, so it stays among the strongest cells.
    `kept`: P's transform, held between calls that lay other drawings of about Q's size on the same P."""
    p0, q0 = P.min(0), Q.min(0)
    ps, qs = np.rint((P - p0) / h).astype(int), np.rint((Q - q0) / h).astype(int)
    reach = r + 0.5 * h
    k = int(math.ceil(reach / h))
    room = [int(qs.max())] * 2 if kept is not None else [int(qs[:, i].max()) for i in (0, 1)]
    shape = [next_fast_len(int(ps[:, i].max() + room[i] + 2 * k + 3), real=True) for i in (0, 1)]
    fa = (kept or {}).get(tuple(shape))
    if fa is None:
        a = np.zeros(shape, np.float32)
        np.add.at(a, (ps[:, 0], ps[:, 1]), 1)
        fa = np.conj(rfft2(a, workers=2))
        if kept is not None:
            kept.clear()
            kept[tuple(shape)] = fa
    b = np.zeros(shape, np.float32)
    for i in range(-k, k + 1):
        for j in range(-k, k + 1):
            if math.hypot(i, j) * h <= reach:
                b[(qs[:, 0] + i) % shape[0], (qs[:, 1] + j) % shape[1]] = 1
    return irfft2(rfft2(b, workers=2) * fa, shape, workers=2), q0 - p0, np.array(room) + k


def _on_paper(P) -> np.ndarray:
    """The points near the drawing: a path can hold a corner a mile off the sheet, which no reader sees and no lattice holds."""
    P = np.asarray(P, float).reshape(-1, 2)
    P = P[np.isfinite(P).all(1)]
    return P[(np.abs(P - np.median(P, 0)) <= FAR_PT).all(1)] if len(P) else P


#: the most cells of the ground a search is told from (bytes): over that they are larger
GROUND_MOST = 1.6e7
_NONE, _MAYBE, _SURE = 0, 1, 2


class Ground:
    """The ground round the points of a tree: from which cells a search within r finds one of them (_SURE), from which it finds none, and from
    which it must be asked. A sheet is counted at thousands of offsets, and nearly all of its points are told by the cell they fall in."""

    def __init__(self, Q: np.ndarray, r: float):
        self.lo, h = Q.min(0) - 3 * r, r / 2.0
        while float(np.prod((Q.max(0) + 3 * r - self.lo) / h + 2)) > GROUND_MOST:
            h *= 2.0
        self.per = 1.0 / h
        self.shape = tuple(int(n) for n in np.ceil((Q.max(0) + 3 * r - self.lo) / h) + 2)
        maybe, sure = np.zeros(self.shape[0] * self.shape[1], dtype=bool), np.zeros(self.shape[0] * self.shape[1], dtype=bool)
        at = np.floor((Q - self.lo) * self.per).astype(np.int64)
        k, slop = int(math.ceil(r / h)) + 1, 1e-6 * r
        for u in range(-k, k + 1):
            for v in range(-k, k + 1):
                a = self.lo + (at + (u, v)) * h - Q                 # from the point to the cell's near and far sides, each way
                b = a + h
                far = np.hypot(*np.maximum(np.abs(a), np.abs(b)).T)
                near = np.hypot(*np.maximum(np.maximum(a, -b), 0.0).T)
                c = np.clip(at[:, 0] + u, 0, self.shape[0] - 1) * self.shape[1] + np.clip(at[:, 1] + v, 0, self.shape[1] - 1)
                maybe[c[near <= r + slop]] = True
                sure[c[far <= r - slop]] = True
        self.cells = np.where(sure, _SURE, np.where(maybe, _MAYBE, _NONE)).astype(np.uint8)


_LAST_GROUND: tuple = (None, None)


def _ground_of(tree: cKDTree, r: float) -> Ground:
    global _LAST_GROUND
    key = (digest(tree.data), float(r))
    was, ground = _LAST_GROUND
    if was != key:
        ground = Ground(np.asarray(tree.data), r)
        _LAST_GROUND = (key, ground)
    return ground


def matched(tree: cKDTree, P: np.ndarray, offs: np.ndarray, r: float) -> np.ndarray:
    """For each offset: how many of the points P moved by it have a point of the tree within r (what tree.query answers for every one of them)."""
    out = np.zeros(len(offs), dtype=np.int64)
    if not len(P) or not tree.n:
        return out
    if len(offs) < 4:                                               # too few to be worth reading the ground for
        d, _ = tree.query((P[None] + offs[:, None]).reshape(-1, 2), distance_upper_bound=r, workers=1)
        return np.isfinite(d).reshape(len(offs), len(P)).sum(1)
    g = _ground_of(tree, r)
    x, y = ((P[:, i] - g.lo[i]) * g.per for i in (0, 1))
    top, wide = (g.shape[0] - 1, g.shape[1] - 1), g.shape[1]
    asked, of, many = [], [], 0

    def ask():
        d, _ = tree.query(np.concatenate(asked), distance_upper_bound=r, workers=1)
        out[:] += np.bincount(np.concatenate(of)[np.isfinite(d)], minlength=len(out))
    for n, o in enumerate(offs):
        i, j = (np.clip(v + o[k] * g.per, 0, top[k]).astype(np.int32) for k, v in enumerate((x, y)))
        c = g.cells[i * wide + j]                                   # the cells of the rim are never held
        out[n] = np.count_nonzero(c == _SURE)
        at = np.flatnonzero(c == _MAYBE)
        if len(at):
            asked.append(P[at] + o)
            of.append(np.full(len(at), n))
            many += len(at)
        if many > 200_000:
            ask()
            asked, of, many = [], [], 0
    if many:
        ask()
    return out


def places(P, Q, r: float, *, h: float = 1.0, apart: float = 6.0, n: int = 2, floor: int = 0,
           skip: Optional[Tuple[Sequence[float], float]] = None, looks: int = CLOSE_LOOKS,
           kept: Optional[dict] = None) -> List[Tuple[int, Tuple[float, float]]]:
    """The n strongest offsets d (P + d on Q) over EVERY overlap, each farther than `apart` from the stronger ones: [(points matched, (dx, dy))].
    `skip` (centre, half side): offsets inside that square were counted elsewhere. Places that match no more than `floor` are not returned."""
    P, Q = _on_paper(P), _on_paper(Q)
    if not len(P) or not len(Q):
        return []
    g, origin, last = _votes(P, Q, r, h, kept)
    shape = np.asarray(g.shape)
    if skip is not None:
        c = (np.asarray(skip[0], float) - origin) / h
        ii, jj = (np.arange(math.ceil(c[i] - skip[1] / h), math.floor(c[i] + skip[1] / h) + 1) for i in (0, 1))
        ii, jj = (v[(v > last[i] - shape[i]) & (v <= last[i])] % shape[i] for i, v in enumerate((ii, jj)))
        g[np.ix_(np.unique(ii), np.unique(jj))] = -1.0
    # the strongest cell of each 6 pt block, then the blocks by strength: peaks, not the shoulders of one peak
    w = max(int(round(apart / h)), 1)
    m0, m1 = (-(-int(shape[i]) // w) * w for i in (0, 1))        # up to whole blocks: the last rows are the offsets just under zero
    g = np.pad(g, ((0, m0 - g.shape[0]), (0, m1 - g.shape[1])), constant_values=-1.0)
    blocks = g.reshape(m0 // w, w, m1 // w, w).transpose(0, 2, 1, 3).reshape(m0 // w, m1 // w, w * w)
    top = blocks.max(2)
    pick = np.argsort(-top, axis=None, kind="stable")[:looks]
    bi, bj = np.unravel_index(pick, top.shape)
    q = blocks[bi, bj].argmax(1)
    ij = np.stack([bi * w + q // w, bj * w + q % w], 1).astype(float)
    del g, blocks
    ij -= np.where(ij > last, shape, 0)
    offs = origin + ij * h
    tree = cKDTree(Q)
    sub = P if len(P) <= RANK_POINTS else P[np.linspace(0, len(P) - 1, RANK_POINTS).astype(int)]
    # a true place is a flat top some cells wide on the lattice, and the cell picked may be its edge: a whole cell round it is looked at
    near = np.array(sorted(((i * h / 2.0, j * h / 2.0) for i in range(-2, 3) for j in range(-2, 3)), key=lambda v: math.hypot(*v)))
    o = (offs[:, None] + near[None])
    c = matched(tree, sub, o.reshape(-1, 2), r).reshape(-1, len(near))
    at = o[np.arange(len(o)), c.argmax(1)]
    lead = np.argsort(-c.max(1), kind="stable")[:max(3 * n, 6)]
    got = []
    for i in lead:                                           # the leaders settled to a quarter cell and counted with every point
        fine = at[i] + near / 2.0
        k = matched(tree, P, fine, r)
        got.append((int(k.max()), tuple(float(v) for v in fine[int(k.argmax())])))
    out: List[Tuple[int, Tuple[float, float]]] = []
    for v, d in sorted(got, key=lambda t: -t[0]):
        if v > floor and all(math.dist(d, e[1]) > apart for e in out) and len(out) < n:
            out.append((v, d))
    return out


def other_ways(A, B, r: float, *, h: float = 2.0, floor: int = 0, tilts: Sequence[float] = ()) -> Tuple[int, str]:
    """(most corners of A matched, how it is drawn) over the seven ways round that are not B as drawn, at any place; (floor, "") when none
    matches more than `floor`. `tilts`: degrees between the quarter turns by which the drawings' own lines say B could be turned as well."""
    A, B = np.asarray(A, float).reshape(-1, 2), np.asarray(B, float).reshape(-1, 2)
    best, how = int(floor), ""
    kept: dict = {}
    slanted = [(f"turned by {t + q:.0f} degrees", ((math.cos(a), math.sin(a)), (-math.sin(a), math.cos(a))))
               for t in tilts for q in (0, 90, 180, 270) for a in (math.radians(t + q),)]
    for name, m in (*WAYS[1:], *slanted):
        got = places(A, B @ np.asarray(m, float).T, r, h=h, n=1, floor=best, looks=12, kept=kept)
        if got and got[0][0] > best:
            best, how = got[0][0], name
    return best, how


# ── two sheets printed at different scales ─────────────────────────────────

class ScaledPage:
    """A page with every point multiplied by `k` about its corner: a 3/16" sheet brought to the architect's 1/4". What the clash readers ask of a
    page, at the new size; a scale the page prints is told by `scale_k`, which the scale readers multiply in."""

    def __init__(self, page, k: float):
        self._pg, self.scale_k = page, float(k)
        self.width, self.height, self.rotation = page.width * k, page.height * k, page.rotation
        self._d = None

    def __getattr__(self, name):
        return getattr(self._pg, name)

    @property
    def drawings(self):
        if self._d is None:
            k, out = self.scale_k, []
            for d in self._pg.drawings:
                r = d["rect"]
                out.append(dict(d, items=[(it[0],) + tuple((p[0] * k, p[1] * k) for p in it[1:]) for it in d["items"]], rect=tuple(v * k for v in r)))
            self._d = out
        return self._d

    @property
    def words(self):
        return [(w[0], w[1] * self.scale_k, w[2] * self.scale_k, *w[3:]) for w in self._pg.words]

    @property
    def directed_words(self):
        return [(w[0], w[1] * self.scale_k, w[2] * self.scale_k, *w[3:]) for w in self._pg.directed_words]

    @property
    def directed_word_boxes(self):
        k = self.scale_k
        return [(w[0], w[1] * k, w[2] * k, w[3] * k, w[4] * k, *w[5:]) for w in self._pg.directed_word_boxes]


#: what one real inch is on paper (pt) at 1/8", 3/16" and 1/4" to the foot
PLAN_SCALES = (0.75, 1.125, 1.5)


def scale_of(reg: Optional[dict]) -> float:
    """How many of the architect's points one point of the registered sheet is (1.0 when both are drawn at one scale): `scale` where both sheets
    were brought to one size by the scales they print (at_one_scale), `ratio` where the drawings' evidence placed it (lib.plan_align)."""
    return float((reg or {}).get("scale") or (reg or {}).get("ratio") or 1.0)


def _inch_words(ppi: float) -> str:
    from fractions import Fraction
    f = Fraction(ppi * 12.0 / 72.0).limit_denominator(64)
    return f'{f.numerator}/{f.denominator}"' if f.denominator != 1 else f'{f.numerator}"'


def at_one_scale(reg: dict, arch_page, page, again: Callable[[object], dict]) -> dict:
    """`reg` as it is when the sheet lines up as drawn. Else both sheets are brought to one real size by the scales they print and laid over each
    other again (`again(scaled page)`: the same rule), every pair of printed scales in turn; the first that lines up is used, with `scale` on it.
    When none does, or a sheet prints no scale, the refusal says so: other = architect + d holds for the other sheet's points times `scale`."""
    if reg.get("usable") or reg.get("turned"):
        return reg
    from lib.plan_structural_concrete import printed_scales
    try:
        A, O = ([s for s in sorted(printed_scales(p)) if PLAN_SCALES[0] <= s <= PLAN_SCALES[-1]] for p in (arch_page, page))
    except Exception:
        return reg
    tried, none = None, None
    if not A or not O:
        # a sheet that prints no scale is tried at each scale plans are drawn at: the line-up itself must then prove which one it is
        if not A and not O:
            return dict(reg, refused="; ".join(x for x in (reg.get("refused"), "neither sheet prints a scale") if x))
        none = "the architect's plan" if not A else "this sheet"
        A, O = A or list(PLAN_SCALES), O or list(PLAN_SCALES)
    for a, o in sorted(((a, o) for a in A for o in O if abs(a / o - 1.0) > 0.005), key=lambda q: abs(math.log(q[0] / q[1])))[:4]:
        got = dict(again(ScaledPage(page, a / o)), scale=a / o)
        if got.get("usable") or got.get("turned") and not none:
            return got
        if none is None and len(A) == len(O) == 1:
            tried = dict(got, refused="; ".join(x for x in (
                got.get("refused"), f"drawn at {_inch_words(o)} and the architect's plan at {_inch_words(a)}, compared at one size") if x))
    if none:
        return dict(reg, refused="; ".join(x for x in (reg.get("refused"), f"{none} prints no scale, and at none of the usual scales do the two line up") if x))
    return tried or reg


__all__ = ["places", "other_ways", "WAYS", "ScaledPage", "scale_of", "at_one_scale"]
