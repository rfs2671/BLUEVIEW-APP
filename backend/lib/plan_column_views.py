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
OVER_PT, UNDER_PT = 110.0, 60.0   # how far under, or over, its drawing a title is printed
SAME_PT = 3.0                     # one arrangement printed twice: the marks fall on each other within this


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
                   "DIMENSIONS DIMENSIONAL ADDED ADDITIONAL LAYOUT LAYOUTS COLUMN COLUMNS CONC STEEL OVERALL GENERAL AT OF PART").split())
_CONTINUES = re.compile(r"\bMATCH ?LINES?\b|\b(CONTINUED|CONTINUATION|CONT'?D|CONT\.)[^A-Z0-9]*(ON|SEE|FOR|AT)?\b.*\b[A-Z]{1,3}-?\d{2,4}|"
                        r"\b[A-Z]{1,3}-\d{2,4}[A-Z]?(\.\d+)?\b.*\bCONTINUATION\b")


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
    """The solid parts of a sheet: what is enclosed by lines, once the grid lines, the sheet's border and the frames round whole
    drawings are taken off and everything as thin as a line is gone. A line, a leader, a dimension or a ring never joins two parts."""

    def __init__(self, pieces: Sequence[Sequence[tuple]], width: float, height: float, columns: Sequence[tuple], titles: Sequence[tuple] = ()):
        """`pieces`: the sheet's strokes as points. `columns`: their boxes. `titles`: the boxes of printed titles; a space with one in it
        is the paper round a drawing, not a slab."""
        from PIL import Image, ImageDraw
        from scipy import ndimage
        self.w, self.h = width, height
        at = np.array([((b[0] + b[2]) / 2, (b[1] + b[3]) / 2) for b in columns], dtype=float).reshape(-1, 2)
        img = Image.new("1", (int(width) + 2, int(height) + 2), 0)
        pen = ImageDraw.Draw(img)
        straight, self.grid = [], []
        for pts in pieces:
            if len(pts) == 2:
                straight.append((*pts[0], *pts[1]))
            else:
                pen.line([(x, y) for x, y in pts], fill=1, width=1)
        straight = np.array(straight, dtype=float).reshape(-1, 4)
        loose = _passes(straight, [p for p in pieces if len(p) > 2])
        for (s, through), over in zip(_through(straight, at), loose):
            if through:
                self.grid.append(tuple(s))
            elif not over:
                pen.line([(s[0], s[1]), (s[2], s[3])], fill=1, width=1)
        for b in columns:
            pen.rectangle(b, fill=1)
        ink = ndimage.binary_dilation(np.asarray(img, dtype=bool), np.ones((3, 3), dtype=bool))
        self.lab, self.box = np.zeros(ink.shape, dtype=np.int32), {}
        paper = ~ink
        faces, n = ndimage.label(paper)
        if n:
            self._parts(ink, faces, n, at, titles, ndimage)

    def _parts(self, ink, faces, n, at, titles, ndimage) -> None:
        slices = ndimage.find_objects(faces)
        out = np.zeros(n + 1, dtype=bool)                              # the faces that are paper, not slab
        for edge in (faces[0], faces[-1], faces[:, 0], faces[:, -1]):
            out[np.unique(edge)] = True
        page = ink.shape[0] * ink.shape[1]
        for i, s in enumerate(slices, 1):
            if (s[0].stop - s[0].start) * (s[1].stop - s[1].start) >= 0.7 * page:
                out[i] = True
        for x0, y0, x1, y1 in titles:
            got = faces[max(int(y0), 0):int(y1) + 1, max(int(x0), 0):int(x1) + 1]
            got = got[got > 0]
            if len(got):
                k = int(np.bincount(got).argmax())
                out[k] = True
        out[0] = False
        for _ in range(4):                                             # frames in frames
            solid = ink | (faces > 0) & ~out[faces]
            solid = _opened(solid)
            lab, m = ndimage.label(solid)
            # a face that goes right round one or more whole drawings is the paper between them and their frame
            again = False
            here = np.array([lab[min(max(int(y), 0), lab.shape[0] - 1), min(max(int(x), 0), lab.shape[1] - 1)] for x, y in at], dtype=int)
            for k in np.unique(here[here > 0]):
                if (here == k).sum() < 2:
                    continue
                s = ndimage.find_objects(lab)[k - 1]
                own = np.bincount(faces[s][(lab[s] == k)].ravel(), minlength=n + 1)
                own[0] = 0
                big = int(own.argmax())
                if out[big] or own[big] == 0:
                    continue
                inner = ink[s] | (faces[s] > 0) & ~out[faces[s]] & (faces[s] != big)
                inner &= lab[s] == k
                got, _q = ndimage.label(_opened(inner))
                on = [int(got[int(y) - s[0].start, int(x) - s[1].start]) for (x, y), h in zip(at, here) if h == k]
                parts = {q: on.count(q) for q in set(on) if q}
                # every column in parts of two or more, and paper on all sides of them
                if 0 not in on and parts and min(parts.values()) >= 2 and (len(parts) == 1 or self._wide(got, parts)) \
                        and self._round(slices[big - 1], s, ndimage.find_objects(got), parts):
                    out[big] = again = True
            if not again:
                break
        self.lab = lab
        self.box = {i: (s[1].start, s[0].start, s[1].stop, s[0].stop) for i, s in enumerate(ndimage.find_objects(lab), 1) if s}

    @staticmethod
    def _round(face, at, boxes, parts) -> bool:
        """The face goes round every part: a bay of a slab lies between the rest of it, not round it."""
        for q in parts:
            y, x = boxes[q - 1]
            if not (face[0].start < y.start + at[0].start and y.stop + at[0].start < face[0].stop
                    and face[1].start < x.start + at[1].start and x.stop + at[1].start < face[1].stop):
                return False
        return True

    @staticmethod
    def _wide(got, parts) -> bool:
        """Each part is a drawing of its own size, not a strip or a spot of one: most of the frame's face is not between them."""
        return all((got == q).sum() >= 0.1 * got.size for q in parts)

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
    for i in np.nonzero(n >= least)[0]:
        x, y = seg[i, 0], seg[i, 1]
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
            meets[i] = False
            ends.append(bool(meets.any()))
        out[i] = not any(ends)
    return out


