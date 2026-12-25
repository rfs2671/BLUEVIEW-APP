"""THE GATE: the one place every printed door size must pass before it is stated as a door's own.

    place_marks(found, ...)        each mark at the doorway it stands at, one with no leaf in it too; with settle_marks: where one way
                                   of giving the marks is clearly the best
    led_to(...)                    the one door a line leads to from a text that stands apart from it
    foreign(...), typed_with(...)  the words with a figure that a door's own width does not have, on its line and round it
    block_of(...)                  the lines of print that are typed together with one, as one block of text
    at_a_line(...), in_a_box(...)  a line, or a thing, that is as long as the figure says
    measures(door, found)          the widths that the leaf drawn at the door measures
    weigh(...)                     the other doors and marks that have as good a claim to a figure (for lib.plan_printed_widths)
    against(door, own, could)      "" when the figure is that door's confirmed width, else the reason it is not

A figure is CLEAN when its line holds nothing but a size and the words of DOOR_WORDS, which only a door's own width has. No list
says which words are bad: a word or a sign that is not known makes the figure unproven, and so does one on another line of the
block of text it is typed in: a line of a door's own words alone (TYP.) hides nothing, the line beyond it is read too.
An unproven figure is a door's width only where the leaf that is drawn there measures it; so is one that stands at a line of its own
length, over it or past an end of it, whichever way the line runs and whatever it ends in; so is one that stands in a thing as wide as
it says; and so is a width that few doors have (NARROW_IN). No figure is one door's where two leaves of two widths hang in one opening.
A clean figure is a door's width when it is that door's ALONE: no other door, and no other mark, has as good a claim to it. Two
claims are weighed by how the drawing would read if they changed places: where that reads about as well, it is confirmed for
neither, unless the leaves that are drawn say which; and no leaf says it of a figure that stands nearer to the other door. So a
doorway with no leaf, and a mark whose door was not read, claim as a door does; and a figure at the end of a line is the width of the
door the line leads to only where the leaf there measures it. The lines of a door and the faces of a wall are no such lines.
What does not pass is not dropped: the door keeps the schedule's size, and its line says that the size is to be confirmed, with
the figure, the place and the reason. Pure: no database, no network."""
from __future__ import annotations

import bisect
import math
import re
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple

Point = Tuple[float, float]

#: THE CLOSED LIST: the words a door's own width can have beside it. Whatever is not here makes the figure unproven.
DOOR_WORDS = frozenset("W WD WIDE WIDTH DOOR DOORS LEAF LEAVES EA EACH PR PAIR DBL DOUBLE SGL SINGLE VIF TYP TYPICAL X BY".split())
#: signs that say nothing about a size. Any other one (a least size, a diameter, a level) makes the figure unproven, as a word does
PLAIN_SIGNS = "\\s()\\[\\].,:;=@/'\"\u00d7\u2013\u2014-"
#: words that belong to a height: to the one of a size with a height in it, 2'-6" W x 6'-8" H, and to one that stands by itself, 6'-8" H
HEIGHT_WORDS = frozenset("H HT HIGH".split())
#: a length on the line of another one: the height of a W x H, or the same width once more
DOOR_HIGH_IN = (72.0, 120.0)
#: words on the line right over or under a figure, no farther than this many letter heights (from middle to middle), are tied to it;
#: and words on its own line, no farther from it than TIED_BESIDE
TIED_OVER, TIED_BESIDE = 1.8, 2.5
#: a figure is written at a line no farther from it than this many letter heights, and past an end of it no farther than that
AT_LINE, PAST_END = 1.6, 2.5
#: a mark and the figure typed right over, under or beside it, this many letter heights apart at most, are one block of text
ONE_BLOCK = 1.8
#: another way to read the drawing is as good when it costs no more than this many times as much, and this many inches
AS_GOOD, AS_GOOD_IN = 1.3, 4.0
#: a figure that stands by a door's mark is as near to that door as this (inches)
BY_A_MARK_IN = 4.0
#: the leaves say whose a figure is when they are drawn nearer to it, by this many inches, than they would be the other way round
BETTER_IN = 3.0
#: a mark or a figure farther than this from a door (inches) has no claim to it
FAR_IN = 84.0
#: a leaf measures a figure that is not proven when it is drawn as wide as that, to this much (inches)
MEASURED_IN = 0.75
#: few leaves are narrower than this (inches): a smaller figure is a door's width only where the leaf that is drawn there measures it
NARROW_IN = 20.0
#: how many other doors must print what the sheet leaves off a leaf
PROOF_DOORS = 3
#: how wide a doorway is, for one leaf or two (inches), and a mark this near to its door (inches) stands at no other one
DOORWAY_IN = (20.0, 100.0)
NO_NEARER_IN = 9.0
#: a leaf stands open when its free end is this much of its length off the line of the wall
STANDS_OPEN = 0.3
#: how many doors may change places at once
RING = 4


# ── the words beside a figure ──────────────────────────────────────────────

def _plain(t: Any) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(t).upper())


def foreign(rest: Iterable[str], names: Set[str], value: float, by: bool) -> List[str]:
    """The words of `rest` (what stands on a figure's line beside the figure) that a door's own width does not have. `names`: the marks
    of the doors, in plain letters. `by`: the figure is a width and a height."""
    from lib import plan_printed_widths as pw
    line, out = " ".join(rest), []
    line = re.sub(r"\bVERIFY\s+IN\s+(?:THE\s+)?FIELD\b|\bV\.?\s?I\.?\s?F\b\.?", " VIF ", line)

    def size(m: Any) -> str:
        v, side = pw.value_of(m.group("long")), m.group("side") or ""
        if v is not None and DOOR_HIGH_IN[0] <= v <= DOOR_HIGH_IN[1]:
            return " "
        return f" {side} " if v is not None and abs(v - value) < 0.01 else " \x00" + re.sub(r"\s", "\x01", m.group("long").strip()) + f" {side} "
    line = re.sub(rf"(?<![\d'\"/.])(?P<long>{pw._LONG})(?P<side>\s*\(?(?:{'|'.join(sorted(HEIGHT_WORDS))})\)?(?![A-Z0-9])\.?)?", size, line)
    for t in line.split():
        if t.startswith("\x00"):
            out.append(t[1:].replace("\x01", " "))
            continue
        p, word = _plain(t), re.sub(r"^\W+|\W+$|\.", "", t)     # W/D is no WD
        known = not p or p in names or word in DOOR_WORDS or by and word in HEIGHT_WORDS or re.fullmatch(r"\(\s*2\s*\)", t)
        if not known or re.search(rf"[^A-Z0-9{PLAIN_SIGNS}]", t):
            out.append(t)
    return [] if _plain("".join(out)) in names and re.fullmatch(rf"[A-Z0-9{PLAIN_SIGNS}]*", "".join(out)) else out      # a mark that is written in two words: S 99


