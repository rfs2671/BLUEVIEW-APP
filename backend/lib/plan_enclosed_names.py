"""THE NAME PRINTED IN THE SAME ENCLOSED PLACE AS A FIGURE THAT HAS NO NAME OF ITS OWN.

A row of bicycle spaces prints "15 SF" in each, and "BICYCLE PARKING" once across them all. The figure has no name over or under
it, but asking a person which room it is would be asking what the drawing says. So the place the figure stands in is closed off
by the drawing's own lines (flooded from the figure), and the names whose print reaches into it are read:

  one name, of a space that is no room    listed with that reason, never asked, never counted (and so are the spaces beside it
                                          in the row with the same figure and no name in them)
  one name, of a room                     asked, with that name first: the figure may be a closet's that prints no name, and a guess
                                          never beats a tag
  anything else                           asked, with the names printed there (or, when the place is not closed, nearest) first

A name is made of the closed lists' words from end to end. A line that mixes one of them with a word the lists do not hold
("TENANT STORAGE", "PROVIDE BIKE RACK") may be another name: with it in the place nothing is proven.
"""
from __future__ import annotations

import re
from typing import Any, List, Optional, Sequence, Tuple

#: spaces that are no room: their area is never added to the rooms'
NO_ROOM_WORDS = frozenset("PARKING DRIVEWAY YARD COURT COURTYARD GARDEN SIDEWALK AREAWAY PLANTER PLANTING RAMP LOADING".split())
#: ... and what may stand beside them without making a room of it
_BESIDE = frozenset("REAR FRONT SIDE INDOOR OUTDOOR AREA SPACE SPACES BERTH".split())
_PART = re.compile(r"^(?:#?\d{0,2}[A-Z]?|[/&\-])$")
#: how far round a figure the drawing is looked at, and how fine (text heights)
REACH, STEP = 30.0, 1 / 9
#: a name further than this from a figure whose place is not closed is not offered (text heights)
NEAR = 9.0
#: the way from a figure to the name is at least this share of the place's own width, and begins this near to them (text heights)
OPEN, WALK = 0.6, 1.5
#: a name reaches into a place when this much of its print is inside it (a letter over the line is not in the next room)
INSIDE = 0.12


def _parts(name: str) -> List[str]:
    return [w for w in re.split(r"[\s/&\-]+", str(name).upper()) if w.strip("(),.:#")]


def _word(w: str) -> str:
    return w.strip("(),.:")


def is_no_room(name: str) -> bool:
    """"BICYCLE PARKING", "REAR YARD": a space of the closed list, and nothing in the name says it is a room."""
    ws = {_word(w) for w in _parts(name)}
    return bool(ws & NO_ROOM_WORDS) and not ws & {"ROOM", "RM", "GARAGE", "OFFICE", "STORAGE"}


def _known(name: str) -> Optional[bool]:
    """True: a name of the closed lists' words alone. None: it holds one of them and a word they do not. False: no name."""
    from lib import plan_areas as A
    names = A._NAME_ROOM_WORDS | A._SHORT_ROOM_WORDS | NO_ROOM_WORDS
    ws = [w if w in names else _word(w) for w in _parts(name)]
    if not any(w in names for w in ws):
        return False
    return True if all(w in names or w in _BESIDE or _PART.match(w) for w in ws) else None


def _names(words: Sequence[tuple]) -> List[Tuple[str, List[tuple], Optional[bool]]]:
    """[(a line of print, or two that are one name, its words, _known)] for every line with a word of the lists."""
    from lib import plan_areas as A
    left = sorted((w for w in words if w[5] == "ltr" and re.search(r"[A-Za-z/&#]", w[0]) and not A._DIM_WORD.match(w[0])), key=lambda w: (w[1], w[2]))
    lines: List[List[tuple]] = []
    for w in left:
        h = w[4] - w[2]
        to = next((ln for ln in lines if abs(ln[-1][4] - w[4]) <= 0.15 * h and abs((ln[-1][4] - ln[-1][2]) - h) <= 0.15 * h
                   and -0.3 * h <= w[1] - ln[-1][3] <= h), None)
        to.append(w) if to is not None else lines.append([w])
    text = lambda ln: " ".join(w[0].upper() for w in ln)  # noqa: E731
    lines.sort(key=lambda ln: ln[0][2])
    out: List[List[tuple]] = []
    for ln in lines:                                    # "BICYCLE" over "PARKING", centred: one name in two lines
        h, mid = ln[0][4] - ln[0][2], ln[0][1] + ln[-1][3]
        over = next((o for o in out if _known(text(o)) and _known(text(ln)) and 0 <= ln[0][2] - o[-1][4] <= 0.6 * h
                     and abs((o[-1][4] - o[-1][2]) - h) <= 0.15 * h and abs(o[0][1] + o[-1][3] - mid) <= 1.5 * h), None)
        over.extend(ln) if over is not None else out.append(list(ln))
    got = [(text(ln), ln, _known(text(ln))) for ln in out]
    got += [(w[0].upper(), [w], None) for w in words if w[5] != "ltr" and _known(w[0]) is not False]    # (print turned on its side)
    return [g for g in got if g[2] is not False]


