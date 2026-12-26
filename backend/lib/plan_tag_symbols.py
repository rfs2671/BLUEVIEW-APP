"""Tag symbols on a drawing: a label inside a small closed outline.

    word_frame(page)              the page's words in the DRAWINGS' frame
    tag_symbols(page)             every label inside a small closed outline
    grid_bubbles(symbols)         the ones that are gridline bubbles
    shape_votes(symbols, marks)   mark -> {shape: n}

A door, window or equipment tag is drawn as a label in a symbol: a hexagon
for a window, a rounded box for a door, a diamond for a wall type, a circle
for a grid line. The label is TEXT (the text layer) and the symbol is an
OUTLINE (a closed path), so a tag symbol is found where a word lies inside a
small closed path - nothing is OCR'd and nothing is read from a picture.
That is what lets a drawing with NO door/window layers (most offices' PDFs)
prove its tags: lib.plan_openings.floor_records uses the layers when a page
has them (588 Boyland) and this module when it has none.

THE SHAPE IS PART OF THE TAG. 588 draws W1 twice - a wall type in a diamond
and a window type in a hexagon. A mark is a (label, shape) pair: the schedule
sheet's own bubble, or failing that the one shape the plans draw it in, says
which symbol is the mark's; the other is not counted, and two shapes with no
schedule bubble to choose between them refuse the mark.

WORD FRAME. lib.plan_page reads words with pdfplumber and drawings with
pdfium. On a PDF whose page box does not start at (0, 0) (Baily's AR.pdf:
-1296,-864 .. 1296,864) the two frames differ by that origin, so a word never
lies inside its own bubble. word_frame returns the words shifted into the
drawings' frame when that puts every word on the page and leaves them alone
otherwise; a page it cannot align gets no tag symbols (the reason is
returned, never a guess).
"""
from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any, Dict, List, Optional, Sequence, Tuple

#: a tag bubble is smaller than this in both directions (points)
MAX_SYMBOL_PT = 60.0
#: ... and larger than this in its longer direction
MIN_SYMBOL_PT = 5.0
#: its text is at most this many characters once joined
MAX_TEXT = 12
#: two symbols with the same text whose centres are this close are one drawn twice
DUP_PT = 2.0
#: a ring crossed by other lines is looked for again among the pieces this close to the label (points)
TIGHT_PT = 8.0
#: grid bubbles: this many same-size circles in a line
GRID_MIN = 4

#: this many words (or this share of them) may lie off the page's edge
OFF_PAGE_FEW, OFF_PAGE_SHARE = 5, 0.02

WordBox = Tuple[str, float, float, float, float, str]


def word_frame(page) -> Tuple[Optional[List[WordBox]], str]:
    """(word boxes in the drawings' frame, note). None boxes when the two
    frames cannot be reconciled."""
    boxes = list(page.directed_word_boxes)
    l, b = page._box[0], page._box[1]
    W, H = page.width, page.height

    def inside(dx, dy):
        n = 0
        for w in boxes:
            cx, cy = (w[1] + w[3]) / 2 + dx, (w[2] + w[4]) / 2 + dy
            n += (-2 <= cx <= W + 2 and -2 <= cy <= H + 2)
        return n

    if not boxes:
        return [], "no words"
    if getattr(page, "frame_shift", None):
        return boxes, f"shifted by the page origin {page.frame_shift} (PlanPage, proven)"
    def shifted():
        return [(t, x0 - l, y0 + b, x1 - l, y1 + b, d) for t, x0, y0, x1, y1, d in boxes], \
            f"shifted by the page origin ({-l:g}, {b:g})"

    def seen(got):
        """The words a person sees: one off the page's edge is on no sheet."""
        return [w for w in got if -2 <= (w[1] + w[3]) / 2 <= W + 2 and -2 <= (w[2] + w[4]) / 2 <= H + 2]
    here, there = inside(0, 0), inside(-l, b) if getattr(page, "rotation", 0) == 0 and (l or b) else -1
    if here == len(boxes):
        return boxes, "aligned"
    if there == len(boxes):
        return shifted()
    # A FEW WORDS OFF THE PAGE'S EDGE do not put the rest in another frame. With an origin that could be the shift, the
    # frame is the one that keeps the words on the page when the other loses many
    few = max(OFF_PAGE_FEW, OFF_PAGE_SHARE * len(boxes))
    if len(boxes) - here <= min(few, 0.5 * len(boxes)) and (there < 0 or here - there > 2 * few):
        return seen(boxes), f"aligned; {len(boxes) - here} word(s) lie off the page"
    if there >= 0 and len(boxes) - there <= few and there - here > 2 * few:
        got, note = shifted()
        return seen(got), f"{note}; {len(boxes) - there} word(s) lie off the page"
    return None, (f"the words and the drawings are in different frames and no shift of the "
                  f"page origin reconciles them (page box {page._box}, rotation {page.rotation})")


# ── shape ────────────────────────────────────────────────────────────────────

def _polygon(items) -> Optional[List[Tuple[float, float]]]:
    """The closed path as a polygon (curves flattened), or None when the items
    are not one closed contiguous path."""
    pts: List[Tuple[float, float]] = []
    cur = None
    for it in items:
        if it[0] == "l":
            p, q = it[1], it[2]
            if cur is not None and math.dist(cur, p) > 0.6:
                return None
            if cur is None:
                pts.append((p[0], p[1]))
            pts.append((q[0], q[1]))
            cur = q
        elif it[0] == "c":
            p0, c1, c2, p3 = it[1], it[2], it[3], it[4]
            if cur is not None and math.dist(cur, p0) > 0.6:
                return None
            if cur is None:
                pts.append((p0[0], p0[1]))
            for k in range(1, 7):
                t = k / 6
                u = 1 - t
                pts.append((u ** 3 * p0[0] + 3 * u * u * t * c1[0] + 3 * u * t * t * c2[0] + t ** 3 * p3[0],
                            u ** 3 * p0[1] + 3 * u * u * t * c1[1] + 3 * u * t * t * c2[1] + t ** 3 * p3[1]))
            cur = p3
        else:
            return None
    if len(pts) < 3 or math.dist(pts[0], pts[-1]) > 0.8:
        return None
    return pts


def _area(pts) -> float:
    return abs(sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1]
                   for i in range(len(pts)))) / 2


def shape_of(items, rect) -> Optional[str]:
    """A coarse class of a closed outline: "diamond", "rect" (square or
    rounded corners), "hexagon", "circle", or None (not a tag-like outline).
    Decided from how much of its bounding box the outline fills and from
    where its corners are, so rounded corners and curve flattening do not
    change the class."""
    pts = _polygon(items)
    if pts is None:
        return None
    w, h = rect[2] - rect[0], rect[3] - rect[1]
    if w <= 0 or h <= 0:
        return None
    ratio = _area(pts) / (w * h)
    cx, cy = (rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2
    if ratio < 0.68 and w / h < 1.4 and h / w < 1.4:
        return "diamond" if 0.35 <= ratio else None
    if ratio >= 0.9:
        return "rect"
    if ratio < 0.62 and not _mirrored(pts, cx, 0.08 * max(w, h)):
        return None                     # a thin shape lying askew (a door's leaf standing open) fills little of its box
    # 0.62 .. 0.9: a hexagon or a circle (or an ellipse). A circle's boundary
    # is at one radius from its centre; a hexagon's has flats and points.
    # Normalise by the half-axes so an elongated hexagon is judged on shape.
    rs = [math.hypot((x - cx) / (w / 2), (y - cy) / (h / 2)) for x, y in pts]
    mean = sum(rs) / len(rs)
    spread = (max(rs) - min(rs)) / mean if mean else 1.0
    if spread < 0.085:
        return "circle"
    # NOT A HEXAGON UNLESS IT HAS CORNERS. A rounded box (a stadium: two flat
    # sides and two half-round ends, Baily's door tags) fills 0.85-0.9 of its
    # box too and used to be called a hexagon. A hexagon turns sharply at
    # about six points; a rounded box turns gently all the way round. Anything
    # between those (one to three sharp turns, or a ragged outline) is not
    # classed at all: a shape in doubt is never counted.
    corners = _sharp_corners(pts, 0.15 * min(w, h))
    if corners == 0:
        return "rect"
    if not 5 <= corners <= 7:
        return None
    # (a hexagon is the same turned half round. A frame with ONE point, like a house or a shield, is another mark's: a wall
    # type's beside a door's hexagon, with the same number in it)
    return "hexagon" if _turned(pts, cx, cy, 0.15 * min(w, h)) else "house"


def _turned(pts, cx: float, cy: float, near: float) -> bool:
    """The outline is the same turned half round its centre."""
    def off(p):
        best = float("inf")
        for a, b in zip(pts, [*pts[1:], pts[0]]):
            d2 = (b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2
            s = max(0.0, min(1.0, ((p[0] - a[0]) * (b[0] - a[0]) + (p[1] - a[1]) * (b[1] - a[1])) / d2)) if d2 else 0.0
            best = min(best, math.hypot(p[0] - a[0] - s * (b[0] - a[0]), p[1] - a[1] - s * (b[1] - a[1])))
        return best
    return all(off((2 * cx - x, 2 * cy - y)) <= near for x, y in pts)


def _mirrored(pts, cx: float, near: float) -> bool:
    """The outline is the same left and right, as a tag's is and a thing lying askew is not."""
    def off(p):
        got = []
        for a, b in zip(pts, pts[1:]):
            dx, dy = b[0] - a[0], b[1] - a[1]
            t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / ((dx * dx + dy * dy) or 1.0)))
            got.append(math.dist(p, (a[0] + t * dx, a[1] + t * dy)))
        return min(got)
    return all(off((2 * cx - x, y)) <= near for x, y in pts)


