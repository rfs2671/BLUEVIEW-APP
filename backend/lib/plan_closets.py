"""WHOSE CLOSET IT IS: a closet belongs to the room its door opens toward, and its area is its own, never that room's.

The door is one the app reads already (lib.plan_door_leaves: a leaf, its hinge, the swing drawn round it). Its leaf stands open on one
side of the doorway: that side is where it opens. Every doorway read so is shut with a line, so a place is closed off by walls and doors,
and two places are looked at:

  the closet's own    exactly one door on it, whose every leaf stands outside it
  the one outside     the names printed in it: exactly one, of a room

A place with only a figure is a closet when all of that holds, it is no larger and no deeper than one, is drawn to its printed area,
prints no word or letter of what it is ("HWH", "W/D", an elevator's "E") and opens to a room, not to a corridor.

Anything else is no answer, with the reason: no door read, two doors, a door that slides or whose swing is not certain, one that swings
in (a bath's, a machine room's), a place outside that is not closed, that prints no name, or two.
"""
from __future__ import annotations

import logging
import math
import re
from collections import Counter, namedtuple
from typing import Any, Dict, List, Optional, Sequence, Tuple

from lib import plan_enclosed_names as _round

#: how far round the closet the drawing is looked at (inches), and how fine
REACH_IN, STEP_IN = 260.0, 0.75
#: a doorway's line is drawn this much longer at each end (inches): the frame stands between the hinge and the wall
FRAME_IN = 3.0
#: from a doorway's line to the closet through the wall it stands in (inches)
WALL_IN = 14.0
#: a door whose side is not certain is on the closet when it stands this near to it: a partition between them (inches)
THIN_WALL_IN = 7.0
#: an unnamed place larger than this is not taken for a closet (square feet): the smallest full bathroom is larger
CLOSET_SF = 30.0
#: ... nor one deeper than this: a small bathroom, whose fixtures are drawn and not named, is (inches)
DEEP_IN = 42.0
#: ... nor one whose drawn size is not its printed area's
SIZE_OFF = 0.25

#: an open leaf stands at least this far off its doorway's line, and nothing of it further than this on the other side (inches)
OPEN_IN, SIDE_IN = 6.0, 3.0

log = logging.getLogger(__name__)
#: words that say how large a place is, not what it is
_UNIT = frozenset(("SF", "S.F", "SQ", "FT", "SQFT", "SQ.FT", "NET", "GROSS"))
Answer = namedtuple("Answer", "room why likely")            # likely: the room to offer first in a question, or ""
#: a place labelled "CL." and larger than this is a room or a corridor with a centre line in it (square feet)
LABELLED_SF = 60.0
#: a place off one of these is as often a shaft, a meter or a janitor's closet: asked
SHARED = frozenset("CORRIDOR HALL HALLWAY LOBBY STAIR STAIRS VESTIBULE PASSAGE".split())
CLOSET_WORDS = frozenset("CL CLO CLOS CLOSET WIC W.I.C".split())


def is_closet(name: str) -> bool:
    ws = [w.strip("(),:#").rstrip(".") for w in str(name).upper().replace("WALK-IN", "").replace("WALK IN", "").split()]
    ws = [w for w in ws if w and not w.isdigit()]
    return bool(ws) and all(w in CLOSET_WORDS for w in ws)


def one_name(name: str) -> str:
    """A closet by one name however it is printed: "CL.", "CLO" and "CLOSET #2" are CLOSET, CLOSET and CLOSET #2; "WALK-IN CLOSET" and
    "W.I.C." are WIC. So a label and a list or a table that print it differently are one closet. Any other name as it is."""
    if not is_closet(name):
        return name
    s = str(name).upper()
    n = next((w.strip("(),:.") for w in s.split() if any(c.isdigit() for c in w)), "")
    return ("WIC" if re.search(r"WALK|\bW\.?I\.?C\b", s) else "CLOSET") + (f" {n}" if n else "")