def _segments(drawings: Sequence[dict], win: Sequence[float]) -> List[Tuple[float, float, float, float]]:
    """The visible lines of the drawing that cross the window; a curve as its chords. A white path hides or shows nothing."""
    out = []
    for d in drawings:
        r = d["rect"]
        if r[2] < win[0] or r[0] > win[2] or r[3] < win[1] or r[1] > win[3]:
            continue
        if d.get("colour") and min(d["colour"]) >= 250:
            continue
        for it in d["items"]:
            if it[0] == "l":
                out.append((*it[1], *it[2]))
            elif it[0] == "c":
                p0, p1, p2, p3 = it[1:5]
                pts = [tuple((1 - t) ** 3 * p0[k] + 3 * (1 - t) ** 2 * t * p1[k] + 3 * (1 - t) * t * t * p2[k] + t ** 3 * p3[k] for k in (0, 1))
                       for t in (i / 6 for i in range(7))]
                out += [(*a, *b) for a, b in zip(pts, pts[1:])]
    return out


def _without_dimensions(segs: Sequence[tuple], words: Sequence[tuple], h: float) -> List[tuple]:
    """The lines without the dimension lines: a dimension line runs across a place and closes nothing off. It is one only when the
    drawing shows it: two slanting ticks on it, and the printed dimension beside it, along it, between the two."""
    from lib import plan_areas as A
    ticks = [((a[0] + a[2]) / 2, (a[1] + a[3]) / 2) for a in segs
             if 0.3 * h <= max(abs(a[2] - a[0]), abs(a[3] - a[1])) <= 2.5 * h and 0.6 <= abs(a[2] - a[0]) / max(1e-6, abs(a[3] - a[1])) <= 1.6]
    dims = [w for w in words if A._DIM_WORD.match(w[0])]
    out = []
    for a in segs:
        flat, up = abs(a[3] - a[1]) <= 0.05 * h, abs(a[2] - a[0]) <= 0.05 * h
        k = 0 if flat else 1                            # along x, or along y
        lo, hi = sorted((a[k], a[k + 2]))
        if flat == up or hi - lo < h:
            out.append(a)
            continue
        across = a[1 - k]
        on = sorted(t[k] for t in ticks if abs(t[1 - k] - across) <= 0.15 * h and lo - 0.3 * h <= t[k] <= hi + 0.3 * h)
        mine = [(w[1 + k] + w[3 + k]) / 2 for w in dims if (w[5] == "ltr") == flat
                and abs((w[2 - k] + w[4 - k]) / 2 - across) <= 1.6 * ((w[4] - w[2]) if flat else (w[3] - w[1]))]
        if not any(p < m < q and q - p >= h for p, q in zip(on, on[1:]) for m in mine):
            out.append(a)
    return out


def place_of(drawings: Sequence[dict], box: Sequence[float], words: Sequence[tuple] = ()):
    """(the mask of the place the figure stands in, its corner, the cell's size), or None when lines do not close it off."""
    import numpy as np
    from PIL import Image, ImageDraw
    from scipy import ndimage
    h = max(3.0, box[3] - box[1])
    cx, cy, s = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2, h * STEP
    win = (cx - REACH * h, cy - REACH * h, cx + REACH * h, cy + REACH * h)
    n = int((win[2] - win[0]) / s)
    img = Image.new("1", (n, n), 0)
    d = ImageDraw.Draw(img)
    near = [w for w in words if w[1] < win[2] and w[3] > win[0] and w[2] < win[3] and w[4] > win[1]]
    for x0, y0, x1, y1 in _without_dimensions(_segments(drawings, win), near, h):
        d.line([((x0 - win[0]) / s, (y0 - win[1]) / s), ((x1 - win[0]) / s, (y1 - win[1]) / s)], fill=1)
    lab, _k = ndimage.label(~np.array(img, dtype=bool))             # (cells touch by their sides: a slanting line holds)
    j0, i0, j1, i1 = (int((v - w) / s) for v, w in zip(box, (win[0], win[1], win[0], win[1])))
    on = np.unique(lab[i0:i1 + 1, j0:j1 + 1])
    on = on[on > 0]
    if not len(on):
        return None
    mask = np.isin(lab, on)
    if mask[0].any() or mask[-1].any() or mask[:, 0].any() or mask[:, -1].any():
        return None
    return mask, (win[0], win[1]), s


def _inside(place, words: Sequence[tuple]) -> bool:
    mask, (x, y), s = place
    a = got = 0
    for w in words:
        i0, i1, j0, j1 = int((w[2] - y) / s), int((w[4] - y) / s) + 1, int((w[1] - x) / s), int((w[3] - x) / s) + 1
        if i1 <= 0 or j1 <= 0:
            a += (i1 - i0) * (j1 - j0)
            continue
        cut = mask[max(0, i0):i1, max(0, j0):j1]
        a, got = a + (i1 - i0) * (j1 - j0), got + int(cut.sum())
    return bool(a) and got / a >= INSIDE


