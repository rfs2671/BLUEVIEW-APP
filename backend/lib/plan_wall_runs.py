"""A WALL MADE OF WINDOWS AND DOORS: what fills the gap between two wall ends, read piece by piece from one end.

lib.plan_doors reads a window that stands alone between two wall ends, and a door whose leaf stands on one. Two windows
side by side, a door with a fixed glass piece beside it, or a window beside a door have no wall between them: each of
them ends at the next one, and the wall as a whole was left as a hole in the building.

THE RULE. From the free end of a wall piece the reader goes along that wall's own line and thickness, at any angle. The
next thing must start within a frame's width of where the last one ended:
  a window    four or more lines along the wall that start and end together, a frame line drawn across at both ends
              (the lines of a sash may be broken at its middle bar)
  a door      read from its drawn swing (lib.plan_doors, or lib.plan_door_leaves for a leaf that hangs on a frame)
  door glass  one or more lines along the wall between a door's frame and the next thing, framed at both ends
  a wall      the run is closed
What it finds is kept when the run reaches a wall again, so that every inch between two walls is accounted for; or, in a
run that breaks off, for a window whose own size or mark is printed beside it, as far as the run goes unbroken. Nothing
is kept on lines alone, and nothing is filled in: a run that meets a blank ends there.

For the 3D picture and its counts. It reads the wall rows and changes none, and it never removes what was read before.
Pure of the database and of R2."""
from __future__ import annotations

import math
import types
from typing import Any, Dict, List, Optional, Sequence, Tuple

from lib import plan_doors as PD

#: between two things that touch there is at most a frame, a mullion or a jamb piece (inches)
FRAME_IN = 8.0
#: a wall that windows stand in is this thick (inches)
WALL_IN = (7.5, 26.0)
#: ... and where the wall's own reader saw it stop at glass, this thick
GLAZED_IN = (3.5, 26.0)
GLAZED_LINES = 3
#: a window's length, and that of the fixed glass beside a door (inches)
WINDOW_IN = (18.0, 130.0)
GLASS_IN = (6.0, 48.0)
#: a shop front whose mark is printed at it may be this long (inches)
MARKED_IN = 200.0
#: the bar in the middle of a sash (inches): its lines are broken there
BAR_IN = 7.0
#: the lines of one window start and end together within this (inches)
TOGETHER_IN = 5.0
LINES_MIN = 4
#: ... of a window whose size or mark is printed beside it, between two wall ends: the lines that begin and end there
OWN_LINES_MIN = 2
#: a printed size agrees with the drawn length within this (inches); a size or a mark stands this near its window (inches)
AGREE_IN, BESIDE_IN = 6.0, 40.0
#: a door's width, and how near its printed size comes to it (inches)
DOOR_IN, DOOR_AGREE_IN = (16.0, 62.0), 3.0
#: a swing drawn alone is a quarter of a circle, or nearly (degrees), and its closed end lies this near the wall's line (degrees)
SWING_DEG, SWING_OFF_DEG = 70.0, 8.0
#: ... and it is looked for this far about its size or its mark (inches)
SWING_ROUND_IN = 75.0
#: glass that is left beside a door in one frame (inches)
REST_IN = 10.0
#: the thickest wall a door is drawn in (inches)
DOOR_WALL_IN = 16.0
#: a page of more strokes than this is looked at only round the places a door may be, this far about each (inches)
DENSE, ROUND_IN = 60000, 110.0
#: how far past the end of a doorway its printed size or its mark may stand (inches)
BESIDE_DOOR_IN = 30.0
#: this share of the wall's thickness is crossed by a line where a frame ends
ACROSS_MIN = 0.3
#: ... and this share by the bar between two parts of one window, which is as deep as its glass only
BAR_MIN = 0.2
#: ... and a wall is no deeper than this where a window's frame stands in it, whatever pier stands at its end (inches)
FRAME_DEEP_IN = 14.5
#: a window's middle line lies this near the middle of its wall; what lies further off stands in front of the wall (inches)
OFF_WALL_IN = 3.0
#: a stroke no longer than this is a concrete's dot (inches); this many of them in each third of a stretch, and it is concrete
SPECK_IN, SPECKS_MIN = 1.5, 3
#: a run is no longer than this many pieces
PIECES_MAX = 40


class _Frame:
    """One direction of the page: its walls, its lines, and what was read in it."""

    def __init__(self, theta: float, rects, drawings, ppi: float):
        self.theta, self.ppi = theta, ppi
        self.fr, self.back = PD._frame_fns(theta)
        self.lines = PD._Lines(drawings, theta)
        bodies = [r for r in PD.body_rects(drawings, 90.0 * ppi, theta) if min(r[2] - r[0], r[3] - r[1]) >= 3.0]
        self.own = [tuple(map(float, r)) for r in rects]
        self.walls = self.own + bodies
        self.filled = [d for d in drawings if d.get("filled") and all(len(it) > 2 for it in d["items"])]
        # the small strokes a concrete is dotted with
        self.specks = [((r[0] + r[2]) / 2, (r[1] + r[3]) / 2) for r in (d["rect"] for d in drawings if not d.get("filled"))
                       if max(r[2] - r[0], r[3] - r[1]) <= SPECK_IN * ppi]
        self.rows: Dict[Tuple[str, bool], List[Tuple[float, float, float]]] = {}

    def along(self, axis: str, bridged: bool) -> List[Tuple[float, float, float]]:
        k = (axis, bridged)
        if k not in self.rows:
            self.rows[k] = PD._merged_rows(self.lines._of(axis), BAR_IN * self.ppi if bridged else 2.6)
        return self.rows[k]


