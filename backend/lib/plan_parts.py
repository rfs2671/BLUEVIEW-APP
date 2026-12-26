"""A SHEET LAID OVER A PLAN, HELD AGAINST IT PART BY PART.

One offset places a whole sheet, and one number said how well it fits. But an engineer works on the plan he was sent: one flat of
it may be drawn 2.7 ft from where the architect has it now, turned or in the opposite hand, on a sheet that otherwise lies on the
plan to the inch. So once a sheet is laid (plan_align), every part of it is held against the plan's own walls there, and each ends as

    agrees within N in / drawn elsewhere by N in and which way, turned or mirrored / its place cannot be told / nothing there to compare with

It agrees within N only where a move of more than N, or a mirror, would show (plan_shift): that a part lies well is no news where it would lie as
well a foot to the left.

The building is read in cells of CELL_IN, each by the walls within WINDOW cells round it: a size that asks for no room names. The
answer is the `parts` of the registration, and every reader of a position (clash, sleeves, takeoff, 3D) asks it here (part_at).
Points are of the architect's sheet, in its display pt; lengths in this module are real inches."""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from scipy import ndimage as ND

from lib import plan_shift

#: the grid a building is read in, and how many cells wide the look round each is (7.5 ft: a bathroom)
CELL_IN, WINDOW = 30.0, 3
#: least wall face in a window that says anything, and how near a wall of the plan runs that may be the same wall: its other
#: face, a finish. AGREES_SHARE of the faces decide what a window agrees within
FACES_IN, NEAR_IN, AGREES_SHARE = 120.0, 6.0, 0.6
#: this much wall face with no wall of the plan near it is a wall of its own, whatever the walls round it agree on
BARE_IN = 96.0
#: "agrees within" from here on is more than a finish and is said beside what stands there (in)
SAID_IN = 3
#: a part drawn elsewhere: whole lines of the sheet that lie on nothing are, end for end, lines of the plan that nothing lies on, all
#: moved one way. SHIFT_IN at most; in a mirror or turned a line may land a flat away. PART_IN of them, both ways of a room, and the
#: linework round them stands on the plan so moved ONLY_SO_IN and ONLY_TIMES what stands on it as it is laid . A whole core or
#: flat of such lines (plan_align.MOVED_LEAST_IN of them, CORE_GAP_IN from the next) may have them all one way - moved along its other
#: walls these still lie on the plan - and stands more on the plan so moved than as laid: what stands in rows falls on itself
SHIFT_IN, FLAT_IN, PART_IN, PART_LINES, PART_GAP_IN, CORE_GAP_IN = 132.0, 480.0, 100.0, 4, 48.0, 240.0
ONLY_SO_IN, ONLY_TIMES = 120.0, 2.0
#: ... and more by FAR_BETTER than on any place within SLIP_IN of where it is laid: a sheet a little out of scale is off by inches in a corner,
#: and nothing in that corner is mirrored or elsewhere for it. Where no such place holds more of it than where it is laid (SLIP_GAINS), no
#: slip explains it, and it need only stand better
SLIP_IN, FAR_BETTER, SLIP_GAINS = 5.0, 1.25, 1.1
#: A WALL IS ITS OWN FACE. A wall moved by its thickness lands one face on the other's place: a face is held against faces of its own side
#: alone (LIKE_IN across at most; one with no other face beside it against any). SAME_IN: the same face
LIKE_IN, SAME_IN = 16.0, 2.0
#: a part agrees as well as its worst whole wall does (WALL_IN of its faces, lines of WHOLE_IN or more), however long the walls that agree better
WALL_IN, WHOLE_IN = 72.0, 30.0
#: a sheet drawn over the plan (`traces`) is of it when this share of its parts agrees within CLOSE_IN, and what agrees reaches over
#: this much of the building each way (right sheets 0.85 and up; the core alone of another building's 0.43)
OF_THE_PLAN, REACHES, CLOSE_IN = 0.40, 0.60, 2

#: beams drawn as two lines are no walls of the building behind a structure: a line that runs past two of the sheet's own columns, no farther than
#: BEAM_AT_IN outside them, or one of BEAM_IN or more that ends on two such lines
BEAM_AT_IN, BEAM_IN, BEAM_END_IN = 6.0, 96.0, 12.0

WAYS = {"": (1, 1), "mirrored left to right": (-1, 1), "mirrored top to bottom": (1, -1), "turned half round": (-1, -1)}
NOTHING, UNLIKE, UNTOLD = ".", "x", "?"
#: a part that all its ink says stands a few inches to 2 ft off, or in a mirror of its own (plan_shift.better), reaches over SHIFTED_CELLS cells next to
#: each other, SHIFTED_CELLS of them with inside walls; SHIFTED_IN of its ink (MIRRORED_IN in a mirror, of which many more are tried) stand on the
#: plan only so moved, and SHIFTED_SHARE of all it draws there
SHIFTED_CELLS, SHIFTED_IN, MIRRORED_IN, SHIFTED_SHARE = 2, 240.0, 360.0, 0.5
#: a part that fits as well moved as in a mirror is moved; and one of parts alike in a row (treads) is moved farther where that lays FARTHER more of it
AS_WELL, FARTHER, FARTHER_IN = 0.9, 1.1, 60


def _al():
    from lib import plan_align
    return plan_align


def _points(f, ax: str, S: np.ndarray) -> np.ndarray:
    return S[:, :2] if ax == "x" else S[:, 1::-1]


def _runs_on(L: np.ndarray, pos: np.ndarray, along: np.ndarray, tol: float) -> np.ndarray:
    """How far the nearest of the lines L runs beside each point; inf over `tol`."""
    out = np.full(len(pos), np.inf)
    if not len(L) or not len(pos):
        return out
    L = L[np.argsort(L[:, 0], kind="stable")]
    j, end = np.searchsorted(L[:, 0], pos - tol), np.searchsorted(L[:, 0], pos + tol, side="right")
    left = np.flatnonzero(j < end)
    while len(left):
        k = j[left]
        ok = (L[k, 1] - 1 <= along[left]) & (L[k, 2] + 1 >= along[left])
        out[left[ok]] = np.minimum(out[left[ok]], np.abs(L[k[ok], 0] - pos[left[ok]]))
        j[left] += 1
        left = left[j[left] < end[left]]
    return out


