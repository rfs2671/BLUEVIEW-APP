"""A PLAN THAT IS NOT PRINTED AT THE SCALE IT STATES: how much larger or smaller it is than another plan of the same floor, found from the two drawings alone.

A plan is often fitted to its paper, so that a sheet lettered 3/16" is really a tenth smaller. plan_lineup.at_one_scale trusts the lettering and then finds no
line-up. Here every size between LEAST and MOST is tried: coarsely by correlation, then the leading ones finely, and the size is settled by least squares on
the corners that match. The size found is only a proposal: the caller lays the plans over each other again at that size, under the line-up's own rule, and asks
for a clearer margin than usual, because a size that may be chosen freely fits by chance more easily.

Pure numpy / scipy: no pages, no I/O."""
from __future__ import annotations

import math
from typing import List, Optional, Tuple

import numpy as np
from scipy.fft import irfft2, next_fast_len, rfft2
from scipy.spatial import cKDTree

LEAST, MOST = 0.55, 1.85
#: coarse cells (points of the first plan) and the step between two sizes, as a share
CELL, STEP = 5.0, 0.006
#: the margin over the second best place that a freely chosen size must show, and the least share of matched corners
MARGIN, SHARE = 1.8, 0.12
FEWEST = 60


def _grid(P: np.ndarray, lo, n) -> np.ndarray:
    g = np.zeros(n, np.float32)
    c = np.floor((P - lo) / CELL).astype(int)
    c = c[((c >= 0) & (c < np.array(n))).all(1)]
    g[c[:, 0], c[:, 1]] = 1.0
    return g


def _middle(P: np.ndarray) -> np.ndarray:
    """Without the few corners far out: a frame or a stray note."""
    lo, hi = np.percentile(P, [1, 99], axis=0)
    return P[((P >= lo - 5) & (P <= hi + 5)).all(1)]


def coarse(A: np.ndarray, B: np.ndarray, n: int = 6) -> List[Tuple[float, float, Tuple[float, float]]]:
    """[(how far the best place stands out, size, offset)], best first: B * size + offset lies on A."""
    A, B = _middle(A), _middle(B)
    lo = A.min(0) - CELL
    span = np.ceil((A.max(0) - lo) / CELL).astype(int) + 2
    ga = _grid(A, lo, tuple(span))
    big = np.ceil((B.max(0) - B.min(0)) * MOST / CELL).astype(int) + 3
    size = tuple(next_fast_len(int(a + b), True) for a, b in zip(span, big))
    fa = rfft2(ga, size)
    out = []
    for i in range(int(math.log(MOST / LEAST) / STEP) + 1):
        k = LEAST * math.exp(i * STEP)
        Q = (B - B.min(0)) * k
        gb = _grid(Q, np.zeros(2), tuple((np.ceil(Q.max(0) / CELL).astype(int) + 2)))
        v = irfft2(fa * np.conj(rfft2(gb, size)), size)
        j = np.unravel_index(int(v.argmax()), v.shape)
        cells = float(gb.sum())
        # what chance gives a drawing of this many cells at one place, and its scatter
        p = float(ga.sum()) / ga.size
        z = (float(v[j]) - cells * p) / math.sqrt(max(cells * p * (1 - p), 1.0))
        o = [int(x) - (s if x > s - b else 0) for x, s, b in zip(j, size, big)]
        off = lo + np.array(o) * CELL - B.min(0) * k
        out.append((z, k, (float(off[0]), float(off[1]))))
    out.sort(reverse=True)
    kept: List[Tuple[float, float, Tuple[float, float]]] = []
    for r in out:
        if all(abs(math.log(r[1] / q[1])) > 3 * STEP for q in kept):
            kept.append(r)
        if len(kept) >= n:
            break
    return kept


def fit(A, B) -> Optional[float]:
    """The size at which B lies on A (B * size), or None when no size stands out."""
    A, B = np.asarray(A, float).reshape(-1, 2), np.asarray(B, float).reshape(-1, 2)
    if len(A) < FEWEST or len(B) < FEWEST:
        return None
    tree = cKDTree(A)
    best = None
    for _z, k, off in coarse(A, B):
        off = np.array(off)
        for r in (9.0, 6.0, 4.0, 2.5, 1.5, 1.2):
            d, i = tree.query(B * k + off, distance_upper_bound=r)
            m = np.isfinite(d)
            if m.sum() < FEWEST // 2:
                break
            p, q = B[m], A[i[m]]
            for _ in range(3):                              # the size and offset the matches agree on, the wild ones left out
                pc, qc = p.mean(0), q.mean(0)
                k2 = float(((p - pc) * (q - qc)).sum() / max(((p - pc) ** 2).sum(), 1e-9))
                o2 = qc - k2 * pc
                e = np.hypot(*(p * k2 + o2 - q).T)
                keep = e <= max(2.0 * float(np.median(e)), 0.3)
                if keep.all() or keep.sum() < 20:
                    break
                p, q = p[keep], q[keep]
            if not 0.97 < k2 / k < 1.03:
                break
            k, off = k2, o2
        n = int((tree.query(B * k + off, distance_upper_bound=1.2)[0] < 1.2).sum())
        if best is None or n > best[0]:
            best = (n, k)
    return best[1] if best and best[0] >= SHARE * min(len(A), len(B)) else None


def proven(reg: dict) -> bool:
    """Whether a line-up at a freely chosen size is sure enough to be used."""
    return bool(reg.get("usable")) and float(reg.get("margin") or 0.0) >= MARGIN and float(reg.get("anchor_fraction") or 0.0) >= SHARE


__all__ = ["fit", "coarse", "proven", "MARGIN", "SHARE"]
