"""Which DRAWING of a sheet a column stands in, and whether the sheet holds one plan of a floor or more. For lib.plan_columns_by_mark.

One plan is shown by what holds it together: one slab, the space its lines enclose. A line that runs from one drawing to another (a grid
line, a dimension, a section, a frame, a leader) joins nothing. Any text printed as a drawing's title is one, whatever its words; the
words only say WHICH plan it is. Where one plan cannot be told from two, nothing is added up: the floor's own drawing is counted and the
rest is named, or, when none can be shown to be the floor's, the sheet gives no number.

Pure: a PlanPage and points in, plain values out.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from statistics import median
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple

import numpy as np

from lib import plan_structural_concrete as SC

LINK_PT = 12.0                    # ink nearer than this is one drawing
PX = 0.5                          # picture elements per point
LONG = 0.7                        # a line this much of the sheet is a border, a match line or a grid line: it links nothing by itself
DRAWING_PT = 40.0                 # a drawing is at least this wide and high (a bubble, an underline and an arrow are none)
TITLE_FAR_PT = 220.0              # a title is never farther than this from its drawing
OVER_PT, UNDER_PT = 110.0, 60.0   # how far under, or over, its drawing a title is printed
SAME_PT = 3.0                     # one arrangement printed twice: the marks fall on each other within this
FRAME_SHARE = 0.045               # the border of a sheet lies within this much of its edge
WALL_PX = 15                      # two lines nearer than this are the two faces of a wall


# ══════════════════════════════════════════════════════════════════════════
# titles
# ══════════════════════════════════════════════════════════════════════════

_POINTS_AWAY = re.compile(r"\b(SEE|REFER|PER|SHOWN|NOTES?|DWGS?|DRAWINGS?|INDICATED|FOR|CALLED|ON|SHALL|WITH|AS|LIST|NOT)\b")
_PLAN = re.compile(r"\b(PLANS?|KEYPLAN|LAYOUTS?)\b")
#: words that say nothing about WHICH plan it is. Closed: any other word makes the title another plan's
_GENERIC = frozenset(("PLAN PLANS FLOOR FLOORS FLR FL LEVEL LEVELS FRAMING FRMG STRUCTURAL STRUCT PROPOSED CONCRETE TYPICAL TYP THE AND TO THRU "
                      "THROUGH SCALE NO SHEET ROOF CELLAR BASEMENT FOUNDATION BULKHEAD MAIN FIRST SECOND THIRD FOURTH FIFTH SIXTH SEVENTH EIGHTH "
                      "NINTH TENTH ELEVENTH TWELFTH").split())
#: words for HOW a floor is drawn, not which floor: two of these on one sheet are one floor drawn twice
_WAYS = frozenset(("TOP BOTTOM BOT UPPER LOWER BARS BAR REINFORCING REINFORCEMENT REINF REBAR REBARS MAT FORMWORK SLAB OUTLINE DIMENSION "
                   "DIMENSIONS DIMENSIONAL ADDED ADDITIONAL LAYOUT LAYOUTS COLUMN COLUMNS COL COLS CONC STEEL OVERALL GENERAL AT OF ARRANGEMENT").split())
#: words that say one floor is drawn in one of several ways
_ONE_WAY = re.compile(r"\b(TOP|BOTTOM|BOT|UPPER|LOWER)\b")
#: words by which a note says that the plan is not all of the floor: a match line, a continuation, a remainder, a symmetry, another hand
_SHEETS = r"(SHEETS?|SHTS?|DWGS?|DRAWINGS?|PLANS?|[A-Z]{1,3}-?\d{2,4})"
_CONTINUES = re.compile("|".join((
    r"\bMATCH[ \-]*(LINES?|LNS?)\b", r"(?<![A-Z0-9.])M\. ?L\.?(?![A-Z0-9])", r"\bMATCHES\b.*" + _SHEETS,
    r"\bCONT(INUED|INUATION|INUES|INUE|'?D|)\b.*\b" + _SHEETS, _SHEETS + r"\b.*\bCONTINU(ATION|ED|ES)\b", r"\bNEXT (SHEET|SHT|DWG|DRAWING)\b",
    r"\b(REST|REMAINDER|BALANCE|REMAINING|OTHER (HALF|SIDE|PART|WING|END))\b.*\b(FLOOR|PLAN|BUILDING|OPP|OPPOSITE|HAND|SEE|SIMILAR|SIM|" + _SHEETS[1:-1] + r")\b",
    r"\bSYMM(\.|ETR[A-Z]*)?(?![A-Z])", r"\bSYM\.? (ABOUT|ABT|@|AT)\b", r"\bOPP(OSITE|\.)? HAND\b", r"\bMIRROR(ED)?\b",
    r"\b(SHOWS|SHOWN|SHOWING)\b.*\b(HALF|PART|PORTION|WING|ONLY)\b", r"\b(HALF|PART|PORTION) OF (THE )?(FLOOR|PLAN|BUILDING)\b")))


def continues(phrases: Sequence[dict]) -> Optional[str]:
    """The words by which a sheet says that its plan goes on elsewhere, or None."""
    for p in phrases:
        t = re.sub(r"\s+", " ", p["text"].upper()).strip()
        if len(t.split()) <= 12 and _CONTINUES.search(t):
            return t[:60]
    return None


def _own_words(text: str) -> frozenset:
    """The words of a title that a plain floor plan's title does not have."""
    got = re.sub(r"[^A-Z0-9 ]", " ", re.sub(r"\b[A-Z]{1,3}-\d{1,4}(\.\d+)?\b", " ", text.upper())).split()
    return frozenset(w for w in got if w not in _GENERIC and not re.fullmatch(r"\d+(ST|ND|RD|TH)?", w))


def other_words(text: Any, levels: Sequence[str] = ()) -> List[str]:
    """The words of a title that say more than which floor it is and how it is drawn, as printed. One of them may mean a part of the floor
    (EAST WING, PART A, PHASE 1): the plan is then not shown to be all of it. A letter or a number left alone is one as well. The words of the names of `levels` are the
    floor's own."""
    names = {w for lv in levels for w in str(lv).split("_")}
    said = re.sub(r"\b[A-Z]{1,3}-\d{1,4}(\.\d+)?\b", " ", re.sub(r"\bSCALE\b.*$", " ", str(text or "").upper()))
    out = [w for w in _tokens(said) if w not in _GENERIC and w not in _WAYS and w not in names and not re.fullmatch(r"\d+(ST|ND|RD|TH)|\d+F", w)]
    level = {w for w in _tokens(said) if re.fullmatch(r"\d+", w)} if re.search(r"\b(FLOORS?|FLRS?|FL|LEVELS?)\W+\d|\d/F|\d\W+\d+(ST|ND|RD|TH)\b", said) else set()
    return list(dict.fromkeys(w for w in out if w not in level))


#: words that part a floor. Alone, or with a letter or a number, they name a piece of it, however small they are printed
_PIECE = re.compile(r"^(THE )?((NORTH|SOUTH|EAST|WEST|LEFT|RIGHT|FRONT|REAR|[NSEW])\.? (HALF|WING|SIDE|PART|PORTION|TOWER|BUILDING|BLDG)( ONLY)?"
                    r"|(AREA|PART|PHASE|SECTOR|ZONE|TOWER|BUILDING|BLDG|WING|SEGMENT|STAGE|PORTION|BLOCK)\.? ([A-Z]|\d{1,2}|ONE|TWO|ONLY)( ONLY)?"
                    r"|(TOWER|PODIUM|WING|HALF) ONLY|PARTIAL PLAN|PART PLAN|HALF PLAN)$")
_STREET = re.compile(r"\b(STREET|ST|AVENUE|AVE|ROAD|RD|BOULEVARD|BLVD|PLACE|PL|LANE|LN|DRIVE|DR|PARKWAY|PKWY|TERRACE|SIDEWALK|YARD|LOT|LOTS|ADJACENT|EXISTING|NEIGHBORING)\b")


def piece_words(phrases: Sequence[dict]) -> List[dict]:
    """The words on a sheet that name a piece of a floor and nothing else ("EAST HALF", "AREA A")."""
    return [p for p in phrases if _PIECE.match(" ".join(re.sub(r"[^A-Z0-9. ]", " ", p["text"].upper()).split()))]


def _stacks(flat: Sequence[dict]) -> List[List[int]]:
    """Lines of one text printed under each other in one size, on one left edge or one middle: indexes, from the top."""
    n = len(flat)
    boxes = np.array([p["box"] for p in flat], dtype=float).reshape(-1, 4)
    high = boxes[:, 3] - boxes[:, 1]
    under: Dict[int, int] = {}
    for i in range(n):
        x0, y0, x1, y1 = boxes[i]
        near = np.nonzero((boxes[:, 1] >= y1 - 0.3 * high[i]) & (boxes[:, 1] <= y1 + 1.3 * high[i]) & (np.abs(high - high[i]) <= 0.2 * high[i])
                          & ((np.abs(boxes[:, 0] - x0) <= high[i]) | (np.abs(boxes[:, 0] + boxes[:, 2] - x0 - x1) <= 2 * high[i])))[0]
        near = [int(j) for j in near if j != i]
        if near:
            under[i] = min(near, key=lambda j: boxes[j][1])
    out = []
    for i in range(n):
        if i not in under.values():
            run = [i]
            while run[-1] in under and under[run[-1]] not in run:
                run.append(under[run[-1]])
            if len(run) > 1:
                out.append(run)
    return out


def _tokens(text: str) -> List[str]:
    return re.sub(r"[^A-Z0-9 ]", " ", text.upper()).split()


def _run_of(part: Sequence[str], whole: Sequence[str]) -> bool:
    n = len(part)
    return 0 < n <= len(whole) and any(list(whole[i:i + n]) == list(part) for i in range(len(whole) - n + 1))