def _sided(f) -> Dict[str, List[np.ndarray]]:
    """Per direction, which samples have the other face of their wall beside them: [on the low side, on the high side]."""
    if "_sided" in f.__dict__:
        return f.__dict__["_sided"]
    AL = _al()
    lo, hi = AL.TRACED_FACES_IN
    out = {}
    for ax in "xy":
        S, L = f.samples[ax], f.pieces[ax]
        out[ax] = [np.isfinite(_runs_on(L, S[:, 0] + side * (lo + hi) / 2, S[:, 1], (hi - lo) / 2)) for side in (-1, 1)] if len(S) else [np.zeros(0, bool)] * 2
        out[ax] = [AL.runs(g, S[:, 2].astype(int), 4) for g in out[ax]]
    f.__dict__["_sided"] = out
    return out


def _by_side(f) -> Dict[str, List[np.ndarray]]:
    """The lines of `f` a face may be held against, per direction: [those whose other face is on the low side, on the high side, all]; one
    with none beside it is in every list."""
    if "_by_side" in f.__dict__:
        return f.__dict__["_by_side"]
    out = {}
    for ax in "xy":
        S, (low, high) = f.samples[ax], _sided(f)[ax]
        line, got = S[:, 2].astype(int) if len(S) else np.zeros(0, int), []
        for ok in (low | ~high, high | ~low):
            if not ok.any():
                got.append(np.zeros((0, 3)))
                continue
            first = np.flatnonzero(ok & np.r_[True, ~ok[:-1] | (line[1:] != line[:-1])])
            last = np.flatnonzero(ok & np.r_[~ok[1:] | (line[1:] != line[:-1]), True])
            got.append(np.stack([S[first, 0], S[first, 1] - 1, S[last, 1] + 1], 1))
        out[ax] = [*got, f.pieces[ax][:, :3]]
    f.__dict__["_by_side"] = out
    return out


def _like_face(a, ax: str, sides: Sequence[np.ndarray], pos: np.ndarray, along: np.ndarray, tol: float, turned: bool = False) -> np.ndarray:
    """How far the nearest line of `a` that may be the same face runs beside each point; inf over `tol`. `turned`: seen in a mirror."""
    low, high = sides[::-1] if turned else sides
    lines, out = _by_side(a)[ax], np.full(len(pos), np.inf)
    for m, k in ((low, 0), (high, 1), (~low & ~high, 2)):
        if m.any():
            out[m] = np.minimum(out[m], _runs_on(lines[k], pos[m], along[m], tol))
    return out


def _bare(a, o, t) -> Tuple[Dict[str, np.ndarray], Dict[str, np.ndarray]]:
    """The whole lines of the building, of the sheet and of the plan, that lie on nothing of the other - in the plan's frame."""
    AL = _al()
    out = []
    for f, it, by, off in ((o, a, t, t), (a, o, -t, np.zeros(2))):
        side = {}
        for i, ax in enumerate("xy"):
            L = f.pieces[ax]
            if not len(L):
                side[ax] = np.zeros((0, 3))
                continue
            line, n = f.samples[ax][:, 2].astype(int), len(L)
            whole = np.maximum(np.bincount(line, minlength=n), 1)
            pos, along = f.samples[ax][:, 0] - by[i], f.samples[ax][:, 1] - by[1 - i]
            on = np.isfinite(_like_face(it, ax, _sided(f)[ax], pos, along, SAME_IN)) & np.isfinite(_runs_on(it.pieces[ax], pos, along, AL.LINE_MATCH_IN))
            keep = (AL._building(f)[ax] & (L[:, 2] - L[:, 1] >= AL.DRIFT_LINE_IN)
                    & (np.bincount(line, weights=on, minlength=n) < 0.5 * whole)
                    & (np.bincount(line, weights=f.own[ax], minlength=n) >= 0.5 * whole))
            side[ax] = L[keep] - np.array([off[i], off[1 - i], off[1 - i]])
        out.append(side)
    return out[0], out[1]


def _votes(Q, P, way: Tuple[int, int]):
    """Every pair (line of the sheet, line of the plan) that one move could bring together: (moves, inches, line, room)."""
    AL = _al()
    V, W, who, room = [], [], [], []
    for i, ax in enumerate("xy"):
        q, p, s, along = Q[ax], P[ax], way[i], way[1 - i]
        if not len(q) or not len(p):
            continue
        f = q.copy()
        f[:, 0] *= s
        if along < 0:
            f[:, 1:] = -f[:, :0:-1]
        reach = [SHIFT_IN if d > 0 else FLAT_IN for d in (s, along, along)]
        for k in range(0, len(q), 400):
            same = np.abs((f[k:k + 400, 2] - f[k:k + 400, 1])[:, None] - (p[:, 2] - p[:, 1])[None]) <= AL.MOVED_ALONG_IN
            u, v = np.nonzero(same & (np.abs(q[k:k + 400, None] - p[None]) <= reach).all(-1))
            e = f[k + u] - p[v]
            V.append(np.stack([e[:, 0], (e[:, 1] + e[:, 2]) / 2], 1)[:, ::1 if i == 0 else -1])
            W.append(np.minimum(q[k + u, 2] - q[k + u, 1], AL.WALL_SAYS_IN))
            who.append(np.stack([np.full(len(u), i), k + u], 1))
            room.append(np.tile((AL.MOVED_ACROSS_IN, AL.MOVED_ALONG_IN)[::1 if i == 0 else -1], (len(u), 1)))
    if not V:
        return None
    V, W, who, room = np.vstack(V), np.concatenate(W), np.vstack(who), np.vstack(room)
    if way == (1, 1):
        far = np.hypot(*V.T) > AL.DISTINCT_IN
        V, W, who, room = V[far], W[far], who[far], room[far]
    return (V, W, who, room) if len(V) else None


