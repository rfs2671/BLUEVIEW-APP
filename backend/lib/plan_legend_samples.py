"""THE SAMPLE DOOR OF A LEGEND IS NO DOOR. A legend printed on a plan sheet draws one door, or one door tag, beside the
words that say what it means ("NEW DOOR, WIDTH AS SHOWN"). Read as a plan it is one door too many.

    samples(page)          the places of the drawings a legend explains, as boxes
    without_samples(page)  the page with those drawings and the words in them left out (the page itself when none)

A place is a sample only when both are true: it stands in the rows under a heading that says LEGEND (or SYMBOLS, or
KEY), and the caption on its own row, to its right, speaks of a DOOR. The line count of what is left out is said on the
takeoff (lib.plan_plan_tags), so a wrong guess is seen. Pure."""
from __future__ import annotations

import copy
import re
from typing import Any, Dict, List, Sequence, Tuple

_HEAD = re.compile(r"(?:[A-Z&/]+ ){0,3}(?:LEGENDS?|SYMBOLS?|KEY):?")
_SAYS_DOOR = re.compile(r"\bDOORS?\b")
#: the sample stands this far left of the heading at most, its caption this far right of it (points)
LEFT_PT, RIGHT_PT = 100.0, 260.0
#: one row of a legend to the next, and half the tallest sample (points)
ROW_PT, HALF_PT = 120.0, 75.0

Box = Tuple[float, float, float, float]


def _lines(boxes: Sequence[Any]) -> List[Tuple[str, Box]]:
    """The level text of the page as lines: words side by side, no gap wider than two letters' height."""
    rows: Dict[int, List[Any]] = {}
    for w in boxes:
        if len(w) > 5 and str(w[5]) in ("ttb", "btt"):
            continue
        rows.setdefault(int((w[2] + w[4]) / 2 // 3), []).append(w)
    out, done = [], set()
    for k in sorted(rows):
        ws = sorted({id(w): w for j in (k, k + 1) for w in rows.get(j, ()) if id(w) not in done}.values(),
                    key=lambda w: w[1])
        run: List[Any] = []
        for w in ws + [None]:
            if run and (w is None or w[1] - run[-1][3] > 2.0 * max(run[-1][4] - run[-1][2], 1.0)):
                out.append((" ".join(str(v[0]) for v in run).upper(),
                            (run[0][1], min(v[2] for v in run), run[-1][3], max(v[4] for v in run))))
                run = []
            if w is not None:
                run.append(w)
                done.add(id(w))
    return out


def _find(boxes: Sequence[Any]) -> List[Box]:
    text = [str(w[0]).upper().strip(":") for w in boxes]
    if not any(re.fullmatch(r"LEGENDS?|SYMBOLS?|KEY", t) for t in text) \
            or not any(_SAYS_DOOR.search(t) for t in text):
        return []
    lines = _lines(boxes)
    out: List[Box] = []
    for words, (hx0, hy0, hx1, hy1) in lines:
        if not _HEAD.fullmatch(words):
            continue
        under = sorted((b for w, b in lines if b[1] >= hy1 - 1 and hx0 - LEFT_PT <= b[0] <= hx1 + RIGHT_PT
                        and not _HEAD.fullmatch(w)), key=lambda b: b[1])
        rows: List[Box] = []
        low = hy1
        for b in under:                                     # row after row, until the legend ends
            if b[1] - low > ROW_PT:
                break
            rows.append(b)
            low = max(low, b[3])
        for w, b in lines:
            if b not in rows or not _SAYS_DOOR.search(w):
                continue
            y = (b[1] + b[3]) / 2
            others = [(r[1] + r[3]) / 2 for r in rows if abs(r[0] - b[0]) <= 12 and abs((r[1] + r[3]) / 2 - y) > 14]
            top = max([y - HALF_PT, hy1] + [(y + o) / 2 for o in others if o < y])
            foot = min([y + HALF_PT] + [(y + o) / 2 for o in others if o > y])
            out.append((hx0 - LEFT_PT, top, b[0] - 1.0, foot))
    return out


def samples(page) -> List[Box]:
    """The places a door or a door tag of a legend is drawn in. Read once a page."""
    kept = getattr(page, "_legend_samples", None)
    if kept is not None:
        return kept
    from lib import plan_tag_symbols as pts
    try:
        got = _find(pts.word_frame(page)[0] or [])
    except AttributeError:                                  # a page that cannot give its words as boxes
        return []
    got = [b for b in got if any(_in(d.get("rect"), b) for d in page.drawings)]
    try:
        page._legend_samples = got
    except AttributeError:
        pass
    return got


def _in(rect, box: Box) -> bool:
    return bool(rect) and box[0] <= rect[0] and box[1] <= rect[1] and rect[2] <= box[2] and rect[3] <= box[3]


def without_samples(page):
    """The page as its plan reads it: no sample door, no sample tag."""
    if getattr(page, "_plan_only", None) is not None:
        return page._plan_only
    here = samples(page)
    if not here or not hasattr(page, "_drawings") or not hasattr(page, "_word_boxes"):
        return page
    out = copy.copy(page)
    for name in ("_tag_symbols_cache", "_door_walls", "_door_openings", "_door_swings", "_drawn_swings", "_opening_ink",
                 "_proven_schedule_regions", "_layered_words"):
        out.__dict__.pop(name, None)
    out._drawings = [d for d in page.drawings if not any(_in(d.get("rect"), b) for b in here)]
    out._word_boxes = [w for w in page.directed_word_boxes if not any(_in(tuple(w[1:5]), b) for b in here)]
    out._words = None
    out._plan_only = out
    page._plan_only = out
    return out