def block_of(way: Any, at: Tuple[float, float, float, float], lines: Sequence[Tuple[Any, Tuple[float, float, float, float], Sequence[Any]]],
             says: Callable[[Sequence[Any]], Optional[List[str]]]) -> Iterable[Tuple[int, Optional[List[str]]]]:
    """The lines of print typed together with the one that stands `at`, nearest first: right over it, right under it, or next to it, and
    so on from each line that says nothing of its own. `lines`: [(direction, (from, to, across, height), words)]; `says`: the words of
    a line that are not a door's own, [] for none, and None for a line the block ends at."""
    seen: Set[int] = set()
    todo = [at]
    while todo:
        s, e, across, h = todo.pop(0)
        near = []
        for n, (way2, (s2, e2, across2, h2), _ws) in enumerate(lines):
            off, tall = abs(across2 - across), max(h, h2)
            if way2 == way and n not in seen and (0.45 * h < off <= TIED_OVER * tall and s2 < e and e2 > s
                                                  or off <= 0.45 * tall and max(s2 - e, s - e2) <= TIED_BESIDE * h):
                near.append((off, n))
        for _off, n in sorted(near):
            seen.add(n)
            got = says(lines[n][2])
            yield n, got
            if got == []:
                todo.append(lines[n][1])


def typed_with(k: Dict[str, Any], lines: Sequence[Tuple[Any, Tuple[float, float, float, float], Sequence[Any]]], names: Set[str], marks_at: Sequence[Point]
               ) -> List[Tuple[Sequence[Any], List[str]]]:
    """[(words, those of them that a door's own width does not have)] of the other lines of a figure's block of text. A mark (`marks_at`) is not
    one of them: whose mark it is, is weighed."""
    from lib import plan_printed_widths as pw
    h = pw._along(k["word"])[3]

    def says(ws: Sequence[Any]) -> Optional[List[str]]:
        ws = [w for w in ws if not any(w[1] - h <= x <= w[3] + h and w[2] - h <= y <= w[4] + h for x, y in marks_at)]
        return foreign([pw.flat(w[0]) for w in ws], names, k["v"], bool(k.get("by"))) if ws else None
    lines = [line for line in lines if not any(w is k["word"] for w in line[2])]
    at = pw._along(("", *k["all"], k["word"][5]))[:2] + pw._along(k["word"])[2:]
    return [(lines[n][2], got) for n, got in block_of(k["word"][5], at, lines, says) if got is not None]


# ── what else is as long as the figure says ────────────────────────────────

def _both_ways(k: Dict[str, Any], lines: Sequence[Tuple[float, float, float, float]]) -> Iterable[Tuple[Tuple[float, float, float, float], List[Tuple[float, float, float, float]]]]:
    """(the box of the figure, the lines round it), as the figure is read, and once more turned a quarter: a length is written along the thing it
    measures, or level beside one that runs up the sheet."""
    b = tuple(k["box"]) if k["way"] != "up" else (k["box"][1], k["box"][0], k["box"][3], k["box"][2])
    yield b, list(lines)
    yield (b[1], b[0], b[3], b[2]), [(y0, x0, y1, x1) for x0, y0, x1, y1 in lines]


def _levels(lines: Sequence[Tuple[float, float, float, float]], lo: float, hi: float) -> Dict[float, List[Tuple[float, float]]]:
    """{where: the runs of ink} of the level lines between `lo` and `hi`."""
    from lib import plan_printed_widths as pw
    out: Dict[float, List[Tuple[float, float]]] = {}
    for x0, y0, x1, y1 in lines:
        if abs(y0 - y1) <= 0.3 and abs(x0 - x1) >= 0.5 and lo <= (y0 + y1) / 2 <= hi:
            out.setdefault(round((y0 + y1) / 2 * 2) / 2, []).append((min(x0, x1), max(x0, x1)))
    return {y: pw._joined(runs) for y, runs in out.items()}


def _as_far(want: float) -> float:
    return max(0.6, 0.02 * want)


def at_a_line(k: Dict[str, Any], lines: Sequence[Tuple[float, float, float, float]], ppi: float, ink: Optional[Sequence[Tuple[float, float, float, float]]] = None) -> bool:
    """The figure stands at a line as long as it says, whichever way that runs and whatever its ends are drawn as: over the middle of it, or, where
    there is no room over it, past one of its ends. It may be the length of that line. `ink`: everything that is drawn there, where `lines` are
    without the lines of a door: no line of a door is one that a length is written on, but one can end at a door."""
    from lib import plan_printed_widths as pw
    if k.get("by"):
        return False
    want, h = k["v"] * ppi, k["h"]
    tol = _as_far(want)
    for n, ((b, here), (_b, cross)) in enumerate(zip(_both_ways(k, lines), _both_ways(k, lines if ink is None else ink))):
        x, lo, hi = (b[0] + b[2]) / 2, b[0] - want - PAST_END * h - tol, b[2] + want + PAST_END * h + tol
        tall = [(min(t[1], t[3]), max(t[1], t[3]), t) for t in cross]
        for y, runs in _levels(here, b[1] - AT_LINE * h, b[3] + AT_LINE * h).items():
            runs = [r for r in runs if r[1] >= lo - 1 and r[0] <= hi + 1]
            least, most = want - tol - 1.6, want + tol + 1.6
            if not any(r[1] - r[0] >= least or any(least <= s[1] - r[0] <= most or least <= s[0] - r[1] <= most for s in runs) for r in runs):
                continue                            # no line that long, and no two that end or part that far from each other
            cuts = {v for r in runs for v in r if lo <= v <= hi}
            by = [t for y0, y1, t in tall if y0 <= y + 1.2 and y1 >= y - 1.2]
            crossed = {round(x0 + (x1 - x0) * min(1.0, max(0.0, (y - y0) / (y1 - y0))), 1) for x0, y0, x1, y1 in by if abs(y0 - y1) > 0.3 and min(y0, y1) <= y + 0.8 and max(y0, y1) >= y - 0.8}
            at, ends = sorted(cuts | {c for c in crossed if lo <= c <= hi}), {}

            def end(c: float) -> bool:
                if c not in ends:
                    ends[c] = pw._ends(c, y, [t for t in by if min(t[0], t[2]) <= c + 1.2 and max(t[0], t[2]) >= c - 1.2], h)
                return ends[c]
            for p in at:
                for q in at[bisect.bisect_left(at, p + want - tol - 1e-6):bisect.bisect_right(at, p + want + tol + 1e-6)]:
                    over, past = abs((p + q) / 2 - x) <= 0.15 * want, -0.3 * h <= max(b[0] - q, p - b[2]) <= PAST_END * h
                    if not (over or past) or not all(c in cuts or end(c) for c in (p, q)):
                        continue
                    if any(r[0] <= p + 0.8 and r[1] >= q - 0.8 for r in runs) or over and n == 0 and pw._broken(k, runs, p, q):
                        return True
                    if past and end(p) and end(q) and any(abs(r[1] - p) <= 0.8 for r in runs) and any(abs(r[0] - q) <= 0.8 for r in runs):
                        return True                 # two arrows that point at each other from outside
    return False


