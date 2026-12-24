"""Which DRAWING of a sheet a column stands in, and whether the sheet holds one plan of a floor or more. For lib.plan_columns_by_mark.

A sheet is parted into drawings by its ink alone: what is linked with no gap wider than LINK_PT is one drawing. Titles only say what
a drawing is; they never put two drawings together. Where one plan cannot be told from two, nothing is added up: the floor's own
drawing is counted and the rest is named, or, when none can be shown to be the floor's, the sheet gives no number.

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


def _own_words(text: str) -> frozenset:
    """The words of a title that a plain floor plan's title does not have."""
    got = re.sub(r"[^A-Z0-9 ]", " ", re.sub(r"\b[A-Z]{1,3}-\d{1,4}(\.\d+)?\b", " ", text.upper())).split()
    return frozenset(w for w in got if w not in _GENERIC and not re.fullmatch(r"\d+(ST|ND|RD|TH)?", w))


def headings(phrases: Sequence[dict], scale_boxes: Sequence[tuple], levels_of: Callable[[Any], tuple], levels: Sequence[str],
             title: Any) -> List[dict]:
    """The titles of plans printed on a sheet: {"text", "box", "role", "levels", "strong"}. role "name": the sheet's own name, all its
    floors and nothing more; "floor": one floor of a sheet of several; "again": the sheet's floors with other words; "other": any other
    plan. "strong": printed larger than the sheet's usual words, or with a scale of its own."""
    hs = [min(p["box"][3] - p["box"][1], p["box"][2] - p["box"][0]) for p in phrases if len(p["text"]) > 1]
    if not hs:
        return []
    usual, out = median(hs), []
    flat = [p for p in phrases if p["dir"] == "ltr"]
    own = _own_words(str(title or ""))
    for p in flat:
        t = re.sub(r"\s+", " ", re.sub(r"[^A-Z0-9&,.\- ]", " ", p["text"].upper())).strip()
        t = re.sub(r"^[A-Z]?\d{1,2} (?=(\d+(ST|ND|RD|TH)|[A-Z]{4,})\b)", "", t)          # the number of the drawing, in its bubble
        if len(t.split()) > 9 or _POINTS_AWAY.search(t):
            continue
        x0, y0, x1, y1 = p["box"]
        h = y1 - y0
        scaled = any(-h <= b[1] - y0 <= 3.5 * h and b[2] >= x0 - 6 * h and b[0] <= x1 + 6 * h for b in scale_boxes)
        strong = scaled or h >= 1.15 * usual
        plan = bool(_PLAN.search(t))
        named = tuple(levels_of(t) or levels_of(re.split(r"\s-\s", t)[0])) if plan or strong and len(t.split()) <= 5 and not re.search(r"['\"+]", p["text"]) else ()
        if not (plan or named and set(named) <= set(levels)):
            continue
        # a line of a paragraph: small words with another line of them right over or under
        if not strong and any(q is not p and abs(q["box"][0] - x0) <= 2 * h and 0 < min(abs(q["box"][1] - y1), abs(y0 - q["box"][3])) + 0.01 <= h
                              for q in flat):
            continue
        extra = _own_words(t)
        if (not named or set(named) == set(levels)) and (not extra or extra == own):
            role = "name"
        elif named and set(named) < set(levels) and (not extra or extra == own):
            role = "floor"
        else:
            role = "again" if named and set(named) == set(levels) else "other"
        out.append({"text": t, "box": p["box"], "role": role, "levels": named, "strong": strong, "scaled": scaled, "extra": extra})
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
        self.at: List[int] = []
        self.under: List[Tuple[str, tuple]] = []           # small titles of other plans, printed in the floor's own drawing
        self.drawings: Optional[Drawings] = None