def _doorway(o: Dict[str, Any], ppi: float) -> Optional[tuple]:
    """(one end of the doorway, the other, the way it opens, how far the open leaves reach), or None when any of it is not certain:
    the doorway is the line between a pair's two hinges, or the one gap in the wall a single door's hinge stands at; every leaf stands
    open on one side of it. A panel that slides stands in the wall's own line, on no side."""
    if o["sliding"] or o.get("half") or o.get("mate") or o["kind"] not in (None, "uneven", "folding"):
        return None
    if o["n"] == 2 and o["hinges"] and o["kind"] != "folding":
        ways = [tuple(o["hinges"])]
    else:
        ways = []
        for p, q in o["doorways"]:
            if o["kind"] is None and not (o["leaves"][0].get("hinge") and min(math.dist(o["leaves"][0]["hinge"], e) for e in (p, q)) <= 4.0 * ppi
                                          and abs(math.dist(p, q) - o["leaves"][0]["len"]) <= 6.0 * ppi):
                continue
            if not any(max(min(math.dist(p, a), math.dist(p, b)), min(math.dist(q, a), math.dist(q, b))) <= 4.0 * ppi for a, b in ways):
                ways.append((p, q))
    if len(ways) != 1:
        return None
    (p, q), n = ways[0], math.dist(*ways[0])
    if n < 1:
        return None
    nx, ny = -(q[1] - p[1]) / n, (q[0] - p[0]) / n
    off = [(e[0] - p[0]) * nx + (e[1] - p[1]) * ny for lf in o["leaves"] for e in (lf["a"], lf["b"])]
    if max(off) < -min(off):
        nx, ny, off = -nx, -ny, [-v for v in off]
    if max(off) < OPEN_IN * ppi or min(off) < -SIDE_IN * ppi:
        return None
    return p, q, (nx, ny), max(off)


class Doors:
    """The doors of one sheet, and its lines with every doorway shut."""

    def __init__(self, page: Any, words: Sequence[tuple]):
        from lib import plan_door_leaves as dl
        self.words, self.shut, self.other = words, [], []
        self.ppi = dl.page_scale(page, words) if getattr(page, "drawings", None) else None
        self.drawings = page.drawings if self.ppi else []
        found = dl.openings(page, words, self.ppi) if self.ppi else []
        for o in found:
            way = _doorway(o, self.ppi)
            self.shut.append(way) if way else self.other.append(o["box"])
        if self.shut:                                   # (a swing drawn for a leaf that was not read is a door all the same)
            self.other += [o["box"] for o in dl.unread_doors(page, found, self.ppi, words)]
        self.names = _round._names(words)


def _doors(page: Any, words: Sequence[tuple]) -> Doors:
    """The doors of a sheet, read once for it."""
    got = getattr(page, "_closet_doors", None)
    if got is None:
        got = Doors(page, words)
        try:
            page._closet_doors = got
        except AttributeError:                          # (a page that keeps nothing: read again)
            pass
    return got


def _sheet(d: Doors, at: Tuple[float, float]):
    """(the places round `at` numbered, the corner, the cell)."""
    import numpy as np
    from PIL import Image, ImageDraw
    from scipy import ndimage
    r, s = REACH_IN * d.ppi, STEP_IN * d.ppi
    win = (at[0] - r, at[1] - r, at[0] + r, at[1] + r)
    n = int(2 * r / s)
    img = Image.new("1", (n, n), 0)
    draw = ImageDraw.Draw(img)

    def line(a, b):
        draw.line([((a[0] - win[0]) / s, (a[1] - win[1]) / s), ((b[0] - win[0]) / s, (b[1] - win[1]) / s)], fill=1)
    near = [w for w in d.words if w[1] < win[2] and w[3] > win[0] and w[2] < win[3] and w[4] > win[1]]
    hs = sorted(w[4] - w[2] for w in near if w[5] == "ltr")
    segs = _round._segments(d.drawings, win)
    for x0, y0, x1, y1 in _round._without_dimensions(segs, near, hs[len(hs) // 2] if hs else 9.0):
        line((x0, y0), (x1, y1))
    for h, e, _way, _far in d.shut:
        n_ = math.dist(h, e)
        ux, uy = (e[0] - h[0]) / n_ * FRAME_IN * d.ppi, (e[1] - h[1]) / n_ * FRAME_IN * d.ppi
        line((h[0] - ux, h[1] - uy), (e[0] + ux, e[1] + uy))
    lab, _k = ndimage.label(~np.array(img, dtype=bool))
    edge = set(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]])))
    return lab, (win[0], win[1]), s, edge


