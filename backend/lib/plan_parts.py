"""A SHEET LAID OVER A PLAN, HELD AGAINST IT PART BY PART.

One offset places a whole sheet, and one number said how well it fits. But an engineer works on the plan he was sent: one flat of
it may be drawn 2.7 ft from where the architect has it now, turned or in the opposite hand, on a sheet that otherwise lies on the
plan to the inch. So once a sheet is laid (plan_align), every part of it is held against the plan's own walls there, and each ends as

    agrees within N in / drawn elsewhere by N in and which way, turned or mirrored / nothing there to compare with

The building is read in cells of CELL_IN, each by the walls within WINDOW cells round it: a size that asks for no room names. The
answer is the `parts` of the registration, and every reader of a position (clash, sleeves, takeoff, 3D) asks it here (part_at).
Points are of the architect's sheet, in its display pt; lengths in this module are real inches."""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from scipy import ndimage as ND

#: the grid a building is read in, and how many cells wide the look round each is (7.5 ft: a bathroom)
CELL_IN, WINDOW = 30.0, 3
#: least wall face in a window that says anything, and how near a wall of the plan runs that may be the same wall: its other
#: face, a finish. AGREES_SHARE of the faces decide what a window agrees within
FACES_IN, NEAR_IN, AGREES_SHARE = 120.0, 6.0, 0.6
#: ... and this much of them with no wall of the plan near it is a wall of its own, whatever the walls round it agree on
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
#: a sheet drawn over the plan (`traces`) is of it when this share of its parts agrees within CLOSE_IN, and what agrees reaches over
#: this much of the building each way (right sheets 0.85 and up; the core alone of another building's 0.43)
OF_THE_PLAN, REACHES, CLOSE_IN = 0.40, 0.60, 2

WAYS = {"": (1, 1), "mirrored left to right": (-1, 1), "mirrored top to bottom": (1, -1), "turned half round": (-1, -1)}
NOTHING, UNLIKE = ".", "x"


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


