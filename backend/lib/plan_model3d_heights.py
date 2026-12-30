"""HOW HIGH THE 3D HANGS A LINE THAT THE DRAWINGS PRINT NO HEIGHT FOR.

THE RULE. Everything hangs as high as it can go under the slab over it, or under the joists where the floor is framed and their depth is printed. What comes first
in ORDER gets its place first, as the trades do it: the drains, which have to fall and cannot give way, then the ducts, the biggest first, then the sprinkler lines
and the other pipes. A line that crosses nothing is tight to the slab. One that crosses something goes under it, or stays over it where there is room: a pipe goes
under a small thing for its whole length, all others and a duct only at that place.

A DRAIN AND A DUCT that cross are worked out both ways, and the way that takes less of the ceiling is taken: the duct under the drain, or the whole drain so much
lower that the duct passes over it. `crossings` names each such place, how far under the slab it comes, and what causes it.

A DRAIN FALLS toward the riser it joins (of several, the one that the drawing marks as going down; never one marked as going up only) by the least slope of the plumbing code for its size. Its high end is as high as it can be. Where it joins no riser, or
nothing says which, it is level, all of it at one height. Where the floor is too low for the fall, the fall stops and the run is named: that is for a person.

None of this is a measured height, and no reader but the 3D looks at it. The plan position of a line is never touched: a height only adds points on the line.

Every number of the rule stands in the table below, and ORDER can be turned round without touching anything else. Feet throughout; pure."""
from __future__ import annotations

import heapq
import math
from collections import defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

Pt = Tuple[float, float]
Pt3 = Tuple[float, float, float]

# ── the table ──────────────────────────────────────────────────────────────────────────────────────────────────────────────

#: who hangs higher where two cross
ORDER = ("drain", "duct", "sprinkler", "pipe")
#: the systems that fall
DRAINS = ("sanitary", "sanitary and vent", "storm", "drain")
#: among the other pipes
PIPES = ("cold water", "hot water", "hot water return", "gas", "vent", None)
#: a slab that nobody confirmed is taken this thick (it is drawn thin, and says so)
USUAL_SLAB_FT = 8.0 / 12.0
#: air kept between a line and the slab, and between two lines, one over the other
GAP_FT = 1.0 / 12.0
#: two lines side by side do not cross while this much is between them
SIDE_FT = 0.02
#: a pipe goes under something that costs no more than this for its whole length; under something deeper, and a duct always, only where it crosses it
SMALL_DROP_FT = 0.5
#: two places closer than this are passed in one dip, and a duct goes down to a dip over this length
MERGE_FT, DUCT_RAMP_FT = 1.0, 1.0
#: what is kept free over the floor
HEADROOM_FT = 7.0
#: inches of fall for each foot: (up to this size in inches, fall). 2022 NYC Plumbing Code, table 704.1. It has no line for 7 inches.
SLOPES = ((2.5, 1.0 / 4.0), (7.99, 1.0 / 8.0), (math.inf, 1.0 / 16.0))
SLOPE_NO_SIZE = 1.0 / 4.0
#: over a roof there is no slab: lines lie between the roof and this
OVER_ROOF_FT = 1.5
#: of a duct or a sprinkler pipe that goes up through the slab, and whose lower end is not known, this much is drawn
RISER_TOP_FT = 2.0

HEIGHT = "Drawn as high as it can go under the slab. The drawings don't print its height."
HEIGHT_FRAMED = "Drawn as high as it can go under the floor's joists. The drawings don't print its height."
HEIGHT_ROOF = "Drawn just over the roof. The drawings don't print its height."
LOW = " It hangs lower than 7 ft over the floor here."
FALLS = " It falls {fall} in per foot toward its riser."
LEVEL_NONE = " Drawn level: the drawing shows no riser that it falls to."
LEVEL_MANY = " Drawn level: it joins {n} risers, and nothing says which one it falls to."
LEVEL_UP = " Drawn level: the risers it joins are marked as going up only, so where it falls to is not shown."
TOO_LONG = "too long to fall {fall} in per foot in this height"


def group(kind: str, system: Optional[str]) -> str:
    """The word of ORDER for a line."""
    return "duct" if kind == "duct_run" else "sprinkler" if kind == "sprinkler_run" else "drain" if system in DRAINS else "pipe"


def slope(system: Optional[str], inches: Optional[float]) -> Tuple[float, str]:
    """(inches of fall a foot, where that comes from) of a drain."""
    fall = next(f for most, f in SLOPES if inches <= most) if inches else SLOPE_NO_SIZE
    return fall, "assumed as for drains" if system == "storm" else f"size {inches:g} in" if inches else "size not printed"