def _cell(sheet, p) -> int:
    lab, (x, y), s, _e = sheet
    i, j = int((p[1] - y) / s), int((p[0] - x) / s)
    return int(lab[i, j]) if 0 <= i < lab.shape[0] and 0 <= j < lab.shape[1] else 0


def _numbered(g: tuple, words: Sequence[tuple]) -> str:
    """The name with the number printed right after it: "BEDROOM" "2" is BEDROOM 2."""
    last = g[1][-1]
    h = last[4] - last[2]
    n = next((w for w in words if w[5] == last[5] == "ltr" and re.fullmatch(r"\d{1,2}[A-Z]?", w[0]) and abs(w[4] - last[4]) <= 0.2 * h
              and abs((w[4] - w[2]) - h) <= 0.2 * h and 0 <= w[1] - last[3] <= 0.8 * h), None)
    unit = n and any(w[0].upper().startswith(("SF", "S.F", "SQ")) and abs(w[4] - n[4]) <= 0.2 * h and 0 <= w[1] - n[3] <= h for w in words)
    return f"{g[0]} {n[0]}" if n and not unit else g[0]


def of_place(d: Doors, box: Sequence[float], sf: Optional[float] = None, most: Optional[float] = None) -> Answer:
    """The room whose closet the place round `box` (a printed name or figure) is. `sf`: the printed area of one with no name; `most`: a
    place drawn larger than this is no closet."""
    import numpy as np
    from scipy import ndimage
    if not d.ppi:
        return Answer("", "the doors on this sheet could not be read", "")
    sheet = _sheet(d, ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2))
    lab, (x, y), s, edge = sheet
    on = lab[int((box[1] - y) / s):int((box[3] - y) / s) + 1, int((box[0] - x) / s):int((box[2] - x) / s) + 1]
    own = set(np.unique(on)) - {0}
    if not own or own & edge:
        return Answer("", "the lines round it do not close it off", "")
    mask = np.isin(lab, list(own))
    if most is not None and mask.sum() * STEP_IN ** 2 / 144 > most:
        return Answer("", TOO_LARGE, "")
    off = ""
    if sf is not None:
        if sf > CLOSET_SF or any(re.fullmatch("[A-Za-z]", w[0].strip(".,:()")) and _round._inside((mask, (x, y), s), [w]) for w in d.words) or any(_round._inside((mask, (x, y), s), [w]) for w in d.words
                                 if len(re.findall("[A-Za-z]", w[0])) > 1 and w[0].upper().strip(".,:()0123456789") not in _UNIT):
            return Answer("", "it prints what it is, or is larger than a closet", "")
        drawn = ndimage.binary_fill_holes(mask).sum() * STEP_IN ** 2 / 144
        deep = min(np.ptp(v) for v in np.nonzero(mask)) * STEP_IN
        off = "it is not drawn to its printed area" if abs(drawn - sf) > SIZE_OFF * sf else "it is deeper than a closet" if deep > DEEP_IN else ""

    big = {int(k) for k, c in enumerate(np.bincount(lab.ravel())) if k and c * STEP_IN ** 2 >= 144}      # (a wall's inside is no place)

    def touches(p, n) -> bool:
        """The first place met from the doorway's line that way is the closet."""
        for k in np.arange(1.0, WALL_IN, STEP_IN):
            c = _cell(sheet, (p[0] + n[0] * k * d.ppi, p[1] + n[1] * k * d.ppi))
            if c in own or c in big:
                return c in own
        return False
    mine = []
    for h, e, n, far in d.shut:
        at = [(h[0] + (e[0] - h[0]) * t, h[1] + (e[1] - h[1]) * t) for t in (0.3, 0.5, 0.7)]
        sides = {way for way, m in (("out", (-n[0], -n[1])), ("in", n)) if any(touches(p, m) for p in at)}
        if sides:
            mine.append((h, e, n, far, sides))
    pad = THIN_WALL_IN * d.ppi
    for b in d.other:
        i0, i1, j0, j1 = (max(0, int(v / s)) for v in (b[1] - pad - y, b[3] + pad - y, b[0] - pad - x, b[2] + pad - x))
        if mask[i0:i1, j0:j1].any():
            return Answer("", "a door on it slides, or its swing is not certain", "")
    if len(mine) != 1:
        return Answer("", "two doors open on it" if mine else "no door of it was read", "")
    h, e, n, far, sides = mine[0]
    if sides != {"out"}:
        return Answer("", "its door swings into it", "")
    outside = {_cell(sheet, (h[0] + (e[0] - h[0]) * t + n[0] * (far + k * d.ppi), h[1] + (e[1] - h[1]) * t + n[1] * (far + k * d.ppi)))
               for k in np.arange(3.0, 9.0, STEP_IN) for t in (0.3, 0.5, 0.7)}                     # just past the open leaves
    outside -= {0}
    if not outside or outside & own:
        return Answer("", "the place outside its door is not clear", "")
    room = (np.isin(lab, list(outside)), (x, y), s)
    there = [g for g in d.names if _round._inside(room, g[1])]
    names = sorted({_numbered(g, d.words) for g in there})
    rooms = [n for n in names if not is_closet(n) and not _round.is_no_room(n)]
    likely = rooms[0] if len(rooms) == 1 else ""
    if outside & edge:
        return Answer("", "the room outside its door is not closed off", likely)
    if len(names) != 1 or not likely or not all(g[2] for g in there):
        return Answer("", "the room outside its door prints no name" if not names else "more than one name is printed outside its door", likely)
    if sf is not None and not off and set(likely.split()) & SHARED:
        off = "its door opens to a space the building shares"
    return Answer("" if off else likely, off, likely)


