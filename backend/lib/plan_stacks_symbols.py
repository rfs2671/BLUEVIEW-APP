"""PIPES AND DRAINS THAT NO ROUND TAG POINTS AT: vents through the roof, roof and overflow drains, floor and area drains.

lib.plan_stacks reads a pipe only where a round tag's arrow ends on it. A roof plan mostly has none: it prints "V.T.R.", "C.F.R.D",
"O.D" or "FD" beside a small circle. This module reads every closed round symbol of the plumbing drawing itself, names the ones the
drawing names, and COUNTS what is left, with places. Nothing here changes a "stack" or "pipe_segments" row: what is read is one new row
per plumbing sheet and track, record_type "pipe_symbols" (row()).

A SHEET WITH NO LAYER NAMES. The plumbing pen (ink and line width) is proven by the circles round tags do point at, on this sheet or on
the set's other sheets; where a set has none, by a symbol that carries its own printed name in the ink of the round tags. A symbol of that
pen is named by the label printed beside it: closed vocabulary, on a line of its own, the nearest symbol within REACH_HEIGHTS lettering
heights, one label for one symbol. A label two symbols could own names neither.

A SHEET WITH LAYERS. A closed circle on a pipe layer is a pipe of that layer's system. A round symbol on the plumbing drawing's own
drain layer (P-...-DRAN-..., DRAIN) is a drain, and the layer says roof or floor.

UNREAD is what stands in the plumbing pen, at the size of a pipe, and has no name: a place and a reason each. A round tag whose pipe was
not found is counted too. Circles of the same ink in another size or another line width (a thin vent, a valve, a meter, a fixture outlet)
are counted apart (`other_round`): the drawing does not say which of them is a pipe."""
from __future__ import annotations

import math
import re
from collections import defaultdict
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

RECORD_TYPE = "pipe_symbols"
ROW_VERSION = 1

VENT, ROOF_DRAIN, OVERFLOW, FLOOR_DRAIN, AREA_DRAIN, DRAIN = ("vent through the roof", "roof drain", "overflow drain", "floor drain",
                                                             "area drain", "drain")
CLEANOUT, SCUPPER, LEADER, PIPE = "cleanout", "scupper", "rain leader", "pipe"

#: printed name (dots, spaces and a trailing number dropped) -> (what it is, its system, does it pass through the floor it is drawn on)
LABELS: Dict[str, Tuple[str, Optional[str], Optional[bool]]] = {
    "VTR": (VENT, "vent", True), "VENTTHROUGHROOF": (VENT, "vent", True), "VENTTHRUROOF": (VENT, "vent", True),
    "RD": (ROOF_DRAIN, "storm", True), "CFRD": (ROOF_DRAIN, "storm", True), "ROOFDRAIN": (ROOF_DRAIN, "storm", True),
    "OD": (OVERFLOW, "storm", True), "ORD": (OVERFLOW, "storm", True), "OFD": (OVERFLOW, "storm", True), "OFRD": (OVERFLOW, "storm", True),
    "OVERFLOWDRAIN": (OVERFLOW, "storm", True),
    "AD": (AREA_DRAIN, "storm", True), "AREADRAIN": (AREA_DRAIN, "storm", True), "DD": (DRAIN, "storm", True), "DECKDRAIN": (DRAIN, "storm", True),
    "FD": (FLOOR_DRAIN, "drain", True), "FLOORDRAIN": (FLOOR_DRAIN, "drain", True), "FFD": (FLOOR_DRAIN, "drain", True),
    "HD": (DRAIN, "drain", True), "TD": (DRAIN, "drain", True), "DRAIN": (DRAIN, "drain", True),
    "RWL": (LEADER, "storm", None), "RWC": (LEADER, "storm", None), "RL": (LEADER, "storm", None),
    "CO": (CLEANOUT, None, False), "FCO": (CLEANOUT, None, False), "WCO": (CLEANOUT, None, False), "GCO": (CLEANOUT, None, False),
    "COTG": (CLEANOUT, None, False), "CLEANOUT": (CLEANOUT, None, False),
    "SCUPPER": (SCUPPER, "storm", False),
}
_SIZE = re.compile(r"^\(?(?:\d{1,2}(?:-?\d/\d)?|\d/\d)(?:[\"”“]|''|’’|IN\.?)?(?:[ØøΦ])?\)?$", re.I)
_INCH = re.compile(r"[\"”“]|''|’’|IN\.?$", re.I)
#: words that may stand in a label beside its name and add nothing to it
_FILLER = {"&", "AND", "UP", "DN", "DOWN", "DROP", "W/", "NEW", "THRU", "RISE", "DIA", "DIA.", "PROVIDE", "INSTALL", "PROPOSED",
           "TYP", "TYP.", "(TYP)", "(TYP.)", "TRAP", "PRIMER"}
