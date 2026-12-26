"""THE WIDTH PRINTED AT A DOOR, in every way an office writes it.

    door_sizes(boxes) -> (sizes, unread)

    sizes   [{"n": 1 | 2 (leaves the text itself says; None when it says nothing), "width": inches, "sure": bool,
              "at": (x, y), "text": str}]
    unread  [((x, y), text)] - a length stands there and no form known here reads it

36"   2'-8"   2'-8" x 6'-8"   32"x80"   2868   2/8   32" W.   32 IN.   2 FT 8 IN   (2)30"   2-30"   PR. 30"   30" PAIR
(2)2'-6"   32" S.C.   32" H.M.

`sure` is False for a form that is also something else on a plan (a length alone in feet and inches is a dimension,
four figures are a room or a phone): it is a door's width only where a door is drawn that wide. Two lengths in feet and
inches (2'-11" x 6'-0") are how a ROOM's size is written: they are a door's only when the second is a height doors are
made in and the first a width doors are made in, and never under a room's name ("room": it could be either). A length
with another word after it (48" MIN. CLEAR SPACE) is a clearance and is left out, and so is a length with a dimension's
line drawn at it (`sheet_sizes`). Pure: words and lines in, numbers out."""
from __future__ import annotations

import math
import re
from collections import defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

_SAME = str.maketrans({"\u201d": '"', "\u201c": '"', "\u2033": '"', "\u2019": "'", "\u2018": "'", "\u2032": "'", "\u00d7": "X",
                       "\u2013": "-", "\u2014": "-"})
_IN = r'(?:"|\'\'| ?IN\b\.?| ?INCH(?:ES)?\b)'
_LEN = r"(?:(?P<{0}ft>\d{{1,2}}) ?' ?-? ?(?P<{0}rest>\d{{1,2}})(?: ?(?P<{0}num>\d)/(?P<{0}den>\d{{1,2}}))? ?(?:\"|''|IN\b\.?)?|" \
       r"(?P<{0}in>\d{{1,3}})(?: (?P<{0}num2>\d)/(?P<{0}den2>\d{{1,2}}))? ?" + _IN + r")"
_MANY = r"(?:\((?P<n>[1-4])\) ?|(?P<n2>2) ?- ?(?=[1-9]\d ?\")|(?P<pair>PR\.?|PAIR)(?: OF)? )?"
#: what a door is made of and its rating, written after its width
_KIND = r"S\.?C\.?|H\.?C\.?|H\.?M\.?|F\.?R\.?|W\.?D\.?|WOOD|METAL|STEEL|ALUM\.?|GLASS|GL\.?"
_AFTER = r"(?P<after>(?: ?(?:W\.?|WIDE|DOORS?|DR\.?|LEAF|LEAVES|PR\.?|PAIR|" + _KIND + r")(?![A-Z]))*)"
_SIZE = re.compile("^" + _MANY + _LEN.format("w") + r"(?: ?W\.?)?(?P<by> ?X ?" + _LEN.format("h") + r" ?H?\.?)?" + _AFTER + "$")
_BARE = re.compile(r"^(?P<w>\d{2}) ?X ?(?P<h>\d{2})$")
#: feet and inches run together, the width and then the height: 2868 is 2'-8" by 6'-8"
_FOUR = re.compile(r"^(?P<ft>[1-9])(?P<rest>\d|1[01])(?P<h>66|68|70|76|80|84|90)$")
#: feet and inches with a stroke or a dash between them: 2/8 is 2'-8", 2/8 x 6/8 its height too
_FT_IN = re.compile(r"^(?P<ft>[1-9])(?P<by>[/-])(?P<rest>\d|1[01])(?: (?P<num>[1-9]|1[1-5])/(?P<den>2|4|8|16))?(?: ?X ?(?P<hft>[6-9])(?P=by)(?P<hrest>\d|1[01]))?$")
#: a length in words before its marks, and what is said after a length that is a clear width or a cased opening's
_FEET = re.compile(r"(?<=\d) ?(?:FT|FEET|FOOT)\b\.?")
_CLEARANCE = re.compile(r"^(?:MIN\.?|MAX\.?)? ?(?:CLR\.?|CLEAR|C\.?O\.?)$")
_METRIC = re.compile(r"^\d{3,4} ?MM\.?$")
#: the heights doors are made in, and a door's width that is no even number (inches)
DOOR_HEIGHTS = (78, 80, 82, 84, 86, 88, 90, 92, 94, 96, 108, 120)
ODD_WIDTHS = (15.0,)
#: a height that makes the length before it a door's width (inches)
HEIGHT_IN = (72.0, 120.0)
#: a door's leaf, or a pair's two leaves together (inches)
WIDTH_IN = (10.0, 124.0)
#: words of one text stand no further apart than this, in letter heights
GAP = 0.75
_LENGTH = re.compile(r"\d ?[\"']")