def same_water(a: Optional[str], b: Optional[str]) -> bool:
    """Whether a drain of the one system may run into a riser of the other; an unknown one may be either."""
    return a is None or b is None or a == b or a in DRAINS and b in DRAINS and (a == "storm") == (b == "storm")


def target(system: str, risers: Sequence[Tuple[float, float, float, Optional[str], Dict[Optional[str], bool]]]) -> Tuple[Optional[tuple], Optional[str]]:
    """(the riser a drain falls to, None), or (None, the words for why that is not known). `risers`: the ones it joins; the last field is what the notes beside a
    riser say: {system of the note's line (None where it names none): whether that pipe goes down}."""
    if not risers:
        return None, LEVEL_NONE
    says = [[v for k, v in r[4].items() if same_water(k, system)] for r in risers]
    down = [r for r, v in zip(risers, says) if any(v)] or [r for r, v in zip(risers, says) if not v]
    if not down:
        return None, LEVEL_UP
    return (down[0], None) if len(down) == 1 else (None, LEVEL_MANY.format(n=len(down)))


def underside(li: Dict[str, Any], level: str, slab_ft: Optional[float]) -> float:
    """The height under which everything of a floor hangs. `slab_ft`: how thick the slab over it is, when a person confirmed it."""
    return li["bottom"] + OVER_ROOF_FT if is_roof(level) else li["top"] - (slab_ft or USUAL_SLAB_FT)


def is_roof(level: str) -> bool:
    return "ROOF" in level or "BULKHEAD" in level


def fraction(v: float) -> str:
    return {0.25: "1/4", 0.125: "1/8", 0.0625: "1/16"}.get(v, f"{v:g}")


# ── what is in the way ─────────────────────────────────────────────────────────────────────────────────────────────────────