#: a line that spells a name out ("FD  FLOOR DRAIN") explains it: a legend, not a place
_EXPLAINS = {"DRAIN", "VENT", "CLEANOUT", "CLEAN", "ROOF", "FLOOR", "OVERFLOW", "=", "-", "AREA"}

#: a label names a symbol whose rim is within this many of its own lettering heights
REACH_HEIGHTS = 2.0
#: two symbols whose distance to one label differs by less than this (points) are equally near: the label names neither
TIE_PT = 1.0
#: words of one line stand no further apart than this many lettering heights
WORD_GAP_HEIGHTS = 1.3
#: symbols are one size when their radii differ by no more than this
SAME_SIZE = 0.15
#: two pens are one pen when their widths differ by no more than this (points)
SAME_PEN_PT = 0.05
SAME_CENTRE_PT = 0.3
#: a round symbol that is no pipe by its size or its pen is worth a word when its radius is this part of a pipe symbol's: a dot is not
MAYBE_SIZE = (0.5, 1.5)
#: a pipe end drawn inside a tank's outline is at most this part of the outline's radius
PORT_SIZE = 0.25

DRAIN_LAYER = re.compile(r"^P[-_ ].*(DRAN|DRAIN|DRN)|^P[-_ ](FD|RD|AD)\b", re.I)
_LETTERING_LAYER = re.compile(r"TEXT|ANNO|NOTE|TAG|DIM|SYMB|LEGEND|IDEN", re.I)


def norm(text: Any) -> str:
    """A label's name without its dots, spaces and trailing number: "C.F.R.D" -> CFRD, "FD-1" -> FD."""
    t = re.sub(r"[^A-Z0-9]", "", re.sub(r"[-#]?\s*\d+$", "", str(text or "").upper().strip().strip("()")))
    return t if re.fullmatch(r"[A-Z]+", t) else ""


# ── the printed labels ─────────────────────────────────────────────────────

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
    for w in rows:
        if id(w) in used:
            continue
        t = str(w[5][0]).upper().strip()
        n = norm(t)
        two = n in ("ROOF", "FLOOR", "AREA", "OVERFLOW", "DECK", "VENT", "CLEAN")
        if n not in LABELS and not two:
            continue
        line = beside(w)
        words = [str(g[5][0]).upper().strip() for g in line]
        names = [i for i, x in enumerate(words) if norm(x) in LABELS]
        # two labels on one line, each with its own symbol between them: each keeps the size printed before it
        if len(names) > 1 and not two:
            i = next(j for j, g in enumerate(line) if g is w)
            lo = max((j for j in names if j < i), default=-1) + 1
            line, words = line[lo:i + 1], words[lo:i + 1]
        spelled = "".join(re.sub(r"[^A-Z]", "", x) for x in words if not _SIZE.fullmatch(x) and x not in _FILLER)
        if two:
            if spelled not in LABELS:
                continue
            n = spelled
        elif spelled not in (n, re.sub(r"[^A-Z]", "", t)):
            continue                                        # a sentence, or a legend line
        size = next((x for x in words if _SIZE.fullmatch(x) and _INCH.search(x)), None)
        used.update(id(g) for g in line)
        kind, system, through = LABELS[n]
        out.append({"text": " ".join(str(g[5][0]).strip() for g in line), "name": n, "kind": kind, "system": system, "through": through,
                    "size": size, "box": (min(g[5][1] for g in line), min(g[5][2] for g in line), max(g[5][3] for g in line),
                                          max(g[5][4] for g in line)),
                    "h": w[3] - w[2]})
    return [x for x in out if not _explained(x, rows)]


