"""IS EVERY DOOR AND WINDOW OF A TYPE TAGGED? The plans' own drawing says it.

A count of tags is the count of the doors only when none of them is drawn without its tag. An architect draws a type once and sets it in
place again and again, so what stands at every tag of a mark is one drawing: a thin piece (a leaf, a frame, a pane) in one ink, and in one
length. That drawing is learned from the tags, over the whole set, and looked for everywhere on each plan:

    alike(sheets) -> {(sheet, kind, mark): {"left": [[x, y], ...]}} for the marks whose drawing is known; a mark that is not in it
                     could not be looked for, and the count says so. A plan with no tag of the mark is looked over as well

A PIECE IS A MARK'S OWN ONLY WHEN
  - every tag of the mark on the plan has one of its own beside it (a window's stands opposite the tag),
  - they are all of one length, to an inch, there and on the set's other plans that are drawn so,
  - the length goes with the mark: another mark's piece in the same ink has another length. (A heater under every window is drawn in one
    ink too, and is as long under a wide window as under a narrow one: it says nothing of the windows.)
  - it was seen at `SEEN` tags or more, and not at more places without a tag than with one: such a line is drawn of many things.
A type is made of several such pieces. What is drawn with most of them and has no tag is a door or window left without one.

Pure: pages and places in, places out."""
from __future__ import annotations

import math
import re
from collections import defaultdict
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np

#: a piece of a door or window: as long as this (inches), at most this thick, and this many times longer than thick
LONG_IN, THICK_IN, SLIM = (12.0, 150.0), 8.0, 3.0
#: two pieces of one type are as long as each other within this; two types' differ by more than twice of it
SAME_IN = 1.0
#: how far from its tag a door's piece may stand, and how far in front of a window its tag does (inches)
DOOR_REACH_IN, WINDOW_REACH_IN = 60.0, 60.0
#: a window's tag stands opposite the middle of it: within this part of its length
OPPOSITE = 0.3
#: a drawing is learned from this many tags of the set at least
SEEN = 4
#: an ink with more pieces that no tag has than this part of its tags is no type's own
FEW = 0.5
#: a type is drawn with a piece too when this part of its tags stand at one
MOST = 0.8
#: what is drawn outside the tags' own part of the sheet by more than this (feet), in the same place of another sheet and under a printed
#: LEGEND title, is the set's legend and no part of the plan. Without that title it may be a door left without its tag on every floor
ROUND_PLAN_FT = 12.0
#: lines as far apart as this, side by side, are of one frame, and closed outlines of one leaf (inches)
ONE_FRAME_IN, ONE_LEAF_IN = 18.0, 3.0
#: pieces of one door or window stand within this of each other (inches)
ONE_PLACE_IN = 40.0

#: a legend's own title, and how far to its sides and below it (points) what it explains is drawn
_LEGEND, _LEGEND_SIDE, _LEGEND_DOWN = re.compile(r"(?:[A-Z&/,\- ]{0,30}\b)?LEGENDS?\b[ :.]*(?:\([^)]*\))?"), (40.0, 250.0), 420.0
_ELSEWHERE = re.compile(r"\b(?:SEE|REFER|PER|FOR|FROM|ON|IN|SHEET|DWG)\b")

Piece = Tuple[float, float, float, float]                    # its middle (x, y), its length in inches, its direction


def _ink(d: Dict[str, Any], thick: float) -> Tuple[Any, ...]:
    width = d.get("width")
    return (d.get("colour"), None if width is None else round(float(width), 2), bool(d.get("filled")), str(d.get("layer") or ""), round(thick * 2) / 2)


def _slab(points: Sequence[Sequence[float]]) -> Optional[Tuple[float, float, float, float, float]]:
    """(x, y, length, thickness, direction) of a closed outline, along the side that makes its box the smallest"""
    p = np.asarray(points, float)
    if len(p) < 4:
        return None
    best = None
    for v in np.roll(p, -1, 0) - p:
        n = math.hypot(*v)
        if n < 0.3:
            continue
        u = v / n
        w = np.array([-u[1], u[0]])
        a, b = p @ u, p @ w
        la, lb = a.max() - a.min(), b.max() - b.min()
        if best is None or la * lb < best[0]:
            mid = u * (a.max() + a.min()) / 2 + w * (b.max() + b.min()) / 2
            best = (la * lb, mid, la, lb, u) if la >= lb else (la * lb, mid, lb, la, w)
    if best is None:
        return None
    _area, mid, long_, thick, u = best
    return float(mid[0]), float(mid[1]), float(long_), float(thick), math.atan2(u[1], u[0]) % math.pi


