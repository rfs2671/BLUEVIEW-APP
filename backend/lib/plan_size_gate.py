"""THE GATE: the one place every printed door size must pass before it is stated as a door's own.

    settle_marks(found, ppi)       a mark goes to the doorway it stands at, where one way of giving them is clearly the best
    foreign(...), tied(...)        the words with a figure that a door's own width does not have
    weigh(...)                     the other doors and marks that have as good a claim to a figure (for lib.plan_printed_widths)
    against(door, own, could)      "" when the figure is that door's confirmed width, else the reason it is not

A figure is CLEAN when its line holds nothing but a size and the words of DOOR_WORDS, which only a door's own width has. No list
says which words are bad: a word that is not known makes the figure unproven, and so does one on the line right over or under it.
An unproven figure is a door's width only where the leaf that is drawn there measures it; so is one that a line of its own length
is drawn along, whatever the line ends in.
A clean figure is a door's width when it is that door's ALONE: no other door, and no other mark, has as good a claim to it. Two
claims are weighed by how the drawing would read if they changed places: where that reads about as well, it is confirmed for
neither, unless the leaves that are drawn say which.
What does not pass is not dropped: the door keeps the schedule's size, and its line says that the size is to be confirmed, with
the figure, the place and the reason. Pure: no database, no network."""
from __future__ import annotations

import math
import re
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple

Point = Tuple[float, float]

#: THE CLOSED LIST: the words a door's own width can have beside it. Whatever is not here makes the figure unproven.
DOOR_WORDS = frozenset("W WD WIDE WIDTH DOOR DOORS LEAF LEAVES EA EACH PR PAIR DBL DOUBLE SGL SINGLE VIF TYP TYPICAL X BY".split())
#: words that belong to a size with a height in it: 2'-6" W x 6'-8" H
HEIGHT_WORDS = frozenset("H HT HIGH".split())
#: a length on the line of another one: the height of a W x H, or the same width once more
DOOR_HIGH_IN = (72.0, 120.0)
#: words on the line right over or under a figure, no farther than this many letter heights (from middle to middle), are tied to it;
#: and words on its own line, no farther from it than TIED_BESIDE
TIED_OVER, TIED_BESIDE = 1.8, 2.5
#: a mark and the figure typed right over, under or beside it, this many letter heights apart at most, are one block of text
ONE_BLOCK = 1.8
#: another way to read the drawing is as good when it costs no more than this many times as much, and this many inches
AS_GOOD, AS_GOOD_IN = 1.3, 4.0
#: a figure that stands by a door's mark is as near to that door as this (inches)
BY_A_MARK_IN = 4.0
#: a mark or a figure farther than this from a door (inches) has no claim to it
FAR_IN = 84.0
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
        v = pw.value_of(m.group(0))
        return " " if v is not None and (abs(v - value) < 0.01 or DOOR_HIGH_IN[0] <= v <= DOOR_HIGH_IN[1]) else " \x00" + re.sub(r"\s", "\x01", m.group(0).strip()) + " "
    line = re.sub(rf"(?<![\d'\"/.]){pw._LONG}", size, line)
    for t in line.split():
        if t.startswith("\x00"):
            out.append(t[1:].replace("\x01", " "))
            continue
        p, word = _plain(t), re.sub(r"^\W+|\W+$|\.", "", t)     # W/D is no WD
        if not p or p in names or word in DOOR_WORDS or by and word in HEIGHT_WORDS or re.fullmatch(r"\(\s*2\s*\)", t):
            continue
        out.append(t)
    return [] if _plain("".join(out)) in names else out         # a mark that is written in two words: S 99


def tied(k: Dict[str, Any], lines: Sequence[Tuple[Any, Tuple[float, float, float, float], Sequence[Any]]], names: Set[str], marks_at: Sequence[Point]) -> List[str]:
    """The words of other lines of print that are tied to a figure: right over it, right under it, or next to it on its own line.
    `lines`: [(direction, (from, to, across, height), words)]; a mark (`marks_at`) is not one of them: whose mark it is, is weighed."""
    from lib import plan_printed_widths as pw
    s, e, across, h = pw._along(k["word"])
    a = pw._along(("", *k["all"], k["word"][5]))
    lo, hi = a[0], a[1]
    out: List[str] = []
    for way, (s2, e2, across2, h2), ws in lines:
        if way != k["word"][5] or any(w is k["word"] for w in ws):
            continue
        off, tall = abs(across2 - across), max(h, h2)
        over = 0.45 * h < off <= TIED_OVER * tall and s2 < hi and e2 > lo
        beside = off <= 0.45 * tall and max(s2 - hi, lo - e2) <= TIED_BESIDE * h
        if not (over or beside):
            continue
        ws = [w for w in ws if not any(w[1] - h <= x <= w[3] + h and w[2] - h <= y <= w[4] + h for x, y in marks_at)]
        out += foreign([pw.flat(w[0]) for w in ws], names, k["v"], True)
    return out


# ── how near a thing stands to a door ──────────────────────────────────────

def _turned(h: Point, tip: Point, deg: float) -> Point:
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    x, y = tip[0] - h[0], tip[1] - h[1]
    return h[0] + x * c - y * s, h[1] + x * s + y * c