def _through(seg: np.ndarray, at: np.ndarray, tol: float = 2.5) -> List[Tuple[tuple, bool]]:
    """Each straight stroke, and whether the line it is a piece of runs through the middles of two or more columns."""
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
    """The points that are the second print of an arrangement of marked columns drawn twice, or []: the same marks at the same places
    from each other, moved by one step, with more white between the two than inside either, or with every mark of the sheet once in each."""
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
        a, b = p[sorted(pairs)], p[sorted(set(pairs.values()))]
        apart = float(min(np.linalg.norm(a[:, None] - b[None], axis=2).min(axis=1).min(), 1e9))
        inside = _reach(a)
        lines = min(len({round(v / 12.0) for v in a[:, 0]}), len({round(v / 12.0) for v in a[:, 1]}))
        # every mark of the sheet just twice, in one arrangement of more than a line
        once = all(len(by[marks[i]]) == 2 for i in pairs) and 2 * len(pairs) >= 0.9 * n
        # no walk from one to the other over the columns of the sheet in steps as short as those inside it
        if apart > 1.15 * inside and not _linked(p, sorted(pairs)[0], sorted(set(pairs.values())), 1.15 * inside) \
                or once and lines >= 2 and len(pairs) >= 4 and abs(apart / max(inside, 1e-6) - 1.0) > 0.1:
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


def _linked(pts: np.ndarray, start: int, goal: Sequence[int], step: float) -> bool:
    d = np.linalg.norm(pts[:, None] - pts[None], axis=2) <= step
    got = np.zeros(len(pts), dtype=bool)
    got[start] = True
    while True:
        more = d[got].any(axis=0)
        if (more == got).all():
            return bool(got[list(goal)].any())
        got = more


def _reach(pts: np.ndarray) -> float:
    """The widest gap that has to be crossed to walk through all the points."""
    left, done, most = set(range(1, len(pts))), [0], 0.0
    d = np.linalg.norm(pts[:, None] - pts[None], axis=2)
    while left:
        j = min(left, key=lambda k: d[k, done].min())
        most = max(most, float(d[j, done].min()))
        left.discard(j)
        done.append(j)
    return most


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
        self.again: List[int] = []                          # columns whose mark stands twice where every mark names one place
        self.at: List[int] = []
        self.under: List[Tuple[str, tuple]] = []           # titles of other plans: a column right over one may be that plan's
        self.drawings: Optional[Drawings] = None