def _hang_together(B: np.ndarray, room: float) -> np.ndarray:
    """A number for each box: one for all that lie `room` from the next."""
    gap = (np.maximum(B[:, None, :2], B[None, :, :2]) - np.minimum(B[:, None, 2:], B[None, :, 2:])).max(-1) <= room
    lab = np.arange(len(B))
    while True:
        new = np.where(gap, lab[None], len(B)).min(1)
        if (new == lab).all():
            return lab
        lab = new


class _Lines:
    """The sheet's own linework inside the building, in the plan's frame, and what of it stands on the plan as laid."""

    def __init__(self, a, o, t):
        self.of, self.a = {}, a
        for i, ax in enumerate("xy"):
            S, own = o.samples[ax], o.own[ax] & ~o.column_sides[ax]
            S = S[own]
            pos, along, sides = S[:, 0] - t[i], S[:, 1] - t[1 - i], [g[own] for g in _sided(o)[ax]]
            self.of[ax] = (pos, along, S[:, 2].astype(int), np.isfinite(_like_face(a, ax, sides, pos, along, _al().LINE_MATCH_IN)),
                           sides, len(o.pieces[ax]))

    def no_slip(self, moved, box) -> bool:
        """Whether the linework in the box stands on the plan so moved as on no place within SLIP_IN of where the sheet lies."""
        best = laid = 0.0
        for i, ax in enumerate("xy"):
            pos, along, line, _here, sides, n = self.of[ax]
            m = (pos >= box[i] - NEAR_IN) & (pos <= box[i + 2] + NEAR_IN) & (along >= box[1 - i] - NEAR_IN) & (along <= box[3 - i] + NEAR_IN)
            if m.any():
                got = [_inches(line[m][np.isfinite(_like_face(self.a, ax, [g[m] for g in sides], pos[m] - s, along[m], _al().LINE_MATCH_IN))], n)
                       for s in np.arange(-SLIP_IN, SLIP_IN + 1)]
                best, laid = best + max(got), laid + got[int(SLIP_IN)]
        so = self.stands(moved, box)
        return so >= FAR_BETTER * best or (so > best and best <= SLIP_GAINS * laid)

    def stands(self, moved, box) -> float:
        """Inches of it that stand on the plan so moved, whatever stands there as laid."""
        return sum(_inches(line[m & (so | both)], n) for (pts, line, so, _h, n), (_p, _a, _l, here, _s, _n) in zip(moved, self.of.values())
                   for m in (((pts >= box[:2] - NEAR_IN) & (pts <= box[2:] + NEAR_IN)).all(1),) for both in (here & ~_h,))

    def moved(self, way, at):
        """Per axis (points, line numbers, on the plan only so moved, only as laid)."""
        for i, ax in enumerate("xy"):
            pos, along, line, here, sides, n = self.of[ax]
            so = np.isfinite(_like_face(self.a, ax, sides, way[i] * pos - at[i], way[1 - i] * along - at[1 - i], _al().LINE_MATCH_IN, way[i] < 0))
            pts = np.stack([pos, along] if ax == "x" else [along, pos], 1)
            yield pts, line, so & ~here, here & ~so, n


def _inches(line: np.ndarray, n: int) -> float:
    """What these samples of lines come to, no line over 10 ft."""
    return float(np.minimum(np.bincount(line, minlength=max(n, 1)) * _al().SAMPLE_IN, _al().WALL_SAYS_IN).sum())


def _weigh(moved, box) -> Tuple[float, float]:
    """Inches of the sheet's linework in the box that stand on the plan only so moved, and only as laid; no line over 10 ft."""
    got = [0.0, 0.0]
    for pts, line, so, here, n in moved:
        m = ((pts >= box[:2] - NEAR_IN) & (pts <= box[2:] + NEAR_IN)).all(1)
        for k, h in enumerate((so, here)):
            got[k] += _inches(line[m & h], n)
    return got[0], got[1]


