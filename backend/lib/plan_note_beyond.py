"""THE LINES OF A RISER'S NOTE THAT STAND HIGHER OR LOWER THAN ITS TAG.

A note is looked for beside its tag, within the tag's own height. A note of three lines, or one whose first line stands level with the tag, goes on above or
under that: 1-1/2" HW RISER / UP TO ABOVE & / DN TO BELOW beside a small tag gave UP TO ABOVE & alone, and a pipe that comes through the slab read as one that
starts on the floor.

A line belongs to the note when it is lettered as high as the note, stands at the step of its lines, begins (or, at the left of a tag, ends) where the note does,
is beside no other tag, and says something of a pipe or carries on the line before it. A line that may say a way and cannot be read whole is kept as it was read,
so that the way is asked and not taken from half a note.

Page in, plain data out."""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, Sequence, Tuple

from lib import plan_note_wraps as W
from lib import plan_sleeve_sizes as Z
from lib import plan_stroke_text as T

logger = logging.getLogger(__name__)

#: how many lines a note may go on for, each way; how far two lines stand apart (in letter heights, edge to edge); how alike in height they are; how well their ends line up
MOST, STEP, ALIKE, IN_LINE = 3, 1.3, 0.2, 0.7
#: no line of a note is longer than this (in letter heights)
LONG = 45.0

Box = Tuple[float, float, float, float]


def _block(polys: Sequence, side: str) -> Tuple[Optional[Box], float]:
    """(the box of the whole letters nearest the tag, how high they are). A line that stands only partly within the tag's height leaves pieces of letters there: they count for nothing."""
    pieces = [T.box(p) for p in T.joined([pl for pl in polys if pl])]
    if not pieces:
        return None, 0.0
    tall = sorted(b[3] - b[1] for b in pieces)
    h = tall[int(0.75 * (len(tall) - 1))]
    if h <= 0:
        return None, 0.0
    s = 1 if side == "right" else -1
    order = sorted((b for b in pieces if abs(b[3] - b[1] - h) <= ALIKE * h), key=lambda b: b[0] if s > 0 else -b[2])
    got = [order[0]]
    for b in order[1:]:
        if (b[0] - max(q[2] for q in got) if s > 0 else min(q[0] for q in got) - b[2]) > (T.BLOCK_GAP + 1.0) * h:        # a mark that is no whole letter may stand between
            break
        got.append(b)
    return (min(b[0] for b in got), min(b[1] for b in got), max(b[2] for b in got), max(b[3] for b in got)), h


def _line_at(near: Sequence[Tuple[Box, Any]], bx: Box, h: float, up: bool, side: str) -> Optional[Tuple[List, Box]]:
    """The lettering of the next line over (or under) the box, when it is set as the lines of the note are."""
    lo, hi = (bx[1] - (STEP + 1.0 + ALIKE) * h, bx[1] - 0.05 * h) if up else (bx[3] + 0.05 * h, bx[3] + (STEP + 1.0 + ALIKE) * h)
    band = [(b, pl) for b, pl in near if lo <= b[1] and b[3] <= hi]
    whole = [b for b in band if abs(b[0][3] - b[0][1] - h) <= ALIKE * h]          # strokes as high as a letter show where the line stands
    if not whole:
        return None
    first = max(whole, key=lambda b: b[0][3]) if up else min(whole, key=lambda b: b[0][1])
    y0, y1 = first[0][1], first[0][3]
    row = sorted(((b, pl) for b, pl in band if y0 - 0.3 * h <= b[1] and b[3] <= y1 + 0.3 * h), key=lambda q: q[0][0])
    groups: List[List] = []
    for q in row:
        if groups and q[0][0] <= max(b[2] for b, _pl in groups[-1]) + T.BLOCK_GAP * h:
            groups[-1].append(q)
        else:
            groups.append([q])
    for g in groups:
        out = (min(b[0] for b, _p in g), min(b[1] for b, _p in g), max(b[2] for b, _p in g), max(b[3] for b, _p in g))
        if out[2] - out[0] <= LONG * h and (abs(out[0] - bx[0]) <= IN_LINE * h or side == "left" and abs(out[2] - bx[2]) <= IN_LINE * h):
            return [pl for _b, pl in g], out
    return None


