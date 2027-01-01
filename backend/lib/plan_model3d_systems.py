"""THE PIPES, SPRINKLER LINES AND DUCTS OF THE 3D.

WHAT IS DRAWN. The lines that a plumbing, sprinkler or mechanical floor plan draws, where it draws them: plan position is the sheet's own, put on the
architect's plan by the registration that is stored with it (the caller's `place`, the rule of every other part). Which strokes of a plumbing sheet are pipe
and which are letters, ticks and fitting marks is decided by lib.plan_pipe_strokes, as for the clash check. One RUN is one connected line of one system on one
sheet. What is not drawn is refused by name, with its feet: nothing is dropped in silence.

HOW HIGH. A floor plan does not print it. Every run hangs as high as it can under the slab over its floor (lib.plan_model3d_heights), and says so.
No other reader looks at these heights: the clash check, the take-off and the sleeve drawing read the stored rows, never this file.

WHAT SYSTEM. The one the drawing gives: the layer of the line, the letter of a riser's tag. Where they do not agree, or give several, the part has none and says why.
WHAT SIZE. Only one that is printed for that very pipe. A run with none is a line of one standard width.

Pure: stored rows in, plain data out. Lengths are in the points of the plan (`ppf` a foot) until `tube` draws them."""
from __future__ import annotations

import hashlib
import math
import re
from collections import Counter, defaultdict
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from lib import plan_model3d_heights as HIGH, plan_pipe_strokes as PS, plan_sleeve_lacks as LA
from lib.plan_text import SHEET_LEAD

Pt = Tuple[float, float]

#: the plain names of the kinds this module makes
PIPE, SPRINKLER, DUCT = "pipe_run", "sprinkler_run", "duct_run"
KINDS = {PIPE: "pipe run", SPRINKLER: "sprinkler run", DUCT: "duct run", "sprinkler_riser": "sprinkler riser", "duct_riser": "duct riser",
         "electric_riser": "electric riser", "pipe_riser": "plumbing stack", "other_riser": "other riser"}
SYSTEMS = ("cold water", "hot water", "hot water return", "gas", "vent", "sanitary", "sanitary and vent", "storm", "drain", "sprinkler", "standpipe",
           "supply air", "return air", "exhaust air", "outside air")

#: a line with no size printed for it is drawn this wide (a 2 inch pipe; a 1-1/2 inch sprinkler line; a duct 8 inches wide)
STANDARD_FT = {PIPE: 2.375 / 12.0, SPRINKLER: 1.9 / 12.0, DUCT: 8.0 / 12.0}
#: a line may be drawn this far outside the walls of the floors and still be of this building (a pipe that leaves it)
OUTSIDE_FT = 6.0
#: two sheets of one floor draw one line when it lies within this of the other all along
SAME_LINE_FT = 0.25
#: the least piece of a run that is worth drawing on its own
LEAST_FT, STUB_FT = 0.1, 0.5

# ── runs ───────────────────────────────────────────────────────────────────────────────────────────────────────────────────

def length(p: Sequence[Pt]) -> float:
    return sum(math.dist(a, b) for a, b in zip(p, p[1:]))


def _plain_line(p: Sequence[Pt], off: float) -> List[Pt]:
    """The same line with the points left out that lie on it."""
    if len(p) < 3:
        return list(p)
    keep, todo = {0, len(p) - 1}, [(0, len(p) - 1)]
    while todo:
        a, b = todo.pop()
        far, at = off, None
        for i in range(a + 1, b):
            d = PS._near(p[i], p[a], p[b])
            if d > far:
                far, at = d, i
        if at is not None:
            keep.add(at)
            todo += [(a, at), (at, b)]
    return [p[i] for i in sorted(keep)]


