"""PIPES AND DRAINS THAT NO ROUND TAG POINTS AT: vents through the roof, roof and overflow drains, floor and area drains.

lib.plan_stacks reads a pipe only where a round tag's arrow ends on it. A roof plan mostly has none: it prints "V.T.R.", "C.F.R.D",
"O.D" or "FD" beside a small circle. This module reads every closed round symbol of the plumbing drawing itself, names the ones the
drawing names, and COUNTS what is left, with places. Nothing here changes a "stack" or "pipe_segments" row: what is read is one new row
per plumbing sheet and track, record_type "pipe_symbols" (row()).

A SHEET WITH NO LAYER NAMES. The plumbing pen (ink and line width) is proven by the circles round tags do point at, on this sheet or on
the set's other sheets; where a set has none, by a symbol that carries its own printed name in the ink of the round tags. A symbol of that
pen is named by the label printed beside it: closed vocabulary, on a line of its own, the nearest symbol within REACH_HEIGHTS lettering
heights, one label for one symbol. A label two symbols could own names neither. EVERY closed outline the sheet draws competes for the label,
whatever its pen: where the drain beside "FD" is drawn thin, grey or square, the name is that drain's and no neighbour gets it.

A SHEET WITH LAYERS. A closed circle on a pipe layer is a pipe of that layer's system. A round symbol on the plumbing drawing's own
drain layer (P-...-DRAN-..., DRAIN) is a drain, and the layer says roof or floor. A printed name beside a circle names it there too, on
whatever layer of the plumbing drawing the circle stands, unless the layer says it carries something else.

UNREAD is what stands in the plumbing pen or on a pipe layer, at the size of a pipe or larger, and has no name: a place and a reason each. A
round tag whose pipe was not found is counted too. Circles of the same ink in another size or another line width (a thin vent, a valve, a
meter, a fixture outlet), and circles drawn with a gap on a pipe layer, are counted apart (`other_round`): the drawing does not say which of
them is a pipe. Where nothing in the set shows which circles are pipes (no tag's pipe, no named symbol, no pipe layer) every closed circle
is listed as such (`unproven`)."""
from __future__ import annotations

import math
import re
from collections import defaultdict
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

RECORD_TYPE = "pipe_symbols"
ROW_VERSION = 2

VENT, ROOF_DRAIN, OVERFLOW, FLOOR_DRAIN, AREA_DRAIN, DRAIN = ("vent through the roof", "roof drain", "overflow drain", "floor drain",
                                                             "area drain", "drain")
CLEANOUT, SCUPPER, LEADER, PIPE = "cleanout", "scupper", "rain leader", "pipe"

#: printed name (dots, spaces and a trailing number dropped) -> (what it is, its system, does it pass through the floor it is drawn on)
LABELS: Dict[str, Tuple[str, Optional[str], Optional[bool]]] = {
    "VTR": (VENT, "vent", True), "VENTTHROUGHROOF": (VENT, "vent", True), "VENTTHRUROOF": (VENT, "vent", True),
    "VENTROOF": (VENT, "vent", True),                       # "VENT UP THRU ROOF": what is left of it without the words that add nothing
    "RD": (ROOF_DRAIN, "storm", True), "CFRD": (ROOF_DRAIN, "storm", True), "ROOFDRAIN": (ROOF_DRAIN, "storm", True),
    "OD": (OVERFLOW, "storm", True), "ORD": (OVERFLOW, "storm", True), "OFD": (OVERFLOW, "storm", True), "OFRD": (OVERFLOW, "storm", True),
    "OVERFLOWDRAIN": (OVERFLOW, "storm", True),
    "AD": (AREA_DRAIN, "storm", True), "AREADRAIN": (AREA_DRAIN, "storm", True), "DD": (DRAIN, "storm", True), "DECKDRAIN": (DRAIN, "storm", True),
    "FD": (FLOOR_DRAIN, "drain", True), "FLOORDRAIN": (FLOOR_DRAIN, "drain", True), "FFD": (FLOOR_DRAIN, "drain", True),
    "TRENCHDRAIN": (DRAIN, "drain", True), "PLANTERDRAIN": (DRAIN, "storm", True), "TERRACEDRAIN": (DRAIN, "storm", True),
    "BALCONYDRAIN": (DRAIN, "storm", True),
    "HD": (DRAIN, "drain", True), "TD": (DRAIN, "drain", True), "DRAIN": (DRAIN, "drain", True),
    "RWL": (LEADER, "storm", None), "RWC": (LEADER, "storm", None), "RL": (LEADER, "storm", None),
    "CO": (CLEANOUT, None, False), "FCO": (CLEANOUT, None, False), "WCO": (CLEANOUT, None, False), "GCO": (CLEANOUT, None, False),
    "COTG": (CLEANOUT, None, False), "CLEANOUT": (CLEANOUT, None, False),
    "SCUPPER": (SCUPPER, "storm", False),
}
_SIZE = re.compile(r"^\(?(?:\d{1,2}(?:-?\d/\d)?|\d/\d)(?:[\"”“]|''|’’|IN\.?)?(?:[ØøΦ])?\)?$", re.I)
#: a size written onto the name without a space: 4"-VTR, VTR-4"
_GLUED = re.compile(r"^(\(?\d[\d\-/]*(?:[\"”“]|''|’’)[ØøΦ]?\)?)-?([A-Z][A-Z.]*)$|^([A-Z][A-Z.]*)-?(\d[\d\-/]*(?:[\"”“]|''|’’)[ØøΦ]?)$", re.I)
_INCH = re.compile(r"[\"”“]|''|’’|IN\.?$", re.I)
#: words that may stand in a label beside its name and add nothing to it
_FILLER = {"&", "AND", "UP", "DN", "DOWN", "DROP", "W/", "NEW", "THRU", "RISE", "DIA", "DIA.", "PROVIDE", "INSTALL", "PROPOSED",
           "TYP", "TYP.", "(TYP)", "(TYP.)", "TRAP", "PRIMER"}
#: the first of the two words a name may be spelled with
_FIRST_WORDS = {"ROOF", "FLOOR", "AREA", "OVERFLOW", "DECK", "VENT", "CLEAN", "TRENCH", "PLANTER", "TERRACE", "BALCONY"}
#: a line that spells a name out ("FD  FLOOR DRAIN") explains it: a legend, not a place
_EXPLAINS = {"DRAIN", "VENT", "CLEANOUT", "CLEAN", "ROOF", "FLOOR", "OVERFLOW", "=", "-", "AREA"}

#: a label names a symbol whose rim is within this many of its own lettering heights
REACH_HEIGHTS = 2.0
#: two symbols whose distance to one label differs by less than this (points) are equally near: the label names neither
TIE_PT = 1.0
#: a line that leaves the words and ends without an arrowhead is a pointer when it is no longer than this many lettering heights, and means the symbol its end
#: is in or this near to (points)
OPEN_POINTER_HEIGHTS, OPEN_END_PT = 40.0, 2.0
#: a line in another ink, or a longer one, is looked at from this length on
WEAK_POINTER_HEIGHTS = 2.0
#: drawn work about as wide as high (a square of four lines, a very large circle) stands as near as a pipe when it is no further off than this much more
DRAIN_NEAR_HEIGHTS = 0.5
#: drawn work this large (points) that touches nothing else may be a symbol the app cannot read
WORK_MAX_PT = 60.0
#: words of one line stand no further apart than this many lettering heights
WORD_GAP_HEIGHTS = 1.3
#: symbols are one size when their radii differ by no more than this
SAME_SIZE = 0.15
#: two pens are one pen when their widths differ by no more than this (points)
SAME_PEN_PT = 0.05
SAME_CENTRE_PT = 0.3
#: a round symbol that is no pipe by its size or its pen is worth a word when its radius is this part of a pipe symbol's: a dot is not
MAYBE_SIZE = 0.5
#: a pipe end drawn inside a tank's outline is at most this part of the outline's radius
PORT_SIZE = 0.25
#: a closed outline that is not round and may be a drain (a square floor drain): its box is about as wide as high
SQUARE_SIDES = 1.3