def read(sheet: Any, tag: dict, polys: Dict[str, Sequence], leaders: Sequence[dict], tags: Sequence[dict], in_a_tag: Sequence[bool], nearer) -> Dict[str, Tuple[List[str], List[str], List[str]]]:
    """{side: (the lines over the note's own, top to bottom, its own, the lines under it)}. `polys`: the strokes of the note within the tag's height; `nearer(side, x, y)`:
    whether a line that begins there stands beside another tag."""
    import numpy as np
    out: Dict[str, Tuple[List[str], List[str], List[str]]] = {}
    a = sheet.stroke_arrays()
    ends = {(round(p[0], 1), round(p[1], 1)) for t in tags for ld in t.get("leaders") or () for p in ld.get("path") or ()} | {(round(p[0], 1), round(p[1], 1)) for ld in leaders for p in ld["path"]}
    for side, pls in polys.items():
        bx, h = _block(pls, side) if pls else (None, 0.0)
        if bx is None or h < 2.0:
            continue
        span = (MOST * (STEP + 1.5)) * h
        near = [(T.box([sheet.strokes[k][0]]), sheet.strokes[k][0]) for k in np.nonzero(a["own"] & ~a["empty"] & (a["x1"] >= bx[0] - LONG * h) & (a["x0"] <= bx[2] + LONG * h) & (a["y0"] >= bx[1] - span) & (a["y1"] <= bx[3] + span)
                                                                                        & (a["x1"] - a["x0"] <= 3 * h) & (a["y1"] - a["y0"] <= 1.4 * h))[0].tolist() if not in_a_tag[k]]
        near = [(b, pl) for b, pl in near if not (len(pl) == 2 and all((round(p[0], 1), round(p[1], 1)) in ends for p in pl))]
        got: Dict[bool, List[str]] = {True: [], False: []}
        for up in (True, False):
            at = bx
            for _k in range(MOST):
                line = _line_at(near, at, h, up, side)
                if line is None or nearer(1 if side == "right" else -1, line[1][0] if side == "right" else line[1][2], (line[1][1] + line[1][3]) / 2):
                    break
                text = " ".join(T.read_block(line[0])).strip()
                if sum(ch.isalnum() for ch in text) < 2 and "?" not in text:
                    break
                got[up].append(text)
                at = line[1]
        mine = [pl for b, pl in near if bx[0] - h <= b[0] and b[2] <= bx[2] + 2 * h and bx[1] - 0.2 * h <= b[1] and b[3] <= bx[3] + 0.2 * h]
        have = {id(pl) for pl in pls}
        cut = any(id(pl) not in have and (b[1] < tag["y"] - tag["r"] or b[3] > tag["y"] + tag["r"]) for b, pl in near if any(pl is q for q in mine))
        if got[True] or got[False] or cut:                         # the edge of the tag's height may run through the letters of the note's own first or last line
            out[side] = (got[True][::-1], T.read_block(mine), got[False])
    return out


def _of_a_pipe(t: str) -> bool:
    p = Z.parse_line(t)
    return bool(p and (p["inches"] or p["service"])) or W.names_a_pipe(t)


def joined(note: Optional[Dict[str, List[str]]], more: Optional[Dict[str, Tuple[Sequence[str], Sequence[str], Sequence[str]]]]) -> Optional[Dict[str, List[str]]]:
    """The note's lines with those that `read` found over and under them, as far as each of them is one of the note."""
    if not note or not more:
        return note
    out = dict(note)
    for side, (over, own, under) in more.items():
        ls = list(own)
        if not out.get(side) or not any(Z.parse_line(x) or W.names_a_pipe(x) for x in ls):
            continue                                               # what stands level with the tag is no note of a pipe
        for x in reversed(over):
            if not (_of_a_pipe(x) and (W.carries_on(x, ls[0]) or Z.parse_line(x)) or "?" in x and Z.may_say(x)):
                break
            ls.insert(0, x)
        for x in under:
            if not (W.carries_on(ls[-1], x) or _of_a_pipe(x) or (Z.parse_line(x) or {}).get("ways") or "?" in x and Z.may_say(x)):
                break
            ls.append(x)
        if len(ls) > len(own) or sum(x.count("?") for x in ls) <= sum(str(x).count("?") for x in out[side]):
            out[side] = ls
    return out


__all__ = ["read", "joined"]