#: answers of of_place that do not show a closet's door: the word may stand in a schedule's box or beside a line it names
TOO_LARGE = "it is larger than a closet"
NOT_SHOWN = (TOO_LARGE, "the lines round it do not close it off", "no door of it was read", "the doors on this sheet could not be read")


def without_area(page: Any, words: Sequence[tuple], tables: Sequence[Any] = ()) -> List[Dict[str, Any]]:
    """THE CLOSETS A PLAN LABELS AND PRINTS NO AREA FOR: one row of the sheet that says how many and which rooms they open to, never a
    number. "CL." is how a centre line is marked too, so a label counts when a door of that very place is read, or when it is lettered
    like one that has such a door. [] when there is none. `tables`: the rows of the apartment table, whose words are no labels."""
    from lib.plan_areas import REFUSED, ROOM, sf_figures
    ltr = [w for w in words if w[5] == "ltr"]
    names = [(g[0], g[1]) for g in _round._names(words) if is_closet(g[0])]
    names += [("CL", [w]) for w in ltr if w[0].upper() == "CL" and not any(v is not w and abs(v[4] - w[4]) <= 0.3 * (w[4] - w[2]) and
                                                                          -0.6 * (w[4] - w[2]) <= max(v[1] - w[3], w[1] - v[3]) <= 0.6 * (w[4] - w[2]) for v in ltr)]
    if not names:
        return []
    figs = [(b[1], b[2], last[3], b[4]) for b, last, _v in sf_figures(words)]
    found = []
    for name, ws in names:
        b = (min(w[1] for w in ws), min(w[2] for w in ws), max(w[3] for w in ws), max(w[4] for w in ws))
        h = ws[0][4] - ws[0][2]
        cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        if any(f[0] < b[2] + h and f[2] > b[0] - h and f[1] - b[3] <= 2 * h and b[1] - f[3] <= 2 * h for f in figs) \
                or any(t.box[0] <= cx <= t.box[2] and t.box[1] <= cy <= t.box[3] for t in tables):
            continue
        found.append((name, b, h))
    if not found:
        return []
    try:
        doors = _doors(page, words)
        got = [(name, h, of_place(doors, b, most=None if re.search("CLOSET|W", name) else LABELLED_SF)) for name, b, h in found] if doors.shut else []
    except Exception:
        log.warning("the closets with no printed area could not be looked at", exc_info=True)
        return []
    proved = {(name, round(h, 1)) for name, h, a in got if a.why not in NOT_SHOWN}
    mine = [a for name, h, a in got if (name, round(h, 1)) in proved]
    if not mine:
        return []
    n, to = len(mine), Counter(a.room for a in mine if a.room)
    said = [f"{k} open{'s' if k == 1 else ''} to {r}" for r, k in sorted(to.items(), key=lambda v: (-v[1], v[0]))]
    if n > sum(to.values()):
        said.append(f"for {n - sum(to.values())} the door does not say which room")
    return [{"scope": ROOM, "unit": None, "name": "CLOSET", "printed": None, "printed_text": f"{n} x {found[0][0]}", "printed_box": None,
             "gross_printed": None, "gross_text": "", "computed": None, "viewport": None, "status": REFUSED, "diff_pct": None, "closets": n,
             "why": f"no area is printed for {n} closet{'' if n == 1 else 's'} on this plan ({', '.join(said)})"}]