DRAIN_LAYER = re.compile(r"^P[-_ ].*(DRAN|DRAIN|DRN)|^P[-_ ](FD|RD|AD)\b", re.I)
_LETTERING_LAYER = re.compile(r"TEXT|ANNO|NOTE|TAG|DIM|SYMB|LEGEND|IDEN", re.I)


def norm(text: Any) -> str:
    """A label's name without its dots, spaces and trailing number: "C.F.R.D" -> CFRD, "FD-1" -> FD."""
    t = re.sub(r"[^A-Z0-9]", "", re.sub(r"[-#]?\s*\d+$", "", str(text or "").upper().strip().strip("()")))
    return t if re.fullmatch(r"[A-Z]+", t) else ""


# ── the printed labels ─────────────────────────────────────────────────────

def _glued(text: str) -> Tuple[str, Optional[str]]:
    """(the word without a size written onto it, that size): 4"-VTR -> (VTR, 4")."""
    m = _GLUED.match(text)
    return (text, None) if not m else (m.group(2), m.group(1)) if m.group(2) else (m.group(3), m.group(4))


def _axes(b):
    """A word's box as (along0, along1, across0, across1, vertical?): a line of turned lettering runs up the page."""
    _t, x0, y0, x1, y1, d = b
    if str(d) in ("ltr", "rtl", ""):
        return x0, x1, y0, y1, False
    return y0, y1, x0, x1, True


def printed_labels(boxes: Sequence[Sequence[Any]]) -> List[Dict[str, Any]]:
    """[{text, name, kind, system, through, size, box, h}]: every name of LABELS that stands on a line of its own, with the size printed on
    that line. Words are plan_page.directed_word_boxes. A sentence that mentions a drain, and a legend line that explains the
    letters, are not labels."""
    lines: Dict[Tuple, List[Tuple]] = defaultdict(list)
    rows = []
    for b in boxes or ():
        if not str(b[0]).strip():
            continue
        a0, a1, c0, c1, vert = _axes(b)
        if c1 - c0 > 0:
            rows.append((a0, a1, c0, c1, vert, b))
            lines[(vert, round((c0 + c1) / 2 / 4))].append(rows[-1])

    def beside(w):
        """The words of w's line that run on from it without a gap, w included, in reading order."""
        h = w[3] - w[2]
        mid = (w[2] + w[3]) / 2
        k = round(mid / 4)
        span = int(h * 0.6 / 4) + 1
        near = [o for i in range(k - span, k + span + 1) for o in lines.get((w[4], i), ())
                if abs((o[2] + o[3]) / 2 - mid) <= 0.6 * h]
        got = [w]
        grew = True
        while grew:
            grew = False
            for o in near:
                if any(o is g for g in got):
                    continue
                lo, hi = min(g[0] for g in got), max(g[1] for g in got)
                if o[0] <= hi + WORD_GAP_HEIGHTS * h and o[1] >= lo - WORD_GAP_HEIGHTS * h:
                    got.append(o)
                    grew = True
        return sorted(got, key=lambda g: g[0])

    out, used = [], set()

    def letters(line):
        return "".join(re.sub(r"[^A-Z]", "", x) for x in (_glued(str(g[5][0]).upper().strip())[0] for g in line) if not _SIZE.fullmatch(x) and x not in _FILLER)
    for w in rows:                                          # a name printed on two lines, one under the other: ROOF / DRAIN
        n, h = norm(_glued(str(w[5][0]).upper().strip())[0]), w[3] - w[2]
        if n not in _FIRST_WORDS or id(w) in used:
            continue
        top = beside(w)
        if letters(top) != n:
            continue
        for v in rows:
            if v[4] != w[4] or id(v) in used or not 0.7 * h <= (v[2] + v[3] - w[2] - w[3]) / 2 <= 2.0 * h or v[0] > w[1] or v[1] < w[0] or abs((v[3] - v[2]) - h) > 0.3 * h:
                continue
            low = beside(v)
            both = n + letters(low)
            if both not in LABELS or norm(_glued(str(v[5][0]).upper().strip())[0]) in _FIRST_WORDS:
                continue
            line = [*top, *low]
            words, on_word = zip(*(_glued(str(g[5][0]).upper().strip()) for g in line))
            size = next((x for x in words if _SIZE.fullmatch(x) and _INCH.search(x)), None) or next((x for x in on_word if x), None)
            used.update(id(g) for g in line)
            kind, system, through = LABELS[both]
            out.append({"text": " ".join(str(g[5][0]).strip() for g in line), "name": both, "kind": kind, "system": system, "through": through, "size": size,
                        "box": (min(g[5][1] for g in line), min(g[5][2] for g in line), max(g[5][3] for g in line), max(g[5][4] for g in line)), "h": h})
            break
    for w in rows:
        if id(w) in used:
            continue
        t = _glued(str(w[5][0]).upper().strip())[0]
        n = norm(t)
        two = n in _FIRST_WORDS
        if n not in LABELS and not two:
            continue
        line = beside(w)
        words, on_word = (list(v) for v in zip(*(_glued(str(g[5][0]).upper().strip()) for g in line)))
        names = [i for i, x in enumerate(words) if norm(x) in LABELS]
        # two labels on one line, each with its own symbol between them: each keeps the size printed before it
        if len(names) > 1 and not two:
            i = next(j for j, g in enumerate(line) if g is w)
            lo = max((j for j in names if j < i), default=-1) + 1
            line, words, on_word = line[lo:i + 1], words[lo:i + 1], on_word[lo:i + 1]
        count_of = next((k for k in range(len(words) - 1) if words[k] == "OF" and words[k + 1].isdigit()), None)    # "TYP. OF 4"
        spelled = "".join(re.sub(r"[^A-Z]", "", x) for k, x in enumerate(words)
                          if not _SIZE.fullmatch(x) and x not in _FILLER and k != count_of)
        if two:
            if spelled not in LABELS:
                continue
            n = spelled
        elif spelled not in (n, re.sub(r"[^A-Z]", "", t)):
            continue                                        # a sentence, or a legend line
        size = next((x for x in words if _SIZE.fullmatch(x) and _INCH.search(x)), None) or next((x for x in on_word if x), None)
        used.update(id(g) for g in line)
        kind, system, through = LABELS[n]
        out.append({"text": " ".join(str(g[5][0]).strip() for g in line), "name": n, "kind": kind, "system": system, "through": through,
                    "size": size, "box": (min(g[5][1] for g in line), min(g[5][2] for g in line), max(g[5][3] for g in line),
                                          max(g[5][4] for g in line)),
                    "h": w[3] - w[2]})
    kept: List[Dict[str, Any]] = []
    for x in out:                                           # lettering drawn twice at one spot is one label: it names one symbol, not its neighbour too
        if not _explained(x, rows) and not any(x["name"] == k["name"] and max(abs(a - b) for a, b in zip(x["box"], k["box"])) <= TIE_PT for k in kept):
            kept.append(x)
    return kept


def _explained(lab, rows) -> bool:
    """A legend: the letters are followed on their line, at a tab's distance, by the words they stand for."""
    if len(lab["name"]) > 5:
        return False
    x0, y0, x1, y1 = lab["box"]
    h, mid = lab["h"], (y0 + y1) / 2
    right = sorted((r for r in rows if not r[4] and abs((r[2] + r[3]) / 2 - mid) <= 0.6 * h and x1 < r[0] <= x1 + 12 * h), key=lambda r: r[0])
    return bool(right) and str(right[0][5][0]).upper().strip(".") in _EXPLAINS


