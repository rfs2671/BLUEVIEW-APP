"""Invented building sheets with a known truth, for the tests that lay one sheet over another: rooms by recursive division, doors,
fixtures, a concrete core, columns, windows, dimension strings, grid bubbles. Everything is generated from a seed, in building
inches (y down); Paper turns it into points on a sheet. No drawing of any project is in here."""
import math

import numpy as np

from lib import plan_align as AL, plan_sheet as PS, plan_stacks as SK, plan_structural as ST

PPI = {"1/16": .375, "3/32": .5625, "1/8": .75, "3/16": 1.125, "1/4": 1.5, "5/16": 1.875, "3/8": 2.25}
rng = np.random.default_rng

def rect(q):
    a, b, c, d = q
    return [(a, b, c, b), (c, b, c, d), (c, d, a, d), (a, d, a, b)]
def rects(Q): return [s for q in Q for s in rect(q)]
def move(S, dx, dy=0.): return [(a + dx, b + dy, c + dx, d + dy) for a, b, c, d in S]
def flip(S, W):  return [(W - c, b, W - a, d) for a, b, c, d in S]           # opposite hand about x = W/2 (rects or axis lines)
def flipy(S, D): return [(a, D - d, c, D - b) for a, b, c, d in S]
def clip(S, x0, y0, x1, y1):
    out = []
    for a, b, c, d in S:
        p, q, r, s = max(min(a, c), x0), max(min(b, d), y0), min(max(a, c), x1), min(max(b, d), y1)
        if r >= p and s >= q and (r - p) + (s - q) >= 2: out.append((p, q, r, s))
    return out

class Plan:
    """walls [(rect)], conc [(rect)] concrete walls, cols [(rect)], lines [(seg)] fixtures, treads, glass."""
    def __init__(s, W, D):
        s.W, s.D = float(W), float(D); s.walls, s.conc, s.cols, s.lines, s.stair, s.xg, s.yg = [], [], [], [], [], [], []
        s.ext = []
    def arch(s): return rects(s.ext + s.walls + s.conc + s.cols) + s.lines + s.stair
    def bodies(s): return s.ext + s.walls + s.conc, s.cols
    def copy(s):
        p = Plan(s.W, s.D)
        for k in ("walls", "conc", "cols", "lines", "stair", "xg", "yg", "ext"): setattr(p, k, list(getattr(s, k)))
        return p
    def map(s, f):
        p = s.copy()
        for k in ("walls", "conc", "cols", "lines", "stair", "ext"): setattr(p, k, f(getattr(s, k)))
        return p

def rooms(P, r, x0, y0, x1, y1, least=95, t=5.0, fix=.75):
    """recursive division of a flat into rooms, a door gap in every wall, fixtures along walls"""
    w, h = x1 - x0, y1 - y0
    if max(w, h) < 2 * least + t or (w * h < 40000 and r.random() < .5):
        if r.random() < fix and min(w, h) > 70:
            kind = r.integers(4)
            fx, fy = (x0 + 1, x1 - 31)[int(r.integers(2))], (y0 + 1, y1 - 61)[int(r.integers(2))]
            if kind == 0: P.lines += rect((fx, fy, fx + 30, fy + 60)) + rect((fx + 3, fy + 3, fx + 27, fy + 57))        # tub
            elif kind == 1: P.lines += rect((fx, fy, fx + 24, fy + 60)) + rect((fx + 3, fy + 20, fx + 21, fy + 44))      # counter with sink
            elif kind == 2: P.lines += rect((fx, fy, fx + 20, fy + 8)) + rect((fx + 3, fy + 8, fx + 17, fy + 27))        # toilet
            else: P.lines += rect((fx, fy, fx + 25, fy + 50)) + [(fx, fy + 25, fx + 25, fy + 25)]                      # closet
        return
    if w >= h:
        c = float(np.round(r.uniform(x0 + least, x1 - least))) if w > 2 * least else (x0 + x1) / 2
        g = float(r.uniform(y0 + 4, max(y1 - 40, y0 + 5)))
        P.walls += [q for q in ((c, y0, c + t, g), (c, g + 34, c + t, y1)) if q[3] - q[1] > 6]
        P.lines.append((c, g, c - 34, g)); rooms(P, r, x0, y0, c, y1, least, t, fix); rooms(P, r, c + t, y0, x1, y1, least, t, fix)
    else:
        c = float(np.round(r.uniform(y0 + least, y1 - least))) if h > 2 * least else (y0 + y1) / 2
        g = float(r.uniform(x0 + 4, max(x1 - 40, x0 + 5)))
        P.walls += [q for q in ((x0, c, g, c + t), (g + 34, c, x1, c + t)) if q[2] - q[0] > 6]
        P.lines.append((g, c, g, c - 34)); rooms(P, r, x0, y0, x1, c, least, t, fix); rooms(P, r, x0, c + t, x1, y1, least, t, fix)