def headings(phrases: Sequence[dict], scale_boxes: Sequence[tuple], levels_of: Callable[[Any], tuple], levels: Sequence[str],
             title: Any, flat_lines: Sequence[tuple] = ()) -> List[dict]:
    """The titles of drawings printed on a sheet: {"text", "box", "role", "levels", "strong", "sure"}. role "name": the sheet's own name,
    all its floors and nothing more; "floor": one floor of a sheet of several; "again": the sheet's floors with other words, or words for a
    way of drawing them; "other": any other drawing. "strong": printed larger than the sheet's usual words, underlined, or with a scale of
    its own; "sure": one of the last two, or a plan by its words: it is a drawing's title whatever it says. `flat_lines`: the level strokes
    of the sheet, (y, x0, x1)."""
    hs = [min(p["box"][3] - p["box"][1], p["box"][2] - p["box"][0]) for p in phrases if len(p["text"]) > 1]
    if not hs:
        return []
    usual, out = median(hs), []
    flat = [p for p in phrases if p["dir"] == "ltr"]
    own = _own_words(str(title or ""))
    lines = np.array(flat_lines, dtype=float).reshape(-1, 3)
    # the sheet's name wrapped over lines of the title block
    whole, wrapped = _tokens(str(title or "")), set()
    block = set()                                                      # the lines of a text of three lines and more
    for run in _stacks(flat):
        block |= set(run) if len(run) >= 3 else set()
        for i in range(len(run)):
            for j in range(len(run), i + 1, -1):
                if _run_of([w for k in run[i:j] for w in _tokens(flat[k]["text"])], whole):
                    wrapped |= set(run[i:j])
                    break
    for i, p in enumerate(flat):
        t = re.sub(r"\s+", " ", re.sub(r"[^A-Z0-9&,./\- ]", " ", p["text"].upper())).strip()
        t = re.sub(r"^[A-Z]?\d{1,2} (?=(\d+(ST|ND|RD|TH)|[A-Z]{4,})\b)", "", t)          # the number of the drawing, in its bubble
        x0, y0, x1, y1 = p["box"]
        h = y1 - y0
        if not t or len(t.split()) > 9 or not re.search(r"[A-Z]{2}|\d/F", t):
            continue
        scaled = any(-h <= b[1] - y0 <= 3.5 * h and b[2] >= x0 - 6 * h and b[0] <= x1 + 6 * h for b in scale_boxes) \
            and not any(b[0] - 1 <= (x0 + x1) / 2 <= b[2] + 1 and b[1] - 1 <= (y0 + y1) / 2 <= b[3] + 1 for b in scale_boxes)
        ruled = len(lines) and ((lines[:, 0] >= y1 - 0.25 * h) & (lines[:, 0] <= y1 + 0.8 * h) & (lines[:, 1] <= x0 + 0.15 * (x1 - x0))
                                & (lines[:, 2] >= x1 - 0.15 * (x1 - x0)) & (lines[:, 2] - lines[:, 1] <= 1.6 * (x1 - x0) + 2 * h))
        # a line of its own, not a piece of a broken one
        ruled = len(lines) and any(not ((np.abs(lines[:, 0] - y) <= 0.4) & (np.arange(len(lines)) != j) & (lines[:, 1] <= b + 2 * (b - a))
                                        & (lines[:, 2] >= a - 2 * (b - a)) & ((lines[:, 1] > b) | (lines[:, 2] < a))).any()
                                   for j in np.nonzero(ruled)[0] for y, a, b in (lines[j],))
        plan = bool(_PLAN.search(t))
        if _POINTS_AWAY.search(t) and not (scaled and not re.search(r"\bNOTES?\b", t)):
            continue
        if not scaled and re.search(r"(?<!^)\b[A-Z]{1,3}-\d{3}\b", t):         # words that name another sheet point to it: they title nothing here
            continue
        strong = bool(scaled or ruled or h >= 1.15 * usual)
        named = tuple(levels_of(t) or levels_of(re.split(r"\s-\s", t)[0])) if plan or strong and len(t.split()) <= 5 and not re.search(r"['\"+]", p["text"]) else ()
        if i in wrapped and not named and not (plan and scaled):
            continue
        # the head of a block of text (notes, a list): lines of words follow right under it
        if not scaled and not plan and not named:
            if i in block:
                continue
            below = [q for q in flat if q is not p and abs(q["box"][0] - x0) <= 4 * h and 0 <= q["box"][1] - y1 <= 5 * h and len(q["text"].split()) >= 3]
            if len(below) >= 2:
                continue
        sure = bool(scaled or ruled and (h >= 1.15 * usual or named) or plan)
        if not (plan or named and set(named) <= set(levels) or strong and re.search(r"[A-Z]{3}", t)):
            continue
        # a line of a paragraph: small words with another line of them right over or under
        if not strong and any(q is not p and abs(q["box"][0] - x0) <= 2 * h and 0 < min(abs(q["box"][1] - y1), abs(y0 - q["box"][3])) + 0.01 <= h
                              for q in flat):
            continue
        extra = _own_words(t)
        if i in wrapped and not scaled and set(named) != set(levels):
            continue
        if (named or plan) and (not named or set(named) == set(levels)) and (not extra or extra == own):
            role = "name"
        elif named and set(named) < set(levels) and (not extra or extra <= own | _WAYS):
            role = "floor"
        elif named and set(named) == set(levels) or not named and extra and extra <= _WAYS | own and not re.search(r"\bPART\b|\bLAYOUT", t):
            role = "again"
        else:
            role = "other"
        out.append({"text": t, "box": p["box"], "role": role, "levels": named, "strong": strong, "scaled": bool(scaled), "extra": extra, "sure": sure})
    return out


# ══════════════════════════════════════════════════════════════════════════
# the drawings
# ══════════════════════════════════════════════════════════════════════════