def drawn_elsewhere(a, o, t, turned: bool = True) -> List[Dict[str, Any]]:
    """The parts of the sheet that the plan has in another place or another way round: [{way, at, box, so, here}], what is best
    borne out first. `at`: way * point - at is where the plan has it. A part nothing decides on is not listed. `turned`: also in the
    opposite hand and half round; a sheet of the structure is not asked that, its few background lines fit one way too many."""
    AL = _al()
    t = np.asarray(t, dtype=float)
    Q, P = _bare(a, o, t)
    lines, found = _Lines(a, o, t), []
    for name, way in WAYS.items() if turned else [("", WAYS[""])]:
        votes = _votes(Q, P, way)
        if votes is None:
            continue
        V, W, who, room = votes
        for at in AL._peaks(V, W, cell=2.0, n=60, sep=2.0):
            at = np.round(at)
            for _ in range(2):
                on = (np.abs(V - at) <= room).all(1)
                if not on.any():
                    break
                at = np.median(V[on], 0)
            on = (np.abs(V - at) <= room).all(1)
            if not on.any():
                continue
            u, first = np.unique(who[on], axis=0, return_index=True)
            w = W[on][first]
            if w.sum() < PART_IN:
                continue
            B = np.array([(q[0], q[1], q[0], q[2]) if i == 0 else (q[1], q[0], q[2], q[0]) for i, k in u for q in (Q["xy"[i]][k],)])
            so_moved = None
            near, far = _hang_together(B, PART_GAP_IN), _hang_together(B, CORE_GAP_IN)
            for m, core in [*((near == g, False) for g in np.unique(near)), *((far == g, True) for g in np.unique(far) if name == "")]:
                whole = w[m].sum() >= AL.MOVED_LEAST_IN and m.sum() >= AL.MOVED_LINES
                if w[m].sum() < PART_IN or m.sum() < PART_LINES or (core and not whole):
                    continue
                box = np.r_[B[m][:, :2].min(0), B[m][:, 2:].max(0)]
                ways = u[m][:, 0]
                if len(set(ways)) < 2 and np.ptp(B[m][:, ways[0]]) < PART_GAP_IN:
                    continue                                        # one row of things along a wall is no room and no core
                so_moved = so_moved or list(lines.moved(way, at))
                so, here = _weigh(so_moved, box)
                if so >= ONLY_SO_IN and so >= (1.0 if whole else ONLY_TIMES) * here and lines.no_slip(so_moved, box):
                    found.append({"way": name, "at": at, "box": box, "so": so, "here": here})
    found.sort(key=lambda g: g["here"] - g["so"])
    out: List[Dict[str, Any]] = []
    for g in found:
        near = [h for h in out if h["way"] == g["way"] and np.abs(h["at"] - g["at"]).max() <= SAID_IN
                and (np.maximum(h["box"][:2], g["box"][:2]) - np.minimum(h["box"][2:], g["box"][2:])).max() <= 2 * WINDOW * CELL_IN]
        if near:                                                    # pieces of one part under one move
            box = np.r_[np.minimum(near[0]["box"][:2], g["box"][:2]), np.maximum(near[0]["box"][2:], g["box"][2:])]
            so, here = _weigh(list(lines.moved(WAYS[g["way"]], near[0]["at"])), box)
            if so >= ONLY_TIMES * here:
                near[0].update(box=box, so=so, here=here)
                continue
        area = float(np.prod(g["box"][2:] - g["box"][:2] + 1))
        if not any(np.prod(np.maximum(np.minimum(g["box"][2:], h["box"][2:]) - np.maximum(g["box"][:2], h["box"][:2]) + 1, 0)) > 0.3 * area for h in out):
            out.append(g)
    for g in out:
        g["moved"] = list(lines.moved(WAYS[g["way"]], g["at"]))
    return out


def _grid(pts: np.ndarray, lo: np.ndarray, shape, weights=None) -> np.ndarray:
    """What lies in the WINDOW round every cell (samples)."""
    M = np.zeros(shape)
    if len(pts):
        ij = ((pts - lo) / CELL_IN).astype(int)
        ok = ((ij >= 0) & (ij < shape)).all(1)
        np.add.at(M, tuple(ij[ok].T), 1.0 if weights is None else weights[ok].astype(float))
    return np.rint(ND.uniform_filter(M, WINDOW, mode="constant") * WINDOW ** 2)


def _whole_walls(f, ax: str, line: np.ndarray, off: np.ndarray) -> np.ndarray:
    """For each of these samples how far off the whole line it is of is: the middle of what its own face is off by; inf where most of
    it has none, and -1 for what is no wall by itself (short, or a symbol)."""
    n, L = len(f.pieces[ax]), f.pieces[ax]
    out = np.full(max(n, 1), -1.0)
    whole = _al()._building(f)[ax] & (L[:, 2] - L[:, 1] >= WHOLE_IN) if n else np.zeros(0, dtype=bool)
    order = np.argsort(line, kind="stable")
    for g in np.split(order, np.flatnonzero(np.diff(line[order])) + 1) if len(line) else ():
        k = line[g[0]]
        if whole[k]:
            e = off[g][np.isfinite(off[g])]
            out[k] = float(np.median(e)) if len(e) >= AGREES_SHARE * len(g) else np.inf
    return out[line]


def _beams(o) -> Dict[str, np.ndarray]:
    """Which samples of a structure's sheet lie on its beams."""
    R, on = np.asarray(o.columns, dtype=float).reshape(-1, 4), {}
    for i, ax in enumerate("xy"):
        L = o.pieces[ax]
        on[ax] = ((np.abs(L[:, 0][:, None] - R[None, :, i]) <= R[None, :, 2 + i] / 2 + BEAM_AT_IN) & (L[:, 1][:, None] <= R[None, :, 1 - i] + BEAM_END_IN)
                  & (L[:, 2][:, None] >= R[None, :, 1 - i] - BEAM_END_IN)).sum(1) >= 2 if len(L) and len(R) else np.zeros(len(L), dtype=bool)
    out = {}
    for ax, other in ("xy", "yx"):
        L, M = o.pieces[ax], o.pieces[other][on[other]]
        ends = [((np.abs(M[None, :, 0] - e[:, None]) <= BEAM_END_IN) & (M[None, :, 1] <= L[:, 0][:, None] + BEAM_END_IN)
                 & (M[None, :, 2] >= L[:, 0][:, None] - BEAM_END_IN)).any(1) if len(M) and len(L) else np.zeros(len(L), dtype=bool) for e in (L[:, 1], L[:, 2])]
        line = on[ax] | (ends[0] & ends[1] & (L[:, 2] - L[:, 1] >= BEAM_IN))
        out[ax] = line[o.samples[ax][:, 2].astype(int)] if len(L) else np.zeros(0, dtype=bool)
    return out


def _how_far(laid, k: int, box: np.ndarray) -> np.ndarray:
    """The move of the ink in the box that lays it best, as far as FARTHER_IN: a stair moved by three treads and a bit fits after a bit too."""
    near, far = laid.stands("", None, box, [laid.moves[k]]), laid.farther(box, FARTHER_IN)
    return far[0] if far[1] >= FARTHER * max(near, 1) else laid.moves[k]