class _Grid:
    """Pieces of line by the squares they touch."""

    def __init__(self, size: float):
        self.size, self.at = size, defaultdict(set)

    def add(self, a: Pt, b: Pt, what: Any):
        s, n = self.size, max(1, int(math.dist(a, b) / self.size * 2) + 1)
        for k in range(n + 1):
            x, y = a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n
            self.at[(int(x // s), int(y // s))].add(what)

    def near(self, p: Pt) -> set:
        i, j = int(p[0] // self.size), int(p[1] // self.size)
        return {w for x in (i - 1, i, i + 1) for y in (j - 1, j, j + 1) for w in self.at.get((x, y), ())}


def connected(lines: Sequence[Sequence[Pt]], circles: Sequence[Tuple[float, float, float]] = (), touch: float = PS.END_PT) -> List[List[int]]:
    """The lines of one system that are one run: an end of one lies on another, or both come to the same circle (a pipe that goes up or down there)."""
    up = list(range(len(lines) + len(circles)))

    def top(i):
        while up[i] != i:
            up[i] = up[up[i]]
            i = up[i]
        return i
    grid = _Grid(12.0)
    for n, p in enumerate(lines):
        for k in range(len(p) - 1):
            grid.add(p[k], p[k + 1], (n, k))
    round_ = _Grid(12.0)
    for n, (x, y, r) in enumerate(circles):
        round_.add((x - r, y), (x + r, y), n)
        round_.add((x, y - r), (x, y + r), n)
    for n, p in enumerate(lines):
        for q in (p[0], p[-1]):
            for m, k in grid.near(q):
                if m != n and top(m) != top(n) and PS._near(q, lines[m][k], lines[m][k + 1]) <= touch:
                    up[top(m)] = top(n)
            for c in round_.near(q):
                x, y, r = circles[c]
                if math.dist(q, (x, y)) <= r + touch:
                    up[top(len(lines) + c)] = top(n)
    by: Dict[int, List[int]] = defaultdict(list)
    for n in range(len(lines)):
        by[top(n)].append(n)
    return list(by.values())


def chained(lines: Sequence[Sequence[Pt]], touch: float = PS.END_PT) -> List[List[Pt]]:
    """Lines that meet end to end, two at a place, as one line: a bend is then drawn as a bend."""
    left = {i: list(p) for i, p in enumerate(lines)}
    ends = _Grid(4.0)
    for i, p in left.items():
        for q in (p[0], p[-1]):
            ends.add(q, q, i)

    def at(q):
        return [(i, k) for i in ends.near(q) if i in left for k in (0, -1) if math.dist(left[i][k], q) <= touch]
    out = []
    for i in range(len(lines)):
        if i not in left:
            continue
        p = left.pop(i)
        for turn in (0, 1):
            while True:
                got = at(p[-1])
                own = 1 if math.dist(p[0], p[-1]) <= touch else 0
                if len(got) != 1 or own:
                    break
                j, k = got[0]
                q = left.pop(j)
                p += (q if k == 0 else q[::-1])[1:]
            p.reverse()
        out.append(p)
    return out


def _pieces(row: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The pipes of a sheet's strokes. They follow from the strokes alone and take longer to tell than all the rest of a sheet, so a building that is made
    again because a person answered something does not work them out again. Nobody may change what comes back."""
    segs, curves = row.get("segments") or (), row.get("curves") or ()
    key = hashlib.sha256(repr((segs, curves)).encode("utf-8")).digest()
    got = _KEPT.pop(key, None)
    if got is None:
        got = PS.split(segs, curves)
    _KEPT[key] = got                                      # the one used last stands last
    while len(_KEPT) > KEPT_SHEETS:
        _KEPT.pop(next(iter(_KEPT)), None)
    return got


KEPT_SHEETS = 96
_KEPT: Dict[bytes, List[Dict[str, Any]]] = {}


def pipe_runs(row: Dict[str, Any], risers: Sequence[Dict[str, Any]], ppf: float) -> Dict[str, Any]:
    """The runs of one plumbing sheet's stored strokes, in the frame of the plan it is placed on.

    {"runs": [{"system", "lines", "feet"}], "left_out": [{"system", "why", "feet", "n"}], "feet": {system: feet of all lines that are pipe}}. `risers`: the
    circles [{"x", "y", "r"}] of the risers of this very sheet; a line that comes to one goes on to its middle, so that the two are seen to meet (that last bit
    is not in `feet`)."""
    fits = {k: [q for q in row.get(k) or () if _is_stroke(q)] for k in ("segments", "curves")}
    lost = sum(len(row.get(k) or ()) - len(v) for k, v in fits.items())
    pieces = _pieces(row if not lost else dict(row, **fits))
    marks = _Grid(12.0)
    for n, c in enumerate(risers):
        marks.add((c["x"] - c["r"], c["y"]), (c["x"] + c["r"], c["y"]), n)
        marks.add((c["x"], c["y"] - c["r"]), (c["x"], c["y"] + c["r"]), n)
    lines: Dict[Any, List[List[Pt]]] = defaultdict(list)
    circles: Dict[Any, List[Tuple[float, float, float]]] = defaultdict(list)
    feet: Counter = Counter()
    left: Dict[Tuple[Any, str], List[float]] = defaultdict(lambda: [0, 0.0])

    def leave(name, why, ft):
        left[(name, why)][0] += 1
        left[(name, why)][1] += ft

    def stub(some, ft):
        """A bit under half a foot, all of it at the circle of a riser: the end of the branch it is drawn with, not a line of its own."""
        return ft < STUB_FT and any(all(math.dist(q, (c["x"], c["y"])) <= 2.5 * c["r"] for p in some for q in p) for c in (risers[n] for n in marks.near(some[0][0])))
    for p in pieces:
        pts = [(float(x), float(y)) for x, y in p["points"]]
        nm, ft = p["name"], length(pts) / ppf
        if p["what"] == "collar":
            leave(nm, FITTING, ft)
            continue
        if p["what"] == "upright":
            circles[nm].append(p["circle"])
            continue
        feet[nm] += ft
        mid = pts[len(pts) // 2]
        if any(all(abs(math.dist(q, (risers[n]["x"], risers[n]["y"])) - risers[n]["r"]) <= max(1.0, 0.25 * risers[n]["r"]) for q in pts) for n in marks.near(mid)):
            leave(nm, RIM, ft)
            continue
        lines[nm].append(pts)
    runs = []
    for nm in sorted(lines, key=str):
        some, all_c = lines[nm], circles.get(nm, []) + [(c["x"], c["y"], c["r"]) for c in risers]
        for of in connected(some, all_c):
            mine = [some[i] for i in of]
            ft = sum(length(p) for p in mine) / ppf
            if ft < LEAST_FT or stub(mine, ft):
                leave(nm, BIT if ft < LEAST_FT else STUB, ft)
                continue
            got = [_plain_line(p, 0.15) for p in chained(mine)]
            for p in got:
                for end in (0, -1):
                    c = min((risers[n] for n in marks.near(p[end])), key=lambda c: math.dist(p[end], (c["x"], c["y"])), default=None)
                    if c and 0.3 < math.dist(p[end], (c["x"], c["y"])) <= c["r"] + 1.5 * PS.END_PT:
                        p.insert(0 if end == 0 else len(p), (c["x"], c["y"]))
            joints = [c for c in circles.get(nm, ()) if any(math.dist(p[e], c[:2]) <= c[2] + PS.END_PT for p in got for e in (0, -1))]
            on = [n for n, c in enumerate(risers) if any(HIGH._along(p, (c["x"], c["y"]))[0] <= c["r"] + 1.5 * PS.END_PT for p in got)]
            size, note = size_of_run(nm, [risers[n] for n in on], ends_of_path(got, [risers[n] for n in on]))
            runs.append({"system": nm, "lines": got, "feet": ft, "joints": joints, "size": size, "size_note": note})
    return {"runs": runs, "feet": dict(feet), "left_out": [{"system": s, "why": w, "n": n, "feet": ft} for (s, w), (n, ft) in left.items()] + ([{"system": None, "why": NO_POINTS, "n": lost, "feet": 0.0, "lost": True}] if lost else [])}


def _is_stroke(q: Any) -> bool:
    """Whether every number of a stored stroke is one."""
    try:
        return all(isinstance(v, str) or v is None and i > 3 or (_is_stroke(v) if isinstance(v, (list, tuple)) else number(v) is not None) for i, v in enumerate(q))
    except TypeError:
        return False


FITTING = "the mark of a fitting on a pipe, not a pipe"
RIM = "the circle of a riser, which is drawn as the riser"
STUB = "a stub under half a foot at the circle of a riser, part of the riser's own mark"
BIT = "shorter than an inch and tied to nothing"
OUTSIDE = "drawn outside the building's walls on that sheet, so it is not of this floor's plan"


def outside(lines: Sequence[Sequence[Pt]], box: Tuple[float, float, float, float], ppf: float) -> bool:
    """Whether nothing of a run lies within the walls of the building."""
    s = OUTSIDE_FT * ppf
    return all(max(p[0] for p in ln) < box[0] - s or min(p[0] for p in ln) > box[2] + s or max(p[1] for p in ln) < box[1] - s or min(p[1] for p in ln) > box[3] + s for ln in lines)


class Drawn:
    """The lines drawn so far on each floor, so that a line two sheets show is drawn once."""

    def __init__(self, ppf: float):
        self.off, self.grids, self.lines = SAME_LINE_FT * ppf, {}, {}

    def twice(self, level: str, system: Any, sheet: str, lines: Sequence[Sequence[Pt]]) -> Optional[str]:
        """The other sheet that draws all of this run (nine tenths of it), or None."""
        g = self.grids.get((level, system))
        if g is None:
            return None
        hit: Counter = Counter()
        n = 0
        for p in lines:
            for a, b in zip(p, p[1:]):
                k = max(1, int(math.dist(a, b) / (4 * self.off)))
                for i in range(k):
                    q = (a[0] + (b[0] - a[0]) * (i + 0.5) / k, a[1] + (b[1] - a[1]) * (i + 0.5) / k)
                    n += 1
                    hit.update({s for s, c, d in g.near(q) if s != sheet and PS._near(q, c, d) <= self.off})
        best = hit.most_common(1)
        return best[0][0] if best and best[0][1] >= 0.9 * n else None

    def add(self, level: str, system: Any, sheet: str, lines: Sequence[Sequence[Pt]]):
        g = self.grids.setdefault((level, system), _Grid(max(12.0, 2 * self.off)))
        for p in lines:
            for a, b in zip(p, p[1:]):
                g.add(a, b, (sheet, a, b))


# ── risers ─────────────────────────────────────────────────────────────────────────────────────────────────────────────────

def riser_system(row: Dict[str, Any]) -> Tuple[Optional[str], Optional[str]]:
    """(system, None) for a riser, or (None, why it is not known). The drawing gives it twice: the letter of the tag and the layer of the circle. They have to
    agree, or one of them has to be all there is."""
    tag = row.get("tag_system")
    drawn = [s for s in dict.fromkeys(row.get("pipe_systems") or ()) if s and s != "unknown"]
    if tag and (not drawn or tag in drawn):
        return tag, None
    if tag == "hot water" and drawn == ["hot water return"]:       # one letter stands for the hot water and its return; the layer says which
        return drawn[0], None
    if tag:
        return None, f"The tag says {tag} and the pipe is drawn as {_and(drawn)}, so its system is not settled."
    if len(drawn) == 1:
        return drawn[0], None
    if drawn:
        return None, f"Drawn as {_and(drawn)}, and nothing says which this pipe is."
    group = [s for s in dict.fromkeys(row.get("group_systems") or ()) if s]
    if group:
        return None, f"One of a row of pipes: {_and(group)}. The sheet does not say which circle is which."
    return None, "The drawing does not say what it carries."


def _and(xs: Sequence[str]) -> str:
    xs = list(xs)
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


def riser_size(row: Dict[str, Any], system: Optional[str]) -> Optional[str]:
    """The size the note beside the riser's tag prints for this very pipe; None when it prints none, several, or one of another pipe."""
    from lib import plan_sleeve_sizes as Z
    if not system:
        return None
    said = {p["inches"] for p in Z.note_lines(row) if p.get("inches") and p.get("service") in (None, system)}
    return Z.said(said.pop()) if len(said) == 1 else None


#: a drop to a fixture is shown ending this high over the floor: no drawing gives the height
DROP_ENDS_FT = 2.0


def goes_down(row: Dict[str, Any]) -> Dict[Optional[str], bool]:
    """{system that a line of the note beside the riser names, None where it names none: whether that pipe goes down from here}: 4" UP is False, 4" UP&DN is True."""
    from lib import plan_sleeve_sizes as Z
    out: Dict[Optional[str], bool] = {}
    if row.get("drop"):
        return {row["drop"]["service"]: False}
    for p in Z.note_lines(row):
        for s in (p.get("service"), *(p.get("also") or ())):
            if p.get("ways"):
                out[s] = out.get(s, False) or "down" in p["ways"]
    return out


def inches_of(size: Optional[str]) -> Optional[float]:
    from lib import plan_sleeve_sizes as Z
    return Z.inches(size) if size else None


# ── drawing ────────────────────────────────────────────────────────────────────────────────────────────────────────────────

def tube(mesh, pts: Sequence[Tuple[float, float, float]], r: float, sides: int = 6) -> None:
    """A pipe along a line of (x, y, z): one ring of points at each bend, shared by the two pieces that meet there. The ends are open."""
    line = [pts[0]]
    for p in pts[1:]:
        if math.dist(p, line[-1]) > 1e-3:
            line.append(p)
    if len(line) < 2:
        return
    unit = lambda a, b: tuple((q - p) / math.dist(a, b) for p, q in zip(a, b))           # noqa: E731
    ways = [unit(a, b) for a, b in zip(line, line[1:])]
    mesh._begin()
    base, last = len(mesh.pos), None
    first = next(((w[2], 0.0, -w[0]) for w in ways if math.hypot(w[0], w[2]) > 1e-3), (1.0, 0.0, 0.0))
    for i, p in enumerate(line):
        a, b = ways[max(0, i - 1)], ways[min(i, len(ways) - 1)]
        t = tuple(u + v for u, v in zip(a, b))
        n = math.sqrt(sum(v * v for v in t))
        t = tuple(v / n for v in t) if n > 0.3 else b                                    # (it turns back on itself: no bend can be drawn)
        side = (t[2], 0.0, -t[0])                                                        # level, and square to the way
        m = math.hypot(side[0], side[2])
        side = last = (side[0] / m, 0.0, side[2] / m) if m > 1e-3 else last or tuple(v / math.hypot(first[0], first[2]) for v in first)       # straight up: as the piece beside it
        up = (t[1] * side[2] - t[2] * side[1], t[2] * side[0] - t[0] * side[2], t[0] * side[1] - t[1] * side[0])
        wide = 1.0 / max(0.5, sum(u * v for u, v in zip(t, b)))                          # the ring lies across the bend: the pipe keeps its width
        wide, tall = (1.0, wide) if abs(a[1] - b[1]) > 0.5 else (wide, 1.0)              # a bend that goes up or down, or one that goes to the side
        for k in range(sides):
            c, s = math.cos(2 * math.pi * k / sides), math.sin(2 * math.pi * k / sides)
            nrm = tuple(c * u + s * v for u, v in zip(side, up))
            mesh.pos.append(tuple(q + r * (c * wide * u + s * tall * v) for q, u, v in zip(p, side, up)))
            mesh.nrm.append(nrm)
    for i in range(len(line) - 1):
        for k in range(sides):
            a, b = base + i * sides + k, base + i * sides + (k + 1) % sides
            mesh.idx += [a, b, a + sides, b, b + sides, a + sides]


def box_duct(mesh, pts: Sequence[Tuple[float, float, float]], half_wide: float, half_high: float) -> None:
    """A square duct along a line that is level or goes down on a slant: the corners of a bend are cut on the slant."""
    line = [pts[0]]
    for p in pts[1:]:
        if math.dist(p, line[-1]) > 1e-3:
            line.append(p)
    for e in (0, -1):                       # a hook at an end that is shorter than the duct is wide to one side lies in the duct already
        if len(line) > 2 and math.dist(line[e], line[1 if e == 0 else -2]) < half_wide:
            line.pop(e)
    if len(line) < 2:
        return
    ways = [((b[0] - a[0]) / d, (b[2] - a[2]) / d) for a, b in zip(line, line[1:]) for d in (math.hypot(b[0] - a[0], b[2] - a[2]) or 1.0,)]
    rings = []
    for i, (x, y, z) in enumerate(line):
        a, b = ways[max(0, i - 1)], ways[min(i, len(ways) - 1)]
        t = (a[0] + b[0], a[1] + b[1])
        n = math.hypot(*t)
        t = (t[0] / n, t[1] / n) if n > 0.3 else b
        w = half_wide / max(0.5, t[0] * b[0] + t[1] * b[1])
        rings.append([(x + s * w * t[1], y + h * half_high, z - s * w * t[0]) for s, h in ((1, 1), (-1, 1), (-1, -1), (1, -1))])
    for i, (p, q) in enumerate(zip(rings, rings[1:])):
        wx, wz = ways[i]
        for k, n in ((0, (0, 1, 0)), (1, (-wz, 0, wx)), (2, (0, -1, 0)), (3, (wz, 0, -wx))):
            mesh.quad(p[k], p[(k + 1) % 4], q[(k + 1) % 4], q[k], n)
    for ring, (wx, wz) in ((rings[0], (-ways[0][0], -ways[0][1])), (rings[-1], ways[-1])):
        mesh.quad(*ring, (wx, 0, wz))


def totals(elements: Iterable[dict], plain) -> List[Dict[str, Any]]:
    """[{"kind", "system", "level", "count", "feet"}] of what is drawn of the trades, floor by floor. A riser has no feet: its length is not read."""
    n: Counter = Counter()
    ft: Counter = Counter()
    for e in elements:
        if e["kind"] not in KINDS and e["kind"] != "stack":
            continue
        k = (plain(e["kind"]), (e.get("extra") or {}).get("system"), e["level"])
        n[k] += 1
        ft[k] += (e.get("extra") or {}).get("feet") or 0.0
    return [{"kind": k[0], "system": k[1], "level": k[2], "count": n[k], "feet": round(ft[k], 1) if k[0].endswith("run") else None}
            for k in sorted(n, key=lambda k: (k[0], k[2], str(k[1])))]


# ── from stored rows to parts ──────────────────────────────────────────────────────────────────────────────────────────────

#: the kind of run of a trade's sheet
TRADES = {"sprinkler": SPRINKLER, "mechanical": DUCT}
WHAT = {PIPE: "Sideways pipes", SPRINKLER: "Sprinkler lines", DUCT: "Ducts", "sprinkler_riser": "Upright sprinkler pipes", "duct_riser": "Upright ducts"}


def _size(text: Any, drawn_ft: Optional[float] = None) -> Tuple[Optional[str], Optional[float], Optional[float]]:
    """(the size as printed, its width in feet, its height in feet): 4" is round, 12x8 is a duct twelve inches wide and eight high - or the other way round where
    the plan draws it eight inches wide (`drawn_ft`: how wide the plan draws it)."""
    t = str(text or "").strip()
    if not t:
        return None, None, None
    m = re.fullmatch(r"\s*(\d{1,3}(?:\.\d+)?)\s*[\"”]?\s*[xX×/]\s*(\d{1,3}(?:\.\d+)?)\s*[\"”]?\s*", t)
    if m and float(m.group(1)) >= 2 and float(m.group(2)) >= 2:
        a, b = float(m.group(1)) / 12.0, float(m.group(2)) / 12.0
        return (t, b, a) if drawn_ft and abs(b - drawn_ft) < 0.1 * b and abs(a - drawn_ft) > 0.1 * a else (t, a, b)
    v = inches_of(t.rstrip("øØ"))
    return t, (v / 12.0 if v else None), None


def ends_of_path(lines: Sequence[Sequence[Pt]], risers: Sequence[Dict[str, Any]], touch: float = 1.5 * PS.END_PT) -> Optional[Tuple[Dict[str, Any], Dict[str, Any]]]:
    """The two risers a pipe runs between, when it is one way from the one to the other: it may pass through more risers and goes off to no side. None otherwise."""
    meet: List[List[Any]] = []                              # the points where lines end: [point, the riser there, how many lines end there]
    for p in lines:
        for e in (0, -1):
            c = next((r for r in risers if math.dist(p[e], (r["x"], r["y"])) <= r["r"] + touch), None)
            m = next((m for m in meet if (m[1] is c if c or m[1] else math.dist(m[0], p[e]) <= touch)), None)
            if m:
                m[2] += 1
            else:
                meet.append([p[e], c, 1])
            if c is None and any(q is not p and HIGH._along(q, p[e])[0] <= touch and min(math.dist(p[e], q[0]), math.dist(p[e], q[-1])) > touch for q in lines):
                return None                                 # it comes to the middle of another: a branch
    last = [m for m in meet if m[2] == 1]
    return (last[0][1], last[1][1]) if len(last) == 2 and all(m[1] for m in last) and len(meet) == len(lines) + 1 and all(m[2] <= 2 for m in meet) else None


def size_of_run(system: Optional[str], on: Sequence[Dict[str, Any]], ends: Optional[Tuple[Dict[str, Any], Dict[str, Any]]]) -> Tuple[Optional[str], Optional[str]]:
    """(size, the words for where it comes from) of a pipe that no drawing prints a size on. It has the size of its risers only where it runs from one to another
    without a branch (`ends`), and every riser `on` it prints the same size for the same system. What is printed at some of them is said and is no size of it."""
    said = [(r["size"], str(r.get("tag") or "")) for r in on if r.get("size") and system and r.get("system") == system]
    if ends and len(said) == len(on) and len({s for s, _t in said}) == 1:
        a, b = (str(r.get("tag") or "") for r in ends)
        if a or b:
            return said[0][0], f"Size {in_words(said[0][0])}, from " + (f"its risers {_and(sorted((a, b)))}." if a != b and a and b else f"riser {a} at both its ends." if a == b
                                                                          else f"riser {a or b} and the riser at its other end, which has no tag.")
    by: Dict[str, List[str]] = defaultdict(list)
    for s, t in sorted(set(said), key=lambda q: (q[1], q[0])):
        if t:
            by[s].append(t)
    return None, ("No size is printed for this pipe. " + "; ".join(f"{in_words(s)} at riser{'s' if len(t) > 1 else ''} {_and(t)}" for s, t in by.items()) + ".") if by else None


def in_words(size: str) -> str:
    return size.replace('"', "").strip() + " in"


def line_parts(rows: Sequence[dict], *, place, problem, unsure=lambda _row: False, refused, risers: Dict[Tuple[str, str], List[dict]],
               box: Tuple[float, float, float, float], ppf: float, rid_of, sheet_of, read_sheet_of, levels_of, note_of) -> Tuple[List[dict], List[dict], List[dict]]:
    """(parts, balance, none) of every stored row of lines: a plumbing sheet's strokes ("pipe_segments") and a sprinkler or mechanical sheet's lines ("model3d_lines").

    `place` is the rule every other part stands by; `problem` says why the registration stored on a row is not trusted; `unsure`: a sprinkler or mechanical
    sheet that is wrong in nothing but that no second look confirms its place is drawn, and every line of it says so ("place_note"); `risers`: {(sheet, level): the circles
    of the risers drawn from that sheet, as they stand in the model}. `balance`: one row for each sheet, floor and system, feet drawn and feet left out for each
    reason, so that what the sheet draws is what is in the model and what is refused by name. `none`: the floors whose sheet was read and gave no line, with the reason."""
    parts: List[dict] = []
    balance: List[dict] = []
    none: List[dict] = []
    seen = Drawn(ppf)
    for row in sorted(rows, key=lambda r: (str(r.get("trade") or ""), str(r.get("plumbing_sheet") or r.get("sheet") or ""), str(r.get("arch_sheet") or ""))):
        own = row.get("record_type") == "pipe_segments"
        kind = PIPE if own else TRADES.get(str(row.get("trade")))
        if kind is None:
            continue
        sheet, rid = str(read_sheet_of(row) or sheet_of(row)), rid_of(row)
        many = levels_of(row)
        if own and row.get("placement_refused"):
            for lvl in many:
                refused.add(kind, rid, sheet, lvl, "not placed on the architectural plan: " + str(row["placement_refused"]), KINDS[kind])
            continue
        if own and not (row.get("segments_p") or row.get("curves_p")) or not own and not row.get("lines"):
            why = (NONE_READ.format(sheet=sheet) if own else str(row.get("why_none") or f"no line could be read on {sheet}"))
            none += [{"kind": kind, "level": lvl, "why": ONLY_UPRIGHT.format(sheet=sheet) if own and risers.get((sheet, lvl)) else why, "sheet": sheet} for lvl in many]
            continue
        if row.get("level") == "BELOW_SLAB":
            refused.add(kind, rid, sheet, "BELOW_SLAB", "below the slab: no level elevation is printed for it", KINDS[kind])
            continue
        runs = None
        for lvl in many:
            got = place(row, kind, level=lvl)
            if not got:
                continue
            loose = not own and unsure(row)
            bad = problem(row) if (row.get("registration") or own) and not loose else None
            if bad:
                refused.add(kind, rid, sheet, got[4], bad, KINDS[kind])
                break
            dx, dy, _ppf, li, level = got
            if runs is None:
                here = [dict(c, x=c["x"] + dx, y=c["y"] + dy) for c in risers.get((sheet, level), ())]
                try:
                    runs = pipe_runs(row, here, ppf) if own else _given(row, ppf)
                    if not all(math.isfinite(v) for r in runs["runs"] for p in r["lines"] for q in p for v in q):
                        raise ValueError("a point that is no number")
                except _BAD:                            # one bad row does not keep the building from being drawn
                    refused.add(kind, rid, sheet, level, BAD_SHEET, KINDS[kind])
                    break
            tally: Dict[Any, Dict[str, Any]] = {s: {"sheet": sheet, "level": level, "kind": KINDS[kind], "system": s, "feet": ft, "drawn": 0.0, "runs": 0, "left_out": Counter()}
                                                for s, ft in runs["feet"].items()}
            for x in runs["left_out"]:
                refused.add(kind, rid, sheet, level, x["why"], KINDS[kind], drawn=not x.get("lost"), n=x["n"])
                if x["system"] in tally and x["why"] != FITTING:
                    tally[x["system"]]["left_out"][x["why"]] += x["feet"]
            note = note_of(row)
            keep = []
            for n, run in enumerate(runs["runs"]):
                moved = [[(x - dx, y - dy) for x, y in p] for p in run["lines"]]
                sysm = run["system"]
                other = None if outside(moved, box, ppf) else seen.twice(level, sysm, sheet, moved)
                if other is not None or outside(moved, box, ppf):
                    why = f"the same line is drawn on {other}" if other else OUTSIDE
                    refused.add(kind, rid, sheet, level, why, KINDS[kind], drawn=other is not None)
                    tally[sysm]["left_out"][why] += run["feet"]
                    continue
                keep.append(moved)
                size, wide, high = _size(run.get("size"), run.get("wide"))
                said = bool(size and wide)
                w = wide if said else run.get("wide") or STANDARD_FT[kind]
                h = high or w
                tally[sysm]["drawn"] += run["feet"]
                tally[sysm]["runs"] += 1
                name = sysm or "a system the drawing does not name"
                extra = {"system": sysm, "size": size, "size_said": said, "height_said": None, "feet": round(run["feet"], 1)}
                if run.get("size_note"):
                    extra["size_note"] = run["size_note"]
                if size and not said:
                    extra["size_note"] = f"The size {size} could not be turned into a width."
                if not size and kind == DUCT and run.get("wide"):
                    extra["size_note"] = AS_DRAWN
                if loose:
                    extra["place_note"] = MAYBE_EARLIER
                if not own and row.get("work_said"):        # an alternate plan, or one of the existing building
                    extra["place_note"] = " ".join(filter(None, (str(row["work_said"]), extra.get("place_note"))))
                if not sysm:
                    extra["system_note"] = UNNAMED
                if note:
                    extra["typical_note"] = note
                parts.append({"row": row, "kind": kind, "shapes": [], "z0": li["bottom"], "z1": li["top"],
                              "run": {"kind": kind, "system": sysm, "lines": [[(x / ppf, y / ppf) for x, y in p] for p in moved], "wide": w, "high": h, "square": high is not None,
                                      "inches": round(wide * 12.0, 3) if said else None,
                                      "joints": [((x - dx) / ppf, (y - dy) / ppf, r / ppf) for x, y, r in run.get("joints") or ()]},
                              "level": level, "sheet": sheet_of(row), "status": "drawn", "height_status": "as high as it can go - height not confirmed", "label": f"{KINDS[kind]}, {name}",
                              "size": size, "ppf": ppf, "rid": f"{rid}/{n}@{level}", "sheet_from": sheet, "extra": extra, "light": True, "earlier": loose, "work_said": None if own else row.get("work_said")})
            for (p, s) in ((p, parts[-len(keep) + i]["extra"]["system"]) for i, p in enumerate(keep)):
                seen.add(level, s, sheet, p)
            balance += list(tally.values())
    return parts, balance, none


def hang_parts(parts: Sequence[dict], elements: Sequence[dict], levels: Dict[str, dict], slab_ft: Dict[str, float], ppf: float, origin: Pt, floors_said
               ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Give every run its height, floor by floor (lib.plan_model3d_heights). Gives back the ones that have no room to fall, [{"id", "kind", "system", "level",
    "sheet", "feet", "why"}], where a duct crosses a drain or another duct (`_ceiling`), the deepest first, and where a line had to be drawn through
    another part, [{"level", "at", "ids", "said"}]; and the floors where none of that was worked out, or not for all lines, [{"level", "said"}]. `origin`: the plan point where the model's x and z are 0. `elements`: the parts that hang and stand already, of which the beams and joists of known depth over it and the risers on it count."""
    found, places, passes, unknown = [], [], [], []
    by: Dict[str, List[dict]] = defaultdict(list)
    for e in parts:
        by[e["level"]].append(e)
    for lvl, mine in by.items():
        li, roof = levels[lvl], HIGH.is_roof(lvl)
        joists = 0.0 if roof else joists_over(elements, levels, lvl)
        blocks = [([(x / ppf, y / ppf) for x, y in sh[1]], e["z0"], li["top"]) for e in elements if e["kind"] in OVERHEAD and e["z1"] is not None and not roof
                  and abs(levels[e["level"]]["bottom"] - li["top"]) < 1e-6 for sh in e["shapes"] if sh[0] == "prism"]
        risers = [(e["shapes"][0][1] / ppf, e["shapes"][0][2] / ppf, e["shapes"][0][3] / ppf, e["extra"]["system"], goes_down(e["row"])) for e in elements if e["kind"] == "stack" and e["level"] == lvl]
        asked, top = [e["run"] for e in mine], HIGH.underside(li, lvl, slab_ft.get(lvl)) - joists
        try:
            got = HIGH.hang(asked, top=top, framed=joists > 0, bottom=li["bottom"], roof=roof, blocks=blocks, risers=risers, touch=1.5 * PS.END_PT / ppf)
            if not all(math.isfinite(q[2]) for g in got for p in g["lines"] for q in p):
                raise ValueError("a height that is no number")
        except _BAD:                                    # one floor that cannot be worked out does not keep the building from being drawn
            got = HIGH.layers(asked, top=top, bottom=li["bottom"], roof=roof, why=HIGH.BROKEN)
        lost = HIGH.not_crossed(got)
        maybe, other_work = [sorted({str(e["row"].get("sheet") or e["row"].get("plumbing_sheet") or e["sheet"]) for e in mine if e.get(k)}) for k in ("earlier", "work_said")]
        if lost:
            unknown.append({"level": lvl, "said": f"Crossings were not worked out{floors_said([lvl])}: {lost}."})
        elif maybe or other_work:
            why = [f"Crossings with the lines of {_and(own)} were not worked out{floors_said([lvl])}: {said}" for own, said in (
                (maybe, f"the place of {'that sheet' if len(maybe) == 1 else 'those sheets'} is not confirmed."),
                ([s for s in other_work if s not in maybe], "what is drawn there may not be what will be built.")) if own]
            unknown.append({"level": lvl, "said": " ".join(why)})
        through: Dict[int, List[str]] = defaultdict(list)
        for n, g in enumerate(got):
            for m, (x, y) in g["through"]:
                one, other = _named(mine[n]), "a beam" if m is None else _named(mine[m])
                for k, what in ((n, other), (m, one)):
                    if k is not None and what not in through[k]:
                        through[k].append(what)
                if not any("place_note" in mine[k]["extra"] for k in (n, m) if k is not None):
                    passes.append({"level": lvl, "at": [round(x - origin[0] / ppf, 2), round(y - origin[1] / ppf, 2)], "ids": [mine[k]["rid"] for k in (n, m) if k is not None],
                                   "said": f"{one[:1].upper()}{one[1:]} is drawn through {other} here: no way round was found, and a person has to coordinate them."})
        if not roof:
            places += [_ceiling(c, mine, asked, li, lvl, slab_ft.get(lvl), joists, ppf, origin, blocks, bool(got[c["b"]]["pitch"])) for c in HIGH.crossings(asked, got, top)
                       if not any("place_note" in mine[n]["extra"] for n in (c["a"], c["b"]))]          # two lines that may be of two plans prove no crossing
        for n, (e, g) in enumerate(zip(mine, got)):
            if through.get(n):
                g["said"] += HIGH.PASSES.format(what=_and(through[n]))
        for e, g in zip(mine, got):
            run, x = e.pop("run"), e["extra"]
            e["shapes"] = [("duct", p, run["wide"] / 2.0, run["high"] / 2.0) if run["square"] else ("tube", p, run["wide"] / 2.0) for p in ([(x * ppf, y * ppf, z) for x, y, z in q] for q in g["lines"])]
            zs = [q[2] for p in g["lines"] for q in p]
            e["z0"], e["z1"], x["height_said"] = min(zs) - run["high"] / 2.0, max(zs) + run["high"] / 2.0, g["said"]
            if g["pitch"]:
                x["pitch"] = g["pitch"]
            if g["stopped"]:
                x["too_long"] = g["stopped"]
                found.append({"id": e["rid"], "kind": KINDS[e["kind"]], "system": x["system"], "level": lvl, "sheet": e["row"].get("plumbing_sheet") or e["sheet"], "feet": x["feet"], "why": g["stopped"]})
    return found, sorted(_once(places, lambda lvl: levels[lvl]["bottom"]), key=lambda c: -c["drop_in"]), passes, sorted(unknown, key=lambda u: levels[u["level"]]["bottom"])


#: what a stored row that is not as it should be raises
_BAD = (ValueError, TypeError, LookupError, AttributeError, ArithmeticError)


def _named(e: Dict[str, Any]) -> str:
    """"a 12x8 duct", "a sanitary drain", "a cold water pipe": a line in plain words."""
    system, size = e["extra"].get("system"), f"{in_words(e['size']) if e['kind'] != DUCT else e['size']} " if e["extra"].get("size_said") else ""
    what = "duct" if e["kind"] == DUCT else "sprinkler pipe" if e["kind"] == SPRINKLER else "drain" if system == "drain" else f"{system} drain" if system in HIGH.DRAINS else f"{system or ''} pipe".strip()
    return f"{'an' if (size or what)[0] in 'aeiou8' else 'a'} {size}{what}"


def _once(places: Sequence[Dict[str, Any]], height) -> List[Dict[str, Any]]:
    """One plan drawn for several floors has one place on each of them: it is said once, with its floors ("levels") and the parts of all of them ("ids"). A floor on
    which another drop comes out keeps its own; the height left under it is told where it is known and the same on all of them."""
    by: Dict[tuple, List[Dict[str, Any]]] = {}
    for c in sorted(places, key=lambda c: height(c["level"])):
        key = (tuple(i.split("@")[0] for i in c["ids"]), tuple(c["at"]), c["drop_in"], tuple(c["because"]))
        by.setdefault(key, []).append(c)
    return [dict(some[0], levels=[c["level"] for c in some], clear_height_in=some[0]["clear_height_in"] if len({c["clear_height_in"] for c in some}) == 1 else None, ids=[i for c in some for i in c["ids"]]) for some in by.values()]


def _ceiling(c: Dict[str, Any], parts: Sequence[dict], runs: Sequence[dict], li: Dict[str, Any], level: str, slab_ft: Optional[float], joists: float, ppf: float,
             origin: Pt, beams: Sequence[Tuple[Sequence[Pt], float, float]] = (), falls: bool = False) -> Dict[str, Any]:
    """One place where two lines cross and the ceiling has to go under both. All of it is an assumption; a size that no drawing prints is said to be none."""
    names, sheets, open_ = [], [], []
    for n in (c["a"], c["b"]):
        e, r = parts[n], runs[n]
        what = "duct" if e["kind"] == DUCT else "drain" if r["system"] == "drain" else f"{r['system']} drain"
        said = e["size"] if e["extra"]["size_said"] else None
        names.append(f"{what} {said}" if said else f"{what}, size not printed")
        if not said:
            as_drawn = e["extra"].get("size_note") == AS_DRAWN
            open_.append(f"No size is printed for a {what}: it is drawn as wide as on the sheet, {round(r['wide'] * 12.0):g} in, and taken as high as it is wide." if as_drawn else
                         f"The {what}'s size is not printed: it is taken {round(r['high'] * 12.0):g} in high.")
        sheets.append(str(e["row"].get("plumbing_sheet") or e["row"].get("sheet") or e["sheet"]))
    deep = math.ceil((c["drop"] + joists) * 12.0 - 0.01)
    clear = math.floor((li["top"] - slab_ft - li["bottom"]) * 12.0 - deep + 0.01) if slab_ft else None
    x, y = c["at"]
    wide = max(runs[n]["wide"] for n in (c["a"], c["b"])) / 2.0 + HIGH.DUCT_RAMP_FT
    over = [hi - lo for poly, lo, hi in beams if HIGH._along([*poly, poly[0]], (x, y))[0] <= wide or _inside((x, y), poly)]
    if falls and c["drop"] > sum(runs[n]["high"] for n in (c["a"], c["b"])) + 2 * HIGH.GAP_FT:
        open_.append("The drain is that low because it falls toward its riser and goes under what is in its way.")
    if over:                                            # the two hang under a beam there, and that is a part of the drop
        names.insert(0, f"beam {round(max(over) * 12.0):g} in deep")
    return {"level": level, "at": [round(x - origin[0] / ppf, 2), round(y - origin[1] / ppf, 2)], "drop_in": deep, "because": names, "sheets": list(dict.fromkeys(sheets)),
            "clear_height_in": clear, "ids": [parts[c["a"]]["rid"], parts[c["b"]]["rid"]],
            "said": f"Assumed: if everything hangs as high as it can, the ceiling comes down about {deep} in under the slab here." + "".join(" " + o for o in dict.fromkeys(open_))}


def _inside(q: Pt, poly: Sequence[Pt]) -> bool:
    turns = [(b[0] - a[0]) * (q[1] - a[1]) - (b[1] - a[1]) * (q[0] - a[0]) for a, b in zip(poly, [*poly[1:], poly[0]])]
    return all(t >= 0 for t in turns) or all(t <= 0 for t in turns)


def joists_over(elements: Sequence[dict], levels: Dict[str, dict], level: str) -> float:
    """How deep the joists under the slab over a floor are, in feet: the deepest whose size is printed as a maker's name; 0.0 where none is."""
    from lib.plan_model3d_structure import member_depth
    top = levels[level]["top"]
    return max([got[0] / 12.0 for e in elements if e["kind"] == "joist_bay" and abs(levels[e["level"]]["bottom"] - top) < 1e-6
                for got in (member_depth(e["row"].get("attrs")),) if got], default=0.0)


def drops(parts: Sequence[dict], elements: Sequence[dict], levels: Dict[str, dict], slab_ft: Dict[str, float]) -> List[Dict[str, Any]]:
    """[{"level", "in", "said"}]: how far under the slab the lowest line of each floor hangs. An assumption, never a measured height."""
    low: Dict[str, float] = {}
    for e in parts:
        if e["kind"] in WHAT and not HIGH.is_roof(e["level"]) and "place_note" not in e["extra"]:
            low[e["level"]] = min(low.get(e["level"], math.inf), e["z0"])
    out = []
    for lvl in sorted(low, key=lambda k: levels[k]["bottom"]):
        v = math.ceil((HIGH.underside(levels[lvl], lvl, slab_ft.get(lvl)) - low[lvl]) * 12.0 - 0.01)
        out.append({"level": lvl, "in": v, "said": f"The lowest line is about {v} in under the slab{' (the joists are counted in)' if joists_over(elements, levels, lvl) else ''} if everything is as high as it can go. Not a measured height."})
    return out


#: what of the structure over a floor the lines have to go under, where its depth is known
OVERHEAD = ("beam",)
#: a duct that has no printed size and is drawn with its two sides
AS_DRAWN = "No size printed; drawn as wide as on the sheet."
MAYBE_EARLIER = "This sheet may be drawn over an earlier plan; its place is not confirmed."
UNNAMED = "The sheet does not mark what this line carries."
NONE_READ = "no pipe that runs sideways could be read on {sheet}"
ONLY_UPRIGHT = "only pipes that go up and down were read on {sheet}, no pipe that runs sideways"


NO_POINTS = "its stored points are no numbers, so it is not drawn"
BAD_SHEET = "what is stored of this sheet could not be used; read the plans again"


def number(v: Any) -> Optional[float]:
    """A stored number, or None for anything else: also for one that is infinite or no number."""
    try:
        got = float(v)
    except (TypeError, ValueError, OverflowError):
        return None
    return got if math.isfinite(got) else None


def points(raw: Any) -> Optional[List[Pt]]:
    """Stored points, or None where one of them is no place on a sheet."""
    try:
        got = [(number(q[0]), number(q[1])) for q in raw or ()]
    except (TypeError, LookupError):
        return None
    return None if any(x is None or y is None or max(abs(x), abs(y)) > 1e6 for x, y in got) else got


def _given(row: dict, ppf: float) -> Dict[str, Any]:
    """The lines a sprinkler or mechanical reader stored, as runs: two of one system and size that end at one point, where nothing else ends, are one run."""
    runs, feet, marks = [], Counter(), []
    for ln in row.get("lines") or ():
        pts = points(ln.get("pts")) if isinstance(ln, dict) else None
        if pts is None:
            marks.append({"system": None, "why": NO_POINTS, "feet": 0.0, "n": 1, "lost": True})
            continue
        ft = length(pts) / ppf
        if len(pts) < 2 or ft <= 0:
            continue
        feet[ln.get("system")] += ft
        if len(pts) > 2 and math.dist(pts[0], pts[-1]) <= JOIN_FT * ppf and all(math.dist(pts[0], q) <= MARK_FT * ppf for q in pts):
            marks.append({"system": ln.get("system"), "why": MARK, "feet": ft, "n": 1})
            continue
        w = number(ln.get("width_pt"))
        runs.append({"system": ln.get("system"), "lines": [_plain_line(pts, 0.15)], "feet": ft, "size": ln.get("size"),
                     "wide": w / ppf if row.get("trade") == "mechanical" and w and 0.25 <= w / ppf <= 8 else None})
    two = [(n, r, HIGH._box(r["lines"], r["wide"] * ppf)) for n, r in enumerate(runs) if r["wide"]]          # the ducts drawn with both their sides
    inner, over = set(), set()
    for n, r in enumerate(runs):
        box = HIGH._box(r["lines"], 0.0)
        near = [(m, o) for m, o, b in two if m != n and HIGH._boxes_meet(box, b, 0.02 * ppf)]
        if any(_within(r, o, ppf) and (o["feet"] > r["feet"] or m < n) for m, o in near):
            inner.add(n)
        elif r["feet"] >= NOTE_FT and not r["wide"]:
            over |= {(n, m) for m, o in near if _along_in(r, o, ppf) >= NOTE_FT}
    over = {n for n, m in over if m not in inner}
    out = [{"system": runs[n]["system"], "why": why, "feet": runs[n]["feet"], "n": 1} for ns, why in ((inner, WITHIN), (over, NOTE)) for n in sorted(ns)]
    return {"runs": _chained([r for n, r in enumerate(runs) if n not in inner and n not in over], JOIN_FT * ppf), "feet": dict(feet), "left_out": out + marks}


#: a line that comes back to its own beginning within this is the outline of a mark (the flag of a damper), not a duct or a pipe; a main in a ring is far larger
MARK_FT = 1.5
MARK = "it closes on itself in a foot or so: a mark of the drawing, no line"
WITHIN = "it lies wholly inside another duct of this sheet, which is drawn"

#: a single line that runs this far inside a duct that is drawn with both its sides is no second duct there: it is the line from a note to the duct
NOTE_FT = 3.0
NOTE = "it is one line that runs along inside a duct drawn with both its sides: the line of a note, not another duct"


def _along_in(r: Dict[str, Any], o: Dict[str, Any], ppf: float) -> float:
    """How many feet of a line without a drawn width run inside a duct drawn with its two sides."""
    if r["wide"] or not o["wide"]:
        return 0.0
    got, step, half = 0.0, 0.25, o["wide"] * ppf / 2.0
    for a, b in zip(r["lines"][0], r["lines"][0][1:]):
        ft = math.dist(a, b) / ppf
        n = max(1, int(round(ft / step)))
        got += ft / n * sum(HIGH._along(o["lines"][0], (a[0] + (b[0] - a[0]) * (i + 0.5) / n, a[1] + (b[1] - a[1]) * (i + 0.5) / n))[0] < half for i in range(n))
    return got


def _within(r: Dict[str, Any], o: Dict[str, Any], ppf: float) -> bool:
    """Whether all of a duct, as wide as the plan draws it, lies in another one: a duct in a duct is the box round a size, or one duct read twice."""
    if not r["wide"] or not o["wide"] or r["feet"] > o["feet"]:
        return False
    half, room, line = r["wide"] * ppf / 2.0, o["wide"] * ppf / 2.0 + 0.02 * ppf, o["lines"][0]
    for a, b in zip(r["lines"][0], r["lines"][0][1:]):
        d = math.dist(a, b)
        if d < 1e-9:
            continue
        n = (-(b[1] - a[1]) / d * half, (b[0] - a[0]) / d * half)
        if any(HIGH._along(line, (p[0] + s * n[0], p[1] + s * n[1]))[0] > room for p in (a, b) for s in (-1, 1)):
            return False
    return True


#: two lines that end this near to one another end at one point (an inch: a reader's own rounding)
JOIN_FT = 1.0 / 12.0


def _chained(runs: List[Dict[str, Any]], near: float) -> List[Dict[str, Any]]:
    """Runs of one line each, put end to end where exactly two ends of the same system, size and width meet and no third line is there."""
    runs = [dict(r) for r in runs]
    same = lambda a, b: a["system"] == b["system"] and a["size"] == b["size"] and abs((a["wide"] or 0) - (b["wide"] or 0)) < 0.05          # noqa: E731
    ends = [(r["lines"][0][e], n, e) for n, r in enumerate(runs) for e in (0, -1)]
    at: Dict[Tuple[int, int], List[int]] = defaultdict(list)
    for k, (p, _n, _e) in enumerate(ends):
        at[(int(p[0] // near), int(p[1] // near))].append(k)
    pairs = []
    for k, (p, n, e) in enumerate(ends):
        c = (int(p[0] // near), int(p[1] // near))
        by = [j for u in (-1, 0, 1) for v in (-1, 0, 1) for j in at.get((c[0] + u, c[1] + v), ()) if j != k and math.dist(ends[j][0], p) <= near]
        if len(by) == 1 and by[0] > k and ends[by[0]][1] != n and same(runs[n], runs[ends[by[0]][1]]):
            m = ends[by[0]][1]
            if not any(HIGH._beside(p, r["lines"][0], near) and HIGH._along(r["lines"][0], p)[0] <= near for i, r in enumerate(runs) if i not in (n, m)):
                pairs.append((n, m))
    into = {n: n for n in range(len(runs))}
    for n, m in pairs:
        while into[n] != n:
            n = into[n]
        while into[m] != m:
            m = into[m]
        if n == m:
            continue
        a, b = runs[n]["lines"][0], runs[m]["lines"][0]
        gap, a, b = min(((math.dist(p[-1], q[0]), p, q) for p in (a, a[::-1]) for q in (b, b[::-1])), key=lambda t: t[0])
        if gap > near:
            continue
        runs[n]["lines"], runs[n]["feet"], into[m] = [a + b[1:]], runs[n]["feet"] + runs[m]["feet"], n
    return [r for n, r in enumerate(runs) if into[n] == n]


def not_drawn(items: Sequence[dict], parts: Sequence[dict], line_rows: Sequence[dict], floors_said, risers: str = "", floors: Sequence[str] = ()) -> List[Dict[str, Any]]:
    """What of the trades is not in the model, [{"kind", "kinds", "what", "why", "levels"}]: every floor of the building (`floors`) that has nothing of a trade the set
    draws is in one of them, with the reason. The same reason for several floors and trades is one line that names them all. A set read before the app looked for
    sprinkler lines and ducts says that. `items`: what was refused and the floors that gave no line. `risers`: why the ducts and sprinkler pipes that go up and down
    are not drawn, when they are not."""
    have: Dict[str, set] = defaultdict(set)
    for e in parts:
        have[e["kind"]].add(e["level"])
    whys: Dict[Tuple[str, Optional[str]], Tuple[str, str]] = {}                   # (kind, floor) -> (the reason, its sheet)
    for late in (False, True):                                                    # a reason that is about the very same thing drawn elsewhere comes last
        for i in items:
            if bool(i.get("drawn")) == late and i["kind"] in WHAT and i.get("level") not in have[i["kind"]] and (i.get("level") or not late):
                whys.setdefault((i["kind"], i.get("level") or f"?{i.get('sheet')}|{i['why']}"), (_NO_PLACE.sub(NO_PLACE, i["why"]), str(i.get("sheet") or "")))
    for kind in (PIPE, SPRINKLER, DUCT):
        if any(r.get("record_type") == "pipe_segments" if kind == PIPE else TRADES.get(str(r.get("trade"))) == kind for r in line_rows):
            for lvl in floors:
                if lvl not in have[kind]:
                    whys.setdefault((kind, lvl), (NO_SHEET[kind], ""))
    alike: Dict[str, Dict[str, set]] = defaultdict(lambda: defaultdict(set))      # reason with its own floor and sheets taken out -> {floor: kinds}
    first: Dict[str, str] = {}
    sheets: Dict[Tuple[str, str], List[str]] = defaultdict(list)
    for (kind, lvl), (why, sheet) in whys.items():
        its = [sheet] if sheet and sheet in why else _SHEET.findall(why)
        key = _NO_HEIGHT.sub("@", why)
        for x in its:
            key = key.replace(x, "#")
        alike[key][lvl].add(kind)
        first.setdefault(key, why)
        sheets[(key, lvl)] += [x for x in its if x not in sheets[(key, lvl)]]
    out = []
    for key, at in alike.items():
        sets: Dict[tuple, List[str]] = defaultdict(list)
        for lvl, kinds in at.items():
            sets[tuple(k for k in WHAT if k in kinds)].append(lvl)
        for kinds, lvls in sets.items():
            named, why = sorted((x for x in lvls if not x.startswith("?")), key=_height_of), first[key]
            if len(named) > 1:
                why = _NO_HEIGHT.sub("no height was read on the drawings for these floors and the levels above them", why)
                own = list(dict.fromkeys(x for lvl in named for x in sheets[(key, lvl)]))
                if "#" in key:
                    why = key.replace("@", "").replace("#", _and(own), 1).replace("#", "").rstrip()
                why = why.replace("names this floor", "names these floors")
            if named:
                why = why if len(named) > 1 else whys[(kinds[0], named[0])][0]
                out.append({"kind": KINDS[kinds[0]], "kinds": [KINDS[k] for k in kinds], "what": _one([WHAT[k] for k in kinds]) + floors_said(named), "why": why, "levels": named})
            for x in lvls:
                if x.startswith("?"):                                             # a sheet of which nobody knows the floor
                    sheet, own_why = x[1:].split("|", 1)
                    out.append({"kind": KINDS[kinds[0]], "kinds": [KINDS[k] for k in kinds], "what": _one([WHAT[k] for k in kinds]) + (f" of {sheet}" if sheet else ""), "why": own_why, "levels": []})
    for kind in (SPRINKLER, DUCT):                                                # floors whose sheet gave lines and held more that could not be told apart
        some = [(r, [f for f in (r.get("levels") or [r.get("level")]) if f in have[kind]]) for r in line_rows if TRADES.get(str(r.get("trade"))) == kind and r.get("unread")]
        some = [(r, fl) for r, fl in some if fl]
        if some:
            some.sort(key=lambda t: _height_of(t[1][0]))
            fl = sorted({f for _r, x in some for f in x}, key=_height_of)
            out.append({"kind": KINDS[kind], "kinds": [KINDS[kind]], "what": "Some " + WHAT[kind].lower() + floors_said(fl), "levels": fl,
                        "why": f"these lines could not be told apart from others: {_and(_on_sheets((int(r['unread']), str(r.get('sheet'))) for r, _f in some))}"})
        out += _left_beside(kind, line_rows, floors_said)
    out += _never_read(line_rows)
    for kind in (SPRINKLER, DUCT):
        loose = sorted({(e["level"], str(e["sheet_from"])) for e in parts if e["kind"] == kind and e.get("earlier")}, key=lambda t: _height_of(t[0]))
        if loose:
            fl, own = list(dict.fromkeys(x for x, _s in loose)), list(dict.fromkeys(s for _x, s in loose))
            out.append({"kind": KINDS[kind], "kinds": [KINDS[kind]], "what": WHAT[kind] + " at a confirmed place" + floors_said(fl), "levels": fl,
                        "why": f"{_and(own)} may be drawn over an earlier plan, and {'their' if len(own) > 1 else 'its'} place is not confirmed. The lines are shown where {'these sheets draw' if len(own) > 1 else 'this sheet draws'} them"})
    by_hand = {str(e.get("tag")) for e in parts if e["kind"] == "electric_riser" and e["extra"]["system"] == "electric"}
    out.append({"kind": "electric run", "kinds": ["electric run"], "what": f"Electric lines and {'other ' if by_hand else ''}electric pipes that go up", "levels": [],
                "why": _no_electric(line_rows) + (f". Only the {len(by_hand)} electric risers that people placed are drawn" if len(by_hand) > 1 else ". Only the one electric riser that a person placed is drawn" if by_hand else "")})
    if risers:
        out.append({"kind": KINDS["duct_riser"], "kinds": [KINDS["duct_riser"], KINDS["sprinkler_riser"]], "what": "Ducts and sprinkler pipes that go up and down", "levels": [], "why": risers})
    return out


#: what a row of lines says of the ducts whose note names a floor that their plan does not (lib.plan_run_lines.rows)
_NOTED_FOR = re.compile(r"with a note for floors? ([\d, ]+), which this plan does not name")
#: why a row has no line, when it says already that its lines are not on this plan
_ALL_BESIDE = "none of its lines is drawn on this floor's plan"


def _left_beside(kind: str, line_rows: Sequence[dict], floors_said) -> List[Dict[str, Any]]:
    """What a sheet of ducts or sprinkler lines draws beside the plan of the floor, and the ducts that are noted for a floor their plan does not name."""
    of = [r for r in line_rows if r.get("record_type") == "model3d_lines" and TRADES.get(str(r.get("trade"))) == kind]
    row = lambda what, levels, why: {"kind": KINDS[kind], "kinds": [KINDS[kind]], "what": what, "levels": levels, "why": why}          # noqa: E731
    sheet = lambda r: str(r.get("sheet") or "a sheet without a number")                                                                # noqa: E731
    out, beside = [], sorted((r for r in of if int(r.get("beyond") or 0) > 0 and r.get("why_none") != _ALL_BESIDE), key=lambda r: _height_of(str(r.get("level"))))
    if beside:
        fl = sorted({str(f) for r in beside for f in (r.get("levels") or [r.get("level")]) if f}, key=_height_of)
        out.append(row("Some " + WHAT[kind].lower() + floors_said(fl), fl, f"these lines stand outside the plan of the floor on their sheet: {_and(_on_sheets((int(r['beyond']), sheet(r)) for r in beside))}"))
    noted: Dict[Tuple[str, ...], List[str]] = defaultdict(list)
    for r in of:
        for note in r.get("notes") or ():
            m = _NOTED_FOR.search(str(note))
            if m:
                noted[tuple(f"FLOOR_{n}" for n in re.findall(r"\d+", m[1]))].append(sheet(r))
            elif "outside this plan" not in str(note):                             # one that is not known here is not left out in silence
                out.append(row("Some " + WHAT[kind].lower() + " of " + sheet(r), [], str(note)))
    for fl, sheets in sorted(noted.items(), key=lambda t: [_height_of(f) for f in t[0]]):
        own = sorted(dict.fromkeys(sheets))
        out.append(row(f"{WHAT[kind]}{floors_said(list(fl))} that a note on {_and(own)} speaks of", list(fl),
                       "the plan they are drawn on does not name that floor, so they are shown on the floor of that plan"))
    return out


def work_sentences(parts: Sequence[dict], floors_said) -> List[str]:
    """What a person has to know of lines that come from a plan that is not titled as the new work, or are laid on the plan of the existing building."""
    by: Dict[Tuple[str, str, str], set] = defaultdict(set)
    for e in parts:
        if e.get("work_said"):
            by[(e["kind"], str(e.get("sheet_from")), str(e["work_said"]))].add(e["level"])
    return [f"{WHAT[kind]}{floors_said(sorted(fl, key=_height_of))} are drawn from {sheet}. {said}" for (kind, sheet, said), fl in sorted(by.items(), key=lambda t: t[0])]


def _never_read(line_rows: Sequence[dict]) -> List[Dict[str, Any]]:
    """What is said of sprinkler lines and ducts when no sheet of theirs is stored: that the set has none, that the last reading failed on them, or that it was
    read before the app looked for them. The reading leaves a row that it looked (lib.plan_run_lines.looked)."""
    rows = [r for r in line_rows if r.get("record_type") == "model3d_lines"]
    failed = any(r.get("looked") == "failed" for r in rows)
    none = [k for k in (SPRINKLER, DUCT) if not any(TRADES.get(str(r.get("trade"))) == k for r in rows)]
    say = lambda kinds, what, why: {"kind": KINDS[kinds[0]], "kinds": [KINDS[k] for k in kinds], "what": what, "levels": [], "why": why}          # noqa: E731
    out = []
    name = {SPRINKLER: "sprinkler", DUCT: "mechanical"}
    # the set has sheets of the trade, and no title of theirs names a floor's plan: which they are, and not that there are none
    aside = {k: list(dict.fromkeys(n for r in rows for t, ns in (r.get("aside") or {}).items() if TRADES.get(str(t)) == k for n in ns)) for k in none if not failed}
    for k in [k for k in none if aside.get(k)]:
        n = aside[k]
        out.append(say([k], WHAT[k], f"no title of the {name[k]} sheets of this set ({', '.join(n[:6])}{f' and {len(n) - 6} more' if len(n) > 6 else ''}) names the plan of a floor"))
    left = [k for k in none if not aside.get(k)]
    if left:
        why = "the last reading of the drawings could not read them; read the plans again" if failed else \
            f"no {_and([name[k] for k in left]).replace(' and ', ' or ')} plan was found in this set" if rows else \
            "these drawings were read before the app looked for them; read the plans again to see them"
        out.append(say(left, _one([WHAT[k] for k in left]), why))
    if failed and len(none) < 2:
        old = [k for k in (SPRINKLER, DUCT) if k not in none]
        out.append(say(old, _one([WHAT[k] for k in old]) + " of the last reading", "it could not read them; what is drawn is from the reading before it"))
    return out


def _no_electric(line_rows: Sequence[dict]) -> str:
    """Why no electric is drawn: the electrical sheets of the set by name, each with the reason that is stored with it, those that may show electric, or that there
    are none. A reading from before the app told the sure ones from the others is looked at again by the names of its sheets."""
    from lib import plan_electric_sheets as ES
    from lib.plan_run_lines import ELECTRIC_WHY, MAYBE_WHY
    by: Dict[str, List[str]] = defaultdict(list)
    looks = [r["electric"] for r in line_rows if r.get("electric")]
    today = any("maybe" in e for e in looks)
    seen = set()
    for r in line_rows:
        if r.get("trade") == "electrical" and r.get("why_none"):
            why, name = str(r["why_none"]), str(r.get("sheet") or r.get("sheet_title") or "a sheet without a number")
            seen.add(name)
            if why == ELECTRIC_WHY and not today:
                kind = ES.kind_of({"sheet_number": r.get("sheet"), "sheet_title": r.get("sheet_title")})
                if kind != "power":
                    why = MAYBE_WHY if kind else ""
            if why:
                by[why].append(name)
    by[ELECTRIC_WHY] += [s for e in looks for s in e.get("sheets") or () if s not in seen]
    by[MAYBE_WHY] += [s for e in looks for s in e.get("maybe") or () if s not in seen]
    maybe = sorted(dict.fromkeys(by.pop(MAYBE_WHY)))
    by = {why: v for why, v in by.items() if v}
    if by or maybe:
        def names(v):
            v = sorted(dict.fromkeys(v))
            return _and(v) if len(v) <= 6 else ", ".join(v[:5]) + f" and {len(v) - 5} more"
        return "; ".join([f"{names(v)}: {why}" for why, v in by.items()] + ([f"{ES.maybe_words(maybe)}: {ES.NOT_YET}"] if maybe else []))
    return NONE_ELECTRIC if any(r.get("looked") == "read" for r in line_rows) else NO_ELECTRIC


_SHEET = re.compile(r"\b" + SHEET_LEAD + r"[A-Z]{1,3}-\d{1,4}(?:\.\d{1,2})?(?![\d-])")
_NO_HEIGHT = re.compile(r"no height was read on the drawings for the .+? and the level above it")
_NO_PLACE = re.compile(r"^(?:the sheet does not register to the base plan|this sheet's plan does not line up with the base plan|not placed on the architectural plan).*$", re.S)
NO_PLACE = "the plan of this floor could not be lined up with the plans of the other floors"
NO_SHEET = {PIPE: "no plumbing drawing that was read names this floor", SPRINKLER: "no sprinkler drawing that was read names this floor",
            DUCT: "no mechanical drawing that was read names this floor"}


def _height_of(level: str) -> Tuple[int, int, str]:
    """Floors from the bottom up."""
    n = re.fullmatch(r"FLOOR_(\d+)", level)
    return (1, int(n.group(1)), "") if n else (0 if level in ("BELOW_SLAB", "CELLAR", "BASEMENT") else 2, 0, level)


def _on_sheets(counted) -> List[str]:
    """["14 on SP-200.00", "2 on SP-201.00"]: a sheet that draws several plans is said once, with the sum."""
    by: Dict[str, int] = {}
    for n, sheet in counted:
        by[sheet] = by.get(sheet, 0) + n
    return [f"{n} on {sheet}" for sheet, n in by.items()]


def _and(names: Sequence[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1] if names else ""


def _one(names: Sequence[str]) -> str:
    """"Sideways pipes, sprinkler lines and ducts"."""
    return _and([n if not i else n[0].lower() + n[1:] for i, n in enumerate(names)])


# ── ducts and sprinkler pipes that go up and down: from the kept sleeve drawing ─────────────────────────────────────────────

#: raised when `risers_of` gives something else: rows made by another are made again
RISERS_VERSION = 4
#: electric is only drawn from an electrical drawing
NO_ELECTRIC = "no electrical drawing was read for these plans"
NONE_ELECTRIC = "no electrical drawing was found in this set"
#: why none is drawn
RISERS_COMING = "the app is placing them now; open this page again in a minute"
RISERS_AGAIN = "the app could not work them out the last time, and tries again by itself"
RISERS_FAILED = "the app tried several times and could not work them out from these drawings"
#: how often one version of the app tries, and how long it leaves between two tries (seconds)
RISERS_TRIES, RISERS_REST_S = 3, 300
#: of so many versions of the app the tries are kept
RISERS_VERSIONS = 6
RISERS_NONE = "these drawings have no sleeve drawing yet, and that is where the app reads them"
#: within this (feet) the hole in the slab under a floor and the one over it are one duct or pipe
SAME_RISER_FT = 0.5


def risers_of(docs: Sequence[dict]) -> List[Dict[str, Any]]:
    """What the model needs of the floors of a sleeve drawing (lib.plan_sleeve_store.floors), kept small: for each slab the ducts, sprinkler and standpipes the
    drawings prove to pass it, what each plumbing pipe that passes it carries, with its size where one is printed, and what the drawing says of the pipes marked DROP."""
    from lib import plan_drops_told as TD
    out = []
    for d in docs:
        fr = d.get("frame") or {}
        none = none_passes(d)
        if not fr.get("a_page_id"):
            out.append({"floor": str(d["floor"]["key"]), "page_id": "", "sheet": None, "ducts": [], "pipes": [], "none": none})
            continue
        ducts = [{"id": x["id"], "what": x["kind"], "service": x["service"], "tag": x.get("tag"), "at": x["at_pt"], "outline": x.get("outline_pt") if x.get("shape") != "round" else None,
                  "in": (x.get("size") or {}).get("in") if (x.get("size") or {}).get("status") == "printed" else None,
                  "size": (x.get("size") or {}).get("text") if (x.get("size") or {}).get("status") == "printed" else None, "sheet": (x.get("source") or {}).get("sheet")}
                 for x in d.get("ducts") or () if x.get("at_pt")]
        pipes = [{"at": x["at_pt"], "service": x["service"], "basis": x.get("service_basis"), "size": x["pipe_size"]["text"] if (x.get("pipe_size") or {}).get("status") == "printed" else None}
                 for x in d.get("sleeves") or () if x.get("at_pt") and x.get("service") in SYSTEMS]
        out.append({"floor": str(d["floor"]["key"]), "page_id": str(fr["a_page_id"]), "sheet": fr.get("a_sheet"), "ducts": ducts, "pipes": pipes, **({"none": none} if none else {})})
        out[-1]["drops"] = TD.verdicts(d)
        placed = [{"id": x["id"], "no": x["no"], "trade": x["trade"], "service": x["service"], "each": x.get("each_pt") or [x["at_pt"]], "in": x.get("size_in"), "size": (x.get("size") or {}).get("text"),
                   "count": x.get("count") or 1, "by": x.get("by")} for x in d.get("added") or () if x.get("at_pt")]
        if placed:
            out[-1]["placed"] = placed
    # a riser whose place on a floor must be shown again is not drawn there, and that is said; so is one on a floor without a plan
    for d in docs:
        ask = [{k: x.get(k) for k in ("id", "no", "trade", "service", "why")} for x in d.get("added_open") or ()]
        gaps = LA.for_the_3d(d)
        if gaps:
            next(f for f in out if f["floor"] == str(d["floor"]["key"]))["lacks"] = gaps
        if ask:
            own = next((f for f in out if f["floor"] == str(d["floor"]["key"])), None)
            if own is None:
                out.append(own := {"floor": str(d["floor"]["key"]), "page_id": "", "sheet": None, "ducts": [], "pipes": []})
            own["placed_open"] = ask
    return out


def none_passes(d: dict) -> Dict[str, str]:
    """{"duct_riser" / "sprinkler_riser": why the sleeve drawing has none of it through this floor's slab}, for each of the two it has none of."""
    info, out = d.get("duct_info") or {}, {}
    for kind, trade, plan in (("duct_riser", "mechanical", "mechanical"), ("sprinkler_riser", "sprinkler", "sprinkler")):
        if any((x.get("kind") == "duct") == (kind == "duct_riser") and x.get("at_pt") for x in d.get("ducts") or ()):
            continue
        its = [s for s in info.get("sheets") or () if s.get("trade") == trade]
        used = [str(s["sheet"]) for s in its if s.get("used") and s.get("sheet")]
        lost = [n for n in info.get("not_placed") or () if (n.get("service") == "duct" or "air" in str(n.get("service"))) == (kind == "duct_riser")]
        if not (d.get("frame") or {}).get("a_page_id"):
            out[kind] = "no architect's plan of the floor over it could be used"
        elif lost:
            names = list(dict.fromkeys(str(n["sheet"]) for n in lost if n.get("sheet")))
            out[kind] = f"{_and(names) or 'the drawing'} name{'' if len(names) > 1 or ' and ' in _and(names) else 's'} some, and where they pass the slab over this floor could not be proven"
        elif used:
            out[kind] = f"{_and(used)} show{'' if len(used) > 1 else 's'} none that passes the slab over this floor"
        elif its:
            out[kind] = f"{its[0].get('sheet')}, the {plan} plan of the floor over it, could not be used" + (f": {its[0]['why_not']}" if its[0].get("why_not") else "")
        elif (info.get("maybe") or {}).get(trade):
            from lib import plan_sleeve_ducts as DU
            out[kind] = "; ".join(t.removesuffix(".") for t in DU.maybe_said(info["maybe"][trade], plan, "the floor over it", False))
        else:
            out[kind] = f"no {plan} plan of the floor over it was found in this set"
    return out


def riser_gaps(floors: Sequence[dict], parts: Sequence[dict], building: Sequence[str], floors_said, *, levels: Dict[str, dict], known: Iterable[str] = ()) -> List[Dict[str, Any]]:
    """What is said of every floor of the building that has no duct, or no sprinkler pipe, going up through the slab over it: [{"kind", "kinds", "what", "why",
    "levels"}], one line for the floors and trades with one reason. Only where the sleeve drawing gave the 3D its floors: without it there is one line for all."""
    if not floors:
        return []
    order = sorted(levels, key=lambda k: levels[k]["bottom"])
    names = {level_token(f["floor"]): f for f in floors}
    over = {_under(t, levels, order, [*known, *names]): f for t, f in names.items()}
    at: Dict[str, Dict[str, List[str]]] = defaultdict(dict)                       # why -> {floor: the kinds}
    for kind in ("duct_riser", "sprinkler_riser"):
        have = {e["level"] for e in parts if e["kind"] == kind}
        for lvl in building:
            if lvl not in have and lvl in levels:
                f = over.get(lvl)
                why = NO_SLAB_OVER if f is None else (f.get("none") or {}).get(kind) or NO_PLACE_OVER
                at[why].setdefault(lvl, []).append(kind)
    out = []
    for why, its in at.items():
        for kinds in dict.fromkeys(tuple(v) for v in its.values()):
            lvls = sorted((k for k, v in its.items() if tuple(v) == kinds), key=_height_of)
            out.append({"kind": KINDS[kinds[0]], "kinds": [KINDS[k] for k in kinds], "what": _one([WHAT[k] for k in kinds]) + floors_said(lvls), "why": why, "levels": lvls})
    return out


def pipe_gaps(floors: Sequence[dict], building: Sequence[str], floors_said) -> List[Dict[str, Any]]:
    """What the set has no plumbing plan for, or none that could be used, floor by floor (lib.plan_sleeve_lacks): one line for the floors with one reason."""
    at: Dict[Tuple[str, str], List[str]] = defaultdict(list)
    for f in floors:
        for x in f.get("lacks") or () if level_token(f["floor"]) in set(building) else ():
            at[(x["what"], x["why"])].append(level_token(f["floor"]))
    return [{"kind": KINDS["pipe_riser"], "what": what + floors_said(sorted(lvls, key=_height_of)), "why": why, "levels": sorted(lvls, key=_height_of)} for (what, why), lvls in at.items()]


def slabs_over(floors: Sequence[dict], building: Sequence[str], *, levels: Dict[str, dict], known: Iterable[str] = ()) -> set:
    """The slabs that lie over a floor of the building: what is refused of them is said by riser_gaps, at the floor under them."""
    order, names = sorted(levels, key=lambda k: levels[k]["bottom"]), [level_token(f["floor"]) for f in floors]
    return {t for t in names if _under(t, levels, order, [*known, *names]) in set(building)}


NO_PLACE_OVER = "the plan of the floor over it could not be lined up with the plans of the other floors"
NO_SLAB_OVER = "the sleeve drawing has no plan of the slab over this floor, and that is where the app reads them"


def placed_mark(person: Optional[dict], track: str) -> Optional[str]:
    """What the risers a person placed in one set of drawings, and his answers about pipes marked DROP, are known again by; None when there are none."""
    from lib import plan_drops_told as TD
    drops = TD.mark(person, track)
    live = sorted((r for r in (person or {}).get("added") or () if r.get("set") == track and not r.get("removed")), key=lambda r: str(r.get("id")))
    return hashlib.sha1(repr([(r.get("id"), r.get("no"), r.get("trade"), r.get("what"), r.get("size_in"), r.get("count"), r.get("way"), r.get("floors"), sorted((f, p.get("at")) for f, p in (r.get("places") or {}).items()),
                               r.get("by"), r.get("at")) for r in live] + ([drops] if drops else [])).encode()).hexdigest()[:16] if live or drops else None


def tries_of(row: Optional[Dict[str, Any]]) -> Dict[str, Tuple[int, Any]]:
    """{version of the app: (how often it could not take the risers out, when it tried last)}. While a new version takes the place of an old one both run, and
    each counts its own tries: one row holds them all."""
    if not (row or {}).get("failed"):
        return {}
    if row.get("tries_of"):
        return {str(r): (int(n), at) for r, n, at in row["tries_of"]}
    return {str(row.get("release") or ""): (int(row.get("tries") or 1), row.get("created_at"))}


def one_more(row: Optional[Dict[str, Any]], release: str, now) -> List[list]:
    """`tries_of` as it is stored, with this version's try that has just failed; the versions that tried last."""
    said = tries_of(row)
    said[release] = (said.get(release, (0, None))[0] + 1, now)
    return [[r, n, at] for r, (n, at) in sorted(said.items(), key=lambda q: str(q[1][1]))][-RISERS_VERSIONS:]


def given_up(row: Optional[Dict[str, Any]], release: str) -> bool:
    """Whether this version of the app has tried as often as it does."""
    return tries_of(row).get(release, (0, None))[0] >= RISERS_TRIES


def try_again(row: Dict[str, Any], release: str, now) -> bool:
    """Whether risers that could not be taken out are tried once more: a few times with a rest between them (it may have been a full memory), and again by every
    new version of the app."""
    if not row.get("failed"):
        return False
    n, at = tries_of(row).get(release, (0, None))
    if not n:
        return True
    if getattr(at, "tzinfo", None) is None and hasattr(at, "replace"):
        at = at.replace(tzinfo=now.tzinfo)
    return n < RISERS_TRIES and (not hasattr(at, "timestamp") or (now - at).total_seconds() >= RISERS_REST_S)


def level_token(floor: str) -> str:
    """The model's word for a floor of the sleeve drawing: 7 -> FLOOR_7, roof -> ROOF."""
    return f"FLOOR_{int(floor)}" if floor.isdigit() else floor.strip().upper().replace(" ", "_").replace("-", "_")


def sound(floors: Sequence[dict]) -> Tuple[List[dict], List[Dict[str, Any]]]:
    """(the floors with every riser whose place is a place, what is said of the others): one bad row does not keep the building from being drawn."""
    out, lost = [], Counter()
    fits = {"ducts": lambda x: points([x["at"]]) and (not x.get("outline") or points(x["outline"])), "pipes": lambda x: points([x["at"]]), "placed": lambda x: points(x["each"]) and
            (x.get("in") is None or number(x["in"]))}
    for f in floors:
        try:
            f = dict(f, floor=str(f["floor"]), page_id=str(f.get("page_id") or ""), ducts=f.get("ducts") or [], pipes=f.get("pipes") or [])
        except _BAD:
            lost["?"] += 1
            continue
        for k, fit in fits.items():
            kept = []
            for x in f.get(k) or ():
                try:
                    ok = fit(x)
                except _BAD:
                    ok = False
                if ok:
                    kept.append(x)
                else:
                    lost[level_token(f["floor"])] += 1
            if k in f:
                f[k] = kept
        out.append(f)
    return out, [{"kind": KINDS["duct_riser"], "what": f"{n} upright duct{'s' if n > 1 else ''} or pipe{'s' if n > 1 else ''}", "levels": [lvl] if lvl != "?" else [],
                  "why": "what is stored of the place is no place on the plan" + ("" if lvl == "?" else f" ({lvl.replace('_', ' ').lower()} slab)")} for lvl, n in sorted(lost.items())]


def settle_pipes(stacks: Sequence[dict], floors: Sequence[dict], offset_of, ppf: float) -> None:
    """A plumbing riser takes the system and the size that the sleeve drawing proves for the very same circle, where the plan alone does not give them."""
    by: Dict[str, List[Tuple[float, float, dict]]] = defaultdict(list)
    for f in floors:
        off = offset_of(f["page_id"])
        if off:
            by[level_token(f["floor"])] += [(p["at"][0] - off[0], p["at"][1] - off[1], p) for p in f["pipes"]]
    for e in stacks:
        x = e["extra"]
        if x["system"] and x["size_said"]:
            continue
        _k, cx, cy, r = e["shapes"][0]
        near = [p for px, py, p in by.get(e["level"], ()) if math.dist((px, py), (cx, cy)) <= 0.34 * r + 0.3]
        if len(near) != 1 or x["system"] and near[0]["service"] != x["system"]:
            continue
        p = near[0]
        if not x["system"]:
            x["system"], x["system_note"] = p["service"], "Told from " + str(p["basis"]) + "."
        if p["size"] and not x["size_said"]:
            e["size"], x["size_said"] = p["size"], True


#: the part a placed riser of each trade is, and what the drawing's own words for that trade are. What else a person placed is of no trade the app knows.
PLACED = {"electric": ("electric_riser", "electric"), "fire_alarm": ("electric_riser", "fire alarm"), "low_voltage": ("electric_riser", "low voltage"),
          "refrigerant": ("pipe_riser", "refrigerant or condensate")}


NO_FLOOR_UNDER = "the height of the floor under it was not read"


def _under(lvl: str, levels: Dict[str, dict], order: Sequence[str], known: Iterable[str] = ()) -> Optional[str]:
    """The floor whose ceiling is the slab of `lvl`, or None. `known`: every floor the set names, also those whose height was not read. The roof lies on the top floor
    of the building: the highest one with a height is that only when the mark over it is the roof's and no floor of the set is higher. And a floor is never the one
    under another when the set has a floor between the two."""
    if lvl in levels:
        got = next((k for k in order if abs(levels[k]["top"] - levels[lvl]["bottom"]) < 1e-6), None)
    else:
        got = order[-1] if order and lvl == "ROOF" and levels[order[-1]].get("top_token") == "ROOF" else None
    if got is None:
        return None
    lo, hi, floors = _storey(got), _storey(lvl), [n for n in map(_storey, known) if n is not None]
    return None if lo is not None and any(n > lo and (hi is None and lvl == "ROOF" or hi is not None and n < hi) for n in floors) else got


def _storey(level: Any) -> Optional[int]:
    m = re.fullmatch(r"FLOOR_(\d+)", str(level))
    return int(m.group(1)) if m else None


def placed_parts(floors: Sequence[dict], floors_said, *, levels: Dict[str, dict], offset_of, slab_ft: Dict[str, float], ppf: float, sheets: Dict[str, str], known: Iterable[str] = ()) -> Tuple[List[dict], List[dict]]:
    """(the risers people placed in the sleeve drawing, what is said of those that are not drawn). No drawing shows them, and each part says who placed it."""
    order = sorted(levels, key=lambda k: levels[k]["bottom"])
    at = {level_token(f["floor"]): f for f in floors}
    out, no = [], defaultdict(list)
    for lvl, f in at.items():
        under, off = _under(lvl, levels, order, [*known, *at]), offset_of(f["page_id"]) if f["page_id"] else None
        for x in f.get("placed_open") or ():
            no[(x["no"], x["service"], x["trade"], f"{x['why']}. Show its place again in the sleeve drawing")].append((lvl, under))
        for x in f.get("placed") or ():
            if off is None or under is None:
                no[(x["no"], x["service"], x["trade"], NO_PLACE if off is None else NO_FLOOR_UNDER)].append((lvl, under))
                continue
            li, kind, system = levels[under], *PLACED.get(x["trade"], ("other_riser", None))
            low = any(q["id"] == x["id"] for q in (at.get(under) or {}).get("placed") or ())
            n, who = x["count"], x.get("by") or "a person"
            size = f"Size {x['size']}, as given by that person." if x.get("size") else "Its size was not given." + (f" It has {n} pipes, and one line stands for all of them." if n > 1 else "")
            r = float(x["in"]) / 24.0 if x.get("in") else STANDARD_FT[PIPE] / 2.0
            out.append({"kind": kind, "shapes": [("circle", px - off[0], py - off[1], r * ppf) for px, py in x["each"]], "z0": li["bottom"] if low else max(li["bottom"], HIGH.underside(li, under, slab_ft.get(under)) - HIGH.RISER_TOP_FT),
                        "z1": li["top"], "level": under, "sheet": sheets.get(f["page_id"]) or str(f["sheet"] or ""), "status": "placed", "height_status": "through the slab over this floor - height not confirmed",
                        "label": f"{x['service']} {x['no']}", "tag": x["no"], "size": x.get("size"), "ppf": ppf, "rid": f"plan_sleeve_answers:{x['id']}@{under}", "light": True, "derived": True,
                        "extra": {"system": system or x["service"], "size_said": False, "placed_by": who, "height_said": f"Placed by {who}, not taken from a drawing. {size} It goes up through the slab over this floor. " + (
                            "It is drawn from the floor under it, which it passes too." if low else "Where on this floor it begins is not known, so only its top is drawn.")}})
    said = []
    for (name, service, trade, why), where in no.items():
        kind = PLACED.get(trade, ("other_riser", None))[0]
        what = f"The part of {service} {name} that comes up through the slab" if why == NO_FLOOR_UNDER else f"{service[:1].upper()}{service[1:]} {name} that a person placed"
        said.append({"kind": KINDS[kind], "what": what + floors_said([lvl for lvl, _u in where]), "levels": [u for _l, u in where if u], "why": why})
    return out, said


def riser_parts(floors: Sequence[dict], *, levels: Dict[str, dict], offset_of, refused, slab_ft: Dict[str, float], ppf: float, sheets: Dict[str, str], known: Iterable[str] = ()) -> List[dict]:
    """The ducts, sprinkler pipes and standpipes that pass the slabs. What passes the slab over a floor is drawn on that floor: from its own slab up where the same
    thing passes that one too, else from the ceiling, for nothing says where on the floor it begins."""
    at: Dict[str, List[Tuple[float, float, dict, dict]]] = defaultdict(list)
    for f in floors:
        lvl = level_token(f["floor"])
        off = offset_of(f["page_id"])
        if off is None:
            for x in f["ducts"]:
                refused.add("duct_riser" if x["what"] == "duct" else "sprinkler_riser", x["id"], str(x["sheet"] or ""), lvl, "this sheet's plan does not line up with the base plan", "riser")
            continue
        at[lvl] += [(x["at"][0] - off[0], x["at"][1] - off[1], x, dict(f, off=off)) for x in f["ducts"]]
    order = sorted(levels, key=lambda k: levels[k]["bottom"])
    out = []
    for lvl, items in at.items():
        under = _under(lvl, levels, order, [*known, *(level_token(f["floor"]) for f in floors)])
        for x, y, d, f in items:
            kind = "duct_riser" if d["what"] == "duct" else "sprinkler_riser"
            if under is None:
                refused.add(kind, d["id"], str(d["sheet"] or ""), lvl, "they come up from a floor whose height was not read", "riser")
                continue
            li = levels[under]
            low = any(q[2]["what"] == d["what"] and math.dist((q[0], q[1]), (x, y)) <= SAME_RISER_FT * ppf for q in at.get(under, ()))
            z0, z1 = li["bottom"] if low else max(li["bottom"], HIGH.underside(li, under, slab_ft.get(under)) - HIGH.RISER_TOP_FT), li["top"]
            system = {"sprinkler": "sprinkler", "standpipe": "standpipe", "standpipe and sprinkler": "standpipe"}.get(d["service"])
            size = d.get("in")
            r = (float(size[0]) if isinstance(size, (list, tuple)) else float(size) if size else None)
            if d.get("outline") and len(d["outline"]) >= 3:
                shape = ("prism", [(px - f["off"][0], py - f["off"][1]) for px, py in d["outline"]])
            else:
                shape = ("circle", x, y, (r / 24.0 if r else STANDARD_FT[SPRINKLER if kind == "sprinkler_riser" else DUCT] / 2.0) * ppf)
            extra = {"system": system, "size_said": bool(d.get("size")), "height_said": "It goes up through the slab over this floor. " + (
                "It is drawn from the floor under it, which it passes too." if low else "Where on this floor it begins is not printed, so only its top is drawn.")}
            if d["service"] == "standpipe and sprinkler":
                extra["system_note"] = "One pipe for the standpipe and the sprinklers."
            elif system is None:
                extra["system_note"] = "What air this duct carries is not read."
            out.append({"kind": kind, "shapes": [shape], "z0": z0, "z1": z1, "level": under, "sheet": sheets.get(f["page_id"]) or str(f["sheet"] or ""), "status": "drawn", "height_status":
                        "through the slab over this floor - height not confirmed", "label": KINDS[kind] + (f" {d['tag']}" if d.get("tag") else ""), "tag": d.get("tag"), "size": d.get("size"),
                        "ppf": ppf, "rid": f"plan_sleeve_drawings:{d['id']}@{under}", "light": True, "derived": True, "read_sheet": d.get("sheet"), "extra": extra})
    return out