def _swept(o: Dict[str, Any]) -> List[List[Point]]:
    """The ground each leaf of a door sweeps, from where it is drawn open to where it stands shut; a leaf whose way is not known sweeps both."""
    out = []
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
    way = o.get("hinges") if o.get("n") == 2 and o.get("hinges") else dl._doorway(o) if o.get("leaves") else None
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


def as_near(o: Dict[str, Any], p: Point, own: Point, ppi: float) -> bool:
    """A figure at `p` is about as near to the door as the one at `own`."""
    near = reach(o, ppi)
    return near(p) <= AS_GOOD * near(own) + AS_GOOD_IN


def stands_in(o: Dict[str, Any], p: Point, own: Point, ppi: float) -> bool:
    """A figure at `p` stands in the door's own swing, and the one at `own` out of it: no leaf's length makes that one the door's."""
    return _shuts(o) and swept(o, p) <= 0.01 and swept(o, own) > 3 * ppi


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
    unread = [s for s, o in enumerate(out) if o.get("leaves") == [] and len(o.get("tags") or []) == 1 and o["tags"][0].get("x") is not None]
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
        for i in places:
            if math.dist(p, _middle(found[i])) <= 2 * FAR_IN * ppi:
                c = near[i](p)
                if c <= FAR_IN:
                    out[(t, i)] = c
    return out


def weigh(found: Sequence[Dict[str, Any]], got: Sequence[Dict[str, Any]], taken: Dict[int, int], block: Dict[int, int], by_tag: Dict[int, int],
          near: Sequence[int], loose: Sequence[Point], drawn_so: Callable[[int, int], bool], ppi: float) -> Dict[int, Set[int]]:
    """{the opening a figure was given to: the other openings it may be the width of; -1 for a mark whose door is not read}.
    `got`: the figures; `taken`: {figure: opening}; `block`: {figure: the opening whose mark it is typed with, as one block}; `by_tag`: the same
    where the mark is only near; `near`: the figures near any door; `loose`: where the marks stand whose door was not found."""
    has = {i: j for j, i in taken.items()}
    doors = [i for i, o in enumerate(found) if o.get("leaves")]
    unread = [i for i, o in enumerate(found) if o.get("leaves") == [] and o.get("tags")]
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
        for i in [block[j]] if j in block else doors:
            if not found[i].get("leaves"):
                cost[(j, i)] = 0.0
                continue
            if j not in block and math.dist(got[j]["at"], _middle(found[i])) > 2 * FAR_IN * ppi:
                continue
            c = dist[i](got[j]["at"])
            if by_tag.get(j) == i:
                c = min(c, BY_A_MARK_IN)
            if j in block or c <= FAR_IN:
                cost[(j, i)] = 0.0 if j in block else c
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
            if in_its_swing(j, i, to):
                continue
            old = _now(moves, j, taken, cost)
            now_fits = all(drawn_so(j2, taken[j2]) for j2 in {j} | {x for x, _i in moves if x in taken})
            its = by_tag.get(j) == to or swept(found[to], got[j]["at"]) <= 0.01 and not (_shuts(found[i]) and swept(found[i], got[j]["at"]) <= 3 * ppi)
            if now_fits and not its and not all(drawn_so(j2, i2) for j2, i2 in moves):
                continue                            # the leaves say it, and the figure stands neither by the other door's mark nor in its swing
            if c <= AS_GOOD * old + AS_GOOD_IN:
                out.setdefault(i, set()).add(to)
        if j not in block and not drawn_so(j, i):   # a mark whose door is not read stands as near
            near_it = AS_GOOD * cost[(j, i)] + AS_GOOD_IN
            whose = {-1} if any(math.dist(got[j]["at"], p) / ppi <= near_it for p in loose) else set()
            whose |= {s for s in unread if name[s] != name[i] and math.dist(got[j]["at"], _middle(found[s])) / ppi <= near_it}
            if whose:
                out.setdefault(i, set()).update(whose)
    # 2. the mark and the doors: a figure typed with the mark is the mark's, whichever leaf that is
    tags = {i: i for i, o in enumerate(found) if len(o.get("tags") or []) == 1 and o.get("leaves") and o["tags"][0].get("x") is not None}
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
    """The leaf that is drawn at the door is as wide as the figure says, and nearer to it than to the schedule's size. A width and a
    height with a label near them on a line of its own ("label") are a door's size by themselves: there it is enough that the leaf agrees."""
    drawn = d.get("drawn_in")
    if not own.get("fits") or not drawn:
        return False
    if own.get("label"):
        return True
    off = abs(own["width_in"] - drawn)
    return all(off < min(abs(w - drawn), abs(w / 2 - drawn) if own["leaves"] == 2 else math.inf) for w in could if w)


def against(d: Dict[str, Any], own: Dict[str, Any], could: Iterable[Optional[float]], vif: bool = True) -> str:
    """What stands against stating a printed figure as the door's own width, in words; "" when nothing does. `vif`: it would be
    ordered as it is; where the schedule has no such note a person is asked, with the place in a picture."""
    if own.get("foreign") and not measured(d, own, could):
        return f"{own['foreign']} is printed with it, so it may be the size of something else"
    if own.get("lined") and not measured(d, own, could):
        return "a line as long as that is drawn along it, so it may be the length of something else"
    if own.get("shared"):
        return "it may be the next door's"
    if own.get("beside"):
        return f"{own['beside']} is printed at it too"
    if vif and d.get("unpaired"):
        return "whether the two leaves drawn there are one door or two is not certain"
    return ""