def _pointers(sheet, lab: dict, inks: Sequence[str] = (), words: Sequence[tuple] = ()) -> List[Dict[str, Any]]:
    """[{tip, dir, arrow_len}]: the pointer lines that leave the label and end on an arrowhead (lib.plan_stacks.arrowhead_at, the rule a round
    tag's leader ends by), on an open V, or bare. Ink of one colour only; a line that branches more than the leader rule allows points nowhere. A line
    without a solid arrowhead is one only in the ink of the round tags (`inks`; any where there are none): the plan behind is full of lines."""
    from lib import plan_stacks as PS
    x0, y0, x1, y1 = lab["box"]
    h = lab["h"]
    grid = PS._seg_grid(sheet)
    seg = sheet.seg_arrays()
    if not len(seg):
        return []
    import numpy as np

    def by_the_text(x, y):                                  # beside the line of text, level with it: a line under it is an underline
        return ((x >= x0 - h) & (x <= x0) | (x >= x1) & (x <= x1 + h)) & (y >= y0 - 1.0) & (y <= y1 + 1.0)
    def far_side(x, y):                                     # the same, a little further out: only for a line in the ink of the tags
        return ((x >= x0 - 2 * h) & (x <= x0) | (x >= x1) & (x <= x1 + 2 * h)) & (y >= y0 - 1.0) & (y <= y1 + 1.0)
    flat = abs(seg[:, 1] - seg[:, 3]) <= 1.0                # the shoulder of a leader drawn as a line under the words
    under = flat & (np.minimum(seg[:, 1], seg[:, 3]) > y1 - 1.0) & (np.maximum(seg[:, 1], seg[:, 3]) <= y1 + 0.8 * h) \
        & (np.minimum(np.maximum(seg[:, 0], seg[:, 2]), x1) - np.maximum(np.minimum(seg[:, 0], seg[:, 2]), x0) >= 0.6 * (x1 - x0)) \
        & (abs(seg[:, 0] - seg[:, 2]) <= 1.5 * (x1 - x0) + 2 * h)
    hit = far_side(seg[:, 0], seg[:, 1]) | far_side(seg[:, 2], seg[:, 3]) | under
    mine = lambda layer: not inks or layer in inks
    alone = lambda j, f: not any(k != j and k not in sheet.arrow_segs and (PS._near(sheet.segs[k][0], f) or PS._near(sheet.segs[k][1], f)) for k in PS._segs_near(grid, f))
    out, spent = [], 0
    for i in np.nonzero(hit)[0].tolist():
        p, q, layer = sheet.segs[i]
        if i in sheet.arrow_segs:
            continue
        for a, b in ((p, q), (q, p)):
            if not under[i] and (not bool(by_the_text(a[0], a[1])) and not (mine(layer) and bool(far_side(a[0], a[1]))) or bool(far_side(b[0], b[1]))) or under[i] and not mine(layer):
                continue
            walk = [([a, b], {i})]
            while walk:
                spent += 1
                if spent > PS.LEADER_MAX_EXPANSIONS:
                    return []
                path, used = walk.pop()
                e = path[-1]
                on = []
                for j in PS._segs_near(grid, e):
                    u, v, l2 = sheet.segs[j]
                    if j in used or j in sheet.arrow_segs or l2 != layer:
                        continue
                    f = v if PS._near(u, e) else u if PS._near(v, e) else None
                    if f is not None and math.dist(f, e) > PS.JOIN_PT:
                        on.append((j, f))
                vee = len(on) == 2 and mine(layer) and all(math.dist(f, e) <= 1.2 * h and alone(j, f) for j, f in on)
                if on and not vee:
                    walk += [(path + [f], used | {j}) for j, f in on]
                    continue
                arrow = None if vee else PS.arrowhead_at(sheet, e, layer)
                if under[i] and len(path) < 3:
                    continue                                # an underline
                if not arrow and len(path) == 2 and _underlines(words, a, b):
                    continue                                # the line under the next words
                if not arrow and mine(layer) and h <= sum(math.dist(u, v) for u, v in zip(path, path[1:])) <= OPEN_POINTER_HEIGHTS * h and len(path) <= 4:
                    # a line from the words that ends bare: it means what it ends in or at, or the app does not know what it means
                    u = path[-2]
                    n = math.dist(u, e) or 1.0
                    arrow = {"tip": e, "dir": ((e[0] - u[0]) / n, (e[1] - u[1]) / n), "length": OPEN_END_PT, "bare": True}
                elif not arrow and not vee and not under[i] and len(path) <= 4 and sum(math.dist(u, v) for u, v in zip(path, path[1:])) >= WEAK_POINTER_HEIGHTS * h and alone(i, a):
                    # a longer line, or one in another ink (a grey pointer, a line of the plan behind): it tells something only where it ends at a symbol
                    u = path[-2]
                    n = math.dist(u, e) or 1.0
                    arrow = {"tip": e, "dir": ((e[0] - u[0]) / n, (e[1] - u[1]) / n), "length": OPEN_END_PT, "bare": True, "weak": True}
                if arrow and not any(PS._near(arrow["tip"], o["tip"]) for o in out):
                    out.append({"tip": arrow["tip"], "dir": arrow["dir"], "arrow_len": arrow["length"], "from": path[0], "bare": arrow.get("bare", False), "weak": arrow.get("weak", False)})
    return out


def _underlines(words, a, b) -> bool:
    """Whether the line from a to b is level and lies close under printed words, from end to end."""
    if abs(a[1] - b[1]) > 1.0:
        return False
    x0, x1, y = min(a[0], b[0]), max(a[0], b[0]), (a[1] + b[1]) / 2
    under = [w for w in words if -1.0 <= y - w[4] + 0.2 * (w[4] - w[2]) <= 0.8 * (w[4] - w[2]) and w[1] < x1 and w[3] > x0]
    return bool(under) and min(w[1] for w in under) - 3.0 <= x0 and x1 <= max(w[3] for w in under) + 3.0


def _pointed_at(pointer: dict, rings: Sequence[dict]) -> Optional[int]:
    """The one ring the arrow ends on or enters within its own length; None for none, or for two it could mean."""
    from lib import plan_stacks as PS
    inside = [j for j, c in enumerate(rings) if math.dist(pointer["tip"], (c["x"], c["y"])) < c["r"]]
    if len(inside) == 1:                                    # the line ends in the symbol
        return inside[0]
    hits = sorted((t, j) for j, c in enumerate(rings) for t in [PS._ray_entry(pointer["tip"], pointer["dir"], c)]
                  if t is not None and t <= pointer["arrow_len"])
    if not hits or (len(hits) > 1 and hits[1][0] - hits[0][0] <= TIE_PT):
        return None
    return hits[0][1]


def _gap(box, x, y, r) -> float:
    dx = max(box[0] - x, x - box[2], 0.0)
    dy = max(box[1] - y, y - box[3], 0.0)
    return max(math.hypot(dx, dy) - r, 0.0)


# ── the round symbols ──────────────────────────────────────────────────────

