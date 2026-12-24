"""EMPTY OUTLINES OF STRUCTURAL SIZE, however they are drawn: in one go, in separate strokes, in dashes, round, broken by a
label, or as the two faces of a beam or a wall that ends on other members and has no end lines of its own.

A face is a line; a line is every stroke, dash and piece of a polyline lying end to end in one direction. Lines that carry a
dimension (ticks or arrowheads where other lines meet them) are no faces."""
from __future__ import annotations

import math
from collections import defaultdict
from typing import Dict, List, Optional, Sequence, Set, Tuple

import numpy as np

#: how far (inches on the building) the ends of an outline's sides may stand apart or run past each other
CORNER_IN = 1.6
#: the widest gap between two dashes, and between the ends of round dashes: points, or heights of the sheet's own lettering
DASH_GAP_PT, DASH_GAP_TEXT = 8.0, 1.4


class Line:
    """A straight line as it reads on the sheet. `gap`: the widest gap between its dashes (0: one whole stroke); `jump`: the
    same from dash to dash where dots stand between them."""
    __slots__ = ("p", "gap", "style", "len", "of", "jump")

    def __init__(self, p, gap, style, of=(), jump=0.0):
        self.jump = max(jump, gap)
        self.p, self.gap, self.style, self.of = p, gap, style, of      # of: the strokes it is made of
        self.len = math.dist(p[0], p[1])


def _sides(marks) -> Dict[tuple, List[tuple]]:
    """Every straight piece of every stroke, by pen."""
    out = defaultdict(list)
    for m in marks:
        if m.fill or m.curved:
            continue
        if m.straight:
            pieces = [(m.p[0], m.p[-1])]
        elif len(m.p) <= 40:
            pieces = list(zip(m.p[:-1], m.p[1:]))
        else:
            continue
        for a, b in pieces:
            if math.dist(a, b) >= 0.3:
                out[(m.obj.stroke, round(m.obj.pen, 1))].append((a, b, m))
    return out


def _widest(dots, p, q) -> float:
    """How far the pen is lifted at most from p to q, with the dots of a dash-dot line that lie between."""
    d = math.dist(p, q)
    if dots is None or d < 1.0:
        return d
    e = (q - p) / d
    at = [float((dots.data[j] - p) @ e) for j in dots.query_ball_point((p + q) / 2, d / 2)
          if abs((dots.data[j] - p) @ np.array([-e[1], e[0]])) <= 0.35]
    at = [0.0] + sorted(at) + [d]
    return max(b - a for a, b in zip(at, at[1:]))