def _filled_at(filled: Sequence[dict], p: Tuple[float, float]) -> bool:
    """Is a wall's own (tan) fill drawn over this point? One fill may hold several closed outlines: the wall on both sides of
    a door is often one stroke, and the way from one outline to the next is no edge."""
    x, y = p
    for d in filled:
        x0, y0, x1, y1 = d["rect"]
        c = d.get("colour")
        if not (x0 <= x <= x1 and y0 <= y <= y1) or not c or len(c) != 3 or min(c) >= 250 or c[0] - c[2] <= 20:
            continue
        odd, first, last = False, None, None
        edges = []
        for it in d["items"]:
            a, b = it[1], it[-1]
            if last is None or math.dist(last, a) > 0.05:
                if first is not None:
                    edges.append((last, first))
                first = a
            edges.append((a, b))
            last = b
        if first is not None:
            edges.append((last, first))
        for (ax, ay), (bx, by) in edges:
            if (ay > y) != (by > y) and x < (bx - ax) * (y - ay) / (by - ay) + ax:
                odd = not odd
        if odd:
            return True
    return False


def _wall_there(f: _Frame, axis: str, a0: float, a1: float, c0: float, c1: float) -> bool:
    """Does the wall itself run on here: a wall piece, or a wall's fill, over a third of the length? Then no window is in it."""
    n, thin, cov, cur = a1 - a0, 0.25 * (c1 - c0), 0.0, a0
    for lo, hi in sorted((max(lo, a0), min(hi, a1)) for lo, hi, d0, d1 in (_span(r, axis) for r in f.walls)
                         if min(d1, c1) - max(d0, c0) >= thin and min(hi, a1) > max(lo, a0)):
        cov += max(hi - max(lo, cur), 0.0)
        cur = max(cur, hi)
    if cov > n / 3.0:
        return True
    pts = [(a0 + n * k / 6.0, c0 + (c1 - c0) * q) for k in range(1, 6) for q in (0.25, 0.5, 0.75)]
    return any(_filled_at(f.filled, f.back(p if axis == "h" else (p[1], p[0]))) for p in pts)


def _dotted(f: _Frame, axis: str, a0: float, a1: float, c0: float, c1: float) -> bool:
    """Is the stretch dotted like concrete from one end to the other? Then it is a wall or a pier, whatever lines run past it."""
    ps = [f.back(p if axis == "h" else (p[1], p[0])) for p in ((a0, c0), (a1, c0), (a1, c1), (a0, c1))]
    x0, x1, y0, y1 = min(p[0] for p in ps), max(p[0] for p in ps), min(p[1] for p in ps), max(p[1] for p in ps)
    n = [0, 0, 0]
    for q in f.specks:
        if x0 <= q[0] <= x1 and y0 <= q[1] <= y1:
            p = f.fr(q)
            a, c = p if axis == "h" else (p[1], p[0])
            if a0 < a < a1 and c0 < c < c1:
                n[min(2, int(3 * (a - a0) / (a1 - a0)))] += 1
    return min(n) >= SPECKS_MIN


def _span(r, axis):
    """(along from, along to, across from, across to) of a rectangle."""
    return (r[0], r[2], r[1], r[3]) if axis == "h" else (r[1], r[3], r[0], r[2])


def _distinct(cs: Sequence[float]) -> List[float]:
    out: List[float] = []
    for v in sorted(cs):
        if not out or v - out[-1] >= 0.6:
            out.append(v)
    return out


def _framed(f: _Frame, axis: str, at: float, c0: float, c1: float) -> bool:
    return f.lines.across(axis, at, c0, c1, tol=2.5 * f.ppi) >= ACROSS_MIN