def _merged(rings: Sequence[dict]) -> List[dict]:
    """Rings that lie one in the other are one symbol (a drain's rim and its grate, a circle drawn twice): the largest stands for them."""
    out: List[dict] = []
    grid: Dict[Tuple[int, int], List[dict]] = defaultdict(list)
    for c in sorted(rings, key=lambda c: (-c["r"], c["x"], c["y"])):
        gx, gy = int(c["x"] // 20), int(c["y"] // 20)
        host = next((o for i in (-1, 0, 1) for j in (-1, 0, 1) for o in grid.get((gx + i, gy + j), ())
                     if math.hypot(o["x"] - c["x"], o["y"] - c["y"]) <= max(o["r"] - 0.5 * c["r"], SAME_CENTRE_PT)), None)
        if host is not None:
            host["systems"] |= set(c.get("systems") or ())
            continue
        o = dict(c, systems=set(c.get("systems") or ()))
        out.append(o)
        grid[(gx, gy)].append(o)
    return out


#: a drawn circle has no straight side longer than this part of a turn (the letter D has: its corners lie on one circle too)
MAX_SIDE_RAD = math.radians(60.0)
#: a circle is closed when this much of its turn is drawn (as plan_stacks.pipe_rounds has it, less a float's width at each joint)
CLOSED_RAD = math.radians(345.0)


def _round_all_round(d: dict, c: Sequence[float]) -> bool:
    """No side of the outline cuts across the circle: the middle of a side of MAX_SIDE_RAD is as near to the centre as any point may be."""
    from lib import plan_stacks as PS
    least = c[2] * (math.cos(MAX_SIDE_RAD / 2) - 0.02)
    for it in d.get("items") or ():
        if it[0] == "l":
            points = [((it[1][0] + it[2][0]) / 2, (it[1][1] + it[2][1]) / 2)]
        elif it[0] == "c":
            points = PS.polyline(it)
        else:
            return False
        if any(math.hypot(p[0] - c[0], p[1] - c[1]) < least for p in points):
            return False
    return True


def _drawn_round(sheet, rings: Sequence[dict]) -> List[dict]:
    """The circles of the pipe layers that are drawn round, with how much of the turn is ("turn", radians). plan_stacks fits a circle to the
    corners of whatever is drawn, and the corners of a valve's box lie on one circle too: only pieces that keep to the rim count here, a
    straight one no longer than a side of MAX_SIDE_RAD."""
    import numpy as np
    from lib import plan_stacks as PS
    pieces = [(pts, layer) for pts, layer in sheet.pipe_curves] + [((p, q), layer) for p, q, layer in sheet.pipe_segs]
    if not rings or not pieces:
        return []
    ends = np.array([(pts[0][0], pts[0][1], pts[-1][0], pts[-1][1]) for pts, _l in pieces], dtype=float)
    out = []
    for c in rings:
        slack = max(PS.CIRCLE_ROUND_FRAC * c["r"], SAME_CENTRE_PT)
        on = (abs(np.hypot(ends[:, 0] - c["x"], ends[:, 1] - c["y"]) - c["r"]) <= slack) \
            & (abs(np.hypot(ends[:, 2] - c["x"], ends[:, 3] - c["y"]) - c["r"]) <= slack)
        turns = []
        for i in np.nonzero(on)[0].tolist():
            pts, layer = pieces[i]
            if layer != c["layer"] or any(abs(math.hypot(p[0] - c["x"], p[1] - c["y"]) - c["r"]) > slack for p in pts):
                continue
            swept = PS._swept(pts, c["x"], c["y"])
            if len(pts) > 2 or all(b - a <= MAX_SIDE_RAD for a, b in swept):
                turns += swept
        turn = PS._cover(turns) if turns else 0.0
        if turn >= PS.PIPE_MIN_COVER - math.radians(10):
            out.append(dict(c, turn=turn))
    return out


def _outlines(page, sheet, tags, keep) -> List[dict]:
    """Every closed round outline of the sheet up to the size of a round tag, and every closed square one, whatever it is drawn in, where `keep` asks
    for it: {"x", "y", "r", "layer", "pid", "round"}. The round tags themselves are not among them."""
    from lib import plan_stacks as PS
    out = []
    for pid, d in enumerate(page.drawings):
        x0, y0, x1, y1 = d["rect"]
        w, h = x1 - x0, y1 - y0
        if x0 >= sheet.edge or not PS.MIN_SYMBOL_DIAMETER_PT <= max(w, h) <= PS.TAG_MAX_DIAMETER_PT or max(w, h) > SQUARE_SIDES * min(w, h) \
                or not keep((x0 + x1) / 2, (y0 + y1) / 2, max(w, h) / 2, d):
            continue
        ring = PS.ring_of(d)
        if ring is not None:
            if not _round_all_round(d, ring) or any(math.hypot(t["x"] - ring[0], t["y"] - ring[1]) <= max(SAME_CENTRE_PT, 0.5 * t["r"])
                                                    for t in tags):
                continue
        elif not _square(d):
            continue
        x, y, r = ring or ((x0 + x1) / 2, (y0 + y1) / 2, max(w, h) / 2)
        out.append({"x": x, "y": y, "r": r, "layer": d.get("layer") or "", "pid": pid, "round": ring is not None})
    return out


def _square(d: dict) -> bool:
    """One closed outline of four straight sides."""
    from lib import plan_stacks as PS
    items = d.get("items") or ()
    if len(items) == 1 and items[0][0] in ("re", "qu"):
        return True
    return len(items) == 4 and all(it[0] == "l" for it in items) and all(math.dist(a[2], b[1]) <= PS.JOIN_PT for a, b in zip(items, items[1:])) \
        and math.dist(items[-1][2], items[0][1]) <= PS.JOIN_PT


def _straight(items) -> bool:
    """Whether a path is one straight stroke, or as good as one: a line, a dash of a door's swing."""
    pts = [(float(p[0]), float(p[1])) for it in items for p in it[1:] if isinstance(p, (tuple, list)) and len(p) == 2]
    if any(it[0] not in ("l", "c") for it in items) or len(pts) < 2:
        return False
    a = pts[0]
    b = max(pts, key=lambda p: math.dist(p, a))
    a = max(pts, key=lambda p: math.dist(p, b))
    n = math.dist(a, b)
    return n < 0.6 or max(abs((b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])) / n for p in pts) < min(0.6, 0.12 * n)


def _loose_work(page, sheet, labels, boxes=()) -> List[dict]:
    """Small drawn things beside the labels that are no closed outline the app reads as one piece: strokes that touch, seen as one thing, each with its
    box. A drain drawn as four lines, a cross, two arcs or a long grate is one: the name beside it is its name, not its neighbour's. A single straight line,
    lettering, a balloon with a word in it and what the words themselves stand in are none; one round outline alone is read as such elsewhere."""
    from lib import plan_stacks as PS
    if not labels:
        return []
    words = [((b[1] + b[3]) / 2, (b[2] + b[4]) / 2) for b in boxes]
    reach = lambda lb: REACH_HEIGHTS * lb["h"] + TIE_PT
    parts: List[Tuple[tuple, bool, str]] = []
    long: List[Tuple[tuple, str, dict]] = []
    inks = [(int(k[1:3], 16) + int(k[3:5], 16) + int(k[5:7], 16)) / 3 for k in {PS.ink_key(d) for d in page.drawings} if re.fullmatch(r"~[0-9a-f]{6}", k)]
    dark = min(inks, default=0.0)
    for d in page.drawings:
        x0, y0, x1, y1 = d["rect"]
        if max(x1 - x0, y1 - y0) > WORK_MAX_PT and any(_box_gap(lb["box"], (x0, y0, x1, y1)) <= 2 * WORK_MAX_PT for lb in labels):
            long.append(((x0, y0, x1, y1), PS.ink_key(d), d))
        if x0 >= sheet.edge or max(x1 - x0, y1 - y0) > WORK_MAX_PT or _LETTERING_LAYER.search(d.get("layer") or "") \
                or not any(_box_gap(lb["box"], (x0, y0, x1, y1)) <= reach(lb) + WORK_MAX_PT / 2 for lb in labels):
            continue
        if d.get("filled") and not d.get("width") and max(x1 - x0, y1 - y0) < PS.MIN_SYMBOL_DIAMETER_PT:
            continue                                        # a dot, a piece of an arrowhead or of a letter
        items = d.get("items") or ()
        if y1 - y0 < 1.0 and _underlines(boxes, (x0, y0), (x1, y1)):
            continue
        ring = PS.ring_of(d)
        parts.append(((x0, y0, x1, y1), _straight(items) or ring is not None and 2 * ring[2] <= PS.TAG_MAX_DIAMETER_PT and _round_all_round(d, ring), PS.ink_key(d)))
    n = len(parts)
    par = list(range(n))

    def find(a):
        while par[a] != a:
            par[a] = par[par[a]]
            a = par[a]
        return a
    for i in range(n if n <= 4000 else 0):
        a = parts[i][0]
        for j in range(i):
            b = parts[j][0]
            if parts[i][2] == parts[j][2] and a[0] <= b[2] + 0.6 and b[0] <= a[2] + 0.6 and a[1] <= b[3] + 0.6 and b[1] <= a[3] + 0.6:
                par[find(i)] = find(j)
    groups: Dict[int, List[int]] = defaultdict(list)
    for i in range(n):
        groups[find(i)].append(i)
    out = []
    whole = [(g, (min(parts[i][0][0] for i in g), min(parts[i][0][1] for i in g), max(parts[i][0][2] for i in g), max(parts[i][0][3] for i in g))) for g in groups.values()]

    def letter(box) -> bool:
        """One of three or more in a row, of one height and close together: words drawn as lines."""
        t = box[3] - box[1]
        row = [b for _g, b in whole if b is not box and abs(b[1] - box[1]) <= 0.15 * t and abs(b[3] - box[3]) <= 0.15 * t]
        near = [b for b in row if max(b[0] - box[2], box[0] - b[2]) <= 1.5 * t]
        return len(near) >= 2 or len(near) == 1 and any(b is not near[0] and max(b[0] - near[0][2], near[0][0] - b[2]) <= 1.5 * t for b in row)
    def of_the_building(g, box) -> bool:
        """In a grey lighter than the darkest ink and joined to a long line of it: a jamb, a wall end, a stair of the plan behind."""
        ink = parts[g[0]][2]
        if not re.fullmatch(r"~[0-9a-f]{6}", ink) or sum(int(ink[i:i + 2], 16) for i in (1, 3, 5)) / 3 <= dark + 40:
            return False
        edge = lambda p: box[0] - 0.6 <= p[0] <= box[2] + 0.6 and box[1] - 0.6 <= p[1] <= box[3] + 0.6
        for rect, k, d in long:
            if k != ink or _box_gap(rect, box) > 0.6:
                continue
            if min(rect[2] - rect[0], rect[3] - rect[1]) < 1.0 or any(edge(p) for it in d.get("items") or () for p in it[1:] if isinstance(p, (tuple, list)) and len(p) == 2):
                return True
        return False
    for g, box in whole:
        if len(g) == 1 and parts[g[0]][1]:
            continue
        w, h = box[2] - box[0], box[3] - box[1]
        if max(w, h) > WORK_MAX_PT or min(w, h) < 0.7 * PS.MIN_SYMBOL_DIAMETER_PT or not any(_box_gap(lb["box"], box) <= reach(lb) for lb in labels):
            continue
        if any(box[0] <= (lb["box"][0] + lb["box"][2]) / 2 <= box[2] and box[1] <= (lb["box"][1] + lb["box"][3]) / 2 <= box[3] for lb in labels):
            continue                                        # the frame round the words, or the words drawn as lines
        if any(box[0] < x < box[2] and box[1] < y < box[3] for x, y in words) or letter(box) or of_the_building(g, box):
            continue
        out.append({"x": (box[0] + box[2]) / 2, "y": (box[1] + box[3]) / 2, "r": max(w, h) / 2, "box": box})
    return out


