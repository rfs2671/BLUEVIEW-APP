"""WHAT EACH STROKE OF A PIPE LAYER IS, decided once: a pipe seen from its end, a letter of the line's own name, a tick, or the pipe itself.

A drafter's pipe line is dashes with letters in the gaps ("--- V --- V ---"), circles for the pipes that go up, and short ticks across it. Only the
line is a pipe that runs. So here:
  * a round loop of pipe size that closes, or nearly closes, is an UPRIGHT pipe, whatever other stroke touches it;
  * strokes that stand together in a gap of a dashed line, between two dashes of that one straight line, are its LETTERS, and the line goes on
    through the gap;
  * a stroke squarely across the pipe, its middle on it and as long as the pipe's own circles are wide, is the COLLAR of a fitting: pipe, at its full width;
  * any other short stroke across a longer line, with nothing of its own at its free end, is a TICK;
  * what is left is the RUN, its dashes joined into the lines they are.
What a run crosses, how deep and how often is measured on the joined line, so a letter or a tick never makes a place, moves a depth or takes a place
away. All sizes are points on the paper."""
from __future__ import annotations

import math
from collections import defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

Pt = Tuple[float, float]
#: ends this near are one joint
END_PT = 0.6
#: a loop is a pipe seen from its end up to this across, and closes when this much of a turn is drawn
LOOP_MAX_PT, LOOP_MIN_PT, LOOP_TURN, LOOP_SIDES = 18.0, 1.0, math.radians(320), 6
#: an open loop (a pipe that turns up or down where the line meets it) is one too, once the letters are out of the way
OPEN_TURN = math.radians(200)
#: a dash is at least this long; letters stand at most this far off the line; a gap is at most this long
DASH_MIN_PT, LETTER_HALF_PT, GAP_MAX_PT = 2.0, 6.0, 40.0
#: dashes of one line: this near one straight line, this near one direction
LINE_PT, LINE_DEG = 0.6, 1.5
#: a gap without letters is a gap of the pattern when it is no longer than this and the line has another like it
BARE_GAP_PT = 9.0
TICK_PT = 6.0
#: a collar is as long as a circle of its pipe is wide, within this share; its middle is on the line, within this share of it; it stands square to it (cosine)
COLLAR_LIKE, COLLAR_MID, COLLAR_SQUARE = 0.06, 0.1, 0.1


def _circum(a: Pt, b: Pt, c: Pt) -> Optional[Tuple[float, float, float]]:
    d = 2 * (a[0] * (b[1] - c[1]) + b[0] * (c[1] - a[1]) + c[0] * (a[1] - b[1]))
    if abs(d) < 1e-9:
        return None
    s = [p[0] ** 2 + p[1] ** 2 for p in (a, b, c)]
    x = (s[0] * (b[1] - c[1]) + s[1] * (c[1] - a[1]) + s[2] * (a[1] - b[1])) / d
    y = (s[0] * (c[0] - b[0]) + s[1] * (a[0] - c[0]) + s[2] * (b[0] - a[0])) / d
    return x, y, math.hypot(a[0] - x, a[1] - y)


class _Ends:
    """Which pieces have an end near a point. The same joints are asked for again and again, so each answer is kept."""

    CELL = 0.75                                                      # a little over END_PT: what is near lies in the cell or in one beside it

    def __init__(self, pieces: Sequence[List[Pt]], ids: Sequence[int]):
        self.g: Dict[Tuple[int, int], List[Tuple[Pt, int]]] = defaultdict(list)
        self.kept: Dict[Pt, List[int]] = {}
        for i in ids:
            for q in (pieces[i][0], pieces[i][-1]):
                self.g[(math.floor(q[0] / self.CELL), math.floor(q[1] / self.CELL))].append((q, i))

    def at(self, q: Pt) -> List[int]:
        got = self.kept.get(q)
        if got is None:
            cx, cy = math.floor(q[0] / self.CELL), math.floor(q[1] / self.CELL)
            got = self.kept[q] = sorted({i for dx in (-1, 0, 1) for dy in (-1, 0, 1) for p, i in self.g.get((cx + dx, cy + dy), ()) if math.dist(q, p) <= END_PT})
        return got


class _Small:
    """The pieces that can be part of a loop, and which of them meet: worked out once for all the looks at one sheet."""

    def __init__(self, P: Sequence[List[Pt]]):
        self.ids = [i for i, p in enumerate(P) if max(math.dist(p[0], q) for q in p) <= LOOP_MAX_PT]
        ends = _Ends(P, self.ids)
        self.first = {i: ends.at(P[i][0]) for i in self.ids}
        self.last = {i: ends.at(P[i][-1]) for i in self.ids}


