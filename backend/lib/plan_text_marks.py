"""EQUIPMENT TAGS THE PICTURE READER MISSED AND THE FILE ITSELF PRINTS.

The equipment pass reads a mechanical sheet's tags from its picture (lib.plan_takeoff.sweep), because many offices draw
their tags as outlines. A picture reader misses a tag here and there: one that a duct line touches, one that sits close to
another word. Where the file also prints its tags as text, the text says every one of them exactly, so a tag that the
picture reader has no read for is taken from the text.

ONLY A TAG THAT STANDS ALONE. The picture reader gives a line of print as one read ("PROVIDE PTAC-7 AT ..." is one line and
no tag), and the file gives it word by word. So a word counts only when no other word stands beside it on its own line, and
only when the page shows ink there: text that is hidden on the sheet is no tag a person could see.

A place where the picture reader read ANOTHER tag of the schedule is left as it was read: two readings disagree there, and
nothing here decides it.

Pure over a lib.plan_page.PlanPage. A sheet with no text layer (tags drawn as outlines) gives nothing, and its reads stay
exactly what they were.
"""
from __future__ import annotations

import logging
import re
from typing import Any, List, Sequence, Tuple

#: the shape of an equipment tag: letters, a hyphen, a number ("PTAC-7", "ERV-1A")
_MARK = re.compile(r"^[A-Z]{1,6}-\d{1,3}[A-Z]?$")
#: a word this near the next one on the same line (in text heights) is part of a line of print
BESIDE = 1.2
#: ... and is lettered at its size: a room's name in larger letters behind a tag is another print
SAME_LINE = 1.2
#: ... and stands level with it: its top and bottom together are off by less than this many text heights
LEVEL = 0.6
#: the share of a tag's box that is dark where the tag can be seen
INK = 0.03

logger = logging.getLogger(__name__)
Box = Tuple[float, float, float, float]


def _alone(w: Sequence[Any], words: Sequence[Sequence[Any]]) -> bool:
    """no other word on its line, in the direction the word is written"""
    x0, y0, x1, y1 = (float(v) for v in w[1:5])
    across = x1 - x0 >= y1 - y0
    h = (y1 - y0) if across else (x1 - x0)
    for o in words:
        if o is w:
            continue
        a0, b0, a1, b1 = (float(v) for v in o[1:5])
        if not across:                          # written up the sheet: the line runs the other way
            gap, off = max(b0 - y1, y0 - b1), abs(a0 - x0) + abs(a1 - x1)
        else:
            gap, off = max(a0 - x1, x0 - a1), abs(b0 - y0) + abs(b1 - y1)
        oh = (b1 - b0) if across else (a1 - a0)
        if off < LEVEL * h and gap < BESIDE * h and max(oh, h) <= SAME_LINE * max(min(oh, h), 0.1):
            return False
    return True


def _seen(page: Any, box: Box) -> bool:
    try:
        hist = page.render(box, 100).convert("L").histogram()
    except Exception:
        return False
    return sum(hist[:140]) >= INK * max(1, sum(hist))


def printed(page: Any, right_edge: float) -> List[Tuple[str, Box]]:
    """[(tag, box)]: every tag-shaped word the file prints alone on its line, left of the title block."""
    words = list(getattr(page, "directed_word_boxes", None) or [])
    out: List[Tuple[str, Box]] = []
    for w in words:
        t = str(w[0]).strip().upper()
        if _MARK.match(t) and (float(w[1]) + float(w[3])) / 2 <= right_edge and _alone(w, words):
            out.append((t, tuple(float(v) for v in w[1:5])))
    return out


def with_text(reads: Sequence[Tuple[str, float, float, Box]], page: Any, right_edge: float) -> List[Tuple[str, float, float, Box]]:
    """The picture's reads, and after them each tag the file prints where the picture has no read of a tag."""
    out = list(reads)
    marks = [(str(r[0]).upper().replace(" ", ""), r[3]) for r in reads if re.search(r"[A-Z]{1,6}-?\d", str(r[0]).upper())]
    for tag, b in printed(page, right_edge):
        cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        h = min(b[2] - b[0], b[3] - b[1])
        if any(o[0] - h <= cx <= o[2] + h and o[1] - h / 2 <= cy <= o[3] + h / 2 for _t, o in marks):
            continue                            # read there already, as this tag or as another
        if _seen(page, b):
            out.append((tag, cx, cy, b))
    return out


def on_sheet(reads: Any, page: Any, segs: Any) -> Any:
    """with_text() for a sheet of the pass, up to its title block as the picture reader is (plan_takeoff.sweep). The picture
    reader's own labels stand whatever happens here: a sheet it could read is never lost to this second look."""
    if not getattr(page, "directed_word_boxes", None):
        return reads
    try:
        from lib.plan_cells import title_block_edge
        return with_text(list(reads or []), page, title_block_edge(segs, page.width, page.height))
    except Exception:
        logger.warning("the tags a sheet prints as text were not looked at", exc_info=True)
        return reads