class _Way:
    """What already hangs on a floor: upright blocks over convex outlines, each with a height that may fall from one end to the other."""
    CELL = 4.0

    def __init__(self):
        self.blocks: List[tuple] = []
        self.owner: Any = None                          # whose blocks are being put in
        self.at: Dict[Tuple[int, int], List[int]] = defaultdict(list)

    def _cells(self, x0, y0, x1, y1):
        s = self.CELL
        return ((i, j) for i in range(int(x0 // s), int(x1 // s) + 1) for j in range(int(y0 // s), int(y1 // s) + 1))

    def _put(self, planes, box, a, b, za, zb, half):
        n = len(self.blocks)
        self.blocks.append((planes, a, b, za, zb, half, self.owner))
        for c in self._cells(*box):
            self.at[c].append(n)

    def outline(self, poly: Sequence[Pt], lo: float, hi: float):
        """A beam: a convex outline from `lo` to `hi`."""
        turn = 1.0 if sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(poly, list(poly[1:]) + [poly[0]])) > 0 else -1.0
        planes = []
        for p, q in zip(poly, list(poly[1:]) + [poly[0]]):
            d = math.dist(p, q)
            if d > 1e-6:
                n = (turn * (q[1] - p[1]) / d, -turn * (q[0] - p[0]) / d)
                planes.append((n[0], n[1], n[0] * p[0] + n[1] * p[1]))
        xs, ys = [p[0] for p in poly], [p[1] for p in poly]
        self._put(planes, (min(xs), min(ys), max(xs), max(ys)), poly[0], poly[0], (lo + hi) / 2, (lo + hi) / 2, (hi - lo) / 2)

    def line(self, pts: Sequence[Pt3], half_wide: float, half_high: float):
        for a, b in zip(pts, pts[1:]):
            d = math.dist(a[:2], b[:2])
            w = half_wide
            u = ((b[0] - a[0]) / d, (b[1] - a[1]) / d) if d > 1e-6 else (1.0, 0.0)
            planes = [(u[0], u[1], u[0] * b[0] + u[1] * b[1] + w), (-u[0], -u[1], -(u[0] * a[0] + u[1] * a[1]) + w),
                      (-u[1], u[0], -u[1] * a[0] + u[0] * a[1] + w), (u[1], -u[0], u[1] * a[0] - u[0] * a[1] + w)]
            box = (min(a[0], b[0]) - w, min(a[1], b[1]) - w, max(a[0], b[0]) + w, max(a[1], b[1]) + w)
            if d > 1e-6:
                self._put(planes, box, a[:2], b[:2], a[2], b[2], half_high)
            else:                                       # a piece that goes straight down
                self._put(planes, box, a[:2], a[:2], (a[2] + b[2]) / 2, (a[2] + b[2]) / 2, half_high + abs(a[2] - b[2]) / 2)

    def across(self, a: Pt, b: Pt, half_wide: float) -> List[Tuple[float, float, float, float, Any]]:
        """[(from, to, lowest, highest, whose)] of what a piece of line of this width meets, from and to in feet along it."""
        d = math.dist(a, b)
        if d < 1e-9:
            return []
        w, out = half_wide + SIDE_FT, []
        near = {n for c in self._cells(min(a[0], b[0]) - w, min(a[1], b[1]) - w, max(a[0], b[0]) + w, max(a[1], b[1]) + w) for n in self.at.get(c, ())}
        for n in sorted(near):
            planes, p, q, zp, zq, half, whose = self.blocks[n]
            t0, t1 = 0.0, 1.0
            for nx, ny, c in planes:
                da, db = nx * a[0] + ny * a[1] - c - w, nx * b[0] + ny * b[1] - c - w
                if da > 0 and db > 0:
                    t0, t1 = 1.0, 0.0
                    break
                if da > 0:
                    t0 = max(t0, da / (da - db))
                elif db > 0:
                    t1 = min(t1, da / (da - db))
            if t0 > t1:
                continue
            zs = (zp, zq)
            long = math.dist(p, q)
            if abs(zp - zq) > 1e-6 and long > 1e-6:
                zs = []
                for t in (t0, t1):
                    x, y = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
                    k = ((x - p[0]) * (q[0] - p[0]) + (y - p[1]) * (q[1] - p[1])) / long ** 2
                    reach = (w + half) / long           # the piece is wide: it meets the block a little before and after its own middle line
                    zs += [zp + (zq - zp) * min(1.0, max(0.0, k + s * reach)) for s in (-1, 1)]
            out.append((t0 * d, t1 * d, min(zs) - half, max(zs) + half, whose))
        return out


def _highest(bands: Sequence[Tuple[float, float]], top: float) -> float:
    """The highest place at or under `top` that lies in none of the bands."""
    z = top
    for lo, hi in sorted(bands, key=lambda b: -b[1]):
        if lo + 1e-9 < z < hi - 1e-9:
            z = lo
    # a band met later may reach over one that was passed: look again until nothing moves
    while True:
        low = min((lo for lo, hi in bands if lo + 1e-9 < z < hi - 1e-9), default=None)
        if low is None:
            return z
        z = low


# ── a level line ───────────────────────────────────────────────────────────────────────────────────────────────────────────

def _level_line(line: Sequence[Pt], way: _Way, top: float, half_wide: float, half_high: float, ramp: float, small: float,
                joins: Sequence[Tuple[float, Any]] = ()) -> List[Pt3]:
    """The line as high as it can go. Points are added on it where it goes down and comes up again. `joins`: (how far along it, whose) it and another line run into
    one another, so that the other is not in its way there."""
    marks, at = [0.0], []
    for a, b in zip(line, line[1:]):
        at += [(marks[-1] + t0, marks[-1] + t1, lo - GAP_FT - half_high, hi + GAP_FT + half_high, whose) for t0, t1, lo, hi, whose in way.across(a, b, half_wide)]
        marks.append(marks[-1] + math.dist(a, b))
    whole = marks[-1]
    at = [c for c in at if not any(whose == c[4] and c[0] - SIDE_FT - half_wide <= s <= c[1] + SIDE_FT + half_wide for s, whose in joins)]
    in_way = [c for c in at if c[2] < top < c[3]]
    base, dips = top, []
    if in_way:
        tries = sorted({top} | {c[2] for c in at if top - small <= c[2] < top}, reverse=True)
        cost = lambda z: sum(c[1] - c[0] + 2 * MERGE_FT for c in at if c[2] + 1e-9 < z < c[3] - 1e-9)          # noqa: E731
        base = min(tries, key=lambda z: (cost(z), -z))
        dips = [[c[0], c[1]] for c in at if c[2] + 1e-9 < base < c[3] - 1e-9]
    made: List[Tuple[float, float, float]] = []
    while dips:
        dips.sort()
        one = [dips[0]]
        for d in dips[1:]:
            if d[0] - ramp <= one[-1][1] + ramp + MERGE_FT:
                one[-1][1] = max(one[-1][1], d[1])
            else:
                one.append(d)
        made, again = [], False
        for d in one:
            z = _highest([(c[2], c[3]) for c in at if c[1] >= d[0] - ramp and c[0] <= d[1] + ramp], base)
            for c in at:                                # what lies at the place where it goes down must be passed too
                if c[1] >= d[0] - ramp and c[0] <= d[1] + ramp and c[2] < base and c[3] > z and (c[0] < d[0] - 1e-9 or c[1] > d[1] + 1e-9):
                    d[0], d[1], again = min(d[0], c[0]), max(d[1], c[1]), True
            made.append((d[0], d[1], z))
        dips = one
        if not again:
            break
    if whole - sum(b - a for a, b, _z in made) < MERGE_FT and made:         # next to nothing of it would stay up
        z = min(z for _a, _b, z in made)
        base, made = _highest([(c[2], c[3]) for c in at], z), []
    out: List[Pt3] = []

    def put(s, z):
        i = max(0, min(len(marks) - 2, next((k for k, m in enumerate(marks[1:]) if s <= m + 1e-9), len(marks) - 2)))
        f = (s - marks[i]) / (marks[i + 1] - marks[i]) if marks[i + 1] > marks[i] else 0.0
        a, b = line[i], line[i + 1]
        p = (a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f, z)
        if not out or math.dist(out[-1], p) > 1e-6:
            out.append(p)
    steps = [(0.0, base)]
    for a, b, z in made:
        steps += [(a - ramp, base), (a, z), (b, z), (b + ramp, base)]
    steps.append((whole, base))
    # a dip that begins at an end of the line begins there: the line ends low
    end = lambda s: s <= 1e-9 or s >= whole - 1e-9                                                            # noqa: E731
    kept = [(s, z) for s, z in steps if -1e-9 <= s <= whole + 1e-9
            and not any(z == base and (a - ramp < s < b + ramp or end(s) and a - ramp - 1e-9 <= s <= b + ramp + 1e-9) for a, b, _z in made)]
    for a, b, z in made:
        kept += [(e, z) for e in (0.0, whole) if a - ramp <= e <= b + ramp]
    kept = [k for n, k in enumerate(kept) if k not in kept[:n]]
    kept += [(m, _on(m, made, base, ramp)) for m in marks[1:-1]]
    order = {id(k): n for n, k in enumerate(kept)}
    for s, z in sorted(kept, key=lambda k: (k[0], _side(k, made, base), order[id(k)])):
        put(min(max(s, 0.0), whole), z)
    return out


def _on(s: float, made, base: float, ramp: float) -> float:
    for a, b, z in made:
        if a <= s <= b:
            return z
        if ramp and a - ramp < s < a:
            return base + (z - base) * (s - a + ramp) / ramp
        if ramp and b < s < b + ramp:
            return z + (base - z) * (s - b) / ramp
    return base


def _side(k: Tuple[float, float], made, base: float) -> int:
    """At the place where a line goes straight down the upper point comes first, and where it comes up the lower one."""
    s, z = k
    for a, b, low in made:
        if abs(s - a) < 1e-9:
            return 0 if z == base else 1
        if abs(s - b) < 1e-9:
            return 0 if z == low else 1
    return 0


# ── a drain ────────────────────────────────────────────────────────────────────────────────────────────────────────────────

def _along(line: Sequence[Pt], q: Pt) -> Tuple[float, float]:
    """(how far off the line a point lies, how far along it)."""
    best, s = (math.inf, 0.0), 0.0
    for a, b in zip(line, line[1:]):
        d = math.dist(a, b)
        t = 0.0 if d < 1e-9 else min(1.0, max(0.0, ((q[0] - a[0]) * (b[0] - a[0]) + (q[1] - a[1]) * (b[1] - a[1])) / d ** 2))
        best = min(best, (math.dist(q, (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)), s + d * t))
        s += d
    return best


def joined(lines: Sequence[Sequence[Pt]], risers: Sequence[Tuple[float, float, float]], touch: float) -> List[Tuple[float, float, float]]:
    """The risers (x, y, radius) that one of the lines ends at or goes through the middle of."""
    out = []
    for x, y, r in risers:
        if any(math.dist(p[e], (x, y)) <= r + touch for p in lines for e in (0, -1)) or any(_along(p, (x, y))[0] <= 0.5 * r for p in lines):
            out.append((x, y, r))
    return out


def distances(lines: Sequence[Sequence[Pt]], riser: Tuple[float, float, float], joints: Sequence[Tuple[float, float, float]], touch: float
              ) -> List[List[Tuple[float, float, float]]]:
    """For each line [(x, y, way in feet through the pipes to the riser)], the points at which that way has a bend or a top among them. Water that runs down this
    way never climbs. A piece that no pipe ties to the riser has the way of its nearest end as the crow flies."""
    stops: List[Dict[float, Any]] = []
    for p in lines:
        s, at = 0.0, {0.0: None}
        for a, b in zip(p, p[1:]):
            s += math.dist(a, b)
            at[s] = None
        stops.append(at)
    ties: Dict[Any, List[Tuple[Any, float]]] = defaultdict(list)

    def tie(u, v, d=0.0):
        ties[u].append((v, d))
        ties[v].append((u, d))
    for i, p in enumerate(lines):
        ends = (0.0, max(stops[i]))
        for e, q in zip(ends, (p[0], p[-1])):
            for j, o in enumerate(lines):
                if j != i:
                    off, s = _along(o, q)
                    if off <= touch:
                        s = next((k for k in stops[j] if abs(k - s) < 1e-6), s)
                        stops[j].setdefault(s, None)
                        tie((i, e), (j, s))
            for n, (x, y, r) in enumerate(joints):
                if math.dist(q, (x, y)) <= r + touch:
                    tie((i, e), ("joint", n))
    x, y, r = riser
    for i, p in enumerate(lines):
        for e, q in zip((0.0, max(stops[i])), (p[0], p[-1])):
            if math.dist(q, (x, y)) <= r + touch:
                tie((i, e), "riser")
        off, s = _along(p, (x, y))
        if off <= 0.5 * r:
            s = next((k for k in stops[i] if abs(k - s) < 1e-6), s)
            stops[i].setdefault(s, None)
            tie((i, s), "riser")
    for i, at in enumerate(stops):
        ks = sorted(at)
        for a, b in zip(ks, ks[1:]):
            tie((i, a), (i, b), b - a)
    far = {"riser": 0.0}
    todo = [(0.0, 0, "riser")]
    n = 0
    while todo:
        d, _n, u = heapq.heappop(todo)
        if d > far.get(u, math.inf):
            continue
        for v, w in ties.get(u, ()):
            if d + w < far.get(v, math.inf) - 1e-12:
                far[v] = d + w
                n += 1
                heapq.heappush(todo, (d + w, n, v))
    out = []
    for i, p in enumerate(lines):
        ks = sorted(stops[i])
        own = [far.get((i, k)) for k in ks]
        if None in own:                                 # nothing is tied to the riser: all of the line is in one piece, so all of its stops are missing
            whole = ks[-1]
            a, b = math.dist(p[0], (x, y)), math.dist(p[-1], (x, y))
            own = [a + k if a <= b else b + whole - k for k in ks]
        full = []
        for (k, d), (k2, d2) in zip(zip(ks, own), zip(ks[1:], own[1:])):
            full.append((k, d))
            top = (k2 - k + d2 - d) / 2.0               # both ends are nearer to the riser than the middle: the water parts there
            if 1e-6 < top < k2 - k - 1e-6:
                full.append((k + top, d + top))
        full.append((ks[-1], own[-1]))
        pts, s, n = [], 0.0, 0
        for a, b in zip(p, p[1:]):
            d = math.dist(a, b)
            while n < len(full) and full[n][0] <= s + d + 1e-9:
                t = 0.0 if d < 1e-9 else min(1.0, max(0.0, (full[n][0] - s) / d))
                q = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, full[n][1])
                if not pts or math.dist(pts[-1][:2], q[:2]) > 1e-6:
                    pts.append(q)
                n += 1
            s += d
        out.append(pts)
    return out


def _meet(a: Pt, b: Pt, c: Pt, d: Pt) -> Optional[Tuple[float, float]]:
    """Where two pieces cross: how far along each of them, 0 to 1."""
    u, v = (b[0] - a[0], b[1] - a[1]), (d[0] - c[0], d[1] - c[1])
    k = u[0] * v[1] - u[1] * v[0]
    if abs(k) < 1e-9:
        return None
    w = (c[0] - a[0], c[1] - a[1])
    s, t = (w[0] * v[1] - w[1] * v[0]) / k, (w[0] * u[1] - w[1] * u[0]) / k
    return (s, t) if -1e-9 <= s <= 1 + 1e-9 and -1e-9 <= t <= 1 + 1e-9 else None


def _under_ducts(lines, z: float, top: float, least: float, fall_ft: float, half_wide: float, half_high: float, ducts: Sequence[Tuple[Sequence[Pt], float, float]]) -> float:
    """The height of a drain's low end that takes the least of the ceiling: `z`, with every duct it crosses under it, or so much lower that some of them, or all,
    pass over it. `ducts`: [(line, half its width, its height)]. Never so low that the drain could not fall any more."""
    crossed = []                                        # (the drain's middle at the high side and at the low side of the duct, how high the duct is)
    for line, wide, high in ducts:
        for c, d in zip(line, line[1:]):
            for p in lines:
                for a, b in zip(p, p[1:]):
                    got = _meet(a[:2], b[:2], c, d)
                    if got:
                        u, v = math.dist(a[:2], b[:2]), math.dist(c, d)
                        slant = abs((b[0] - a[0]) * (d[1] - c[1]) - (b[1] - a[1]) * (d[0] - c[0])) / (u * v)
                        on = [min(1.0, max(0.0, got[0] + k * (wide + half_wide + SIDE_FT) / max(slant, 0.1) / u)) for k in (-1, 1)]
                        zs = [z + fall_ft * (a[2] + (b[2] - a[2]) * t) for t in on]
                        crossed.append((max(zs), min(zs), high))
    roof = top + half_high + GAP_FT                     # the slab: a pipe keeps a gap to it, a duct none
    ways = {0.0} | {at - (roof - high - GAP_FT - half_high) + 1e-6 for at, _low, high in crossed}

    def cost(down):
        worst = roof - (z - down - half_high)
        for at, low, high in crossed:
            if at - down > roof - high - GAP_FT - half_high:                    # no room over the drain: the duct goes under it
                worst = max(worst, roof - (low - down - half_high - GAP_FT - high))
        return round(worst, 6)
    free = [w for w in ways if w >= 0.0 and (w == 0.0 or z - w >= least - 1e-9)]
    return z - min(free, key=lambda w: (cost(w), w))


def _falling(lines, way: _Way, top: float, least: float, half_wide: float, half_high: float, fall_ft: float, lower: Sequence[Tuple[tuple, float]] = ()
             ) -> Tuple[List[List[Pt3]], bool]:
    """(the lines with their heights, whether the fall had to stop). `lines` as `distances` gives them; `least`: a pipe's middle does not go under this.
    `lower`: the ducts that may cross it, (line, how deep under `top` the drain's middle has to be there); it goes under those that this makes the ceiling higher for."""
    bands = []
    for p in lines:
        for a, b in zip(p, p[1:]):
            d = math.dist(a[:2], b[:2])
            for t0, t1, lo, hi, _whose in way.across(a[:2], b[:2], half_wide):
                w = [a[2] + (b[2] - a[2]) * t / d for t in (t0, t1)]
                bands.append((lo - GAP_FT - half_high - fall_ft * max(w), hi + GAP_FT + half_high - fall_ft * min(w)))
    z = _highest(bands, top - fall_ft * max(q[2] for p in lines for q in p))
    z = _under_ducts(lines, z, top, least, fall_ft, half_wide, half_high, lower)
    z = _highest(bands, z)
    if not fall_ft or z >= least - 1e-9:
        return [[(x, y, z + fall_ft * d) for x, y, d in p] for p in lines], False
    highest = z + fall_ft * max(q[2] for p in lines for q in p)
    stop = min(least, highest)
    out = []
    for p in lines:
        got: List[Pt3] = []
        for a, b in zip(p, p[1:]):
            za, zb = z + fall_ft * a[2], z + fall_ft * b[2]
            got.append((a[0], a[1], max(stop, za)))
            if (za - stop) * (zb - stop) < 0:           # the fall stops within this piece
                t = (stop - za) / (zb - za)
                got.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, stop))
        got.append((p[-1][0], p[-1][1], max(stop, z + fall_ft * p[-1][2])))
        out.append(got)
    return out, True


