"""WHERE A SHEET'S DRAWING ENDS AND ITS TITLE BLOCK BEGINS: one rule for every reader.

The title block is a strip along one edge of the sheet, ruled off by one long line. So is a wall, a grid line or a match line of a plan that fills
its sheet long, and the leftmost long line alone (the old rule) took such a wall for the title block's: everything right of it was gone from the
walls, the tags and the counts, and nobody was told. The strip is known by WHAT STANDS IN IT:

  - its line is long (LONG of the sheet), stands in the outer STRIP of it, and nothing of the plan runs through it (CROSSED);
  - beyond it stand the words of a title block (DRAWN BY, SCALE, DATE, PROJECT, SHEET NO. ...), LABELS different ones. Of several such lines the
    outermost that still has nearly all of them beyond it: a wall that runs from border to border has them beyond it too, and the plan as well;
  - a column of notes or of a legend beside the title block goes with it only when it is ruled as a column: its rows run from its line to the title block's;
  - a title block whose lettering is drawn as lines has no such words. There the line must run from border to border, in the outer NARROW of the
    sheet, with the title block's rows from it to the border, or two of these words and none of them elsewhere, or, on a sheet that prints none,
    something drawn beyond it; or one name of two words ("SHEET TITLE"), none elsewhere but the SCALE under a drawing, and nothing of a plan drawn
    beyond it; and again the outermost.

Where no line is proven NOTHING IS CUT: a title block left in costs some marks that are no part of the plan, a lost piece of the plan is counted
by nobody. `known` is then False, and `why` says so.

    area(segs, W, H, words)   -> Area(box, side, known, why), of lines and words in display space
    of_page(page, segs)       -> the same for a lib.plan_page.PlanPage, once a page"""
from __future__ import annotations

import re
from typing import Any, Dict, List, NamedTuple, Optional, Sequence, Tuple

Seg = Tuple[float, float, float, float]
Box = Tuple[float, float, float, float]

LONG = 0.80
STRIP, NARROW = 0.35, 0.22
#: ... and no title block is as narrow as this: that is the margin between two borders
THIN = 0.025
#: places where lines of the plan run through a long line, each line longer than STAMP of the sheet and each place ONE_PLACE of its height from the
#: next: an approval stamp or a seal is set over the line too, and is small, or one thing in one place
CROSSED, STAMP, ONE_PLACE = 2, 0.05, 0.12
LABELS, NEARLY_ALL = 3, 0.6
#: ... and of two strips that share a corner, the narrower one is the title block only when it holds this share of the other's words
CORNER = 0.75
#: from border to border: this share of the sheet, and the same ends as a line farther out or this share of the longest one
SHEET, FRAME = 0.90, 0.97
#: a short line of the strip or of the plan is this share of the sheet long, and stands away from the two borders it runs along
PIECE, MARGIN = 0.02, 0.06
#: what is drawn beyond the line of a sheet without words: so many pieces, or rows from the line to the one that closes the strip
CONTENT, ROWS = 5, 2
MEET = 3.0
#: the rows of a title block may stop this share of the sheet short of its two lines
SHORT = 0.005
#: two lines this close (share of the sheet) with the same ends are the one edge, drawn double
DOUBLE = 0.015

_LABEL = re.compile(r"^(DRAWN|CHECKED|CHK'?D|DATE|SCALE|SHEET|DWG|DRAWING|PROJECT|PROJ|JOB|SEAL|REVISIONS?|ISSUED?|OWNER|CLIENT|ARCHITECT|ENGINEER|TITLE|PAGE|STAMP|"
                    r"CONSULTANTS?|SUBMISSIONS?)[.:#]*$", re.I)

#: what may follow such a word in its own field: a sentence of the notes ("THE OWNER SHALL ...") goes on with anything else
_FIELD = re.compile(r"^(BY|NO|NOS|NUMBER|TITLE|NAME|ADDRESS|DESCRIPTION|DATE|SIZE|ISSUED?|SIGNATURES?|AND|&|#|[-:#]+|.*\d.*)[.:#]*$", re.I)


#: with one of these the name has two words, and is no word of a sentence
_SECOND = re.compile(r"^(TITLE|NO|NOS|NUMBER|NAME|BY)[.:#]*$", re.I)


class Area(NamedTuple):
    #: the drawing's part of the sheet
    box: Box
    #: where the title block stands: "right", "bottom", "left", "top"; None when it was not found
    side: Optional[str]
    known: bool
    why: str

    def holds(self, x: float, y: float) -> bool:
        return self.box[0] <= x <= self.box[2] and self.box[1] <= y <= self.box[3]


#: each side turned so that its strip lies to the right: (x, y) -> (across to that edge, along it)
_TURN = {"right": lambda x, y, W, H: (x, y), "bottom": lambda x, y, W, H: (y, x), "left": lambda x, y, W, H: (W - x, y), "top": lambda x, y, W, H: (H - y, x)}