def _shifted(laid, told, walls: np.ndarray) -> List[Dict[str, Any]]:
    """The parts of the sheet that all its ink there says stand a few inches to 2 ft off, or in a mirror of their own: [{way, at, cells, box, so, here}]."""
    wide, n, out = plan_shift.WIDES[0], laid.cells[0] * laid.cells[1], []
    count = lambda m: plan_shift.window(np.bincount(laid.of[m], minlength=n).reshape(1, *laid.cells) * 2.0, wide)[0]       # noqa: E731
    all_, here = np.maximum(count(np.ones(len(laid.of), dtype=bool)), 1), count(laid.here)
    won, so = laid.weigh()

    def take(cells, way, at, weigh):
        for c in ([_l == k for _l, n_ in (ND.label(cells, np.ones((3, 3))),) for k in range(1, n_ + 1)]):
            if c.sum() < SHIFTED_CELLS or (c & walls).sum() < SHIFTED_CELLS:
                continue
            w, s = weigh(c)
            if s[c].max() < (MIRRORED_IN if way else SHIFTED_IN) or ((here - w + s) / all_)[c].max() < SHIFTED_SHARE:
                continue
            q = np.argwhere(c)
            box = np.r_[q.min(0), q.max(0) + 1] * CELL_IN + np.r_[laid.lo, laid.lo]
            if way and laid.farther(box, FARTHER_IN)[1] >= AS_WELL * laid.stands(way, at(box), box):
                continue                                # a row of things alike lies on the next row in a mirror and moved: neither is said
            out.append({"way": way, "at": at(box), "cells": c, "so": float(s[c].max()), "here": float(w[c][s[c].argmax()]),
                        "box": box})
    best, left = told["better"], told["better"] >= 0
    while left.any():
        i, j = np.indices(laid.cells)
        gain = np.where(left, told["so"][best, i, j] - told["won"][best, i, j], -np.inf)
        at = np.unravel_index(gain.argmax(), gain.shape)
        k = int(best[at])
        near = ND.label(left & (np.abs(laid.moves[best] - laid.moves[k]).max(-1) <= 2), np.ones((3, 3)))[0]
        near = near == near[at]                         # one part at a time: another, moved an inch or two more, is weighed by its own move
        gains = (so[:, near] - won[:, near]).sum(1)     # pavers, tiles, a hatch fit as well one step on: no one move is theirs
        if gains[np.abs(laid.moves - laid.moves[k]).max(1) >= plan_shift.APART_IN].max() >= AS_WELL * gains[k]:
            left &= ~near
            continue
        take(near, "", lambda box, k=k: -np.asarray(_how_far(laid, k, box), dtype=float), lambda c, k=k: (told["won"][k], told["so"][k]))
        left &= ~near
    for name, (ok, where, w, s) in told["mirror"].items():
        ax = 0 if name == "mirrored left to right" else 1
        left = ok & ~np.any([p["cells"] for p in out] or [np.zeros(laid.cells, dtype=bool)], axis=0)
        while left.any():
            c0 = float(where[left][(s - w)[left].argmax()])
            near = left & (np.abs(where - c0) <= 2)
            take(near, name, lambda box, c0=c0, ax=ax: np.array([-2 * c0, 0.0] if ax == 0 else [0.0, -2 * c0]), lambda c, w=w, s=s: (w, s))
            left &= ~near
    return sorted(out, key=lambda p: p["here"] - p["so"])