def in_a_box(k: Dict[str, Any], lines: Sequence[Tuple[float, float, float, float]], ppi: float) -> bool:
    """The figure stands in a thing that is as wide as it says, one way or the other: between two lines that far apart with none between them, in a
    box with a side as long, or at the middle of a side as long: a range, a sink, a cabinet, a hall. (A side ends where the line does, or
    where one meets it square.)"""
    if k.get("by"):
        return False
    want, h = k["v"] * ppi, k["h"]
    tol, half = _as_far(want), 0.35 * want
    for b, here in _both_ways(k, lines):
        x, y = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        up = _levels([(y0, x0, y1, x1) for x0, y0, x1, y1 in here], b[0] - want - tol, b[2] + want + tol)
        sides = [(at, r) for at, runs in up.items() for r in runs if r[1] - r[0] >= 0.1 * want]
        past = sorted(at for at, r in sides if r[0] <= y - h / 2 and r[1] >= y + h / 2 and r[1] - r[0] >= 0.5 * want)
        left, right = [at for at in past if at < x], [at for at in past if at > x]
        if left and right and abs(right[0] - left[-1] - want) <= tol:
            return True
        for at, runs in _levels(here, y - want, y + want).items():
            for p0, q0 in runs:
                if q0 - p0 < want - tol:
                    continue
                ends = sorted({p0, q0} | {s for s, r in sides if p0 - 0.8 <= s <= q0 + 0.8 and min(abs(r[0] - at), abs(r[1] - at)) <= 0.8})
                for p in ends:
                    for q in ends:
                        if p < x < q and abs(q - p - want) <= tol and (
                                abs((p + q) / 2 - x) <= 0.15 * want and p0 <= x - half and q0 >= x + half
                                or all(any(abs(s - e) <= 0.8 and r[0] <= max(at, y) - 0.8 * (at > y) and min(r[0], r[1]) <= min(at, y) + 0.8 and r[1] >= max(at, y) - 0.8 for s, r in sides) for e in (p, q))):
                            return True
    return False


# ── how near a thing stands to a door ──────────────────────────────────────

def _turned(h: Point, tip: Point, deg: float) -> Point:
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    x, y = tip[0] - h[0], tip[1] - h[1]
    return h[0] + x * c - y * s, h[1] + x * s + y * c


def _swept(o: Dict[str, Any]) -> List[List[Point]]:
    """The ground each leaf of a door sweeps, from where it is drawn open to where it stands shut; a leaf whose way is not known sweeps both.
    Of a doorway with no leaf, the line from one end of the wall to the other."""
    out = [list(o["gap"])] if o.get("gap") else []
    for lf in o.get("leaves") or []:
        hinge, shut = lf.get("hinge"), lf.get("shut")
        if o.get("n") == 1 and o.get("way"):
            hinge, shut = o["way"]
        if hinge is None:
            out.append([lf["a"], lf["b"]])
            continue
        tip = max((lf["a"], lf["b"]), key=lambda p: math.dist(p, hinge))
        for end in [shut] if shut else [_turned(hinge, tip, 90), _turned(hinge, tip, -90)]:
            turn = math.degrees(math.atan2(end[1] - hinge[1], end[0] - hinge[0]) - math.atan2(tip[1] - hinge[1], tip[0] - hinge[0]))
            turn = (turn + 180) % 360 - 180
            out.append([hinge] + [_turned(hinge, tip, turn * i / 6) for i in range(7)])
    return out


def _to_shape(p: Point, ring: Sequence[Point]) -> float:
    from lib import plan_door_leaves as dl
    if len(ring) == 2:
        return dl._seg_dist(p, *ring)
    inside = False
    for a, b in zip(ring, list(ring[1:]) + [ring[0]]):
        if (a[1] > p[1]) != (b[1] > p[1]) and p[0] < (b[0] - a[0]) * (p[1] - a[1]) / (b[1] - a[1]) + a[0]:
            inside = not inside
    return 0.0 if inside else min(dl._seg_dist(p, a, b) for a, b in zip(ring, list(ring[1:]) + [ring[0]]))


def _middle(o: Dict[str, Any]) -> Point:
    """The middle of the doorway; of the leaf where the doorway is not known."""
    from lib import plan_door_leaves as dl
    way = o.get("hinges") if o.get("n") == 2 and o.get("hinges") else dl._doorway(o) if o.get("leaves") else o.get("gap")
    if way:
        return (way[0][0] + way[1][0]) / 2, (way[0][1] + way[1][1]) / 2
    ps = [p for lf in o.get("leaves") or [] for p in (lf["a"], lf["b"])] or [tuple(o.get("centre") or (math.inf, math.inf))]
    return sum(p[0] for p in ps) / len(ps), sum(p[1] for p in ps) / len(ps)


def swept(o: Dict[str, Any], p: Point) -> float:
    """How far a place is from the ground a door sweeps (points); 0 in its swing, and between the two leaves of a pair."""
    from lib import plan_printed_widths as pw
    leaves = o.get("leaves") or []
    hull = [pw._hull_dist(p, [q for lf in leaves for q in (lf["a"], lf["b"])])] if len(leaves) == 2 else []
    return min([_to_shape(p, s) for s in _swept(o)] + hull, default=math.inf)


def _shuts(o: Dict[str, Any]) -> bool:
    """It is known to which side the door shuts, and so which ground is its own."""
    return bool(o.get("way") or o.get("n") == 2 or all(lf.get("shut") for lf in o.get("leaves") or []))


def reach(o: Dict[str, Any], ppi: float) -> Callable[[Point], float]:
    """How well a place belongs to a door, in inches: half how far it is from the ground the door sweeps, its leaf and its
    doorway, half how far it is from the middle of the doorway."""
    shapes, mid = _swept(o), _middle(o)
    if len(o.get("leaves") or []) == 2:
        from lib import plan_printed_widths as pw
        hull = [p for lf in o["leaves"] for p in (lf["a"], lf["b"])]
        return lambda p: (min([pw._hull_dist(p, hull)] + [_to_shape(p, s) for s in shapes]) + math.dist(p, mid)) / (2 * ppi)
    return lambda p: (min([_to_shape(p, s) for s in shapes] or [math.dist(p, mid)]) + math.dist(p, mid)) / (2 * ppi)


def as_near(o: Dict[str, Any], p: Point, own: Point, ppi: float, than: Optional[Dict[str, Any]] = None) -> bool:
    """A figure at `p` is about as near to the door as the one at `own` is, to this door or to another one (`than`)."""
    return reach(o, ppi)(p) <= AS_GOOD * reach(than or o, ppi)(own) + AS_GOOD_IN


def stands_in(o: Dict[str, Any], p: Point, own: Point, ppi: float) -> bool:
    """A figure at `p` stands in the door's own swing, and the one at `own` out of it: no leaf's length makes that one the door's."""
    return _shuts(o) and swept(o, p) <= 0.01 and swept(o, own) > 3 * ppi


# ── a line that leads from a text to a door ────────────────────────────────