# ── a floor ────────────────────────────────────────────────────────────────────────────────────────────────────────────────

def _height(p: Sequence[Pt3], s: float) -> float:
    """How high a line hangs at this place along it."""
    at = 0.0
    for a, b in zip(p, p[1:]):
        d = math.dist(a[:2], b[:2])
        if s <= at + d + 1e-9 and d > 1e-9:
            return a[2] + (b[2] - a[2]) * min(1.0, max(0.0, (s - at) / d))
        at += d
    return p[-1][2]


def _down_to(p: Sequence[Pt3], e: int, z: float) -> List[Pt3]:
    """A duct whose one end comes down to a height on a slant."""
    p = list(p) if e == 0 else list(reversed(p))
    d = math.dist(p[0][:2], p[1][:2])
    if d > DUCT_RAMP_FT + 1e-6:
        k = DUCT_RAMP_FT / d
        p.insert(1, (p[0][0] + (p[1][0] - p[0][0]) * k, p[0][1] + (p[1][1] - p[0][1]) * k, p[0][2] + (p[1][2] - p[0][2]) * k))
    p[0] = (p[0][0], p[0][1], z)
    return p if e == 0 else list(reversed(p))


def _legs(lines: Sequence[Sequence[Pt]], hung: List[List[Pt3]], touch: float, joins: Dict[Tuple[int, int], float]) -> List[List[Pt3]]:
    """Where a branch hangs at another height than the line it leaves, its end goes straight up or down to it. `joins`: {(line, end): the height of a line of
    another run that it runs into}."""
    more = []
    for i, p in enumerate(lines):
        for e in (0, -1):
            own, through, ends = hung[i][e][2], [], []
            for j, o in enumerate(lines):
                if j == i:
                    continue
                off, s = _along(o, p[e])
                if off <= touch:
                    whole = sum(math.dist(a, b) for a, b in zip(o, o[1:]))
                    (ends if s <= touch or s >= whole - touch else through).append(_height(hung[j], s))
            z = joins[(i, e)] if (i, e) in joins else through[0] if through else max(ends + [own])
            if abs(z - own) > 0.01:
                more.append((i, e, z))
    out = [list(p) for p in hung]
    for i, e, z in more:
        q = (out[i][e][0], out[i][e][1], z)
        out[i].insert(0, q) if e == 0 else out[i].append(q)
    return out