def held(a, o, t, turned: bool = True) -> Optional[Dict[str, Any]]:
    """Every part of the sheet against the plan's walls there, at offset t (other = plan + t): {"rows", "origin", "cell",
    "elsewhere", "agree", "reach", "within"} in inches; None where the sheet draws no walls to hold."""
    AL = _al()
    t = np.asarray(t, dtype=float)
    faces, pts, off, like, wall, beam = AL._faces(o), [], [], [], [], []
    beams = None if turned else _beams(o)
    for i, ax in enumerate("xy"):
        S, m = o.samples[ax][faces[ax]], faces[ax]
        q = S[:, :2] - [t[i], t[1 - i]]
        like.append(_like_face(a, ax, [g[m] for g in _sided(o)[ax]], q[:, 0], q[:, 1], LIKE_IN))
        wall.append(_whole_walls(o, ax, S[:, 2].astype(int), like[-1]))
        beam.append(beams[ax][m] if beams else np.zeros(len(q), dtype=bool))
        off.append(_runs_on(a.pieces[ax], q[:, 0], q[:, 1], NEAR_IN))
        pts.append(q if ax == "x" else q[:, ::-1])
    pts, off, like, wall = np.vstack(pts), np.concatenate(off), np.concatenate(like), np.concatenate(wall)
    if len(pts) * AL.SAMPLE_IN < FACES_IN:
        return None
    lo = np.floor(np.percentile(pts, 0.5, axis=0) / CELL_IN - WINDOW) * CELL_IN
    shape = tuple(int(n) for n in np.ceil((np.percentile(pts, 99.5, axis=0) - lo) / CELL_IN) + WINDOW)
    n = _grid(pts, lo, shape)
    says = n * AL.SAMPLE_IN >= FACES_IN

    def read(far):
        got = np.full(shape, NOTHING, dtype="<U1")
        got[says] = UNLIKE
        for d in range(int(NEAR_IN), 0, -1):
            got[says & (_grid(pts, lo, shape, far <= max(d, AL.LINE_MATCH_IN)) >= AGREES_SHARE * n)] = str(d)
        got[says & (_grid(pts, lo, shape, np.isinf(far)) * AL.SAMPLE_IN >= BARE_IN)] = UNLIKE
        return got
    behind = None
    if beams:                                           # the building drawn behind a structure, its beams taken out (plan_structural._wall_check)
        k = ~np.concatenate(beam)
        m = _grid(pts[k], lo, shape)
        near = _grid(pts[k], lo, shape, off[k] <= CLOSE_IN) >= AGREES_SHARE * m
        there = m * AL.SAMPLE_IN >= FACES_IN
        behind = (float((near & there).sum() / max(there.sum(), 1)), float(k.sum() * AL.SAMPLE_IN))
    whose = read(off)                                   # which plan the sheet is of is read by any wall that runs there (OF_THE_PLAN)
    # ... a face with a like one farther off than NEAR_IN agrees with nothing and is not bare; a wall most of which has none is bare whole
    cell = read(np.where(np.isinf(wall), np.inf, np.where((like > NEAR_IN) & np.isfinite(like), LIKE_IN, like)))
    for d in range(SAID_IN - 1, int(NEAR_IN) + 1):      # ... how well a part agrees by its walls one by one
        worse = says & (cell != UNLIKE) & (_grid(pts, lo, shape, (wall > d + 0.5) & np.isfinite(wall)) * AL.SAMPLE_IN >= WALL_IN)
        cell[worse & (cell.astype("U1") <= str(d))] = str(d + 1) if d < NEAR_IN else UNLIKE
    said = cell != NOTHING
    laid = plan_shift.Laid(a.ink, o.ink - np.r_[t, t], lo, shape, CELL_IN)
    told = plan_shift.told(laid)
    parts = []
    for g in drawn_elsewhere(a, o, t, turned)[:26]:
        if g["way"] and laid.stands("", None, g["box"]) >= AS_WELL * laid.stands(g["way"], g["at"], g["box"]):
            continue                                    # a part alike on both sides, moved: what follows says how far
        so, here = (sum(_grid(p, lo, shape, w) for p, _l, *both, _n in g["moved"] for w in (both[k],)) for k in (0, 1))
        seed = np.zeros(shape, dtype=bool)
        i0, i1 = ((g["box"][:2] - lo) / CELL_IN).astype(int), ((g["box"][2:] - lo) / CELL_IN).astype(int) + 1
        seed[max(i0[0], 0):i1[0], max(i0[1], 0):i1[1]] = True
        # the part goes on as far as the linework stands on the plan only so moved; what is drawn there with nothing against it is of it
        lab, _k = ND.label(seed | ((so > here) & (so * AL.SAMPLE_IN >= CELL_IN)))
        mine = lab == lab[seed][0] if seed.any() else seed
        mine = ND.binary_closing(np.pad(mine, 2), np.ones((3, 3)), iterations=2)[2:-2, 2:-2] & (seed | (so >= here))
        taken = np.char.isupper(cell)
        mine &= ~taken
        if not mine.any():
            continue
        w = np.argwhere(mine)
        box = np.r_[w.min(0), w.max(0) + 1] * CELL_IN + np.r_[lo, lo]
        way = np.array(WAYS[g["way"]])
        mid = (g["box"][:2] + g["box"][2:]) / 2
        cell[mine] = whose[mine] = chr(ord("A") + len(parts))
        # how the sheet has it, seen from the plan's: the plan's own place is way * mid - at
        parts.append({"way": g["way"], "by_in": [round(float(v), 1) for v in mid - (way * mid - g["at"])], "box": box, "lines_in": round(g["so"])})
    # an engineer's framing is his own drawing, not the plan again: its bars and beams moved lie on other lines. Its walls are held one by one
    # (plan_structural), and of what is drawn behind them whole lines alone say that a part stands elsewhere
    for g in _shifted(laid, told, np.char.isdigit(cell) | (cell == UNLIKE)) if turned else ():
        mine = g["cells"] & ~np.char.isupper(cell)
        if mine.sum() < SHIFTED_CELLS:
            continue
        way, mid = np.array(WAYS[g["way"]]), (g["box"][:2] + g["box"][2:]) / 2
        by = mid - (way * mid - g["at"])
        same = next((k for k, p in enumerate(parts) if p["way"] == g["way"] and np.abs(np.array(p["by_in"]) - by).max() <= SAID_IN
                     and (ND.binary_dilation(cell == chr(ord("A") + k), np.ones((3, 3))) & mine).any()), None)
        if same is None and len(parts) >= 26:
            break
        cell[mine] = whose[mine] = chr(ord("A") + (len(parts) if same is None else same))
        if same is None:
            parts.append({"way": g["way"], "by_in": [round(float(v), 1) for v in by], "box": g["box"], "lines_in": round(g["so"])})
        else:
            box = parts[same]["box"]
            parts[same]["box"] = np.r_[np.minimum(box[:2], g["box"][:2]), np.maximum(box[2:], g["box"][2:])]
    # agrees within N only where a move of more than N would show
    was, within = np.char.isdigit(cell), told["within"]
    for d in range(1, plan_shift.WITHIN_IN + 1):
        cell[(np.char.isdigit(cell) | (cell == NOTHING)) & (np.maximum(within, 1) == d) & ((cell == NOTHING) | (cell < str(d)))] = str(d)
    cell[was & (within > plan_shift.WITHIN_IN)] = UNTOLD
    # beside a part drawn elsewhere what agrees may be the walls round it: whose a thing there is, the part's or theirs, the drawing does not tell
    beside_ = ND.binary_dilation(np.char.isupper(cell), np.ones((3, 3))) & np.char.isdigit(cell)
    cell[beside_] = UNTOLD
    agree = np.isin(whose, [str(d) for d in range(1, CLOSE_IN + 1)])
    said |= np.char.isupper(cell)
    reach = [0.0, 0.0]
    if agree.any() and said.any():
        w, all_ = np.argwhere(agree), np.argwhere(said & ~np.char.isupper(cell))        # a part known to stand elsewhere is no corner left out
        reach = [float((w[:, i].max() - w[:, i].min() + 1) / (all_[:, i].max() - all_[:, i].min() + 1)) for i in (0, 1)]
    least = np.where(cell == UNTOLD, np.where(beside_, plan_shift.NO_MOVE, np.minimum(told["least"], plan_shift.NO_MOVE)), 0)
    return {"rows": ["".join(r) for r in cell.T], "least": {f"{i},{j}": int(least[i, j]) for i, j in np.argwhere(least)}, "origin": lo, "cell": CELL_IN, "elsewhere": parts,
            "agree": float(agree.sum() / max(said.sum(), 1)), "reach": reach, "cells": int(said.sum()), "faces_in": len(pts) * AL.SAMPLE_IN, "behind": behind,
            "within": max((int(c) for c in cell[np.char.isdigit(cell)]), default=None)}


