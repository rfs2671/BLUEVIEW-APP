"""PIPE SIZES FROM A RISER DIAGRAM: for each riser a diagram names, the size printed at its pipe between two floor lines, by service.

A riser diagram draws each floor as a long line with the floor's name at its end, and each riser as an upright line through them. Read here:
  - the floor lines, by their own names, and the diagrams a sheet holds (a column of names that starts again at the roof is the next diagram);
  - the riser tags: a circle or a box with a bar, a letter over a number (or a number over letters);
  - the upright pipes, joined over the gaps of their line type, and where one steps aside and goes on without a gap;
  - the sizes, printed as text or drawn as strokes.

WHOSE A SIZE IS, the drawing says: the mark (a small box, a tick, a leader) that crosses the pipe, or its place right beside ONE upright pipe, with no other
pipe as near, upright or level. A size as near to a branch as to the riser is nobody's. A size that names a service is only of a pipe of that service.

Nothing is carried further than the drawing carries it: `through` says for each slab what the storeys under and over it print, and where the size is from.

Pure but for the page it is given: no project, no sheet number and no pipe size is known here."""
from __future__ import annotations

import logging
import math
import re
from collections import defaultdict
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from lib import plan_clash_holes as H
from lib import plan_sleeve_sizes as Z
from lib import plan_sleeve_titles as N
from lib import plan_stroke_text as T

logger = logging.getLogger(__name__)

Box = Tuple[float, float, float, float]

#: the longest gap in one line of a line type (its dashes, the letters set into it, the jump over a crossing line), points
GAP_PT = 15.0
#: an upright line is a pipe from this length on; a floor line runs over this share of the sheet's width
PIPE_PT, FLOOR_SHARE = 26.0, 0.25
#: lines whose places differ by less stand in one line
SAME_X = 0.6
#: a size stands beside its pipe within this many of its letter heights, and any other pipe must be this much farther off
BESIDE, FARTHER = 1.1, 1.8
#: ends that meet
MEET_PT = 1.6
#: what a diagram's title says it draws -> the services of its pipes
_DRAWS = ((r"\bWATER\b|\bDOMESTIC\b", ("cold water", "hot water", "hot water return")), (r"\bSANITARY\b|\bSOIL\b|\bWASTE\b|\bVENT\b|\bDRAINAGE\b", ("sanitary", "vent")),
          (r"\bSTORM\b|\bLEADERS?\b|\bRAIN\b", ("storm",)), (r"\bGAS\b", ("gas",)), (r"\bSPRINKLERS?\b|\bSTANDPIPES?\b|\bFIRE\b", ("sprinkler",)))
_TITLE = re.compile(r"\bRISERS?\b(?!\s*(?:DIAGRAMS?\s*)?(?:FOR|SEE)\b)")
#: letters of a tag that name the service themselves
TAG_SERVICE = {"S": "sanitary", "V": "vent", "ST": "storm", "SD": "storm", "RL": "storm", "W": "hot water", "HW": "hot water", "DHW": "hot water", "CW": "cold water", "DCW": "cold water", "HWR": "hot water return",
               "DHWR": "hot water return", "G": "gas", "SP": "sprinkler", "STP": "sprinkler", "CFP": "sprinkler", "TCR": "sprinkler", "FP": "sprinkler", "SPR": "sprinkler"}
_SIZE = re.compile(r"^[-\s]*(?:(?:(\d{1,2})[\s-]+)?(\d{1,2})/(\d{1,2})|(\d{1,2}))\s*\"\s*[ØO]?\s*([A-Z&/]{1,6})?\s*(?:[(?][\d.]+\s?G[PF][MH][)?]?)?$")


# ── what is drawn ──────────────────────────────────────────────────────────