def _line_of(segs: Sequence[Seg], W: float, H: float, labels: Sequence[Tuple[str, float, float]], printed: bool) -> Optional[Tuple[float, int, str]]:
    """(where the strip on the right begins, the title block's words in it, how it is proven), or None."""
    tall: Dict[float, List[float]] = {}
    for x1, y1, x2, y2 in segs:
        if abs(x2 - x1) < 1.0 and abs(y2 - y1) >= LONG * H and (1 - STRIP) * W <= (x1 + x2) / 2:
            t = tall.setdefault(round((x1 + x2) / 2, 1), [1e9, -1e9])
            t[0], t[1] = min(t[0], y1, y2), max(t[1], y1, y2)
    if not tall:
        return None
    flat = [(min(x1, x2), max(x1, x2), round((y1 + y2) / 2)) for x1, y1, x2, y2 in segs
            if abs(y2 - y1) < 1.0 and abs(x2 - x1) >= PIECE * W and MARGIN * H < (y1 + y2) / 2 < (1 - MARGIN) * H]

    def places(x):
        n, last = 0, -1e9
        for y in sorted({y for a, b, y in flat if a < x - MEET and b > x + MEET and b - a > STAMP * W}):
            if y - last > ONE_PLACE * H:
                n, last = n + 1, y
        return n
    free = [x for x in sorted(tall) if x <= (1 - THIN) * W and places(x) < CROSSED]
    beyond = lambda x: {w for w, u, _v in labels if u >= x - MEET and " " not in w}         # noqa: E731
    rows = lambda x, to, gap=MEET: {y for a, b, y in flat if abs(a - x) <= gap and abs(b - to) <= gap}      # noqa: E731
    found = None
    if free:
        most = len(beyond(free[0]))
        if most >= LABELS:
            found = max(x for x in free if len(beyond(x)) >= max(LABELS, NEARLY_ALL * most))
            how = f"{len(beyond(found))} words of a title block stand beyond its line"
        else:
            size = lambda x: tall[x][1] - tall[x][0]                                         # noqa: E731
            longest = max(map(size, tall))
            full = [x for x in free if size(x) >= SHEET * H and (size(x) >= FRAME * longest or any(
                q > x + MEET and abs(tall[q][0] - tall[x][0]) <= 2.0 and abs(tall[q][1] - tall[x][1]) <= 2.0 for q in tall))]
            inked = lambda x: sum(a >= x - MEET for a, _b, _y in flat)                       # noqa: E731
            # ... by the title block's rows, by two of its words and none of them elsewhere, or, on a sheet that prints none, by what is drawn there
            words = len({w for w, _u, _v in labels if " " not in w}) > 1
            first = min((u for _w, u, _v in labels), default=W)
            # ... or by one name of two words where the strip is empty but for its words: a plan that goes on behind a wall has lines there
            named = lambda x: not inked(x) and any(" " in w for w, _u, _v in labels) and all(u >= x - MEET for w, u, _v in labels if w != "SCALE")   # noqa: E731
            held = [x for x in full if x >= (1 - NARROW) * W and (
                any(len(rows(x, q, SHORT * W)) >= ROWS for q in tall if q > x + MEET) or words and first >= x - MEET
                or not printed and inked(x) >= CONTENT or named(x))]
            if held:
                found, how = max(held), "its line runs from border to border and a title block stands beyond it"
    if found is None:
        return None
    n = len(beyond(found))
    found = min(x for x in free if x <= found and found - x <= DOUBLE * W and all(abs(tall[x][i] - tall[found][i]) <= 2.0 for i in (0, 1)))
    for x in reversed([x for x in free if x < found - MEET]):
        on = {y for a, _b, y in flat if abs(a - x) <= MEET}
        if len(on) >= ROWS and on == rows(x, found):
            return x, n, how + "; a ruled column beside it goes with it"
    return found, n, how