def name_of(room: str) -> str:
    return f"CLOSET OF {room}"


def settle(page: Any, rooms: Sequence[Any], unread: Sequence[Any], listed: Sequence[str]) -> Tuple[List[Any], List[Any], Dict[tuple, str]]:
    """(the rooms, still unread, {a closet's box: why it is that room's}) of a sheet's figures (lib.plan_areas.PrintedArea): a printed
    closet, and a figure with no name in a place that is one, are called "CLOSET OF" the room. A name the apartment table lists too
    stays as it is, because the two are paired by it; and where the table lists closets, a figure with no name may be one of its rows,
    so it is asked and not counted beside it."""
    named = [p for p in rooms if is_closet(p.name) and p.name not in listed]
    bare = [] if any(is_closet(n) for n in listed) else [p for p in unread if p.value <= CLOSET_SF and p.unread.endswith("with no room name read beside it")]
    if not named and not bare:
        return list(rooms), list(unread), {}
    try:
        doors = _doors(page, page.directed_word_boxes)
        got = {id(p): of_place(doors, p.box, None if p in named else p.value) for p in named + bare} if doors.shut else {}
    except Exception:                                   # one more reading: without it every figure stays as it was
        log.warning("whose closet it is could not be read", exc_info=True)
        got = {}
    said: Dict[tuple, str] = {}
    found = []
    for p in named + bare:
        a = got.get(id(p))
        if a and a.room:
            p.name = name_of(a.room)
            said[tuple(round(v, 1) for v in p.box)] = ("" if p in named else "no name is printed on it; ") + f"its door opens toward {a.room}"
            if p in bare:
                p.unread, p.near = "", ()
                found.append(p)
        elif a and a.likely and p in bare:
            p.near = [name_of(a.likely), *p.near][:3]
    return list(rooms) + found, [p for p in unread if not any(p is q for q in found)], said