class _Line:
    """A straight run of one line, upright or level: its place, where it goes, and its parts."""
    __slots__ = ("at", "lo", "hi", "parts", "ids")

    def __init__(self, at, parts, ids):
        self.at, self.parts, self.ids = at, parts, set(ids)
        self.lo, self.hi = min(p[0] for p in parts), max(p[1] for p in parts)

    @property
    def length(self) -> float:
        return self.hi - self.lo

    @property
    def dashed(self) -> bool:
        if len(self.parts) < 5:
            return False
        ink = sorted(b - a for a, b in self.parts)
        return ink[len(ink) // 2] <= 30.0 and sum(ink) <= 0.9 * self.length

    def covers(self, v: float, more: float = 0.0) -> bool:
        return self.lo - more <= v <= self.hi + more


def _polys(page) -> List[dict]:
    """Every stroked drawing of the page as polylines: [{"polys", "box", "style", "n"}]."""
    out = []
    for d in page.drawings:
        if d.get("filled") and not d.get("width"):
            continue
        polys: List[List[Tuple[float, float]]] = []
        curved = False
        for it in d["items"]:
            pts = [it[1], it[2]] if it[0] == "l" else [tuple(sum(w * p[a] for w, p in zip(_bez(t), it[1:5])) for a in (0, 1)) for t in (0.0, 0.25, 0.5, 0.75, 1.0)]
            curved = curved or it[0] != "l"
            if polys and math.dist(polys[-1][-1], pts[0]) < 1e-3:
                polys[-1] += [tuple(p) for p in pts[1:]]
            else:
                polys.append([tuple(p) for p in pts])
        out.append({"polys": polys, "box": T.box(polys), "style": (round(float(d.get("width") or 0), 2), d.get("layer") or "", d.get("colour")), "curved": curved})
    return out


def _bez(t: float) -> Tuple[float, float, float, float]:
    u = 1 - t
    return u * u * u, 3 * u * u * t, 3 * u * t * t, t * t * t


def _straight(ink: Sequence[dict], skip: set, along: int) -> List[_Line]:
    """The straight lines of the drawing in one direction (`along`: 1 upright, 0 level), each joined over the gaps of its line type."""
    segs = []
    for i, d in enumerate(ink):
        if i in skip:
            continue
        for pl in d["polys"]:
            for p, q in zip(pl, pl[1:]):
                if abs(p[1 - along] - q[1 - along]) <= 0.35 and abs(p[along] - q[along]) >= 1.2:
                    segs.append(((p[1 - along] + q[1 - along]) / 2, min(p[along], q[along]), max(p[along], q[along]), i))
    segs.sort()
    out: List[_Line] = []
    cols: List[List[tuple]] = []
    for s in segs:
        if cols and s[0] - cols[-1][-1][0] <= 0.25 and s[0] - cols[-1][0][0] <= SAME_X:
            cols[-1].append(s)
        else:
            cols.append([s])
    for col in cols:
        col.sort(key=lambda s: s[1])
        run: List[tuple] = []
        hi = 0.0
        for s in col + [None]:
            if s is not None and (not run or s[1] - hi <= GAP_PT):
                hi = max(hi, s[2]) if run else s[2]
                run.append(s)
                continue
            if run:
                parts: List[List[float]] = []
                for r in run:
                    if parts and r[1] <= parts[-1][1] + 0.3:
                        parts[-1][1] = max(parts[-1][1], r[2])
                    else:
                        parts.append([r[1], r[2]])
                long = max(b - a for a, b in parts)
                ln = _Line(sum(r[0] * (r[2] - r[1]) for r in run) / sum(r[2] - r[1] for r in run), parts, [r[3] for r in run])
                if ln.length >= PIPE_PT and (long >= 9.0 or len(parts) >= 4):
                    out.append(ln)
            run = [s] if s is not None else []
            hi = s[2] if s is not None else 0.0
    return out


class _Near:
    """Boxes by place, so that a look around a point does not walk the sheet."""

    def __init__(self, boxes: Iterable[Tuple[int, Box]], cell: float = 40.0):
        self.cell, self.by = cell, defaultdict(list)
        self.box: Dict[int, Box] = {}
        for i, b in boxes:
            self.box[i] = b
            for cx in range(int(b[0] // cell), int(b[2] // cell) + 1):
                for cy in range(int(b[1] // cell), int(b[3] // cell) + 1):
                    self.by[(cx, cy)].append(i)

    def look(self, x0, y0, x1, y1) -> List[int]:
        got = {i for cx in range(int(x0 // self.cell), int(x1 // self.cell) + 1) for cy in range(int(y0 // self.cell), int(y1 // self.cell) + 1) for i in self.by.get((cx, cy), ())}
        return sorted(i for i in got if self.box[i][0] <= x1 and self.box[i][2] >= x0 and self.box[i][1] <= y1 and self.box[i][3] >= y0)


# ── what is printed ────────────────────────────────────────────────────────

def _turn(b: Box) -> Box:
    """A box of a line that reads upward, as it stands when the sheet is turned so that the line reads across."""
    return -b[3], b[0], -b[1], b[2]


def _parse(text: str) -> Optional[Dict[str, Any]]:
    """{"inches", "service" | None, "text"} of a size as a riser diagram prints it: 2" CW, 1 1/2", 4" (101 GPM). None for a size of something else (4" FD)."""
    t = re.sub(r"\s+", " ", str(text)).strip().upper()
    m = _SIZE.match(t)
    if not m:
        return None
    v = Z.inches(f"{m.group(1) + '-' if m.group(1) else ''}{m.group(2)}/{m.group(3)}" if m.group(2) else m.group(4))
    if v not in Z.NOMINAL:
        return None
    word = (m.group(5) or "").strip("&/")
    if word and word not in Z._SERVICE:
        return None
    return {"inches": v, "service": Z._SERVICE.get(word) if word else None, "text": Z.said(v) + (f" {word}" if word else "")}


#: a size and right behind it the mark of a fixture: 3"AD-1, 4" FD, 4" C.F.R.D. Which marks a job has, its plans say; no list of them is kept here
_MARKED = re.compile(r'^((?:\d{1,2}[\s-]+)?\d{1,2}/\d{1,2}|\d{1,2})\s*"\s?([A-Z](?:\.?[A-Z]){1,5})\.?(?:-?(\d{1,2}[A-Z]?))?$')


def mark_of(text: Any) -> Optional[str]:
    """The mark of a fixture as one spelling: "C.F.R.D" and "CFRD" are one, "AD-1" and "AD1" are one; None for what is no mark."""
    m = re.fullmatch(r"([A-Z](?:\.?[A-Z]){1,5})\.?(?:-?(\d{1,2}[A-Z]?))?", re.sub(r"\s+", "", str(text or "")).upper())
    return m.group(1).replace(".", "") + (f"-{m.group(2)}" if m.group(2) else "") if m else None


def sized_mark(text: Any) -> Optional[Dict[str, Any]]:
    """{"mark", "inches", "text"} of a fixture's mark with its size in front (3"AD-1); None for anything else, and for a service (3" CW)."""
    m = _MARKED.match(re.sub(r"\s+", " ", str(text)).strip().upper())
    v = Z.inches(re.sub(r"\s+", "-", m.group(1))) if m else None
    if v not in Z.NOMINAL or not m.group(3) and m.group(2).replace(".", "") in {**Z._SERVICE, **TAG_SERVICE}:
        return None
    mark = mark_of(m.group(2) + (m.group(3) or ""))
    return {"mark": mark, "inches": v, "text": f"{Z.said(v)} {mark}"} if mark else None


def _stroke_notes(ink: Sequence[dict], near: _Near, marks: Optional[List[dict]] = None) -> Tuple[List[dict], set]:
    """The sizes lettered in strokes, each found by its inch mark and read whole; and the drawings they are made of. Into `marks` the sizes that stand in
    front of a fixture's mark."""
    ticks = []
    for i, d in enumerate(ink):
        x0, y0, x1, y1 = d["box"]
        w, h = x1 - x0, y1 - y0
        if 0.9 <= max(w, h) <= 7.0 and min(w, h) <= 0.45 * max(w, h):
            ticks.append(i)
    ticks = [i for i in ticks if len(ink[i]["polys"]) == 2 or _paired(ink, near, i)]
    ticks.sort(key=lambda i: (ink[i]["box"][0] - ink[i]["box"][3], i))                    # of the two strokes of a mark the first, whichever way it reads
    out, used = [], set()
    read: Dict[tuple, Optional[str]] = {}
    seen = set()
    for i in ticks:
        for up in (False, True):
            tb = _turn(ink[i]["box"]) if up else ink[i]["box"]
            tall, wide = tb[3] - tb[1], tb[2] - tb[0]
            if tall <= 2 * wide or i in used:
                continue
            def read_(polys, box):
                key = (len(polys), tuple((round((x - box[0]) / 0.12), round((y - box[1]) / 0.12)) for pl in polys for x, y in pl))
                if key not in read:
                    read[key] = T.read_line(T.joined(polys))
                return read[key] or ""
            can = _note_at(ink, near, i, up, tall)
            if can and not _parse(read_(can[-1][1], can[-1][2])):          # what stands up to the mark is no size, so nothing that goes on after it is one
                continue
            for ids, polys, box, more in can:
                if (up, tuple(ids)) in seen:
                    break
                seen.add((up, tuple(ids)))
                text = read_(polys, box)
                p = _parse(text)
                if p:
                    used |= set(ids)
                    b = T.box([pl for k in ids for pl in ink[k]["polys"]])
                    out.append(dict(p, box=b, up=up, h=box[3] - box[1], ids=set(ids)))
                    break
                q = sized_mark(text) if marks is not None and not up else None
                if q:
                    marks.append(dict(q, box=T.box([pl for k in ids for pl in ink[k]["polys"]]), h=box[3] - box[1]))
                    break
                # what follows is another size or no lettering at all: the size ends at its mark. A word that follows says what the size is of
                if more and not re.match(r'^[^"]*"\s*(?:[\d?]|$)', text):
                    break
    return out, used


def _paired(ink, near: _Near, i: int) -> bool:
    """Whether a short stroke has its like right beside it, as the two of an inch mark have."""
    a = ink[i]["box"]
    w, h = a[2] - a[0], a[3] - a[1]
    long = max(w, h)
    for k in near.look(a[0] - 0.9 * long, a[1] - 0.9 * long, a[2] + 0.9 * long, a[3] + 0.9 * long):
        b = ink[k]["box"]
        if k != i and abs((b[2] - b[0]) - w) <= 0.2 * long and abs((b[3] - b[1]) - h) <= 0.2 * long and ink[k]["style"] == ink[i]["style"]:
            along, across = (abs(a[1] - b[1]), abs(a[0] - b[0])) if h >= w else (abs(a[0] - b[0]), abs(a[1] - b[1]))
            if along <= 0.15 * long and 0.2 * long <= across <= 1.1 * long:
                return True
    return False


def _note_at(ink, near: _Near, i: int, up: bool, tall: float):
    """[(the drawings, their strokes turned to read across, their box, whether more follows the mark)] of the line of lettering an inch mark's tick stands in:
    with the words after it, then up to the mark alone."""
    see = lambda k: _turn(ink[k]["box"]) if up else ink[k]["box"]                       # noqa: E731
    style, tb = ink[i]["style"], see(i)
    most = min(5.0 * tall, 26.0)                             # a mark is a fifth to a third of the lettering
    around = (tb[0] - 6 * most, tb[1] - 0.3 * most, tb[2] + 8 * most, tb[1] + 1.4 * most)
    x0, y0, x1, y1 = (around[1], -around[2], around[3], -around[0]) if up else around
    can = [(see(k), k) for k in near.look(x0, y0, x1, y1) if ink[k]["style"] == style and k != i]
    can = [(b, k) for b, k in can if b[2] - b[0] <= 1.6 * most and b[3] - b[1] <= 1.3 * most and b[3] > tb[1] - 0.3 and b[1] < tb[1] + most]
    left = [b for b, _k in can if b[2] <= tb[0] + 0.2 * tall and tb[0] - b[2] <= 0.6 * most]
    h = max((b[3] for b in left), default=0.0) - min((b[1] for b in left), default=0.0)      # of a fraction, both its figures
    if h < 1.9 * tall:
        return []
    top, foot = tb[1] - 0.3 * h, tb[1] + 1.35 * h
    slash = lambda b, k: sum(len(pl) for pl in ink[k]["polys"]) == 2 and b[2] - b[0] >= 0.25 * (b[3] - b[1]) and b[3] <= tb[1] + 1.8 * h          # noqa: E731
    fit = [(b, k) for b, k in can if b[1] >= top and (b[3] <= foot and b[3] - b[1] <= 1.4 * h or slash(b, k)) and b[2] - b[0] <= 1.6 * h]
    rest = [b for b, k in can if all(k != o for _b, o in fit)]
    can = fit
    lo, ids = tb[0], [i]
    for b, k in sorted((c for c in can if c[0][0] < tb[0] - 0.01 and c[0][2] <= tb[2]), key=lambda c: -c[0][2]):
        if lo - b[2] > 0.55 * h:
            break
        lo = min(lo, b[0])
        ids.append(k)
    if any(b[2] > lo - 0.55 * h and b[0] < tb[0] and b[1] < tb[1] + h and b[3] > tb[1] for b in rest):
        return []                                            # something stands in the size that is not of its lettering: it would be read short
    mark, hi = tb[2], tb[2]
    tight = list(ids)
    for b, k in sorted(c for c in can if c[1] not in ids and c[0][0] > tb[0]):
        if b[0] - hi > 1.25 * h:
            break
        if b[3] - b[1] <= 1.3 * tall and b[2] - b[0] <= tall and b[0] - mark <= 0.9 * tall and abs(b[1] - tb[1]) <= 0.3 * tall:
            tight.append(k)
            mark = max(mark, b[2])
        hi = max(hi, b[2])
        ids.append(k)
    out = []
    for some in ([sorted(ids)] if len(ids) == len(tight) else [sorted(ids), sorted(tight)]):
        polys = [[((-y, x) if up else (x, y)) for x, y in pl] for k in some for pl in ink[k]["polys"]]
        if len(some) >= 2:
            out.append((some, polys, T.box(polys), len(some) > len(tight)))
    return out


def _text_notes(page, marks: Optional[List[dict]] = None) -> List[dict]:
    """The sizes of the sheet's own text, letter by letter: a small figure over another is their fraction, whatever word the file makes of them."""
    out = []
    chars = [c for c in page.letters() if c[0].strip()]
    if not any(c[0] in "\"”“" for c in chars):
        return out
    near = _Near([(k, c[1:5]) for k, c in enumerate(chars)])
    turned = {k for b in page.directed_word_boxes if b[5] == "btt" for k in near.look(b[1] - 0.5, b[2] - 0.5, b[3] + 0.5, b[4] + 0.5)}
    for i, c in enumerate(chars):
        if c[0] not in "\"”“":
            continue
        up = i in turned
        see = lambda k: _turn(chars[k][1:5]) if up else tuple(chars[k][1:5])             # noqa: E731
        tb = see(i)
        fig = [b for b in (see(k) for k in near.look(*(v + d for v, d in zip(c[1:5], (-14, -14, 14, 14)))) if chars[k][0].isdigit() and (k in turned) == up) if b[2] <= tb[2] and abs((b[1] + b[3]) / 2 - tb[1]) <= 14]
        if not fig:
            continue
        h = max(b[3] - b[1] for b in fig)
        lo, hi, left, right = tb[0], tb[2], [], []
        around = near.look(c[1] - 9 * h, c[2] - 9 * h, c[3] + 9 * h, c[4] + 9 * h)
        same = [(see(k), k) for k in around if k != i and (k in turned) == up]
        same = [(b, k) for b, k in same if b[1] >= tb[1] - 0.9 * h and b[3] <= tb[1] + 1.9 * h]
        for b, k in sorted((s for s in same if s[0][0] < tb[0]), key=lambda s: -s[0][2]):
            if chars[k][0] in "0123456789/-⁄" and lo - b[2] <= 0.45 * h:
                lo = min(lo, b[0])
                left.append((b, chars[k][0]))
            elif lo - b[2] <= 0.2 * h:
                left = []
                break
            else:
                break
        for b, k in sorted(s for s in same if s[0][0] >= tb[2] - 0.2 * h):
            if b[0] - hi <= 0.7 * h and (chars[k][0].isalnum() or chars[k][0] in "()&-"):
                hi = max(hi, b[2])
                right.append((b, chars[k][0]))
            else:
                break
        fig_ = _figure([(b, ch.replace("⁄", "/")) for b, ch in left])
        if not fig_:
            continue
        p = _parse(f'{fig_}" ' + "".join(ch for _b, ch in right))
        if marks is not None and not p and not up:
            word, end = "", tb[2]
            for b, k in sorted(s for s in same if s[0][0] >= tb[2] - 0.2 * h):
                if b[0] - end > 0.7 * h or not (chars[k][0].isalnum() or chars[k][0] in ".-"):
                    break
                word, end = word + chars[k][0], max(end, b[2])
            q = sized_mark(f'{fig_}" {word}')
            if q:
                marks.append(dict(q, box=(lo, tb[1], end, tb[1] + h), h=h))
        if p:
            bs = [chars[i][1:5]] + [(b if not up else (b[1], -b[2], b[3], -b[0])) for b, _ch in left + right]
            out.append(dict(p, box=(min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs), max(b[3] for b in bs)), up=up, h=h, ids=set()))
    return out


def _figure(chars: List[Tuple[Box, str]]) -> Optional[str]:
    """The figures left of an inch mark as a size: 1-1/2 whether its fraction is written with a stroke or small figures set over each other. None when some of the
    figures stand higher than others and they do not make one fraction."""
    chars = sorted(chars)
    if not chars:
        return None
    t = "".join(ch for _b, ch in chars)
    mids = [(b[1] + b[3]) / 2 for b, ch in chars if ch.isdigit()]
    tall = max(b[3] - b[1] for b, ch in chars if ch.isdigit()) if mids else 0
    if not mids:
        return None
    if max(mids) - min(mids) <= 0.18 * tall:
        return t if "/" in t or len(t) <= 2 and t.isdigit() else None
    d = [(b, ch) for b, ch in chars if ch.isdigit()]
    # the last two levels: over is the small figure higher up, under the small one lower down
    b, under = d[-1]
    k = len(d) - 2
    while k >= 0 and abs((d[k][0][1] + d[k][0][3]) / 2 - (b[1] + b[3]) / 2) <= 0.15 * tall:
        under = d[k][1] + under
        k -= 1
    if k < 0 or (d[k][0][1] + d[k][0][3]) / 2 >= (b[1] + b[3]) / 2:
        return None
    whole = "".join(ch for _b, ch in d[:k])
    return f"{whole + '-' if whole else ''}{d[k][1]}/{under}"


# ── floors, titles, tags ───────────────────────────────────────────────────

def _rank(f: str) -> float:
    m = re.fullmatch(r"level_(\d{1,3})", str(f))
    own = N.rank(f)
    return float(m.group(1)) if m else own if own is not None else H.floor_rank(f)


_FLOOR_WORDS = re.compile(r"\b(?:PLANS?|RISERS?|DIAGRAMS?|TO|FROM|SEE|NEW|DRAIN)\b")


def _floor_named(text: str) -> Optional[str]:
    t = re.sub(r"\s+", " ", str(text)).strip(" .:-").upper()
    if len(t) > 34 or "?" in t or _FLOOR_WORDS.search(t) or re.search(r"\d['\"]", t):
        return None
    t = re.sub(r"^[1I]\W?ST\b", "1ST", t)                       # a stroke alone is a 1 or an I
    t = re.sub(r"\bFL$|\bFLR\.?$", "FLOOR", t)
    got = N.floor_keys(t) or N.floor_keys(f"{t} PLAN")
    if len(got) == 1:
        return got[0]
    less = re.sub(r"^[1I] (?=\S)|(?<=\S) [1I]$", "", t)       # a dash of a pipe that crosses the name reads as a letter of its own beside it
    return _floor_named(less) if less != t else None


def _rows(words: Sequence[tuple]) -> List[Tuple[str, Box]]:
    """The sheet's words that read across, as the lines they stand in."""
    ws = sorted((w for w in words if w[5] == "ltr" and str(w[0]).strip()), key=lambda w: (round((w[2] + w[4]) / 2, 1), w[1]))
    out: List[List[tuple]] = []
    grid: Dict[int, List[List[tuple]]] = defaultdict(list)
    for w in sorted(ws, key=lambda w: w[1]):
        c, h = (w[2] + w[4]) / 2, w[4] - w[2]
        home = None
        for g in range(int(c // 20) - 1, int(c // 20) + 2):
            for row in grid[g]:
                q = row[-1]
                if abs((q[2] + q[4]) / 2 - c) <= 0.35 * h and -0.3 * h <= w[1] - q[3] <= 1.1 * h:
                    home = row
        if home is None:
            home = []
            out.append(home)
            grid[int(c // 20)].append(home)
        home.append(w)
    return [(" ".join(w[0] for w in r), (min(w[1] for w in r), min(w[2] for w in r), max(w[3] for w in r), max(w[4] for w in r))) for r in out]


def _lettered(ink, near: _Near, box: Box, most: float = 30.0, large: bool = False) -> List[Tuple[str, Box]]:
    """The lines of stroke lettering in a part of the sheet, with the box of the block each stands in. `large`: only the lettering that stands out from most of
    it, as a title does."""
    ids = [k for k in near.look(*box) if ink[k]["box"][2] - ink[k]["box"][0] <= most and ink[k]["box"][3] - ink[k]["box"][1] <= most
           and ink[k]["box"][0] >= box[0] and ink[k]["box"][2] <= box[2] and ink[k]["box"][1] >= box[1] and ink[k]["box"][3] <= box[3]]
    size = lambda k: (ink[k]["box"][2] - ink[k]["box"][0], ink[k]["box"][3] - ink[k]["box"][1])        # noqa: E731
    tall = sorted(size(k)[1] for k in ids if size(k)[1] >= 3.0)
    if not tall:
        return []
    h = tall[len(tall) // 2]                                 # a mark beside the lettering (a target, a ring) is larger than its letters
    if large:
        first = [k for k in ids if size(k)[1] > 1.35 * h]
        if len(first) < 6:
            return []
        h = sorted(size(k)[1] for k in first)[len(first) // 2]
        first = [ink[k]["box"] for k in first if 0.7 * h <= size(k)[1] <= 1.3 * h]
        by = _Near(list(enumerate(first)))                    # the bar of a T is small: it is lettering of the title when it stands among its uprights
        ids = [k for k in ids for b in [ink[k]["box"]] if any(b[1] >= first[j][1] - 0.15 * h and b[3] <= first[j][3] + 0.15 * h for j in by.look(b[0] - 0.8 * h, b[1], b[2] + 0.8 * h, b[3]))]
    ids = [k for k in ids if size(k)[1] <= 1.5 * h and size(k)[0] <= 1.8 * h]
    if len(ids) > 1500:                                      # the specks of a hatch
        ids = [k for k in ids if max(size(k)) >= 0.3 * h]
    if len(ids) > 1500:
        return []
    out = []
    for b, ls in T.blocks([pl for k in ids for pl in ink[k]["polys"]]):
        n = len(ls)
        for j, t in enumerate(ls):
            out.append((t, (b[0], b[1] + (b[3] - b[1]) * j / n, b[2], b[1] + (b[3] - b[1]) * (j + 1) / n)))
    return out


def _floor_lines(page, ink, near: _Near, level: Sequence[_Line], rows) -> List[Dict[str, Any]]:
    """[{"floor", "y", "x0", "x1"}]: the long level lines with a floor's name at one of their ends."""
    long = [ln for ln in level if ln.length >= FLOOR_SHARE * page.width]
    named = [(f, b) for t, b in rows for f in [_floor_named(t)] if f]
    out = []
    for ln in long:
        best = None
        for f, b in named:
            h = b[3] - b[1]
            off = 0.0 if b[1] <= ln.at <= b[3] else min(abs(b[1] - ln.at), abs(b[3] - ln.at))
            if off <= 1.2 * h and (ln.lo - 40 * h <= b[2] and b[0] <= ln.lo + 0.25 * ln.length or ln.hi - 0.25 * ln.length <= b[2] and b[0] <= ln.hi + 40 * h):
                if best is None or off < best[0]:
                    best = (off, f, b)
        out.append((ln, best))
    if not named:
        out = []
        for ln in long:
            best = None
            wide = [(x - 190, ln.at - 24, x + 190, ln.at + 24) for x in (ln.lo, ln.hi)]
            # other lettering beside a name may keep it from being read: then what stands right on the line at its end, alone
            close = [q for x in (ln.lo, ln.hi) for q in ((x - 2, ln.at - 20, x + 110, ln.at + 1), (x - 110, ln.at - 20, x + 2, ln.at + 1))]
            for part in wide + close:
                if best is not None and part in close:
                    break
                for t, b in _lettered(ink, near, part, 26.0):
                    f = _floor_named(t)
                    h = b[3] - b[1]
                    off = 0.0 if b[1] <= ln.at <= b[3] else min(abs(b[1] - ln.at), abs(b[3] - ln.at))
                    if f and off <= 1.2 * h and (best is None or off < best[0]):
                        best = (off, f, b)
            out.append((ln, best))
    got = [{"floor": b[1], "y": ln.at, "x0": ln.lo, "x1": ln.hi, "off": b[0], "name": b[2]} for ln, b in out if b]
    # a name beside two lines is of the nearer
    keep = []
    for g in got:
        if not any(o is not g and o["name"] == g["name"] and (o["off"], o["y"]) < (g["off"], g["y"]) for o in got):
            keep.append(g)
    return sorted(keep, key=lambda g: (g["y"], g["x0"]))


def _diagrams(floors: Sequence[dict]) -> List[Dict[str, Any]]:
    """The floor lines cut into diagrams: lines of one length over one another whose floors go down."""
    cols: List[List[dict]] = []
    for f in floors:
        for c in cols:
            a = c[-1]
            both = min(a["x1"], f["x1"]) - max(a["x0"], f["x0"])
            if both >= 0.6 * max(a["x1"] - a["x0"], f["x1"] - f["x0"]):
                if a["floor"] == f["floor"]:
                    break
                if f["floor"] == "mezzanine" or a["floor"] == "mezzanine" and (len(c) < 2 or _rank(f["floor"]) < _rank(c[-2]["floor"])) or a["floor"] != "mezzanine" and _rank(f["floor"]) < _rank(a["floor"]):
                    c.append(f)
                    break
        else:
            cols.append([f])
    return [{"floors": c, "x0": min(f["x0"] for f in c), "x1": max(f["x1"] for f in c), "top": c[0]["y"], "bottom": c[-1]["y"]} for c in cols if len(c) >= 2]


def draws(title: Any) -> Tuple[str, ...]:
    """The services a title says are drawn; () when it names none, or more than one kind."""
    t = str(title or "").upper()
    got = [s for rx, s in _DRAWS if re.search(rx, t)]
    return got[0] if len(got) == 1 else ()


def _titled(page, ink, near, diagrams, rows, sheet_title) -> None:
    lines_ = [(t, b) for t, b in rows if _TITLE.search(t.upper())]
    for d in diagrams:
        nxt = min((o["top"] for o in diagrams if o is not d and o["top"] > d["bottom"] and min(o["x1"], d["x1"]) > max(o["x0"], d["x0"])), default=page.height)
        d["to"] = nxt
        under = [(b[1], t) for t, b in lines_ if d["bottom"] - 6 <= b[1] <= nxt and d["x0"] - 60 <= (b[0] + b[2]) / 2 <= d["x1"]]
        if not under and not lines_:
            part = (d["x0"] - 120, d["bottom"], d["x0"] + 0.7 * (d["x1"] - d["x0"]), min(nxt, d["bottom"] + 340))
            for large in (False, True):
                under = under or [(b[1], re.sub(r"^\W+(?:\d+\W+)?|\W+$", "", t)) for t, b in _lettered(ink, near, part, 40.0, large) if _TITLE.search(t.upper())]
        d["title"] = re.sub(r"\s+", " ", min(under)[1]).strip() if under else None
        d["services"] = draws(d["title"]) or (draws(sheet_title) if len(diagrams) == 1 or not d["title"] else ())


def _tags(page, ink, near: _Near, rows) -> List[Dict[str, Any]]:
    """[{"tag", "letters", "number", "at", "r", "text"}]: the circles and boxes with a bar, lettered over and under it."""
    rings = []
    for i, d in enumerate(ink):
        x0, y0, x1, y1 = d["box"]
        w, h = x1 - x0, y1 - y0
        if not (9.0 <= w <= 70.0 and abs(w - h) <= 0.06 * w):
            continue
        cx, cy, r = (x0 + x1) / 2, (y0 + y1) / 2, (w + h) / 4
        pts = [p for pl in d["polys"] for p in pl]
        round_ = len(pts) >= 8 and all(abs(math.dist(p, (cx, cy)) - r) <= 0.08 * r for p in pts)
        square = 4 <= len(pts) <= 5 and all(min(abs(p[0] - x0), abs(p[0] - x1)) < 0.3 and min(abs(p[1] - y0), abs(p[1] - y1)) < 0.3 for p in pts)
        if round_ or square:
            rings.append((cx, cy, r, i))
    words = [w for w in page.directed_word_boxes]
    wn = _Near([(k, w[1:5]) for k, w in enumerate(words)])
    out: List[Dict[str, Any]] = []
    for cx, cy, r, i in sorted(rings, key=lambda q: q[2]):
        if any(math.dist((cx, cy), o["at"]) <= 1.0 for o in out):
            continue
        ids = [k for k in near.look(cx - r, cy - r, cx + r, cy + r) if k != i]
        bar = [k for k in ids for b in [ink[k]["box"]] if b[3] - b[1] <= 0.6 and abs(b[1] - cy) <= 0.25 * r and b[2] - b[0] >= 1.5 * r and b[2] - b[0] <= 2.6 * r and abs((b[0] + b[2]) / 2 - cx) <= 0.2 * r]
        if not bar:
            continue
        y = ink[bar[0]]["box"][1]
        half = []
        for up in (True, False):
            ws = sorted((words[k] for k in wn.look(cx - r, cy - r, cx + r, cy + r) if words[k][5] == "ltr" and abs((words[k][1] + words[k][3]) / 2 - cx) <= 0.8 * r
                         and (words[k][2] + words[k][4]) / 2 < y) if up else (words[k] for k in wn.look(cx - r, cy - r, cx + r, cy + r) if words[k][5] == "ltr"
                         and abs((words[k][1] + words[k][3]) / 2 - cx) <= 0.8 * r and (words[k][2] + words[k][4]) / 2 > y), key=lambda w: w[1])
            text = "".join(w[0] for w in ws)
            if not text:
                polys = [pl for k in ids if k not in bar for b in [ink[k]["box"]] if b[2] - b[0] <= 1.7 * r and b[3] - b[1] <= 0.95 * r and b[0] >= cx - r and b[2] <= cx + r
                         and (b[3] <= y + 0.1 if up else b[1] >= y - 0.1) and b[1] >= cy - r and b[3] <= cy + r for pl in ink[k]["polys"]]
                text = T.read_line(T.joined(polys)).replace(" ", "") if polys else ""
            half.append(re.sub(r"[^A-Z0-9.\-?/,&]", "", text.upper()))
        a, b = half
        if re.fullmatch(r"[0-9][0-9A-Z.\-/]{0,6}", a or "") and re.fullmatch(r"[A-Z]{1,4}", b or ""):
            a, b = b, a
        t = {"tag": None, "letters": a or None, "number": b or None, "at": (cx, cy), "r": r, "read": f"{half[0]}/{half[1]}"}
        if re.fullmatch(r"[A-Z]{1,4}", a or "") and re.fullmatch(r"(?:\d[0-9A-Z.\-/]{0,6}|[A-Z])", b or ""):
            t["tag"] = f"{a}-{b}"
        out.append(t)
    return out


_VTR = re.compile(r"(?:^|\s)(.{1,8}?\")\s*V\.?\s?T\.?\s?R\b", re.I)


def _through_roof(S: "_Sheet") -> Dict[tuple, dict]:
    """{where a tag stands: {"inches", "text", "at"}} of the size printed with the words "vent through roof" beside a tag. Such a size is of the pipe where it
    goes through the roof, whatever is printed lower down; it is of the tag nearest to it."""
    rows = [(t, b) for t, b in _rows(S.page.directed_word_boxes) if "V" in t.upper()]
    out: Dict[tuple, dict] = {}
    for t in S.tags:
        (x, y), r = t["at"], t["r"]
        for text, b in rows + _lettered(S.ink, S.near, (x - 6 * r, y - 2 * r, x + 8 * r, y + 2 * r), 26.0):
            m = _VTR.search(text)
            v = _parse(m.group(1)) if m else None
            if not v:
                continue
            c = ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
            if math.dist(c, (x, y)) > 8 * r or any(math.dist(c, o["at"]) < math.dist(c, (x, y)) - 0.1 for o in S.tags):
                continue
            out[t["at"]] = {"inches": v["inches"], "text": f"{v['text']} VTR", "at": [round(q, 1) for q in b]}
    return out


# ── whose a size is ────────────────────────────────────────────────────────

def _to_seg(p, a, b) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = dx * dx + dy * dy
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / n)) if n else 0.0
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def _touch(d: dict, e: dict, by: float = 0.9) -> bool:
    """Whether an end of one drawing stands on the other."""
    if d["box"][0] > e["box"][2] + by or d["box"][2] < e["box"][0] - by or d["box"][1] > e["box"][3] + by or d["box"][3] < e["box"][1] - by:
        return False
    for a, b in ((d, e), (e, d)):
        for pl in a["polys"]:
            for end in (pl[0], pl[-1]):
                if any(_to_seg(end, p, q) <= by for ql in b["polys"] for p, q in zip(ql, ql[1:])):
                    return True
    return False


class _Sheet:
    """One riser sheet as drawn: its ink, sizes, floor lines, diagrams, tags and upright pipes."""

    def __init__(self, page, sheet_title: Any = None):
        self.page, self.title = page, sheet_title
        ink = self.ink = _polys(page)
        near = self.near = _Near([(i, d["box"]) for i, d in enumerate(ink)])
        rows = _rows(page.directed_word_boxes)
        level = _straight(ink, set(), 0)
        self.floors = _floor_lines(page, ink, near, level, rows)
        self.diagrams = _diagrams(self.floors)
        self.tags: List[dict] = []
        self.notes: List[dict] = []
        if not self.diagrams:
            return
        _titled(page, ink, near, self.diagrams, rows, sheet_title)
        self.tags = _tags(page, ink, near, rows)
        self.marked: List[dict] = []
        notes, used = _stroke_notes(ink, near, self.marked)
        self.notes = notes + _text_notes(page, self.marked)
        skip = set(used)
        for t in self.tags:
            r = t["r"] + 0.5
            skip |= {k for k in near.look(t["at"][0] - r, t["at"][1] - r, t["at"][0] + r, t["at"][1] + r)
                     if ink[k]["box"][0] >= t["at"][0] - r and ink[k]["box"][2] <= t["at"][0] + r and ink[k]["box"][1] >= t["at"][1] - r and ink[k]["box"][3] <= t["at"][1] + r}
        self.skip = skip
        at_floor = [(f["y"], f["x0"], f["x1"]) for d in self.diagrams for f in d["floors"]]
        self.level = [ln for ln in _straight(ink, skip, 0) if not any(abs(ln.at - y) <= 0.8 and ln.lo >= a - 200 and ln.hi <= b + 200 and ln.length >= 0.5 * (b - a) for y, a, b in at_floor)]
        self.up = _straight(ink, skip, 1)
        self.at = _Near([(k, (v.at - 0.5, v.lo, v.at + 0.5, v.hi)) for k, v in enumerate(self.up)])
        self.ends = _Near([(k, d["box"]) for k, d in enumerate(ink) if k not in skip])
        self.in_up = {i for v in self.up for i in v.ids}
        for n in self.notes:
            n["runs"], n["marked"], n["why"] = [], False, None
        self._own_marks()
        self._beside()

    def crossing(self, y: float, x0: float, x1: float, more: float = GAP_PT) -> List[int]:
        return [k for k in self.at.look(x0, y - more, x1, y + more) if x0 <= self.up[k].at <= x1 and self.up[k].covers(y, 1.0)]

    # a mark -------------------------------------------------------------
    def _own_marks(self) -> None:
        for n in self.notes:
            if not n["up"]:
                n["mark"] = self._mark(n)
        done = set()
        for i, n in enumerate(self.notes):
            if i in done or n["up"] or not n.get("mark"):
                continue
            block = [n]
            for j, o in list(enumerate(self.notes)) * 3:     # (the third line of a note joins by the second, whichever was read first)
                if any(o is q for q in block) or o["up"] or o.get("mark") and set(o["mark"][0]) != set(n["mark"][0]):
                    continue
                pitch = min(abs(o["box"][1] - q["box"][1]) for q in block)
                if 0.8 * n["h"] <= pitch <= 2.4 * n["h"] and (abs(o["box"][0] - n["box"][0]) <= 1.2 * n["h"] or abs(o["box"][2] - n["box"][2]) <= 1.2 * n["h"]) and o["service"] and n["service"] and all(o["service"] != q["service"] for q in block):
                    block.append(o)
                    done.add(j)
            runs, y = n["mark"][1], n["mark"][2]
            for o in block:
                o["marked"] = True
                if len(runs) == len(block):
                    o["runs"], o["y"], o["lines"] = runs, y, len(block)
                else:
                    o["why"] = f"its mark crosses {len(runs)} pipes and the note has {len(block)} size{'s' if len(block) > 1 else ''}"

    def _mark(self, n) -> Optional[Tuple[List[int], List[int], float]]:
        """(the drawings, the pipes crossed, where) of the small mark a note is led by: a leader from the note's edge to a box, a tick or a point on the pipes."""
        b, h, ink = n["box"], n["h"], self.ink
        start = []
        for k in self.ends.look(b[0] - 1.2 * h, b[1] - 0.5 * h, b[2] + 1.2 * h, b[3] + 0.8 * h):
            d = ink[k]
            w, t = d["box"][2] - d["box"][0], d["box"][3] - d["box"][1]
            if max(w, t) > 130 or w < 2.0 or d["curved"] and max(w, t) < 3 or any(k in self.up[u].ids for u in self.at.look(*d["box"]) if self.up[u].length >= PIPE_PT and t >= 0.8 * w):
                continue
            for pl in d["polys"]:
                for e in (pl[0], pl[-1]):
                    if b[1] - 0.5 * h <= e[1] <= b[3] + 0.8 * h and (0 <= b[0] - e[0] <= 1.2 * h or 0 <= e[0] - b[2] <= 1.2 * h):
                        start.append(k)
        for s in dict.fromkeys(start):
            seen, edge = [s], [s]
            for _step in range(3):
                nxt = []
                for k in edge:
                    d = ink[k]
                    for o in self.ends.look(d["box"][0] - 1, d["box"][1] - 1, d["box"][2] + 1, d["box"][3] + 1):
                        if o in seen or o in self.in_up or max(ink[o]["box"][2] - ink[o]["box"][0], ink[o]["box"][3] - ink[o]["box"][1]) > 60 or ink[o]["style"] != ink[s]["style"]:
                            continue
                        if _touch(d, ink[o]):
                            nxt.append(o)
                            seen.append(o)
                edge = nxt
            if len(seen) > 14:
                continue
            got = self._crossed(seen, b)
            # a line drawn as the pipes are may be a branch, unless it ends in a thin box across them, as no branch does
            if got and (got[2] is not None and got[2] <= 0.5 * h or all(ink[s]["style"] != self.style(k) for k in got[0])):
                return seen, got[0], got[1]
        return None

    def style(self, k: int) -> tuple:
        v = self.up[k]
        return max(((self.ink[i]["box"][3] - self.ink[i]["box"][1], self.ink[i]["style"]) for i in v.ids), key=lambda q: q[0])[1]

    def _crossed(self, ids: List[int], note: Box) -> Optional[Tuple[List[int], float, Optional[float]]]:
        """(the pipes a mark crosses, where, how high its box is when it is one)."""
        segs = [(p, q) for k in ids for pl in self.ink[k]["polys"] for p, q in zip(pl, pl[1:])]
        # a small box: two level strokes over one another
        flat = [(min(p[0], q[0]), max(p[0], q[0]), (p[1] + q[1]) / 2) for p, q in segs if abs(p[1] - q[1]) <= 0.3 and abs(p[0] - q[0]) >= 2.0]
        for i, a in enumerate(flat):
            for c in flat[i + 1:]:
                if abs(a[0] - c[0]) <= 0.8 and abs(a[1] - c[1]) <= 0.8 and 1.0 <= abs(a[2] - c[2]) <= 12.0 and a[1] - a[0] <= 60:
                    y = (a[2] + c[2]) / 2
                    got = self.crossing(y, a[0] - 0.3, a[1] + 0.3)
                    return (got, y, abs(a[2] - c[2])) if got else None
        for a in sorted(flat, key=lambda f: f[0] - f[1]):
            got = [k for k in self.crossing(a[2], a[0] - 1.0, a[1] + 1.0) if not (note[0] - 0.5 <= self.up[k].at <= note[2] + 0.5)]
            if got:
                return got, a[2], None
        for p, q in segs:                                     # a slanted leader or a point that ends on the pipe
            for e in (p, q):
                got = self.crossing(e[1], e[0] - 1.0, e[0] + 1.0)
                if len(got) == 1:
                    return got, e[1], None
        return None

    # beside --------------------------------------------------------------
    def _beside(self) -> None:
        for n in self.notes:
            if n["marked"]:
                continue
            b, h = n["box"], n["h"] if not n["up"] else n["box"][2] - n["box"][0]
            mid = (b[1] + b[3]) / 2
            by = []
            for k in self.at.look(b[0] - 4 * h, b[1] - GAP_PT, b[2] + 4 * h, b[3] + GAP_PT):
                v = self.up[k]
                if not v.covers(mid, 2.0):
                    continue
                gap = max(b[0] - v.at, v.at - b[2])
                if gap < -0.25 * h and not n["up"]:
                    gap = 0.0                                # the pipe runs through the lettering: it is no nearer to it than to be of it
                by.append((max(gap, 0.0), k))
            by.sort()
            n["near"] = by
            if not by or by[0][0] > BESIDE * h:
                n["why"] = "no pipe stands beside it"
                continue
            flat = [max(0.0, ln.at - b[3], b[1] - ln.at) for ln in self.level_near(b, h)]
            slack = 0.2 * h
            tie = max(FARTHER * by[0][0], by[0][0] + slack)
            n["corner"] = bool(by) and any(self.level[k].dashed == self.up[by[0][1]].dashed for k in self._lv.look(b[0], b[1] - tie, b[2], b[3] + tie))
            n["runs1"] = [k for g, k in by if g <= max(FARTHER * by[0][0], by[0][0] + slack)]
            if not n["up"] and flat and min(flat) <= max(FARTHER * by[0][0], by[0][0] + slack):
                n["why"] = "it stands as near to a branch as to the riser"
                n["doubt"] = "branch"
                continue
            if len(n["runs1"]) > 1:
                n["why"] = "it stands between two pipes"
                continue
            n["runs"], n["y"], n["lines"] = [by[0][1]], mid, 1

    def joints(self, k: int, but: Iterable[int] = ()) -> List[float]:
        """Where other lines end on an upright pipe: heights at which something joins it or it steps aside."""
        v, own, out = self.up[k], self.up[k].ids | set(but), []
        for i in self.ends.look(v.at - 1.3, v.lo - 1, v.at + 1.3, v.hi + 1):
            if i in own or self.ink[i]["curved"]:
                continue
            for pl in self.ink[i]["polys"]:
                for e in (pl[0], pl[-1]):
                    if abs(e[0] - v.at) <= 1.3 and v.covers(e[1], 1.0):
                        out.append(e[1])
        return sorted(out)

    def level_near(self, b: Box, h: float) -> List[_Line]:
        if not hasattr(self, "_lv"):
            self._lv = _Near([(k, (v.lo, v.at - 0.5, v.hi, v.at + 0.5)) for k, v in enumerate(self.level)])
        return [self.level[k] for k in self._lv.look(b[0], b[1] - 3 * h, b[2], b[3] + 3 * h)]


# ── whose a pipe is ────────────────────────────────────────────────────────

def _segments_at(S: _Sheet, p, by: float = MEET_PT) -> List[Tuple[int, Tuple[float, float], Tuple[float, float]]]:
    """[(drawing, the end there, the other end)] of the strokes that end at a point."""
    out = []
    for k in S.ends.look(p[0] - by, p[1] - by, p[0] + by, p[1] + by):
        for pl in S.ink[k]["polys"]:
            for a, b in zip(pl, pl[1:]):
                if math.dist(a, p) <= by:
                    out.append((k, a, b))
                if math.dist(b, p) <= by:
                    out.append((k, b, a))
    return out


def _from_ring(c, a, b) -> bool:
    """Whether a line from a to b, that begins a little off a ring, points away from the middle of the ring."""
    n = math.dist(a, b)
    if n < 2.0 or math.dist(b, c) <= math.dist(a, c):
        return False
    return abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])) / n <= 1.5


def _led(S: _Sheet, t: dict, d: dict) -> Optional[int]:
    """The upright pipe a tag's own line leads to: the line that leaves the ring, followed end to end."""
    (cx, cy), r = t["at"], t["r"]
    out, gap = [], 0.35 * r
    for k in S.ends.look(cx - r - gap, cy - r - gap, cx + r + gap, cy + r + gap):
        for pl in S.ink[k]["polys"]:
            for a, b in ((pl[0], pl[-1]), (pl[-1], pl[0])):
                off = math.dist(a, (cx, cy)) - r
                if abs(off) <= 1.2 and math.dist(b, (cx, cy)) > r + 2.0 or 0 < off <= gap and _from_ring((cx, cy), a, b):
                    out.append((k, a, b))
    gap = max(gap, 2.5)
    for u in S.at.look(cx - 1.5, cy - r - gap, cx + 1.5, cy + r + gap):
        v = S.up[u]
        if abs(v.at - cx) <= 1.2 and (abs(v.lo - (cy + r)) <= gap or abs(v.hi - (cy - r)) <= gap) and v.length >= PIPE_PT:
            down = abs(v.lo - (cy + r)) <= gap
            return u if v.length > 60 else _next(S, u, down) or u
    found = set()
    for k, a, b in out:
        seen = {k}
        for _ in range(4):
            hit = [u for u in S.at.look(b[0] - 1.5, b[1] - 3, b[0] + 1.5, b[1] + 3) if abs(S.up[u].at - b[0]) <= 1.5 and S.up[u].covers(b[1], 2.0)]
            if hit:
                found.add(hit[0])
                break
            nxt = [(o, q) for o, _e, q in _segments_at(S, b) if o not in seen]
            if len(nxt) != 1:
                if not nxt and abs(a[0] - b[0]) <= 0.5:      # a short stub that points down at its riser
                    below = [u for u in S.at.look(b[0] - 1.2, min(b[1], b[1] + (b[1] - a[1]) * 4), b[0] + 1.2, max(b[1], b[1] + (b[1] - a[1]) * 4)) if abs(S.up[u].at - b[0]) <= 1.2]
                    if len(below) == 1:
                        found.add(below[0])
                break
            seen.add(nxt[0][0])
            b = nxt[0][1]
    return found.pop() if len(found) == 1 else None


def _next(S: _Sheet, u: int, down: bool) -> Optional[int]:
    v = S.up[u]
    end = v.hi if down else v.lo
    got = [k for k in S.at.look(v.at - 1.2, min(end, end + (70 if down else -70)), v.at + 1.2, max(end, end + (70 if down else -70))) if k != u and abs(S.up[k].at - v.at) <= 1.2 and S.up[k].length > 60]
    return got[0] if len(got) == 1 else None


def _by_side(S: _Sheet, t: dict, d: dict) -> Optional[int]:
    """The upright pipe that passes right beside a tag no line leaves: the nearest, when no other is as near and no other tag stands nearer to it."""
    (cx, cy), r = t["at"], t["r"]
    by = sorted((abs(S.up[k].at - cx), k) for k in S.at.look(cx - 4 * r, cy - r, cx + 4 * r, cy + r) if S.up[k].covers(cy, 3.0) and abs(S.up[k].at - cx) > 0.8 * r and S.up[k].length >= 60)
    if not by or by[0][0] > 3.2 * r:
        return None
    if any((S.up[k].at > cx) != (S.up[by[0][1]].at > cx) and g <= by[0][0] + 0.6 * r for g, k in by[1:]):
        return None
    k = by[0][1]
    if any(o is not t and abs(o["at"][1] - cy) <= 2 * r and abs(S.up[k].at - o["at"][0]) < by[0][0] - 0.2 for o in S.tags):
        return None
    return k


#: a fixture stands on its floor: its mark is lettered over the floor's line, no higher than this share of the storey
MARK_OVER = 0.3


def _marks_on(S: _Sheet, d: dict) -> List[Dict[str, Any]]:
    """[{"mark", "inches", "text", "floor", "at"}]: the fixtures of a diagram that carry their size in front of their mark, each on the floor its lettering stands over."""
    out = []
    fs = d["floors"]
    for m in S.marked:
        x, y = (m["box"][0] + m["box"][2]) / 2, m["box"][3]
        if not d["x0"] - 60 <= x <= d["x1"] + 60:
            continue
        for i, f in enumerate(fs):
            high = f["y"] - fs[i - 1]["y"] if i else fs[1]["y"] - f["y"] if len(fs) > 1 else 0.0
            if 0.0 <= f["y"] - y <= MARK_OVER * high:
                out.append({"mark": m["mark"], "inches": m["inches"], "text": m["text"], "floor": f["floor"], "at": [round(v, 1) for v in m["box"]]})
    return out


def _step_aside(S: _Sheet, k: int, down: bool) -> Optional[int]:
    """The upright pipe a riser goes on as where it steps aside: one stroke (or a level one between two slanted) from its end to the end of the other, with no
    other line at the joints."""
    v = S.up[k]
    p = (v.at, v.hi if down else v.lo)
    seen = set(v.ids)
    for _ in range(3):
        nxt = [(o, q) for o, _e, q in _segments_at(S, p) if o not in seen and math.dist(p, q) > 1.0]
        nxt = list({(round(q[0], 1), round(q[1], 1)): (o, q) for o, q in nxt}.values())
        if len(nxt) != 1:
            return None
        o, q = nxt[0]
        if (q[1] - p[1]) * (1 if down else -1) < -0.5:
            return None
        hit = [u for u in S.at.look(q[0] - 1.0, q[1] - 2, q[0] + 1.0, q[1] + 2) if u != k and abs(S.up[u].at - q[0]) <= 1.0 and abs((S.up[u].lo if down else S.up[u].hi) - q[1]) <= 2.0]
        if hit:
            u = hit[0]
            return u if S.style(u) == S.style(k) else None
        seen.add(o)
        p = q
    return None


def _joined_by_slant(S: _Sheet, k: int) -> List[int]:
    """The pipes a riser is joined to by one short slanted stroke, as a stack and its vent are."""
    v, out = S.up[k], []
    for i in S.ends.look(v.at - 24, v.lo - 3, v.at + 24, v.hi + 3):
        d = S.ink[i]
        w, h = d["box"][2] - d["box"][0], d["box"][3] - d["box"][1]
        if not (3.0 <= w <= 24.0 and 3.0 <= h <= 24.0) or d["curved"]:
            continue
        for pl in d["polys"]:
            for a, b in zip(pl, pl[1:]):
                if min(abs(a[0] - b[0]), abs(a[1] - b[1])) < 3.0:
                    continue
                if abs(b[0] - v.at) < abs(a[0] - v.at):
                    a, b = b, a
                if abs(a[0] - v.at) > 1.2 or not v.covers(a[1], 2.0):
                    continue
                out += [u for u in S.at.look(b[0] - 1.2, b[1] - 3, b[0] + 1.2, b[1] + 3) if u != k and abs(S.up[u].at - b[0]) <= 1.2 and S.up[u].covers(b[1], 2.0) and S.up[u].length >= 60]
    return sorted(set(out))


def _storey(d: dict, y: float) -> Optional[Tuple[Optional[str], Optional[str]]]:
    """(the floor under, the floor over) of a height on a diagram."""
    fs = d["floors"]
    if y < fs[0]["y"]:
        return fs[0]["floor"], None
    for a, b in zip(fs, fs[1:]):
        if a["y"] <= y < b["y"]:
            return b["floor"], a["floor"]
    return None, fs[-1]["floor"]


def _tags_of(S: _Sheet, d: dict) -> List[Dict[str, Any]]:
    # a tag between two diagrams is of the nearer one
    top, foot = (d["above"] + d["top"]) / 2 if d["above"] else 0.0, (d["bottom"] + d["to"]) / 2 if d["to"] < S.page.height else d["to"]
    return [t for t in S.tags if d["x0"] - 60 <= t["at"][0] <= d["x1"] + 60 and top <= t["at"][1] <= foot]


def _together(S: _Sheet, d: dict) -> List[Dict[str, Any]]:
    """The tags lettered with two or more numbers and a mark between them ("S 14,16"): the pipe those risers run together into, and the storey the tag
    stands in. The mark itself may be no letter anybody can read; the numbers on both sides of it must be."""
    out = []
    for t in _tags_of(S, d):
        nums = re.split(r"[?,&/]", str(t["number"] or ""))
        if t["tag"] is None and t["letters"] and re.fullmatch(r"[A-Z]{1,4}", t["letters"]) and len(nums) > 1 and all(re.fullmatch(r"\d{1,3}", x) for x in nums):
            out.append({"letters": t["letters"], "numbers": nums, "service": TAG_SERVICE.get(t["letters"]) or (d["services"][0] if len(d["services"]) == 1 else None),
                        "storey": list(_storey(d, t["at"][1]) or ()), "at": [round(v, 1) for v in t["at"]]})
    return out


def _under_it(S: _Sheet, t: dict) -> List[int]:
    """The pipes a tag stands right over when no line leaves it and no pipe passes beside it: those one note names together, the tag over the middle of them and
    no other tag nearer."""
    (cx, cy), r = t["at"], t["r"]
    got: set = set()
    for n in S.notes:
        if len(n["runs"]) < 2 or n.get("lines", 1) < 2:
            continue
        at, top = [S.up[k].at for k in n["runs"]], min(S.up[k].lo for k in n["runs"])
        if min(at) - 0.5 * r <= cx <= max(at) + 0.5 * r and -0.5 * r <= top - (cy + r) <= 2 * r:
            got |= set(n["runs"])
    if not got or any(o is not t and any(math.dist(o["at"], (S.up[k].at, S.up[k].lo)) < math.dist(t["at"], (S.up[k].at, S.up[k].lo)) for k in got) for o in S.tags):
        return []
    return sorted(got)


def _by_a_header(S: _Sheet, d: dict, runs: Sequence[int], first: Dict[int, set]) -> Optional[int]:
    """A tag may stand at the short pipe over the roof that several vents share: a level line under it, from which each goes down. Of those that hang from that line
    the riser is the one without a tag of its own, when there is exactly one."""
    storey = min((b["y"] - a["y"] for a, b in zip(d["floors"], d["floors"][1:])), default=0.0)
    if len(runs) != 1 or not 0 < S.up[runs[0]].length < 0.7 * storey:
        return None
    v = S.up[runs[0]]
    for ln in S.level:
        if abs(ln.at - v.hi) <= 1.5 and ln.lo - 1.5 <= v.at <= ln.hi + 1.5 and ln.hi - ln.lo >= 6.0:
            hang = [k for k, u in enumerate(S.up) if k != runs[0] and abs(u.lo - ln.at) <= 1.5 and ln.lo - 1.5 <= u.at <= ln.hi + 1.5 and u.length >= storey]
            free = [k for k in hang if not first[k]]
            return free[0] if len(hang) > 1 and len(free) == 1 else None
    return None


def _groups(S: _Sheet, d: dict) -> List[Dict[str, Any]]:
    """The risers of one diagram: [{"tag", "letters", "runs", "why"}], every upright pipe that is the tag's."""
    tags = [t for t in _tags_of(S, d) if t["tag"]]
    by: Dict[str, dict] = {}
    for t in tags:
        g = by.setdefault(t["tag"], {"tag": t["tag"], "letters": t["letters"], "runs": [], "at": [], "why": None, "on": []})
        g["at"].append(t["at"])
        k = _led(S, t, d)
        k = _by_side(S, t, d) if k is None else k
        for k in [k] if k is not None else _under_it(S, t):
            if k not in g["runs"]:
                g["runs"].append(k)
    owned: Dict[int, set] = defaultdict(set)
    first: Dict[int, set] = defaultdict(set)
    for g in by.values():
        for k in g["runs"]:
            first[k].add(g["tag"])
    for g in by.values():
        k = _by_a_header(S, d, g["runs"], first)
        if k is not None:
            g["runs"].append(k)
    for g in by.values():
        own = TAG_SERVICE.get(g["letters"] or "")
        edge = list(g["runs"])
        while edge:
            k = edge.pop()
            aside = {down: _step_aside(S, k, down) for down in (True, False)}
            more = [u for u in aside.values() if u is not None]
            for down, u in aside.items():                    # the drawn line leads from this pipe to one that has a tag of its own
                if u is not None and u not in g["runs"] and len(first[u]) == 1:
                    o = next(iter(first[u]))
                    (up, low), k_up = ((g, o), k) if down else ((by[o], g["tag"]), u)
                    if (k_up, low) not in up["on"]:
                        up["on"].append((k_up, low))
            if not own:
                for n in S.notes:
                    if k in n["runs"] and n.get("lines", 1) > 1:
                        more += n["runs"]
                if "vent" in d["services"]:
                    more += _joined_by_slant(S, k)
            for u in more:
                if u not in g["runs"] and not first[u]:      # a pipe with a tag of its own is that tag's from there on
                    g["runs"].append(u)
                    edge.append(u)
        for k in g["runs"]:
            owned[k].add(g["tag"])
    for g in by.values():
        both = sorted({o for k in g["runs"] for o in owned[k]} - {g["tag"]})
        g["shared"] = both
        if not g["runs"]:
            g["why"] = "no upright pipe could be tied to the tag"
        elif both:
            g["why"] = f"its pipe is also that of {', '.join(both)}"
    return list(by.values())


def read(page, sheet: Optional[str] = None, title: Any = None) -> Dict[str, Any]:
    """{"sheet", "diagrams": [{"title", "services", "floors", "risers": [{"tag", "service", "sizes": [{"from", "to", "inches", "text", "at"}], "doubt": [...],
    "passes": [floor], "why"}]}], "why"} of one opened riser sheet. `from` and `to` are the floors under and over the storey; "passes" the floors whose line the
    pipe is drawn through without a gap."""
    return _read(_Sheet(page, title), sheet)


def sheets(pages: Iterable[dict], open_page) -> List[Dict[str, Any]]:
    """`read` of every plumbing sheet of these pages that is titled a riser diagram. One that will not open or read is named, with nothing read on it."""
    from lib import plan_sheet_kind as K
    out, seen = [], set()
    for p in pages:
        t, pid = str(p.get("sheet_title") or ""), str(p.get("page_id") or p.get("_id"))
        if pid in seen or not K.is_discipline(p, "P") or not re.search(r"\bRISERS?\b", t.upper()):
            continue
        seen.add(pid)
        pg = None
        try:
            pg = open_page(p)
            out.append(read(pg, str(p.get("sheet_number")), t))
        except Exception:
            logger.exception("the riser sheet %s was not read", p.get("sheet_number"))
            out.append({"sheet": str(p.get("sheet_number")), "title": t, "diagrams": [], "why": "it could not be read"})
        finally:
            try:
                pg.close()
            except Exception:                    # (a page that never opened, or that has nothing to close)
                pass
    return out


def _loose(S: _Sheet, d: dict) -> List[Dict[str, Any]]:
    """[{"service", "passes": [floor], "inches", "text", "at"}]: the pipes of a diagram of one service that carries no tags, by the floors each goes through. The
    set of its floors is all that can tie such a pipe to one of a plan. "inches" is None where no size, or more than one, stands at the pipe."""
    if len(d["services"]) != 1 or any(t["tag"] for t in _tags_of(S, d)):
        return []
    in_it = [k for k, v in enumerate(S.up) if d["x0"] - 5 <= v.at <= d["x1"] + 5 and v.length >= PIPE_PT and v.hi > d["above"] and v.lo < d["to"]]
    out, done = [], set()
    for k in sorted(in_it, key=lambda k: S.up[k].lo):
        if k in done:
            continue
        runs = [k]
        while True:
            u = _step_aside(S, runs[-1], True)
            if u is None or u in runs:
                break
            runs.append(u)
        done |= set(runs)
        passes = [f["floor"] for f in d["floors"] if any(S.up[u].covers(f["y"], 0.0) for u in runs)]
        if not passes:
            continue
        ns = [n for n in S.notes if len(n["runs"]) == 1 and n["runs"][0] in runs and n["service"] in (None, d["services"][0])]
        one = len({n["inches"] for n in ns}) == 1
        out.append({"service": d["services"][0], "passes": passes, "inches": ns[0]["inches"] if one else None, "text": ns[0]["text"] if one else None, "at": [round(S.up[k].at, 1), round(S.up[k].lo, 1)],
                    "pen": S.style(k), "said": bool(ns)})
    pens = {q["pen"] for q in out if q["said"]}              # a leader or the edge of a wall is drawn with another pen than the pipes that carry sizes
    return [{k: v for k, v in q.items() if k not in ("pen", "said")} for q in out if q["pen"] in pens]


def _read(S: _Sheet, sheet: Optional[str] = None) -> Dict[str, Any]:
    out: Dict[str, Any] = {"sheet": sheet, "title": str(S.title) if S.title else None, "diagrams": [], "why": None}
    if not S.diagrams:
        out["why"] = "no floor lines with their names could be read on it"
        return out
    for d in S.diagrams:
        above = [o["bottom"] for o in S.diagrams if o is not d and o["bottom"] < d["top"] and min(o["x1"], d["x1"]) > max(o["x0"], d["x0"])]
        d["above"] = max(above) if above else 0.0
    if not any(t["tag"] for t in S.tags):
        out["why"] = "its risers carry no tags, so a size on it cannot be tied to a pipe of a plan"
        out["diagrams"] = [{"title": d["title"], "services": list(d["services"]), "floors": [f["floor"] for f in d["floors"]], "risers": [], **({"marks": m} if m else {}), **({"loose": p} if p else {})}
                           for d in S.diagrams for m, p in [(_marks_on(S, d), _loose(S, d))]]
        return out
    roof = _through_roof(S) if any("vent" in d["services"] and any(f["floor"] == "roof" for f in d["floors"]) for d in S.diagrams) else {}
    for d in S.diagrams:
        got = {"title": d["title"], "services": list(d["services"]), "floors": [f["floor"] for f in d["floors"]], "risers": [], "why": None}
        out["diagrams"].append(got)
        if not d["services"]:
            got["why"] = "its title does not say which pipes it draws"
        together = _together(S, d)
        if together:
            got["together"] = together
        marks = _marks_on(S, d)
        if marks:
            got["marks"] = marks
        loose = _loose(S, d)
        if loose:
            got["loose"] = loose
        lost = [{"read": t["read"], "services": [TAG_SERVICE[t["letters"]]] if t["letters"] in TAG_SERVICE else list(d["services"]), "at": [round(v, 1) for v in t["at"]]}
                for t in _tags_of(S, d) if t["tag"] is None and re.fullmatch(r"[A-Z]{1,4}", t["letters"] or "") and "?" in str(t["number"] or "?")
                and not any(math.dist(o["at"], t["at"]) <= 1.0 for o in together)]
        if lost:                                             # a riser's circle whose number nobody could read: said, never dropped
            got["unread_tags"] = lost
        groups = _groups(S, d)
        _by_two(S, d, groups)
        for g in groups:
            got["risers"] += _risers(S, d, g)
            at = [roof[p] for p in g["at"] if p in roof]
            if at and len({v["inches"] for v in at}) == 1:
                for q in got["risers"]:
                    if q["tag"] == g["tag"] and q["service"] == "vent":
                        q["roof"] = at[0]
    return out


#: how far over a floor's line a pipe that ends on that floor may stop, and how far under the line nothing may carry it on (shares of the storey over it)
STOPS_OVER, STOPS_CLEAR = 0.35, 0.3
#: a pipe drawn to the floor's line itself ends there (points past it); a line within this of the pipe's own may be the pipe going on
STOPS_PT, STOPS_BESIDE = 2.0, 2.0


def _stops(S: _Sheet, d: dict, mine: Sequence[int], passes: Sequence[str], may_be: Sequence[int] = ()) -> List[Dict[str, Any]]:
    """[{"floor", "how": "above" | "at" its line, or "one" of the pipes here}]: the floors this pipe comes down to and ends on. Only when it is drawn through the line of the floor over it, ends
    just over this one's or on it, and no other upright stroke stands under its end: a line the reader lost on its way down is no end. "one": of the pipes drawn side by side under this
    tag, whose lines the drawing does not tell apart, one ends here and another goes on. "pipes": how many pipes of this riser may be this one (`may_be`) where it comes down to this storey."""
    out = []
    for up, f in zip(d["floors"], d["floors"][1:]):
        if up["floor"] not in passes:
            continue
        st = f["y"] - up["y"]
        runs = [S.up[k] for k in mine if S.up[k].covers(up["y"], 0.0)]
        through = [v for v in runs if v.covers(f["y"] + STOPS_PT + 0.5, 0.0)]
        if through and len(through) < len(runs):
            runs = [v for v in runs if v not in through]
        elif through or any(S.up[k].covers(f["y"] + STOPS_PT + 0.5, 0.0) for k in mine):
            continue
        if st <= 0 or not runs:
            continue
        end = max(v.hi for v in runs)
        x = next(v.at for v in runs if v.hi == end)
        if not f["y"] - STOPS_OVER * st <= end <= f["y"] + STOPS_PT:
            continue
        lo, hi = end + 1.0, f["y"] + STOPS_CLEAR * st
        on = False
        for k in S.near.look(x - STOPS_BESIDE, lo, x + STOPS_BESIDE, hi):
            for pl in S.ink[k]["polys"] if k not in S.skip else ():
                on = on or any(abs(a[1] - b[1]) >= 2.0 and abs(a[0] - b[0]) <= 0.2 * abs(a[1] - b[1]) and min(abs(a[0] - x), abs(b[0] - x)) <= STOPS_BESIDE and min(a[1], b[1]) < hi and max(a[1], b[1]) > lo
                               for a, b in zip(pl, pl[1:]))
        if not on:
            out.append({"floor": f["floor"], "how": "one" if through else "at" if end >= f["y"] - STOPS_PT else "above", "pipes": len({k for k in (*mine, *may_be) if S.up[k].covers(up["y"], 0.0)})})
    return out


def _can_be(d: dict, g: dict) -> Tuple[Optional[str], List[str]]:
    """(the service the tag's letters say, every service a pipe of this tag may have)."""
    own = TAG_SERVICE.get(g["letters"] or "")
    can = [own] if own else list(d["services"])
    return own, ["hot water", "hot water return"] if own in ("hot water", "hot water return") else can


def _service_of(S: _Sheet, d: dict, g: dict) -> Dict[int, Optional[str]]:
    """The service of each upright pipe of a riser, where the drawing says it."""
    own, can = _can_be(d, g)
    runs = set(g["runs"])
    of: Dict[int, Optional[str]] = {}
    for k in runs:
        said = {n["service"] for n in S.notes if n["runs"] == [k] and n["service"]}
        if len(said) == 1:
            of[k] = next(iter(said))
        elif own and own != "hot water" or len(can) == 1:
            of[k] = can[0]
        elif set(can) == {"sanitary", "vent"} and len({S.up[u].dashed for u in runs}) == 2:
            of[k] = "vent" if S.up[k].dashed else "sanitary"
    # one note names three pipes, another two of the same three: the third is the service only the first note names
    named: Dict[tuple, set] = defaultdict(set)
    for n in S.notes:
        if len(n["runs"]) > 1 and n["service"] and set(n["runs"]) <= runs:
            named[(tuple(sorted(n["runs"])), round(n["y"], 1))].add(n["service"])
    sets = {(frozenset(k), frozenset(v)) for (k, _y), v in named.items() if len(k) == len(v)}
    for a, sa in sets:
        for b, sb in sets:
            if b < a and sb < sa and len(a - b) == 1:
                of.setdefault(next(iter(a - b)), next(iter(sa - sb)))
    return of


#: a size lettered at one distance from its pipe on every storey: to within this share of its lettering's height
SAME_OFF = 0.3
#: so many other risers of the diagram must show the distance before it says anything of one that does not show it itself
SHOWN_BY = 3


def _by_two(S: _Sheet, d: dict, groups: Sequence[dict]) -> None:
    """A stack and its vent run side by side with one size beside both, and the vent stands nearer to it. Where the vent is not drawn any more, lower down, the
    same size stands at the same distance from the stack: so it is the stack's on every storey, and of the vent the drawing says nothing sure. A pipe of a fixture may
    stand nearer to that lowest size: it is not the pipe's when the pipe has another size of its own. Marks the notes {"two": the stack's pipe, "two_sure": whether the
    riser shows it itself}."""
    near = lambda a, b, h: abs(a - b) <= SAME_OFF * h                                   # noqa: E731
    seen, shown = [], []
    tagged = {k for g in groups for k in g["runs"]}
    sizes: Dict[int, set] = defaultdict(set)
    for n in S.notes:
        if len(n["runs"]) == 1:
            sizes[n["runs"][0]].add(n["inches"])
    mid = lambda n: (n["box"][1] + n["box"][3]) / 2                                     # noqa: E731
    one = [n for n in S.notes if not n["service"] and not n["up"] and len(n["runs"]) == 1 and n.get("lines", 1) == 1 and d["above"] <= mid(n) <= d["to"]]
    for g in groups:
        if g["why"]:
            continue
        of = _service_of(S, d, g)
        if not {"vent", "sanitary"} <= set(of.values()):
            continue
        alone, by = [], []
        for n in one:
            k, y = n["runs"][0], mid(n)
            here = [u for u in of if S.up[u].covers(y, 2.0)]
            a = [u for u in here if of[u] == "sanitary"]
            if len(a) != 1:
                continue
            if of.get(k) == "vent":
                if not any(o["runs"] == a and _storey(d, mid(o)) == _storey(d, y) for o in S.notes):             # the stack has a size of its own there
                    by.append((n, a[0]))
            elif not any(of[u] == "vent" for u in here):
                rest = [u for _g, u in n.get("near") or () if u != k]
                if k == a[0] or k not in tagged and rest[:1] == a and sizes[k] - {n["inches"]}:
                    alone.append((n, S.up[a[0]].at - n["box"][0]))
        seen.append((g, alone, by))
        shown += [(g["tag"], m, x) for m, x in alone if any(m["inches"] == n["inches"] and near(x, S.up[a].at - n["box"][0], n["h"]) for n, a in by)]
    for g, alone, by in seen:
        for n, a in by:
            x = S.up[a].at - n["box"][0]
            own = [m for m, o in alone if m["inches"] == n["inches"] and near(x, o, n["h"])]
            if own:
                n["two"], n["two_sure"] = a, True
                for m in own:                                # it is the stack's, not that of the fixture's pipe beside it
                    m["runs"] = [next(u for u in g["runs"] if S.up[u].covers(mid(m), 2.0) and abs(S.up[u].at - m["box"][0] - x) <= SAME_OFF * m["h"])]
            elif len({t for t, m, o in shown if m["inches"] == n["inches"] and near(x, o, n["h"]) and t != g["tag"]}) >= SHOWN_BY:
                n["two"], n["two_sure"] = a, False


def _risers(S: _Sheet, d: dict, g: dict) -> List[Dict[str, Any]]:
    own, can = _can_be(d, g)
    base = {"tag": g["tag"], "at": [round(v, 1) for v in g["at"][0]]}
    if g["why"]:
        return [dict(base, service=None, sizes=[], doubt=[], passes=[], why=g["why"])]
    runs = set(g["runs"])
    of = _service_of(S, d, g)
    found: Dict[str, List[dict]] = defaultdict(list)
    doubt: Dict[str, List[dict]] = defaultdict(list)
    for n in S.notes:
        ks = n["runs"] or (n.get("runs1") or [])[:1]
        if not ks or not set(ks) <= runs:
            continue
        y = n.get("y", (n["box"][1] + n["box"][3]) / 2)
        st = _storey(d, y)
        if y > d["to"] or y < d["above"]:
            continue
        s = n["service"] or (of.get(ks[0]) if len(ks) == 1 else None) or (can[0] if len(can) == 1 else None)
        if n["service"] and len(ks) == 1 and of.get(ks[0]) and n["service"] != of[ks[0]] and not own:
            continue
        if own and s and s not in can:
            continue
        if s is None:
            continue
        rec = {"from": st[0], "to": st[1], "inches": n["inches"], "text": n["text"], "at": [round(v, 1) for v in n["box"]], "y": round(y, 1)}
        if n.get("two") is not None:                         # one size beside the stack and its vent: the stack's
            found[of[n["two"]]].append(rec if n["two_sure"] else dict(rec, unsure="likely"))
            rec = dict(rec, unsure="shared")
        (found if n["runs"] else doubt)[s].append(rec if n["runs"] else dict(rec, why=n["why"], corner=bool(n.get("corner")), pipe=[round(v, 1) for v in (S.up[ks[0]].at, S.up[ks[0]].lo, S.up[ks[0]].hi)]))
    out = []
    for s in sorted(set(found) | set(doubt) | {v for v in of.values() if v} | ({can[0]} if len(can) == 1 else set())):
        mine = [k for k in runs if of.get(k) == s] or [k for k in runs if of.get(k) is None]
        passes = []
        for f in d["floors"]:
            y = f["y"]
            here = [k for k in mine if S.up[k].covers(y, 0.0)]
            by = [k for k in mine if S.up[k].lo < y + 25 and S.up[k].hi > y - 25]
            if here and (len(here) == len(by) or any(of.get(k) == s for k in here)):
                passes.append(f["floor"])
        marks = [i for n in S.notes for i in (n.get("mark") or ((),))[0]]
        joints = sorted({round(y, 1) for k in mine for y in S.joints(k, marks)} | {round(y, 1) for k in mine for y in (S.up[k].lo, S.up[k].hi)})
        out.append(dict(base, service=s, lines={f["floor"]: round(f["y"], 1) for f in d["floors"]}, joints=joints, sizes=sorted(found[s], key=lambda q: q["y"]), doubt=sorted(doubt[s], key=lambda q: q["y"]), passes=passes, why=None))
        ends = _stops(S, d, mine, passes, [k for k in runs if of.get(k) is None])
        if ends:
            out[-1]["stops"] = ends
        on = sorted({t for k, t in g["on"] if k in mine})
        if on:                                               # the tags its pipe goes on under, lower down, after stepping aside
            out[-1]["goes_on"] = on
    return out or [dict(base, service=None, sizes=[], doubt=[], passes=[], why="no size stands at its pipe")]


# ── the size through a slab ────────────────────────────────────────────────

def _of_storey(under: Optional[str], over: Optional[str]) -> str:
    if under and over:
        a, b = N.said(under), N.said(over)
        return f"{a[:-len(' floor')] if a.endswith(' floor') and b.endswith(' floor') else a} to {b}"
    return f"above the {N.said(under)}" if under else f"below the {N.said(over)}"


def _skips(under: Optional[str], over: Optional[str]) -> bool:
    """Whether a floor between two lines of a diagram that follow each other was not read: a size between them may be of another storey. A building may have no 13th floor."""
    if not (str(under).isdigit() and str(over).isdigit()):
        return False
    a, b = int(under), int(over)
    return b - a > 1 and (a, b) != (12, 14)


#: a vent under this size is commonly made larger where it goes through the roof, so frost does not close it
VTR_IN = 4.0


#: why a size that is given is not sure
UNSURE = {"shared": "the {size} printed at each storey stands by the drain and its vent side by side, and {sheet} prints no size that is surely the vent's",
          "likely": "the {size} printed at each storey stands by the drain and its vent side by side; at other risers of {sheet} the same print is the drain's, at this one the drawing does not show it"}


class Sizes:
    """What the riser diagrams of a set say of a pipe, by its tag, its service and the slab it goes through. `readings`: `read` of each riser sheet."""

    def __init__(self, readings: Optional[Iterable[dict]], corner: Optional[bool] = None):
        self.readings = list(readings or ())
        self.corner = corner                                 # a person's word that the size in the corner of a riser and its branch is the riser's
        self.by: Dict[Tuple[str, str], List[dict]] = defaultdict(list)
        self.tags: Dict[str, set] = defaultdict(set)
        self.why: Dict[Tuple[str, str], str] = {}
        for r in self.readings:
            for d in r.get("diagrams") or ():
                for q in d["risers"]:
                    for s in [q["service"]] if q["service"] else d["services"]:
                        self.tags[q["tag"]].add(s)
                    if q["service"]:
                        self.by[(q["tag"], q["service"])].append(dict(q, sheet=r["sheet"], floors=d["floors"]))
                    elif q["why"]:
                        for s in d["services"]:
                            self.why[(q["tag"], s)] = f"{r['sheet']} draws riser {q['tag']}, and {q['why']}"

    def by_floors(self, service: str, risers: Dict[str, set]) -> Dict[str, Dict[str, Any]]:
        """{riser: its size} from the diagrams of this service that carry no tags. `risers`: {a riser of the plans: the floors it goes through}. A pipe of such a diagram is
        a riser's when the two go through the same floors, and no other pipe of the diagram and no other riser of the plans goes through just those."""
        out: Dict[str, Dict[str, Any]] = {}
        ds = [(r["sheet"], [q for q in d["loose"] if q["service"] == service], d["floors"]) for r in self.readings for d in r.get("diagrams") or () if d.get("loose")]
        ds = [x for x in ds if x[1]]
        if len(ds) != 1:                                     # two such diagrams: which of them a riser is on, nobody says
            return out
        sheet, pipes, fl = ds[0]
        for tag, floors in risers.items():
            same = [q for q in pipes if set(q["passes"]) == set(floors)]
            if len(same) == 1 and sum(1 for v in risers.values() if set(v) == set(floors)) == 1 and same[0]["inches"]:
                q = same[0]
                on = [f for f in reversed(fl) if f in floors]
                words = f"the {N.said(on[0])}" if len(on) == 1 else f"the {N.said(on[0])} up to the {N.said(on[-1])}"
                out[tag] = {"sides": [q["inches"]], "status": "printed", "inches": q["inches"], "text": Z.said(q["inches"]), "sheet": sheet, "quote": q["text"], "why": None, "maybe": None,
                            "says": f"size from {sheet}, which prints no riser tags: the only {service} pipe there that goes through {words}{' alone' if len(on) == 1 else ''}, as riser {tag} does on the plans"}
        return out

    def _corner(self, q: dict) -> List[dict]:
        return [z for z in q["doubt"] if z.get("corner")] if self.corner else []

    def through(self, tag: Optional[str], service: Optional[str], floor: str) -> Optional[Dict[str, Any]]:
        """{"status": "printed" | "to_confirm", "inches", "text", "sheet", "quote", "says", "why", "maybe"} of the pipe where it goes through the slab of a floor;
        None when no riser diagram draws the pipe at that floor. "says" is where the size is from, in words."""
        if not tag or not service:
            return None
        rows = [q for q in self.by.get((tag, service), ()) if floor in q["lines"]]
        if not rows:
            why = self.why.get((tag, service))
            return self._no(why) if why else None
        got = [self._one(q, tag, service, floor) for q in rows]
        ok = [g for g in got if g["status"] == "printed"]
        bad = [g for g in got if g.get("clash")]
        if bad and ok:                                       # a second diagram does not settle what the first one contradicts
            return self._no("; ".join(g["why"] for g in bad) + "; " + " and ".join(f"{g['sheet']} prints {g['text']}" for g in ok), "; ".join(g["quote"] for g in bad + ok), clash=True)
        if len({g["inches"] for g in ok}) > 1:
            return self._no("the riser diagrams print different sizes for it: " + " and ".join(f"{g['text']} on {g['sheet']}" for g in ok), "; ".join(g["quote"] for g in ok))
        if ok:
            return ok[0]
        return bad[0] if bad else max(got, key=lambda g: g.get("maybe") is not None)

    @staticmethod
    def _no(why: str, quote: Optional[str] = None, **more) -> Dict[str, Any]:
        return {"status": "to_confirm", "inches": None, "text": None, "sheet": None, "quote": quote, "says": None, "why": why, "maybe": None, **more}

    def _one(self, q: dict, tag: str, service: str, floor: str) -> Dict[str, Any]:
        sheet, fl = q["sheet"], q["floors"]
        i = fl.index(floor)
        sizes = [z for z in q["sizes"] + self._corner(q) if not _skips(z["from"], z["to"])]
        under = [z for z in sizes if z["to"] == floor]
        over = [z for z in sizes if z["from"] == floor]
        passes = floor in q["passes"]
        below = fl[i + 1] if i + 1 < len(fl) else None
        above = fl[i - 1] if i else None
        for zs, a, b in ((under, below, floor), (over, floor, above)):
            vals = sorted({z["inches"] for z in zs})
            if len(vals) > 1:
                return self._no(f"{sheet} prints {' and '.join(map(Z.said, vals))} at riser {tag} in one storey ({_of_storey(a, b)})", "; ".join(z["text"] for z in zs), clash=True)
        name = f"riser {tag} on {sheet}"
        a, b = under[0] if under else None, over[0] if over else None

        def ok(v, says, zs, unsure=None):
            of_v = [z for z in zs if z["inches"] == v]
            kind = {z.get("unsure") for z in of_v}
            if None not in kind and not unsure:              # every print of it stands by a stack and its vent
                unsure = UNSURE["shared" if "shared" in kind else "likely"].format(size=Z.said(v), sheet=sheet)
            return {**({"unsure": unsure, "unsure_kind": "next" if None in kind else "shared" if "shared" in kind else "likely"} if unsure else {}), "sides": sorted({z["inches"] for z in zs}), "status": "printed", "inches": v, "text": Z.said(v), "sheet": sheet, "quote": "; ".join(dict.fromkeys(z["text"] for z in zs)), "says": says, "why": None, "maybe": None}
        if service == "vent" and floor == "roof" and not b:
            if q.get("roof"):
                return ok(q["roof"]["inches"], f"size from {sheet}, printed at the riser's vent through the roof", [z for z in (a, dict(q["roof"], text=q["roof"]["text"])) if z])
            if a and a["inches"] < VTR_IN:
                return self._no(f"{sheet} prints {Z.said(a['inches'])} for riser {tag} under the roof and no size where it goes through the roof, where a vent this small is often made larger", a["text"], maybe=a["inches"])
        if a and b and a["inches"] == b["inches"]:
            return ok(a["inches"], f"size from {sheet}, printed under and over the {N.said(floor)}", [a, b])
        if a or b:
            big = max((z for z in (a, b) if z), key=lambda z: z["inches"])
            words = _of_storey(big["from"], big["to"])
            if passes:
                small = min((a, b), key=lambda z: z["inches"]) if a and b else None
                other = f"; {Z.said(small['inches'])} is printed {_of_storey(small['from'], small['to'])}, and the larger is taken" if small else ""
                return ok(big["inches"], f"size from {sheet}, {words}{other}", [z for z in (a, b) if z])
            return self._no(f"{sheet} prints {Z.said(big['inches'])} ({words}) for riser {tag}, and does not draw the pipe through the line of the {N.said(floor)}", big["text"], maybe=big["inches"], not_through=True)
        if passes:
            y = q["lines"][floor]
            lo = max((z for z in sizes if z["y"] < y), key=lambda z: z["y"], default=None)
            hi = min((z for z in sizes if z["y"] > y), key=lambda z: z["y"], default=None)
            if lo and hi:
                between = [f for f in fl if lo["y"] < q["lines"][f] < hi["y"]]
                same = {z["inches"] for z in sizes if z["y"] in (lo["y"], hi["y"])}
                if len(same) == 1 and all(f in q["passes"] for f in between) and not any(lo["y"] < j < hi["y"] for j in q["joints"]):
                    return ok(lo["inches"], f"size from {sheet}: {Z.said(lo['inches'])} is printed higher up ({_of_storey(lo['from'], lo['to'])}) and lower down ({_of_storey(hi['from'], hi['to'])}), and the pipe runs between them without a joint", [lo, hi])
                if len(same) == 1:
                    return self._no(f"{sheet} prints no size for riser {tag} right under or over the {N.said(floor)}; {Z.said(lo['inches'])} stands higher up and lower down, and something joins the pipe between them", lo["text"], maybe=lo["inches"])
        if any(floor in (z["from"], z["to"]) and _skips(z["from"], z["to"]) for z in q["sizes"]):
            return self._no(f"{sheet} prints a size at riser {tag}, and not every floor line of the diagram by the {N.said(floor)} could be read: which storey it is of, is not known")
        near = [z for z in q["doubt"] if floor in (z["from"], z["to"]) and not _skips(z["from"], z["to"])]
        vals = {z["inches"] for z in near if z.get("corner")} or {z["inches"] for z in near}
        if near:
            z = near[0]
            return self._no(f"on {sheet} {' and '.join(map(Z.said, sorted(vals)))} stands at riser {tag} by the {N.said(floor)}, and {z['why']}", "; ".join(dict.fromkeys(z["text"] for z in near)), maybe=next(iter(vals)) if len(vals) == 1 else None,
                            on=sheet, corner=len(vals) == 1 and all(z.get("corner") for z in near if z["inches"] in vals), at=[tag, next(z["at"] for z in near if z["inches"] in vals)])
        # the storey next to the two at this slab, on the same pipe: a size of a pipe that goes on, and never a sure one
        nxt = [z for z in sizes if passes and (i >= 2 and (z["from"], z["to"]) == (fl[i - 1], fl[i - 2]) and fl[i - 1] in q["passes"]
                                               or i + 2 < len(fl) and (z["from"], z["to"]) == (fl[i + 2], fl[i + 1]) and fl[i + 1] in q["passes"])]
        if len({z["inches"] for z in nxt}) == 1 and not (service == "vent" and floor == "roof"):
            z = nxt[0]
            words = _of_storey(z["from"], z["to"])
            # what is printed on the other side of the slab is of the same pipe: it changes its size somewhere between, and nobody can say on which side
            side = lambda w: "over" if w["from"] in fl and fl.index(w["from"]) <= i else "under" if w["to"] in fl and fl.index(w["to"]) >= i else None                      # noqa: E731
            other = [w for w in [*sizes, *q["doubt"]] if w["inches"] != z["inches"] and {side(w), side(z)} == {"over", "under"}]
            if other:
                w = min(other, key=lambda w: min(abs(fl.index(w[k]) - i) for k in ("from", "to") if w[k] in fl))
                return self._no(f"{sheet} prints {Z.said(z['inches'])} for riser {tag} in the next storey ({words}) and {Z.said(w['inches'])} on the other side of the slab ({_of_storey(w['from'], w['to'])}): "
                                f"which of the two passes the {N.said(floor)} is not printed", f"{z['text']}; {w['text']}", differ=sorted({z["inches"], w["inches"]}))
            y = q["lines"][floor]
            if any(min(z["y"], y) < j < max(z["y"], y) for j in q["joints"]):
                return self._no(f"{sheet} prints {Z.said(z['inches'])} for riser {tag} in the next storey ({words}), and something joins the pipe between that print and the {N.said(floor)}: "
                                "the pipe may have another size there", z["text"], maybe=z["inches"])
            return ok(z["inches"], f"size from {sheet}, printed in the next storey ({words}), not at this floor", nxt[:1],
                      f"{sheet} prints {Z.said(z['inches'])} for riser {tag} in the next storey ({words}) and nothing right under or over the {N.said(floor)}; no other size is printed between")
        up = [z for z in sizes if i >= 2 and (z["from"], z["to"]) == (fl[i - 1], fl[i - 2])] if not passes else []          # of the part of the pipe over this floor
        if len({z["inches"] for z in up}) == 1:
            return self._no(f"{sheet} prints {Z.said(up[0]['inches'])} ({_of_storey(up[0]['from'], up[0]['to'])}) for riser {tag}, and does not draw the pipe through the line of the {N.said(floor)}", up[0]["text"], maybe=up[0]["inches"], not_through=True)
        return self._no(f"{sheet} draws riser {tag} and prints no size for the {service} pipe by the {N.said(floor)}")


__all__ = ["draws", "read", "Sizes", "TAG_SERVICE"]