def of_the_plan(got: Optional[Dict[str, Any]]) -> bool:
    """Whether the sheet is of this plan: enough of its parts agree, over enough of the building."""
    return bool(got) and got["agree"] >= OF_THE_PLAN and min(got["reach"]) >= REACHES


def of_another_floor(got: Dict[str, Any]) -> Dict[str, Any]:
    """`held`'s answer for a sheet that shows, or may show, another floor than the plan (the pipes in the ground under the lowest one): walls
    of two floors differ, and one that lies beside another of its size by chance is not that wall drawn elsewhere."""
    return dict(got, elsewhere=[], rows=["".join(UNLIKE if c.isupper() else c for c in r) for r in got["rows"]])


def stored(got: Optional[Dict[str, Any]], ppi: float) -> Optional[Dict[str, Any]]:
    """`held`'s answer as a registration keeps it: plain numbers, in the plan's display pt."""
    if not got:
        return None
    return {"rows": got["rows"], **({"least": got["least"]} if got.get("least") else {}), **({"behind": [round(got["behind"][0], 3), round(got["behind"][1])]} if got.get("behind") else {}), "origin": [round(float(v) * ppi, 2) for v in got["origin"]], "cell": round(got["cell"] * ppi, 4),
            "agree": round(got["agree"], 3), "within_in": got["within"],
            "elsewhere": [{"way": g["way"], "by_in": g["by_in"], "lines_in": g["lines_in"],
                           "box": [round(float(v) * ppi, 1) for v in g["box"]]} for g in got["elsewhere"]]}


# ── what a reader asks ──────────────────────────────────────────────────────

AGREES, ELSEWHERE, NOT_THE_PLANS, NOTHING_THERE, NOT_TOLD = "agrees", "elsewhere", "not the plan's", "nothing there", "not told"


def part_at(registration: Optional[dict], x: float, y: float) -> Optional[Tuple[str, Any]]:
    """What the part of the sheet at this point of the plan (display pt) is: (AGREES, within in) / (ELSEWHERE, its number in
    `elsewhere`) / (NOT_THE_PLANS, None): lines stand there that are no walls of the plan's (a wall, or the sheet's own pipes: its ink does not
    say which) / (NOT_TOLD, inches): it lies well, and moved by up to so many inches it would lie as well (None: by any move that was tried, or in a
    mirror) / (NOTHING_THERE, None): too little is drawn there to say anything.
    None for a registration that keeps no parts: what was not looked at is not said to agree."""
    parts = (registration or {}).get("parts")
    if not parts:
        return None
    i, j = (int(np.floor((v - o) / parts["cell"])) for v, o in zip((x, y), parts["origin"]))
    rows = parts["rows"]
    c = rows[j][i] if 0 <= j < len(rows) and 0 <= i < len(rows[j]) else NOTHING
    if c.isdigit():
        return AGREES, int(c)
    if c.isupper():
        return ELSEWHERE, ord(c) - ord("A")
    if c == UNTOLD:
        n = (parts.get("least") or {}).get(f"{i},{j}")
        return NOT_TOLD, n if n and n <= plan_shift.REACH_IN else None
    return (NOT_THE_PLANS if c == UNLIKE else NOTHING_THERE), None


def not_told_words(least: Optional[int]) -> str:
    return "its place could not be told from the drawing by itself: " + move_words(least)


def move_words(least: Optional[int]) -> str:
    return f"a move of up to {least} in would not show" if least else f"a move of up to {length_words(plan_shift.FAR_IN)}, or the opposite hand, might not show"


def length_words(inches: float) -> str:
    """2 ft 8 in."""
    n = int(round(abs(inches)))
    ft, rest = divmod(n, 12)
    return " ".join(w for w in (f"{ft} ft" if ft else "", f"{rest} in" if rest or not ft else "") if w)


def way_words(part: dict) -> str:
    """How a part is drawn, seen from where the architect has it: `about 2 ft 8 in to the left of where the architect has it`."""
    dx, dy = part["by_in"]
    if part["way"]:
        return part["way"].replace("mirrored ", "in the opposite hand, mirrored ") + " from how the architect has it"
    dirs = [f"{length_words(v)} {w[v > 0]}" for v, w in ((dx, ("to the left", "to the right")), (dy, ("up the page", "down the page"))) if abs(v) >= SAID_IN]
    if len(dirs) == 1:
        return f"about {dirs[0]} of where the architect has it" if abs(dy) < SAID_IN else f"about {dirs[0]} from where the architect has it"
    return f"about {length_words(float(np.hypot(dx, dy)))} from where the architect has it ({' and '.join(dirs)})"


#: a wall that stands on the plan is said to be missing from this much of it on (plan_structural.NAMED_BARE_IN); a door's frame, each side (in)
NAMED_BARE_IN, FRAME_IN = 48.0, 3.0


def openings_drawn(door_rows: Any) -> Dict[str, List[dict]]:
    """{page id: [{"at": middle, "to": its other end from the middle, frame and all, "kind"}]} of the doors, openings and windows that the
    architect's plans were read with (plan_model3d.RECORD_DOORS rows), in page points."""
    from lib.plan_structure_vs_arch import _door_geometry
    out: Dict[str, List[dict]] = {}
    for r in door_rows or ():
        ppi = float(r.get("pt_per_ft") or 0.0) / 12.0
        for kind in ("doors", "openings", "windows") if ppi else ():
            for d in r.get(kind) or ():
                if not isinstance(d, dict) or any(d.get(k) is None for k in ("axis", "a0", "a1", "c")):
                    continue
                q = np.array(_door_geometry(dict(d, kind="opening"), ppi)[0])
                half = (q[1] - q[0]) / 2
                n = float(np.hypot(*half))
                if n:
                    out.setdefault(str(r.get("page_id")), []).append({"at": q.mean(0).tolist(), "to": (half * (1 + FRAME_IN * ppi / n)).tolist(), "kind": kind})
    return out