def legends_of(page: Any) -> List[Tuple[float, float, float, float]]:
    """the part of a sheet under each printed LEGEND title"""
    from lib.plan_scale import text_lines
    out = []
    for ln in text_lines(page.directed_word_boxes):
        said, b = " ".join(str(ln["text"]).upper().split()), ln["bbox"]
        if _LEGEND.fullmatch(said) and not _ELSEWHERE.search(said):
            out.append((b[0] - _LEGEND_SIDE[0], b[1], max(b[2], b[0] + _LEGEND_SIDE[1]), b[3] + _LEGEND_DOWN))
    return out


def pieces(drawings: Iterable[Dict[str, Any]], ppi: float) -> Dict[Tuple[Any, ...], List[Piece]]:
    """{ink: the thin pieces drawn in it}: every slim closed outline and every single stroke, in inches of the building"""
    lo, hi = LONG_IN[0] * ppi, LONG_IN[1] * ppi
    out: Dict[Tuple[Any, ...], List[Piece]] = defaultdict(list)

    def closed(d, pts):
        got = _slab(pts)
        if got and lo <= got[2] <= hi and got[3] <= THICK_IN * ppi and got[2] >= SLIM * got[3]:
            out[_ink(d, got[3] / ppi)].append((got[0], got[1], got[2] / ppi, got[4]))

    for d in drawings:
        run: List[Any] = []
        for it in list(d.get("items") or []) + [("end",)]:
            if it[0] == "l" and not d.get("filled"):
                (x0, y0), (x1, y1) = it[1], it[2]
                n = math.hypot(x1 - x0, y1 - y0)
                if lo <= n <= hi:
                    out[_ink(d, 0.0)[:4] + ("stroke",)].append(((x0 + x1) / 2, (y0 + y1) / 2, n / ppi, math.atan2(y1 - y0, x1 - x0) % math.pi))
            if it[0] == "l" and run and math.dist(run[-1], it[1]) <= 0.05:
                run.append(it[2])
            else:
                run = [it[1], it[2]] if it[0] == "l" else []
            if len(run) > 4 and math.dist(run[0], run[-1]) <= 0.05:
                closed(d, run[:-1])
                run = []
            if it[0] == "re":
                x0, y0, x1, y1 = it[1]
                closed(d, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)])
    return {ink: _once(ps, (ONE_FRAME_IN if ink[-1] == "stroke" else ONE_LEAF_IN) * ppi, ppi) for ink, ps in out.items()}