def leaders(boxes: Sequence[Tuple[float, float, float, float]], pads: Sequence[float], drawings: Any) -> List[List[Tuple[Point, Point]]]:
    """For each text or symbol, the pieces of the lines that start at it (no farther than its pad from its box) and lead away, in one
    piece or with an elbow."""
    from lib import plan_door_leaves as dl
    out: List[List[Tuple[Point, Point]]] = [[] for _b in boxes]
    cell = 24.0
    todo: Dict[int, List[Tuple[Any, float, Any]]] = {n: [(b, pad, None)] for n, (b, pad) in enumerate(zip(boxes, pads))}
    segs = [(c, d) for c, d in dl._segments(drawings or []) if abs(c[0] - d[0]) + abs(c[1] - d[1]) > 2.0]
    for _elbow in range(2):
        where: Dict[Tuple[int, int], List[Tuple[int, Any, float, Any]]] = {}
        for n, starts in todo.items():
            for b, pad, came in starts:
                for cx in range(int((b[0] - pad) // cell), int((b[2] + pad) // cell) + 1):
                    for cy in range(int((b[1] - pad) // cell), int((b[3] + pad) // cell) + 1):
                        where.setdefault((cx, cy), []).append((n, b, pad, came))
        todo = {}
        if not where:
            break
        for c, d in segs:
            for p, q in ((c, d), (d, c)):
                for n, b, pad, came in where.get((p[0] // cell, p[1] // cell), ()):
                    if _to_box(p, b) <= pad < _to_box(q, b) and q != came:
                        out[n].append((p, q))
                        if len(todo.setdefault(n, [])) < 12:
                            todo[n].append(((q[0], q[1], q[0], q[1]), 0.5, p))
    return out


def _to_box(p: Point, b: Sequence[float]) -> float:
    return math.hypot(max(b[0] - p[0], 0.0, p[0] - b[2]), max(b[1] - p[1], 0.0, p[1] - b[3]))


def once(make: Callable[[], Any]) -> Callable[[], Any]:
    """What `make` gives, made when it is first asked for."""
    held: List[Any] = []

    def get() -> Any:
        if not held:
            held.append(make())
        return held[0]
    return get


class _By:
    """Things by the points they stand at, so that only those near a place are looked at."""

    def __init__(self, things: Iterable[Tuple[Point, Any]], cell: float = 48.0):
        self.cell, self.at = cell, {}
        for n, (p, x) in enumerate(things):
            self.at.setdefault((int(p[0] // cell), int(p[1] // cell)), []).append((n, x))

    def near(self, p: Point, r: float) -> List[Any]:
        """All that stand no farther than `r` from `p`, and some that do, in the order they were given."""
        c = self.cell
        return [x for _n, x in sorted((t for i in range(int((p[0] - r) // c), int((p[0] + r) // c) + 1) for j in range(int((p[1] - r) // c), int((p[1] + r) // c) + 1)
                                       for t in self.at.get((i, j), ())), key=lambda t: t[0])]


def _a_walls(p: Point, q: Point, walls: Any, ppi: float) -> bool:
    """The line is one of the two faces of a wall: another one of its weight runs beside it, as far as a wall is thick."""
    n = math.dist(p, q)
    u, hits = ((q[0] - p[0]) / n, (q[1] - p[1]) / n), 0
    for t in (0.25, 0.5, 0.75):
        m = (p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t)
        here = []
        for a, b, w, long in walls.near(m, 14.0 * ppi):
            if abs((b[0] - a[0]) * u[1] - (b[1] - a[1]) * u[0]) <= 0.07 * long:
                s = sorted((e[0] - m[0]) * u[0] + (e[1] - m[1]) * u[1] for e in (a, b))
                if s[0] <= 0 <= s[1]:
                    here.append((abs((a[0] - m[0]) * u[1] - (a[1] - m[1]) * u[0]), w))
        own = max((w for off, w in here if off <= 0.5 * ppi), default=None)
        hits += own is not None and any(2.5 * ppi <= off <= 14.0 * ppi and (w == own or abs(w - own) <= 0.2 * own) for off, w in here)
    return hits >= 2


def led_to(lines: Sequence[Sequence[Tuple[Point, Point]]], found: Sequence[Dict[str, Any]], ppi: float, walls: Callable[[], Any]) -> List[Optional[int]]:
    """For each text, the one opening its lines lead to: one ends at its leaf or in its doorway, and runs along neither. The lines of a door
    itself, its leaf and its swing, lead nowhere, and those of a wall (`walls`: the lines of the sheet, plan_door_leaves._Walls) do not either."""
    from lib import plan_door_leaves as dl
    at: List[Tuple[int, Point, Point, float]] = []
    for i, o in enumerate(found):
        way = o.get("hinges") if o.get("n") == 2 else dl._doorway(o) if o.get("leaves") else o.get("gap")
        at += [(i, a, b, math.dist(a, b)) for a, b in [(lf["a"], lf["b"]) for lf in o.get("leaves") or []] + ([tuple(way)] if way else [])]
    swings = [(h, lf["len"]) for o in found for lf in o.get("leaves") or [] for h in ([lf["hinge"]] if lf.get("hinge") else [lf["a"], lf["b"]])]
    lies, turns = _By((t[1], t) for t in at), _By((t[0], t) for t in swings)
    most = 1.5 * (max([t[3] for t in at] + [t[1] for t in swings], default=0.0) + 4 * ppi)      # to a corner of the square that is looked at

    def a_doors(p: Point, q: Point) -> bool:
        return any(dl._seg_dist(p, a, b) <= 2.5 * ppi and dl._seg_dist(q, a, b) <= 2.5 * ppi for _i, a, b, _long in lies.near(p, most) if abs(p[0] - a[0]) < _long + 3 * ppi and abs(p[1] - a[1]) < _long + 3 * ppi) \
            or any(abs(math.dist(p, h) - long) <= 1.5 * ppi and abs(math.dist(q, h) - long) <= 1.5 * ppi for h, long in turns.near(p, most))
    out: List[Optional[int]] = []
    for pieces in lines:
        to = {i for p, q in pieces if not a_doors(p, q) for i, a, b, long in lies.near(q, most)
              if abs(q[0] - a[0]) < long + 4 * ppi and abs(q[1] - a[1]) < long + 4 * ppi and dl._seg_dist(q, a, b) <= 4.0 * ppi and dl._seg_dist(p, a, b) > 8.0 * ppi
              and abs((q[0] - p[0]) * (b[1] - a[1]) - (q[1] - p[1]) * (b[0] - a[0])) > 0.25 * math.dist(p, q) * long and not _a_walls(p, q, walls(), ppi)}
        out.append(to.pop() if len(to) == 1 else None)
    return out


# ── a doorway with no leaf ─────────────────────────────────────────────────

class _Bare:
    """The doorways of the sheet that no read door stands in, looked for round one place at a time: a cased opening, a pocket door, a leaf
    that could not be read. Two ends of one wall that face each other a door's width apart, with no wall between them."""

    def __init__(self, found: Sequence[Dict[str, Any]], walls: Any, ppi: float, texts: Sequence[Point] = ()):
        from lib import plan_door_leaves as dl
        self.texts: Dict[Tuple[int, int], List[Point]] = {}
        for t in texts:
            self.texts.setdefault((int(t[0] // 40), int(t[1] // 40)), []).append(t)
        self.ppi, self.walls = ppi, walls
        self.leaves = [(o, lf) for o in found for lf in o.get("leaves") or []]
        self.ways = _By((e, w) for w in (dl._doorway(o) if o.get("n") == 1 else o.get("hinges") for o in found if o.get("leaves")) if w for e in w)
        self.tips = _By((e, (lf["a"], lf["b"])) for _o, lf in self.leaves for e in (lf["a"], lf["b"]))
        weights = sorted(dl._weight_of(lf, self.walls) for _o, lf in self.leaves)
        self.weight = 0.95 * weights[len(weights) // 2] if weights else math.inf
        self.ends: Dict[Tuple[Point, Point], List[Tuple[Tuple[Point, Point], bool]]] = {}

    def near(self, p: Point) -> List[Tuple[Point, Point]]:
        """The leafless doorways a mark at `p` may stand at, each once."""
        from lib import plan_door_leaves as dl
        out: List[Tuple[Tuple[Point, Point], bool]] = []
        for a, b, w, n in self.walls.near(p, dl.TAG_REACH_IN * self.ppi) if self.weight < math.inf else ():
            if w < self.weight or not dl.THICK_IN[1] * self.ppi < n <= dl.CAP_IN[1] * self.ppi:        # as thin as a leaf is a leaf's end
                continue
            if (a, b) not in self.ends:
                self.ends[(a, b)] = self._from(a, b, n)
            out += self.ends[(a, b)]
        out.sort(key=lambda g: math.dist(*g[0]))    # of two that lie in each other the narrow one: a frame draws two lines at each end
        return [g for n, (g, stood_in) in enumerate(out) if not stood_in and not any(_one_gap(g, h) for h, _in in out[:n])]

    def _from(self, a: Point, b: Point, n: float) -> List[Tuple[Tuple[Point, Point], bool]]:
        """[(the doorway that runs from this end of a wall to the one it faces, a door that was read stands in it)]."""
        from lib import plan_door_leaves as dl
        c, out = _mid((a, b)), []
        for u in (((b[1] - a[1]) / n, (a[0] - b[0]) / n), ((a[1] - b[1]) / n, (b[0] - a[0]) / n)):
            if not self._runs_on(a, b, (-u[0], -u[1])):
                continue
            far = sorted(self.walls.jambs(c, u, 2.0 * self.ppi, DOORWAY_IN[1] * self.ppi, u, self.weight))
            far = [x for x in far if not x[1] or x[3] - x[2] > dl.THICK_IN[1] * self.ppi and self._runs_on(
                *((c[0] + u[0] * x[0] - u[1] * t, c[1] + u[1] * x[0] + u[0] * t) for t in x[2:]), u)]
            far = [s for s, _cap, _lo, _hi in far if s >= DOORWAY_IN[0] * self.ppi] if not far or far[0][0] >= DOORWAY_IN[0] * self.ppi else []
            if far:
                gap = (c, (c[0] + u[0] * far[0], c[1] + u[1] * far[0]))
                if not self._walled(gap, u, far[0], n):
                    out.append((gap, any(self._stands_in(o, lf, gap) for o, lf in self.leaves)))
        return out

    def _runs_on(self, a: Point, b: Point, away: Point) -> bool:
        """The end of a wall: both faces of the wall run on from it, longer than half the wall is thick. The side of a short piece of wall is none:
        not the one between two doors, whose wall runs the way its doors stand in it. A leaf that stands open at it is no face of it. And no box
        that is drawn round a text."""
        from lib import plan_door_leaves as dl
        m, half = _mid((a, b)), math.dist(a, b) / 2
        for t in (t for i in (-1, 0, 1) for j in (-1, 0, 1) for t in self.texts.get((int(m[0] // 40) + i, int(m[1] // 40) + j), ())):
            x, y = t[0] - m[0], t[1] - m[1]
            if 0 < x * away[0] + y * away[1] <= 2 * dl.TAG_SYMBOL_PT and abs(x * away[1] - y * away[0]) < half:
                return False
        along = any(min(math.dist(e, s) for e in way for s in (a, b)) <= 2 * half
                    and abs((way[1][0] - way[0][0]) * away[0] + (way[1][1] - way[0][1]) * away[1]) <= 0.2 * math.dist(*way) for way in self.ways.near(m, 3 * half))
        least = max(dl.FACE_IN * self.ppi, 4 * half if along else half)
        leaves = [lf for lf in self.tips.near(m, 2 * half + 6.0 * self.ppi) if min(math.dist(e, m) for e in lf) <= 2 * half + 6.0 * self.ppi]
        return all(any(w >= self.weight and not any(dl._seg_dist(p, *lf) <= 2.0 * self.ppi and dl._seg_dist(q, *lf) <= 2.0 * self.ppi for lf in leaves)
                       and abs((q[0] - p[0]) * away[1] - (q[1] - p[1]) * away[0]) <= 0.07 * n and dl._seg_dist(end, p, q) <= 1.5 * self.ppi
                       and max((e[0] - end[0]) * away[0] + (e[1] - end[1]) * away[1] for e in (p, q)) >= least
                       for p, q, w, n in self.walls.near(end, 2.0 * self.ppi)) for end in (a, b))

    def _walled(self, gap: Tuple[Point, Point], u: Point, wide: float, thick: float) -> bool:
        """A face of the wall runs on across the middle: a niche, or a stove before a wall."""
        m = _mid(gap)
        for a, b, w, n in self.walls.near(m, thick):
            if w < self.weight or n < 0.6 * wide or abs((b[0] - a[0]) * u[1] - (b[1] - a[1]) * u[0]) > 0.07 * n:
                continue
            s = sorted((q[0] - m[0]) * u[0] + (q[1] - m[1]) * u[1] for q in (a, b))
            if s[0] < -0.25 * wide and s[1] > 0.25 * wide and abs((a[1] - m[1]) * u[0] - (a[0] - m[0]) * u[1]) <= thick / 2 + 0.5 * self.ppi:
                return True
        return False

    def _stands_in(self, o: Dict[str, Any], lf: Dict[str, Any], gap: Tuple[Point, Point]) -> bool:
        """A door that was read stands in this doorway: its own is there, or, where it is not known which one is its own, one end of the leaf is at
        it. Either end: the one the swing seems to be drawn round is not proven to be the hinge where no doorway was found from it."""
        from lib import plan_door_leaves as dl
        wide, way = math.dist(*gap), dl._doorway(o) if o.get("n") == 1 else o.get("hinges")
        if way:
            return math.dist(_mid(way), _mid(gap)) <= 0.4 * wide
        return min(dl._seg_dist(h, *gap) for h in (lf["a"], lf["b"])) <= 7.0 * self.ppi and abs(lf["len"] * o.get("n", 1) - wide) <= 0.35 * wide


def _mid(g: Sequence[Point]) -> Point:
    return (g[0][0] + g[1][0]) / 2, (g[0][1] + g[1][1]) / 2


def _one_gap(g: Tuple[Point, Point], h: Tuple[Point, Point]) -> bool:
    return math.dist(_mid(g), _mid(h)) <= 0.4 * min(math.dist(*g), math.dist(*h))


def place_marks(found: Sequence[Dict[str, Any]], drawings: Any, ppi: float, texts: Sequence[Point] = ()) -> List[Dict[str, Any]]:
    """The openings with each mark at the doorway it stands at: first the marks whose door was not read, then the ones that were given
    round a corner (settle_marks), then the ones whose own doorway has no leaf (own_doorways). `texts`: where words stand on the sheet."""
    from lib import plan_door_leaves as dl
    walls = once(lambda: dl._Walls(drawings or [], ppi))
    found = _follow(found, drawings, ppi, walls)
    bare = once(lambda: _Bare(found, walls(), ppi, texts))
    return _with_other_leaf(own_doorways(settle_marks(own_doorways(found, ppi, bare, True), ppi), ppi, bare), ppi, walls)


def _with_other_leaf(found: List[Dict[str, Any]], ppi: float, walls: Callable[[], Any]) -> List[Dict[str, Any]]:
    """The openings, each marked door told of the leaf of another width that is hung in the same opening ("other": which of them it is): the two
    are hinged as far apart as they are wide together, shut toward each other, and the wall is open from hinge to hinge, with no jamb between.
    The width of one of them is not the width of the door the mark names."""
    from lib import plan_door_leaves as dl
    ones = [(i, o["leaves"][0]) for i, o in enumerate(found) if o.get("n") == 1 and len(o.get("leaves") or []) == 1 and not o.get("sliding")]
    by_end = _By((e, (i, lf)) for i, lf in ones for e in (lf["a"], lf["b"]))
    weight: Callable[[], float] = once(lambda: 0.95 * sorted(dl._weight_of(lf, walls()) for _i, lf in ones)[len(ones) // 2])
    slack = 5.0 * ppi

    def ends(o: Dict[str, Any], lf: Dict[str, Any]) -> List[Tuple[Point, Point]]:
        hinge = o["way"][0] if o.get("way") else lf.get("hinge")
        return [(h, t) for h, t in ((lf["a"], lf["b"]), (lf["b"], lf["a"])) if hinge is None or math.dist(h, hinge) <= 0.01]

    def one_opening(o: Dict[str, Any], lf: Dict[str, Any], x: Dict[str, Any], lx: Dict[str, Any]) -> bool:
        wide = lf["len"] + lx["len"]
        for h, t in ends(o, lf):
            for h2, t2 in ends(x, lx):
                d = math.dist(h, h2)
                if abs(d - wide) > slack:
                    continue
                u = ((h2[0] - h[0]) / d, (h2[1] - h[1]) / d)
                a, b = [((q[0] - p[0]) * u[0] + (q[1] - p[1]) * u[1], (q[1] - p[1]) * u[0] - (q[0] - p[0]) * u[1]) for p, q in ((h, t), (h2, t2))]
                if a[0] < -0.5 * lf["len"] or b[0] > 0.5 * lx["len"] or a[1] * b[1] < 0:
                    continue                        # they open to two sides, or away from each other
                if min(abs(a[1]) / lf["len"], abs(b[1]) / lx["len"]) < STANDS_OPEN:
                    continue                        # one lies in the line of the wall: a face of the wall
                if any(leaf.get("shut") and (leaf["shut"][0] - p[0]) * w[0] + (leaf["shut"][1] - p[1]) * w[1] < 0.9 * math.dist(leaf["shut"], p)
                       for leaf, p, w in ((lf, h, u), (lx, h2, (-u[0], -u[1])))):
                    continue                        # its swing shuts another way
                if dl._gap_from(walls(), h, u, d - slack, d + 7.0 * ppi, weight()) and not any(
                        dl._gap_from(walls(), p, w, 0.85 * n, n + 7.0 * ppi, weight()) for p, w, n in ((h, u, lf["len"]), (h2, (-u[0], -u[1]), lx["len"]))):
                    return True
        return False
    for i, lf in ones:
        o = found[i]
        if not o.get("tags"):
            continue
        near = {k: lx for e in (lf["a"], lf["b"]) for k, lx in by_end.near(e, 2.2 * lf["len"] + slack) if k != i and not found[k].get("tags") and abs(lx["len"] - lf["len"]) > 2.0 * ppi}
        other = next((k for k, lx in near.items() if one_opening(o, lf, found[k], lx)), None)
        if other is not None:
            o["other"] = other
    return found


def _follow(found: Sequence[Dict[str, Any]], drawings: Any, ppi: float, walls: Callable[[], Any]) -> List[Dict[str, Any]]:
    """The openings, with a mark whose door was not read given to the door with no mark that a line leads to from it, and each mark that a
    line leads from to its own door told so ("led")."""
    from lib import plan_door_leaves as dl
    out = [dict(o) for o in found]
    at = {i: (float(o["tags"][0]["x"]), float(o["tags"][0]["y"])) for i, o in enumerate(out) if len(o.get("tags") or []) == 1 and o["tags"][0].get("x") is not None}
    far = [i for i, p in at.items() if not out[i].get("leaves") or reach(out[i], ppi)(p) > NO_NEARER_IN]
    gone = set()
    for i, to in zip(far, led_to(leaders([at[i] * 2 for i in far], [dl.TAG_SYMBOL_PT] * len(far), drawings), out, ppi, walls) if far else ()):
        if to == i or to is not None and not out[i].get("leaves") and out[to].get("leaves") and not out[to].get("tags"):
            out[to]["tags"] = [dict(out[i]["tags"][0], led=True)]
            gone |= {i} - {to}
    return [o for i, o in enumerate(out) if i not in gone]


def own_doorways(found: Sequence[Dict[str, Any]], ppi: float, bare: Callable[[], _Bare], unread: bool = False) -> List[Dict[str, Any]]:
    """The openings, with the doorways that no read door stands in and that a mark stands at ("gap": from one end of the wall to the other):
    the mark's own, where it stands clearly nearer to that one than to any door, though the reader of the doors gave it to another one;
    and one with no mark, where it stands about as near to it. `unread`: only the marks that have no door."""
    out = [dict(o) for o in found]
    marks = []
    for i, o in enumerate(out):
        if len(o.get("tags") or []) == 1 and o["tags"][0].get("x") is not None and not o["tags"][0].get("led") and not o.get("gap") and not (unread and o.get("leaves")):
            p = (float(o["tags"][0]["x"]), float(o["tags"][0]["y"]))
            now = reach(o, ppi)(p) if o.get("leaves") else math.inf
            if now > NO_NEARER_IN:
                marks.append((now, i, p))
    if not marks:
        return out
    gaps: List[Tuple[Point, Point]] = [o["gap"] for o in out if o.get("gap")]
    has = set(range(len(gaps)))
    cost: Dict[Tuple[int, int], float] = {}
    for now, i, p in marks:
        for g in bare().near(p):
            k = next((k for k, h in enumerate(gaps) if _one_gap(g, h)), len(gaps))
            if k == len(gaps):
                gaps.append(g)
            cost[(i, k)] = reach({"leaves": [], "gap": gaps[k]}, ppi)(p)
    idle = [o for o in out if o.get("leaves") and not o.get("tags")]
    home: Dict[int, int] = {}
    for c, i, k in sorted((c, i, k) for (i, k), c in cost.items()):
        now, _i, p = next(m for m in marks if m[1] == i)
        others = [now] + [c2 for (i2, k2), c2 in cost.items() if i2 == i and k2 != k and k2 not in home.values() and k2 not in has] + [reach(o, ppi)(p) for o in idle]
        if i in home or k in home.values() or k in has or c > FAR_IN / 2 or AS_GOOD * c + AS_GOOD_IN >= min(others):
            continue
        home[i] = k
    for i, k in home.items():
        t = out[i]["tags"][0]
        if out[i].get("leaves"):
            out[i]["tags"] = []
            out.append({"leaves": [], "n": 1, "centre": (t["x"], t["y"]), "box": (t["x"] - 12, t["y"] - 12, t["x"] + 12, t["y"] + 12), "drawn_in": None, "width_in": None,
                        "why": None, "sliding": False, "tags": [t], "gap": gaps[k]})
        else:
            out[i]["gap"] = gaps[k]
    for k, g in enumerate(gaps if not unread else ()):      # one no mark is surely at: whose it is, is weighed
        if k not in home.values() and k not in has and any(k2 == k and i not in home for i, k2 in cost):
            m = _mid(g)
            out.append({"leaves": [], "n": 1, "centre": m, "box": (m[0] - 12, m[1] - 12, m[0] + 12, m[1] + 12), "drawn_in": None, "width_in": None, "why": None, "sliding": False,
                        "tags": [], "gap": g})
    return out


# ── one way to read the drawing against another ────────────────────────────

def _rings(start: int, placed: Dict[int, int], cost: Dict[Tuple[int, int], float], loose: Sequence[int], free: Sequence[int], most: float
           ) -> Iterable[Tuple[List[Tuple[int, int]], float]]:
    """Every way to move the thing `start` off its place that costs `most` at the most: to a place that has none, or to another thing's, which
    then moves on, and so on, RING things at the most; the last of them to the first one's place or to a free one; or away, for
    a thing that has no place yet. [(the moves, what they cost)]."""
    at = {i: j for j, i in placed.items()}
    home = placed[start]
    for l in loose:                                 # a thing with no place comes for it, and this one is then the one without
        if (l, home) in cost and cost[(l, home)] <= most:
            yield [(l, home)], cost[(l, home)]

    def go(j: int, moves: List[Tuple[int, int]], spent: float) -> Iterable[Tuple[List[Tuple[int, int]], float]]:
        for (j2, i), c in by_thing.get(j, ()):
            if i == placed[j] or spent + c > most or any(i == i2 for _j, i2 in moves):
                continue
            now = moves + [(j2, i)]
            if i == home or i in free:
                yield now, spent + c
            elif i in at and len(now) < RING and at[i] != start:
                yield from go(at[i], now, spent + c)
    by_thing: Dict[int, List[Tuple[Tuple[int, int], float]]] = {}
    for key, c in cost.items():
        by_thing.setdefault(key[0], []).append((key, c))
    yield from go(start, [], 0.0)


def _now(moves: Sequence[Tuple[int, int]], start: int, placed: Dict[int, int], cost: Dict[Tuple[int, int], float]) -> float:
    """What the things that move cost where they are now."""
    return sum(cost.get((j, placed[j]), math.inf) for j in {start} | {j for j, _i in moves if j in placed})


def settle_marks(found: Sequence[Dict[str, Any]], ppi: float) -> List[Dict[str, Any]]:
    """The openings with their marks given again where the reader of the doors gave them round a corner: two marks or more, each beside
    another one's leaf, change doors when all of them together then stand much nearer to their doorways. How many
    doors have a mark, and which doors have one, stays as it was."""
    out = [dict(o) for o in found]
    placed = {i: i for i, o in enumerate(out) if len(o.get("tags") or []) == 1 and o.get("leaves") and o["tags"][0].get("x") is not None}
    cost = _tag_costs(out, [(i, out[i]["tags"][0]) for i in placed], list(placed), ppi)
    for _ in range(len(placed)):
        best = None
        for t in placed:
            for moves, c in _rings(t, placed, cost, (), (), 2 * FAR_IN):
                old = _now(moves, t, placed, cost)
                if AS_GOOD * c + AS_GOOD_IN < old and (best is None or old - c > best[0]):
                    best = (old - c, moves)
        if not best:
            break
        placed.update(dict(best[1]))
    tags = {t: out[t]["tags"] for t in placed}
    for t, i in placed.items():
        out[i]["tags"] = tags[t]
    # a mark whose door is not read, and a door that has no mark: where that mark stands much nearer to a door that has another one's
    # mark, and that other one to the door with none, or to the door of a third one, and so on to the door with none, they change
    unread = [s for s, o in enumerate(out) if o.get("leaves") == [] and not o.get("gap") and len(o.get("tags") or []) == 1 and o["tags"][0].get("x") is not None]
    idle = [i for i, o in enumerate(out) if o.get("leaves") and not o.get("tags")]
    if not (unread and idle):
        return out
    for s in unread:
        cost, at = _tag_costs(out, [(i, out[i]["tags"][0]) for i in [*placed, s]], [*placed, *idle], ppi), out[s]["tags"][0]
        better = None
        for moves, c in _rings(s, {**{i: i for i in placed}, s: s}, cost, (), idle, 2 * FAR_IN):
            old = sum(cost.get((i, i), math.inf) for i, _to in moves[1:]) + reach(out[moves[-1][1]], ppi)((float(at["x"]), float(at["y"])))
            if len(moves) > 1 and AS_GOOD * c + AS_GOOD_IN < old and (better is None or old - c > better[0]):
                better = (old - c, moves)
        if better:
            held = {i: out[i]["tags"] for i, _to in better[1]}
            for i, to in better[1][:-1]:
                out[to]["tags"] = held[i]
            out[s]["tags"] = held[better[1][-1][0]]             # the last of them is the one whose door has no mark
            out[s]["centre"] = (float(out[s]["tags"][0]["x"]), float(out[s]["tags"][0]["y"]))
    return out


def _tag_costs(found: Sequence[Dict[str, Any]], tags: Sequence[Tuple[int, Dict[str, Any]]], places: Sequence[int], ppi: float) -> Dict[Tuple[int, int], float]:
    near = {i: reach(found[i], ppi) for i in places}
    out = {}
    for t, tag in tags:
        p = (float(tag["x"]), float(tag["y"]))
        for i in places if not tag.get("led") else [t]:         # a line leads from the mark to its door
            if math.dist(p, _middle(found[i])) <= 2 * FAR_IN * ppi:
                c = near[i](p) if not tag.get("led") else BY_A_MARK_IN
                if c <= FAR_IN:
                    out[(t, i)] = c
    return out


def weigh(found: Sequence[Dict[str, Any]], got: Sequence[Dict[str, Any]], taken: Dict[int, int], block: Dict[int, int], by_tag: Dict[int, int],
          near: Sequence[int], loose: Sequence[Point], drawn_so: Callable[[int, int], bool], ppi: float,
          off: Callable[[int, int], float], gaps: Dict[int, float]) -> Dict[int, Set[int]]:
    """{the opening a figure was given to: the other openings it may be the width of; -1 for a mark whose door is not read}.
    `got`: the figures; `taken`: {figure: opening}; `block`: {figure: the opening whose mark it is typed with, as one block}; `by_tag`: the same
    where the mark is only near; `near`: the figures near any door; `loose`: where the marks stand whose door was not found; `off`: how
    far a leaf is drawn from what a figure says (inches); `gaps`: {figure: how far it is from the letters of the mark it is typed with}."""
    has = {i: j for j, i in taken.items()}
    doors = [i for i, o in enumerate(found) if o.get("leaves") or o.get("gap")]
    unread = [i for i, o in enumerate(found) if o.get("leaves") == [] and o.get("tags") and not o.get("gap")]
    dist = {i: reach(found[i], ppi) for i in doors}
    name = [next((str(t["text"]) for t in o.get("tags") or []), "") for o in found]
    out: Dict[int, Set[int]] = {}

    def in_its_swing(j: int, i: int, i2: int) -> bool:
        """The figure stands in the swing of the one, whose leaf is drawn as wide, and out of the other's."""
        return drawn_so(j, i) and _shuts(found[i]) and swept(found[i], got[j]["at"]) <= 0.01 and swept(found[i2], got[j]["at"]) > 3 * ppi

    def told(i: int) -> Optional[float]:
        return got[has[i]]["v"] if i in has else None
    # 1. the figure and the doors
    cost: Dict[Tuple[int, int], float] = {}
    for j in near:
        if got[j]["clear"] or got[j]["doubt"] or got[j]["bare"] and j not in taken:
            continue
        for i in {*doors, block.get(j, doors[0] if doors else 0)}:
            own = block.get(j) == i
            if not own and (i not in dist or math.dist(got[j]["at"], _middle(found[i])) > 2 * FAR_IN * ppi):
                continue
            c = dist[i](got[j]["at"]) if i in dist else math.inf
            if by_tag.get(j) == i:
                c = min(c, BY_A_MARK_IN)
            if own:                                 # as near as it stands to the mark it is typed with
                c = min(c, gaps.get(j, 0.0) / ppi)
            if own or c <= FAR_IN:
                cost[(j, i)] = c
    free = [i for i in doors if i not in has]
    spare = [j for j in near if j not in taken]
    for j, i in taken.items():
        if (j, i) not in cost:
            continue
        for moves, c in _rings(j, taken, cost, spare, free, AS_GOOD * RING * FAR_IN):
            ends = dict((i2, j2) for j2, i2 in moves)
            if i in ends and abs(got[ends[i]]["v"] - got[j]["v"]) < 0.01:
                continue                            # the door is told the same either way
            to = next((i2 for j2, i2 in moves if j2 == j), None)
            if to is None or name[to] and name[to] == name[i]:
                continue                            # one more figure at the door itself is weighed where it is read; two doors of a type are one size
            nearer = cost.get((j, to), math.inf) < cost[(j, i)]         # what is printed right at the other door is that one's, or it is not known whose
            if in_its_swing(j, i, to) and not nearer:
                continue
            old = _now(moves, j, taken, cost)
            now = [(j2, taken[j2]) for j2 in {j} | {x for x, _i in moves if x in taken}]
            now_fits = all(drawn_so(j2, i2) for j2, i2 in now) and sum(off(j2, i2) for j2, i2 in now) + BETTER_IN <= sum(off(j2, i2) for j2, i2 in moves)
            its = nearer or by_tag.get(j) == to or swept(found[to], got[j]["at"]) <= 0.01 and not (_shuts(found[i]) and swept(found[i], got[j]["at"]) <= 3 * ppi)
            if now_fits and not its and not all(drawn_so(j2, i2) for j2, i2 in moves):
                continue                            # the leaves say it, and the figure stands neither by the other door's mark nor in its swing, nor nearer to it
            if c <= AS_GOOD * old + AS_GOOD_IN:
                out.setdefault(i, set()).add(to)
        if j not in block and not drawn_so(j, i):   # a mark whose door is not read stands as near
            near_it = AS_GOOD * cost[(j, i)] + AS_GOOD_IN
            whose = {-1} if any(math.dist(got[j]["at"], p) / ppi <= near_it for p in loose) else set()
            whose |= {s for s in unread if name[s] != name[i] and math.dist(got[j]["at"], _middle(found[s])) / ppi <= near_it}
            if whose:
                out.setdefault(i, set()).update(whose)
    # 2. the mark and the doors: a figure typed with the mark is the mark's, whichever leaf that is
    tags = {i: i for i in doors if len((o := found[i]).get("tags") or []) == 1 and o["tags"][0].get("x") is not None}
    costs = _tag_costs(found, [(i, found[i]["tags"][0]) for i in tags], doors, ppi)
    idle = [i for i in doors if not found[i].get("tags")]
    for i in tags:
        if i not in has or has[i] in block or (i, i) not in costs:
            continue
        for moves, c in _rings(i, tags, costs, (), idle, AS_GOOD * RING * FAR_IN):
            to = next(i2 for t, i2 in moves if t == i)
            came = next((t for t, i2 in moves if i2 == i), None)
            if came is not None and name[came] == name[i] or told(to) == told(i):
                continue
            if c <= AS_GOOD * _now(moves, i, tags, costs) + AS_GOOD_IN:
                out.setdefault(i, set()).add(came if came is not None else to)
        near_i = dist[i]
        held = [(p, -1) for p in loose] + [(_middle(found[s]), s) for s in unread if name[s] != name[i]]
        whose = {n for p, n in held if near_i(p) <= AS_GOOD * costs[(i, i)] + AS_GOOD_IN}
        if whose:
            out.setdefault(i, set()).update(whose)
    # a figure at a door with no mark: the marks whose door is not read and that stand as near to it as any other may name it
    for i in has:
        off = {s: dist[i](_middle(found[s])) for s in unread} if i in dist and not name[i] else {}
        whose = {s for s, d in off.items() if d <= min(FAR_IN / 2, AS_GOOD * min(off.values()) + AS_GOOD_IN)}
        if whose:
            out.setdefault(i, set()).update(whose)
    for i, whose in out.items():
        whose |= {s for i2 in whose if i2 in dist and not name[i2] for s in unread if dist[i2](_middle(found[s])) <= FAR_IN / 2}
    return out


# ── the verdict ────────────────────────────────────────────────────────────

def measured(d: Dict[str, Any], own: Dict[str, Any], could: Iterable[Optional[float]]) -> bool:
    """The leaf that is drawn at the door is as wide as the figure says, to MEASURED_IN, and nearer to it than to the schedule's size."""
    drawn = d.get("measures") or [w for w in [d.get("drawn_in")] if w]
    if not own.get("fits") or not drawn or min(abs(own["width_in"] - m) for m in drawn) > MEASURED_IN:
        return False
    off = abs(own["width_in"] - drawn[0])
    return all(off < min(abs(w - drawn[0]), abs(w / 2 - drawn[0]) if own["leaves"] == 2 else math.inf) for w in could if w and abs(w - own["v"]) > 0.01)


def measures(o: Dict[str, Any], found: Sequence[Dict[str, Any]]) -> List[float]:
    """The widths (inches) that a drawn leaf measures: its own length, or, on a sheet that leaves the frame's stops off its leaves, that and
    as much as three other doors at least, drawn as long, print beyond it; and the hole in the wall that it is short of by no more than its stops."""
    from lib import plan_door_leaves as dl
    long = o.get("drawn_in")
    if not long:
        return []
    more = sorted(x["width_in"] - x["drawn_in"] for x in found if x is not o and x.get("width_in") and x.get("drawn_in") and abs(x["drawn_in"] - long) <= 1.0)
    return [long + (more[len(more) // 2] if len(more) >= PROOF_DOORS else 0.0)] + [g for g in o.get("gaps") or [] if 0 < g - long <= dl.WIDTH_TOL_IN]


def not_its_own(d: Dict[str, Any], own: Dict[str, Any], could: Iterable[Optional[float]]) -> bool:
    """A figure as big as the schedule's size that is no print of it: other words stand on its line (an apartment's number, the height
    of a parapet), or on the next one, or a line runs along it, and the leaf does not measure it."""
    return bool(own.get("foreign") and own.get("on_line") or (own.get("foreign") or own.get("lined")) and not measured(d, own, could))


def kind_of(d: Dict[str, Any], own: Dict[str, Any], could: Iterable[Optional[float]]) -> str:
    """Which kind of reason `against` gives."""
    kinds = [k for k in ("foreign", "lined", "led") if own.get(k)] + (["narrow"] if own["width_in"] < NARROW_IN else [])
    return next((k for k in kinds if not measured(d, own, could)), "leaf" if d.get("uneven") else "beside" if own.get("beside") else "unpaired")


def against(d: Dict[str, Any], own: Dict[str, Any], could: Iterable[Optional[float]], vif: bool = True) -> str:
    """What stands against stating a printed figure as the door's own width, in words; "" when nothing does. `vif`: it would be
    ordered as it is; where the schedule has no such note a person is asked, with the place in a picture."""
    if own.get("foreign") and not measured(d, own, could):
        return f"{own['foreign']} is printed with it, so it may be the size of something else"
    if own.get("lined") and not measured(d, own, could):
        return "a line as long as that is drawn along it, so it may be the length of something else"
    if own.get("led") and not measured(d, own, could):
        return "it stands apart from the door, at the end of a line"
    if own["width_in"] < NARROW_IN and not measured(d, own, could):
        return "few doors are that narrow, and no leaf that wide is drawn there"
    if d.get("uneven"):
        return 'two leaves of two widths are drawn in that opening, about {}" and {}" wide'.format(*map(round, d["uneven"]))
    if own.get("shared"):
        return "it may be the next door's"
    if own.get("beside"):
        return f"{own['beside']} is printed at it too"
    if vif and d.get("unpaired"):
        return "whether the two leaves drawn there are one door or two is not certain"
    return ""