class Drawings:
    """The ink of a sheet, parted by white space."""

    def __init__(self, page, on: Sequence[Tuple[float, float, float]] = ()):
        """`on`: columns as (x, y, reach); a line across the sheet that runs through one is a grid or beam line, and links."""
        from PIL import Image, ImageDraw
        from scipy import ndimage
        W, H = page.width, page.height
        img = Image.new("1", (int(W * PX) + 2, int(H * PX) + 2), 0)
        pen = ImageDraw.Draw(img)
        pts = np.array(on, dtype=float).reshape(-1, 3)
        for d in page.drawings:
            if d.get("width") is None and SC._lum(d.get("fill_colour", d.get("colour"))) >= 250.0:
                continue
            for it in d["items"]:
                run = [it[1], it[-1]] if it[0] == "l" else list(it[1:])
                (x1, y1), (x2, y2) = run[0], run[-1]
                if max(abs(x1 - x2) / W, abs(y1 - y2) / H) >= LONG:
                    n = math.hypot(x2 - x1, y2 - y1)
                    if not len(pts) or not (np.abs((x2 - x1) * (pts[:, 1] - y1) - (y2 - y1) * (pts[:, 0] - x1)) / n <= pts[:, 2]).any():
                        continue
                pen.line([(x * PX, y * PX) for x, y in run], fill=1)
        r = max(int(round(LINK_PT * PX / 2)), 1)
        grown = ndimage.binary_dilation(np.asarray(img, dtype=bool), np.ones((2 * r + 1,) * 2, dtype=bool))
        self.lab, n = ndimage.label(grown, np.ones((3, 3)))
        self.box = {i: ((s[1].start + r) / PX, (s[0].start + r) / PX, (s[1].stop - r) / PX, (s[0].stop - r) / PX)
                    for i, s in enumerate(ndimage.find_objects(self.lab), 1) if s}

    def at(self, x: float, y: float) -> int:
        """The drawing a point stands in; 0 when no ink is near it."""
        i, j = min(max(int(y * PX), 0), self.lab.shape[0] - 1), min(max(int(x * PX), 0), self.lab.shape[1] - 1)
        if self.lab[i, j]:
            return int(self.lab[i, j])
        near = self.lab[max(i - 8, 0):i + 9, max(j - 8, 0):j + 9]
        got = near[near > 0]
        return int(np.bincount(got).argmax()) if len(got) else 0

    def of(self, box) -> int:
        """The drawing a thing with this box stands in: what its own ink is linked to."""
        x0, y0, x1, y1 = (int(v * PX) for v in box)
        got = self.lab[max(y0, 0):y1 + 2, max(x0, 0):x1 + 2]
        got = got[got > 0]
        return int(np.bincount(got).argmax()) if len(got) else self.at((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)

    def is_drawing(self, k: int) -> bool:
        b = self.box.get(k)
        return bool(b) and min(b[2] - b[0], b[3] - b[1]) >= DRAWING_PT

    def ring(self, k: int) -> bool:
        """It keeps to the sides of its own box and leaves the middle empty."""
        x0, y0, x1, y1 = (int(v * PX) for v in self.box[k])
        w, h = max((x1 - x0) // 8, 1), max((y1 - y0) // 8, 1)
        return not (self.lab[y0 + h:y1 - h, x0 + w:x1 - w] == k).any()

    def titled(self, box, holding: Set[int] = frozenset()) -> int:
        """The drawing a title is printed with: the nearest one right over it, else the nearest under; 0 when there is none."""
        x0, y0, x1, y1 = box
        best = None
        for k, b in self.box.items():
            if not (self.is_drawing(k) or k in holding) or min(x1, b[2]) - max(x0, b[0]) <= 0:
                continue
            col = self.lab[:, max(int(x0 * PX), 0):int(x1 * PX) + 1] == k
            rows = np.nonzero(col.any(axis=1))[0] / PX
            if not len(rows):
                continue
            up, down = rows[rows <= (y0 + y1) / 2], rows[rows > (y0 + y1) / 2]
            for gap, most, side in ((y0 - up.max() if len(up) else 1e9, OVER_PT, 0), (down.min() - y1 if len(down) else 1e9, UNDER_PT, 1)):
                if gap <= most and (best is None or (side, gap) < best[:2]):
                    best = (side, max(gap, 0.0), k)
        return best[2] if best else 0


# ══════════════════════════════════════════════════════════════════════════
# the slabs: what holds one plan together
# ══════════════════════════════════════════════════════════════════════════

class Slabs:
    """The solid parts of a sheet. White paper is the default: a space the lines enclose is a slab only when it is SHOWN to be one, by columns
    that stand in it or on its edge. The space round whole drawings, inside a frame or a dividing line or in an open court, is paper, and so is
    every space that only the sheet's own border and the lines that divide it bound, whatever its share of the sheet; a space with no column at
    it joins nothing. A line, a leader, a dimension or a ring never joins two parts."""

    def __init__(self, pieces: Sequence[Sequence[tuple]], width: float, height: float, columns: Sequence[tuple], titles: Sequence[tuple] = (),
                 heads: Sequence[tuple] = (), kept: Optional[list] = None):
        """`pieces`: the sheet's strokes as points. `columns`: their boxes. `titles`: the boxes of printed titles; a space with one in it
        is the paper round a drawing, not a slab. `heads`: the boxes of any other words printed large."""
        from PIL import Image, ImageDraw
        from scipy import ndimage
        self.w, self.h = width, height
        at = np.array([((b[0] + b[2]) / 2, (b[1] + b[3]) / 2) for b in columns], dtype=float).reshape(-1, 2)
        img = Image.new("1", (int(width) + 2, int(height) + 2), 0)
        pen = ImageDraw.Draw(img)
        straight, self.grid, self.edges = [], [], []
        for pts in pieces:
            if len(pts) == 2:
                straight.append((*pts[0], *pts[1]))
            else:
                pen.line([(x, y) for x, y in pts], fill=1, width=1)
                self.edges += [(*p, *q) for p, q in zip(pts, pts[1:])]
        straight = np.array(straight, dtype=float).reshape(-1, 4)
        if kept is None or not kept:
            kept = [] if kept is None else kept
            kept.append((_through(straight, at), _passes(straight, [p for p in pieces if len(p) > 2]), _sides(straight)))
        for (s, through), over, side in zip(*kept[0]):
            if through and not side:                                   # the edge of a slab may run through the middles of its columns
                self.grid.append(tuple(s))
            elif not over:
                pen.line([(s[0], s[1]), (s[2], s[3])], fill=1, width=1)
                self.edges.append(tuple(s))
        for b in columns:
            pen.rectangle(b, fill=1)
        ink = ndimage.binary_dilation(np.asarray(img, dtype=bool), np.ones((3, 3), dtype=bool))
        self.lab, self.box = np.zeros(ink.shape, dtype=np.int32), {}
        self.lone: List[Set[int]] = []                                 # the columns that stand free in one slab, slab by slab
        self.touch: List[Set[int]] = []                                # the columns in or at the edge of one slab
        self.held: List[Tuple[Set[int], Set[int]]] = []                # both, for each slab
        self.boxes = [tuple(b) for b in columns]
        self.near: List[Dict[int, float]] = [{} for _ in columns]      # round each column: the spaces right at it, by their share of its outline
        self.paper: Set[int] = set()                                   # the spaces that are paper
        self.round: Set[int] = set()                                   # those that go round a drawing with columns of its own
        self.dividers = _dividers(np.array([e for e in self.edges + self.grid if math.dist(e[:2], e[2:]) > 1.0], dtype=float).reshape(-1, 4), width, height)
        faces, n = ndimage.label(~ink)
        if n:
            self._parts(ink, faces, n, columns, titles, heads, ndimage)

    def _bays(self, faces, out) -> Set[int]:
        """The spaces shown to be bays of one slab: two of its outer edges, paper on their other side, run along them as one line each, from
        the first bay to the last. Lines drawn from one plan's edge to the next one's, a dimension's, stop at both."""
        H, W = faces.shape
        runs = []
        for x0, y0, x1, y1 in _carried(self.edges):
            n = math.hypot(x1 - x0, y1 - y0)
            if n < 2 * DRAWING_PT:
                continue
            at = np.arange(4.0, n - 4.0, 4.0)
            ux, uy = (x1 - x0) / n, (y1 - y0) / n
            beside = []
            for off in (4.0, -4.0):
                xs, ys = np.rint(x0 + at * ux - off * uy).astype(int), np.rint(y0 + at * uy + off * ux).astype(int)
                ok = (xs >= 0) & (ys >= 0) & (xs < W) & (ys < H)
                got = faces[ys[ok], xs[ok]]
                beside.append(got[got > 0])
            for a, b in (beside, beside[::-1]):
                own = set(np.unique(a[~out[a]]).tolist())
                if len(own) >= 3 and len(b) and out[b].mean() >= 0.8 and out[a].mean() <= 0.2:
                    runs.append((own, (x0 + x1) / 2, (y0 + y1) / 2, ux, uy))
        bays: Set[int] = set()
        for k, (own, x, y, ux, uy) in enumerate(runs):
            for own2, x2, y2, _u, _v in runs[k + 1:]:
                if len(own & own2) >= 3 and abs((x2 - x) * uy - (y2 - y) * ux) >= DRAWING_PT:
                    bays |= own & own2
        return bays

    def _parts(self, ink, faces, n, columns, titles, heads, ndimage) -> None:
        H, W = ink.shape
        at = [((b[0] + b[2]) / 2, (b[1] + b[3]) / 2) for b in columns]
        slices = ndimage.find_objects(faces)
        out = np.zeros(n + 1, dtype=bool)                              # the faces that are paper, not slab
        for edge in (faces[0], faces[-1], faces[:, 0], faces[:, -1]):
            out[np.unique(edge)] = True
        near = FRAME_SHARE * min(H, W)
        for i, (y, x) in enumerate(slices, 1):
            # a space as high or as wide as the sheet is bounded by the sheet's own border and the lines that divide it
            if (y.stop - y.start) * (x.stop - x.start) >= 0.7 * H * W or y.start <= near and y.stop >= H - near or x.start <= near and x.stop >= W - near:
                out[i] = True
            elif self._ruled_off(x.start, y.start, x.stop, y.stop):
                out[i] = True

        def under(b) -> int:
            got = faces[max(int(b[1]), 0):int(b[3]) + 1, max(int(b[0]), 0):int(b[2]) + 1]
            got = got[got > 0]
            return int(np.bincount(got).argmax()) if len(got) else 0
        for b in titles:
            out[under(b)] = True
        out[0] = False
        # what each space holds: columns on their own in it, columns at its edge, and whole drawings with columns of their own
        ring = [(max(int(b[0]) - 4, 0), max(int(b[1]) - 4, 0), int(b[2]) + 6, int(b[3]) + 6) for b in columns]
        at_face = [set(np.unique(faces[y0:y1, x0:x1]).tolist()) - {0} for x0, y0, x1, y1 in ring]
        mid = [(min(max(int((b[1] + b[3]) / 2), 0), H - 1), min(max(int((b[0] + b[2]) / 2), 0), W - 1)) for b in columns]
        lone: Dict[int, Set[int]] = {}
        touch: Dict[int, Set[int]] = {}
        own_of: Dict[int, Set[int]] = {}                               # a space -> its own columns, not those of whole drawings in it
        court: Dict[int, tuple] = {}                                   # a space with columns in it -> (those of whole drawings in it, those at its rim)
        inner: Dict[int, int] = {}                                     # a space closed in on all sides -> the space it lies in
        size = lambda i: (slices[i - 1][0].stop - slices[i - 1][0].start) * (slices[i - 1][1].stop - slices[i - 1][1].start)       # noqa: E731
        for i, (y, x) in enumerate(slices, 1):
            here = {c for c, f in enumerate(at_face) if i in f}
            inside = [c for c, (p, q) in enumerate(mid) if y.start < p < y.stop and x.start < q < x.stop]
            if not here and not inside:
                continue
            if min(y.stop - y.start, x.stop - x.start) < DRAWING_PT or not inside:
                touch[i] = here
                continue
            comp, _m = ndimage.label(faces[y, x] != i, np.ones((3, 3)))
            rim = set(np.unique(np.concatenate([comp[0], comp[-1], comp[:, 0], comp[:, -1]])).tolist())
            by: Dict[int, List[int]] = {}
            for c in inside:
                by.setdefault(int(comp[mid[c][0] - y.start, mid[c][1] - x.start]), []).append(c)
            free: Set[int] = set()
            whole = []
            objs = ndimage.find_objects(comp)
            for k, cs in by.items():
                if not k or k in rim:
                    continue
                v, u = objs[k - 1]
                part = faces[y, x][v, u][comp[v, u] == k]
                held = set(np.unique(part).tolist()) - {0, i}
                for f in held:
                    if f not in inner or size(i) < size(inner[f]):     # the nearest space round it
                        inner[f] = i
                own = held & {f for c in cs for f in at_face[c]}
                if own and len(cs) >= 2 and min(v.stop - v.start, u.stop - u.start) >= DRAWING_PT:
                    whole.append(cs)
                else:
                    free |= set(cs)
            edge = here - {c for cs in whole for c in cs} - free
            if whole and not free and not edge and (len(whole) > 1 or len(whole[0]) < len(columns)):
                out[i] = True                                          # it goes round whole drawings and holds no column itself
                continue
            if whole:
                self.round.add(i)
            # round one group that is every column of the sheet, slab or paper alike, nothing is added across it
            lone[i], touch[i], own_of[i] = free, free | edge | {c for cs in whole for c in cs}, free | edge
            if free or whole and (len(whole) > 1 or len(whole[0]) < len(columns)):
                court[i] = ([c for cs in whole for c in cs], edge)
        # a space closed in by a slab that has columns of its own is a court of it, not a part of it, unless what stands in it is SHOWN to be of the
        # same plan: half of its columns and more stand on the crossings of lines that columns outside it stand on. The columns on its rim are the slab's
        for i, (drawn, edge) in court.items():
            g, inside = inner.get(i, 0), lone[i] | set(drawn)
            rest = [c for c in range(len(columns)) if c not in inside]
            if not g or not own_of.get(g, set()) - inside or not rest or any(g not in at_face[c] for c in edge):
                continue
            # paper is no slab, and turns nothing into its court; nor is the space with most of the columns a court of the few round it
            if out[g] or 2 * len(inside) >= len(columns):
                continue
            here = lambda c, k: any(abs(at[c][k] - at[q][k]) <= 3.0 for q in rest)                  # noqa: E731
            if 2 * sum(here(c, 0) and here(c, 1) for c in inside) < len(inside):
                out[i] = True
                del lone[i], touch[i]
        # a space right inside a slab, with words printed large in it, is a court or a frame with another drawing in it
        for b in heads:
            f = under(b)
            if lone.get(inner.get(f, 0)) and not out[f]:
                out[f] = True
        wide = np.unique(faces[_opened(faces > 0, WALL_PX)])
        thin = np.ones(n + 1, dtype=bool)                              # what lies between the two lines of a wall holds like the lines do
        thin[wide] = thin[0] = False
        slab = np.zeros(n + 1, dtype=bool)
        for i in range(1, n + 1):
            slab[i] = not out[i] and (thin[i] or bool(touch.get(i)))
        for i in self._bays(faces, out):                               # an empty bay of one slab
            slab[i] = True
        lab, _m = ndimage.label(_opened(ink | slab[faces]))
        # a space with no column at it that lies against one part only is that part's: no column is added by it
        for _ in range(3):
            more = False
            for i, (y, x) in enumerate(slices, 1):
                if slab[i] or out[i]:
                    continue
                y0, y1, x0, x1 = max(y.start - 6, 0), y.stop + 6, max(x.start - 6, 0), x.stop + 6
                own = faces[y0:y1, x0:x1] == i
                by_it = np.unique(lab[y0:y1, x0:x1][ndimage.binary_dilation(own, np.ones((3, 3)), iterations=5)])
                by_it = by_it[by_it > 0]
                if len(by_it) == 1:
                    lab[y0:y1, x0:x1][own] = by_it[0]
                    slab[i] = more = True
            if not more:
                break
        self.lab = lab
        self.box = {i: (s[1].start, s[0].start, s[1].stop, s[0].stop) for i, s in enumerate(ndimage.find_objects(lab), 1) if s}
        self.lone = [v for i, v in lone.items() if slab[i] and v]
        self.touch = [v for i, v in touch.items() if slab[i] and v]
        self.held = [(lone[i], v) for i, v in touch.items() if slab[i] and lone.get(i)]
        self.paper = set(np.flatnonzero(out).tolist())
        for c, b in enumerate(columns):
            x0, y0, x1, y1 = max(int(b[0]) - 3, 0), max(int(b[1]) - 3, 0), min(int(b[2]) + 4, W - 1), min(int(b[3]) + 4, H - 1)
            if x1 > x0 and y1 > y0:
                line = np.concatenate([faces[y0, x0:x1 + 1], faces[y1, x0:x1 + 1], faces[y0:y1 + 1, x0], faces[y0:y1 + 1, x1]])
                got, k = np.unique(line[line > 0], return_counts=True)
                self.near[c] = dict(zip(got.tolist(), (k / max(k.sum(), 1)).tolist()))

    def _ruled_off(self, x0: float, y0: float, x1: float, y1: float) -> bool:
        """All four sides of a space lie on the sheet's border or on lines that divide the sheet."""
        for i, at, lo, hi in ((0, x0, y0, y1), (0, x1, y0, y1), (1, y0, x0, x1), (1, y1, x0, x1)):
            got = 0.0
            for j, v, a, b in self.dividers:
                if j == i and abs(v - at) <= 5.0:
                    got = max(got, min(b, hi) - max(a, lo))
            if got < 0.6 * (hi - lo):
                return False
        return True

    def shown_one(self, a: Sequence[int], b: Sequence[int]) -> bool:
        """One slab has columns of both groups, those of one standing free in it and those of the other too, or on its edge: it is under both."""
        a, b = set(a), set(b)
        return any(free & a and v & b or free & b and v & a for free, v in self.held)

    def by_themselves(self, at: Sequence[int], marks: Sequence[str] = ()) -> List[int]:
        """Of the columns in one slab, those that nothing shows to stand in it. That a space closed by lines lies at a slab shows nothing: it
        may be the open corner of the plan, a yard or a court with a detail in it. A column on its rim proves nothing about what stands in it,
        and two things in one such space do not prove each other. A space that goes round a drawing is the one where they stand as far as they
        stand free in it, as in a slab round a court, and not at it, as in a yard round a building. A column is shown
          by the slab       it stands in the space, or at the edge of the space, where more than half of the columns stand
          by the frame      two spaces and more, the main one aside, meet at it, and none goes most of the way round it: beams run into it. What only leans on the
                            rim of a space has that space on three sides
          by the lines      it stands on the crossing of the lines of two others, across and down, that do not stand in its own space; or a row
                            of its own space does, each of it on the line of another outside
          by its bay        two others that are shown stand free in the same space
          by its mark       the mark stands nowhere else among several that all do so: a set that names its columns one by one"""
        n = Counter(marks)
        out: List[int] = []
        for k, many in Counter(at).items():
            ids = [i for i, q in enumerate(at) if q == k]
            if k <= 0 or many < 2:
                continue
            of: Dict[int, int] = Counter(f for i in ids for f, v in self.near[i].items() if v >= (0.9 if f in self.round else 0.42) and f not in self.paper)
            main = max(of, key=lambda f: (of[f], -f)) if of else 0
            if 2 * of.get(main, 0) <= many or of[main] < 2:
                main = 0
            home = {i: max(self.near[i], key=lambda f: self.near[i][f]) if self.near[i] else 0 for i in ids}

            def framed(i) -> bool:
                return sum(v >= 0.15 and f not in self.paper and f != main for f, v in self.near[i].items()) >= 2 and max(self.near[i].values()) <= 0.6
            shown = {i for i in ids if main and self.near[i].get(main, 0.0) >= 0.5 or framed(i) or n and n[marks[i]] == 1}
            # in line with one that stands elsewhere, each way
            by = {i: [any(self._in_line(i, j, ax) for j in ids if j != i and (j in shown or home[j] != home[i])) for ax in (0, 1)] for i in ids}
            lined = {i for i in ids if all(by[i]) or
                     any(by[i][ax] and any(j != i and by[j][ax] and self._in_line(i, j, 1 - ax) for j in ids) for ax in (0, 1))}
            # in the corner of the slab two of its four sides face it: with one of those on another's line that is a column of it
            # (the beams that run into it take their part of those two)
            faces = lambda i: self.near[i].get(main, 0.0) >= (0.3 if all(f == main or f in self.paper or f in self.round for f in self.near[i]) else 0.42)         # noqa: E731
            lined |= {i for i in ids if main and faces(i) and any(self._in_line(i, j, ax) for j in shown - {i} for ax in (0, 1))}
            shown |= lined
            # a space in which two shown ones stand free is a bay of the slab: a column on the rim of a yard or of a court has one side to it, or two
            bays = {f for f, v in Counter(f for i in shown for f, v in self.near[i].items() if v >= 0.75).items() if v >= 2} - self.paper - self.round
            shown |= {i for i in ids if any(self.near[i].get(f, 0.0) >= 0.5 for f in bays)}
            out += [i for i in ids if i not in shown]
        return sorted(out)

    def _in_line(self, i: int, j: int, ax: int) -> bool:
        """Two columns stand on one line: their middles, or the same faces of both; or the face that one at an edge turns to it and the
        middle of the other: the edge runs on along the line."""
        a, b = self.boxes[i], self.boxes[j]
        if self.near[i] and max(self.near[i].values()) <= 0.6 and min(abs(a[ax] - (b[ax] + b[ax + 2]) / 2), abs(a[ax + 2] - (b[ax] + b[ax + 2]) / 2)) <= 0.6:
            return True
        return abs(a[ax] + a[ax + 2] - b[ax] - b[ax + 2]) <= 2.0 or abs(a[ax] - b[ax]) <= 0.6 or abs(a[ax + 2] - b[ax + 2]) <= 0.6

    def large(self, k: int, boxes: Sequence[tuple]) -> bool:
        """More than a column and what touches it."""
        b = self.box.get(k)
        most = max(max(q[2] - q[0], q[3] - q[1]) for q in boxes) if len(boxes) else 0.0
        return bool(b) and min(b[2] - b[0], b[3] - b[1]) >= max(DRAWING_PT, 2.5 * most)

    def at(self, x: float, y: float) -> int:
        return self.of((x - 4, y - 4, x + 4, y + 4))

    def of(self, box) -> int:
        """The part a thing with this box stands in, 0 when it stands in none."""
        x0, y0, x1, y1 = (int(v) for v in box)
        got = self.lab[max(y0, 0):y1 + 1, max(x0, 0):x1 + 1]
        got = got[got > 0]
        return int(np.bincount(got).argmax()) if len(got) else 0


def _dividers(seg: np.ndarray, width: float, height: float) -> List[Tuple[int, float, float, float]]:
    """The lines that divide the sheet itself, [(0 upright or 1 level, where, from, to)]: its border, and every level or upright line that runs from
    one of them to another. A slab's edge, a beam or a grid line ends at a line of the drawing."""
    out = [(0, 0.0, 0.0, height), (0, width, 0.0, height), (1, 0.0, 0.0, width), (1, height, 0.0, width)]
    if not len(seg):
        return out
    todo = []
    for i, across, along in ((0, width, height), (1, height, width)):
        j = 1 - i
        on = seg[(np.abs(seg[:, i] - seg[:, i + 2]) <= 0.7) & (np.abs(seg[:, j] - seg[:, j + 2]) >= 12.0)]
        rows: Dict[int, List[tuple]] = {}
        for q in on:
            rows.setdefault(int(round(q[i])), []).append((min(q[j], q[j + 2]), max(q[j], q[j + 2]), float(q[i])))
        for v, spans in rows.items():                                  # pieces laid end to end are one line
            spans = sorted(spans + [p for d in (-1, 1) for p in rows.get(v + d, []) if abs(p[2] - v) <= 0.8])
            lo, hi, at = spans[0]
            for a, b, _w in spans[1:] + [(1e9, 1e9, 0.0)]:
                if a <= hi + 1.0:
                    hi = max(hi, b)
                    continue
                if hi - lo >= 0.12 * along:
                    if hi - lo >= 0.5 * along and min(at, across - at) <= FRAME_SHARE * min(width, height):
                        out.append((i, at, lo, hi))
                    else:
                        todo.append((i, at, lo, hi))
                lo, hi = a, b
    for _ in range(6):
        more = []
        for i, at, lo, hi in todo:
            meets = [v for j, v, a, b in out if j != i and a - 3.0 <= at <= b + 3.0]
            if all(any(abs(v - e) <= 3.0 for v in meets) for e in (lo, hi)) or \
                    sum(lo - 3.0 <= v <= hi + 3.0 and min(v - lo, hi - v) <= 15.0 for v in meets) >= 2:
                more.append((i, at, lo, hi))
        if not more:
            break
        out += more
        todo = [q for q in todo if q not in more]
    return out


def _opened(mask: np.ndarray, n: int = 7) -> np.ndarray:
    """The mask without what is thinner than n: the places a square of n by n fits in, grown back by it. By sums, so that a sheet takes
    a tenth of a second."""
    def full(m, need):
        s = np.zeros((m.shape[0] + 1, m.shape[1] + 1), dtype=np.int32)
        s[1:, 1:] = m.cumsum(axis=0, dtype=np.int32).cumsum(axis=1, dtype=np.int32)
        return s[n:, n:] - s[:-n, n:] - s[n:, :-n] + s[:-n, :-n] >= need
    if min(mask.shape) < n:
        return np.zeros_like(mask)
    kept = full(mask, n * n)                                           # corner of each square that fits
    return full(np.pad(kept, n - 1), 1)


def _passes(seg: np.ndarray, bent: Sequence[Sequence[tuple]], least: float = 60.0, free: float = 6.0) -> List[bool]:
    """Each straight stroke, and whether it is long and hangs free at both its ends: a dimension, a section or a grid line that passes over
    the drawing. The edge of a slab ends at another edge."""
    out = [False] * len(seg)
    if not len(seg):
        return out
    n = np.hypot(seg[:, 2] - seg[:, 0], seg[:, 3] - seg[:, 1])
    more = [(*a, *b) for p in bent for a, b in zip(p, p[1:])]
    every = np.concatenate([seg, np.array(more, dtype=float).reshape(-1, 4)])
    lo, hi, whole = np.minimum(every[:, :2], every[:, 2:]), np.maximum(every[:, :2], every[:, 2:]), every
    r = 1.5 * free + 3.0
    for i in np.nonzero(n >= least)[0]:
        x, y = seg[i, 0], seg[i, 1]
        near = np.zeros(len(whole), dtype=bool)
        for px, py in (seg[i, :2], seg[i, 2:]):                        # what meets an end lies at it
            near |= (lo[:, 0] <= px + r) & (hi[:, 0] >= px - r) & (lo[:, 1] <= py + r) & (hi[:, 1] >= py - r)
        ids = np.nonzero(near)[0]
        every = whole[ids]
        u = (seg[i, 2:] - seg[i, :2]) / n[i]
        # the other strokes, along this one and across it
        a, b = ((every[:, k] - x) * u[0] + (every[:, k + 1] - y) * u[1] for k in (0, 2))
        c, d = ((every[:, k + 1] - y) * u[0] - (every[:, k] - x) * u[1] for k in (0, 2))
        ends = []
        for t in (0.0, n[i]):
            meets = (np.minimum(c, d) <= 1.5) & (np.maximum(c, d) >= -1.5) & (np.minimum(a, b) <= t + free) & (np.maximum(a, b) >= t - free)
            steep = np.abs(d - c) > 1e-6
            at = np.where(steep, a + (b - a) * np.clip(-c / np.where(steep, d - c, 1.0), 0.0, 1.0), np.clip(t, np.minimum(a, b), np.maximum(a, b)))
            meets &= np.abs(at - t) <= free
            meets[ids == i] = False
            ends.append(bool(meets.any()))
        out[i] = not any(ends)
    return out


def _sides(seg: np.ndarray, tol: float = 1.0) -> List[bool]:
    """Each straight stroke, and whether another stroke of another direction ends where it ends, at both its ends: the side of a closed
    figure. A grid line runs on past the drawing and a beam line stops in the middle of an edge."""
    out = [False] * len(seg)
    if not len(seg):
        return out
    d = seg[:, 2:] - seg[:, :2]
    n = np.maximum(np.hypot(d[:, 0], d[:, 1]), 1e-6)
    ends = np.concatenate([seg[:, :2], seg[:, 2:]])
    who = np.tile(np.arange(len(seg)), 2)
    for i in np.nonzero(n >= DRAWING_PT)[0]:
        across = np.abs(d[who, 0] * d[i, 1] - d[who, 1] * d[i, 0]) / (n[who] * n[i]) > 0.2
        long_ = n[who] >= DRAWING_PT
        out[i] = all(((np.hypot(ends[:, 0] - x, ends[:, 1] - y) <= tol) & across & long_).any() for x, y in (seg[i, :2], seg[i, 2:]))
    return out


def _carried(edges: Sequence[tuple], tol: float = 1.0) -> List[tuple]:
    """The lines, each drawn in one stroke or in pieces laid end to end. Two pieces are one line where they meet in one direction and no
    other line ends at the same place: at the corner of a figure a line that goes on is another line."""
    ends: Dict[tuple, List[Tuple[int, int]]] = {}
    cell = lambda p: (int(round(p[0] / (2 * tol))), int(round(p[1] / (2 * tol))))                   # noqa: E731
    pts = [((e[0], e[1]), (e[2], e[3])) for e in edges]
    for i, pq in enumerate(pts):
        if math.dist(*pq) > 2 * tol:
            for j in (0, 1):
                ends.setdefault(cell(pq[j]), []).append((i, j))
    away = lambda i, j: math.atan2(pts[i][1 - j][1] - pts[i][j][1], pts[i][1 - j][0] - pts[i][j][0])     # noqa: E731
    on: Dict[Tuple[int, int], Tuple[int, int]] = {}
    for i, pq in enumerate(pts):
        for j in (0, 1):
            cx, cy = cell(pq[j])
            at = {(k, m) for u in (-1, 0, 1) for v in (-1, 0, 1) for k, m in ends.get((cx + u, cy + v), ()) if math.dist(pts[k][m], pq[j]) <= tol}
            other = [q for q in at if q != (i, j)]
            if (i, j) in at and len(other) == 1 and other[0][0] != i and abs(abs((away(i, j) - away(*other[0])) % (2 * math.pi)) - math.pi) <= 0.01:
                on[(i, j)] = other[0]
    out, seen = [], set()
    for i, pq in enumerate(pts):
        if i in seen:
            continue
        seen.add(i)
        far = []
        for j in (0, 1):
            k = (i, j)
            while k in on and on[k][0] not in seen:
                k = (on[k][0], 1 - on[k][1])
                seen.add(k[0])
            far.append(pts[k[0]][k[1]])
        out.append((*far[0], *far[1]))
    return out


def _through(seg: np.ndarray, at: np.ndarray, tol: float = 2.5) -> List[Tuple[tuple, bool]]:
    """Each straight stroke, and whether it is a line of the grid: the line it is a piece of runs through the middles of two or more
    columns, or it runs from the same line to the same line as one that does, beside it: a line of the same set, whatever stands on it."""
    if not len(seg):
        return []
    d = seg[:, 2:] - seg[:, :2]
    n = np.maximum(np.hypot(d[:, 0], d[:, 1]), 1e-6)
    ang = np.degrees(np.arctan2(d[:, 1], d[:, 0])) % 180.0
    off = (seg[:, 0] * d[:, 1] - seg[:, 1] * d[:, 0]) / n
    hit = np.zeros(len(seg), dtype=bool)
    if len(at) > 1:
        for i in np.nonzero(n >= 12.0)[0]:
            c = np.abs((at[:, 0] * d[i, 1] - at[:, 1] * d[i, 0]) / n[i] - off[i])
            on = c <= tol
            if on.sum() < 2:
                continue
            # a short stroke in line with columns by chance is no grid line: it, with the strokes in line with it, has to reach them
            t = ((at[on] - seg[i, :2]) * d[i]).sum(1) / n[i]
            if ((t >= -tol) & (t <= n[i] + tol)).sum() >= 2:
                hit[i] = True
    # the strokes that carry on a line already found
    found = np.nonzero(hit)[0]
    for i in np.nonzero(~hit & (n >= 12.0))[0] if len(found) else ():
        q = found[np.abs((ang[found] - ang[i] + 90.0) % 180.0 - 90.0) <= 0.6]
        if len(q):
            m = seg[i, :2] / 2 + seg[i, 2:] / 2
            if (np.abs((m[0] - seg[q, 0]) * d[q, 1] - (m[1] - seg[q, 1]) * d[q, 0]) / n[q] <= 1.5).any():
                hit[i] = True
    found = np.nonzero(hit & (n >= DRAWING_PT))[0]
    for i in np.nonzero(~hit & (n >= DRAWING_PT))[0] if len(found) else ():
        q = found[(np.abs((ang[found] - ang[i] + 90.0) % 180.0 - 90.0) <= 0.3) & (np.abs(n[found] - n[i]) <= 1.5)]
        m = (seg[q, :2] + seg[q, 2:] - seg[i, :2] - seg[i, 2:]) / 2
        hit[i] = bool((np.abs((m * d[i]).sum(1)) / n[i] <= 1.5).any())
    return [(tuple(s), bool(h)) for s, h in zip(seg, hit)]


def grid_labels(rounds: Sequence[Tuple[float, float, float]], words: Sequence[Tuple[str, Tuple[float, float]]], seg: np.ndarray
                ) -> Dict[tuple, List[float]]:
    """The labels of the grid lines: {(direction in tens of degrees, label): where its lines run, across that direction}. A label stands
    alone in a circle with a line running out of it."""
    out: Dict[tuple, List[float]] = {}
    if not len(seg):
        return out
    d = seg[:, 2:] - seg[:, :2]
    n = np.maximum(np.hypot(d[:, 0], d[:, 1]), 1e-6)
    for cx, cy, r in rounds:
        inside = [t for t, c in words if math.dist(c, (cx, cy)) <= r]
        if len(inside) != 1 or not re.fullmatch(r"[A-Z]{1,2}(\.?\d)?'?|\d{1,2}(\.\d)?'?|[A-Z]\.\d", inside[0].upper().strip()):
            continue
        for e in (0, 1):
            q = seg[:, 2 * e:2 * e + 2]
            ok = (np.abs(np.hypot(q[:, 0] - cx, q[:, 1] - cy) - r) <= 2.0) & (n >= 1.5 * r) & \
                (np.abs(d[:, 0] * (cy - seg[:, 1]) - d[:, 1] * (cx - seg[:, 0])) / n <= 2.0)
            for i in np.nonzero(ok)[0]:
                a = math.degrees(math.atan2(d[i, 1], d[i, 0])) % 180.0
                key = (int(round(a / 10.0)) % 18, inside[0].upper().strip())
                th = math.radians(key[0] * 10.0)
                at = cy * math.cos(th) - cx * math.sin(th)
                if all(abs(at - v) > 6.0 for v in out.setdefault(key, [])):
                    out[key].append(float(at))
    return out


# ══════════════════════════════════════════════════════════════════════════
# one arrangement twice
# ══════════════════════════════════════════════════════════════════════════

def copy_of(points: Sequence[Tuple[float, float]], marks: Sequence[str]) -> List[int]:
    """The points that may be the second print of an arrangement of marked columns drawn twice, or []: the same marks at the same places
    from each other, moved by one step. A building with rows alike looks the same: only what the columns stand in tells the two apart
    (Slabs.shown_one, the grid labels), never the width of the gap."""
    n = len(points)
    if n < 6:
        return []
    p = np.array(points, dtype=float)
    where: Dict[tuple, List[int]] = {}
    for i, (x, y) in enumerate(points):
        where.setdefault((marks[i], int(x // 6), int(y // 6)), []).append(i)

    def moved(t) -> Dict[int, int]:
        out = {}
        for i in range(n):
            x, y = p[i] + t
            for a in (-1, 0, 1):
                for b in (-1, 0, 1):
                    for j in where.get((marks[i], int(x // 6) + a, int(y // 6) + b), ()):
                        if j != i and math.dist(p[j], (x, y)) <= SAME_PT:
                            out[i] = j
        return out
    steps = Counter()
    by: Dict[str, List[int]] = {}
    for i, m in enumerate(marks):
        by.setdefault(m, []).append(i)
    for ids in by.values():
        for a in ids:
            for b in ids:
                if a != b and tuple(p[a]) < tuple(p[b]):
                    steps[tuple(np.round((p[b] - p[a]) / SAME_PT).astype(int))] += 1
    for step, k in steps.most_common(40):
        if k < 2:
            break
        got = moved(np.array(step) * SAME_PT)
        first = set(got) - set(got.values())
        pairs = {i: j for i, j in got.items() if i in first and j not in first}
        if len(pairs) < 3 or 2 * len(pairs) < 0.6 * n:
            continue
        return sorted(set(pairs.values()))
    return []


def same_arrangement(a: Sequence[tuple], b: Sequence[tuple]) -> bool:
    """Two drawings (each a list of (x, y, mark)) show most of the same marks at the same places from each other."""
    small, large = sorted((list(a), list(b)), key=len)
    if len(small) < 2:
        return False
    steps = Counter()
    for x, y, m in small:
        for p, q, k in large:
            if m == k:
                steps[(round((p - x) / SAME_PT), round((q - y) / SAME_PT))] += 1
    need = max(2, math.ceil(0.6 * len(small)))
    for (i, j), _k in steps.most_common(12):
        dx, dy = i * SAME_PT, j * SAME_PT
        if sum(any(m == k and math.dist((x + dx, y + dy), (p, q)) <= 1.5 * SAME_PT for p, q, k in large) for x, y, m in small) >= need:
            return True
    return False


def tags_of(items: Sequence[dict]) -> List[int]:
    """Of plain outlines with one mark that stand by twos, much nearer each other than the next mark: the second of each two. One of
    them may be a tag with the column's mark in it."""
    drop: List[int] = []
    for i, a in enumerate(items):
        if i in drop or a["evident"]:
            continue
        same = [(math.dist(a["at"], b["at"]), j) for j, b in enumerate(items) if j != i and b["mark"] == a["mark"] and j not in drop]
        other = [math.dist(a["at"], b["at"]) for b in items if b["mark"] != a["mark"]]
        if same and other and min(same)[0] < 0.5 * min(other):
            j = min(same)[1]
            drop.append(j if not items[j]["evident"] and items[j]["area"] <= a["area"] else i)
    return drop


# ══════════════════════════════════════════════════════════════════════════
# the floor's own drawing
# ══════════════════════════════════════════════════════════════════════════

class Reading:
    """`views` {level: drawing} (one for all under None), `no_count` why no floor has a number, `why` what keeps "one drawing" from
    being proven, `titles` {drawing: its title}, `copies` indexes of the columns that are a second print."""

    def __init__(self):
        self.views: Dict[Optional[str], int] = {}
        self.no_count: Optional[str] = None
        self.why: List[str] = []
        self.titles: Dict[int, str] = {}
        self.copies: List[int] = []
        self.past: List[int] = []                           # columns beyond the labelled grid lines, on a sheet with no slab edge
        self.again: List[int] = []                          # columns whose mark stands twice where every mark names one place
        self.at: List[int] = []
        self.alone: List[int] = []                          # columns in a space that nothing shows to be the plan's slab
        self.under: List[Tuple[str, tuple]] = []           # titles of other plans: a column right over one may be that plan's
        self.drawings: Optional[Drawings] = None


def read(page, columns: Sequence[dict], others: Sequence[dict], heads: Sequence[dict], levels: Sequence[str], words: Callable[[str], str],
         pieces: Sequence[Sequence[tuple]] = (), grid: Optional[Dict[tuple, List[float]]] = None, title: Any = "",
         block: Optional[tuple] = None, says: Sequence[dict] = ()) -> Reading:
    """Which drawing is each floor's. `columns` {"mark", "at", "box"} are what would be counted, `others` what is drawn like a column and
    is not. `pieces`: the sheet's strokes; `grid`: its grid labels (grid_labels); `block`: its title block; `says`: its phrases."""
    r = Reading()
    boxes = [c["box"] for c in columns]
    grid = grid or {}
    if other_words(title, levels):                                     # the sheet's own name goes through the same check as a plan's
        r.why.append(f"the sheet is titled {str(title)!r}: {' '.join(other_words(title, levels))} may mean a part of the floor")
    twice = sorted({k[1] for k, at in grid.items() if len(at) > 1})
    ruled, past = _labelled(grid, columns)
    # with no slab edge one plan is shown only by its grid: every line labelled once, and every column on a labelled line both ways
    one_set = not twice and ruled and not past and _on_lines(grid, columns) and not any(h["role"] == "other" and h["sure"] for h in heads)
    slabs, at, whole, untitled = _slabs_of(page, pieces, boxes, heads)
    if untitled and whole:
        r.why.append("the slab was found only by leaving the printed titles out: the space that holds the columns holds a title as well")
    draw = Drawings(page)
    if whole:
        r.drawings = slabs
        # a column that shares no space of the slab with another one, off the labelled lines, is joined to the plan by strokes alone
        for i in slabs.by_themselves(at, [c["mark"] for c in columns]):
            if not _on_lines(grid, [columns[i]]):
                at[i] = -(i + 1)
                r.alone.append(i)
    else:                                                              # no slab edge: the ink that hangs together, and that proves nothing
        r.drawings, at = draw, _linked_parts(page, draw, boxes, columns)
        r.drawings = at.pop()
        if columns and not one_set:
            r.why.append("columns stand beyond the last labelled grid line, with no slab edge round them: they may be another drawing's" if past else
                         "no slab edge and no one set of grid labels shows its columns to be one plan")
            r.past = past if len(past) < len(columns) else []
    r.at = at
    count = Counter(at)
    n_of = lambda k: count.get(k, 0)                                                                # noqa: E731
    parts = [k for k in count if k > 0 and (n_of(k) >= 2 or len(columns) == 1 or whole and slabs.large(k, boxes))]
    owner = [_owner(h, draw, r.drawings, whole, parts, boxes, at) for h in heads]
    for h, k in sorted(zip(heads, owner), key=lambda t: (not t[0]["sure"], t[0]["role"] == "name")):
        if k and h["strong"]:
            r.titles.setdefault(k, h["text"])
    if len(columns) >= 3 and not parts:
        r.no_count = "the columns stand apart on the sheet with no lines between them, so one plan cannot be told from several"
        return r
    if len(twice) >= 2:
        r.why.append("grid lines " + ", ".join(twice[:6]) + " are labelled twice on this sheet: a plan may be drawn twice")

    def pts(k):
        return [(*columns[i]["at"], columns[i]["mark"]) for i, q in enumerate(at) if q == k]

    def copies(ids: Sequence[int]) -> List[int]:
        """Every column of these that is a second, third .. print, one arrangement after another."""
        left, out = list(ids), []
        while len(left) >= 6:
            got = [left[j] for j in copy_of([tuple(columns[i]["at"]) for i in left], [columns[i]["mark"] for i in left])]
            if not got:
                break
            out += got
            left = [i for i in left if i not in got]
        return out
    # ── the floor drawn in two ways: the titles are counted before the drawings are parted ──
    ways = list(dict.fromkeys(h["text"] for h in heads if (h["strong"] or h["sure"]) and h["role"] in ("again", "name", "floor") and _ONE_WAY.search(h["text"])))
    if len(ways) >= 2:
        r.why.append("the floor is drawn in more than one way on this sheet: " + " and ".join(ways[:3]))
    # two full titles for one floor are two drawings of it, whatever they are called. The sheet's own name in its title block is none
    full = _full_titles(heads, title, block)
    if len(full) >= 2 and len(ways) < 2:
        r.why.append("the floor is titled more than once on this sheet: " + " and ".join(full[:3]))
    # rows alike in one slab, or on one set of grid labels, are one building; anywhere else they may be a second print
    other = [h["text"] for h in heads if h["role"] == "other" and h["sure"]]
    for k in parts:
        ids = [i for i, q in enumerate(at) if q == k]
        # its columns all within one set of labels, and no other title that is this drawing's or nobody's
        second = [] if one_set and len(ways) < 2 and len(full) < 2 else copies(ids)
        if second and not (whole and len(ways) < 2 and not twice and not untitled and slabs.shown_one(second, [i for i in ids if i not in second])):
            r.copies += second
    if r.copies:
        r.why.append("the same marks stand twice on this sheet in one arrangement: the floor may be drawn twice")
        if not whole:
            r.no_count = "the same marks stand twice on the sheet in one arrangement with no slab edge round either, so one plan cannot be told from two"
            return r
    floors: List[dict] = []
    for h in sorted((h for h in heads if h["role"] == "floor" and (h["strong"] or h["sure"])), key=lambda h: (not h["scaled"], h["box"][3] - h["box"][1])):
        x, y = (h["box"][0] + h["box"][2]) / 2, (h["box"][1] + h["box"][3]) / 2
        if not (whole and slabs.lab[min(int(y), slabs.lab.shape[0] - 1), min(int(x), slabs.lab.shape[1] - 1)] in parts):          # not words in a slab
            floors.append(h)
    if floors and columns:
        return _several(r, floors, levels, parts, whole, at)
    # ── one plan, by the sheet's name ──
    named = {k for h, k in zip(heads, owner) if (h["role"] == "name" or h["role"] == "again" and h["levels"]) and k in parts}
    foreign = {k for h, k in zip(heads, owner) if h["role"] == "other" and h["strong"] and k in parts} - named
    if not columns:
        big = sorted((k for k in draw.box if draw.is_drawing(k)), key=lambda k: -(draw.box[k][2] - draw.box[k][0]) * (draw.box[k][3] - draw.box[k][1]))
        if not big:
            r.why.append("no drawing was found on the sheet")
        # a drawing that only goes round another one (a property line, a street) is no plan: the plan is what stands in it
        inside = lambda a, b: draw.box[b][0] < draw.box[a][0] and draw.box[b][1] < draw.box[a][1] and draw.box[b][2] > draw.box[a][2] and draw.box[b][3] > draw.box[a][3]      # noqa: E731
        area = lambda k: (draw.box[k][2] - draw.box[k][0]) * (draw.box[k][3] - draw.box[k][1])      # noqa: E731
        while len(big) > 1:
            held = [k for k in big[1:] if inside(k, big[0])]
            if len(held) == 1 and area(held[0]) >= 0.15 * area(big[0]) and draw.ring(big[0]):
                big = big[1:]
                continue
            break
        r.drawings, r.views = draw, {None: big[0] if big else 0}
        return r
    # the title of another plan with no drawing of its own near it: some of what is counted may be that plan's
    lost = [h["text"] for h, k in zip(heads, owner) if h["role"] == "other" and h["sure"] and not k and re.search(r"\bPLAN\b", h["text"].upper())
            and not re.search(r"\bNOTES?\b|\bSEE\b|\bREFER\b", h["text"].upper()) and not draw.titled(h["box"], set())
            and r.drawings.at((h["box"][0] + h["box"][2]) / 2, (h["box"][1] + h["box"][3]) / 2) not in parts]
    if lost:
        r.why.append(f"the sheet also draws {lost[0]}")
        if max(Counter(c["mark"] for c in columns).values()) > 1:
            r.no_count = f"the sheet also draws {lost[0]}, and the two drawings could not be told apart"
            return r
    alike = {frozenset((a, b)) for i, a in enumerate(parts) for b in parts[i + 1:] if same_arrangement(pts(a), pts(b))}
    if len(parts) == 1 and foreign and any(h["sure"] for h, k in zip(heads, owner) if h["role"] == "other" and k in foreign):
        r.no_count = f"the columns stand in a drawing titled {r.titles.get(parts[0])}, not in the plan of this floor"
        return r
    if not whole and other and (len(parts) > 1 or len(columns) > len({c["mark"] for c in columns})):
        r.no_count = f"the sheet also draws {other[0]}, and with no slab edge the two drawings could not be told apart"
        return r
    if len(parts) == 1:
        foreign = set()                                                # large words near the only drawing: a street, a note
    fit = [k for k in parts if k not in foreign]
    tied = [k for k in fit if k in named]
    all_alike = lambda ks: all(any(frozenset((ks[0], b)) in alike for _ in (0,)) for b in ks[1:])   # noqa: E731
    one_floor = len(levels) <= 1
    if len(tied) == 1 and not (not one_floor and len(fit) > 1):
        main = tied[0]
        plan = _most(fit, n_of)
        if one_floor and n_of(main) <= 2 and plan and plan != main and n_of(plan) >= 4 and plan not in r.titles:
            main = plan                                                # a detail that stands nearer to the title than the plan does
            r.why.append("the title of the floor stands nearer to a drawing of one or two columns than to the plan")
    elif len(tied) > 1 and one_floor:                                  # each is titled for the floor, so each is a part of its number or all of it
        main = max(tied, key=lambda k: (n_of(k), -k))
        r.why.append("two drawings on this sheet are titled for the same floor")
    elif len(fit) == 1 and (one_floor or len(parts) == 1):
        main = fit[0]
    elif one_floor and fit and all_alike(fit) or one_floor and not fit and all_alike(parts):
        main = max(fit or parts, key=lambda k: (n_of(k), -k))
        r.why.append("the same marks stand twice on this sheet in one arrangement: the floor may be drawn twice")
    elif one_floor and fit and _most(fit, n_of):                       # details with a column or two of their own, beside the plan
        main = _most(fit, n_of)
    elif one_floor and fit and _holds_all(r.drawings, fit):            # the others are drawn inside it, in a court of it
        main = _holds_all(r.drawings, fit)
    else:
        titled = [r.titles[k] for k in parts if k in r.titles]
        r.no_count = ("its columns stand in more than one drawing, and which is the plan of " + " and ".join(words(lv) for lv in levels) +
                      " could not be told") if levels else "its columns stand in more than one drawing"
        if not fit and titled:
            r.no_count = "its columns stand in drawings titled " + " and ".join(dict.fromkeys(titled)) + ", and none is titled for this floor"
        return r
    if len(set(at)) > 1:
        r.why.append("columns are drawn in more than one place on this sheet")
    if len(twice) >= 2 and len(parts) == 1 and not r.copies:
        r.no_count = "grid lines " + ", ".join(twice[:6]) + " are labelled twice on this sheet, and the drawings could not be told apart"
        return r
    r.views = {None: main}
    _once(r, columns, main)
    # ── the title the plan is printed with, and the sheet's own, name the floor and nothing more ──
    for h, k in zip(heads, owner):
        if k == main and h["role"] != "other" and (h["strong"] or h["sure"]) and other_words(h["text"], levels):
            r.why.append(f"the plan is titled {h['text']!r}: {' '.join(other_words(h['text'], levels))} may mean a part of the floor")
    # words printed large at the plan are its title however they are printed, unless a title that names the floor stands nearer; and words that
    # name a piece of a floor cost it wherever they stand
    clean = [h for h, k in zip(heads, owner) if k == main and h["role"] != "other" and not other_words(h["text"], levels)]
    for h, k in zip(heads, owner):
        if k == main and h["role"] == "other" and h["strong"] and not h["sure"] and not clean and not _STREET.search(h["text"]) \
                and not (block and block[0] <= h["box"][0] and block[1] <= h["box"][1]):
            r.why.append(f"the words printed at the plan are {h['text']!r}: they may mean a part of the floor")
            break
    for p in piece_words(says):
        r.why.append(f"{p['text']!r} is printed on the sheet: the plan may be a part of the floor")
        break
    # ── a slab edge of its own, with outlines of a column's size in it and none of them counted ──
    if whole:
        for k in sorted({slabs.of(o["box"]) for o in others if o.get("outline")} - {0, main} - set(at)):
            if slabs.large(k, boxes):
                r.why.append("outlines of a column's size stand in a second slab edge on this sheet")
                break
    # ── another drawing's title at the floor's own ──
    for h, k in zip(heads, owner):
        if h["role"] != "other" or not h["sure"] or k != main:
            continue
        r.why.append(f"the sheet also draws {h['text']}")
        r.under.append((h["text"], h["box"]))
    often = Counter(c["mark"] for c in columns)
    if not one_floor and any(h["role"] == "name" and re.search(r"\bPLANS\b", h["text"]) for h in heads):
        r.why.append("the sheet's title says plans, for more than one floor")
        if sum(n > 1 for n in often.values()) * 2 >= len(often):
            r.no_count = "the sheet is titled for plans of " + ", ".join(words(lv) for lv in levels) + " and they could not be told apart"
    return r


def _full_titles(heads: Sequence[dict], title: Any, block: Optional[tuple]) -> List[str]:
    """The titles printed for the sheet's floor, one for each place: lines right under each other are one title, and one that says the sheet's own
    name again is left out when another stands, as its title block's."""
    got = [h for h in heads if h["role"] in ("name", "again") and h["sure"] and h["levels"]
           and not (block and block[0] <= (h["box"][0] + h["box"][2]) / 2 and block[1] <= (h["box"][1] + h["box"][3]) / 2)]
    one: List[dict] = []
    for h in sorted(got, key=lambda h: h["box"][1]):
        b, tall = h["box"], h["box"][3] - h["box"][1]
        if any(min(b[2], q["box"][2]) - max(b[0], q["box"][0]) > 0 and b[1] - q["box"][3] <= 1.5 * tall for q in one):
            continue
        one.append(h)
    if not block:
        own = next((h for h in one if _tokens(h["text"]) == _tokens(str(title or "")) and not h["scaled"]), None)
        one = [h for h in one if h is not own]
    return [h["text"] for h in one]


def _on_lines(grid: Dict[tuple, List[float]], columns: Sequence[dict]) -> bool:
    """Every column stands on a labelled grid line in each of two directions."""
    lines: Dict[int, List[float]] = {}
    for (d, _label), at in grid.items():
        lines.setdefault(d, []).extend(at)
    for c in columns:
        x, y = c["at"]
        reach = max(min(c["box"][2] - c["box"][0], c["box"][3] - c["box"][1]) / 2.0, 3.0)
        on = [d for d, at in lines.items() for th in (math.radians(d * 10.0),)
              if any(abs(y * math.cos(th) - x * math.sin(th) - v) <= reach for v in at)]
        if len(on) < 2:
            return False
    return bool(columns)


def _slabs_of(page, pieces, boxes, heads) -> Tuple[Optional["Slabs"], List[int], bool, bool]:
    """(the slabs, each column's, whether slabs hold the columns at all, whether they do only with the titles left out)."""
    if not boxes:
        return None, [], False, False
    sure = [h["box"] for h in heads if h["strong"] and (h["sure"] or h["role"] != "other")]
    large = [h["box"] for h in heads if h["strong"] and h["role"] == "other"]
    best, kept = None, []
    for titles in ([sure, []] if sure else [[]]):
        got = Slabs(pieces, page.width, page.height, boxes, titles, large, kept)
        at = [got.of(b) for b in boxes]
        n = Counter(at)
        held = sum(v for k, v in n.items() if k and (v >= 2 or got.large(k, boxes)))
        if best is None or held > best[0]:
            best = (held, got, at, not titles and bool(sure))
        if held == len(boxes):
            break
    held, got, at, untitled = best
    lone = [k if k and (at.count(k) >= 2 or got.large(k, boxes)) else -(i + 1) for i, k in enumerate(at)]
    return got, lone, held * 2 > len(boxes) or held >= 2 and held * 3 >= len(boxes), untitled


def _linked_parts(page, draw: Drawings, boxes, columns) -> list:
    """Each column's drawing by linked ink, and last the Drawings used."""
    at = [draw.of(b) for b in boxes]
    if len(set(at)) > 1:
        # a line across the sheet that runs through columns is a grid or beam line of one plan
        reach = [(*c["at"], max(c["box"][2] - c["box"][0], c["box"][3] - c["box"][1]) / 2 + 2.0) for c in columns]
        again = Drawings(page, reach)
        got = [again.of(b) for b in boxes]
        if len(set(got)) < len(set(at)):
            draw, at = again, got
    n = Counter(at)
    return [k if k and (n[k] >= 2 or len(at) == 1) else -(i + 1) for i, k in enumerate(at)] + [draw]


def _owner(h: dict, draw: Drawings, parts_of, whole: bool, parts: Sequence[int], boxes, at) -> int:
    """The part with columns a title is printed with: the nearest one over it, else the nearest under it; 0 when a drawing without columns
    is nearer, or none is near. A title stands outside its drawing."""
    if not whole:
        return draw.titled(h["box"], set(parts)) if parts_of is draw else parts_of.titled(h["box"], set(parts))
    x0, y0, x1, y1 = h["box"]
    best = None
    for k in parts:
        cols = parts_of.lab[:, max(int(x0), 0):int(x1) + 1] == k
        rows = np.nonzero(cols.any(axis=1))[0]
        if not len(rows):
            continue
        if cols[max(int(y0), 0):int(y1) + 1].mean() > 0.5:
            return 0                                                   # words in the slab
        up, down = rows[rows <= (y0 + y1) / 2], rows[rows > (y0 + y1) / 2]
        for gap, most, side in ((y0 - up.max() if len(up) else 1e9, OVER_PT, 0), (down.min() - y1 if len(down) else 1e9, UNDER_PT, 1)):
            if gap <= most and (best is None or (side, gap) < best[:2]):
                best = (side, max(gap, 0.0), k)
    if best is None:
        return 0
    # a drawing of its own between the two, with no column in it
    near = draw.titled(h["box"], set())
    if near and not any(draw.of(b) == near for b, k in zip(boxes, at) if k > 0):
        b = draw.box[near]
        gap = max(y0 - b[3], 0.0) if b[3] <= (y0 + y1) / 2 else max(b[1] - y1, 0.0)
        if gap < best[1] and min(b[2] - b[0], b[3] - b[1]) >= 1.5 * DRAWING_PT:
            return 0
    return best[2]


def _most(ks: Sequence[int], n_of: Callable[[int], int]) -> int:
    """The one of these parts that holds four columns and more where no other holds more than a quarter of that, or 0."""
    k = max(ks, key=n_of)
    return k if n_of(k) >= 4 and all(j == k or 4 * n_of(j) <= n_of(k) for j in ks) else 0


def _holds_all(drawings, ks: Sequence[int]) -> int:
    """The one of these parts that all the others lie inside of, or 0."""
    def holds(a, b):
        p, q = drawings.box[a], drawings.box[b]
        return p[0] < q[0] and p[1] < q[1] and p[2] > q[2] and p[3] > q[3]
    return next((a for a in ks if all(b == a or holds(a, b) for b in ks)), 0)


def _labelled(grid: Dict[tuple, List[float]], columns: Sequence[dict]) -> Tuple[bool, List[int]]:
    """(whether the grid lines are labelled in two directions, the columns that stand beyond the outermost labelled line of one of them).
    Lines that run on under a second drawing carry its columns past the labels of the first."""
    lines: Dict[int, List[float]] = {}
    for (d, _label), at in grid.items():
        lines.setdefault(d, []).extend(at)
    lines = {d: at for d, at in lines.items() if len(at) >= 2}
    out = set()
    for d, at in lines.items():
        th = math.radians(d * 10.0)
        for i, c in enumerate(columns):
            v = c["at"][1] * math.cos(th) - c["at"][0] * math.sin(th)
            reach = max(c["box"][2] - c["box"][0], c["box"][3] - c["box"][1]) + LINK_PT
            if not min(at) - reach <= v <= max(at) + reach:
                out.add(i)
    return len(lines) >= 2, sorted(out)


def _by_side(floors: Sequence[dict], parts: Sequence[int], drawings) -> List[Dict[int, int]]:
    """Every way to give each title one drawing and each drawing one title with all the titles on one side of theirs, under or over:
    [{title: drawing}]."""
    out = []
    for over in (False, True):
        got: Dict[int, int] = {}
        for i, h in enumerate(floors):
            x0, y0, x1, y1 = h["box"]
            m, best = (y0 + y1) / 2, None
            for k in parts:
                b = drawings.box[k]
                if min(x1, b[2]) - max(x0, b[0]) <= 0:
                    continue
                gap = b[1] - m if over else m - b[3]
                if gap >= -0.5 * (y1 - y0) and gap <= TITLE_FAR_PT and (best is None or gap < best[0]):
                    best = (gap, k)
            if best:
                got[i] = best[1]
        if len(got) == len(floors) and len(set(got.values())) == len(got) and set(got.values()) == set(parts):
            out.append(got)
    return out


def _several(r: Reading, floors: Sequence[dict], levels: Sequence[str], parts: Sequence[int], whole: bool, at: Sequence[int]) -> Reading:
    """A sheet with titled plans of single floors. A floor has a number only when the titles fit the drawings as a whole: every title one
    drawing, every drawing with columns one title, all of them on the same side."""
    texts = " and ".join(dict.fromkeys(h["text"] for h in floors))
    named = [lv for h in floors for lv in h["levels"]]
    ways = _by_side(floors, parts, r.drawings) if len(set(named)) == len(named) and all(k > 0 for k in at) else []
    r.why.append("this sheet draws more than one plan" if len(floors) > 1 else f"the sheet is named for more floors than its plan, {floors[0]['text']}")
    if len(ways) != 1:
        r.no_count = f"the sheet draws {texts}, and which drawing each title belongs to could not be told"
        return r
    r.titles = {k: floors[i]["text"] for i, k in ways[0].items()}
    r.views = {lv: k for i, k in ways[0].items() for lv in floors[i]["levels"]}
    for lv in levels:
        r.views.setdefault(lv, 0)
    return r


def _once(r: Reading, columns: Sequence[dict], main: int) -> None:
    """Where every mark of a plan names one place, a mark that stands twice is drawn a second time: only one of the two is counted."""
    ids: Dict[str, List[int]] = {}
    for i, c in enumerate(columns):
        if r.at[i] == main and i not in r.copies:
            ids.setdefault(c["mark"], []).append(i)
    again = [m for m, v in ids.items() if len(v) > 1]
    if len(ids) >= 10 and again and len(again) * 8 <= len(ids):
        r.why.append("each mark names one place here, and " + ", ".join(sorted(again)) + " stand" + ("s" if len(again) == 1 else "") + " twice")
        r.again += [i for m in again for i in ids[m][1:]]


__all__ = ["headings", "continues", "Drawings", "Slabs", "grid_labels", "copy_of", "same_arrangement", "tags_of", "piece_words", "read", "Reading"]