def meetings(a: Dict[str, Any], b: Dict[str, Any], touch: float) -> List[Tuple[int, float, int, float]]:
    """Where two runs of one trade are one: [(line of a, how far along it, line of b, how far along it)] of every end of the one that lies on the other. Two that
    both have a name, and not the same, never are; two that only pass one another have no end there and are not either. A duct is as wide as it is: its end may lie
    anywhere in the other."""
    if a["kind"] != b["kind"] or a["system"] and b["system"] and a["system"] != b["system"]:
        return []
    near = touch + ((a["wide"] + b["wide"]) / 2.0 if a["kind"] == "duct_run" else 0.0)
    out = []
    for i, p in enumerate(a["lines"]):
        for j, o in enumerate(b["lines"]):
            if min(q[0] for q in p) > max(q[0] for q in o) + near or max(q[0] for q in p) < min(q[0] for q in o) - near \
                    or min(q[1] for q in p) > max(q[1] for q in o) + near or max(q[1] for q in p) < min(q[1] for q in o) - near:
                continue
            for mine, other, turned in ((p, o, False), (o, p, True)):
                whole = sum(math.dist(u, v) for u, v in zip(mine, mine[1:]))
                for e, s in ((0, 0.0), (-1, whole)):
                    off, at = _along(other, mine[e])
                    if off <= near:
                        out.append((i, at, j, s) if turned else (i, s, j, at))
    return out