def _inches(m, p: str) -> float:
    if m[p + "ft"] is not None:
        part = int(m[p + "num"]) / int(m[p + "den"]) if m[p + "num"] and int(m[p + "den"]) else 0.0
        return 12.0 * int(m[p + "ft"]) + int(m[p + "rest"]) + part
    part = int(m[p + "num2"]) / int(m[p + "den2"]) if m[p + "num2"] and int(m[p + "den2"]) else 0.0
    return int(m[p + "in"]) + part


def read_size(text: str) -> Optional[Dict[str, Any]]:
    """{"n", "width", "sure"} of one text, or None when it is no length. A width no door has is a length all the same
    ("width" None)."""
    t = " ".join(_FEET.sub("'", str(text or "").upper().translate(_SAME)).split())
    m = _SIZE.match(t)
    if m:
        w = _inches(m, "w")
        n = int(m["n"]) if m["n"] else 2 if m["n2"] or m["pair"] or re.search(r"\bP(?:R|AIR)\b", m["after"] or "") else None
        if m["by"] and not HEIGHT_IN[0] <= _inches(m, "h") <= HEIGHT_IN[1]:
            return {"n": n, "width": None, "sure": False}                       # a room, a shaft, a window
        if m["by"] and m["wft"] is not None and m["hft"] is not None:
            # feet and inches by feet and inches is a room's size first
            made = w if n else w / 2 if w > 48 else w
            if _inches(m, "h") not in DOOR_HEIGHTS or made % 2 and made not in ODD_WIDTHS:
                return {"n": n, "width": None, "sure": False}
            if not n and not (m["after"] or "").strip():
                return {"n": n, "width": w if WIDTH_IN[0] <= w <= WIDTH_IN[1] else None, "sure": False, "room": True}
        sure = m["wft"] is None or bool(n or m["by"] or (m["after"] or "").strip())
    elif m := _BARE.match(t):
        if not HEIGHT_IN[0] <= int(m["h"]) <= HEIGHT_IN[1]:
            return None
        w, n, sure = float(m["w"]), None, False
    elif m := _FOUR.match(t):
        w, n, sure = 12.0 * int(m["ft"]) + int(m["rest"]), None, False
    elif m := _FT_IN.match(t):              # (2-6 1/2: the half inch is a part of it, never a second length)
        w, n, sure = 12.0 * int(m["ft"]) + int(m["rest"]) + (int(m["num"]) / int(m["den"]) if m["num"] else 0.0), None, False
    else:
        return None
    return {"n": n, "width": w if WIDTH_IN[0] <= w <= WIDTH_IN[1] else None, "sure": sure}