def _sharp_corners(pts, window: float) -> int:
    """How many distinct places the closed outline turns by 35 degrees or more,
    the direction taken over `window` points of arc length either side so a
    curve drawn as many short lines does not read as a corner."""
    n = len(pts)
    seg = [math.dist(pts[i], pts[(i + 1) % n]) for i in range(n)]
    per = sum(seg)
    if per <= 0 or n < 4:
        return 0

    def walk(i, step):
        d, j = 0.0, i
        for _ in range(n):
            k = (j + step) % n
            d += seg[j] if step > 0 else seg[k]
            j = k
            if d >= window:
                break
        return pts[j]
    flags = []
    for i in range(n):
        a, b = walk(i, -1), walk(i, 1)
        v1 = (pts[i][0] - a[0], pts[i][1] - a[1])
        v2 = (b[0] - pts[i][0], b[1] - pts[i][1])
        n1, n2 = math.hypot(*v1), math.hypot(*v2)
        if n1 == 0 or n2 == 0:
            flags.append(False)
            continue
        c = max(-1.0, min(1.0, (v1[0] * v2[0] + v1[1] * v2[1]) / (n1 * n2)))
        flags.append(math.degrees(math.acos(c)) >= 35.0)
    # flagged vertices closer than `window` along the outline are one corner
    pos, acc = [], 0.0
    for i in range(n):
        pos.append(acc)
        acc += seg[i]
    hits = [pos[i] for i in range(n) if flags[i]]
    if not hits:
        return 0
    corners = 1 + sum(1 for a, b in zip(hits, hits[1:]) if b - a > window)
    if len(hits) > 1 and corners > 1 and (hits[0] + per - hits[-1]) <= window:
        corners -= 1                                    # the last and the first are one
    return corners


# ── outlines with a label ────────────────────────────────────────────────────

def _join(ws: Sequence[WordBox]) -> str:
    """The words inside one outline as the label reads: left to right for
    upright text, bottom to top for text turned up, and so on."""
    from lib.plan_openings import once
    ws = once(ws)                       # a word printed twice on one spot (a bold look) is read once
    d = Counter(w[5] for w in ws).most_common(1)[0][0]
    if d == "ltr":
        key = lambda w: ((w[1] + w[3]) / 2, (w[2] + w[4]) / 2)
        order = sorted(ws, key=key)
    elif d == "rtl":
        order = sorted(ws, key=lambda w: -((w[1] + w[3]) / 2))
    elif d == "ttb":
        order = sorted(ws, key=lambda w: (w[2] + w[4]) / 2)
    else:                                       # btt
        order = sorted(ws, key=lambda w: -((w[2] + w[4]) / 2))
    return "".join(w[0] for w in order).strip().upper()


def two_lines(ws: Sequence[WordBox]) -> Optional[Tuple[str, ...]]:
    """The lines of a tag, the first line first, when what is written in it is two lines or more: a mark over its size or
    over its hardware set, or a tag of three cells. None for one line and for words not all written the same way."""
    if len(ws) < 2 or len({w[5] for w in ws}) != 1:
        return None
    up = ws[0][5] in ("ttb", "btt")
    across = (lambda w: (w[1] + w[3]) / 2) if up else (lambda w: (w[2] + w[4]) / 2)
    tall = min((w[3] - w[1] if up else w[4] - w[2]) for w in ws)
    lines: List[List[WordBox]] = []
    for w in sorted(ws, key=across):
        if lines and across(w) - across(lines[-1][-1]) <= 0.35 * tall:
            lines[-1].append(w)
        else:
            lines.append([w])
    if len(lines) < 2 or any(across(b[0]) - across(a[-1]) < 0.7 * tall for a, b in zip(lines, lines[1:])):
        return None
    if ws[0][5] in ("ttb", "rtl"):              # (text turned down: its first line is the right one)
        lines.reverse()
    return tuple(_join(ln) for ln in lines)


def as_marked(t: Dict[str, Any], marks) -> Dict[str, Any]:
    """A TAG OF TWO LINES IS ITS MARK'S: the first line is a mark of the schedules and the second is none (a size, a
    hardware set). It is one tag of that mark, with what is under it kept ("under"). When the two lines run together also
    spell a listed mark, or both are listed, which it is is not known from the text, and it is read as neither. A TAG OF
    MORE LINES is the one listed mark that stands in it, and its lines are never run together into a mark nobody printed."""
    if len(t.get("lines") or ()) > 2:
        here = [x for x in t["lines"] if x in marks]
        if t["text"] in marks:
            return t if not here else dict(t, text="/".join(t["lines"]))
        return dict(t, text=here[0], under=" ".join(x for x in t["lines"] if x != here[0])) if len(here) == 1 else \
            dict(t, text="/".join(t["lines"]))
    a, b = t.get("lines") or ("", "")
    if not a or a not in marks or t["text"] == b and b in marks:
        return t
    if b in marks or t["text"] in marks and t["text"] != a:
        return dict(t, text=f"{a}/{b}") if t["text"] in marks else t
    return dict(t, text=a, under=b)