def _window_from(f: _Frame, axis: str, cur: float, c0: float, c1: float) -> Optional[Dict[str, Any]]:
    """The window that starts at `cur` in the wall band [c0, c1]: four lines or more that start and end together."""
    ppi, pad = f.ppi, 1.5 * f.ppi
    for bridged in (False, True):
        rows = [r for r in f.along(axis, bridged) if c0 - pad <= r[0] <= c1 + pad and abs(r[1] - cur) <= FRAME_IN * ppi
                and WINDOW_IN[0] * ppi <= r[2] - r[1] <= WINDOW_IN[1] * ppi]
        best = None
        for q in rows:
            grp = [r for r in rows if abs(r[2] - q[2]) <= TOGETHER_IN * ppi and abs(r[1] - q[1]) <= TOGETHER_IN * ppi]
            cs = _distinct([r[0] for r in grp])
            if len(cs) >= LINES_MIN and (best is None or len(cs) > best["sash_lines"]):
                los, his = sorted(r[1] for r in grp), sorted(r[2] for r in grp)
                best = {"a0": los[len(los) // 2], "a1": his[len(his) // 2], "sash_lines": len(cs), "c": (cs[0] + cs[-1]) / 2}
        if best and _framed(f, axis, best["a0"], c0, c1) and _framed(f, axis, best["a1"], c0, c1) \
                and not _wall_there(f, axis, best["a0"], best["a1"], c0, c1):
            return best
    return None


def _glass_between(f: _Frame, axis: str, a0: float, a1: float, c0: float, c1: float) -> bool:
    """Is fixed glass drawn from `a0` to `a1`: a line along the wall over most of it, and a frame across at both ends?"""
    n = a1 - a0
    if not GLASS_IN[0] * f.ppi <= n <= GLASS_IN[1] * f.ppi:
        return False
    if not any(c0 <= r[0] <= c1 and min(r[2], a1) - max(r[1], a0) >= 0.6 * n and r[1] >= a0 - 2 * f.ppi and r[2] <= a1 + 2 * f.ppi
               for r in f.along(axis, False)):
        return False
    return _framed(f, axis, a0, c0, c1) and _framed(f, axis, a1, c0, c1) and not _wall_there(f, axis, a0, a1, c0, c1) \
        and not _dotted(f, axis, a0, a1, c0, c1)


def _printed(f: _Frame, axis: str, w: Dict[str, Any], labels, marks) -> bool:
    """Is the window's own size printed beside it, or its mark?"""
    n = (w["a1"] - w["a0"]) / f.ppi

    def near(x: float, y: float) -> bool:
        p = f.fr((x, y))
        a, c = p if axis == "h" else (p[1], p[0])
        return w["a0"] - f.ppi <= a <= w["a1"] + f.ppi and abs(c - w["c"]) <= BESIDE_IN * f.ppi
    return any(near(lb[0], lb[1]) and abs(lb[2] - n) <= AGREE_IN for lb in labels) or any(near(*m) for m in marks)


def _marked_gap(f: _Frame, axis: str, cur: float, c0: float, c1: float, labels, marks) -> Optional[Dict[str, Any]]:
    """A window drawn with fewer lines than four of its own (the wall's faces run on past it, or are drawn faint), between
    two wall ends with nothing else in the gap: only where its size or its mark is printed beside it, and with two lines
    or more that begin and end in the gap (one is enough where its mark is)."""
    ppi, mid = f.ppi, (c0 + c1) / 2
    stop = min((lo for lo, hi, d0, d1 in (_span(r, axis) for r in f.walls) if d0 - 1.0 <= mid <= d1 + 1.0 and lo > cur + 1.0), default=None)
    if stop is None or not WINDOW_IN[0] * ppi <= stop - cur <= WINDOW_IN[1] * ppi:
        return None
    n, t = stop - cur, TOGETHER_IN * ppi
    own = _distinct([r[0] for r in f.along(axis, True) if c0 + 0.5 <= r[0] <= c1 - 0.5
                     and abs(r[1] - cur) <= t and abs(r[2] - stop) <= t])
    if not own or not _framed(f, axis, cur, c0, c1) or not _framed(f, axis, stop, c0, c1) \
            or _wall_there(f, axis, cur, stop, c0, c1):
        return None
    w = {"a0": cur, "a1": stop, "c": mid, "sash_lines": len(own)}
    return w if _printed(f, axis, w, labels if len(own) >= OWN_LINES_MIN else (), marks) else None


def _in_frame(d: Dict[str, Any], f: _Frame) -> bool:
    return abs(float(d.get("frame_deg") or 0.0) - f.theta) < 1.5


def _reads_already(have: Sequence[Dict[str, Any]], axis: str, c: float, a0: float, a1: float, thick: float) -> Optional[Dict[str, Any]]:
    return next((d for d in have if d["axis"] == axis and abs(d["c"] - c) <= thick
                 and min(d["a1"], a1) - max(d["a0"], a0) > 0.3 * min(a1 - a0, d["a1"] - d["a0"])), None)


def _run(f: _Frame, axis: str, end: float, c0: float, c1: float, doors, windows, me, labels, marks) -> Tuple[List[Dict[str, Any]], bool]:
    """(the pieces met from the wall end `end` on, in order, does the run end at a wall)."""
    ppi, t = f.ppi, c1 - c0
    reach, mid = FRAME_IN * ppi, (c0 + c1) / 2
    cur, out = end, []
    while len(out) < PIECES_MAX:
        for r in f.walls:
            if r == me and not out:
                continue
            lo, hi, d0, d1 = _span(r, axis)
            if d0 - 1.0 <= mid <= d1 + 1.0 and hi > cur + 1.0 and lo - cur <= reach and lo >= cur - reach:
                return out, bool(out)
        nxt = None
        for kind, have in (("door", doors), ("window", windows)):
            for d in have:
                if d["axis"] == axis and c0 - 2 * ppi <= d["c"] <= c1 + 2 * ppi and abs(d["a0"] - cur) <= reach and d["a1"] > cur + reach:
                    nxt = {"kind": kind, "a0": d["a0"], "a1": d["a1"], "c": d["c"], "read": True}
                    break
            if nxt:
                break
        if nxt is None:
            w = _window_from(f, axis, cur, c0, c1)
            if w and w["a1"] > cur + reach:
                nxt = dict(w, kind="window", read=False)
        if nxt is None and not any(d["axis"] == axis and c0 - 2 * ppi <= d["c"] <= c1 + 2 * ppi and cur - reach <= d["a0"] <= cur + WINDOW_IN[1] * ppi
                                   for d in doors):
            w = _marked_gap(f, axis, cur, c0, c1, labels, marks)
            if w:
                nxt = dict(w, kind="window", read=False)
        if nxt is None:                       # fixed glass beside a door: up to the door after it, or from the door before it
            ahead = min((d["a0"] for d in doors if d["axis"] == axis and c0 - 2 * ppi <= d["c"] <= c1 + 2 * ppi and d["a0"] > cur), default=None)
            if ahead is not None and _glass_between(f, axis, cur, ahead, c0, c1):
                nxt = {"kind": "window", "a0": cur, "a1": ahead, "c": mid, "read": False, "beside_door": True, "sash_lines": 1}
            elif out and out[-1]["kind"] == "door":
                starts = [_span(r, axis) for r in f.walls]
                stops = sorted([lo for lo, hi, d0, d1 in starts if d0 - 1.0 <= mid <= d1 + 1.0 and lo > cur + reach]
                               + [d["a0"] for d in windows if d["axis"] == axis and c0 - 2 * ppi <= d["c"] <= c1 + 2 * ppi and d["a0"] > cur + reach])
                stop = stops[0] if stops else None
                if stop is not None and _glass_between(f, axis, cur, stop, c0, c1):
                    nxt = {"kind": "window", "a0": cur, "a1": stop, "c": mid, "read": False, "beside_door": True, "sash_lines": 1}
        if nxt is None:
            return out, False
        out.append(nxt)
        cur = nxt["a1"]
    return out, False


def _shut_in(f: _Frame, axis: str, lo: float, hi: float, c: float, others) -> int:
    """How many ends of a doorway close on something: a wall, a column, the next door or window. -1: a wall runs through it.
    A leaf half open is read with a swing to either side; only one of the two closes a doorway."""
    ppi, reach, at = f.ppi, FRAME_IN * f.ppi, [False, False]
    for r in f.walls:
        a0, a1, c0, c1 = _span(r, axis)
        if c0 - ppi <= c <= c1 + ppi and min(a1, hi) - max(a0, lo) > 0.25 * (hi - lo):
            return -1
        for k, e in enumerate((lo, hi)):
            at[k] = at[k] or math.hypot(max(a0 - e, e - a1, 0.0), max(c0 - c, c - c1, 0.0)) <= reach
    for d in others:
        if d["axis"] == axis and abs(d["c"] - c) <= DOOR_WALL_IN * ppi:
            at = [at[0] or abs(d["a1"] - lo) <= reach, at[1] or abs(d["a0"] - hi) <= reach]
    return int(at[0]) + int(at[1])


def _in_a_gap(f: _Frame, axis: str, lo: float, hi: float, c: float) -> bool:
    """Does a wall that was read end at either side of the doorway, on the door's own line, with no wall between?"""
    ppi, at, reach = f.ppi, [0, 0], FRAME_IN * f.ppi
    for r in f.own:
        a0, a1, c0, c1 = _span(r, axis)
        if not c0 - 3 * ppi <= c <= c1 + 3 * ppi or not 2.5 * ppi <= c1 - c0 or c1 - c0 > a1 - a0 and c1 - c0 > DOOR_WALL_IN * ppi:
            continue
        if min(a1, hi) - max(a0, lo) > 0.25 * (hi - lo):
            return False
        at[0] |= abs(a1 - lo) <= reach
        at[1] |= abs(a0 - hi) <= reach
    return bool(at[0] and at[1])


def _where_a_door_may_be(page, ppi: float, have: Sequence[Dict[str, Any]], glass: Sequence[Dict[str, Any]], labels, marks, round_in: float = 0.0):
    """The page as it is; of a very dense one only what is drawn round a size or a mark that no door and no window read answers.
    (Reading every leaf of a dense sheet again takes half a minute.)"""
    if len(page.drawings) <= DENSE and not round_in:
        return page
    done = [(PD._centre_page(d), (d["a1"] - d["a0"]) / 2 + BESIDE_DOOR_IN * ppi) for d in have]
    wins = [(PD._centre_page(d), (d["a1"] - d["a0"]) / 2 + BESIDE_DOOR_IN * ppi, d["width_in"]) for d in glass]
    spots = [p for p in [tuple(lb[:2]) for lb in labels if not any(abs(w - lb[2]) <= 6.0 and math.dist(lb[:2], c) <= r for c, r, w in wins)]
             + list(marks) if not any(math.dist(p, c) <= r for c, r in done)]
    r, kept = (round_in or ROUND_IN) * ppi, []
    for d in page.drawings if spots else ():
        x0, y0, x1, y1 = d["rect"]
        if any(x0 - r <= x <= x1 + r and y0 - r <= y <= y1 + r for x, y in spots):
            kept.append(d)
    return types.SimpleNamespace(drawings=kept, directed_word_boxes=page.directed_word_boxes, words=getattr(page, "words", None) or [],
                                 width=page.width, height=page.height) if kept else None


def _hung_doors(page, boxes, ppi: float, frames: Sequence[_Frame], have: Sequence[Dict[str, Any]], glass, labels, marks) -> List[Dict[str, Any]]:
    """The doors the count of doors reads (lib.plan_door_leaves: a leaf and its swing, at any angle, one leaf or a pair) that
    the 3D has not: each in the frame of the wall that stands at its doorway. A leaf and an arc are also a locker's, a cabinet's
    and a car's: the door is SAID beside it, by its size or by its mark, or it hangs in a gap of a wall that was read, one wall's
    end on either side of it."""
    from lib import plan_door_leaves as DL
    out: List[Dict[str, Any]] = []
    # a size or a mark that a door already read stands at is that door's, not another's
    free = lambda p, ds: not any(math.dist(p, PD._centre_page(d)) <= (d["a1"] - d["a0"]) / 2 + 6.0 * ppi for d in ds)      # noqa: E731
    every = list(marks)
    labels, marks = [lb for lb in labels if free(lb[:2], have)], [m for m in marks if free(m, have)]
    near = _where_a_door_may_be(page, ppi, have, glass, labels, marks)
    found = DL.openings(near, boxes, ppi) if near is not None else []
    for o in found:
        a, b = (o["leaves"] + [None])[:2]
        if o["sliding"] or o["kind"] or not a.get("hinge") or not a.get("shut"):
            continue
        if o["n"] == 1:
            got = _doorway(frames, ppi, a["hinge"], a["shut"], max((a["a"], a["b"]), key=lambda p: math.dist(p, a["hinge"])), a["len"], 1, have, out, glass, labels, marks,
                           printed=o.get("width_in"))
        elif o["n"] == 2 and b.get("hinge") and b.get("shut") and math.dist(a["shut"], b["shut"]) <= FRAME_IN * ppi \
                and abs(math.dist(a["hinge"], b["hinge"]) - a["len"] - b["len"]) <= FRAME_IN * ppi:
            got = _doorway(frames, ppi, a["hinge"], b["hinge"], max((a["a"], a["b"]), key=lambda p: math.dist(p, a["hinge"])), a["len"], 2, have, out, glass, labels, marks,
                           printed=o.get("width_in"))
        else:
            continue
        if got:
            out.append(got)
    if near is page:                                        # (a part of a dense sheet does not say whether its lines are understood)
        from lib import plan_leaf_doorways
        out += plan_leaf_doorways.at_their_doorways(found, frames, ppi, list(have) + out, glass, labels, marks, every)
    return out


def _swung_doors(page, ppi: float, frames: Sequence[_Frame], have: Sequence[Dict[str, Any]], glass, labels, marks) -> List[Dict[str, Any]]:
    """The doors whose leaf is drawn half open or in broken lines, each read from its swing alone, where its size or its mark is
    printed: the swing begins at the open leaf and ends at the closed one, and only one of the two ends closes a doorway. Two
    swings that meet are a pair of leaves. A door that
    is one part of a window's frame takes its part of it, and the glass is the rest."""
    from lib import plan_door_leaves as DL
    out: List[Dict[str, Any]] = []
    free = lambda p: not any(math.dist(p, PD._centre_page(d)) <= (d["a1"] - d["a0"]) / 2 + 6.0 * ppi for d in have)      # noqa: E731
    labels = [lb for lb in labels if free(lb[:2]) and DOOR_IN[0] <= lb[2] <= DOOR_IN[1] and PD.DOOR_HEIGHT_IN[0] <= lb[3] <= PD.DOOR_HEIGHT_IN[1]]
    marks = [m for m in marks if free(m)]
    near = _where_a_door_may_be(page, ppi, have, (), labels, marks, SWING_ROUND_IN)
    ss = [s for s in DL.swings(near, ppi) if s["sweep"] >= SWING_DEG] if near is not None else []
    paired = set()
    for i, a in enumerate(ss):                             # two leaves whose swings meet in the middle of one doorway
        for j in range(i + 1, len(ss)):
            b = ss[j]
            if i in paired or j in paired or abs(math.dist(a["hinge"], b["hinge"]) - a["r"] - b["r"]) > FRAME_IN * ppi:
                continue
            meet = [(o, q) for e, o in (a["ends"], a["ends"][::-1]) for q in b["ends"] if math.dist(e, q) <= FRAME_IN * ppi]
            got = _doorway(frames, ppi, a["hinge"], b["hinge"], meet[0][0], a["r"], 2, have, out, glass, labels, marks, swing=True) if meet else None
            if got:
                paired |= {i, j}
                out.append(got)
    for s in (s for i, s in enumerate(ss) if i not in paired):
        ways = [_doorway(frames, ppi, s["hinge"], e, o, s["r"], 1, have, out, glass, labels, marks, swing=True) for e, o in (s["ends"], s["ends"][::-1])]
        ways = [w for w in ways if w]
        if len(ways) == 1:
            out.append(ways[0])
    for d in out:
        w = d.pop("_of", None)
        if w is not None:
            w.setdefault("unit_in", w["width_in"])
            if abs(d["a0"] - w["a0"]) < abs(d["a1"] - w["a1"]):
                w["a0"] = d["a1"]
            else:
                w["a1"] = d["a0"]
            w["width_in"] = round((w["a1"] - w["a0"]) / ppi, 1)
    return out


def _doorway(frames: Sequence[_Frame], ppi: float, h, s, tip, leaf: float, leaves: int, have, out, glass, labels, marks, swing: bool = False, printed: Optional[float] = None, fits: bool = False) -> Optional[Dict[str, Any]]:
    """The door that closes from `h` (its hinge) to `s`, in the wall that stands there, or None. `tip`: where the open leaf ends.
    `fits`: the doorway was found as wide as the leaf (lib.plan_leaf_doorways); a wall that passes at its end closes it too."""
    n = math.dist(h, s)
    mid = ((h[0] + s[0]) / 2, (h[1] + s[1]) / 2)
    if not DOOR_IN[0] * ppi <= n / leaves <= DOOR_IN[1] * ppi:
        return None
    sized = [lb for lb in labels if math.dist(lb[:2], mid) <= n / 2 + BESIDE_DOOR_IN * ppi]
    said = (any(abs(lb[2] - n / ppi) <= DOOR_AGREE_IN for lb in sized) or printed and abs(printed - n / ppi) <= DOOR_AGREE_IN
            or not sized and any(math.dist(m, mid) <= n / 2 + BESIDE_DOOR_IN * ppi and
                                 not any(math.dist(m, PD._centre_page(d)) < math.dist(m, mid) for d in have) for m in marks))
    if swing and not said or any(math.dist(PD._centre_page(d), mid) < 0.6 * max(n, d["a1"] - d["a0"]) for d in list(have) + out):
        return None
    ang = math.degrees(math.atan2(s[1] - h[1], s[0] - h[0]))
    for f in frames:
        off = (ang - f.theta + 45.0) % 90.0 - 45.0
        if abs(off) > (SWING_OFF_DEG if swing else 4.0):
            continue
        fh, fs, ft, read = f.fr(h), f.fr(s), f.fr(tip), set(f.own)
        axis = "h" if abs(fs[0] - fh[0]) >= abs(fs[1] - fh[1]) else "v"
        k = 0 if axis == "h" else 1
        lo, hi = sorted((fh[k], fs[k]))
        c = (fh[1 - k] + fs[1 - k]) / 2
        glazed = [w for w in glass if _in_frame(w, f) and w["axis"] == axis]
        unit = _part_of(f, axis, lo, hi, c, glazed) if said and leaves == 1 else None
        if unit is None:
            if any(abs(w["c"] - c) <= w["t"] / 2 + 3 * ppi and min(w["a1"], hi) - max(w["a0"], lo) > 0.25 * (hi - lo) for w in glazed):
                continue                                    # a window stands there
            shut = _shut_in(f, axis, lo, hi, c, [d for d in list(have) + out if _in_frame(d, f)] + (glazed if swing else []))
            # an end that closes on no wall is the frame a door shares with the glass beside it: its own printed size says so
            own = any(abs(lb[2] - n / ppi) <= DOOR_AGREE_IN for lb in sized)
            # (as do two leaves that meet, with the mark of a door at them)
            pair = swing and leaves == 2
            if shut < 1 and not pair or shut < 2 and (swing and not pair or not ((own or swing) and _framed(f, axis, lo, c - 3 * ppi, c + 3 * ppi)
                                                                       and _framed(f, axis, hi, c - 3 * ppi, c + 3 * ppi))) \
                    or not said and not fits and not _in_a_gap(f, axis, lo, hi, c):
                continue
        jambs: Dict[bool, List[Tuple[int, float, float]]] = {True: [], False: []}      # what ends at the doorway: walls read, other bodies
        for r in f.walls:
            a0, a1, c0, c1 = _span(r, axis)
            if c0 - 3 * ppi <= c <= c1 + 3 * ppi and c1 - c0 >= 2.5 * ppi and min(abs(a1 - lo), abs(a0 - hi)) <= FRAME_IN * ppi:
                jambs[r in read].append((round((a1 - a0) / (12.0 * ppi)) if a1 - a0 > c1 - c0 else 0, c1 - c0, (c0 + c1) / 2))      # (the one that runs on longest from the doorway is its wall)
        if unit is None and not (swing and leaves == 2) and not (jambs[True] or jambs[False]):
            continue
        wall = [j for j in jambs[True] if j[1] <= DOOR_WALL_IN * ppi]
        thin = [j for j in jambs[False] if j[1] <= DOOR_WALL_IN * ppi]
        # the wall the door is in; only the side of a pier or of a cross wall there: the door's own line
        t, cc = (unit["t"], unit["c"]) if unit else max(wall)[1:] if wall else min(thin, key=lambda j: (-j[0], j[1]))[1:] if thin else (6.0 * ppi, c)
        deg = math.degrees(math.acos(max(-1.0, min(1.0, (ft[k] - fh[k]) * (1 if fs[k] > fh[k] else -1) / max(math.dist(fh, ft), 1e-6)))))
        return {"kind": "door", "axis": axis, "c": cc, "t": t, "a0": lo, "a1": hi, "frame_deg": f.theta,
                "hinge": "both" if leaves == 2 else "a0" if fh[k] < fs[k] else "a1", "swing_side": 1 if ft[1 - k] - c > 0 else -1, "open_deg": round(min(deg, 90.0), 1),
                "leaf_free": [round(ft[0], 2), round(ft[1], 2)], "width_in": round(n / ppi, 1), "leaf_in": round(leaf / ppi, 1),
                "leaves": leaves, "swing": "drawn", "arc": True, "hung": True, **({"_of": unit} if unit else {})}
    return None


def _part_of(f: _Frame, axis: str, lo: float, hi: float, c: float, glazed) -> Optional[Dict[str, Any]]:
    """The window whose frame holds this doorway as one of its parts: it starts at the window's own end and stops at a bar drawn
    across the frame, and glass is left on the other side of the bar. (A door to a terrace is drawn so.)"""
    ppi = f.ppi
    for w in glazed:
        c0, c1 = w["c"] - w["t"] / 2, w["c"] + w["t"] / 2
        if not c0 - 3 * ppi <= c <= c1 + 3 * ppi or lo < w["a0"] - 4 * ppi or hi > w["a1"] + 4 * ppi:
            continue
        for end, bar, rest in ((lo - w["a0"], hi, w["a1"] - hi), (hi - w["a1"], lo, lo - w["a0"])):
            if abs(end) <= 4 * ppi and rest >= REST_IN * ppi and f.lines.across(axis, bar, c0, c1, tol=2.5 * ppi) * (c1 - c0) >= BAR_MIN * min(c1 - c0, FRAME_DEEP_IN * ppi):
                return w
    return None


def complete(got: Dict[str, Any], page, rects: Sequence[Sequence[float]], skewed: Dict[float, Sequence[Sequence[float]]], ppi: float,
             boxes: Sequence[tuple], labels: Sequence[Tuple[float, float, float, float]], marks: Sequence[Tuple[float, float]] = (),
             door_marks: Sequence[Tuple[float, float]] = (), glazed: Sequence[Sequence[float]] = ()) -> Dict[str, Any]:
    """`got` (plan_doors.find_doors) with the doors and windows of every wall run that is made of them added. `marks`,
    `door_marks`: the places of the window and door marks the plan prints. `glazed`: the stretches where the reader of the walls
    saw the solid wall stop at a window's glass and frame (its rows that are no wall, kept with that reason)."""
    drawings = page.drawings
    frames = [_Frame(0.0, rects, drawings, ppi)] + [_Frame(th, rs, drawings, ppi) for th, rs in sorted((skewed or {}).items())]
    doors = _hung_doors(page, boxes, ppi, frames, got["doors"], got.get("windows") or [], labels, door_marks)
    PD._attach_labels(doors, labels, ppi)
    got["doors"] = list(got["doors"]) + doors
    got["windows"] = list(got.get("windows") or [])
    # what stands in front of its wall (a heating unit) gives way to the window that is read in the wall behind it, or stays
    own = lambda w: min(frames, key=lambda f: abs(float(w.get("frame_deg") or 0.0) - f.theta))      # noqa: E731
    front = [w for w in got["windows"] if _in_frame(w, own(w)) and _before_its_wall(own(w), w)]
    got["windows"] = [w for w in got["windows"] if not any(w is q for q in front)]
    for f in frames:
        ds = [d for d in got["doors"] + list(got.get("openings") or []) if _in_frame(d, f)]
        ws = [w for w in got["windows"] if _in_frame(w, f)]
        flip = lambda d: dict(d, a0=-d["a1"], a1=-d["a0"])      # noqa: E731
        for r in f.walls:
            axis = PD._axis_of(r)
            lo, hi, c0, c1 = _span(r, axis)
            if not WALL_IN[0] * ppi <= c1 - c0 <= WALL_IN[1] * ppi:
                continue
            for sign in (1, -1):
                g = f if sign > 0 else _mirrored(f, axis)
                run, closed = _run(g, axis, hi if sign > 0 else -lo, c0, c1, ds if sign > 0 else [flip(d) for d in ds],
                                   ws if sign > 0 else [flip(w) for w in ws], r if sign > 0 else _mirror(r, axis), labels, marks)
                for p in run:
                    if p["read"]:
                        continue
                    q = p if sign > 0 else dict(p, a0=-p["a1"], a1=-p["a0"])
                    if not closed and (p.get("beside_door") or not _printed(f, axis, q, labels, marks)):
                        break                              # the run is only as good as its last proven piece
                    if _reads_already(ws, axis, q["c"], q["a0"], q["a1"], c1 - c0):
                        continue
                    w = {"kind": "window", "axis": axis, "c": q["c"], "t": c1 - c0, "a0": q["a0"], "a1": q["a1"],
                         "width_in": round((q["a1"] - q["a0"]) / ppi, 1), "sash_lines": q["sash_lines"], "frame_deg": f.theta, "in_run": True}
                    if p.get("beside_door"):
                        w["beside_door"] = True
                    ws.append(w)
                    got["windows"].append(w)
    got["windows"] += _glazed(frames[0], glazed, got, labels, marks)
    for w in front:
        behind = [n for n in got["windows"] if n.get("in_run") and n["axis"] == w["axis"] and abs(n["frame_deg"] - (w.get("frame_deg") or 0.0)) < 0.5
                  and abs(n["c"] - w["c"]) <= n["t"] and min(n["a1"], w["a1"]) - max(n["a0"], w["a0"]) > 0.5 * (w["a1"] - w["a0"])]
        if not any(n["width_in"] >= w["width_in"] for n in behind):      # (nothing as wide behind it: what was read before stands)
            got["windows"] = [n for n in got["windows"] if not any(n is b for b in behind)] + [w]
            continue
        for n in behind:
            _fill_its_gap(own(n), n)
    swung = _swung_doors(page, ppi, frames, got["doors"], got["windows"], labels, door_marks)
    PD._attach_labels(swung, labels, ppi)
    got["doors"] += swung
    _close_joints(frames, ppi, got)
    if got.get("openings"):              # a gap that now has its door or window is no bare opening any more
        new = [d for d in got["doors"] + got["windows"] if d.get("hung") or d.get("in_run")]
        same = lambda o, d: (d["axis"] == o["axis"] and abs((d.get("frame_deg") or 0) - (o.get("frame_deg") or 0)) < 0.5      # noqa: E731
                             and abs(d["c"] - o["c"]) <= DOOR_WALL_IN * ppi and min(d["a1"], o["a1"]) - max(d["a0"], o["a0"]) > 0.5 * (o["a1"] - o["a0"]))
        got["openings"] = [o for o in got["openings"] if not any(same(o, d) for d in new)]
    return got


def _ends_beside(f: _Frame, w: Dict[str, Any]) -> List[Tuple[float, float, float, float]]:
    """The walls in its own line that end beside it: (along from, along to, across from, across to)."""
    return [(a0, a1, c0, c1) for a0, a1, c0, c1 in (_span(r, w["axis"]) for r in f.walls if PD._axis_of(r) == w["axis"])
            if c0 - f.ppi <= w["c"] <= c1 + f.ppi and WALL_IN[0] * f.ppi <= c1 - c0 <= WALL_IN[1] * f.ppi
            and min(abs(a1 - w["a0"]), abs(a0 - w["a1"])) <= 2 * FRAME_IN * f.ppi]


def _fill_its_gap(f: _Frame, w: Dict[str, Any]) -> None:
    """The lines of a heating unit are among those it was read from: it takes the middle of its wall, and the gap from wall to wall."""
    ends = _ends_beside(f, w)
    if not ends:
        return
    for end, at in (("a0", max((e[1] for e in ends if abs(e[1] - w["a0"]) <= FRAME_IN * f.ppi), default=None)),
                    ("a1", min((e[0] for e in ends if abs(e[0] - w["a1"]) <= FRAME_IN * f.ppi), default=None))):
        if at is not None:
            w[end] = at
    _a0, _a1, c0, c1 = min(ends, key=lambda e: e[3] - e[2])       # (a pier at one end is thicker than the wall)
    w["c"], w["t"], w["width_in"] = (c0 + c1) / 2, c1 - c0, round((w["a1"] - w["a0"]) / f.ppi, 1)


def _before_its_wall(f: _Frame, w: Dict[str, Any]) -> bool:
    """Does it stand in front of the wall that ends beside it, and not in it?"""
    off = [abs((c0 + c1) / 2 - w["c"]) for _a0, _a1, c0, c1 in _ends_beside(f, w)]
    return bool(off) and min(off) > OFF_WALL_IN * f.ppi


def _close_joints(frames: Sequence[_Frame], ppi: float, got: Dict[str, Any]) -> None:
    """A window read in a run stands frame to frame with what is beside it: the few inches of frame or bar between them are the
    window's, not a hole in the wall. Its width stays the width that is read."""
    to: List[Tuple[Dict[str, Any], str, float]] = []
    for f in frames:
        for w in [w for w in got["windows"] if w.get("in_run") and _in_frame(w, f)]:
            beside = [(o["a0"], o["a1"], bool(o.get("in_run"))) for o in got["doors"] + got["windows"]
                      if o is not w and _in_frame(o, f) and o["axis"] == w["axis"] and abs(o["c"] - w["c"]) <= max(o["t"], w["t"])]
            for r in f.walls:
                a0, a1, c0, c1 = _span(r, w["axis"])
                if c0 <= w["c"] <= c1:
                    beside.append((a0, a1, False))
            lo, hi = w["a0"], w["a1"]
            before = max(((a1, half) for _a0, a1, half in beside if a1 <= lo + 0.5 * ppi), default=(None, False))
            after = min(((a0, half) for a0, _a1, half in beside if a0 >= hi - 0.5 * ppi), default=(None, False))
            if before[0] is not None and 0 < lo - before[0] <= FRAME_IN * ppi:
                to.append((w, "a0", (lo + before[0]) / 2 if before[1] else before[0]))
            if after[0] is not None and 0 < after[0] - hi <= FRAME_IN * ppi:
                to.append((w, "a1", (hi + after[0]) / 2 if after[1] else after[0]))
    for w, end, at in to:
        w[end] = at


def _glazed(f: _Frame, glazed, got: Dict[str, Any], labels, marks) -> List[Dict[str, Any]]:
    """The stretches where a wall stops at glass and frame, that no window or door is read at yet. The wall's reader says so on
    two lines, which a saddle or a sill is too: here its mark or size is printed beside it, or the lines of a sash stand in it."""
    ppi, out = f.ppi, []
    have = [d for k in ("doors", "openings", "windows") for d in got.get(k) or [] if _in_frame(d, f)]
    for r in glazed:
        r = tuple(map(float, r))
        axis = PD._axis_of(r)
        a0, a1, c0, c1 = _span(r, axis)
        if not WINDOW_IN[0] * ppi <= a1 - a0 <= MARKED_IN * ppi or not GLAZED_IN[0] * ppi <= c1 - c0 <= WALL_IN[1] * ppi:
            continue
        w = {"a0": a0, "a1": a1, "c": (c0 + c1) / 2}
        if _reads_already(have + out, axis, w["c"], a0, a1, c1 - c0) or _wall_there(f, axis, a0, a1, c0, c1):
            continue
        t = TOGETHER_IN * ppi
        own = _distinct([q[0] for q in f.along(axis, True) if c0 - 0.5 <= q[0] <= c1 + 0.5 and abs(q[1] - a0) <= t and abs(q[2] - a1) <= t])
        framed = _framed(f, axis, a0, c0, c1) and _framed(f, axis, a1, c0, c1)
        marked = _printed(f, axis, w, (), marks)
        long_ = a1 - a0 > WINDOW_IN[1] * ppi
        # its mark at it is enough with one line of its own between two frames; its size alone, or nothing printed, asks for more
        if not (marked and (len(own) >= OWN_LINES_MIN or own and framed)
                or not long_ and len(own) >= OWN_LINES_MIN and (_printed(f, axis, w, labels, ()) or len(own) >= GLAZED_LINES and framed)):
            continue
        out.append({"kind": "window", "axis": axis, "c": w["c"], "t": c1 - c0, "a0": a0, "a1": a1, "width_in": round((a1 - a0) / ppi, 1),
                    "sash_lines": len(own), "frame_deg": f.theta, "in_run": True})
    return out


def _mirror(r, axis: str):
    return (-r[2], r[1], -r[0], r[3]) if axis == "h" else (r[0], -r[3], r[2], -r[1])


def _mirrored(f: _Frame, axis: str):
    """The same frame read from the other end: `axis` runs the other way."""
    kept = getattr(f, "_m" + axis, None)
    if kept is None:
        kept = object.__new__(_Frame)
        kept.theta, kept.ppi = f.theta, f.ppi
        turn = (lambda p: (-p[0], p[1])) if axis == "h" else (lambda p: (p[0], -p[1]))
        kept.fr, kept.back = (lambda p: turn(f.fr(p))), (lambda p: f.back(turn(p)))
        kept.filled, kept.specks = f.filled, f.specks
        kept.walls = [_mirror(r, axis) for r in f.walls]
        kept.own = kept.walls[:len(f.own)]
        kept.rows = {}
        L = object.__new__(PD._Lines)
        h, v = f.lines.h, f.lines.v
        L.h, L.v = (_turned(h), _moved(v)) if axis == "h" else (_moved(h), _turned(v))
        kept.lines = L
        setattr(f, "_m" + axis, kept)
    return kept


def _turned(a):
    b = a.copy()
    b[:, 1], b[:, 2] = -a[:, 2], -a[:, 1]
    return b


def _moved(a):
    b = a.copy()
    b[:, 0] = -a[:, 0]
    return b