def _explained(lab, rows) -> bool:
    """A legend: the letters are followed on their line, at a tab's distance, by the words they stand for."""
    if len(lab["name"]) > 5:
        return False
    x0, y0, x1, y1 = lab["box"]
    h, mid = lab["h"], (y0 + y1) / 2
    right = sorted((r for r in rows if not r[4] and abs((r[2] + r[3]) / 2 - mid) <= 0.6 * h and x1 < r[0] <= x1 + 12 * h), key=lambda r: r[0])
    return bool(right) and str(right[0][5][0]).upper().strip(".") in _EXPLAINS


def _pointers(sheet, lab: dict) -> List[Dict[str, Any]]:
    """[{tip, dir, arrow_len}]: the pointer lines that leave the label and end on an arrowhead (lib.plan_stacks.arrowhead_at, the rule a round
    tag's leader ends by). Ink of one colour only; a line that branches more than the leader rule allows points nowhere."""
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
    hit = by_the_text(seg[:, 0], seg[:, 1]) | by_the_text(seg[:, 2], seg[:, 3])
    out, spent = [], 0
    for i in np.nonzero(hit)[0].tolist():
        p, q, layer = sheet.segs[i]
        if i in sheet.arrow_segs:
            continue
        for a, b in ((p, q), (q, p)):
            if not bool(by_the_text(a[0], a[1])) or bool(by_the_text(b[0], b[1])):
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
                if on:
                    walk += [(path + [f], used | {j}) for j, f in on]
                    continue
                arrow = PS.arrowhead_at(sheet, e, layer)
                if arrow and not any(PS._near(arrow["tip"], o["tip"]) for o in out):
                    out.append({"tip": arrow["tip"], "dir": arrow["dir"], "arrow_len": arrow["length"]})
    return out


def _pointed_at(pointer: dict, rings: Sequence[dict]) -> Optional[int]:
    """The one ring the arrow ends on or enters within its own length; None for none, or for two it could mean."""
    from lib import plan_stacks as PS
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


def _round_all_round(d: dict, c: Sequence[float]) -> bool:
    items = d.get("items") or ()
    if any(it[0] != "l" for it in items):
        return True
    for it in items:
        a, b = (math.atan2(p[1] - c[1], p[0] - c[0]) for p in (it[1], it[2]))
        turn = abs(b - a) % (2 * math.pi)
        if min(turn, 2 * math.pi - turn) > MAX_SIDE_RAD:
            return False
    return True