def read(page, columns: Sequence[dict], others: Sequence[dict], heads: Sequence[dict], levels: Sequence[str], words: Callable[[str], str],
         pieces: Sequence[Sequence[tuple]] = (), grid: Optional[Dict[tuple, List[float]]] = None) -> Reading:
    """Which drawing is each floor's. `columns` {"mark", "at", "box"} are what would be counted, `others` what is drawn like a column and
    is not. `pieces`: the sheet's strokes; `grid`: its grid labels (grid_labels)."""
    r = Reading()
    boxes = [c["box"] for c in columns]
    grid = grid or {}
    twice = sorted({k[1] for k, at in grid.items() if len(at) > 1})
    slabs, at, whole = _slabs_of(page, pieces, boxes, heads)
    draw = Drawings(page)
    if whole:
        r.drawings = slabs
    else:                                                              # no slab edge: the ink that hangs together, and that proves nothing
        r.drawings, at = draw, _linked_parts(page, draw, boxes, columns)
        r.drawings = at.pop()
        directions = Counter(k[0] for k in grid)
        if columns and (len([d for d, n in directions.items() if n >= 2]) < 2 or twice):
            r.why.append("no slab edge and no one set of grid labels shows its columns to be one plan")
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
    r.copies = [i for k in parts for i in copies([i for i, q in enumerate(at) if q == k])]
    if r.copies:
        r.why.append("the same marks stand twice on this sheet in one arrangement: the floor may be drawn twice")
    floors = [(h, k) for h, k in zip(heads, owner) if h["role"] == "floor" and k in parts]
    if floors:
        return _several(r, floors, levels, whole, twice, parts)
    # ── one plan, by the sheet's name ──
    named = {k for h, k in zip(heads, owner) if h["role"] in ("name", "again") and k in parts}
    foreign = {k for h, k in zip(heads, owner) if h["role"] == "other" and h["strong"] and k in parts} - named
    if not columns:
        big = sorted((k for k in draw.box if draw.is_drawing(k)), key=lambda k: -(draw.box[k][2] - draw.box[k][0]) * (draw.box[k][3] - draw.box[k][1]))
        if not big:
            r.why.append("no drawing was found on the sheet")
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
    if len(parts) == 1:
        foreign = set()                                                # large words near the only drawing: a street, a note
    fit = [k for k in parts if k not in foreign]
    tied = [k for k in fit if k in named]
    all_alike = lambda ks: all(any(frozenset((ks[0], b)) in alike for _ in (0,)) for b in ks[1:])   # noqa: E731
    one_floor = len(levels) <= 1
    if len(tied) == 1 and not (not one_floor and len(fit) > 1):
        main = tied[0]
    elif len(tied) > 1 and one_floor:                                  # each is titled for the floor, so each is a part of its number or all of it
        main = max(tied, key=lambda k: (n_of(k), -k))
        r.why.append("two drawings on this sheet are titled for the same floor")
    elif len(fit) == 1 and (one_floor or len(parts) == 1):
        main = fit[0]
    elif one_floor and fit and all_alike(fit) or one_floor and not fit and all_alike(parts):
        main = max(fit or parts, key=lambda k: (n_of(k), -k))
        r.why.append("the same marks stand twice on this sheet in one arrangement: the floor may be drawn twice")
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


def _slabs_of(page, pieces, boxes, heads) -> Tuple[Optional["Slabs"], List[int], bool]:
    """(the slabs, each column's, whether slabs hold the columns at all)."""
    if not boxes:
        return None, [], False
    sure = [h["box"] for h in heads if h["strong"] and (h["sure"] or h["role"] != "other")]
    best = None
    for titles in ([sure, []] if sure else [[]]):
        got = Slabs(pieces, page.width, page.height, boxes, titles)
        at = [got.of(b) for b in boxes]
        n = Counter(at)
        held = sum(v for k, v in n.items() if k and (v >= 2 or got.large(k, boxes)))
        if best is None or held > best[0]:
            best = (held, got, at)
        if held == len(boxes):
            break
    held, got, at = best
    lone = [k if k and (at.count(k) >= 2 or got.large(k, boxes)) else -(i + 1) for i, k in enumerate(at)]
    return got, lone, held * 2 > len(boxes) or held >= 2 and held * 3 >= len(boxes)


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


def _several(r: Reading, floors: Sequence[tuple], levels: Sequence[str], whole: bool, twice: Sequence[str], parts: Sequence[int]) -> Reading:
    """A sheet with titled plans of single floors."""
    drawings = {k for _h, k in floors}
    r.why.append("this sheet draws more than one plan" if len(drawings) > 1 or len({h["levels"] for h, _k in floors}) > 1 else
                 f"the sheet is named for more floors than its plan, {floors[0][0]['text']}")
    views: Dict[str, int] = {}
    by_drawing: Dict[int, set] = {}
    for h, k in sorted(floors, key=lambda t: (not t[0]["scaled"], not t[0]["strong"])):
        by_drawing.setdefault(k, set()).add(frozenset(h["levels"]))
        for lv in h["levels"]:
            views.setdefault(lv, k)
    if any(len(v) > 1 for v in by_drawing.values()):
        r.no_count = "the sheet draws " + " and ".join(dict.fromkeys(h["text"] for h, _k in floors)) \
                     + ", and their columns could not be told apart"
        return r
    r.views = dict(views)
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


__all__ = ["headings", "continues", "Drawings", "Slabs", "grid_labels", "copy_of", "same_arrangement", "tags_of", "read", "Reading"]