def _bare(a, o, t) -> Tuple[Dict[str, np.ndarray], Dict[str, np.ndarray]]:
    """The whole lines of the building, of the sheet and of the plan, that lie on nothing of the other - in the plan's frame."""
    AL = _al()
    there, back = AL.match_lines(a, o, t), AL.match_lines(o, a, -t)
    out = []
    for f, got, off in ((o, there, t), (a, back, np.zeros(2))):
        side = {}
        for i, ax in enumerate("xy"):
            L = f.pieces[ax]
            if not len(L):
                side[ax] = np.zeros((0, 3))
                continue
            line, n = f.samples[ax][:, 2].astype(int), len(L)
            whole = np.maximum(np.bincount(line, minlength=n), 1)
            keep = (AL._building(f)[ax] & (L[:, 2] - L[:, 1] >= AL.DRIFT_LINE_IN)
                    & (np.bincount(line, weights=got[ax]["mask"], minlength=n) < 0.5 * whole)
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
        self.of = {}
        for i, ax in enumerate("xy"):
            S, own = o.samples[ax], o.own[ax] & ~o.column_sides[ax]
            S = S[own]
            pos, along = S[:, 0] - t[i], S[:, 1] - t[1 - i]
            self.of[ax] = (pos, along, S[:, 2].astype(int), np.isfinite(_runs_on(a.pieces[ax], pos, along, _al().LINE_MATCH_IN)),
                           a.pieces[ax], len(o.pieces[ax]))

    def moved(self, way, at):
        """Per axis (points, line numbers, on the plan only so moved, only as laid)."""
        for i, ax in enumerate("xy"):
            pos, along, line, here, P, n = self.of[ax]
            so = np.isfinite(_runs_on(P, way[i] * pos - at[i], way[1 - i] * along - at[1 - i], _al().LINE_MATCH_IN))
            pts = np.stack([pos, along] if ax == "x" else [along, pos], 1)
            yield pts, line, so & ~here, here & ~so, n


def _weigh(moved, box) -> Tuple[float, float]:
    """Inches of the sheet's linework in the box that stand on the plan only so moved, and only as laid; no line over 10 ft."""
    got = [0.0, 0.0]
    for pts, line, so, here, n in moved:
        m = ((pts >= box[:2] - NEAR_IN) & (pts <= box[2:] + NEAR_IN)).all(1)
        for k, h in enumerate((so, here)):
            got[k] += float(np.minimum(np.bincount(line[m & h], minlength=max(n, 1)) * _al().SAMPLE_IN, _al().WALL_SAYS_IN).sum())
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
                if w[m].sum() < PART_IN or m.sum() < PART_LINES or (not whole if core else len(set(u[m][:, 0])) < 2):
                    continue
                box = np.r_[B[m][:, :2].min(0), B[m][:, 2:].max(0)]
                ways = u[m][:, 0]
                if len(set(ways)) < 2 and np.ptp(B[m][:, ways[0]]) < PART_GAP_IN:
                    continue                                        # one row of things along a wall is no room and no core
                so_moved = so_moved or list(lines.moved(way, at))
                so, here = _weigh(so_moved, box)
                if so >= ONLY_SO_IN and so >= (1.0 if whole else ONLY_TIMES) * here:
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


def held(a, o, t, turned: bool = True) -> Optional[Dict[str, Any]]:
    """Every part of the sheet against the plan's walls there, at offset t (other = plan + t): {"rows", "origin", "cell",
    "elsewhere", "agree", "reach", "within"} in inches; None where the sheet draws no walls to hold."""
    AL = _al()
    t = np.asarray(t, dtype=float)
    faces, pts, off = AL._faces(o), [], []
    for i, ax in enumerate("xy"):
        S = o.samples[ax][faces[ax]]
        q = S[:, :2] - [t[i], t[1 - i]]
        off.append(_runs_on(a.pieces[ax], q[:, 0], q[:, 1], NEAR_IN))
        pts.append(q if ax == "x" else q[:, ::-1])
    pts, off = np.vstack(pts), np.concatenate(off)
    if len(pts) * AL.SAMPLE_IN < FACES_IN:
        return None
    lo = np.floor(np.percentile(pts, 0.5, axis=0) / CELL_IN - WINDOW) * CELL_IN
    shape = tuple(int(n) for n in np.ceil((np.percentile(pts, 99.5, axis=0) - lo) / CELL_IN) + WINDOW)
    n = _grid(pts, lo, shape)
    says = n * AL.SAMPLE_IN >= FACES_IN
    cell = np.full(shape, NOTHING, dtype="<U1")
    cell[says] = UNLIKE
    for d in range(int(NEAR_IN), 0, -1):
        cell[says & (_grid(pts, lo, shape, off <= max(d, AL.LINE_MATCH_IN)) >= AGREES_SHARE * n)] = str(d)
    cell[says & (_grid(pts, lo, shape, np.isinf(off)) * AL.SAMPLE_IN >= BARE_IN)] = UNLIKE
    parts = []
    for g in drawn_elsewhere(a, o, t, turned)[:26]:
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
        cell[mine] = chr(ord("A") + len(parts))
        # how the sheet has it, seen from the plan's: the plan's own place is way * mid - at
        parts.append({"way": g["way"], "by_in": [round(float(v), 1) for v in mid - (way * mid - g["at"])], "box": box, "lines_in": round(g["so"])})
    agree = np.isin(cell, [str(d) for d in range(1, CLOSE_IN + 1)])
    said = cell != NOTHING
    reach = [0.0, 0.0]
    if agree.any() and said.any():
        w, all_ = np.argwhere(agree), np.argwhere(said & ~np.char.isupper(cell))        # a part known to stand elsewhere is no corner left out
        reach = [float((w[:, i].max() - w[:, i].min() + 1) / (all_[:, i].max() - all_[:, i].min() + 1)) for i in (0, 1)]
    return {"rows": ["".join(r) for r in cell.T], "origin": lo, "cell": CELL_IN, "elsewhere": parts,
            "agree": float(agree.sum() / max(said.sum(), 1)), "reach": reach, "cells": int(said.sum()),
            "within": max((int(c) for c in cell[np.char.isdigit(cell)]), default=None)}


def of_the_plan(got: Optional[Dict[str, Any]]) -> bool:
    """Whether the sheet is of this plan: enough of its parts agree, over enough of the building."""
    return bool(got) and got["agree"] >= OF_THE_PLAN and min(got["reach"]) >= REACHES


def of_the_plan_kept(parts: Optional[dict]) -> Optional[bool]:
    """The same of a registration's `parts`, as far as it keeps it; None when it keeps none."""
    return parts["agree"] >= OF_THE_PLAN if parts else None


def stored(got: Optional[Dict[str, Any]], ppi: float) -> Optional[Dict[str, Any]]:
    """`held`'s answer as a registration keeps it: plain numbers, in the plan's display pt."""
    if not got:
        return None
    return {"rows": got["rows"], "origin": [round(float(v) * ppi, 2) for v in got["origin"]], "cell": round(got["cell"] * ppi, 4),
            "agree": round(got["agree"], 3), "within_in": got["within"],
            "elsewhere": [{"way": g["way"], "by_in": g["by_in"], "lines_in": g["lines_in"],
                           "box": [round(float(v) * ppi, 1) for v in g["box"]]} for g in got["elsewhere"]]}


# ── what a reader asks ──────────────────────────────────────────────────────

AGREES, ELSEWHERE, NOT_THE_PLANS, NOTHING_THERE = "agrees", "elsewhere", "not the plan's", "nothing there"


def part_at(registration: Optional[dict], x: float, y: float) -> Optional[Tuple[str, Any]]:
    """What the part of the sheet at this point of the plan (display pt) is: (AGREES, within in) / (ELSEWHERE, its number in
    `elsewhere`) / (NOT_THE_PLANS, None): walls stand there that the plan does not have / (NOTHING_THERE, None): none are drawn.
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
    return (NOT_THE_PLANS if c == UNLIKE else NOTHING_THERE), None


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


def wall_words(g: dict) -> str:
    """The same for one wall of the structure (registration `walls_apart`): a wall in the opposite hand says how far off it is as well."""
    return way_words(g) + (f", about {length_words(float(np.hypot(*g['by_in'])))} away" if g["way"] else "")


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
    if got[0] == NOT_THE_PLANS:
        return f"in this part {sheet} draws walls that the architect's plan does not have: nothing there proves where this stands"
    return f"{sheet} draws no walls here to hold against the architect's plan: this part of its position is not checked by itself"


__all__ = ["held", "stored", "of_the_plan", "of_the_plan_kept", "part_at", "says", "beside", "elsewhere_why", "way_words", "wall_words", "length_words", "drawn_elsewhere",
           "AGREES", "ELSEWHERE", "NOT_THE_PLANS", "NOTHING_THERE"]