def candidates(page, sheet, tags: Sequence[dict]) -> Dict[str, Any]:
    """What one plumbing sheet offers, before the set has said what its plumbing pen is (name_symbols)."""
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
           "tag_inks": sorted({t["layer"] for t in tags}), "rings": [], "labels": [], "drains": [], "open_drains": []}
    if sheet.layerless:
        try:
            boxes = [b for b in page.directed_word_boxes if b[1] < sheet.edge]
        except Exception:                                   # no text layer
            boxes = []
        mids = defaultdict(list)
        for b in boxes:
            x, y = (b[1] + b[3]) / 2, (b[2] + b[4]) / 2
            mids[(int(x // 20), int(y // 20))].append((x, y))

        def lettered(c):                                    # a circle with lettering in it is a note's or a tag's balloon
            gx, gy = int(c["x"] // 20), int(c["y"] // 20)
            return any(math.hypot(x - c["x"], y - c["y"]) < c["r"] for i in (-1, 0, 1) for j in (-1, 0, 1) for x, y in mids.get((gx + i, gy + j), ()))
        out["rings"] = [{"x": c["x"], "y": c["y"], "r": c["r"], "ink": c["layer"], "w": c.get("width")} for c in sheet.symbols
                        if not lettered(c) and _round_all_round(page.drawings[c["pid"]], (c["x"], c["y"]))]
        out["labels"] = printed_labels(boxes)
        for lb in out["labels"]:
            lb["pointers"] = _pointers(sheet, lb)
        return out
    out["rings"] = [{"x": c["x"], "y": c["y"], "r": c["r"], "systems": [c["system"]] if c["system"] else [], "layer": c["layer"]}
                    for c in sheet.pipes if c["closed"]]
    out["drains"], out["open_drains"], out["tanks"] = _layer_drains(page, sheet)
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


def _sized(r, sizes) -> bool:
    return any(abs(r - s) <= SAME_SIZE * s for s in sizes)


def _maybe(r, sizes) -> bool:
    return bool(sizes) and MAYBE_SIZE[0] * min(sizes) <= r <= MAYBE_SIZE[1] * max(sizes)


def _assign(labels: Sequence[dict], rings: Sequence[dict]) -> Tuple[Dict[int, int], Dict[int, str]]:
    """({ring: label}, {label: why it names none}). A label with a pointer line names what its arrow ends on. Any other names the nearest
    symbol, nearest pair first, one label for one symbol. A label that two symbols could own names neither, unless the other
    symbol is named by a label of its own."""
    near: Dict[int, List[Tuple[float, int]]] = {}
    why: Dict[int, str] = {}
    taken: Dict[int, int] = {}
    for i, lb in enumerate(labels):
        if lb.get("pointers"):
            ends = [_pointed_at(p, rings) for p in lb["pointers"]]
            taken.update({j: i for j in ends if j is not None and j not in taken})
            if None in ends:
                why[i] = "its pointer line ends on no pipe or drain symbol"
            continue
        near[i] = sorted((g, j) for j, c in enumerate(rings) for g in [_gap(lb["box"], c["x"], c["y"], c["r"])] if g <= REACH_HEIGHTS * lb["h"])
    todo = set(near)
    while todo:
        free = {i: [(g, j) for g, j in near[i] if j not in taken] for i in todo}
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
        why[i] = "two symbols stand equally near the label" if near[i] else "no pipe or drain symbol was found beside the label"
    return {j: i for j, i in taken.items() if i >= 0}, why


def name_symbols(cands: Dict[Any, Dict[str, Any]]) -> Dict[Any, Dict[str, Any]]:
    """{sheet: {"symbols", "unread", "labels_alone", "other_round", "tags", "tags_lost", "pen"}} for the plans of one set."""
    flat = [c for c in cands.values() if c["layerless"]]
    set_pens = {(l, float(w or 0.0)) for c in flat for _x, _y, _r, w, l in c["claimed"] if l}
    set_sizes = [r for c in flat for _x, _y, r, _w, l in c["claimed"] if l]
    tag_inks = {i for c in flat for i in c["tag_inks"]}
    pen_from = "the pipes that round tags point at"
    if not set_pens:
        # no tag's pipe was found in the whole set: a symbol that carries its own name shows the pen, in the ink of the round tags
        for c in flat:
            rings = [r for r in _merged_rings(c) if not tag_inks or r["ink"] in tag_inks]
            for j in _assign(c["labels"], rings)[0]:
                set_pens.add(_pen(rings[j]))
                set_sizes.append(rings[j]["r"])
        pen_from = "the symbols that carry a printed name"
    layered_sizes = [r for c in cands.values() if not c["layerless"] for _x, _y, r, _w, _l in c["claimed"]]
    return {k: (_name_flat(c, set_pens, set_sizes, pen_from) if c["layerless"] else _name_layered(c, layered_sizes)) for k, c in cands.items()}


def _merged_rings(c, pens=None) -> List[dict]:
    rings = [r for r in c["rings"] if pens is None or _of_pen(r, pens)]
    return _merged(rings)


def _is_claimed(c, claimed) -> bool:
    return any(math.hypot(x - c["x"], y - c["y"]) <= max(SAME_CENTRE_PT, 0.5 * min(r, c["r"])) for x, y, r, _w, _l in claimed)


def _sym(c, kind, system, through, how, label=None, size=None) -> Dict[str, Any]:
    return {"x": round(c["x"], 2), "y": round(c["y"], 2), "r": round(c["r"], 2), "kind": kind, "system": system, "through": through,
            "how": how, "label": label, "size": size}


def _left(c, why, **more) -> Dict[str, Any]:
    return dict({"x": round(c["x"], 2), "y": round(c["y"], 2), "r": round(c["r"], 2), "why": why}, **more)


def _name_flat(c, pens, sizes, pen_from) -> Dict[str, Any]:
    rings = [r for r in _merged_rings(c, pens) if not _is_claimed(r, c["claimed"])]
    got, why = _assign(c["labels"], rings)
    symbols = [_sym(rings[j], c["labels"][i]["kind"], c["labels"][i]["system"], c["labels"][i]["through"], "label",
                    c["labels"][i]["text"], c["labels"][i]["size"]) for j, i in sorted(got.items())]
    named = set(got)
    sizes = list(sizes) + [rings[j]["r"] for j in named]
    unread, other = [], 0
    for j, r in enumerate(rings):
        if j in named:
            continue
        if _sized(r["r"], sizes):
            unread.append(_left(r, "no printed name and no round tag"))
        elif _maybe(r["r"], sizes):
            other += 1
    inks, read = {i for i, _w in pens}, [(r["x"], r["y"], r["r"], None, None) for r in rings] + list(c["claimed"])
    other += sum(1 for r in _merged([r for r in c["rings"] if r["ink"] in inks and not _of_pen(r, pens)])
                 if _maybe(r["r"], sizes) and not any(math.hypot(x - r["x"], y - r["y"]) <= max(q, r["r"]) for x, y, q, _w, _l in read))
    alone = [{"text": c["labels"][i]["text"], "x": round((c["labels"][i]["box"][0] + c["labels"][i]["box"][2]) / 2, 2),
              "y": round((c["labels"][i]["box"][1] + c["labels"][i]["box"][3]) / 2, 2), "why": w} for i, w in sorted(why.items())]
    return {"symbols": symbols, "unread": unread, "labels_alone": alone, "other_round": other, "tags": c["tags"], "tags_lost": c["tags_lost"],
            "read_from": "ink", "pen": [[i, w] for i, w in sorted(pens)], "pen_from": pen_from if pens else None}


def _name_layered(c, sizes) -> Dict[str, Any]:
    symbols, unread, other = [], [], c.get("tanks") or 0
    drains = c["drains"]
    symbols += [_sym(d, d["kind"], d["system"], True, "layer") for d in drains]
    unread += [_left(d, f"a {d['kind']} drawing without a round outline", kind=d["kind"]) for d in c["open_drains"]]
    for r in _merged(c["rings"]):
        if _is_claimed(r, c["claimed"]) or any(math.hypot(d["x"] - r["x"], d["y"] - r["y"]) <= max(d["r"], r["r"]) for d in drains):
            continue
        if not _sized(r["r"], sizes):
            other += 1 if _maybe(r["r"], sizes) else 0
        elif len(r["systems"]) == 0:
            unread.append(_left(r, "its layer does not say what kind of pipe it is"))
        else:
            s = sorted(r["systems"])
            symbols.append(dict(_sym(r, PIPE, s[0] if len(s) == 1 else None, None, "layer"), systems=s))
    return {"symbols": symbols, "unread": unread, "labels_alone": [], "other_round": other, "tags": c["tags"], "tags_lost": c["tags_lost"],
            "read_from": "layers", "pen": None, "pen_from": None}


# ── the stored row ─────────────────────────────────────────────────────────

def row(base: Dict[str, Any], found: Dict[str, Any], place) -> Dict[str, Any]:
    """ONE row per plumbing sheet and track. `base` is the sheet pair's own reference fields (lib.plan_stacks); `place` puts a point on the
    architect's page, or is None when the pair was refused or did not line up (`placement_refused` says which)."""
    def at(s):
        return dict(s, at_arch=None if place is None else [round(v, 2) for v in place(s["x"], s["y"])])
    return {**base, "record_type": RECORD_TYPE, "row_version": ROW_VERSION, **found,
            "symbols": [at(s) for s in found["symbols"]], "unread": [at(s) for s in found["unread"]]}


__all__ = ["RECORD_TYPE", "LABELS", "norm", "printed_labels", "candidates", "name_symbols", "row", "VENT", "ROOF_DRAIN", "OVERFLOW", "FLOOR_DRAIN",
           "AREA_DRAIN", "DRAIN", "CLEANOUT", "SCUPPER", "LEADER", "PIPE"]