def _holds(r, inside: Sequence[WordBox], cells) -> bool:
    """AN OUTLINE HOLDS ITS LABEL: it is as wide as a letter is tall (a leaf's outline is a strip a label crosses), and a
    length in it is the whole of what is written there (a basin a dimension runs over holds half of one)."""
    tall = min(min(w[3] - w[1], w[4] - w[2]) for w in inside)
    if min(r[2] - r[0], r[3] - r[1]) < 0.6 * tall:
        return False
    if not any(re.search(r"\d ?['\"\u2019\u201d\u2032\u2033]", w[0]) for w in inside):
        return True
    mine = {id(w) for w in inside}
    for w in inside:
        gap, level = 0.8 * tall, w[3] - w[1] >= w[4] - w[2]
        for ix in range(int((w[1] - 40) // 80), int((w[3] + 40) // 80) + 1):
            for iy in range(int((w[2] - 40) // 80), int((w[4] + 40) // 80) + 1):
                for v in cells.get((ix, iy), ()):
                    if id(v) in mine or v[5] != w[5]:
                        continue
                    off, apart = (abs(v[2] + v[4] - w[2] - w[4]) / 2, max(v[1] - w[3], w[1] - v[3])) if level else \
                        (abs(v[1] + v[3] - w[1] - w[3]) / 2, max(v[2] - w[4], w[2] - v[4]))
                    if off <= 0.35 * tall and -0.3 * tall <= apart <= gap:
                        return False
    return True


def _mark_over_size(box, inside: Sequence[WordBox]) -> Optional[str]:
    """The mark of a tag split in two, a mark over the size of its door (lib.plan_openings.tags_in), else None."""
    from lib.plan_openings import tags_in
    got = tags_in(box, [(w[0], (w[1] + w[3]) / 2, (w[2] + w[4]) / 2) for w in inside])
    return got[0]["text"] if got and len(got) == 1 and not any(str(w[0]).strip().isdigit() for w in inside) else None


def tag_symbols(page, *, boxes: Optional[Sequence[WordBox]] = None) -> Dict[str, Any]:
    """{"symbols": [{"text", "x", "y", "box", "shape", "table"}], "why": None | str}.

    Every small closed outline with words inside it, de-duplicated (an outline
    drawn twice is one). `table` is True for a label in a table row (a legend
    or a schedule listing the tag; not a tag on the plan). `why` is set, and
    `symbols` empty, when the page's words cannot be put in the drawings'
    frame."""
    if boxes is None:
        boxes, note = word_frame(page)
        if boxes is None:
            return {"symbols": [], "why": note, "empty": 0}
    cands = []
    for d in page.drawings:
        r = d.get("rect")
        if not r:
            continue
        w, h = r[2] - r[0], r[3] - r[1]
        if not (MIN_SYMBOL_PT <= max(w, h) <= MAX_SYMBOL_PT and min(w, h) >= 3.0):
            continue
        cands.append(d)
    if not cands:
        return {"symbols": [], "why": None, "empty": 0}
    dark = _dark_segments(page.drawings)
    cells: Dict[Tuple[int, int], List[WordBox]] = {}
    for wb in boxes:
        cells.setdefault((int(((wb[1] + wb[3]) / 2) // 80), int(((wb[2] + wb[4]) / 2) // 80)), []).append(wb)
    out: List[Dict[str, Any]] = []
    empty = 0
    for d in cands:
        r = d["rect"]
        shape = shape_of(d["items"], r)
        if shape is None or not _outlined(d, dark):
            continue
        gx, gy = int(((r[0] + r[2]) / 2) // 80), int(((r[1] + r[3]) / 2) // 80)
        inside = [wb for ix in (gx - 1, gx, gx + 1) for iy in (gy - 1, gy, gy + 1)
                  for wb in cells.get((ix, iy), ())
                  if r[0] - 0.5 <= (wb[1] + wb[3]) / 2 <= r[2] + 0.5
                  and r[1] - 0.5 <= (wb[2] + wb[4]) / 2 <= r[3] + 0.5]
        if not inside:
            # a tag-shaped outline with no text in it: its label is drawn as
            # outlines (or is not there) - counted, so a refusal can say so
            empty += (shape in ("hexagon", "diamond") or (shape == "rect" and len(d["items"]) > 8)) \
                and max(r[2] - r[0], r[3] - r[1]) >= 8.0
            continue
        text = _mark_over_size(r, inside) or _join(inside)
        if not text or len(text) > MAX_TEXT or not _holds(r, inside, cells):
            continue
        out.append({"text": text, "x": (r[0] + r[2]) / 2, "y": (r[1] + r[3]) / 2,
                    "box": tuple(r), "shape": shape, "table": False, "lines": two_lines(inside),
                    "_words": tuple(sorted(id(wb) for wb in inside))})
    out = _one_outline_each(out, boxes)
    # an outline drawn as several separate dark pieces (Baily's rounded door
    # tags: two flat sides and two end caps) is a symbol when the pieces join
    # into a ring around a word
    # a word is spoken for by a symbol that reads as a TAG; a "symbol" round a dimension or a note ('36"X84"84"',
    # '1.5HR.FRSC36' - a leaf swing and a fire-door callout drawn as one outline) holds words, it does not own them
    covered = {id(wb) for wb in boxes if any(
        s_["box"][0] - 0.5 <= (wb[1] + wb[3]) / 2 <= s_["box"][2] + 0.5 and
        s_["box"][1] - 0.5 <= (wb[2] + wb[4]) / 2 <= s_["box"][3] + 0.5 for s_ in out if _tag_like(s_["text"]))}
    rings = _ring_symbols(page.drawings, [wb for wb in boxes if id(wb) not in covered])
    out += [r_ for r_ in rings if not r_.get("tight")]
    out += _drop_overlaps([r_ for r_ in rings if r_.get("tight")], out)
    # one outline drawn twice (fill and stroke as two paths) is one symbol
    out.sort(key=lambda s: (s["text"], s["x"], s["y"]))
    dedup: List[Dict[str, Any]] = []
    for s in out:
        again = False
        for t in reversed(dedup):               # sorted from left to right: another tag may stand between the two prints
            if t["text"] != s["text"] or s["x"] - t["x"] >= DUP_PT:
                break
            again = again or math.hypot(t["x"] - s["x"], t["y"] - s["y"]) < DUP_PT
        if not again:
            dedup.append(s)
    # a label in a table row is not a tag on the plan
    regions = proven_schedule_regions(page)
    # A SYMBOL IN A TABLE-LIKE STRUCTURE IS NEVER COUNTED, AND NEVER EXCUSED: `table` only says "do not count me as a tag
    # without asking". The census (printed_places) keeps the word, so a mark with such a place is short and is ASKED
    # ("is this a tag on the plan, or a row of a table?"). Nothing on a plan sheet is dropped automatically.
    for s in dedup:
        b = s["box"]
        s["table"] = in_proven_region((s["text"], b[0], b[1], b[2], b[3], "ltr"), regions)
    try:
        like = schedule_like_places(page, sorted({s["text"] for s in dedup}), boxes=boxes)
    except Exception:
        like = {}
    for s in dedup:
        if not s["table"] and any(abs(s["x"] - lx) < 8 and abs(s["y"] - ly) < 8 for lx, ly in like.get(s["text"], [])):
            s["table"] = True
    for g in grid_bubbles(dedup, page.drawings):
        g["grid"] = True                  # circles of one size in a line: never counted as a tag, and ASKED about
    return {"symbols": dedup, "why": None, "empty": int(empty)}


def _one_outline_each(out: List[Dict[str, Any]], boxes: Sequence[WordBox]) -> List[Dict[str, Any]]:
    """ONE PRINTED WORD IS ONE TAG, whatever else is drawn round it: a tag printed over a fixture or in a corner of a
    cabinet stands inside that outline too. Its own outline is the one it stands in the middle of, and of two such the
    smaller."""
    at = {id(wb): wb for wb in boxes}
    by: Dict[Tuple[int, ...], List[Dict[str, Any]]] = {}
    for s in out:
        by.setdefault(s.pop("_words"), []).append(s)
    keep: set = set()
    for ids, its in by.items():
        ws = [at[i] for i in ids]
        mid = ((min(w[1] for w in ws) + max(w[3] for w in ws)) / 2, (min(w[2] for w in ws) + max(w[4] for w in ws)) / 2)
        off = [math.dist((s["x"], s["y"]), mid) for s in its]
        close = [s for s, d in zip(its, off) if d <= min(off) + 1.0]
        keep.add(id(min(close, key=lambda s: (s["box"][2] - s["box"][0]) * (s["box"][3] - s["box"][1]))))
    return [s for s in out if id(s) in keep]


def _hull(pts):
    pts = sorted(set((round(x, 2), round(y, 2)) for x, y in pts))
    if len(pts) < 3:
        return pts

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lo, up = [], []
    for p in pts:
        while len(lo) >= 2 and cross(lo[-2], lo[-1], p) <= 0:
            lo.pop()
        lo.append(p)
    for p in reversed(pts):
        while len(up) >= 2 and cross(up[-2], up[-1], p) <= 0:
            up.pop()
        up.append(p)
    return lo[:-1] + up[:-1]


#: THE ENDS NEAR ONE WORD, FILED BY 1pt CELL. Two pieces touch when an end of one is within 0.5pt of an
#: end of the other; such ends lie in the same cell or one beside it, so each end looks at the few ends in
#: the 3 x 3 cells round it, not at every end of every other piece (a dense plan has hundreds of pieces
#: near one word, each a polyline of dozens of ends: the all-pairs test was 300 million distance calls on
#: Baily's six floors). The test itself is unchanged: math.dist(p, q) <= 0.5, and a non-finite end is
#: within 0.5pt of nothing.
def _end_index(pieces, near):
    cells: Dict[Tuple[int, int], List[Tuple[int, Tuple[float, float]]]] = {}
    for k in near:
        for q in pieces[k]["ends"]:
            if math.isfinite(q[0]) and math.isfinite(q[1]):
                cells.setdefault((math.floor(q[0]), math.floor(q[1])), []).append((k, q))
    return cells


def _touching(cells, e):
    """The pieces that have an end within 0.5pt of the point `e` (a set of piece numbers)."""
    out = set()
    if not (math.isfinite(e[0]) and math.isfinite(e[1])):
        return out
    cx, cy = math.floor(e[0]), math.floor(e[1])
    for ix in (cx - 1, cx, cx + 1):
        for iy in (cy - 1, cy, cy + 1):
            for j, q in cells.get((ix, iy), ()):
                if math.dist(e, q) <= 0.5:
                    out.add(j)
    return out


def _drawn_extent(wb: WordBox, inked) -> Optional[WordBox]:
    """THE WORD WHERE ITS LETTERS ARE DRAWN. A drawing that sets its letters as outlines carries the text beside them in a stand-in font, and the box of that
    text may run past the last letter by a third of the word: a tag's own ring then does not go round it. The letters are the word's when there is one
    filled shape for each of its characters, in its line and within its box, and nothing else dark stands there; else None."""
    text, x0, y0, x1, y1 = str(wb[0]), *wb[1:5]
    if not text or " " in text:
        return None
    flat = x1 - x0 >= y1 - y0
    here = []
    for ix in range(int((x0 - 2) // 20), int((x1 + 2) // 20) + 1):
        for iy in range(int((y0 - 2) // 20), int((y1 + 2) // 20) + 1):
            for r in inked.get((ix, iy), ()):
                if r not in here and x0 - 1.5 <= r[0] and r[2] <= x1 + 1.5 and y0 - 1.5 <= r[1] and r[3] <= y1 + 1.5:
                    here.append(r)
    if len(here) != len(text):
        return None
    here.sort(key=lambda r: r[0] if flat else r[1])
    if any((b[0] if flat else b[1]) < (a[2] if flat else a[3]) - 1.0 for a, b in zip(here, here[1:])):
        return None                                     # one over another: not the letters of one line
    bx = (min(r[0] for r in here), min(r[1] for r in here), max(r[2] for r in here), max(r[3] for r in here))
    return (wb[0], *bx, *wb[5:])


def _inked(drawings) -> Dict[Tuple[int, int], List[Tuple[float, float, float, float]]]:
    """The filled dark shapes no larger than a letter, by the cell of 20 pt their middle is in."""
    out: Dict[Tuple[int, int], List[Tuple[float, float, float, float]]] = {}
    for d in drawings:
        r = d.get("rect")
        if r and d.get("filled") and _is_dark(d.get("colour")) and 0.3 <= max(r[2] - r[0], r[3] - r[1]) <= 20.0:
            out.setdefault((int((r[0] + r[2]) / 2 // 20), int((r[1] + r[3]) / 2 // 20)), []).append(tuple(r))
    return out


CORNER_PT = 12.0     # a curve wider than this is no tag's rounded corner: the narrowest door's swing at 1/8" is half as wide again


def _followed(items) -> bool:
    """Is this piece's outline taken along its curves? Yes for the round end of a tag (nothing but curves, and it leaves
    the way it came: a half turn), and for a curve too wide to be the rounded corner of one (a door's swing). A small
    corner turns a quarter and is told from its ends: a box with rounded corners is not made one with a round-ended tag."""
    if any(it[0] == "c" and max(abs(it[4][0] - it[1][0]), abs(it[4][1] - it[1][1])) > CORNER_PT for it in items):
        return True
    if not items or any(it[0] != "c" for it in items):
        return False
    a, b = items[0], items[-1]
    u, v = (a[2][0] - a[1][0], a[2][1] - a[1][1]), (b[4][0] - b[3][0], b[4][1] - b[3][1])
    m = math.hypot(*u) * math.hypot(*v)
    return m > 0 and (u[0] * v[0] + u[1] * v[1]) / m < -0.9


def _ring_symbols(drawings, words) -> List[Dict[str, Any]]:
    """Symbols drawn as several dark pieces whose ends meet: the connected
    pieces around a label word, when together they enclose the word's whole
    box with a margin and are tag-sized. The class comes from the convex hull
    of the pieces. A glyph outline never encloses a word; a dimension line
    does not close."""
    allw = list(words)
    words = [wb for wb in words if wb[0] and len(wb[0]) <= MAX_TEXT and
             (any(c.isdigit() for c in wb[0]) or (len(wb[0]) <= 2 and wb[0].isalpha()))]
    if not words:
        return []
    seen_boxes: set = set()
    grid: Dict[Tuple[int, int], List[int]] = {}
    pieces: List[Dict[str, Any]] = []
    for d in drawings:
        r = d.get("rect")
        if not r or not _is_dark(d.get("colour")):
            continue
        w, h = r[2] - r[0], r[3] - r[1]
        if max(w, h) > MAX_SYMBOL_PT or max(w, h) < 1.5:
            continue
        ends, pts = [], []
        for it in d["items"]:
            if it[0] == "l":
                ends += [it[1], it[2]]
                pts += [it[1], it[2]]
            elif it[0] == "c":
                ends += [it[1], it[4]]
                pts += [it[1], it[4]]
        if _followed(d["items"]):       # (along the curve too: from the ends of its curves alone the round end of one tag passes for corners and that of the next for a circle)
            pts += [tuple(sum(k * p[j] for k, p in zip(((1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t ** 3), it[1:5])) for j in (0, 1))
                    for it in d["items"] if it[0] == "c" for t in (0.25, 0.5, 0.75)]
        if not ends:
            continue
        k = len(pieces)
        pieces.append({"r": r, "ends": ends, "pts": pts, "n": len(d["items"])})
        for ix in range(int(r[0] // 20), int(r[2] // 20) + 1):
            for iy in range(int(r[1] // 20), int(r[3] // 20) + 1):
                grid.setdefault((ix, iy), []).append(k)
    out: List[Dict[str, Any]] = []
    inked = None
    for wb in words:
        x0, y0, x1, y1 = wb[1], wb[2], wb[3], wb[4]
        near = set()
        for ix in range(int((x0 - 16) // 20), int((x1 + 16) // 20) + 1):
            for iy in range(int((y0 - 16) // 20), int((y1 + 16) // 20) + 1):
                near.update(grid.get((ix, iy), ()))
        near = [k for k in near if pieces[k]["r"][0] <= x1 + 16 and pieces[k]["r"][2] >= x0 - 16
                and pieces[k]["r"][1] <= y1 + 16 and pieces[k]["r"][3] >= y0 - 16]
        got = _ring_of(pieces, near, wb, allw, seen_boxes, closed=False)
        if got is None:
            # A RING CROSSED BY A WALL LINE (Baily's balcony-door tags: an oval whose curve a jamb line ends on, so
            # the touching pieces join the oval to a hundred other lines and no ring is left). Look again at ONLY
            # the pieces that lie wholly within TIGHT_PT of the label, and accept a ring only when it CLOSES: every
            # end of every piece in it meets another piece's end. A wall line that merely ends on it is not in it.
            tight = [k for k in near if pieces[k]["r"][0] >= x0 - TIGHT_PT and pieces[k]["r"][2] <= x1 + TIGHT_PT
                     and pieces[k]["r"][1] >= y0 - TIGHT_PT and pieces[k]["r"][3] <= y1 + TIGHT_PT]
            got = _ring_of(pieces, tight, wb, allw, seen_boxes, closed=True) if len(tight) >= 2 else None
            if got is None and len(tight) >= 2 and _tag_like(wb[0]):
                inked = _inked(drawings) if inked is None else inked
                drawn = _drawn_extent(wb, inked)
                if drawn is not None:
                    got = _ring_of(pieces, tight, drawn, allw, seen_boxes, closed=True)
        if got:
            out.append(got)
    return out


def _drop_overlaps(found, kept) -> List[Dict[str, Any]]:
    """The symbols of `found` that stand where no symbol of `kept` (or an earlier one of `found`) already is: a ring
    found by the second, tight look that overlaps another symbol is that symbol drawn again (a tag's own outline
    and the lines round it), never a second tag."""
    def hit(a, b):
        return min(a[2], b[2]) - max(a[0], b[0]) > 0.5 and min(a[3], b[3]) - max(a[1], b[1]) > 0.5
    out: List[Dict[str, Any]] = []
    for s_ in found:
        # the SAME tag drawn again: a bigger box that merely holds this label among other words (Baily: a rect round
        # '36" x G2 100"') is not the tag and does not hide it
        if any(hit(s_["box"], o["box"]) and o["text"] == s_["text"] for o in list(kept) + out):
            continue
        out.append(s_)
    return out


def _ring_of(pieces, near, wb, allw, seen_boxes, *, closed: bool):
    """The tag symbol (or None) round the label word `wb` made of the pieces `near` (the ring search of
    _ring_symbols for one word). `closed`: the ring must close (every piece end meets another end)."""
    x0, y0, x1, y1 = wb[1], wb[2], wb[3], wb[4]
    if True:
        parent = {k: k for k in near}

        def find(a):
            while parent[a] != a:
                parent[a] = parent[parent[a]]
                a = parent[a]
            return a
        cells = _end_index(pieces, near)
        for a in near:
            for e in pieces[a]["ends"]:
                for b in _touching(cells, e):
                    if b != a and find(a) != find(b):
                        parent[find(a)] = find(b)
        comps: Dict[int, List[int]] = {}
        for k in near:
            comps.setdefault(find(k), []).append(k)
        for ks in comps.values():
            if len(ks) < 2:
                continue
            # a lone line with a loose end (a dimension tick, a leader) is not
            # part of the ring: left in, it stretches the outline and a
            # rounded box reads as a hexagon
            def _loose(k):
                pc = pieces[k]
                if pc["n"] != 1:
                    return False
                others = set(ks)
                others.discard(k)
                return any(not (_touching(cells, e) & others) for e in pc["ends"])
            ks = [k for k in ks if not _loose(k)]
            if len(ks) < 2:
                continue
            if closed and not _closes(pieces, ks, cells):
                continue
            rs = [pieces[k]["r"] for k in ks]
            bx = (min(r[0] for r in rs), min(r[1] for r in rs), max(r[2] for r in rs), max(r[3] for r in rs))
            w, h = bx[2] - bx[0], bx[3] - bx[1]
            if not (MIN_SYMBOL_PT <= max(w, h) <= MAX_SYMBOL_PT and min(w, h) >= 3.0):
                continue
            # a word's box is its font extent: judge the box by its width and its centre
            if x1 - x0 >= y1 - y0:
                fits = bx[0] + 1.0 <= x0 and x1 <= bx[2] - 1.0 and bx[1] + 1.0 <= (y0 + y1) / 2 <= bx[3] - 1.0
            else:                                           # a label turned a quarter
                fits = bx[1] + 1.0 <= y0 and y1 <= bx[3] - 1.0 and bx[0] + 1.0 <= (x0 + x1) / 2 <= bx[2] - 1.0
            if not fits:
                continue
            hull = _hull([p for k in ks for p in pieces[k]["pts"]])
            if len(hull) < 4:
                continue
            shape = shape_of([("l", hull[i], hull[(i + 1) % len(hull)]) for i in range(len(hull))], bx)
            if shape is None:
                continue
            key = tuple(round(v) for v in bx)
            if key in seen_boxes:
                return None
            seen_boxes.add(key)
            # every word inside the ring is its label ("S" and "36" are one tag)
            inside = [w2 for w2 in allw if bx[0] - 0.5 <= (w2[1] + w2[3]) / 2 <= bx[2] + 0.5
                      and bx[1] - 0.5 <= (w2[2] + w2[4]) / 2 <= bx[3] + 0.5]
            text = _join(inside)
            if not text or len(text) > MAX_TEXT or not any(c.isdigit() for c in text):
                return None
            if closed and _is_dimension(text):
                # THE SECOND LOOK READS TAGS, NOT DIMENSIONS: Baily's 8'-8" (A-102, A-103) sits between wall pieces that
                # close round it; a string with a foot or inch mark is a measurement whoever drew a box round it
                return None
            res = {"text": text, "x": (bx[0] + bx[2]) / 2, "y": (bx[1] + bx[3]) / 2,
                   "box": tuple(bx), "shape": shape, "table": False}
            if closed:
                res["tight"] = True                 # found by the second look: checked against the others
            return res
    return None


_DIMENSION_MARK = re.compile("['\"\u2019\u201d\u2032\u2033]")


_TAG_LIKE = re.compile(r"^[A-Za-z]{0,3}-?\d{1,3}[A-Za-z]?$")


def _tag_like(text: str) -> bool:
    """A mark as schedules print it: up to three letters, then digits, then at most one letter (S36, D1, W-3, 12A)."""
    return bool(_TAG_LIKE.match(text or ""))


def _is_dimension(text: str) -> bool:
    """A measurement (8'-8", 36"): it carries a foot or inch mark, which no tag mark does."""
    return bool(_DIMENSION_MARK.search(text or ""))


def _closes(pieces, ks, cells) -> bool:
    """True when both path ends of every piece in `ks` meet an end of ANOTHER piece of `ks` (within 0.5 pt): a ring with
    no loose end."""
    ks = set(ks)
    for k in ks:
        # the two ends of the piece's own path (its inner joints touch only itself)
        for e in (pieces[k]["ends"][0], pieces[k]["ends"][-1]):
            if not ((_touching(cells, e) & ks) - {k}):
                return False
    return True


def _is_dark(colour) -> bool:
    return colour is not None and sum(colour[:3]) < 3 * 200


def _dark_segments(drawings) -> Dict[Tuple[int, int], List[Tuple[float, float, float]]]:
    """Cell -> [(mx, my, length)] of every dark stroked segment of a small
    drawing: the black outline a tag is drawn with, often as separate lines."""
    out: Dict[Tuple[int, int], List[Tuple[float, float, float]]] = {}
    for d in drawings:
        r = d.get("rect")
        if not r or not _is_dark(d.get("colour")) or max(r[2] - r[0], r[3] - r[1]) > MAX_SYMBOL_PT:
            continue
        for it in d["items"]:
            p, q = (it[1], it[2]) if it[0] == "l" else (it[1], it[4])
            m = ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)
            out.setdefault((int(m[0] // 40), int(m[1] // 40)), []).append(
                (m[0], m[1], math.dist(p, q)))
    return out


def _outlined(d, dark) -> bool:
    """True when the closed path has a dark outline: it is itself dark, or
    dark strokes lie along its boundary for most of its perimeter. A white
    fill with no outline (the knock-out behind a dimension string) is not a
    symbol."""
    if _is_dark(d.get("colour")):
        return True
    pts = _polygon(d["items"])
    if not pts:
        return False
    edges = list(zip(pts, pts[1:] + pts[:1]))
    perim = sum(math.dist(a, b) for a, b in edges)
    if perim <= 0:
        return False
    r = d["rect"]
    got = 0.0
    for ix in range(int((r[0] - 2) // 40), int((r[2] + 2) // 40) + 1):
        for iy in range(int((r[1] - 2) // 40), int((r[3] + 2) // 40) + 1):
            for mx, my, ln in dark.get((ix, iy), ()):
                if r[0] - 1.5 <= mx <= r[2] + 1.5 and r[1] - 1.5 <= my <= r[3] + 1.5 and \
                        min(_dist_seg(mx, my, a, b) for a, b in edges) <= 1.0:
                    got += ln
    return got >= 0.6 * perim


def _dist_seg(px, py, a, b) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    L = dx * dx + dy * dy
    t = 0.0 if L == 0 else max(0.0, min(1.0, ((px - a[0]) * dx + (py - a[1]) * dy) / L))
    return math.hypot(px - (a[0] + t * dx), py - (a[1] + t * dy))


#: a grid line runs on this far from its bubble (points), its dashes no further apart than the second number
GRID_LINE_PT, GRID_DASH_PT = 90.0, 16.0


def _straight_lines(drawings) -> Tuple[List[Tuple[Tuple[float, float], Tuple[float, float]]],
                                                             Dict[Tuple[int, int], List[int]]]:
    """Every straight line of the drawings, and which have an end in each 32pt cell."""
    lines, cells = [], {}
    for d in drawings:
        for it in d.get("items") or []:
            if it[0] == "l" and math.isfinite(it[1][0] + it[1][1] + it[2][0] + it[2][1]) and math.dist(it[1], it[2]) >= 3.0:
                for e in (it[1], it[2]):
                    cells.setdefault((int(e[0] // 32), int(e[1] // 32)), []).append(len(lines))
                lines.append((it[1], it[2]))
    return lines, cells


def _has_grid_line(s: Dict[str, Any], lines, cells) -> bool:
    """A line ends on the circle, points at its middle, and runs on away from it as a grid line does (one line, or its
    dashes in a row). A door's leader is short, and a wall beside a tag does not point at its middle."""
    b, (cx, cy) = s["box"], (s["x"], s["y"])
    r = max(b[2] - b[0], b[3] - b[1]) / 2

    def ends_near(p, far):
        gx, gy = int(p[0] // 32), int(p[1] // 32)
        for k in {k for i in (gx - 1, gx, gx + 1) for j in (gy - 1, gy, gy + 1) for k in cells.get((i, j), ())}:
            a, c = lines[k]
            for e, f in ((a, c), (c, a)):
                if math.dist(e, p) <= far:
                    yield e, f
    for e, f in ends_near((cx, cy), r + 2.5):
        n = math.dist(e, f)
        ux, uy = (f[0] - e[0]) / n, (f[1] - e[1]) / n
        if math.dist(e, (cx, cy)) < r - 2.0 or abs((cx - e[0]) * uy - (cy - e[1]) * ux) > 1.0 \
                or (e[0] - cx) * ux + (e[1] - cy) * uy <= 0:
            continue
        tip, run = f, n
        for _step in range(60):
            if run >= GRID_LINE_PT:
                return True
            on = [q for p, q in ends_near(tip, GRID_DASH_PT)
                  if (p[0] - tip[0]) * ux + (p[1] - tip[1]) * uy >= -0.5 and (q[0] - tip[0]) * ux + (q[1] - tip[1]) * uy > 1.0
                  and all(abs((v[0] - e[0]) * uy - (v[1] - e[1]) * ux) <= 0.7 for v in (p, q))]
            if not on:
                break
            tip = max(on, key=lambda q: (q[0] - e[0]) * ux + (q[1] - e[1]) * uy)
            run = math.dist(e, tip)
    return False


def _one_after_another(grp: Sequence[Dict[str, Any]], axis: str) -> bool:
    """The labels run on along the row, as a grid's do (A B C D, 4 3 2 1): no two are alike. `axis`: the one they share."""
    along = "y" if axis == "x" else "x"
    def key(t: str):
        m = re.fullmatch(r"([A-Z]?)(\d*)(?:\.\d+)?", t)
        return (m.group(1), int(m.group(2) or 0)) if m and t else None
    said = [key(str(s["text"])) for s in sorted(grp, key=lambda s: s[along])]
    if any(k is None for k in said) or any(k[1] >= 100 for k in said):
        return False
    return said == sorted(set(said)) or said[::-1] == sorted(set(said))


def _stands_free(s: Dict[str, Any], lines, cells) -> bool:
    """No line but its own outline comes near the circle: it stands outside whatever is drawn."""
    b = s["box"]
    pad = max(b[2] - b[0], b[3] - b[1])
    for i in range(int((b[0] - pad) // 32), int((b[2] + pad) // 32) + 1):
        for j in range(int((b[1] - pad) // 32), int((b[3] + pad) // 32) + 1):
            for k in cells.get((i, j), ()):
                for p in lines[k]:
                    if b[0] - pad <= p[0] <= b[2] + pad and b[1] - pad <= p[1] <= b[3] + pad \
                            and not (b[0] - 1 <= p[0] <= b[2] + 1 and b[1] - 1 <= p[1] <= b[3] + 1):
                        return False
    return True


def circles_in_rows(symbols: Sequence[Dict[str, Any]]) -> List[Tuple[str, List[Dict[str, Any]]]]:
    """(the axis they share, the circles) of every GRID_MIN or more circles of one size standing in a line (within 2 pt)."""
    out = []
    for axis in ("x", "y"):
        by: Dict[Tuple[int, int], List[Dict[str, Any]]] = {}
        for s in symbols:
            if s["shape"] == "circle":
                size = round(max(s["box"][2] - s["box"][0], s["box"][3] - s["box"][1]))
                by.setdefault((round(s[axis] / 3), size), []).append(s)
        out += [(axis, grp) for grp in by.values() if len(grp) >= GRID_MIN]
    return out


def grid_bubbles(symbols: Sequence[Dict[str, Any]], drawings: Sequence[Dict[str, Any]] = ()) -> List[Dict[str, Any]]:
    """The circles that are gridline bubbles: GRID_MIN or more circles of one size standing in a line (the same x or y
    within 2 pt), AND the grid says so: a grid line runs out of them (half of the row or more), or, where the lines stop
    short, their labels run on (A B C D) and nothing is drawn at them. Circles in a row prove nothing alone: the doors
    of one corridor wall have their marks in a row."""
    out: List[Dict[str, Any]] = []
    drawn = None
    lined: Dict[int, bool] = {}
    for axis, grp in circles_in_rows(symbols):
        drawn = drawn or _straight_lines(drawings)
        for s in grp:
            if id(s) not in lined:
                lined[id(s)] = _has_grid_line(s, *drawn)
        if 2 * sum(lined[id(s)] for s in grp) >= len(grp) \
                or _one_after_another(grp, axis) and all(_stands_free(s, *drawn) for s in grp):
            out += grp
        else:
            out += [s for s in grp if lined[id(s)]] if sum(lined[id(s)] for s in grp) >= GRID_MIN else []
    return out


def shape_votes(symbols: Sequence[Dict[str, Any]], marks: Sequence[str]) -> Dict[str, Dict[str, int]]:
    """mark -> {shape: how many non-table, non-grid symbols print it}."""
    want = set(marks)
    out: Dict[str, Dict[str, int]] = {}
    for s in symbols:
        if s["text"] in want and not s.get("table") and not s.get("grid"):
            out.setdefault(s["text"], {})
            out[s["text"]][s["shape"]] = out[s["text"]].get(s["shape"], 0) + 1
    return out


# ── every printed label is accounted for ─────────────────────────────────────

PAIR_PT = 14.0


def turned(direction) -> bool:
    """A word or tag read bottom-to-top / top-to-bottom (a tag turned a quarter)."""
    return direction in ("btt", "ttb")


#: the words a schedule's tag column may be headed with (punctuation and case ignored: "NO.", "No", "DOOR NO.", "SYM.").
#: A head is only where a proof STARTS: the column under it must then read as a schedule's mark column (_cell_marks),
#: so a word that is a head in one office's set and a note word in another's proves nothing on its own.
SCHEDULE_HEADS = frozenset({"TAG", "TAGS", "MARK", "MARKS", "NO", "NUMBER", "NUM", "TYPE", "SYMBOL", "ID",
                           "#", "ROOM", "ITEM", "REF", "CODE", "DESIGNATION",   # "ROOM #" (a light-and-air table), "ITEM"...
                           "DOOR", "DOORS", "WINDOW", "WINDOWS", "SYM", "SYMB", "KEY", "OPENING", "OPNG", "MK", "DR",
                           "WDW", "LABEL", "FIXTURE", "EQUIPMENT", "UNIT", "AREA", "SPACE", "LOCATION"})
TITLE_WORDS = frozenset({"SCHEDULE", "SCHEDULES"})
TITLE_KINDS = frozenset({"LEGEND", "TABLE"})      # only as "<something> LEGEND" / "<something> TABLE"
TITLE_REACH_PT = 160.0            # how far below its title a schedule's head row may stand
ROWS_MIN = 3                      # horizontal rules down the column (ruled: two rows)
TITLED_ROWS_MIN = 1               # a list under a schedule title: one row is a schedule (it only decides what to ASK)
RULE_CHAIN_PT = 45.0              # the most one rule may stand below the last and still be the same grid


def _norm_word(t) -> str:
    t = str(t).upper().strip()
    return "#" if t == "#" else re.sub(r"[^A-Z0-9]", "", t)


def _cell_mark(text) -> Optional[str]:
    """The mark a schedule's mark cell holds, as the schedule reader (lib.plan_schedule_marks) takes it: a short distinct
    label (S36, D-12, FE2, A) or a bare number (101). A word that is a phrase or a measurement is not a mark cell.
    None when it is not."""
    from lib import plan_schedule_marks as psm
    t = psm.norm_label(text)
    if not t or not (psm.is_label(t) or psm.is_numeric(t)):
        return None
    if len(t) > 1 and not any(c.isdigit() for c in t):
        return None                      # a word (ROOM, SIZE, TYPE), not a mark
    return t


def _cells(col_words) -> Optional[List[Tuple[str, Any]]]:
    """[(mark, word)] for the words of one column read top to bottom, up to the first one that is not a distinct mark;
    the rows before it stand. (The schedule reader's own rule: marks are DISTINCT short labels; a column that repeats a
    label is a plan's, not a schedule's.)"""
    out, seen = [], set()
    for w in col_words:
        m = _cell_mark(w[0])
        if m is None or m in seen:
            break
        seen.add(m)
        out.append((m, w))
    return out


def proven_schedule_regions(page) -> List[Dict[str, Any]]:
    """THE ONE TABLE TEST: the places on a plan sheet that PROVABLY belong to a schedule's mark column. A region needs
    BOTH
      * GEOMETRY (a hint that a schedule is here, never a proof): a column head (TAG, MARK, NO., TYPE, DOOR, SYM. ...)
        over a RULED grid (at least ROWS_MIN horizontal rules down the column, a vertical rule each side) or over an
        UNRULED list under a schedule title (SCHEDULE; "<x> LEGEND" / "<x> TABLE"); and
      * THE SCHEDULE READER'S OWN READING OF THE COLUMN: its cells read, top to bottom, as the mark column of a schedule
        (lib.plan_schedule_marks: distinct short labels, at least two rows ruled / three unruled, each row with another
        word beside it). The region ends at the last such row, so it never runs on into the plan around it, and a
        column of repeated tags (a plan's), a room list or a note proves nothing.
    Only the cells the reader accepted are excluded as table rows. Cached on the page.
    [{"x0","x1","y0","y1","head","proof","cells":[(mark, word box)]}]"""
    cached = getattr(page, "_proven_schedule_regions", None)
    if cached is not None:
        return cached
    try:
        boxes, _note = word_frame(page)
        rules, verticals = _grid_rules(page)
        out = proven_regions(boxes, rules, verticals)
    except Exception:
        out = []
    try:
        page._proven_schedule_regions = out
    except Exception:
        pass
    return out


def _grid_rules(page):
    """(horizontal rules [(x0, x1, y)], vertical rules [(x, y0, y1)]) drawn on the page."""
    hs, vs = [], []
    for d in getattr(page, "drawings", None) or []:
        for it in d.get("items") or []:
            if it[0] != "l":
                continue
            (x0, y0), (x1, y1) = it[1], it[2]
            if abs(y1 - y0) < 0.3 and abs(x1 - x0) >= 10:
                hs.append((min(x0, x1), max(x0, x1), (y0 + y1) / 2))
            elif abs(x1 - x0) < 0.3 and abs(y1 - y0) >= 8:
                vs.append(((x0 + x1) / 2, min(y0, y1), max(y0, y1)))
    return hs, vs


def proven_regions(boxes, rules, verticals) -> List[Dict[str, Any]]:
    """proven_schedule_regions on word boxes (text, x0, y0, x1, y1, dir) and the page's rules."""
    boxes = [tuple(b) if len(b) > 5 else tuple(b) + ("ltr",) for b in boxes]
    ltr = [b for b in boxes if not turned(b[5])]
    heads = [b for b in ltr if _norm_word(b[0]) in SCHEDULE_HEADS]
    titles = []
    for b in ltr:
        n = _norm_word(b[0])
        if n in TITLE_WORDS:
            titles.append(b)
        elif n in TITLE_KINDS and any(o is not b and _norm_word(o[0]).isalpha() and abs(o[4] - b[4]) < 3 and 0 <= b[1] - o[3] <= 30 for o in ltr):
            titles.append(b)
    out: List[Dict[str, Any]] = []
    for h in heads:
        # a head such as "DOOR NO." is one head: the column is as wide as the whole phrase
        hx0, hx1 = h[1], h[3]
        for o in ltr:
            if o is not h and abs(o[2] - h[2]) < 3 and 0 <= h[1] - o[3] <= 12 and _norm_word(o[0]).isalpha():
                hx0 = min(hx0, o[1])
        hh = max(1.0, h[4] - h[2])
        cx = (h[1] + h[3]) / 2
        region = _ruled_region(h, hx0, cx, rules, verticals, ltr)
        if region is None:
            region = _unruled_region(h, hx0, cx, hh, ltr, titles)
        if region is not None:
            out.append(region)
    return out


def _column_words(ltr, x0, x1, y0, y1):
    return sorted((b for b in ltr if x0 <= (b[1] + b[3]) / 2 <= x1 and y0 <= (b[2] + b[4]) / 2 <= y1), key=lambda b: (b[2], b[1]))


def _has_neighbour(b, ltr, reach=600.0) -> bool:
    return any(o is not b and o[1] > b[3] and o[1] - b[3] <= reach
               and abs((o[2] + o[4]) / 2 - (b[2] + b[4]) / 2) <= 0.6 * max(1.0, b[4] - b[2]) for o in ltr)


def _ruled_region(h, hx0, cx, rules, verticals, ltr):
    cross = sorted({round(y, 1) for a, b, y in rules if a - 1.0 <= cx <= b + 1.0})
    above = [y for y in cross if h[2] - 40.0 <= y <= h[2] + 1.0]
    if not above:
        return None
    top = max(above)
    below = [y for y in cross if y >= h[4] - 1.0]
    if not below or below[0] - top > 60.0:
        return None
    chain = [top]
    for y in [y for y in cross if y > top]:
        if y - chain[-1] <= RULE_CHAIN_PT:
            chain.append(y)
        else:
            break
    if len(chain) < ROWS_MIN or chain[1] < h[4] - 1.0:
        return None
    mid = (top + chain[1]) / 2
    lefts = [x for x, y0, y1 in verticals if x <= cx and y0 <= mid <= y1]
    rights = [x for x, y0, y1 in verticals if x >= cx and y0 <= mid <= y1]
    if not lefts or not rights:
        return None
    x0, x1 = max(lefts), min(rights)
    if not (x0 - 1.0 <= h[1] and h[3] <= x1 + 1.0):
        return None
    # THE SCHEDULE READER'S READING: one mark cell per ruled row, each row with another word beside it
    cells, last = [], None
    # (a RULED grid may list a mark on several rows - Baily A-106's smoke-vent table lists W0 once for each roof opening -
    # because the grid itself is the proof; an UNRULED list has only its distinct marks to go by). A row that holds no mark
    # (a group heading: "EXTERIOR") is skipped, not the end of the table; the column is as wide as a centred mark needs.
    for i in range(1, len(chain) - 1):
        band = _column_words(ltr, min(hx0 - 12.0, cx - 26.0), max(h[3] + 12.0, cx + 26.0), chain[i] - 0.5, chain[i + 1] + 0.5)
        band = [b for b in band if chain[i] - 0.5 <= (b[2] + b[4]) / 2 <= chain[i + 1] + 0.5]
        got = _cells(band[:1])
        if not got or not _has_neighbour(got[0][1], ltr):
            continue
        cells.append(got[0])
        last = chain[i + 1]
    if len(cells) < ROWS_MIN - 1:
        return None
    return {"x0": x0, "x1": x1, "y0": chain[1] - 1.0, "y1": last + 1.0, "head": h[0], "proof": "rules",
            "cells": cells}


def _unruled_region(h, hx0, cx, hh, ltr, titles):
    if not any(t[4] <= h[2] + 2.0 and h[2] - t[4] <= TITLE_REACH_PT and t[1] - 100.0 <= h[1] <= t[1] + 1500.0 for t in titles):
        return None
    x0, x1 = min(hx0 - 12.0, cx - 26.0), max(h[3] + 12.0, cx + 26.0)
    gap = max(4.5 * hh, 36.0)
    cur, last_mid = h, h[2] / 2 + h[4] / 2
    cells, seen, skipped = [], set(), 0
    while len(cells) <= 400:
        col = [b for b in ltr if b is not cur and x0 <= (b[1] + b[3]) / 2 <= x1 and b[2] >= cur[4] - 1.0
               and b[2] - cur[4] <= gap and _has_neighbour(b, ltr)]
        if not col:
            break
        nxt = min(col, key=lambda b: b[2])
        got = _cells([nxt])
        if got and got[0][0] in seen:
            if len(cells) < 2:
                return None             # a repeated mark right under the first: a plan's stacked tags, not a schedule
            break                       # a repeated mark: the schedule's rows end here
        if not got:
            skipped += 1                # a group heading ("EXTERIOR") between rows: one is not the end of the table
            if skipped > 1:
                break
            cur = nxt
            continue
        skipped = 0
        if (nxt[2] + nxt[4]) / 2 - last_mid >= 3.0:
            cells.append(got[0])
            seen.add(got[0][0])
            last_mid = (nxt[2] + nxt[4]) / 2
        cur = nxt
    if len(cells) < TITLED_ROWS_MIN:
        return None
    return {"x0": x0, "x1": x1, "y0": h[4] - 1.0, "y1": cells[-1][1][4] + 2.0, "head": h[0], "proof": "rows", "cells": cells}


def table_box_of(place, regions, like_all) -> Optional[List[float]]:
    """None, or the FULL BOX [x0, y0, x1, y1] of the table-like structure a printed place stands in: its proven region's box, or
    the run of schedule-like places in its column (a chain of places within one column and a row gap; the box is theirs plus a
    margin). A table is a place on a sheet: the same table on another floor has the same box, a tag elsewhere never does."""
    x, y = place
    for r in regions or []:
        if r["x0"] <= x <= r["x1"] and r["y0"] <= y <= r["y1"]:
            return [float(r["x0"]), float(r["y0"]), float(r["x1"]), float(r["y1"])]
    if not any(abs(x - q[0]) < 6 and abs(y - q[1]) < 6 for q in like_all or []):
        return None
    col = sorted((q for q in like_all if abs(q[0] - x) <= 25.0), key=lambda q: q[1])
    lo = hi = next(i for i, q in enumerate(col) if abs(q[1] - y) < 6 and abs(q[0] - x) < 6)
    while lo > 0 and col[lo][1] - col[lo - 1][1] <= 60.0:
        lo -= 1
    while hi + 1 < len(col) and col[hi + 1][1] - col[hi][1] <= 60.0:
        hi += 1
    seg = col[lo:hi + 1]
    return [min(q[0] for q in seg) - 12.0, min(q[1] for q in seg) - 8.0, max(q[0] for q in seg) + 12.0, max(q[1] for q in seg) + 8.0]


def in_proven_region(w, regions) -> bool:
    """The word box `w` (text, x0, y0, x1, y1, dir) stands in a proven schedule column."""
    if turned(w[5]) if len(w) > 5 else False:
        return False
    cx, cy = (w[1] + w[3]) / 2, (w[2] + w[4]) / 2
    return any(r["x0"] <= cx <= r["x1"] and r["y0"] <= cy <= r["y1"] for r in regions or [])


def table_place(w, regions) -> bool:
    """A HINT, never a reason to leave a place out: the place stands in a table-like region (proven_schedule_regions).
    The census counts it all the same; the question flow asks about it."""
    return in_proven_region(w, regions)


#: what may stand round a printed mark without making it another word ("(W1)", "W1.", "W1*")
MARK_WRAPPING = "()[]{}<>.,;:*'\"`!?#+-_/\\|~^="


def normal_mark(text) -> str:
    """A printed word as the census compares it: upper case, surrounding punctuation and brackets off."""
    return str(text).strip().upper().strip(MARK_WRAPPING + " ")


def _print_hits(boxes, mark: str):
    """Every word box where the text layer prints `mark`: as one word, or as TWO adjacent runs (a letter word beside a
    digit word - stacked or side by side - or, for any other split, two runs on one baseline within one character gap:
    "D3" + "A", "S" + "36"). A split tag is ONE place: runs are matched one-to-one, nearest pair first, so two stacked
    tags are two places and never three."""
    # A WORD PRINTED TWICE ON ONE SPOT (a bold look) is one place, never two
    from lib.plan_openings import once
    boxes = once(boxes)
    # EVERY printed word: nothing drops out of the census. A word that is the mark only once normalised ("w1", "(W1)") is a
    # place like any other that no symbol was read for: asked, never counted by itself.
    hits = [w for w in boxes if w[0] == mark or normal_mark(w[0]) == mark]
    letters = mark.rstrip("0123456789")
    digits = mark[len(letters):]
    used: set = set()
    splits = []
    if letters and digits:
        splits.append((letters, digits, False))
    splits += [(mark[:k], mark[k:], True) for k in range(1, len(mark)) if (mark[:k], mark[k:]) != (letters, digits)]
    for left, right, same_line in splits:
        for a, b in _split_pairs(boxes, left, right, same_line=same_line):
            if id(a) in used or id(b) in used:
                continue
            used.add(id(a))
            used.add(id(b))
            hits.append((mark, (a[1] + b[1]) / 2, (a[2] + b[2]) / 2, (a[3] + b[3]) / 2, (a[4] + b[4]) / 2, a[5] if a[5] == b[5] else "ltr"))
    return hits


TOUCH_PT = 0.75


def _whole_word(w, boxes, marks=None) -> bool:
    """A HINT for what to ASK (never a reason to leave a place out of the census). Is a one-letter word a whole word: a one-letter word whose box touches the box of another short run of letters or
    digits (not the same text drawn twice, not another of the marks being counted: two tags overprinted) is one glyph of a
    longer string - the "D" and "N" of a turned "OPEN", a "D" on a "1" - and is not a place of its own. A longer mark (W1, FE2)
    stands beside dimension strings and labels that touch its box all the time, so it is never judged this way."""
    if len(str(w[0])) != 1:
        return True
    x0, y0, x1, y1 = w[1] - TOUCH_PT, w[2] - TOUCH_PT, w[3] + TOUCH_PT, w[4] + TOUCH_PT
    for o in boxes:
        t = str(o[0])
        if o is w or t == w[0] or t in (marks or ()) or not re.fullmatch(r"[A-Za-z0-9]{1,3}", t):
            continue
        if o[1] <= x1 and o[3] >= x0 and o[2] <= y1 and o[4] >= y0:
            return False
    return True


def _split_pairs(boxes, letters: str, digits: str, same_line: bool = False):
    """[(letter word, digit word)] within PAIR_PT, each word used once, the closest pairs first. `same_line`: the right run
    must start within one character of where the left one ends, on the same baseline (any split that is not letters|digits)."""
    cand = []
    for i, a in enumerate(boxes):
        if a[0] != letters:
            continue
        ax, ay = (a[1] + a[3]) / 2, (a[2] + a[4]) / 2
        for j, b in enumerate(boxes):
            if j != i and b[0] == digits:
                dx, dy = abs((b[1] + b[3]) / 2 - ax), abs((b[2] + b[4]) / 2 - ay)
                if same_line:
                    ch = max(3.0, a[4] - a[2])
                    if not (-1.0 <= b[1] - a[3] <= ch and dy <= 0.6 * max(1.0, a[4] - a[2]) and not turned(a[5]) and not turned(b[5])):
                        continue
                if dx < PAIR_PT and dy < PAIR_PT:
                    cand.append((dx * dx + dy * dy, i, j))
    used_a, used_b, out = set(), set(), []
    for _d, i, j in sorted(cand):
        if i not in used_a and j not in used_b:
            used_a.add(i)
            used_b.add(j)
            out.append((boxes[i], boxes[j]))
    return out


def _is_tag_word(text) -> bool:
    """A word shaped like a lettered mark with digits (D3, S-36, PTAC-7, E36A): what a schedule's mark column holds."""
    return bool(re.match(r"^[A-Z]{1,4}-?\d{1,3}[A-Z]?$", str(text).strip().upper()))


def schedule_like_places(page, marks: Sequence[str], boxes=None) -> Dict[str, List[Tuple[float, float]]]:
    """mark -> the places where the text layer prints it IN A COLUMN THAT READS LIKE A SCHEDULE'S, though nothing proves a
    schedule there (no title, no grid): three or more words shaped like marks (D3, E36, S4 ...), one under the
    next in one column with the same left edge, at least three DISTINCT values, each with another word beside it.
    A schedule lists distinct marks one per row; a plan repeats the mark that stands at every door of that kind, and its
    distinct tags are not stacked in one column a line apart. Such a place can be neither counted (it may be a row)
    nor dropped (it may be a tag): the caller refuses the mark."""
    if boxes is None:
        boxes, _note = word_frame(page)
    if not boxes:
        return {}
    ltr = [b for b in boxes if not turned(b[5])]
    out: Dict[str, List[Tuple[float, float]]] = {}
    for mark in marks:
        if not _is_tag_word(mark):
            continue
        fam = [b for b in ltr if _is_tag_word(b[0])]
        for w in [b for b in fam if b[0] == mark]:
            h = max(1.0, w[4] - w[2])
            gap = max(4.5 * h, 36.0)
            tol = max(2.0, 0.25 * h)
            col = [b for b in fam if (abs(b[1] - w[1]) <= tol or abs(b[3] - w[3]) <= tol
                                      or abs((b[1] + b[3]) / 2 - (w[1] + w[3]) / 2) <= tol) and _has_neighbour(b, ltr)]
            col.sort(key=lambda b: b[2])
            chain = [b for b in col if b is w]
            if not chain:
                continue
            # the run of rows (no gap wider than a row apart) that holds this word
            run = [b for b in col]
            i = next(k for k, b in enumerate(run) if b is w)
            lo = i
            while lo > 0 and run[lo][2] - run[lo - 1][4] <= gap:
                lo -= 1
            hi = i
            while hi + 1 < len(run) and run[hi + 1][2] - run[hi][4] <= gap:
                hi += 1
            seg = run[lo:hi + 1]
            if len(seg) >= ROWS_MIN and len({b[0] for b in seg}) >= ROWS_MIN:
                out.setdefault(mark, []).append(((w[1] + w[3]) / 2, (w[2] + w[4]) / 2))
        # A ROW OF ONE OR TWO (a small schedule printed plainly on the plan sheet, no title, no grid): a column head
        # (TAG, MARK, NO. ...) above the word in its column, and the word is the first of a LINE of words (a size, an "x", a
        # finish ...). A tag on the plan has no head above it and no line of cells beside it.
        for w in [b for b in ltr if b[0] == mark]:
            c = ((w[1] + w[3]) / 2, (w[2] + w[4]) / 2)
            if any(abs(c[0] - q[0]) < 0.5 and abs(c[1] - q[1]) < 0.5 for q in out.get(mark, [])):
                continue
            h = max(1.0, w[4] - w[2])
            line = sorted((o for o in ltr if o is not w and o[1] >= w[3] - 1.0
                           and abs((o[2] + o[4]) / 2 - c[1]) <= 0.6 * h), key=lambda o: o[1])
            run, edge = [], w[3]
            for o in line:
                if o[1] - edge > max(40.0, 6.0 * h):
                    break
                run.append(o)
                edge = o[3]
            if len(run) < 2 or not any(ch.isdigit() for ch in run[0][0]):
                continue                # a row's first cell beside the mark is a size or a number; a room name beside a tag is not
            if any(_norm_word(o[0]) in SCHEDULE_HEADS and o[4] <= w[2] + 1.0 and w[2] - o[4] <= max(6.0 * h, 60.0)
                   and abs((o[1] + o[3]) / 2 - c[0]) <= max(40.0, 3.0 * (w[3] - w[1])) for o in ltr):
                out.setdefault(mark, []).append(c)
    return out


def _is_a_place(page, w, mark: str) -> bool:
    """A word that is the mark only once normalised: a place for any mark with both a letter and a number ("w1", "(W1)").
    A BARE letter or number is ordinary writing that way ("a", "1."), so for those it is a place only when a tag's outline
    is drawn round it."""
    if str(w[0]) == mark or (re.search(r"[A-Z]", mark) and re.search(r"\d", mark)):
        return True
    from lib import plan_openings as op
    return bool(op.outline_look(page, (w[1] + w[3]) / 2, (w[2] + w[4]) / 2)[0])


def row_places(page, marks: Sequence[str]) -> Dict[str, List[Tuple[float, float]]]:
    """mark -> the printed places where the table-row test fires (in_table_row: a long rule tight above and below; a
    table's entry is read left to right, so a word turned a quarter is never one). printed_places leaves none of them
    out; a rule that must not count a word standing in a table asks here."""
    try:
        from lib.plan_light_fixtures import _h_rules, in_table_row
        boxes, _note = word_frame(page)
        rules = _h_rules(page.drawings)
        return {m: [((w[1] + w[3]) / 2, (w[2] + w[4]) / 2) for w in _print_hits(boxes or [], m)
                    if w[5] not in ("btt", "ttb") and in_table_row((w[0], w[1], w[2], w[3], w[4], "ltr"), rules)]
                for m in marks}
    except Exception:                               # no words or no rules read: no row is known
        return {}


def printed_places(page, marks: Sequence[str], *, tables: bool = False) -> Dict[str, List[Tuple[float, float]]]:
    """mark -> where the text layer prints it, symbol or no symbol: EVERY printed place on the sheet, the number a count of
    the mark must match. Nothing is left out because it looks like a table row (that is asked about, never assumed); `tables`
    is kept for callers and changes nothing."""
    boxes, _note = word_frame(page)
    if not boxes:
        return {}
    regions = proven_schedule_regions(page)
    out: Dict[str, List[Tuple[float, float]]] = {}
    for mark in marks:
        for w in _print_hits(boxes, mark):
            if not _is_a_place(page, w, mark):
                continue
            out.setdefault(mark, []).append(((w[1] + w[3]) / 2, (w[2] + w[4]) / 2))
    return out


def unseated_labels(page, symbols: Sequence[Dict[str, Any]], marks: Sequence[str]
                    ) -> Dict[str, List[Tuple[float, float]]]:
    """mark -> where the TEXT LAYER prints the mark (as one word, or a letter
    word beside a digit word: "S" "36") with NO tag symbol of any kind around
    it (a symbol flagged as a table's does not account for it). A tag that stands under a dimension string or
    half under another symbol is printed but its outline is not read as one;
    counting the others would put a number on the sheet that is short. The
    caller refuses the mark on that sheet. A coincidence (a letter beside a
    "36" in a note) refuses too: the safe side."""
    boxes, _note = word_frame(page)
    if not boxes:
        return {}
    regions = proven_schedule_regions(page)

    def at_symbol(x, y, mark, in_row):
        # a symbol that reads as THIS mark (any shape, grid or a table's): a closed outline round some other text does
        # not account for the printed label. A symbol flagged as a table row accounts for the place only when the
        # word itself IS in a table row by the real detector: otherwise it is a tag misflagged, and not accounted.
        return any(sym["text"] == mark and sym["box"][0] - 3 <= x <= sym["box"][2] + 3
                   and sym["box"][1] - 3 <= y <= sym["box"][3] + 3 and (not sym.get("table") or sym.get("grid") or in_row)
                   for sym in symbols)

    out: Dict[str, List[Tuple[float, float]]] = {}
    for mark in marks:
        hits = [w for w in _print_hits(boxes, mark) if _is_a_place(page, w, mark)]
        for w in hits:
            x, y = (w[1] + w[3]) / 2, (w[2] + w[4]) / 2
            if not at_symbol(x, y, mark, False):
                out.setdefault(mark, []).append((x, y))
    return out


def table_like_plan_hits(page, symbols: Sequence[Dict[str, Any]], marks: Sequence[str],
                          exclude: Sequence[Tuple[float, float]] = ()) -> Dict[str, int]:
    """mark -> how many (see table_like_places)."""
    return {m: len(ws) for m, ws in table_like_places(page, symbols, marks, exclude).items()}


def table_like_places(page, symbols: Sequence[Dict[str, Any]], marks: Sequence[str],
                      exclude: Sequence[Tuple[float, float]] = ()) -> Dict[str, List[Tuple[float, float]]]:
    """mark -> how many times the text layer prints the mark where the TABLE TEST (in_table_row: a long rule tight
    above and below) fired but the place is not a table row: a tag over floor tile or a hatch, whose evenly
    spaced lines look like a table's rules (Baily A-102: an S36 tag under the BATHROOM label, 2 on each
    floor sheet). A real table row has other words in the same row between the same rules (the item's name, its
    size); a tag over tile has none. These are tags the plan prints, so they belong in the PRINTED number a refusal
    states. They are never added to a count and never change what is refused (unseated_labels is untouched):
    this is only so the number a reason quotes is true. A hit a symbol READ as that mark (and counted in the
    caller's "read") is not added again."""
    boxes, _note = word_frame(page)
    if not boxes:
        return {}
    regions = proven_schedule_regions(page)
    rules = []
    try:
        from lib.plan_light_fixtures import _h_rules, TABLE_GAP_H, TABLE_RULE_W
        rules = _h_rules(page.drawings)
    except Exception:
        return {}
    if not rules:
        return {}
    def row_has_other_words(w) -> bool:
        _t, x0, y0, x1, y1, _d = w
        h = y1 - y0
        need = TABLE_RULE_W * max(x1 - x0, h)
        spans = [(a, b) for a, b, y in rules if b - a >= need and a <= x0 + 0.5 and b >= x1 - 0.5
                 and (0 <= y0 - y <= TABLE_GAP_H * h + 0.5 or 0 <= y - y1 <= TABLE_GAP_H * h + 0.5)]
        lo = min(a for a, _b in spans) if spans else x0
        hi = max(b for _a, b in spans) if spans else x1
        for o in boxes:
            cx, cy = (o[1] + o[3]) / 2, (o[2] + o[4]) / 2
            # a word that overlaps the entry is not a neighbouring cell (a table's cells never overlap): it is a
            # label printed over the tag. A cell of the same row is set in the same size as the entry.
            if o[1] < x1 and o[3] > x0 and o[2] < y1 and o[4] > y0:
                continue
            if y0 - 1 <= cy <= y1 + 1 and lo <= cx <= hi and not (x0 - 1 <= cx <= x1 + 1) \
                    and (o[4] - o[2]) <= 1.5 * h:
                return True
        return False

    out: Dict[str, List[Tuple[float, float]]] = {}
    for mark in marks:
        hits = _print_hits(boxes, mark)
        found: List[Tuple[float, float]] = []
        for w in hits:
            x, y = (w[1] + w[3]) / 2, (w[2] + w[4]) / 2
            if any(abs(x - ex) < 6.0 and abs(y - ey) < 6.0 for ex, ey in exclude):
                continue                # a place already counted as unseated is not counted twice
            at_table_symbol = any(sym["text"] == mark and sym.get("table") and not sym.get("grid")
                                  and sym["box"][0] - 3 <= x <= sym["box"][2] + 3
                                  and sym["box"][1] - 3 <= y <= sym["box"][3] + 3 for sym in symbols)
            # the table test fired on the word, or a symbol round it was set aside as a table's (a tag drawn
            # across tile lines reads as a "rect"): either way no count of it was made
            if not at_table_symbol or row_has_other_words(w):
                continue
            if any(sym["text"] == mark and not sym.get("table") and not sym.get("grid")
                   and sym["box"][0] - 3 <= x <= sym["box"][2] + 3 and sym["box"][1] - 3 <= y <= sym["box"][3] + 3
                   for sym in symbols):
                continue                # already one of the symbols read
            found.append((round(float(x), 2), round(float(y), 2)))
        if found:
            out[mark] = found
    return out