def _once(ps: Sequence[Piece], cell: float, ppi: float) -> List[Piece]:
    """Each piece once: the lines of one frame, side by side within `cell` and as long as each other, are one"""
    kept: Dict[Tuple[int, int], List[Piece]] = defaultdict(list)
    out = []
    for p in ps:
        i, j = int(p[0] // cell), int(p[1] // cell)
        ux, uy = math.cos(p[3]), math.sin(p[3])
        if any(abs(p[2] - q[2]) <= SAME_IN and abs(ux * math.sin(q[3]) - uy * math.cos(q[3])) <= 0.05
               and abs((p[0] - q[0]) * ux + (p[1] - q[1]) * uy) <= 2 * SAME_IN * ppi and abs((p[1] - q[1]) * ux - (p[0] - q[0]) * uy) <= cell
               for a in (i - 1, i, i + 1) for b in (j - 1, j, j + 1) for q in kept.get((a, b), ())):
            continue
        kept[(i, j)].append(p)
        out.append(p)
    return out


def _far(tag: Dict[str, Any], ps: np.ndarray, ppi: float, opposite: float = OPPOSITE) -> np.ndarray:
    """how far (inches) a tag stands from each piece that may be its own, inf where it cannot be"""
    dx, dy = float(tag["x"]) - ps[:, 0], float(tag["y"]) - ps[:, 1]
    if tag["kind"] == "window":
        c, s = np.cos(ps[:, 3]), np.sin(ps[:, 3])
        along, off = np.abs(dx * c + dy * s) / ppi, np.abs(dy * c - dx * s) / ppi
        return np.where((along <= opposite * ps[:, 2]) & (off <= WINDOW_REACH_IN), off, np.inf)
    d = np.hypot(dx, dy) / ppi
    return np.where(d <= DOOR_REACH_IN, d, np.inf)


def _matched(far: np.ndarray) -> Dict[int, int]:
    """{tag: its own piece}, as many as can have one, the nearest first"""
    from scipy.optimize import linear_sum_assignment
    if not far.size:
        return {}
    cost = np.where(np.isfinite(far), far, 1e6)
    return {int(i): int(j) for i, j in zip(*linear_sum_assignment(cost)) if cost[i, j] < 1e6}


class _Plan:
    """One plan's tags of a kind beside the pieces drawn in one ink"""

    def __init__(self, s: Dict[str, Any], kind: str, ps: Sequence[Piece]):
        self.tags = [t for t in s["tags"] if t["kind"] == kind]
        self.every = s["tags"]
        self._near: Optional[List[Tuple[Tuple[str, str], Optional[int], np.ndarray]]] = None
        self.ppi = s["ppi"]
        self.ps = np.array(ps, float).reshape(-1, 4)
        self.far = np.array([_far(t, self.ps, s["ppi"]) for t in self.tags], float).reshape(len(self.tags), len(self.ps))
        x0, y0, x1, y1 = s["plan"]
        pad = ROUND_PLAN_FT * 12 * s["ppi"]
        self.inside = (self.ps[:, 0] >= x0 - pad) & (self.ps[:, 0] <= x1 + pad) & (self.ps[:, 1] >= y0 - pad) & (self.ps[:, 1] <= y1 + pad)
        self.legend = np.zeros(len(self.ps), bool)
        for a, b, c, d in s.get("legends") or ():
            self.legend |= (self.ps[:, 0] >= a) & (self.ps[:, 0] <= c) & (self.ps[:, 1] >= b) & (self.ps[:, 1] <= d)

    def lengths(self, mark: str) -> List[float]:
        """the lengths there is a piece of at every tag of the mark"""
        each = [self.ps[np.isfinite(self.far[i]), 2] for i, t in enumerate(self.tags) if t["mark"] == mark]
        if not each or not all(len(v) for v in each):
            return []
        return [float(v) for v in min(each, key=len) if all((np.abs(w - v) <= SAME_IN).any() for w in each)]

    def has(self, mark: str, length: float) -> bool:
        return any(abs(v - length) <= SAME_IN for v in self.lengths(mark))

    def own(self, marks: Sequence[str], length: float) -> Optional[Tuple[List[int], List[int]]]:
        """(the marks' tags, the pieces of this length none of them has), None where no mark has one at
        each of its tags. Where there are not enough for all of the marks, the one that stands furthest from them is not drawn with it."""
        at = self.of(length)
        marks = list(marks)
        while marks and len(at):
            mine = [i for i, t in enumerate(self.tags) if t["mark"] in marks]
            far = self.far[np.ix_(mine, at)]
            got = _matched(far)
            if len(got) == len(mine):
                return mine, [int(j) for k, j in enumerate(at) if k not in set(got.values())]
            near = far.min(axis=1)
            marks.remove(max(marks, key=lambda m: (float(np.median([v for v, i in zip(near, mine) if self.tags[i]["mark"] == m])), m)))
        return None

    def has_at(self, piece: Sequence[float]) -> bool:
        """the same piece in the same place of this sheet"""
        return bool(((np.hypot(self.ps[:, 0] - piece[0], self.ps[:, 1] - piece[1]) <= 4.0) & (np.abs(self.ps[:, 2] - piece[2]) <= SAME_IN)).any())

    def of(self, length: float) -> np.ndarray:
        return np.flatnonzero(np.abs(self.ps[:, 2] - length) <= 2 * SAME_IN)

    def nearest(self) -> List[Tuple[Tuple[str, str], Optional[int], np.ndarray]]:
        """for every tag of the plan: (its kind and mark, the piece in this ink it stands at, whichever its length, the pieces it stands
        near enough to that it may be theirs)"""
        if self._near is None:
            self._near, self.away = [], []
            for t in self.every if len(self.ps) else ():
                away = np.hypot(t["x"] - self.ps[:, 0], t["y"] - self.ps[:, 1]) / self.ppi
                far = _far(t, self.ps, self.ppi, 0.5) if t["kind"] == "window" else np.where(away <= DOOR_REACH_IN, away, np.inf)
                self._near.append(((t["kind"], t["mark"]), int(far.argmin()) if np.isfinite(far).any() else None,
                                   np.isfinite(far) | (away <= DOOR_REACH_IN)))
                self.away.append(away)
        return self._near


def alike(sheets: Sequence[Dict[str, Any]]) -> Dict[Tuple[str, str, str], Dict[str, Any]]:
    """`sheets`: [{"sheet", "ppi", "drawings", "tags": [{"mark", "kind", "x", "y"}]}] of one drawing set. See the module."""
    sheets = [s for s in sheets if s.get("ppi") and s.get("tags")]
    # the part of the sheet the plans are drawn in: the floors of a building stand on their sheets one over the other
    round_ = lambda ss: (*(min(t[k] for s in ss for t in s["tags"]) for k in "xy"), *(max(t[k] for s in ss for t in s["tags"]) for k in "xy"))   # noqa: E731
    sheets = [dict(s, plan=round_([o for o in sheets if o["ppi"] == s["ppi"]])) for s in sheets]
    drawn = [pieces(s["drawings"], s["ppi"]) for s in sheets]
    found: Dict[Tuple[str, str, str], List[Tuple[List[Sequence[float]], bool]]] = defaultdict(list)
    for kind in ("door", "window"):
        if not any(t["kind"] == kind for s in sheets for t in s["tags"]):
            continue
        for ink in sorted({i for by in drawn for i in by}, key=repr):
            plans = [(s["sheet"], _Plan(s, kind, by[ink])) for s, by in zip(sheets, drawn) if by.get(ink)]
            for length, marks in _each_length(plans, kind):
                got = _left(plans, marks, length)
                for sheet, left, unsure, of in got:
                    for mark in of:
                        found[(sheet, kind, mark)].append((left, unsure))
                # A SHEET WITH NO TAG OF A MARK may have lost its only one. What says so of it is an ink that is the mark's own wherever it
                # does have a tag: at each of them on every sheet, and nothing over there
                for mark in {m for *_x, of in got for m in of}:
                    has = {s["sheet"] for s in sheets if any(t["kind"] == kind and t["mark"] == mark for t in s["tags"])}
                    if not has <= {sheet for sheet, left, unsure, of in got if mark in of and not left and not unsure}:
                        continue
                    over = {sheet: (left, unsure) for sheet, left, unsure, _of in got}
                    for s in sheets:
                        if s["sheet"] not in has:                  # (a sheet without any line of this ink has none of its kind)
                            found[(s["sheet"], kind, mark)].append(over.get(s["sheet"], ([], False)))
    ppi = {s["sheet"]: s["ppi"] for s in sheets}
    said = {key: {"parts": len(parts), "left": _drawn_there(parts, ppi[key[0]])} for key, parts in found.items()}
    return {key: v for key, v in said.items() if v["left"] is not None}


def _each_length(plans: Sequence[Tuple[str, _Plan]], kind: str) -> List[Tuple[float, Tuple[str, ...]]]:
    """(a length, the marks whose tags all have a piece of it) for one ink, the lengths that go with the mark"""
    at: Dict[str, List[float]] = defaultdict(list)
    times: Dict[float, int] = defaultdict(int)
    for _s, p in plans:
        for m in {t["mark"] for t in p.tags}:
            for v in p.lengths(m):
                at[m].append(v)
                times[round(v, 1)] += sum(1 for t in p.tags if t["mark"] == m)
    out: List[Tuple[float, Tuple[str, ...]]] = []
    for v in sorted(times, key=lambda v: (-times[v], v)):    # (the length most tags have first: the others near it are the same one)
        if any(abs(v - w) <= SAME_IN for w, _m in out):
            continue
        marks = tuple(sorted(m for m, vs in at.items() if any(abs(v - w) <= SAME_IN for w in vs)))
        if kind == "window" and len(marks) == sum(1 for vs in at.values() if vs):
            continue                                         # as long at every mark: a heater under the window is, too
        out.append((v, marks))
    return out


def _left(plans: Sequence[Tuple[str, _Plan]], marks: Sequence[str], length: float
          ) -> List[Tuple[str, List[Sequence[float]], bool, List[str]]]:
    """[(a sheet, its pieces of this length no tag stands at, whether there are others whose tag is not certain, the marks they may be)],
    none where the ink is no type's own. The tag of a pair has two pieces, where that is so of every tag of its mark in the set; and the
    piece another type's tag stands at is that one's, where that type is drawn so too."""
    # what a tag or two stand beside may be another type's: of a mark with few tags every one stands AT its piece, nearer than at any other
    at_it: Dict[str, List[bool]] = defaultdict(list)
    for _sheet, p in plans:
        for (_kind, m), j, _near in p.nearest():
            at_it[m].append(j is not None and abs(p.ps[j, 2] - length) <= 2 * SAME_IN)
    marks = [m for m in marks if len(at_it[m]) >= SEEN or all(at_it[m])]
    def owned() -> List[Tuple[str, _Plan, List[int], List[int]]]:
        return [(sheet, p, *got) for sheet, p in plans for here in [[m for m in marks if p.has(m, length)]]
                for got in [p.own(here, length) if here else None] if got]
    seen = owned()
    # (a mark that finds no piece of its own on one sheet does not own it on another either: there it stands beside one whose tag is gone)
    lost = {m for _s, p, mine, _r in seen for m in marks if p.has(m, length) and m not in {p.tags[i]["mark"] for i in mine}}
    if lost:
        marks = [m for m in marks if m not in lost]
        seen = owned()
    tags = sum(len(mine) for _s, _p, mine, _r in seen)
    if tags < SEEN:
        return []
    drawn_with = {p.tags[i]["mark"] for _s, p, mine, _r in seen for i in mine}
    kind = next(p.tags[mine[0]]["kind"] for _s, p, mine, _r in seen)
    on = {sheet for sheet, *_ in seen}
    seen += [(sheet, p, [], [int(j) for j in p.of(length)]) for sheet, p in plans if sheet not in on]
    each, at_one = defaultdict(list), defaultdict(list)
    for _sheet, p, mine, rest in seen:
        more = {i: rest[j] for i, j in _matched(p.far[np.ix_(mine, rest)]).items()}
        for i, k in enumerate(mine):
            each[p.tags[k]["mark"]].append(i in more)
    for _sheet, p in plans:
        for who, j, _near in p.nearest():
            at_one[who].append(j is not None and abs(p.ps[j, 2] - length) <= 2 * SAME_IN)
    pairs = {m for m, v in each.items() if all(v) and len(v) >= SEEN}
    drawn_too = {who for who, v in at_one.items() if len(v) >= 2 and sum(v) >= MOST * len(v) and who not in {(kind, m) for m in drawn_with}}
    out, unsaid = [], 0
    for sheet, p, mine, _rest in seen:
        # ONE PIECE A TAG: these tags and the other types' that are drawn so too have one each, and what is over has none
        at = p.of(length)
        far = [p.far[i][at] for i in mine] + [np.where(near[at], p.away[k][at], np.inf) for k, (who, j, near) in enumerate(p.nearest())
                                              if who in drawn_too and j is not None and abs(p.ps[j, 2] - length) <= 2 * SAME_IN]
        got = _matched(np.array(far, float).reshape(len(far), len(at)))
        have = {int(at[j]) for j in got.values()}
        two = [i for i in mine if p.tags[i]["mark"] in pairs]
        over = np.array([j for j in at if j not in have], int)
        used = {int(over[j]) for j in _matched(p.far[np.ix_(two, over)]).values()}
        # (one opening with two tags, a door's and a window's: were one of them not read, the other would still stand there)
        shared = len(got) < len(far) or len(used) < len(two)
        left = [int(j) for j in at if j not in have and j not in used]
        again = {j for j in left if not p.inside[j] and any(q is not p and q.has_at(p.ps[j]) for _s, q in plans)}
        left = [j for j in left if j not in again]
        tagged = {j for j in left if any(near[j] for _w, _j, near in p.nearest())}
        out.append((sheet, [p.ps[j, :2].tolist() for j in left if j not in tagged], shared or bool(tagged) or not all(p.legend[j] for j in again), sorted({p.tags[i]["mark"] for i in mine})))
        unsaid += len(left)
    return out if unsaid <= FEW * tags else []


def _drawn_there(parts: Sequence[Tuple[List[Sequence[float]], bool]], ppi: float) -> Optional[List[List[float]]]:
    """The places where a type is drawn and no tag stands: most of its pieces are there, and more than one. [] when most of its pieces are
    nowhere without a tag: the type is not either. None when neither is so."""
    if 2 * sum(not left and not unsure for left, unsure in parts) > len(parts):
        return []
    places: List[Tuple[List[float], set]] = []
    for i, (left, _unsure) in enumerate(parts):
        for p in left:
            at = next((q for q in places if math.dist(q[0], p[:2]) <= ONE_PLACE_IN * ppi), None)
            if at is None:
                places.append(([round(p[0], 1), round(p[1], 1)], {i}))
            else:
                at[1].add(i)
    return [xy for xy, on in places if len(on) > 1 and 2 * len(on) > len(parts)] or None