def with_openings(g: dict, openings: Sequence[dict]) -> dict:
    """One wall of the structure that stands in no wall of the plan for some of its length (registration `walls_apart`), told by what the
    architect draws in line with it: where he has a door, an opening or a window (`openings` of that page) his wall is not missing. What is
    left bare is named as before when it is much, or more than what he has of the wall; else `openings` says that he draws his openings in
    this wall, and `told` that the line on doors drawn through solid walls names one of them already. A wall whose bare parts are not known
    (`bare_at`), or that lies in no opening of his, stays as it is."""
    bare, drawn = [tuple(map(float, q)) for q in g.get("bare_at") or ()], g.get("drawn") or ()
    share = sum(b - a for a, b in bare)
    if g.get("by_in") is not None or len(drawn) != 4 or share <= 0 or not g.get("bare_in"):
        return g
    q = np.array(drawn, dtype=float)
    long_, u = float(np.hypot(*(q[1] - q[0]))), q[1] - q[0]
    thick, mid, whole_in = float(np.hypot(*(q[2] - q[1]))), q.mean(0), float(g["bare_in"]) / share
    if not long_ or not whole_in:
        return g
    u, slack = u / long_, 2.0 * long_ / whole_in
    left, used = list(bare), []
    for o in openings:
        d, half = np.array(o["at"], dtype=float) - mid, np.array(o["to"], dtype=float)
        n = float(np.hypot(*half))
        if not n or abs(half @ u) < 0.985 * n or abs(d @ np.array([-u[1], u[0]])) > thick / 2 + slack:
            continue
        a, b = (float(d @ u) - n) / long_ + 0.5, (float(d @ u) + n) / long_ + 0.5
        if not any(min(b, y) - max(a, x) > 0 for x, y in bare):
            continue
        used.append(o)
        left = [p for x, y in left for p in ((x, min(y, a)), (max(x, b), y)) if p[1] > p[0]]
    if not used:
        return g
    left_in, held_in = sum(b - a for a, b in left) * whole_in, (1.0 - share) * whole_in
    if left_in >= NAMED_BARE_IN or left_in > max(held_in, 2 * FRAME_IN):        # more of it missing than there: a door in a partition is no opening of it
        return dict(g, bare_in=round(left_in), whole=left_in >= 0.9 * whole_in, bare_at=[[round(v, 4) for v in p] for p in left])
    return dict(g, openings=len(used), told=any(o.get("told") for o in used), bare_in=0, whole=False, bare_at=[])


def wall_words(g: dict) -> str:
    """The same for one wall of the structure (registration `walls_apart`): a wall in the opposite hand says how far off it is as well, and
    one with no `by_in` stands in no wall of the plan, and nothing says where it belongs."""
    if g.get("openings"):
        return f"solid where the architect draws {'an opening' if g['openings'] == 1 else 'openings'} in it"
    if g.get("by_in") is None:
        return ("where the architect's plan has no wall" if g.get("whole", True) else
                f"with {length_words(g['bare_in'])} of it where the architect's plan has no wall")
    return way_words(g) + (f", about {length_words(float(np.hypot(*g['by_in'])))} away" if g["way"] else "")


#: a framing sheet that lies on the plan and is not used, because nothing says that it is of this plan (plan_structural, the wall check): the check's
#: own words -> what a person is told. "Could not be lined up" would send him to the wrong fault: the place is right, the drawing may not be
_WHOSE = (
    (re.compile(r"drawn behind the structure agree with the plan's: that its walls stand"),
     "the walls of that drawing lie in the architect's walls, but most of the building drawn behind them is not the one on the architect's plan, "
     "so it may show another version of this floor"),
    (re.compile(r"may be another building's framing"),
     "some walls of that drawing stand where the architect's plan has no wall that would hold them, so it may show another version of this floor or another building"),
)


def whose_words(why: Any) -> Optional[str]:
    """Why a framing sheet that lies on the plan is not compared with it; None where it was refused for anything else, its place among them."""
    return next((said for rx, said in _WHOSE if rx.search(str(why or ""))), None)


def says(sheet: str, kind: str, part: dict, what: str = "part") -> str:
    """The one sentence of a part drawn elsewhere."""
    return f"The {kind} plan {sheet} draws this {what} {way_words(part)}. It may be drawn on an older plan. Ask which is right."


def elsewhere_why(registration: Optional[dict], x: float, y: float, sheet: str) -> Optional[str]:
    """Why a thing that this sheet places here belongs to no room of the plan and is drawn at no place on it; None where its part is not
    one that stands elsewhere."""
    got = part_at(registration, x, y)
    if got is None or got[0] != ELSEWHERE:
        return None
    return (f"{sheet} draws this part {way_words(registration['parts']['elsewhere'][got[1]])}: where it stands on the plan is not known until "
            "one of the two is corrected")


def beside(registration: Optional[dict], x: float, y: float, sheet: str) -> Optional[str]:
    """What is said beside a thing that stands at this point; None where its part agrees."""
    got = part_at(registration, x, y)
    if got is None or got[0] == ELSEWHERE:
        return None
    if got[0] == AGREES:
        return f"in this part {sheet} and the architect's plan agree only within {got[1]} in" if got[1] >= SAID_IN else None
    if got[0] == NOT_TOLD:
        return f"in this part of {sheet} {not_told_words(got[1])}"
    if got[0] == NOT_THE_PLANS:
        return (f"in this part lines of {sheet} (walls, or its own pipes and labels) have none of the architect's walls under them: nothing there "
                "proves where this stands")
    return f"in this part {sheet} draws too little that the plan has too to be checked by itself: this stands where the sheet as a whole puts it"


__all__ = ["held", "stored", "of_the_plan", "part_at", "says", "beside", "elsewhere_why", "way_words", "wall_words", "openings_drawn", "with_openings", "length_words", "drawn_elsewhere",
           "not_told_words", "move_words", "AGREES", "ELSEWHERE", "NOT_THE_PLANS", "NOTHING_THERE", "NOT_TOLD"]