def lines(marks, stands, text_pt: float = 0.0, dots: Sequence = ()) -> List[Line]:
    """Pieces in one line are one line where they touch, where only a dash gap lies between them (dots count: `_widest`), or
    where lettering stands in the gap (`stands(a, b)`)."""
    from scipy.spatial import cKDTree
    out: List[Line] = []
    most_gap = max(DASH_GAP_PT, DASH_GAP_TEXT * text_pt)
    spots = defaultdict(list)
    for m in dots:
        if not m.fill and m.len <= m.obj.pen and max(m.box[2] - m.box[0], m.box[3] - m.box[1]) <= m.obj.pen:
            spots[(m.obj.stroke, round(m.obj.pen, 1))].append(m.p[0])
    spots = {k: cKDTree(np.array(v)) for k, v in spots.items()}
    for style, g in _sides(marks).items():
        A, B = np.array([x[0] for x in g]), np.array([x[1] for x in g])
        d = B - A
        L = np.hypot(*d.T)
        T = np.degrees(np.arctan2(d[:, 1], d[:, 0])) % 180.0
        # only pieces lying near one line are looked at together: direction in steps of 2 degrees, both neighbours asked
        by = defaultdict(list)
        for i, t in enumerate(T):
            by[int(t // 2)].append(i)
        done = np.zeros(len(g), dtype=bool)
        for i in np.argsort(-L):
            if done[i]:
                continue
            k = int(T[i] // 2)
            c_ = np.array([j for q in ((k - 1) % 90, k, (k + 1) % 90) for j in by[q]])
            e = d[i] / L[i]
            n = np.array([-e[1], e[0]])
            c = A[i] @ n
            near = c_[(np.abs((T[c_] - T[i] + 90) % 180 - 90) <= 1.5) & (np.abs(A[c_] @ n - c) <= 0.35) & (np.abs(B[c_] @ n - c) <= 0.35) & ~done[c_]]
            u0, u1 = np.minimum(A[near] @ e, B[near] @ e), np.maximum(A[near] @ e, B[near] @ e)
            o = np.argsort(u0)
            at = int(np.flatnonzero(near[o] == i)[0])
            lo, hi, slack, jump, mine = u0[o][at], u1[o][at], 0.0, 0.0, [i]
            for rng in (range(at + 1, len(o)), range(at - 1, -1, -1)):
                for j in rng:
                    a0, a1 = u0[o][j], u1[o][j]
                    gap = max(a0 - hi, lo - a1)
                    if gap > 0.05:
                        whole = gap
                        if gap > 1.0 and style in spots:
                            gap = _widest(spots[style], e * (hi if a0 > hi else a1) + n * c, e * (a0 if a0 > hi else lo) + n * c)
                        if gap <= min(most_gap, 1.6 * max(a1 - a0, 0.5 * gap) + 0.2):
                            slack, jump = max(slack, gap), max(jump, whole)
                        elif not stands(e * (hi if a0 > hi else a1) + n * c, e * (a0 if a0 > hi else lo) + n * c):
                            break
                    lo, hi = min(lo, a0), max(hi, a1)
                    mine.append(int(near[o][j]))
            done[mine] = True
            out.append(Line(np.array([e * lo + n * c, e * hi + n * c]), slack, style, [g[j][2] for j in mine], jump))
    return out


def measured(ls: Sequence[Line], marks, tips: Sequence, text_pt: float) -> Set[int]:
    """The lines that carry a dimension: at two places or more another line meets them AND a short slash stands across them or
    an arrowhead points along them. `tips`: the middles of the arrowheads."""
    from scipy.spatial import cKDTree
    slash = [(m.p[0] + m.p[-1]) / 2 for m in marks if m.straight and not m.fill and 0.3 * text_pt <= m.len <= 1.8 * text_pt]
    way = [math.atan2(*(m.p[-1] - m.p[0])[::-1]) for m in marks if m.straight and not m.fill and 0.3 * text_pt <= m.len <= 1.8 * text_pt]
    out: Set[int] = set()
    long_ = [i for i, l in enumerate(ls) if l.len > 1.5 * text_pt]
    if not long_:
        return out
    P = np.array([ls[i].p for i in long_])
    E = P[:, 1] - P[:, 0]
    n = np.hypot(*E.T)
    E = E / n[:, None]
    st = cKDTree(np.array(slash)) if slash else None
    tt = cKDTree(np.array(tips)) if len(tips) else None
    for k, i in enumerate(long_):
        mid, r = P[k].mean(axis=0), n[k] / 2 + 2.0
        got = []
        if st is not None:
            for j in st.query_ball_point(mid, r):
                v = slash[j] - P[k, 0]
                turn = abs((math.degrees(way[j] - math.atan2(E[k, 1], E[k, 0])) + 90) % 180 - 90)
                if abs(v[0] * E[k, 1] - v[1] * E[k, 0]) <= 0.45 and 20 <= turn <= 70:
                    got.append(float(v @ E[k]))
        if tt is not None:
            for j in tt.query_ball_point(mid, r + text_pt):
                v = np.asarray(tips[j]) - P[k, 0]
                if abs(v[0] * E[k, 1] - v[1] * E[k, 0]) <= 0.12 * text_pt and min(abs(v @ E[k]), abs(v @ E[k] - n[k])) <= 1.2 * text_pt:
                    got.append(float(v @ E[k]))
        got.sort()
        if len(got) < 2 or got[-1] - got[0] < text_pt:
            continue
        held = 0
        for u in got:                                              # another line meets it there
            q = P[k, 0] + E[k] * min(max(u, 0.0), n[k])
            w = q - P[:, 0]
            along = (w * E).sum(axis=1)
            off = np.abs(w[:, 0] * E[:, 1] - w[:, 1] * E[:, 0])
            meets = (off <= 0.3 * text_pt) & (along >= -0.6 * text_pt) & (along <= n + 0.6 * text_pt) & (np.abs(E @ E[k]) < 0.9)
            held += bool(meets.any())
        if held >= 2 and len(got) <= 2 + n[k] / (1.5 * text_pt):   # (a fill's own strokes stand far closer than ticks)
            out.add(i)
    return out


def _nodes(E: np.ndarray, tol: np.ndarray) -> Optional[np.ndarray]:
    """Which ends meet: a number for each end."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    from scipy.spatial import cKDTree
    pr = cKDTree(E).query_pairs(float(tol.max()), output_type="ndarray")
    if not len(pr):
        return None
    d = np.hypot(*(E[pr[:, 0]] - E[pr[:, 1]]).T)
    pr = pr[(d <= np.maximum(tol[pr[:, 0]], tol[pr[:, 1]])) & (pr[:, 0] // 2 != pr[:, 1] // 2)]
    if not len(pr):
        return None
    return connected_components(coo_matrix((np.ones(len(pr)), (pr[:, 0], pr[:, 1])), shape=(len(E), len(E))), directed=False)[1]


def joined(open_: Sequence[Tuple[np.ndarray, float]], base: float) -> List[np.ndarray]:
    """Outlines whose sides are separate lines meeting at their ends. `open_`: (points, how far its ends may be off)."""
    from shapely import linestrings, polygonize
    if len(open_) < 2:
        return []
    E = np.concatenate([[p[0], p[-1]] for p, _s in open_])
    L = np.array([float(np.hypot(*np.diff(p, axis=0).T).sum()) for p, _s in open_])
    tol = np.repeat(np.minimum(np.maximum(base, [1.15 * s for _p, s in open_]), 0.35 * L), 2)
    lab = _nodes(E, tol)
    if lab is None:
        return []
    deg = np.bincount(lab)
    cen = np.stack([np.bincount(lab, E[:, k]) for k in (0, 1)], 1) / deg[:, None]
    ls = []
    for i, (p, _s) in enumerate(open_):
        a, b = lab[2 * i], lab[2 * i + 1]
        if a != b and deg[a] > 1 and deg[b] > 1:
            ls.append(linestrings(np.vstack([cen[a:a + 1], p[1:-1], cen[b:b + 1]])))
    faces = [np.asarray(g.exterior.coords) for g in polygonize(ls).geoms] if ls else []
    if 1 < len(faces) <= 400:                                      # an outline cut up by the lines of its own fill
        from shapely import Polygon
        from shapely.ops import unary_union
        whole = unary_union([g if (g := Polygon(f)).is_valid else g.buffer(0) for f in faces])
        faces += [np.asarray(g.exterior.coords) for g in getattr(whole, "geoms", [whole]) if g.geom_type == "Polygon"]
    return faces


def dotted(marks) -> Tuple[List[np.ndarray], List[Line]]:
    """Lines drawn as rows of dots: (the closed ones, the straight pieces of the open ones). A dot of a row has one neighbour on
    each side at one distance; a dot of a fill has more."""
    from scipy.spatial import cKDTree
    from shapely import LineString
    by = defaultdict(list)
    for m in marks:
        if m.size <= (1.2 if m.fill else min(m.obj.pen, 1.0)):
            by[m.style].append(((m.box[0] + m.box[2]) / 2, (m.box[1] + m.box[3]) / 2))
    rings: List[np.ndarray] = []
    out: List[Line] = []
    for style, c in by.items():
        P = np.unique(np.round(np.array(c), 2), axis=0)
        if len(P) < 8:
            continue
        far, near = cKDTree(P).query(P, k=min(5, len(P)))
        first = np.maximum(far[:, 1], 0.2)
        mates = [[int(j) for d, j in zip(far[i, 1:], near[i, 1:]) if d <= 1.35 * first[i]] if first[i] <= DASH_GAP_PT else [] for i in range(len(P))]
        ok = [0 < len(v) <= 2 for v in mates]
        links: Dict[int, List[int]] = defaultdict(list)
        for i, v in enumerate(mates):
            for j in v:
                if ok[i] and ok[j] and i in mates[j]:
                    links[i].append(j)
        done: Set[int] = set()
        for i in sorted(links, key=lambda k: len(links[k])):       # (from an end, where there is one)
            if i in done:
                continue
            row, at = [i], i
            done.add(i)
            while (go := [j for j in links[at] if j not in done]):
                at = go[0]
                row.append(at)
                done.add(at)
            if len(row) < 5:
                continue
            p = P[row]
            step = np.hypot(*np.diff(p, axis=0).T)
            mid = float(np.median(step))
            if np.abs(step - mid).max() > 0.4 * mid:               # (grains of sand lie anyhow)
                continue
            if len(row) >= 8 and math.dist(p[0], p[-1]) <= 3.5 * mid:
                rings.append(np.vstack([p, p[:1]]))
                continue
            q = np.array(LineString(p).simplify(0.35 * mid).coords)
            out += [Line(q[k:k + 2], mid, ("dots", 1.0) + style, ()) for k in range(len(q) - 1) if math.dist(q[k], q[k + 1]) >= 4 * mid]
    return rings, out


def loops(marks, text_pt: float) -> List[np.ndarray]:
    """Round outlines drawn as separate short strokes: each goes on where the one before points to, until the first is met."""
    from scipy.spatial import cKDTree
    out: List[np.ndarray] = []
    by = defaultdict(list)
    for m in marks:
        if not m.fill and not m.closed and 0.4 <= m.len <= 6 * text_pt:
            by[m.style].append(m)
    for ms in by.values():
        if len(ms) < 4:
            continue
        E = np.array([q for m in ms for q in (m.p[0], m.p[-1])])
        D = np.array([v / (np.hypot(*v) or 1.0) for m in ms for v in (m.p[0] - m.p[1], m.p[-1] - m.p[-2])])
        L = np.repeat([m.len for m in ms], 2)
        far, near = cKDTree(E).query(E, k=min(6, len(E)))
        mate: Dict[int, int] = {}
        for e in range(len(E)):
            for g, j in zip(far[e], near[e]):
                if j // 2 == e // 2 or not np.isfinite(g):
                    continue
                if g > min(DASH_GAP_PT, 2.2 * max(L[e], L[j])):
                    break
                v = (E[j] - E[e]) / g if g > 0.05 else D[e]
                if v @ D[e] > 0.7 and -(v @ D[j]) > 0.7:           # it goes on, turning no more than a small round pile does
                    mate[e] = int(j)
                    break
        used = set()
        for a in range(len(ms)):
            if a in used:
                continue
            chain, e, seen = [a], 2 * a + 1, {a}
            pts = [ms[a].p]
            while True:
                f = mate.get(e)
                if f is None or mate.get(f) != e:
                    break
                j = f // 2
                if j == a:
                    if f == 2 * a and len(chain) >= 4:
                        out.append(np.vstack(pts + [ms[a].p[:1]]))
                    break
                if j in seen:
                    break
                seen.add(j)
                chain.append(j)
                pts.append(ms[j].p if f % 2 == 0 else ms[j].p[::-1])
                e = f ^ 1
            used |= seen
    return out


def strips(ls: Sequence[Line], ppi: float, text_pt: float, ink: np.ndarray, px: float, least: float, most: float,
           close: bool = False) -> List[np.ndarray]:
    """Two lines side by side with ink across both ends. Whole lines must start and stop together, or every line would pair with
    the next one; dashed ones need not. `close`: lines that stand far apart for their own gaps and length count only where
    neither is a side of something narrower (the bay between two beams is no beam). `ink`: what is printed, `px` pixels to a point."""
    from PIL import Image, ImageDraw
    side, slack = 0.875 * least, max(CORNER_IN * ppi, 0.35 * text_pt)
    L = [l for l in ls if l.len >= side]
    if len(L) < 2:
        return []
    im = Image.fromarray(ink)
    g = ImageDraw.Draw(im)
    for l in ls:                                                   # a dashed line counts as whole
        if l.gap > 0:
            g.line([tuple(float(v) * px for v in q) for q in l.p], fill=1, width=2)
    ink = np.asarray(im)
    H, W = ink.shape
    S = np.array([sorted((tuple(l.p[0]), tuple(l.p[1]))) for l in L])
    gap, jump = np.array([l.gap for l in L]), np.array([l.jump for l in L])
    dashed, pen = gap > 0, np.array([max(l.style[1], 0.1) for l in L])
    M, D = S.mean(axis=1), S[:, 1] - S[:, 0]
    n = np.hypot(D[:, 0], D[:, 1])
    E = D / n[:, None]
    t = np.linspace(0.08, 0.92, 24)[:, None]
    out, width, ends = [], [], []

    def _beside(i: int, w: float, but: int) -> bool:
        """Does another line run along line `i`, nearer to it than half of `w`?"""
        v = M - M[i]
        d = np.abs(v[:, 0] * E[i, 1] - v[:, 1] * E[i, 0])
        k = (np.abs(E[:, 0] * E[i, 1] - E[:, 1] * E[i, 0]) <= 0.03) & (d >= 0.5 * side) & (d < 0.5 * w) \
            & (np.abs(v @ E[i]) <= 0.5 * n[i] + 0.25 * n)
        k[[i, but]] = False
        return bool(k.any())

    for a in np.argsort(n, kind="stable"):                         # each line with the longer ones beside it
        away_ = (M - M[a])[:, 0] * E[:, 1] - (M - M[a])[:, 1] * E[:, 0]
        off = np.abs(away_)
        both = dashed & dashed[a] & (pen <= 1.7 * pen[a]) & (pen[a] <= 1.7 * pen)      # (two faces of one thing have one pen)
        ok = (np.abs(E[a, 0] * E[:, 1] - E[a, 1] * E[:, 0]) <= np.where(both, 0.09, 0.03)) & (off >= side) & (off <= most) & (n >= n[a]) & (n[a] >= np.where(both, 0.5, 0.98) * off)
        mid = ((M - M[a]) * E[a]).sum(axis=1)
        ok &= ((np.abs(n - n[a]) <= 2 * slack) & (np.abs(mid) <= slack) & ~(dashed & dashed[a] & ~both)) | (both & (np.abs(mid) <= n / 2))
        if close:
            wide = off > np.maximum(2 * np.maximum(jump, jump[a]), 0.25 * n[a])
            for b in np.flatnonzero(ok & wide):
                ok[b] = not (_beside(a, off[b], b) or _beside(b, off[b], a))
        for b in np.flatnonzero(ok):
            if b == a or n[b] == n[a] and b < a:
                continue
            ub = np.sort((S[b] - S[a][0]) @ E[a])
            lo, hi = max(0.0, ub[0]), min(n[a], ub[1])
            if hi - lo < (0.5 if both[b] else 0.9) * off[b]:       # (the dashes next to the corners are often lost)
                continue
            eb = E[b] if E[b] @ E[a] > 0 else -E[b]
            first = S[b][0] if E[b] @ E[a] > 0 else S[b][1]
            loose = slack + (3 * max(gap[a], gap[b]) if both[b] else 0.0)     # a dashed line may lose its last dashes to its corner
            away = np.arange(-loose, loose + 0.01, 0.5 / px)
            face = []
            ends_ = [(lo, min(0.0, ub[0])), (hi, max(n[a], ub[1]))] if both[b] else [(lo,), (hi,)]
            for u in (v for e in ends_ for v in e if v == e[0] or 0.5 < abs(v - e[0]) <= 0.35 * n[b]):
                if len(face) > (u in ends_[1]):                    # this end is found already
                    continue
                if u in ends_[1] and not face:
                    break
                pa, pb = S[a][0] + E[a] * u, first + eb * (u - ub[0])
                w = (pa + (pb - pa) * t)[None] + away[:, None, None] * E[a]
                if both[b]:                                        # the end may run a little askew
                    lean = np.array([-0.2, -0.1, 0.0, 0.1, 0.2]) * off[b]
                    w = (w[None] + lean[:, None, None, None] * (t[None, None] - 0.5) * E[a]).reshape(-1, len(t), 2)
                x, y = np.clip((w[..., 0] * px).astype(int), 0, W - 1), np.clip((w[..., 1] * px).astype(int), 0, H - 1)
                found = np.flatnonzero(ink[y, x].mean(axis=1) >= 0.9)
                if not len(found):                                 # (one face may run on under another line: ask at the longer one's end)
                    continue
                shift = np.tile(away, len(w) // len(away))[found]
                d = float(shift[np.abs(shift).argmin()])
                face.append((pa + E[a] * d, pb + E[a] * d))
            if len(face) == 2:
                out.append(np.array([face[0][0], face[1][0], face[1][1], face[0][1], face[0][0]]))
                width.append(float(off[b]))
                c = (S[a].sum(axis=0) + S[b].sum(axis=0)) / 4
                ends.append((int(a), int(b), c))
    # the space between two beams is not a third one: both its sides are the faces of something narrower on their other side
    keep = []
    for i, (a, b, _c) in enumerate(ends):
        taken = 0
        for s, o in ((a, b), (b, a)):
            way = np.sign((M[o] - M[s]) @ np.array([-E[s, 1], E[s, 0]]))
            for j, (p, q, _d) in enumerate(ends):
                if j != i and s in (p, q) and width[j] < 0.98 * width[i]:
                    r = q if s == p else p
                    if np.sign((M[r] - M[s]) @ np.array([-E[s, 1], E[s, 0]])) == -way:
                        taken += 1
                        break
        if taken < 2:
            keep.append(out[i])
    return keep


__all__ = ["Line", "joined", "lines", "loops", "measured", "strips"]