def hang(runs: Sequence[Dict[str, Any]], *, top: float, bottom: float, roof: bool = False, framed: bool = False, blocks: Sequence[Tuple[Sequence[Pt], float, float]] = (),
         risers: Sequence[Tuple[float, float, float, Optional[str], Dict[Optional[str], bool]]] = (), touch: float = 0.12) -> List[Dict[str, Any]]:
    """The heights of all runs of one floor: [{"lines": [[(x, y, z)]], "said", "pitch", "stopped"}] in the order they were given.

    `runs`: [{"kind", "system", "lines": [[(x, y)]], "wide", "high", "inches", "joints": [(x, y, radius)]}], feet in the plan. `top`: the underside of the slab, or of the
    joists under it (`framed`).
    `blocks`: [(convex outline, bottom, top)] of the beams of known depth. `risers`: (x, y, radius, system, what its notes say of going down) as `target` reads them."""
    way = _Way()
    for poly, lo, hi in blocks:
        way.outline(poly, lo, hi)
    out: List[Optional[Dict[str, Any]]] = [None] * len(runs)
    hung: List[int] = []
    ducts = [(p, r["wide"] / 2.0, r["high"]) for r in runs if r["kind"] == "duct_run" for p in r["lines"]] if ORDER.index("drain") < ORDER.index("duct") else []

    def rank(n):
        r = runs[n]
        g = group(r["kind"], r["system"])
        size = -r["wide"] * r["high"] if g == "duct" else PIPES.index(r["system"]) if r["system"] in PIPES else 0
        return ORDER.index(g), size, -sum(math.dist(a, b) for p in r["lines"] for a, b in zip(p, p[1:])), n
    for n in sorted(range(len(runs)), key=rank):
        r = runs[n]
        g, w, h = group(r["kind"], r["system"]), r["wide"] / 2.0, r["high"] / 2.0
        high = top - h - (0.0 if g == "duct" else GAP_FT)
        said, pitch, stopped, lines = HEIGHT_ROOF if roof else HEIGHT_FRAMED if framed else HEIGHT, None, None, None
        if g == "drain" and not roof:
            mine = [q for q in risers if same_water(q[3], r["system"])]
            hit = set(joined(r["lines"], [q[:3] for q in mine], touch))
            to, unknown = target(r["system"], [q for q in mine if q[:3] in hit])
            if to:
                fall, why = slope(r["system"], r.get("inches"))
                lines, stop = _falling(distances(r["lines"], to[:3], r.get("joints") or (), touch), way, high, min(high, bottom + HEADROOM_FT + h), w, h, fall / 12.0, ducts)
                pitch = {"in_per_ft": fall, "from": why}
                said += FALLS.format(fall=fraction(fall))
                if stop:
                    stopped = TOO_LONG.format(fall=fraction(fall))
                    said += f" It is {stopped}, so it is drawn level where the fall would bring it lower than 7 ft over the floor."
            else:                       # level, but still one pipe that never climbs: it goes under everything at one height
                lines, _stop = _falling([[(x, y, 0.0) for x, y in p] for p in r["lines"]], way, high, bottom + HEADROOM_FT + h, w, h, 0.0, ducts)
                said += unknown
        if lines is None:
            # what ends on another of its own trade is one with it there
            into, whole = [(m, *v) for m in hung for v in meetings(r, runs[m], touch)], [sum(math.dist(a, b) for a, b in zip(p, p[1:])) for p in r["lines"]]
            lines = [_level_line(p, way, high, w, h, *((DUCT_RAMP_FT, 0.0) if g == "duct" else (0.0, SMALL_DROP_FT)), [(s, m) for m, k, s, _j, _at in into if k == i])
                     for i, p in enumerate(r["lines"])]
            if g != "duct":
                lines = _legs(r["lines"], lines, touch, {(i, e): min(high, _height(out[m]["lines"][j], at)) for m, i, s, j, at in into for e in (0, -1)
                                                         if abs(s - (whole[i] if e else 0.0)) < 1e-6})
            for m, i, s, j, at in into if g == "duct" else ():
                z = _height(out[m]["lines"][j], at) + runs[m]["high"] / 2.0 - h        # ducts that meet have their tops in one line
                for e in (0, -1):
                    if abs(s - (whole[i] if e else 0.0)) < 1e-6 and z < lines[i][e][2] - 0.01:      # it is lower there, under a beam or a drain
                        lines[i] = _down_to(lines[i], e, z)
        if not roof and not stopped and min(q[2] for p in lines for q in p) - h < bottom + HEADROOM_FT - 1e-6:
            said += LOW
        way.owner = n
        hung.append(n)
        for p in lines:
            way.line(p, w, h)
        out[n] = {"lines": lines, "said": said, "pitch": pitch, "stopped": stopped}
    return out