def _box_gap(a, b) -> float:
    return math.hypot(max(a[0] - b[2], b[0] - a[2], 0.0), max(a[1] - b[3], b[1] - a[3], 0.0))


def _by_a_label(labels, x, y, r) -> bool:
    """Whether an outline stands where one of the labels could mean it: beside the words, or where a pointer line ends."""
    return any(_gap(lb["box"], x, y, r) <= REACH_HEIGHTS * lb["h"] + TIE_PT
               or any(math.dist(p["tip"], (x, y)) <= r + p["arrow_len"] + TIE_PT for p in lb.get("pointers") or ()) for lb in labels)


def candidates(page, sheet, tags: Sequence[dict]) -> Dict[str, Any]:
    """What one plumbing sheet offers, before the set has said what its plumbing pen is (name_symbols). "rings" are the closed circles that can
    be a pipe, "large" the closed circles in a pen or on a layer of the drawing that are larger, "beside" every other closed outline that stands
    at a label."""
    from lib import plan_stacks as PS
    claimed, lost = [], []
    for t in tags:
        got = False
        for ld in t.get("leaders") or ():
            st = ld.get("stack")
            if st:
                got = True
                claimed += [(c["x"], c["y"], c["r"], c.get("width"), c.get("layer") or (st.get("layers") or [None])[0])
                            for c in st.get("circles") or ()] or \
                           [(st["x"], st["y"], st["r"], None, None)]
        if not got:
            lost.append((round(t["x"], 2), round(t["y"], 2)))
    out = {"layerless": bool(sheet.layerless), "claimed": claimed, "tags": len(tags), "tags_lost": lost,
           "tag_inks": sorted({t["layer"] for t in tags}), "rings": [], "large": [], "beside": [], "labels": [], "drains": [], "open_drains": []}
    try:
        boxes = [b for b in page.directed_word_boxes if b[1] < sheet.edge]
    except Exception:                                       # no text layer
        boxes = []
    mids = defaultdict(list)
    for b in boxes:
        x, y = (b[1] + b[3]) / 2, (b[2] + b[4]) / 2
        mids[(int(x // 20), int(y // 20))].append((x, y, str(b[0])))

    def inside(c):                                          # the words in a circle: a note's or a tag's balloon has some
        gx, gy, n = int(c["x"] // 20), int(c["y"] // 20), int(c["r"] // 20) + 1
        return [t for i in range(-n, n + 1) for j in range(-n, n + 1) for x, y, t in mids.get((gx + i, gy + j), ())
                if math.hypot(x - c["x"], y - c["y"]) < c["r"]]

    def balloon(c):                                         # a circle with a drain's own name in it may be that drain
        words = inside(c)
        return bool(words) and norm("".join(words)) not in LABELS
    out["labels"] = printed_labels(boxes)
    for lb in out["labels"]:
        lb["pointers"] = _pointers(sheet, lb, out["tag_inks"], boxes)
    small = PS.PIPE_MAX_DIAMETER_PT / 2
    out["work"] = _loose_work(page, sheet, out["labels"], boxes)
    if sheet.layerless:
        out["rings"] = [{"x": c["x"], "y": c["y"], "r": c["r"], "ink": c["layer"], "w": c.get("width")} for c in sheet.symbols
                        if not inside(c) and _round_all_round(page.drawings[c["pid"]], (c["x"], c["y"], c["r"]))]
        for o in _outlines(page, sheet, tags, lambda x, y, r, d: r > small * 0.99 or _by_a_label(out["labels"], x, y, r)):
            d = page.drawings[o["pid"]]
            if o["round"] and not inside(o):
                if o["r"] > small:
                    out["large"].append(dict(o, ink=PS.ink_key(d), w=d.get("width")))
            elif not balloon(o) and _by_a_label(out["labels"], o["x"], o["y"], o["r"]):
                out["beside"].append(o)
        return out
    drawn = _drawn_round(sheet, [c for c in sheet.pipes if 2 * c["r"] >= PS.MIN_SYMBOL_DIAMETER_PT])
    out["rings"] = [{"x": c["x"], "y": c["y"], "r": c["r"], "systems": [c["system"]] if c["system"] else [], "layer": c["layer"]}
                    for c in drawn if c["closed"] and c["turn"] >= CLOSED_RAD]
    out["part_rings"] = [{"x": c["x"], "y": c["y"], "r": c["r"], "systems": [c["system"]] if c["system"] else []} for c in drawn if not (c["closed"] and c["turn"] >= CLOSED_RAD)]
    out["drains"], out["open_drains"], out["tanks"] = _layer_drains(page, sheet)
    out["pipe_layers"] = bool(sheet.pipes or sheet.pipe_segs or sheet.pipe_curves)
    for o in _outlines(page, sheet, tags, lambda x, y, r, d: PS.is_own_layer(d.get("layer")) or _by_a_label(out["labels"], x, y, r)):
        layer = o["layer"]
        own = o["round"] and PS.is_own_layer(layer) and not _LETTERING_LAYER.search(layer) and not inside(o)
        if own and PS.PIPE_LAYER.search(layer):
            if o["r"] > small:
                out["large"].append(dict(o, on_pipe=True, systems=[v for v in [PS.layer_system(layer)] if v]))
        elif own and not DRAIN_LAYER.search(layer):
            out["large"].append(dict(o, on_pipe=False, systems=[]))
        elif not balloon(o) and _by_a_label(out["labels"], o["x"], o["y"], o["r"]) and not (DRAIN_LAYER.search(layer) and PS.is_own_layer(layer)):
            out["beside"].append(o)
    return out


def _ports(ring, boxes) -> int:
    """How many small separate marks stand off the middle inside a round outline: the pipe ends of a tank. A drain's own strokes are rings
    about its middle and the bars of its grate, long and thin."""
    cx, cy, r = ring
    marks: List[Tuple[float, float]] = []
    for x0, y0, x1, y1 in boxes:
        w, h, x, y = x1 - x0, y1 - y0, (x0 + x1) / 2, (y0 + y1) / 2
        far = math.hypot(x - cx, y - cy)
        if not 0 < max(w, h) <= PORT_SIZE * r or max(w, h) >= far or far + max(w, h) / 2 >= r:
            continue
        if min(w, h) < max(w, h) / 3 or any(math.hypot(x - a, y - b) <= PORT_SIZE * r for a, b in marks):
            continue
        marks.append((x, y))
    return len(marks)


def _layer_drains(page, sheet) -> Tuple[List[dict], List[dict], int]:
    """(round, not round, tanks): the symbols on the drawing's own drain layers. Strokes that touch are one symbol. A round outline with pipe
    ends inside is a tank somebody drew on the drain layer: counted, never a drain."""
    from lib import plan_stacks as PS
    parts = []
    for d in page.drawings:
        layer = d.get("layer") or ""
        if not DRAIN_LAYER.search(layer) or PS.PIPE_LAYER.search(layer) or not PS.is_own_layer(layer) or _LETTERING_LAYER.search(layer) \
                or d["rect"][0] >= sheet.edge:
            continue
        ring = PS.ring_of(d)
        parts.append((tuple(d["rect"]), layer, ring if ring and _round_all_round(d, ring) else None))
    n = len(parts)
    par = list(range(n))

    def find(a):
        while par[a] != a:
            par[a] = par[par[a]]
            a = par[a]
        return a
    order = sorted(range(n), key=lambda i: parts[i][0][0])
    boxes: Dict[str, List[tuple]] = defaultdict(list)
    for p in parts:
        boxes[p[1]].append(p[0])
    active: List[int] = []
    for i in order:
        r = parts[i][0]
        active = [j for j in active if parts[j][0][2] >= r[0] - 0.6]
        for j in active:
            q = parts[j][0]
            if parts[j][1] == parts[i][1] and q[1] <= r[3] + 0.6 and q[3] >= r[1] - 0.6:
                par[find(j)] = find(i)
        active.append(i)
    groups: Dict[int, List[int]] = defaultdict(list)
    for i in range(n):
        groups[find(i)].append(i)
    round_, other, tanks = [], [], []
    for g in groups.values():
        layer = parts[g[0]][1].upper()
        # one block stands for floor, area and trench drains on the floor drain layer: the layer proves a drain, not which
        kind, system = ((ROOF_DRAIN, "storm") if "ROOF" in layer or re.search(r"[-_ ]RD\b", layer) else
                        (AREA_DRAIN, "storm") if re.search(r"AREA|[-_ ]AD\b", layer) else (DRAIN, "drain"))
        box = (min(parts[i][0][0] for i in g), min(parts[i][0][1] for i in g), max(parts[i][0][2] for i in g), max(parts[i][0][3] for i in g))
        rings = [parts[i][2] for i in g if parts[i][2]]
        base = {"kind": kind, "system": system, "layer": parts[g[0]][1]}
        if not rings:
            other.append(dict(base, x=(box[0] + box[2]) / 2, y=(box[1] + box[3]) / 2, r=max(box[2] - box[0], box[3] - box[1]) / 2))
        # two drains whose outlines touch are two symbols: the rings say how many
        for c in _merged([{"x": c[0], "y": c[1], "r": c[2]} for c in rings]):
            # a drain's dome or grate is a second ring about its middle; a tank has only its outline and its pipe ends
            dome = any(PORT_SIZE * c["r"] < q[2] < 0.95 * c["r"] and math.hypot(q[0] - c["x"], q[1] - c["y"]) <= 0.1 * c["r"] for q in rings)
            tank = not dome and _ports((c["x"], c["y"], c["r"]), boxes[base["layer"]]) >= 2
            (tanks if tank else round_).append(dict(base, x=c["x"], y=c["y"], r=c["r"]))

    def in_tank(d):
        return any(math.hypot(d["x"] - t["x"], d["y"] - t["y"]) + d["r"] <= t["r"] + 0.6 for t in tanks)
    return [d for d in round_ if not in_tank(d)], [d for d in other if not in_tank(d)], len(tanks)


# ── naming ─────────────────────────────────────────────────────────────────

def _pen(c) -> Tuple[Any, float]:
    return c["ink"], float(c.get("w") or 0.0)


def _of_pen(c, pens) -> bool:
    return any(c["ink"] == i and abs(float(c.get("w") or 0.0) - w) <= SAME_PEN_PT for i, w in pens)


def _pale(ink, inks) -> bool:
    """A grey lighter than every plumbing ink: the background plan. A colour is no background."""
    rgb = lambda k: [int(k[-6:][i:i + 2], 16) for i in (0, 2, 4)] if re.search(r"[0-9a-fA-F]{6}$", str(k)) else None
    c = rgb(ink)
    if c is None or max(c) - min(c) > 40:
        return False
    return sum(c) / 3 > max((sum(v) / 3 for v in map(rgb, inks) if v), default=0) + 40


def _sized(r, sizes) -> bool:
    return any(abs(r - s) <= SAME_SIZE * s for s in sizes)


def _usual(sizes) -> List[float]:
    """The sizes that at least a tenth of the tagged pipes have: one tag whose arrow ended on an elbow does not make elbows pipes."""
    return [s for s in sizes if 10 * sum(1 for t in sizes if _sized(t, [s])) >= len(sizes)]


def _one_symbol(a, b) -> bool:
    """Two outlines that lie one in the other are one drawn symbol."""
    big, little = (a, b) if a["r"] >= b["r"] else (b, a)
    return math.hypot(a["x"] - b["x"], a["y"] - b["y"]) <= max(big["r"] - 0.5 * little["r"], SAME_CENTRE_PT)


AT_A_TAGGED_PIPE = "it stands at a pipe that has a round tag"
AT_ANOTHER = "the app could not read the symbol it stands at as a pipe or a drain"
AT_BACKGROUND = "it stands at a symbol of the background plan, which is not the plumbing drawing's own"


def _assign(labels: Sequence[dict], rings: Sequence[dict], others: Sequence[dict] = (), fits=None) -> Tuple[Dict[int, int], Dict[int, str]]:
    """({ring: label}, {label: why it names none}). A label with a pointer line names what its arrow ends on. Any other names the nearest
    symbol, nearest pair first, one label for one symbol. A label that two symbols could own names neither, unless the other
    symbol is named by a label of its own. `others` are outlines that can not be read as a pipe or a drain here ("why" on each): a
    label that stands as near to one of them, or points at it, names nothing. `fits(label, ring)`: whether the ring can be that at all."""
    # drawn work that a readable symbol is part of is that symbol, with whatever touches it (a pipe run, a leader)
    others = [o for o in others if not any(_one_symbol(o, c) or "box" in o and o["box"][0] - TIE_PT <= c["x"] <= o["box"][2] + TIE_PT and o["box"][1] - TIE_PT <= c["y"] <= o["box"][3] + TIE_PT
                                           for c in rings)]
    near: Dict[int, List[Tuple[float, int]]] = {}
    block: Dict[int, Tuple[float, str]] = {}
    why: Dict[int, str] = {}
    taken: Dict[int, int] = {}
    both = list(rings) + list(others)
    for i, lb in enumerate(labels):
        # a bare line that starts at a symbol is its pipe run, no pointer of the words beside it
        ways = [p for p in lb.get("pointers") or () if not (p.get("bare") and any(math.dist(p["from"], (r["x"], r["y"])) <= r["r"] + TIE_PT for r in both))]
        reach = REACH_HEIGHTS * lb["h"]
        weak = [j for p in ways if p.get("weak") for j in [_pointed_at(p, both)] if j is not None]
        ways = [p for p in ways if not p.get("weak")]
        if weak and not ways:
            # a line nobody is sure of leads from the name to a symbol: that one has the name when no other stands beside the words, else neither has it
            j = weak[0]
            others_ = any(k != j and _gap(lb["box"], c["x"], c["y"], c["r"]) <= reach and not _one_symbol(c, both[j]) for k, c in enumerate(rings))
            if len(set(weak)) == 1 and j < len(rings) and not others_ and j not in taken and (fits is None or fits(lb, rings[j])):
                taken[j] = i
            else:
                why[i] = "a line leads from the name to another symbol than the one beside it, so which one it names is not told"
            continue
        if ways:
            ends = [_pointed_at(p, both) for p in ways]
            taken.update({j: i for j in ends if j is not None and j < len(rings) and j not in taken and (fits is None or fits(lb, rings[j]))})
            if any(j is None for j in ends):
                why[i] = "its pointer line ends on no pipe or drain symbol"
            elif any(j >= len(rings) for j in ends):
                why[i] = next(both[j]["why"] for j in ends if j >= len(rings))
            continue
        near[i] = sorted((g, j) for j, c in enumerate(rings) for g in [_gap(lb["box"], c["x"], c["y"], c["r"])]
                         if g <= reach and (fits is None or fits(lb, c)))
        # a drain drawn in a way the app cannot read, about as near as the pipe beside it, may as well be what the name means
        slack = lambda o: DRAIN_NEAR_HEIGHTS * lb["h"] if "box" in o and max(o["box"][2] - o["box"][0], o["box"][3] - o["box"][1]) <= SQUARE_SIDES * min(o["box"][2] - o["box"][0], o["box"][3] - o["box"][1]) else 0.0
        block[i] = min(((g - slack(o), o["why"]) for o in others for g in [_box_gap(lb["box"], o["box"]) if "box" in o else _gap(lb["box"], o["x"], o["y"], o["r"])] if g <= reach),
                       default=(math.inf, ""))
    todo = set(near)
    while todo:
        free = {i: [(g, j) for g, j in near[i] if j not in taken] for i in todo}
        shut = [i for i, v in free.items() if block[i][0] <= (v[0][0] + TIE_PT if v else math.inf) and block[i][1]]
        if shut:
            for i in shut:
                why[i] = block[i][1]
                todo.discard(i)
            continue
        best = min(((v[0][0], i) for i, v in free.items() if v), default=None)
        if best is None:
            break
        # a label with one symbol left to it, or a clear nearest, is settled first
        clear = [(v[0][0], i) for i, v in free.items() if v and (len(v) == 1 or v[1][0] - v[0][0] > TIE_PT)]
        if not clear:
            break
        _g, i = min(clear)
        j = free[i][0][1]
        rival = [k for k, v in free.items() if k != i and v and any(jj == j and abs(gg - free[i][0][0]) <= TIE_PT for gg, jj in v)
                 and labels[k]["name"] != labels[i]["name"] and len(v) == 1]
        if rival:                                           # two different names, one symbol
            for k in rival + [i]:
                why[k] = "two different names stand equally near one symbol"
                todo.discard(k)
            taken[j] = -1
            continue
        taken[j] = i
        todo.discard(i)
    for i in todo:
        why[i] = "two symbols stand equally near the name" if near[i] else "no pipe or drain symbol was found beside it"
    return {j: i for j, i in taken.items() if i >= 0}, why


def name_symbols(cands: Dict[Any, Dict[str, Any]]) -> Dict[Any, Dict[str, Any]]:
    """{sheet: {"symbols", "unread", "labels_alone", "other_round", "unproven", "tags", "tags_lost", "pen"}} for the plans of one set."""
    flat = [c for c in cands.values() if c["layerless"]]
    set_pens = {(l, float(w or 0.0)) for c in flat for _x, _y, _r, w, l in c["claimed"] if l}
    set_sizes = [r for c in flat for _x, _y, r, _w, l in c["claimed"] if l]
    tag_inks = {i for c in flat for i in c["tag_inks"]}
    pen_from = "the pipes that round tags point at"
    if not set_pens:
        # no tag's pipe was found in the whole set: a symbol that carries its own name shows the pen, in the ink of the round tags
        for c in flat:
            rings = [r for r in _merged_rings(c) if not tag_inks or r["ink"] in tag_inks]
            for j in _assign(c["labels"], rings, _others(c, [r for r in c["rings"] + c["large"] if tag_inks and r["ink"] not in tag_inks]))[0]:
                set_pens.add(_pen(rings[j]))
                set_sizes.append(rings[j]["r"])
        pen_from = "the symbols that carry a printed name"
    layered_sizes = [r for c in cands.values() if not c["layerless"] for _x, _y, r, _w, _l in c["claimed"]]
    from lib import plan_end_notes as EN
    return {k: EN.attach(_name_flat(c, set_pens, set_sizes, pen_from, tag_inks) if c["layerless"] else _name_layered(c, layered_sizes), c.get("end_notes") or ()) for k, c in cands.items()}


def _others(c, unlike: Sequence[dict] = ()) -> List[dict]:
    """What stands on the sheet beside the symbols that can be named, for _assign: a tagged pipe, a drain drawn square, an outline of another pen."""
    from lib import plan_stacks as PS
    return [{"x": x, "y": y, "r": r, "why": AT_A_TAGGED_PIPE} for x, y, r, _w, _l in c["claimed"]] + \
           [{"x": o["x"], "y": o["y"], "r": o["r"], "why": AT_ANOTHER if PS.is_own_layer(o.get("layer")) else AT_BACKGROUND}
            for o in [*c["beside"], *c["open_drains"], *unlike]] + \
           [dict(o, why=AT_ANOTHER) for o in c.get("work") or ()]


def _merged_rings(c, pens=None) -> List[dict]:
    rings = [r for r in c["rings"] if pens is None or _of_pen(r, pens)]
    return _merged(rings)


def _with_large(rings: Sequence[dict], large: Sequence[dict]) -> List[dict]:
    """`rings` and the larger circles that are not one of them drawn with a rim (one middle): pipes inside a tank's outline stay pipes."""
    return list(rings) + [o for o in _merged(large) if not any(math.hypot(o["x"] - c["x"], o["y"] - c["y"]) <= max(0.1 * o["r"], SAME_CENTRE_PT)
                                                                   for c in rings)]


def _is_claimed(c, claimed) -> bool:
    return any(math.hypot(x - c["x"], y - c["y"]) <= max(SAME_CENTRE_PT, 0.5 * min(r, c["r"])) for x, y, r, _w, _l in claimed)


def _sym(c, kind, system, through, how, label=None, size=None) -> Dict[str, Any]:
    return {"x": round(c["x"], 2), "y": round(c["y"], 2), "r": round(c["r"], 2), "kind": kind, "system": system, "through": through,
            "how": how, "label": label, "size": size}


def _labelled(c, lb) -> Dict[str, Any]:
    return _sym(c, lb["kind"], lb["system"], lb["through"], "label", lb["text"], lb["size"])


def _left(c, why, **more) -> Dict[str, Any]:
    return dict({"x": round(c["x"], 2), "y": round(c["y"], 2), "r": round(c["r"], 2), "why": why}, **more)


NOT_READ = "the app could not read a name or follow a round tag there"
UNPROVEN = "nothing on the plans shows whether it is a pipe or a drain"
LARGER = "drawn larger than the pipes with round tags, and the app could not read a name there"


#: a round shape that is counted, not read: where it stands is kept, because it may stand in concrete
OTHER_ROUND = "drawn with another pen or size than the pipes with round tags"


def _alone(c, why) -> List[Dict[str, Any]]:
    return [{"text": c["labels"][i]["text"], "x": round((c["labels"][i]["box"][0] + c["labels"][i]["box"][2]) / 2, 2),
             "y": round((c["labels"][i]["box"][1] + c["labels"][i]["box"][3]) / 2, 2), "why": w} for i, w in sorted(why.items())]


def _name_flat(c, pens, sizes, pen_from, tag_inks) -> Dict[str, Any]:
    base = {"tags": c["tags"], "tags_lost": c["tags_lost"], "read_from": "ink", "pen": [[i, w] for i, w in sorted(pens)],
            "pen_from": pen_from if pens else None}
    if not pens:
        # nothing in the set shows which circles are pipes: none is read, and all are said (in the ink of the round tags, where the set has any)
        mine = [[r for r in rs if not tag_inks or r["ink"] in tag_inks] for rs in (c["rings"], c["large"])]
        return {"symbols": [], "unread": [], "labels_alone": _alone(c, _assign(c["labels"], [], _others(c, c["rings"] + c["large"]))[1]),
                "other_round": 0, "unproven": [_left(r, UNPROVEN) for r in _with_large(_merged(mine[0]), mine[1])], **base}
    rings = [r for r in _with_large(_merged_rings(c, pens), [o for o in c["large"] if _of_pen(o, pens)]) if not _is_claimed(r, c["claimed"])]
    unlike = [r for r in c["rings"] + c["large"] if not _of_pen(r, pens)]
    got, why = _assign(c["labels"], rings, _others(c, unlike))
    symbols = [_labelled(rings[j], c["labels"][i]) for j, i in sorted(got.items())]
    named = set(got)
    sizes = list(sizes) + [rings[j]["r"] for j in named]
    unread, other_at = [], []
    for j, r in enumerate(rings):
        if j in named:
            continue
        if _sized(r["r"], sizes):
            unread.append(_left(r, NOT_READ))
        elif sizes and r["r"] >= MAYBE_SIZE * min(sizes):
            other_at.append(r)
    inks, read = {i for i, _w in pens}, [(r["x"], r["y"], r["r"], None, None) for r in rings] + list(c["claimed"])
    # exactly a pipe's size in another colour: perhaps the pipes of another system
    other_at += (r for r in _merged([r for r in c["rings"] if r["ink"] not in inks and _sized(r["r"], sizes) and not _pale(r["ink"], inks)])
                 if not any(math.hypot(x - r["x"], y - r["y"]) <= max(q, r["r"]) for x, y, q, _w, _l in read))
    # every circle in the plumbing ink and another line width: a thin vent, a large drain, a meter. A dot is not worth a word
    other_at += (r for r in _merged([r for r in c["rings"] + c["large"] if r["ink"] in inks and not _of_pen(r, pens)])
                 if sizes and r["r"] >= MAYBE_SIZE * min(sizes) and not any(math.hypot(x - r["x"], y - r["y"]) <= max(q, r["r"]) for x, y, q, _w, _l in read))
    return {"symbols": symbols, "unread": unread, "labels_alone": _alone(c, why), "other_round": len(other_at), "other_at": [_left(r, OTHER_ROUND) for r in other_at],
            "unproven": [], **base}


#: a layer that is no pipe layer by its name's form but carries pipes by its words (PLUMB-VENT, P-SAN)
_PIPE_WORDS = re.compile(r"PIPE|VENT|(?<![A-Z])SAN|SOIL|WASTE|STORM|STRM|LEADER|(?<![A-Z])(?:DRN|DRAN|DRAIN)", re.I)
#: what a printed name may stand beside, by the system the symbol's own layer tells
_FITS = {"vent": {"vent"}, "storm": {"storm", "drain", "sanitary"}, "drain": {"storm", "drain", "sanitary"}}


def _fits(lb, c) -> bool:
    """Whether the circle can be what the name says: its layer does not say otherwise. A layer that says which drain it is, is not
    overruled by the letters of another (a roof's drain and its overflow drain share one layer)."""
    if c.get("kind") not in (None, DRAIN) and lb["kind"] not in (c["kind"], OVERFLOW if c["kind"] == ROOF_DRAIN else None):
        return False
    return not c.get("systems") or lb["system"] is None or bool(_FITS[lb["system"]] & set(c["systems"]))


def _name_layered(c, sizes) -> Dict[str, Any]:
    symbols, unread, other_at, unproven = [], [], [], []
    drains = [dict(d, systems=[d["system"]]) for d in c["drains"]]
    drawn = drains + c["open_drains"]
    pipes = [dict(r, systems=sorted(r["systems"])) for r in _with_large(_merged(c["rings"]), [o for o in c["large"] if o["on_pipe"]])
             if not _is_claimed(r, c["claimed"]) and not any(math.hypot(d["x"] - r["x"], d["y"] - r["y"]) <= max(d["r"], r["r"]) for d in drains)]
    seen = [*drawn, *pipes, *({"x": x, "y": y, "r": r} for x, y, r, _w, _l in c["claimed"])]
    more = [dict(o, systems=[]) for o in _merged([o for o in c["large"] if not o["on_pipe"]]) if not any(_one_symbol(o, s) for s in seen)]
    # a pipe that turns down is drawn as a circle with a gap: at a pipe's size it is told, a smaller one is an elbow of a run
    usual = _usual(sizes)
    part = [r for r in _merged([r for r in c["part_rings"] if _sized(r["r"], usual)]) if not _is_claimed(r, c["claimed"]) and not any(_one_symbol(r, s) for s in drawn + pipes)]
    other_at += part
    rings = drains + pipes + more
    got, why = _assign(c["labels"], rings, _others(c), _fits)
    unread += [_left(d, f"a {d['kind']} drawn without a round outline", kind=d["kind"]) for d in c["open_drains"]]
    for j, r in enumerate(rings):
        if j in got:
            symbols.append(_labelled(r, c["labels"][got[j]]))
        elif j < len(drains):
            symbols.append(_sym(r, r["kind"], r["system"], True, "layer"))
        elif j >= len(drains) + len(pipes):
            # a circle on a layer that is not said to be a pipe's: a pipe perhaps where the drawing has no pipe layer at all, or its layer's
            # name speaks of pipes
            if not c["pipe_layers"]:
                unproven.append(_left(r, UNPROVEN))
            elif _PIPE_WORDS.search(r["layer"]):
                other_at.append(r)
        elif sizes and not _sized(r["r"], sizes):
            if r["r"] > max(sizes):
                unread.append(_left(r, LARGER))
            else:
                other_at.append(r)
        elif not sizes:
            unread.append(_left(r, NOT_READ))
        elif not r["systems"]:
            unread.append(_left(r, "its layer does not say what kind of pipe it is"))
        else:
            s = r["systems"]
            symbols.append(dict(_sym(r, PIPE, s[0] if len(s) == 1 else None, None, "layer"), systems=s))
    return {"symbols": symbols, "unread": unread, "labels_alone": _alone(c, why), "other_round": (c.get("tanks") or 0) + len(other_at),
            "other_at": [_left(r, OTHER_ROUND) for r in other_at], "unproven": unproven, "tags": c["tags"],
            # those of `other_at` that are pipes drawn with a gap on a pipe layer, each with its place: the layer says what they carry
            "turned": [_sym(r, PIPE, sorted(r["systems"])[0] if len(r["systems"]) == 1 else None, None, "layer") for r in part],
            "tags_lost": c["tags_lost"], "read_from": "layers", "pen": None, "pen_from": None}


# ── the stored row ─────────────────────────────────────────────────────────

def row(base: Dict[str, Any], found: Dict[str, Any], place, k: float = 1.0) -> Dict[str, Any]:
    """ONE row per plumbing sheet and track. `base` is the sheet pair's own reference fields (lib.plan_stacks); `place` puts a point on the
    architect's page, or is None when the pair was refused or did not line up (`placement_refused` says which); `k` is what one point of this
    sheet is on that page (its own scale may be another), and a placed symbol's `r` is told at that size."""
    def at(s):
        if place is not None and k != 1.0 and s.get("r") is not None:
            s = dict(s, r=round(float(s["r"]) * k, 2))
        return dict(s, at_arch=None if place is None else [round(v, 2) for v in place(s["x"], s["y"])])
    return {**base, "record_type": RECORD_TYPE, "row_version": ROW_VERSION, **found,
            **{k: [at(s) for s in found.get(k) or ()] for k in ("symbols", "unread", "unproven", "other_at", *(["turned"] if "turned" in found else []))}}


__all__ = ["RECORD_TYPE", "LABELS", "norm", "printed_labels", "candidates", "name_symbols", "row", "VENT", "ROOF_DRAIN", "OVERFLOW", "FLOOR_DRAIN",
           "AREA_DRAIN", "DRAIN", "CLEANOUT", "SCUPPER", "LEADER", "PIPE"]