def _runs(boxes: Sequence[Any]) -> List[List[Any]]:
    """The words of the page in lines of text, each in the order it is read, level or turned."""
    rows: Dict[Tuple[str, int], List[Any]] = defaultdict(list)

    def frame(w):
        way = str(w[5]) if len(w) > 5 else "ltr"
        if way in ("ttb", "btt"):
            s = 1 if way == "ttb" else -1
            return way, (w[1] + w[3]) / 2, *sorted((s * w[2], s * w[4])), max(w[3] - w[1], 1.0)
        return "ltr", (w[2] + w[4]) / 2, w[1], w[3], max(w[4] - w[2], 1.0)
    for w in boxes:
        way, line, a, b, tall = frame(w)
        rows[(way, int(line // 4))].append((line, a, b, tall, w))
    out, done = [], set()
    for way, k in sorted(rows):
        todo = sorted((x for j in (k - 1, k, k + 1) for x in rows.get((way, j), ())), key=lambda x: x[1])
        for i, first in enumerate(todo):
            if id(first[4]) in done:
                continue
            run = [first]
            done.add(id(first[4]))
            for x in todo[i + 1:]:
                if x[1] - run[-1][2] > GAP * run[-1][3]:
                    break
                if id(x[4]) not in done and abs(x[0] - run[-1][0]) <= 0.35 * run[-1][3] \
                        and x[1] - run[-1][2] >= -0.3 * run[-1][3]:
                    run.append(x)
                    done.add(id(x[4]))
            out.append(run)
    return [[x[4] for x in r] for r in out]


#: a word of a name, and the words that are said of a door
_NAME = re.compile(r"^[A-Z][A-Z./&'-]*[A-Z.]$|^(?:W/D|W\.?I\.?C\.?)$")
_DOOR_WORD = re.compile(r"^(?:DOORS?|DR\.?|LEAF|LEAVES|PAIR|PR\.?|ENTRY|ENTRANCE|EXIT|EGRESS|TYPE|TYP\.?|SIZE|NEW|EXIST(?:ING)?\.?|WIDE|"
                        r"SLID(?:ING|ER)|POCKET|BI-?FOLD|FOLDING|BY-?PASS|" + _KIND + r")$")


def _under_a_name(size: Sequence[Any], names: Sequence[Any]) -> bool:
    """A name is written right over the size, on the line above it: it is the size of what is named there, a room."""
    x0, y0, x1, y1 = _box(size)
    turned = str(size[0][5]) in ("ttb", "btt") if len(size[0]) > 5 else False
    tall = max((x1 - x0) if turned else (y1 - y0), 1.0)
    for w in names:
        across, off = (min(w[4], y1) - max(w[2], y0), max(w[1] - x1, x0 - w[3])) if turned else \
            (min(w[3], x1) - max(w[1], x0), y0 - w[4])
        if across > 0 and -0.6 * tall <= off <= 1.2 * tall and (turned or (w[2] + w[4]) / 2 < y0 + 0.2 * tall):
            return True
    return False


def named_there(boxes: Sequence[Any], outline: Sequence[float]) -> bool:
    """A name is written right over or right under this outline: the number in it is that room's."""
    x0, y0, x1, y1 = outline
    for w in boxes:
        t = str(w[0]).strip().upper()
        if not _NAME.match(t) or len(t) < 3 or _DOOR_WORD.match(t):
            continue
        tall = max(min(w[3] - w[1], w[4] - w[2]), 1.0)
        if min(w[3], x1) - max(w[1], x0) > 0 and -0.3 * tall <= max(y0 - w[4], w[2] - y1) <= 1.0 * tall:
            return True
    return False


def door_sizes(boxes: Sequence[Any]) -> Tuple[List[Dict[str, Any]], List[Tuple[Tuple[float, float], str]]]:
    """The door widths printed on the page, and the lengths that could not be read."""
    sizes: List[Dict[str, Any]] = []
    unread: List[Tuple[Tuple[float, float], str]] = []
    names = [w for w in boxes if _NAME.match(str(w[0]).strip().upper()) and not _DOOR_WORD.match(str(w[0]).strip().upper())]
    for run in _runs(boxes):
        words = [str(w[0]).strip() for w in run]
        if not any(re.search(r"\d", w) for w in words):
            continue
        i = 0
        while i < len(run):
            got = None
            for j in range(min(len(run), i + 6), i, -1):                       # the longest text that reads as one size
                got = read_size(" ".join(words[i:j]))
                if got:
                    break
            said = " ".join(words[i:]).upper()
            if _METRIC.match(said):
                unread.append((_middle(run[i:]), words[i]))                    # a length no form here turns to inches
                break
            if not got:
                follows = i + 1 < len(run) and re.match(r"[A-Za-z]", words[i + 1])
                if _LENGTH.search(words[i].translate(_SAME)) and not follows and not re.fullmatch(r'\d/\d+ ?"?', words[i]):
                    unread.append((_middle(run[i:i + 1]), words[i]))
                i += 1
                continue
            # a word that carries the length on makes it a clearance or a dimension
            if j < len(run) and re.match(r"[A-Za-z]", words[j]):
                if got["sure"] and _CLEARANCE.match(" ".join(words[j:]).upper()):
                    unread.append((_middle(run[i:j]), words[i]))               # the clear width of what is drawn there
                    break
                i = j + 1
                continue
            if got.get("room") and _under_a_name(run[i:j], names):
                got["width"] = None
            if got["width"] is not None:
                sizes.append(dict(got, at=_middle(run[i:j]), text=" ".join(words[i:j]), box=_box(run[i:j])))
            i = j
    return sizes, unread


def sheet_sizes(page, boxes: Sequence[Any]):
    """`door_sizes` of a page, without the texts that stand at a dimension's own line. Read once a page."""
    kept = getattr(page, "_door_sizes", None)
    if kept is None or kept[0] is not page.drawings or kept[1] is not boxes and kept[1] != boxes:
        sizes, unread = door_sizes(boxes)
        asked = [t["box"] for t in sizes if not t["sure"]] + [b for _p, _t, b in _unread_boxes(boxes, unread)]
        on = dimensions(page.drawings, asked)
        sizes = [t for t in sizes if t["sure"] or t["box"] not in on]
        unread = [(p, t) for p, t, b in _unread_boxes(boxes, unread) if b not in on]
        kept = (page.drawings, boxes, (sizes, unread))
        page._door_sizes = kept
    return kept[2]


def _unread_boxes(boxes: Sequence[Any], unread):
    """(place, text, box) of every length no form reads."""
    by = {(_middle([w]), str(w[0]).strip()): _box([w]) for w in boxes}
    return [(p, t, by.get((p, t), (p[0] - 8, p[1] - 4, p[0] + 8, p[1] + 4))) for p, t in unread]


#: a dimension's line runs this close to its number, and its ends stand this far off at most (in letter heights)
LINE_OFF, ENDS_OFF = 1.7, 16.0


def dimensions(drawings, texts: Sequence[Tuple[float, float, float, float]]) -> set:
    """Those of `texts` (boxes) that are a dimension's number: a line runs along the text, over it, under it or broken
    by it, and carries a slash across it or an arrow's barbs at its end."""
    if not texts:
        return set()
    cell, lines, strokes = 32.0, defaultdict(list), defaultdict(list)
    tall = max(min(b[2] - b[0], b[3] - b[1]) for b in texts)
    wanted, by_ends = set(), set()
    for b in texts:
        h = max(min(b[2] - b[0], b[3] - b[1]), 1.0)
        for got, r in ((wanted, 3 * h), (by_ends, ENDS_OFF * h)):
            got.update((i, j) for i in range(int((b[0] - r) // cell), int((b[2] + r) // cell) + 1)
                       for j in range(int((b[1] - r) // cell), int((b[3] + r) // cell) + 1))
    for d in drawings:
        for it in d.get("items") or []:
            if it[0] != "l":
                continue
            p, q = it[1], it[2]
            n = math.hypot(q[0] - p[0], q[1] - p[1])
            if 1.0 <= n <= 2.5 * tall:
                k = int((p[0] + q[0]) / 2 // cell), int((p[1] + q[1]) / 2 // cell)
                if k in by_ends:
                    strokes[k].append((p[0], p[1], q[0], q[1], n))
            if n >= tall:
                steps = int(n // cell) + 1
                for k in {(int((p[0] + (q[0] - p[0]) * i / steps) // cell), int((p[1] + (q[1] - p[1]) * i / steps) // cell))
                          for i in range(steps + 1)} & wanted:
                    lines[k].append((p[0], p[1], q[0], q[1], n))
    out = set()
    for b in texts:
        wide, high = b[2] - b[0], b[3] - b[1]
        h, x, y = max(min(wide, high), 1.0), (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        r = 3 * h
        near = {ln for i in range(int((b[0] - r) // cell), int((b[2] + r) // cell) + 1)
                for j in range(int((b[1] - r) // cell), int((b[3] + r) // cell) + 1) for ln in lines.get((i, j), ())}
        for x0, y0, x1, y1, n in near:
            ux, uy = (x1 - x0) / n, (y1 - y0) / n
            if wide > 1.4 * high and abs(uy) > 0.2 or high > 1.4 * wide and abs(ux) > 0.2:
                continue                                                # it crosses the text
            along, off = (x - x0) * ux + (y - y0) * uy, abs((x - x0) * uy - (y - y0) * ux)
            if off > LINE_OFF * h or not -max(wide, high) <= along <= n + max(wide, high):
                continue
            if _has_ends(strokes, cell, (x0, y0, ux, uy, n), (x, y), h):
                out.add(b)
                break
    return out


def _has_ends(strokes, cell: float, line, at: Tuple[float, float], h: float) -> bool:
    """A slash through the line, or an arrow's barb from its end, within reach of its number."""
    x0, y0, ux, uy, n = line
    r = ENDS_OFF * h
    for i in range(int((at[0] - r) // cell), int((at[0] + r) // cell) + 1):
        for j in range(int((at[1] - r) // cell), int((at[1] + r) // cell) + 1):
            for ax, ay, bx, by, m in strokes.get((i, j), ()):
                slant = abs((bx - ax) * ux + (by - ay) * uy) / m
                (pa, oa), (pb, ob) = [((px - x0) * ux + (py - y0) * uy, (py - y0) * ux - (px - x0) * uy)
                                      for px, py in ((ax, ay), (bx, by))]
                slash = 0.35 <= slant <= 0.92 and abs(oa + ob) <= 0.25 * h and -1.0 <= (pa + pb) / 2 <= n + 1.0
                tip, tail = ((pa, oa), (pb, ob)) if abs(oa) <= abs(ob) else ((pb, ob), (pa, oa))
                barb = 0.8 <= slant <= 0.998 and abs(tip[1]) <= 0.1 * h and min(abs(tip[0]), abs(tip[0] - n)) <= 0.15 * h \
                    and abs(tail[1]) >= 0.08 * h and -0.2 * h <= tail[0] <= n + 0.2 * h
                if slash or barb:
                    return True
    return False


def _box(ws: Sequence[Any]) -> Tuple[float, float, float, float]:
    return min(w[1] for w in ws), min(w[2] for w in ws), max(w[3] for w in ws), max(w[4] for w in ws)


def _middle(ws: Sequence[Any]) -> Tuple[float, float]:
    return (min(w[1] for w in ws) + max(w[3] for w in ws)) / 2, (min(w[2] for w in ws) + max(w[4] for w in ws)) / 2