def crossings(runs: Sequence[Dict[str, Any]], hung: Sequence[Dict[str, Any]], top: float, touch: float = 0.12) -> List[Dict[str, Any]]:
    """The places where a duct crosses a drain or another duct it is not one with: [{"a", "b": numbers of the two runs, the lower one last, "at": (x, y), "drop": feet from `top` down to the
    lowest of the two there}], the deepest first, one for each two runs."""
    ducts = [n for n, r in enumerate(runs) if r["kind"] == "duct_run"]
    drains = [n for n, r in enumerate(runs) if group(r["kind"], r["system"]) == "drain"]
    boxes = {n: (min(q[0] for p in hung[n]["lines"] for q in p), min(q[1] for p in hung[n]["lines"] for q in p), max(q[0] for p in hung[n]["lines"] for q in p),
                 max(q[1] for p in hung[n]["lines"] for q in p)) for n in ducts + drains}
    out = []
    for i, n in enumerate(ducts):
        for m in drains + ducts[i + 1:]:
            u, v = boxes[n], boxes[m]
            if u[0] > v[2] or v[0] > u[2] or u[1] > v[3] or v[1] > u[3]:
                continue
            if runs[m]["kind"] == "duct_run" and meetings(runs[n], runs[m], touch):
                continue
            worst = None
            for p in hung[n]["lines"]:
                for a, b in zip(p, p[1:]):
                    for q in hung[m]["lines"]:
                        for c, d in zip(q, q[1:]):
                            got = _meet(a[:2], b[:2], c[:2], d[:2])
                            if not got:
                                continue
                            lows = [e[2] + (f[2] - e[2]) * t - runs[k]["high"] / 2.0 for (e, f), t, k in (((a, b), got[0], n), ((c, d), got[1], m))]
                            if worst is None or top - min(lows) > worst["drop"]:
                                worst = {"a": n if lows[0] >= lows[1] else m, "b": m if lows[0] >= lows[1] else n, "drop": top - min(lows),
                                         "at": (a[0] + (b[0] - a[0]) * got[0], a[1] + (b[1] - a[1]) * got[0])}
            if worst:
                out.append(worst)
    return sorted(out, key=lambda c: -c["drop"])