def _gap(a: Sequence[float], words: Sequence[tuple]) -> float:
    b = (min(w[1] for w in words), min(w[2] for w in words), max(w[3] for w in words), max(w[4] for w in words))
    return (max(b[0] - a[2], a[0] - b[2], 0) ** 2 + max(b[1] - a[3], a[1] - b[3], 0) ** 2) ** 0.5


def _one_space(place, box: Sequence[float], words: Sequence[tuple], h: float) -> bool:
    """The figure and the name stand in ONE open space: the way between them is nowhere much narrower than the space is wide. A closet
    that opens into a yard through a doorway is in the same closed-off place, and is another space. What stands free inside (the circle
    round a space's number) is walked round."""
    import numpy as np
    from scipy import ndimage
    mask, (x, y), s = place
    free = ndimage.binary_fill_holes(mask)
    wide = ndimage.distance_transform_edt(free)
    room = ndimage.label(wide >= OPEN * wide.max())[0]

    def near(boxes) -> set:
        """The wide parts of the place that a short walk from the print reaches."""
        at = np.zeros_like(mask)
        for b in boxes:
            at[max(0, int((b[1] - y) / s)):max(0, int((b[3] - y) / s) + 1), max(0, int((b[0] - x) / s)):max(0, int((b[2] - x) / s) + 1)] = True
        got = ndimage.binary_dilation(at & free, mask=free, iterations=max(1, int(WALK * h / s)))
        return set(np.unique(room[got])) - {0}
    return bool(near([box]) & near([w[1:5] for w in words]))


def _size(place) -> Tuple[float, float, float]:
    """(top, width, height) of a place."""
    import numpy as np
    mask, (_x, y), s = place
    i, j = np.nonzero(mask)
    return y + float(i.min()) * s, float(j.max() - j.min()) * s, float(i.max() - i.min()) * s


def settle(page: Any, words: Sequence[tuple], unread: Sequence[Any]) -> Tuple[List[Any], List[Any]]:
    """(still unread, no room of its own) of the figures `unread` (lib.plan_areas.PrintedArea). Those still unread carry `near`, the
    names a question offers first."""
    from lib import plan_areas as A
    if not unread:
        return [], []
    names = _names(words)
    figs = [(b, last) for b, last, _v in A.sf_figures(words)]
    try:
        drawings = getattr(page, "drawings", None) or []
    except Exception:                                   # a page whose lines cannot be read proves no place
        drawings = []
    still, left = [], []
    spaces, bare = [], []                               # [(the figure, its place's size)]
    for p in unread:
        h = max(3.0, p.box[3] - p.box[1])
        own = next(((b, last) for b, last in figs if abs(b[1] - p.box[0]) < 1 and abs(b[2] - p.box[1]) < 1), None)
        box = (p.box[0], p.box[1], own[1][3] if own else p.box[2], p.box[3])
        close = [g for g in names if _gap(box, g[1]) <= REACH * h]
        place = place_of(drawings, box, words) if drawings and close else None
        there = [g for g in close if place is not None and _inside(place, g[1])]
        sure = sorted({g[0] for g in there if g[2]}, key=lambda n: min(_gap(box, g[1]) for g in there if g[0] == n))
        nameless = p.unread.endswith("with no room name read beside it")
        if nameless and len(sure) == 1 and all(g[2] for g in there) and is_no_room(sure[0]) and _one_space(place, box, [w for g in there for w in g[1]], h):
            p.name, p.unread, p.left = sure[0], "", "space"
            p.why = f"{p.value:g} SF stands under \"{p.name}\", which is no room"
            left.append(p)
            spaces.append((p, _size(place)))
            continue
        nearest = sorted((g for g in close if g[2] and _gap(box, g[1]) <= NEAR * h), key=lambda g: _gap(box, g[1]))
        p.near = list(dict.fromkeys(sure or [g[0] for g in nearest]))[:2]
        still.append(p)
        if nameless and place is not None and not there:
            bare.append((p, _size(place)))
    # A ROW OF LIKE SPACES: the name is printed once in the middle of the row, and its print does not reach the outer ones, which are
    # drawn to the same size and in line with the one it does reach
    more = True
    while more:
        more = False
        for p, size in list(bare):
            h = max(3.0, p.box[3] - p.box[1])
            of = next((q for q, its in spaces if q.value == p.value and abs(q.box[1] - p.box[1]) <= 0.3 * h and abs(q.box[0] - p.box[0]) <= NEAR * h
                       and all(abs(a - b) <= 0.5 * h for a, b in zip(size, its))), None)
            if of is not None:
                p.name, p.unread, p.left, p.near = of.name, "", "space", ()
                p.why = f"{p.value:g} SF stands in the same row of spaces as \"{of.name}\", which is no room"
                left.append(p)
                spaces.append((p, size))
                bare = [b for b in bare if b[0] is not p]
                still = [q for q in still if q is not p]
                more = True
    return still, left


__all__ = ["settle", "is_no_room", "place_of", "NO_ROOM_WORDS"]