def shell(P, r, t=12., win=60., step=130.):
    W, D = P.W, P.D
    for horiz, L, F in ((1, W, D), (0, D, W)):
        n = max(int(L // step), 1); s = L / n
        for lo in (0., F - t):
            p = 0. if horiz else t
            for i in range(n):
                a = i * s + (s - win) / 2; b = a + win
                P.ext.append((p, lo, a, lo + t) if horiz else (lo, p, lo + t, a))
                P.lines += [(a, lo + 5, b, lo + 5), (a, lo + 8, b, lo + 8)] if horiz else [(lo + 5, a, lo + 5, b), (lo + 8, a, lo + 8, b)]
                p = b
            e = L if horiz else L - t
            P.ext.append((p, lo, e, lo + t) if horiz else (lo, p, lo + t, e))

def stair(x, y, w, h, tread=11., t=10., n=None, start=36.):
    """(concrete walls, tread lines) of a two-flight stair in a shaft w x h (runs along x), a door gap in the south wall"""
    walls = [(x, y, x + w, y + t), (x, y + t, x + t, y + h), (x + w - t, y + t, x + w, y + h), (x + t, y + h - t, x + w - t - 42, y + h)]
    n = n or int((w - 2 * t - start - 36) // tread); L = []; m = y + h / 2
    for i in range(n + 1):
        a = x + t + start + i * tread; L += [(a, y + t, a, m - 3), (a, m + 3, a, y + h - t)]
    a = x + t + start; L += [(a, m - 3, a + n * tread, m - 3), (a, m + 3, a + n * tread, m + 3)]
    return walls, L
def lift(x, y, w, h, t=10.):
    return [(x, y, x + w, y + t), (x, y + t, x + t, y + h), (x + w - t, y + t, x + w, y + h)], rect((x + t + 5, y + t + 5, x + w - t - 5, y + h - 8)) + [(x + t, y + h - 2, x + w - t, y + h - 2)]

def grid_cols(P, xs, ys, cw, cd, avoid=()):
    P.xg, P.yg = [float(v) for v in xs], [float(v) for v in ys]
    P.cols = [(x - cw / 2, y - cd / 2, x + cw / 2, y + cd / 2) for x in P.xg for y in P.yg
              if not any(a - cw < x < c + cw and b - cd < y < d + cd for a, b, c, d in avoid)]

def tower(seed, flat_seed, nx=6, ny=4, xs=None, ys=None, core=None, size=None, flats=4, fix=.75):
    """a concrete-frame apartment floor. `seed` fixes grid, outline and core; `flat_seed` the flats."""
    r = rng(seed)
    xs = np.cumsum(np.r_[22, r.integers(170, 265, nx - 1)]).astype(float) if xs is None else np.asarray(xs, float)
    ys = np.cumsum(np.r_[22, r.integers(150, 230, ny - 1)]).astype(float) if ys is None else np.asarray(ys, float)
    P = Plan(xs[-1] + 22, ys[-1] + 22); size = size or [(12, 24), (14, 28), (16, 16), (20, 14), (12, 30)][int(r.integers(5))]
    cx, cy = core or (float(np.round(r.uniform(.3, .5) * P.W)), float(np.round(r.uniform(.3, .45) * P.D)))
    sw, sh = float(r.integers(200, 260)), float(r.integers(98, 116)); lw = float(r.integers(80, 100))
    shell(P, r); a, L = stair(cx, cy, sw, sh); b, M = lift(cx + sw, cy, lw, sh)
    P.conc = a + b; P.stair = L; P.core = [(cx, cy, cx + sw + lw, cy + sh)]; P.lines += M
    grid_cols(P, xs, ys, *size, avoid=P.core)
    q = rng(flat_seed)
    cuts = np.linspace(12, P.W - 12, flats // 2 + 1)
    for u, v in zip(cuts[:-1], cuts[1:]):
        for y0, y1 in ((12, cy - 30), (cy + sh + 30, P.D - 12)):
            if y1 - y0 > 110: rooms(P, q, float(u) + (3 if u > 12 else 0), float(y0), float(v) - 3, float(y1), fix=fix)
    for u in cuts[1:-1]: P.walls += [(float(u) - 3, 12., float(u) + 3, cy - 30), (float(u) - 3, cy + sh + 30, float(u) + 3, P.D - 12)]
    P.walls += [(12., cy - 30, P.W - 12, cy - 25), (12., cy + sh + 25, P.W - 12, cy + sh + 30)]        # corridor
    return P

def revise(P, seed, share, box=None, by=(-14, -9, -6, 6, 9, 14)):
    """a share of the partitions (inside `box`) moved across themselves"""
    r = rng(seed); p = P.copy(); p.walls = []
    for a, b, c, d in P.walls:
        inb = box is None or (a >= box[0] - 1 and c <= box[2] + 1 and b >= box[1] - 1 and d <= box[3] + 1)
        if inb and r.random() < share:
            m = float(r.choice(by)); a, b, c, d = (a, b + m, c, d + m) if c - a > d - b else (a + m, b, c + m, d)
        p.walls.append((a, b, c, d))
    return p

def underlay(P, seed, keep=.93, pipes=24, box=None):
    """a plumbing sheet: the architect's plan screened, with pipes"""
    r = rng(seed); S = [q for q in P.arch() if r.random() < keep]
    x0, y0, x1, y1 = box or (0, 0, P.W, P.D)
    for _ in range(pipes):
        x, y = float(r.uniform(x0 + 14, max(x1 - 190, x0 + 15))), float(r.uniform(y0 + 14, max(y1 - 190, y0 + 15))); u, v = r.uniform(24, 170, 2)
        S += [(x, y, x + u, y), (x + u, y, x + u, y + v)]
    return S

def framing(P, seed, off=0., bars=45, beams=True, stairs=False, openings=2):
    """an engineer's sheet: slab edge, columns, concrete walls, beam lines, bars, openings"""
    r = rng(seed); S = rect((-off, -off, P.W + off, P.D + off)) + rects(P.conc + P.cols)
    if beams:
        for y in P.yg[1:-1]: S += [(P.xg[0], y - 7, P.xg[-1], y - 7), (P.xg[0], y + 7, P.xg[-1], y + 7)]
    for _ in range(bars):
        x, y = float(r.uniform(6, P.W - 205)), float(r.uniform(6, P.D - 205)); L = float(r.uniform(60, 190))
        S += [(x, y, x + L, y), (x, y, x, y + 5), (x + L, y, x + L, y + 5)] if r.random() < .5 else [(x, y, x, y + L), (x, y, x + 5, y), (x, y + L, x + 5, y + L)]
    for _ in range(openings):
        x, y = float(r.uniform(30, P.W - 80)), float(r.uniform(30, P.D - 80)); S += rect((x, y, x + float(r.integers(14, 40)), y + float(r.integers(14, 40))))
    return S + (P.stair if stairs else [])

def turn(p, rot):
    x, y = p[:, 0], p[:, 1]
    return np.stack({0: (x, y), 90: (-y, x), 180: (-x, -y), 270: (y, -x)}[rot], 1)

class Paper:
    """building inches -> paper points; `sx`, `sy` plotting errors of the two directions, `skew` degrees"""
    def __init__(s, W, D, scale, at, rot=0, sx=0., sy=0., skew=0.):
        s.k = PPI[scale]; s.m = np.array([1 + sx, 1 + sy]); s.rot = rot; s.a = math.radians(skew); s.t = np.zeros(2)
        s.t = np.asarray(at, float) - s(np.array([[0, 0], [W, 0], [W, D], [0, D]], float)).min(0)
    def __call__(s, p):
        p = np.asarray(p, float).reshape(-1, 2) * s.m * s.k; c, q = math.cos(s.a), math.sin(s.a)
        return turn(np.stack([c * p[:, 0] - q * p[:, 1], q * p[:, 0] + c * p[:, 1]], 1), s.rot) + s.t
    def segs(s, S): return [tuple(v) for v in np.round(s(np.asarray(S, float).reshape(-1, 2)), 3).reshape(-1, 4)]
    def poly(s, q): return s(np.array([[q[0], q[1]], [q[2], q[1]], [q[2], q[3]], [q[0], q[3]]], float)).tolist()

def sheet(paper, S, name, known=True, grid=None):
    g = paper.segs(S); d = {"segs": g, "words": [], "page": (3456., 2592.), "name": name, "bubbles": [], "rotation": 0}
    if grid:                                  # names A.. on x lines, 1.. on y lines, a line past both edges and a bubble at the top / left
        xs, ys, W, D = grid; R = 15.
        for n, (axis, c) in enumerate([("x", c) for c in xs] + [("y", c) for c in ys]):
            a, b = ((c, -90.), (c, D + 30.)) if axis == "x" else ((-90., c), (W + 30., c))
            p, q = paper(np.array([a, b])); u = (p - q) / np.linalg.norm(p - q); o = p + u * R
            g = g + [tuple(np.round(np.r_[p, q], 3))]; d["bubbles"].append((o[0], o[1], R))
            d["words"].append(("ABCDEFGHJKLMN"[n] if axis == "x" else str(n - len(xs) + 1), o[0], o[1]))
        d["segs"] = g
    d["corners"] = PS.corners(g); d["att"] = [(q, "A-WALL") for q in g]
    if known: d["pt_per_in"] = paper.k
    return d

def error_in(rg, fa, fo, pts):
    """the farthest any of `pts` (building in) of the other sheet lands from where it is on the plan, real inches"""
    P = np.asarray(pts, float).reshape(-1, 2); k = float(rg.get("ratio") or 1.)
    M = turn(fo(P), int(rg.get("rotation") or 0)) * k - np.array([rg["dx"], rg["dy"]])
    return float(np.linalg.norm(M - fa(P), axis=1).max()) / fa.k

def elements(fo, conc, cols):
    return ([{"element": "shear_wall", "tag": None, "polygon": fo.poly(q), "attrs": {}} for q in conc]
            + [{"element": "column", "tag": None, "polygon": fo.poly(q), "attrs": {}} for q in cols])
def bodies(fa, plan):
    w, c = plan.bodies(); return {"ppi": fa.k, "walls": [fa.poly(q) for q in w], "columns": [fa.poly(q) for q in c], "why": None}

def judge(kind, A, O, els=None, bods=None):
    """(registration, used as proven, why)"""
    if kind == "P":
        rg, ok, why = SK.register_pair(A, O)
        n = AL.not_proven(rg) if ok else None
        return rg, bool(ok and not n), "; ".join(why) or str(n or rg.get("confirmation"))
    rg = dict(ST.register_pair(A, O))
    if not rg.get("usable"): return rg, False, str(rg.get("refused"))
    A = dict(A, bodies=bods)
    r2 = ST.with_wall_check(rg, ST.wall_check(els, A, rg))
    return r2, bool(r2.get("usable")), str(r2.get("refused") or r2.get("confirmation"))

def pack(K, PA, PO, seed, S=None, sa="1/4", so="1/4", truth="right", pts=None, rot=0, sx=0., sy=0., skew=0., known=(1, 1), ga=False, go=False,
         xa=(), box=None, conc=None, cols=None, **kw):
    r = rng(seed + 9)
    fa = Paper(PA.W, PA.D, sa, (260., 280.)); fo = Paper(PO.W, PO.D, so, tuple(r.uniform(180, 420, 2)), rot, sx, sy, skew)
    if S is None: S = underlay(PO, seed, **kw) if K == "P" else framing(PO, seed, **kw)
    if box: S = clip(S, *box)
    inb = lambda q: box is None or (q[0] >= box[0] and q[1] >= box[1] and q[2] <= box[2] and q[3] <= box[3])
    conc = [q for q in (PO.conc if conc is None else conc) if inb(q)]; cols = [q for q in (PO.cols if cols is None else cols) if inb(q)]
    A = sheet(fa, PA.arch() + list(xa), "A-101", known[0], (PA.xg, PA.yg, PA.W, PA.D) if ga else None)
    O = sheet(fo, S, "X-101", known[1], (PO.xg, PO.yg, PO.W, PO.D) if go else None)
    b = box or (0, 0, PO.W, PO.D)
    pts = pts or [(b[0], b[1]), (b[2], b[1]), (b[2], b[3]), (b[0], b[3])]
    return dict(kind=K, A=A, O=O, els=elements(fo, conc, cols), bods=bodies(fa, PA), fa=fa, fo=fo, pts=pts, truth=truth)

def symmetric(seed, flat_seed, extra=None, nx=7, ny=4, mirror_flats=False):
    """a floor whose grid, outline and core are the same seen in a mirror (x), flats as drawn"""
    r = rng(seed); a = r.integers(175, 255, (nx - 1) // 2).astype(float); g = np.r_[a, [float(r.integers(320, 380))] if nx % 2 == 0 else [], a[::-1]]
    xs = np.cumsum(np.r_[22, g]); b = r.integers(150, 220, (ny - 1) // 2).astype(float); m = [float(r.integers(200, 240))] if ny % 2 == 0 else []
    ys = np.cumsum(np.r_[22, b, m, b[::-1]]); P = Plan(xs[-1] + 22, ys[-1] + 22); shell(P, r)
    W, D = P.W, P.D; w, h = 200., float(np.round(ys[2] - ys[1])) - 60 if ny == 4 else 110.; h = max(h, 100.)
    y = D / 2 - h / 2; x = W / 2 - 60 - w                                  # stair | lift lobby (120) | stair, both hands
    c1, t1 = stair(x, y, w, h); c1 = [(x, y, x + w, y + 10), (x, y + 10, x + 10, y + h - 10), (x + w - 10, y + 10, x + w, y + h - 10), (x, y + h - 10, x + w, y + h)]
    P.conc = c1 + flip(c1, W); P.stair = t1 + flip(t1, W); P.core = [(x, y, W - x, y + h)]
    grid_cols(P, xs, ys, *[(14, 24), (16, 16), (12, 28)][int(r.integers(3))], avoid=P.core)
    q = rng(flat_seed); H = Plan(W, D)
    if mirror_flats:
        rooms(H, q, 12., 12., W / 2 - 4, y - 30); rooms(H, q, 12., y + h + 30, W / 2 - 4, D - 12)
        P.walls = H.walls + flip(H.walls, W); P.lines += H.lines + [(W - a, b, W - c, d) for a, b, c, d in H.lines]
    else:
        for u, v in ((12., W / 2 - 4), (W / 2 + 4, W - 12)):
            rooms(P, q, u, 12., v, y - 30); rooms(P, q, u, y + h + 30, v, D - 12)
    P.walls += [(W / 2 - 4, 12., W / 2 + 4, y - 30), (W / 2 - 4, y + h + 30, W / 2 + 4, D - 12), (12., y - 30, W - 12, y - 25), (12., y + h + 25, W - 12, y + h + 30)]
    return P

def row_houses(seed, n, w=240., D=600., revise_i=None, share=.6, end_t=12.):
    """n equal houses with 8in party walls, a stair in each"""
    P = Plan(n * w + 8, D)
    U = Plan(w, D); rooms(U, rng(seed + 1), 8., 12., w, 230.); rooms(U, rng(seed + 2), 8., 330., w, D - 12.); a, L = [], []
    U.walls += [(8., 230., 150., 235.), (60., 325., w, 330.)]
    for i in range(14): L.append((30. + i * 10.5, 250., 30. + i * 10.5, 288.))
    U.stair = L + [(30., 250., 30 + 13 * 10.5, 250.), (30., 288., 30 + 13 * 10.5, 288.)]
    for i in range(n):
        V = revise(U, seed + 50 + i, share) if revise_i is not None and i in revise_i else U
        P.walls += move(V.walls, i * w); P.lines += move(V.lines, i * w); P.stair += move(V.stair, i * w)
    P.conc = [(i * w, 0., i * w + 8., D) for i in range(n + 1)]
    for i in range(n):                      # front and rear walls between the party walls, two windows each
        for lo in (0., D - 12):
            for a, b in ((8, 40), (90, 150), (200, w)): P.ext.append((i * w + a, lo, i * w + b, lo + 12))
            for a, b in ((40, 90), (150, 200)): P.lines += [(i * w + a, lo + 5, i * w + b, lo + 5)]
    P.xg, P.yg = [i * w + 4 for i in range(n + 1)], [6., D - 6]; return P

def pavers(P, pitch, ox, oy, box):
    S = []; x = box[0] + ox
    while x < box[2]: S.append((x, box[1], x, box[3])); x += pitch
    y = box[1] + oy
    while y < box[3]: S.append((box[0], y, box[2], y)); y += pitch
    return S

def dims(P, off):
    """dimension strings outside the building on all four sides, a witness tick at every grid line"""
    S = [(P.xg[0], -off, P.xg[-1], -off), (-off, P.yg[0], -off, P.yg[-1]), (P.xg[0], P.D + off, P.xg[-1], P.D + off), (P.W + off, P.yg[0], P.W + off, P.yg[-1])]
    return S + [(x, -off - 5, x, -off + 5) for x in P.xg] + [(-off - 5, y, -off + 5, y) for y in P.yg]