def _loops(P: Sequence[List[Pt]], names: Sequence[Any], skip: set = frozenset(), least: float = LOOP_TURN, small: Optional[_Small] = None) -> List[Tuple[set, Tuple[float, float, float], Any]]:
    """[(pieces, (x, y, r), layer or system)]: the round loops."""
    small = small or _Small(P)
    first, last = small.first, small.last
    dist, hypot = math.dist, math.hypot
    used: set = set()
    failed: set = set()                                            # two pieces whose circle was tried and is none: the second asks again
    out = []
    for i in _enough_sides(P, names, small, skip):
        if i in used or len(P[i]) < 2:
            continue
        tries = []
        if len(P[i]) >= 3:                                         # a curve says its circle itself
            tries.append((None, _circum(P[i][0], P[i][len(P[i]) // 2], P[i][-1] if dist(P[i][0], P[i][-1]) > 0.1 else P[i][len(P[i]) // 4])))
        else:
            for j in last[i]:
                if j != i and j not in skip and j not in used and names[j] == names[i]:
                    other = P[j][-1] if dist(P[j][0], P[i][-1]) <= END_PT else P[j][0]
                    tries.append((j, (j, i) in failed or _circum(P[i][0], P[i][-1], other)))
        for j, c in tries[:6]:
            if c is None or c is True or not LOOP_MIN_PT <= 2 * c[2] <= LOOP_MAX_PT:
                continue
            x, y, r = c
            tol = max(0.12, 0.08 * r)
            flat = max(tol, 0.16 * r)                              # how far inside the circle the middle of a straight side may lie

            def on(p):
                for q in p:
                    if not abs(hypot(q[0] - x, q[1] - y) - r) <= tol:
                        return False
                return len(p) > 2 or abs(hypot((p[0][0] + p[-1][0]) / 2 - x, (p[0][1] + p[-1][1]) / 2 - y) - r) <= flat
            got, todo, asked = set(), [i], set()
            while todo and len(got) < 200:
                k = todo.pop()
                if k in asked:
                    continue
                asked.add(k)
                if k in used or k in skip or names[k] != names[i] or not on(P[k]):
                    continue
                got.add(k)
                todo += first[k] + last[k]
            n = sum(len(P[k]) - 1 for k in got)
            if n < LOOP_SIDES:                                     # fewer sides are a box or a letter
                if j in got and len(P[j]) == 2:
                    failed.add((i, j))
                continue
            turn = 0.0
            for k in got:
                for a, b in zip(P[k], P[k][1:]):
                    v = abs(math.atan2(a[1] - y, a[0] - x) - math.atan2(b[1] - y, b[0] - x))
                    turn += min(v, 2 * math.pi - v)
            if turn >= least:
                used |= got
                out.append((got, c, names[i]))
                break
    return out


def _enough_sides(P: Sequence[List[Pt]], names: Sequence[Any], small: _Small, skip: set) -> List[int]:
    """The small pieces that hang together with LOOP_SIDES sides or more: no fewer are a loop, and most letters and dashes are out at once."""
    group: Dict[int, int] = {}
    sides: List[int] = []
    for i in small.ids:
        if i in group or i in skip:
            continue
        n, todo, name, g = 0, [i], names[i], len(sides)
        group[i] = g
        while todo:
            k = todo.pop()
            n += len(P[k]) - 1
            for j in small.first[k] + small.last[k]:
                if j not in group and j not in skip and names[j] == name:
                    group[j] = g
                    todo.append(j)
        sides.append(n)
    return [i for i in small.ids if i in group and sides[group[i]] >= LOOP_SIDES]


def _straight(p: List[Pt]) -> bool:
    return len(p) == 2


def split(segs: Sequence[Sequence[Any]], curves: Sequence[Sequence[Any]]) -> List[Dict[str, Any]]:
    """[{"what": "straight" | "curved" | "upright" | "collar", "index", "points", "name"}]: the pipes of one sheet. `segs` [x1, y1, x2, y2, name], `curves`
    [[points], name]; the pieces of two names are never joined. "upright" carries its circle's outline; a "straight" of several dashes the dashes
    themselves as "dashes". Letters and ticks are not in it."""
    P: List[List[Pt]] = [[(float(s[0]), float(s[1])), (float(s[2]), float(s[3]))] for s in segs] + [[(float(q[0]), float(q[1])) for q in c[0]] for c in curves]
    names = [s[4] if len(s) > 4 else None for s in segs] + [c[1] if len(c) > 1 else None for c in curves]
    n_s = len(segs)
    out: List[Dict[str, Any]] = []
    gone: set = set()

    def uprights(found):
        for got, (x, y, r), nm in found:
            gone.update(got)
            k = 24
            out.append({"what": "upright", "index": min(got), "name": nm, "circle": (x, y, r),
                        "points": [(x + r * math.cos(2 * math.pi * i / k), y + r * math.sin(2 * math.pi * i / k)) for i in range(k + 1)]})
    small = _Small(P)
    found = _loops(P, names, small=small)
    loops = {i: n for n, (got, (_x, _y, r), _nm) in enumerate(found) if r <= LETTER_HALF_PT for i in got}      # an O among other letters is a letter
    uprights([v for v in found if not v[0] & set(loops)])
    # an open circle shows the width of the pipes too; a sheet draws all its pipes with one set of symbols
    seen = [c for _got, c, _nm in found] + [c for _got, c, _nm in _loops(P, names, gone | set(loops), OPEN_TURN, small)]
    collars = _collars(P[:n_s], names, seen, gone | set(loops))
    gone |= collars
    out += [{"what": "collar", "index": i, "name": names[i], "points": P[i]} for i in sorted(collars)]
    lines = [i for i in range(n_s) if i not in gone and i not in loops and math.dist(P[i][0], P[i][1]) >= DASH_MIN_PT]
    chains, letters = _join(P, names, lines, gone, loops)
    uprights([v for v in found if v[0] & set(loops) and not v[0] & letters])
    gone |= letters
    inside = {i for c in chains for i in c["of"]}
    uprights(_loops(P, names, gone | inside, OPEN_TURN, small))
    runs = [dict(c, what="straight", index=min(c["of"]), **({"dashes": [P[i] for i in c["of"]]} if len(c["of"]) > 1 else {})) for c in chains]
    runs += [{"what": "straight" if i < n_s else "curved", "index": i if i < n_s else i - n_s, "points": P[i], "name": names[i], "of": [i]}
             for i in range(len(P)) if i not in gone and i not in inside]
    ticks = _ticks(runs)
    if ticks:                                                        # a collar in a gap of the dashes stands on the joined line only
        lined = [n for n, r in enumerate(runs) if r["what"] == "straight"]
        for m in _collars([runs[n]["points"] for n in lined], [runs[n]["name"] for n in lined], seen, set()):
            if lined[m] in ticks:
                ticks.discard(lined[m])
                runs[lined[m]]["what"] = "collar"
    out += [r for n, r in enumerate(runs) if n not in ticks]
    return [{k: v for k, v in r.items() if k != "of"} for r in out]


def _collars(P: Sequence[List[Pt]], names: Sequence[Any], circles: Sequence[Tuple[float, float, float]], skip: set) -> set:
    """The strokes that are the collar of a fitting. The pipe has to go on at both sides of its middle, in one stroke or in two that meet there, or to
    come to its middle from a circle of the pipe or in a stroke much longer than the collar: the bar of a letter does neither."""
    import numpy as np
    wide = sorted({round(2 * r, 1) for _x, _y, r in circles})
    some = [i for i in range(len(P)) if i not in skip and any(abs(math.dist(*P[i]) - w) <= COLLAR_LIKE * w for w in wide)]
    if not some:
        return set()
    long_ = np.array([i for i in range(len(P)) if i not in skip and math.dist(*P[i]) > 0.1])
    A, B = np.array([P[i][0] for i in long_], float), np.array([P[i][1] for i in long_], float)
    lo, hi = np.minimum(A, B) - END_PT, np.maximum(A, B) + END_PT
    out = set()
    for i in some:
        (ax, ay), (bx, by) = P[i]
        L = math.dist(*P[i])
        mx, my, ux, uy = (ax + bx) / 2, (ay + by) / 2, (bx - ax) / L, (by - ay) / L
        off = max(COLLAR_MID * L, 0.2)
        sides, circle = set(), False
        for k in np.nonzero((lo[:, 0] <= mx) & (hi[:, 0] >= mx) & (lo[:, 1] <= my) & (hi[:, 1] >= my))[0].tolist():
            j = int(long_[k])
            if j == i or names[j] != names[i] or _near((mx, my), *P[j]) > off:
                continue
            M = math.dist(*P[j])
            if abs(ux * (P[j][1][0] - P[j][0][0]) + uy * (P[j][1][1] - P[j][0][1])) > COLLAR_SQUARE * M:
                continue
            away = [-(q[0] - mx) * uy + (q[1] - my) * ux for q in P[j]]
            sides |= {v > 0 for v in away if abs(v) > END_PT}
            circle = circle or M >= 1.5 * L or any(abs(math.dist(q, (x, y)) - r) <= END_PT or math.dist(q, (x, y)) <= END_PT for q in P[j] for x, y, r in circles)
        if len(sides) == 2 or sides and circle:
            out.add(i)
    return out


def _join(P, names, lines: Sequence[int], gone: set, loops: Dict[int, int]) -> Tuple[List[dict], set]:
    """The dashes joined into the lines they are, and the strokes that are letters in the gaps."""
    by: Dict[Tuple, List[Tuple[float, float, int, float, Tuple[float, float]]]] = defaultdict(list)
    for i in lines:
        (ax, ay), (bx, by_) = P[i]
        L = math.dist(P[i][0], P[i][1])
        ux, uy = (bx - ax) / L, (by_ - ay) / L
        if ux < -1e-9 or (abs(ux) <= 1e-9 and uy < 0):
            ux, uy = -ux, -uy
        ang = math.degrees(math.atan2(uy, ux)) % 180.0
        by[(names[i], round(ang / LINE_DEG) % round(180 / LINE_DEG))].append((ax, ay, i, L, (ux, uy)))
    cell = 6.0
    grid: Dict[Tuple[int, int], List[int]] = defaultdict(list)
    for i, p in enumerate(P):
        if i not in gone and max(math.dist(p[0], q) for q in p) <= 2.5 * LETTER_HALF_PT:
            grid[(math.floor(p[0][0] / cell), math.floor(p[0][1] / cell))].append(i)
    chains, letters = [], set()
    for (nm, _a), items in by.items():
        rows: Dict[int, List[Tuple[float, float, int]]] = defaultdict(list)
        u = items[0][4]                                              # one direction for the bin: its pieces are within LINE_DEG of it
        lanes = sorted((-u[1] * (P[i][0][0] + P[i][1][0]) / 2 + u[0] * (P[i][0][1] + P[i][1][1]) / 2, i) for *_q, i, _L, _u in [(a, b, i, L, v) for a, b, i, L, v in items])
        lane, last = -1, None
        for off, i in lanes:
            if last is None or off - last > LINE_PT:
                lane += 1
            last = off
            t = sorted(u[0] * q[0] + u[1] * q[1] for q in P[i])
            rows[lane].append((t[0], t[1], i))
        for row in rows.values():
            row.sort()
            row, known = _without_bars(P, names, grid, row, nm, gone, loops)
            for v in known.values():
                letters.update(v)
            gaps = [b[0] - a[1] for a, b in zip(row, row[1:])]
            cur = None
            for k, (t0, t1, i) in enumerate(row):
                if cur is not None:
                    g = t0 - cur["t1"]
                    text = known.get((cur["last"], i))
                    if g > GAP_MAX_PT and not text:                  # (a bare gap is shorter still: BARE_GAP_PT)
                        chains.append(cur)
                        cur = {"t0": t0, "t1": t1, "last": i, "len": t1 - t0, "of": [i], "name": nm, "u": u, "word": 0.0}
                        continue
                    a, b = _ends_at(P, cur["last"], i)
                    text = text or (_in_gap(P, names, grid, a, b, nm, gone | {i, cur["last"]}, loops) if END_PT < g <= GAP_MAX_PT else [])
                    true_line = abs(-u[1] * (b[0] - a[0]) + u[0] * (b[1] - a[1])) <= LINE_PT + 0.02 * max(g, 0.0)
                    if true_line and (g <= END_PT or text or (g <= BARE_GAP_PT and g <= 1.5 * max(t1 - t0, cur["len"])
                                                                 and any(m != k - 1 and v > END_PT and abs(v - g) <= 0.35 * max(v, g) for m, v in enumerate(gaps)))):
                        letters.update(text)
                        cur["word"] = max(cur["word"], g if text else 0.0)
                        cur.update(t1=max(cur["t1"], t1), last=i if t1 >= cur["t1"] else cur["last"], len=max(cur["len"], t1 - t0))
                        cur["of"].append(i)
                        continue
                    chains.append(cur)
                cur = {"t0": t0, "t1": t1, "last": i, "len": t1 - t0, "of": [i], "name": nm, "u": u, "word": 0.0}
            if cur is not None:
                chains.append(cur)
    out = []
    for c in chains:
        c["of"] = [i for i in c["of"] if i not in letters]
        if not c["of"]:
            continue
        ends = [q for i in c["of"] for q in P[i]]
        t = lambda q: c["u"][0] * q[0] + c["u"][1] * q[1]            # noqa: E731
        lo, hi = min(ends, key=t), max(ends, key=t)
        out.append({"of": c["of"], "name": c["name"], "points": [lo, hi]})
        if c["word"]:                                                # the line may begin or end with its name
            for a, w in ((lo, -c["word"]), (hi, c["word"])):
                letters.update(_in_gap(P, names, grid, a, (a[0] + w * c["u"][0], a[1] + w * c["u"][1]), c["name"], gone | letters | set(c["of"]), loops))
    out = [dict(c, of=[i for i in c["of"] if i not in letters]) for c in out if any(i not in letters for i in c["of"])]
    return out, letters


def _without_bars(P, names, grid, row: list, nm: Any, gone: set, loops: Dict[int, int]) -> Tuple[list, Dict[Tuple[int, int], List[int]]]:
    """The dashes of one straight line without the bars of the letters that stand in it (the middle bar of an S lies on the line itself), and the
    letters of each gap found that way, by its two dashes."""
    if len(row) < 3:                                                 # no dash stands between two others
        return row, {}
    touches = lambda i: any(j != i and j not in gone and names[j] == nm and min(_near(p, a, b) for p in P[i] for a, b in zip(P[j], P[j][1:] or P[j])) <= 0.2      # noqa: E731
                            for j in _near_grid(grid, P[i]))
    bar = {i for t0, t1, i in row if t1 - t0 <= LETTER_HALF_PT and touches(i)}
    found: Dict[Tuple[int, int], List[int]] = {}
    drop: set = set()
    hard = [k for k, (_a, _b, i) in enumerate(row) if i not in bar]
    for h, k in zip(hard, hard[1:]):
        if k - h > 1 and row[k][0] - row[h][1] <= GAP_MAX_PT:
            i, j = row[h][2], row[k][2]
            text = _in_gap(P, names, grid, *_ends_at(P, i, j), nm, gone | {i, j}, loops)
            if text:
                found[(i, j)] = text
                drop |= {row[m][2] for m in range(h + 1, k)}
    return [r for r in row if r[2] not in drop], found


def _near_grid(grid, p: List[Pt]) -> List[int]:
    """The small strokes that begin within 15 pt of a stroke."""
    x0, x1, y0, y1 = min(q[0] for q in p), max(q[0] for q in p), min(q[1] for q in p), max(q[1] for q in p)
    m = 2.5 * LETTER_HALF_PT
    return [i for cx in range(math.floor((x0 - m) / 6.0), math.floor((x1 + m) / 6.0) + 1) for cy in range(math.floor((y0 - m) / 6.0), math.floor((y1 + m) / 6.0) + 1)
            for i in grid.get((cx, cy), ())]


def _ends_at(P, i: int, j: int) -> Tuple[Pt, Pt]:
    """The two nearest ends of two dashes."""
    return min(((a, b) for a in (P[i][0], P[i][-1]) for b in (P[j][0], P[j][-1])), key=lambda v: math.dist(*v))


def _in_gap(P, names, grid, a: Pt, b: Pt, nm: Any, skip: set, loops: Dict[int, int]) -> List[int]:
    """The strokes that stand wholly in the gap between two dashes, on both sides of the line or on it: the letters of its name. [] when what is there
    goes on out of the gap (a fitting, a branch)."""
    g = math.dist(a, b)
    if g <= END_PT:                                                  # the two dashes meet: there is no gap
        return []
    ux, uy = (b[0] - a[0]) / g, (b[1] - a[1]) / g
    cell = 6.0
    xs, ys = sorted((a[0], b[0])), sorted((a[1], b[1]))
    m = 2.5 * LETTER_HALF_PT
    ax, ay, far = a[0], a[1], g + 0.3
    got, on_line, away = [], [], []
    for cx in range(math.floor((xs[0] - m) / cell), math.floor((xs[1] + m) / cell) + 1):
        for cy in range(math.floor((ys[0] - m) / cell), math.floor((ys[1] + m) / cell) + 1):
            for i in grid.get((cx, cy), ()):
                if i in skip or names[i] != nm:
                    continue
                on = True                                            # on the line itself: a short dash of it, or the bar of a letter
                for x, y in P[i]:
                    v = -(x - ax) * uy + (y - ay) * ux
                    if not (-0.3 <= (x - ax) * ux + (y - ay) * uy <= far and -LETTER_HALF_PT <= v <= LETTER_HALF_PT):
                        away.append(i)
                        break
                    on = on and -0.3 <= v <= 0.3
                else:
                    (on_line if on else got).append(i)
    if len(got) < 2 or all(i in loops for i in got):                 # a circle by itself in the line is a pipe seen from its end
        return []
    ring = [(p[0] - a[0]) * ux + (p[1] - a[1]) * uy for i in got if i in loops for p in P[i]]
    if ring and (min(ring) <= 0.4 or max(ring) >= g - 0.4 or          # the line, or any stroke, ends on its rim: no letter
                 any(_near(p, P[i][k], P[i][k + 1]) <= END_PT for j in got + on_line if j not in loops for p in P[j] for i in got if i in loops for k in range(len(P[i]) - 1))):
        return []
    joined = [q for i in got for q in (P[i][0], P[i][-1])]
    v = [-(q[0] - a[0]) * uy + (q[1] - a[1]) * ux for q in joined]
    if max(v) < 0.5 or min(v) > -0.5 or max(v) - min(v) < 1.5:       # a letter of the line's name stands in the line, not beside it
        return []
    if any(math.dist(p, q) <= 0.2 for i in away for p in (P[i][0], P[i][-1]) for q in joined):
        return []
    return got + on_line


def _ticks(runs: Sequence[dict]) -> set:
    """Which of the runs are a short straight stroke that crosses or meets a longer line, with nothing at its free end."""
    import numpy as np
    segs = [(n, a, b) for n, r in enumerate(runs) for a, b in zip(r["points"], r["points"][1:])]
    if not segs:
        return set()
    who = np.array([n for n, *_ in segs])
    A, B = np.array([a for _n, a, _b in segs], float), np.array([b for _n, _a, b in segs], float)
    D = B - A
    m = np.hypot(D[:, 0], D[:, 1])
    lo, hi = np.minimum(A, B) - END_PT, np.maximum(A, B) + END_PT
    alone = np.array([len(runs[n]["points"]) == 2 for n in who])
    ids: Dict[Any, int] = {}
    name = np.array([ids.setdefault(runs[n]["name"], len(ids)) for n in who])
    out = set()
    for n, r in enumerate(runs):
        p = r["points"]
        if r["what"] != "straight" or len(p) != 2 or not 0 < math.dist(p[0], p[1]) <= TICK_PT:
            continue
        L = math.dist(p[0], p[1])
        x0, x1 = sorted((p[0][0], p[1][0]))
        y0, y1 = sorted((p[0][1], p[1][1]))
        met, crossed = [False, False], False
        for k in np.nonzero((lo[:, 0] <= x1) & (hi[:, 0] >= x0) & (lo[:, 1] <= y1) & (hi[:, 1] >= y0) & (who != n) & (name == ids[r["name"]]) & (m > 0))[0].tolist():
            a, b, M = segs[k][1], segs[k][2], float(m[k])
            hit = [_near(p[0], a, b) <= END_PT, _near(p[1], a, b) <= END_PT]
            if alone[k] and M >= 1.5 * L and abs((p[1][0] - p[0][0]) * (b[0] - a[0]) + (p[1][1] - p[0][1]) * (b[1] - a[1])) <= 0.72 * L * M:
                side = [(b[0] - a[0]) * (q[1] - a[1]) - (b[1] - a[1]) * (q[0] - a[0]) for q in p]
                along = [((q[0] - a[0]) * (b[0] - a[0]) + (q[1] - a[1]) * (b[1] - a[1])) / M for q in p]
                at_end = min(min(along), M - max(along)) < 1.0      # at the end of the line it may be its elbow
                through = side[0] * side[1] < 0 and not any(hit)
                if through or (any(hit) and not at_end):
                    crossed = True
                    continue
            met = [met[0] or hit[0], met[1] or hit[1]]
        if crossed and not any(met):
            out.add(n)
    return out


def _near(p: Pt, a: Pt, b: Pt) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    m = dx * dx + dy * dy
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / m)) if m else 0.0
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)