def _labels(words: Sequence[tuple]) -> Tuple[List[Tuple[str, float, float]], bool]:
    """(the title block's words that stand as a field's name, the sheet prints such words at all). A field's name begins its line and is followed by
    a colon, by nothing, by another word of a name (NO., BY) or by a figure. In a sentence of the notes the same word says nothing."""
    hits = [(m.group(1).upper(), w) for w in words or () for m in [_LABEL.match(str(w[0]).strip())] if m]
    if len({h[0] for h in hits}) < 2:
        return [], len(hits) >= LABELS
    boxes = [(str(w[0]).strip(), tuple(map(float, w[1:5])) if len(w) > 4 else (float(w[1]), float(w[2])) * 2, w) for w in words]
    said = []
    for name, w in hits:
        x0, y0, x1, y1 = tuple(map(float, w[1:5])) if len(w) > 4 else (float(w[1]), float(w[2])) * 2
        d = w[5] if len(w) > 5 else "ltr"
        flat = d in ("ltr", "rtl")
        i, j = (0, 2) if flat else (1, 3)
        lo, hi, mid = (x0, x1, (y0 + y1) / 2) if flat else (y0, y1, (x0 + x1) / 2)
        tall = (y1 - y0) if flat else (x1 - x0)
        near = [(t, b) for t, b, o in boxes if o is not w and abs((b[1] + b[3]) / 2 - mid if flat else (b[0] + b[2]) / 2 - mid) <= 0.5 * tall]
        left = [t for t, b in near if -0.5 * tall <= lo - b[j] <= 1.2 * tall]
        right = [t for t, b in near if -0.5 * tall <= b[i] - hi <= 1.2 * tall]
        before, after = (left, right) if d in ("ltr", "ttb") else (right, left)
        if not before and (str(w[0]).strip()[-1:] in ":#" or not after or all(_FIELD.match(t) for t in after)):
            said += [(n, float(w[1]), float(w[2])) for n in [name] + [f"{name} .." for t in after[:1] if _SECOND.match(t)]]
    return said, len(hits) >= LABELS


def area(segs: Sequence[Seg], W: float, H: float, words: Sequence[tuple] = ()) -> Area:
    """`words`: (text, x, y, ..) or (text, x0, y0, x1, y1, ..) in the lines' own space; none for a sheet that prints none."""
    said, printed = _labels(words)
    found = []
    for side, turn in _TURN.items():
        w, h = (W, H) if side in ("right", "left") else (H, W)
        got = _line_of([(*turn(a, b, W, H), *turn(c, d, W, H)) for a, b, c, d in segs], w, h, [(t, *turn(x, y, W, H)) for t, x, y in said], printed)
        if got:
            found.append((side, got, (w - got[0]) / w))
    # the corner of a title block lies in two strips: of those that hold nearly all its words, the one that takes least of the sheet
    most = max([g[1] for _s, g, _share in found], default=0)
    if most >= LABELS:
        found = [f for f in found if f[1][1] >= max(LABELS, CORNER * most)]
    elif len(found) > 1:            # (two strips told by their lines alone: a table may stand along the other edge. The usual place, or none)
        found = [f for f in found if f[0] == "right"]
    best = min(found, key=lambda f: f[2], default=None)
    if best is None:
        return Area((0.0, 0.0, W, H), None, False, "where its title block begins is not proven: nothing of the sheet is left out")
    side, (at, _n, how), _share = best
    box = {"right": (0.0, 0.0, at, H), "bottom": (0.0, 0.0, W, at), "left": (W - at, 0.0, W, H), "top": (0.0, H - at, W, H)}[side]
    return Area(box, side, True, how)


def of_page(page: Any, segs: Optional[Sequence[Seg]] = None) -> Area:
    got = getattr(page, "_sheet_area", None)
    if got is None:
        if segs is None:
            from lib.plan_sheet import display_segments
            segs = display_segments(page)
        try:                                    # (words that stand in another frame than the lines say nothing of them)
            words = () if getattr(page, "frame_refusal", None) else page.directed_word_boxes
        except Exception:                       # a page whose words cannot be had is told by its lines
            words = ()
        got = area(segs, page.width, page.height, words)
        try:
            page._sheet_area = got
        except Exception:
            pass
    return got


class _Within:
    """A page without its title block, where that is not on the right: what stands in it is gone, every place stays the page's own."""

    def __init__(self, page: Any, where: Area):
        self._page, self._sheet_area = page, where

    def __getattr__(self, name):
        return getattr(self._page, name)

    def _kept(self, name, of, at):
        held = self.__dict__.setdefault("_held", {})
        if name not in held:
            held[name] = [o for o in of if self._sheet_area.holds(*at(o))]
        return held[name]

    @property
    def drawings(self):
        return self._kept("drawings", self._page.drawings, lambda d: ((d["rect"][0] + d["rect"][2]) / 2, (d["rect"][1] + d["rect"][3]) / 2))

    @property
    def directed_word_boxes(self):
        return self._kept("boxes", self._page.directed_word_boxes, lambda w: ((w[1] + w[3]) / 2, (w[2] + w[4]) / 2))

    @property
    def directed_words(self):
        return [(t, (x0 + x1) / 2, (y0 + y1) / 2, d) for t, x0, y0, x1, y1, d in self.directed_word_boxes]

    @property
    def words(self):
        return [(t, x, y) for t, x, y, _d in self.directed_words]


def within(page: Any, segs: Optional[Sequence[Seg]] = None) -> Any:
    """The page for a reader that leaves out what lies right of `of_page(page).box[2]`: the page itself, or, where its title block stands along
    another edge, the page without it."""
    where = of_page(page, segs)
    return page if where.side in (None, "right") or isinstance(page, _Within) else _Within(page, where)


__all__ = ["Area", "area", "of_page", "within"]