def read(page, columns: Sequence[dict], others: Sequence[dict], heads: Sequence[dict], levels: Sequence[str], words: Callable[[str], str]
         ) -> Reading:
    """Which drawing is each floor's. `columns` {"mark", "at", "box"} are what would be counted, `others` what is drawn like a column and
    is not."""
    r = Reading()
    boxes = [c["box"] for c in columns]
    draw = Drawings(page)
    at = [draw.of(b) for b in boxes]

    def scattered(at) -> bool:
        n = Counter(at)
        return len(at) >= 3 and (n.most_common(1)[0][1] < 2 or len(n) >= 4 and n.most_common(1)[0][1] * 2 < len(at))
    # drawings of their own, not a column with its mark and leader: a line that runs across two of these does not make them one plan
    whole = {k for k, b in zip(at, boxes) if k and min(draw.box[k][2] - draw.box[k][0], draw.box[k][3] - draw.box[k][1])
             >= max(DRAWING_PT, 2.0 * max(b[2] - b[0], b[3] - b[1]))}
    if len(set(at)) > 1 and len(whole) <= 1:
        # a line across the sheet that runs through columns is a grid or beam line of one plan
        reach = [(*c["at"], max(c["box"][2] - c["box"][0], c["box"][3] - c["box"][1]) / 2 + 2.0) for c in columns]
        again = Drawings(page, reach)
        got = [again.of(b) for b in boxes]
        if len(set(got)) < len(set(at)):
            draw, at = again, got
    r.drawings, r.at = draw, at
    count = Counter(at)
    holding = {k for k in count if k} | {k for k in (draw.of(o["box"]) for o in others) if k}
    owner = [draw.titled(h["box"], holding) for h in heads]
    for h, k in zip(heads, owner):
        if k and h["strong"]:
            r.titles.setdefault(k, h["text"])
    if len(columns) >= 3 and scattered(at):
        r.no_count = "the columns stand apart on the sheet with no lines between them, so one plan cannot be told from several"
        return r
    parts = [(h, k) for h, k in zip(heads, owner) if h["role"] == "floor"]

    def copies(ids: Sequence[int]) -> List[int]:
        return [ids[j] for j in copy_of([tuple(columns[i]["at"]) for i in ids], [columns[i]["mark"] for i in ids])]
    r.copies = [i for k in sorted({k for _h, k in parts}) for i in copies([i for i, q in enumerate(at) if q == k])] if parts \
        else copies(range(len(columns)))
    if r.copies:
        r.why.append("the same marks stand twice on this sheet in one arrangement: the floor may be drawn twice")
    if parts:
        r.why.append("this sheet draws more than one plan" if len({k for _h, k in parts}) > 1 or len({h["levels"] for h, _k in parts}) > 1 else
                     f"the sheet is named for more floors than its plan, {parts[0][0]['text']}")
        views: Dict[str, int] = {}
        for h, k in sorted(parts, key=lambda t: (not t[0]["scaled"], not t[0]["strong"])):
            for lv in h["levels"]:
                views.setdefault(lv, k)
        own = list(views.values())
        by_drawing: Dict[int, set] = {}
        for lv, k in views.items():
            by_drawing.setdefault(k, set()).add(frozenset(next(h["levels"] for h, q in parts if lv in h["levels"] and q == k)))
        if 0 in own or any(len(v) > 1 for v in by_drawing.values()):
            r.no_count = "the sheet draws " + " and ".join(dict.fromkeys(h["text"] for h, _k in parts)) \
                         + ", and their columns could not be told apart"
            return r
        r.views = dict(views)
        for lv in levels:
            r.views.setdefault(lv, 0)
        return r
    # ── one plan, by the sheet's name ──
    foreign = {k for h, k in zip(heads, owner) if h["role"] == "other" and k}
    named = {k for h, k in zip(heads, owner) if h["role"] in ("name", "again") and k}
    in_copy = Counter(at[i] for i in r.copies)
    if len({h["extra"] for h in heads if h["role"] == "again"}) > 1:
        r.why.append("two plans on this sheet are titled for the same floor")
    if not columns:
        big = sorted((k for k in draw.box if draw.is_drawing(k) and k not in foreign),
                     key=lambda k: -(draw.box[k][2] - draw.box[k][0]) * (draw.box[k][3] - draw.box[k][1]))
        main = next((k for k in big if k in named), big[0] if big else 0)
        if not main:
            r.why.append("no drawing was found on the sheet")
    else:
        fit = {k: n for k, n in count.items() if k and k not in foreign - named}
        if not fit:
            if len(count) == 1 and foreign:
                strange = next(h["text"] for h, k in zip(heads, owner) if h["role"] == "other" and k)
                r.no_count = f"the columns stand in a drawing titled {strange}, not in the plan of this floor"
            else:
                r.no_count = "the columns stand apart from any drawing on the sheet"
            return r
        # a drawing that is only the second print of another is not a rival of it
        rivals = {k: n for k, n in fit.items() if in_copy.get(k, 0) < n} or fit
        main = max(rivals, key=lambda k: (rivals[k], k in named, -k))
        rest = sum(n for k, n in rivals.items() if k != main)
        tied = [k for k in rivals if k in named]
        if rest and (len(levels) > 1 or rivals[main] <= rest):
            if len(tied) == 1 and not (len(levels) > 1 and any(re.search(r"\bPLANS\b", h["text"]) for h in heads if h["role"] == "name")):
                main = tied[0]
            else:
                r.no_count = ("its columns stand in more than one drawing, and which is the plan of " +
                              " and ".join(words(lv) for lv in levels) + " could not be told") if levels else \
                    "its columns stand in more than one drawing"
                return r
        elif len(levels) > 1 and len(fit) > len(rivals):
            r.no_count = ("the sheet is titled for " + ", ".join(words(lv) for lv in levels) + " and its columns stand in two drawings with the "
                          "same marks: it may hold more than one plan")
            return r
        if len(tied) == 1 and tied[0] != main:
            main = tied[0]
        if len(count) > 1:
            r.why.append("columns are drawn in more than one place on this sheet")
    r.views = {None: main}
    # ── another plan's title ──
    for h, k in zip(heads, owner):
        if h["role"] != "other":
            continue
        if k and k != main and k not in holding:
            continue                                       # its own drawing, with nothing like a column in it
        if not k and not h["strong"]:
            continue
        r.why.append(f"the sheet also draws {h['text']}")
        if k == main and k and not h["strong"]:
            r.under.append((h["text"], h["box"]))
        # where that plan is was not found, or it is linked to the floor's own: a mark that stands twice may stand once in each
        key = re.search(r"\bKEY ?PLAN\b", h["text"]) and not k
        if k in (0, main) and h["strong"] and columns and not key and (
                k and k not in named or max(Counter(c["mark"] for c in columns).values()) > 1):
            r.no_count = f"the sheet also draws {h['text']}, and the two drawings could not be told apart"
    if len(levels) > 1 and any(h["role"] == "name" and re.search(r"\bPLANS\b", h["text"]) for h in heads) and columns:
        often = Counter(c["mark"] for c in columns)
        r.why.append("the sheet's title says plans, for more than one floor")
        if sum(n > 1 for n in often.values()) * 2 >= len(often):
            r.no_count = "the sheet is titled for plans of " + ", ".join(words(lv) for lv in levels) + " and they could not be told apart"
    return r


__all__ = ["headings", "Drawings", "copy_of", "tags_of", "read", "Reading"]
