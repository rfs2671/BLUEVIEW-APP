"""EMPTY OUTLINES OF STRUCTURAL SIZE, however they are drawn: in one go, in separate strokes, in dashes, round, broken by a
label, or as the two faces of a beam or a wall that ends on other members and has no end lines of its own.

Faces need not begin and end together: a wall turns corners and is broken by what runs into it (`bands`, `nested`). A face is a line; a line is every stroke, dash and piece of a polyline lying end to end in one direction. Lines that carry a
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


def sides(p: np.ndarray, m) -> List[Line]:
    """The sides of a closed outline, as lines."""
    q = [p[0]]
    for a, b in zip(p[:-1], p[1:]):                                # (points on one straight side are one side)
        if len(q) > 1:
            u, v = q[-1] - q[-2], b - q[-2]
            if abs(u[0] * v[1] - u[1] * v[0]) <= 0.02 * np.hypot(*u) * np.hypot(*v) and u @ (b - q[-1]) > 0:
                q[-1] = b
                continue
        q.append(b)
    return [Line(np.array([a, b]), 0.0, (m.obj.stroke, round(m.obj.pen, 1)), [m]) for a, b in zip(q[:-1], q[1:]) if math.dist(a, b) >= 0.3]


def _narrowest(width: Sequence[float], ends: Sequence[tuple], S: np.ndarray, sure: Sequence[bool]) -> List[int]:
    """Which of these bands are members. The space between two beams is not a third one: both its sides are the faces of something
    narrower on their other side. Where that holds for one side only, the band stays if it is closed (`sure`) or not much wider."""
    M, D = S.mean(axis=1), S[:, 1] - S[:, 0]
    E = D / np.hypot(*D.T)[:, None]
    of = defaultdict(list)
    for j, (p, q, *_r) in enumerate(ends):
        of[p].append(j)
        of[q].append(j)
    keep = []
    for i, (a, b, lo, hi) in enumerate(ends):
        by = []
        for s, o in ((a, b), (b, a)):
            way = np.sign((M[o] - M[s]) @ np.array([-E[s, 1], E[s, 0]]))
            u = np.sort([(q - M[s]) @ E[s] for q in (lo, hi)])
            near = 0.0
            for j in of[s]:
                p, q, c, d = ends[j]
                r = q if s == p else p
                v = np.sort([(k - M[s]) @ E[s] for k in (c, d)])
                if j != i and width[j] < 0.98 * width[i] and np.sign((M[r] - M[s]) @ np.array([-E[s, 1], E[s, 0]])) == -way \
                        and min(u[1], v[1]) - max(u[0], v[0]) > 0.3 * (u[1] - u[0]):
                    near = max(near, width[j])
            by.append(near)
        if all(by) or not sure[i] and max(by) and width[i] > 2.0 * max(by):
            continue
        keep.append(i)
    return keep


def bands(ls: Sequence[Line], ppi: float, text_pt: float, ink: np.ndarray, px: float, least: float, most: float) -> List[np.ndarray]:
    """What lies between two faces of a wall or a beam, over the length they run beside each other. The faces need not start and
    stop together: a wall that turns a corner has a longer outer face, one that another member runs into has a face in pieces. Each
    end of the band must be the end of a member: ink runs across it, or the face that stops there turns away from the other one (a
    corner, or the side of what runs into it), or both faces stop together (the member is cut there)."""
    from shapely import STRtree, linestrings
    side, slack = 0.875 * least, max(CORNER_IN * ppi, 0.35 * text_pt)
    L = [l for l in ls if l.len >= max(side, 0.6 * text_pt)]
    if len(L) < 2:
        return []
    H, W = ink.shape
    S = np.array([l.p for l in L])
    M, D = S.mean(axis=1), S[:, 1] - S[:, 0]
    n = np.hypot(*D.T)
    E = D / n[:, None]
    dash = np.array([l.gap > 0 for l in L])
    kind = {k: i for i, k in enumerate(dict.fromkeys((l.style[0], l.style[1]) for l in L))}
    pen = np.array([kind[(l.style[0], l.style[1])] for l in L])
    # where the end of a line meets another of its kind: on which side of it does that one go away? (+1 left, -1 right)
    G = linestrings(S)
    tree = STRtree(G)
    from shapely import points
    tol = max(CORNER_IN * ppi, 0.6)
    pt, on = tree.query(points(S.reshape(-1, 2)), predicate="dwithin", distance=max(3 * tol, 4.0) if dash.any() else tol)
    turns: List[set] = [set() for _ in range(2 * len(L))]
    for e, c in zip(pt.tolist(), on.tolist()):
        i, k = divmod(e, 2)
        if c == i or pen[c] != pen[i] or abs(E[c] @ E[i]) > 0.94:
            continue
        q = S[i, k]
        u = np.clip((q - S[c, 0]) @ E[c], 0, n[c])
        if math.dist(q, S[c, 0] + E[c] * u) > (max(tol, 1.5 * max(L[i].gap, L[c].gap)) if dash[i] or dash[c] else tol):
            continue
        for v in (S[c, 0] - q, S[c, 1] - q):
            h = float(v @ np.array([-E[i, 1], E[i, 0]]))
            if abs(h) >= side:
                turns[e].add(1 if h > 0 else -1)
    t = np.linspace(0.08, 0.92, 24)[:, None]

    def closed(a: int, b: int, u: float) -> bool:
        """Does ink run across from line a to line b, near `u` along a?"""
        pa = S[a, 0] + E[a] * u
        eb = E[b] if E[b] @ E[a] > 0 else -E[b]
        pb = S[b, 0] + eb * ((pa - S[b, 0]) @ eb)
        away = np.arange(-slack, slack + 0.01, 0.5 / px)
        w = (pa + (pb - pa) * t)[None] + away[:, None, None] * E[a]
        x, y = np.clip((w[..., 0] * px).astype(int), 0, W - 1), np.clip((w[..., 1] * px).astype(int), 0, H - 1)
        return bool((ink[y, x].mean(axis=1) >= 0.9).any())
    out, width, ends, sure = [], [], [], []
    for a in range(len(L)):
        v = M - M[a]
        cross = v[:, 1] * E[a, 0] - v[:, 0] * E[a, 1]              # (positive: on the left of a)
        off = np.abs(cross)
        mid = v @ E[a]
        lo, hi = np.maximum(-n[a] / 2, mid - n / 2), np.minimum(n[a] / 2, mid + n / 2)
        ok = (np.abs(E @ E[a]) >= 0.9995) & (off >= side) & (off <= most) & (pen == pen[a]) & (dash == dash[a]) & (hi - lo >= np.maximum(off, 1.2 * text_pt))
        ok[:a + 1] = False                                         # each pair once
        for b in np.flatnonzero(ok):
            lo_, hi_ = float(lo[b]), float(hi[b])
            between = (np.abs(E @ E[a]) >= 0.9995) & (pen == pen[a]) & (cross * np.sign(cross[b]) > 0.12 * off[b]) & (off < 0.88 * off[b]) \
                & (np.minimum(hi, hi_) - np.maximum(lo, lo_) > 0.5 * (hi_ - lo_))
            if between.any():
                continue
            how = []
            for u, up in ((lo_, False), (hi_, True)):
                if closed(a, b, u + n[a] / 2):
                    how.append("closed")
                    continue
                both = []
                for s, o in ((a, b), (b, a)):
                    e = (S[s] - M[a]) @ E[a]
                    k = int(np.argmax(e) if up else np.argmin(e))
                    here = abs(e[k] - u) <= (slack if not dash[a] else slack + 2 * max(L[a].gap, L[b].gap))
                    if here:
                        away = -np.sign((M[o] - S[s, k]) @ np.array([-E[s, 1], E[s, 0]]))
                        both.append("turns" if away in turns[2 * s + k] else "stops")
                if "turns" in both:
                    how.append("turns")
                elif len(both) == 2:
                    how.append("stops")
                else:
                    break
            if len(how) < 2:
                continue
            if how == ["stops", "stops"]:                          # nothing but two lines: long ones, and no third at their spacing
                if hi_ - lo_ < 3 * off[b]:
                    continue
                va = np.abs(cross - cross[b])
                row = (np.abs(E @ E[a]) >= 0.9995) & (np.minimum(hi, hi_) - np.maximum(lo, lo_) > 0.6 * (hi_ - lo_)) \
                    & ((np.abs(off - off[b]) <= 0.35 * off[b]) & (cross * cross[b] < 0) | (np.abs(va - off[b]) <= 0.35 * off[b]) & (cross * np.sign(cross[b]) > off[b]))
                if row.any():
                    continue
            q, w = M[a] + E[a] * lo_, M[a] + E[a] * hi_
            N = np.array([-E[a, 1], E[a, 0]]) * cross[b]
            out.append(np.array([q, w, w + N, q + N, q]))
            width.append(float(off[b]))
            ends.append((a, int(b), q, w))
            sure.append(how == ["closed", "closed"])
    keep = _narrowest(width, ends, S, sure) if out else []
    return _corners([out[i] for i in keep], slack)


def _corners(got: Sequence[np.ndarray], slack: float) -> List[np.ndarray]:
    """The bands, each with the corners where it meets another: the ground two walls have in common goes with the longer one."""
    from shapely import STRtree, polygons, unary_union
    if len(got) < 2:
        return list(got)
    P = np.array([p[:4] for p in got])                             # (corners 0 and 1 on one face, 2 and 3 on the other)
    e = P[:, 1] - P[:, 0]
    e = e / np.hypot(*e.T)[:, None]
    w = np.hypot(*(P[:, 3] - P[:, 0]).T)
    g = polygons(P)
    more: Dict[int, list] = defaultdict(list)
    a, b = STRtree(g).query(g, predicate="dwithin", distance=float(w.max()) * 1.5 + slack)
    for i, j in zip(a.tolist(), b.tolist()):
        turn = abs(e[i, 0] * e[j, 1] - e[i, 1] * e[j, 0])
        if i >= j or turn < 0.26:
            continue
        long_ = []
        for k, o in ((i, j), (j, i)):
            d = e[k] * (1.1 * w[o] / turn + slack)
            long_.append(polygons([P[k, 0] - d, P[k, 1] + d, P[k, 2] + d, P[k, 3] - d]))
        c = long_[0].intersection(long_[1])
        if c.geom_type == "Polygon" and c.area > 0 and c.distance(g[i]) <= slack and c.distance(g[j]) <= slack:
            k = i if math.dist(P[i, 0], P[i, 1]) >= math.dist(P[j, 0], P[j, 1]) else j
            more[k].append(c.buffer(0.3, join_style="mitre"))
    out = []
    for k, q in enumerate(got):
        u = unary_union([g[k], *more[k]]) if k in more else None
        out.append(np.asarray(u.exterior.coords) if u is not None and u.geom_type == "Polygon" else q)
    return out


def bows(marks, least: float, most: float) -> List[np.ndarray]:
    """The same for two curved faces: one stays at one distance from the other all along."""
    from shapely import LineString, STRtree, points, shortest_line, get_coordinates
    from shapely import distance as far
    c = [m for m in marks if m.curved and not m.closed and not m.fill and m.len >= 2 * least]
    if len(c) < 2:
        return []
    G = [LineString(m.p) for m in c]
    out = []
    i, j = STRtree(G).query(G, predicate="dwithin", distance=most)
    for a, b in zip(i.tolist(), j.tolist()):
        if a == b or c[a].style != c[b].style or c[a].len > c[b].len or c[a].len == c[b].len and a < b:
            continue
        q = points(np.array([G[a].interpolate(u, normalized=True).coords[0] for u in np.linspace(0.05, 0.95, 19)]))
        d = far(q, G[b])
        w = float(np.median(d))
        if 0.875 * least <= w <= most and np.abs(d - w).max() <= 0.08 * w and c[a].len >= 1.5 * w:
            on = get_coordinates(shortest_line(q, G[b])).reshape(-1, 2, 2)
            out.append(np.vstack([on[:, 0], on[::-1, 1], on[:1, 0]]))
    return out


def nested(rooms: Sequence, rings: Sequence, least: float, most: float) -> List:
    """What lies between an outline too wide for a member and the outlines inside it, where that is a wall all round: of one
    thickness, and thinner than the room it leaves."""
    from shapely import STRtree, unary_union
    if not rooms:
        return []
    tree, out = STRtree(list(rings)), []
    for g in rooms:
        inside = [rings[i] for i in tree.query(g, predicate="contains") if 0.03 * g.area < rings[i].area < 0.985 * g.area]
        if not inside:
            continue
        hole = unary_union(inside)
        if hole.area < 0.25 * g.area:
            continue
        w = g.difference(hole)
        t = 2 * w.area / max(w.length, 1e-6)                       # (a band's area is its length times its thickness)
        if 0.9 * least <= t <= most and w.buffer(-0.85 * t).is_empty and w.buffer(-0.4 * t).area > 0 and not hole.buffer(-0.5 * t).is_empty:
            out.append(w)
    return out


__all__ = ["Line", "bands", "bows", "joined", "lines", "loops", "measured", "nested", "sides", "strips"]
