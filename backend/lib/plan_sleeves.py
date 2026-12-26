"""SLEEVE SHEETS: where an engineer's coordination drawing says every floor sleeve and duct opening goes.

A set can carry one sheet per floor titled "<n> FLOOR SLEEVES" (Baily: a file named
"Sleeves (EOR approved)", 7 sheets, floors 2 to 7 and roof). Each sheet redraws the floor plan and
puts a symbol at every place a pipe or a duct goes through the slab:

  * a ROUND sleeve: a small ring in the colour of its system, with its printed size at the centre
  * an OPENING: a rectangle (a duct opening, or an electrical line) with its printed size beside it,
    for example 12"x14"
  * a LEGEND in the title block: a colour swatch beside each system name (VENT, SANITARY, SPRINKLER,
    DCW, DHW, DHWR, GAS, STORM, CD DRAIN, DUCT OPENINGS, REF. LINES, ELEC. LINES)

WHAT THIS MODULE SAYS, AND WHAT IT NEVER SAYS

  * the system of a sleeve is the SHEET'S OWN LEGEND: the colour of its ring against the swatches. A
    colour the legend gives to two names (black is VENT and DUCT OPENINGS, red is SPRINKLER and ELEC.
    LINES) is told apart by SHAPE (a ring is a pipe, a rectangle is an opening). A ring whose colour is
    in the legend more than once, or not at all, has `system` None and a note - never a guess
  * the printed size is the number the sheet prints. Its unit is NOT printed on a ring (a bare "4"); it is
    read as inches and said to be assumed. The DRAWN symbol is smaller than the printed size on
    Baily (a "4" ring is drawn 2.9 in across at 1/4"=1'-0"), so the drawn radius is a SYMBOL: no overlap
    is claimed from it (plan_clash reads `size_confirmed` False)
  * the floor is the title's (title_levels). A sheet whose title names no floor is refused, never placed
  * the position is registered to the architectural plan of that floor by the one shared offset rule
    (plan_sheet.register_offset), after the sheet's own printed scale is brought to the plan's (Baily: the
    sleeve sheets are 1/4"=1'-0", the plans 3/16"=1'-0")
  * the file name is NEVER used, and nothing here says the engineer approved anything. A file named
    "EOR approved" is only that: a file name. Its title block carries a revision date; the dates of the
    structural sheets are compared in the report, not assumed

Pure but for the page it is handed: no database, no network.
"""
from __future__ import annotations

import logging
import math
import re
from collections import defaultdict
from typing import Any, Callable, Dict, Iterable, List, NamedTuple, Optional, Sequence, Tuple

logger = logging.getLogger(__name__)

#: the stored rows' shape; bump when a row's meaning changes
EMIT_VERSION = 1
RECORD_SLEEVE = "sleeve"
RECORD_SHEET = "sleeve_sheet"

SLEEVE_TITLE = re.compile(r"\bSLEEVES?\b", re.I)

#: the legend names a sleeve sheet prints, each as the words it is made of
LEGEND_NAMES: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("vent", ("VENT",)), ("sanitary", ("SANITARY",)), ("sprinkler", ("SPRINKLER",)),
    ("dcw", ("DCW",)), ("dhw", ("DHW",)), ("dhwr", ("DHWR",)), ("gas", ("GAS",)),
    ("storm", ("STORM",)), ("cd drain", ("CD", "DRAIN")),
    ("duct openings", ("DUCT", "OPENINGS")), ("ref. lines", ("REF.", "LINES")),
    ("elec. lines", ("ELEC.", "LINES")),
)
ROUND_SYSTEMS = ("vent", "sanitary", "sprinkler", "dcw", "dhw", "dhwr", "gas", "storm", "cd drain")
OPENING_SYSTEMS = ("duct openings", "elec. lines")
#: a sheet is a sleeve sheet by its content when its legend names at least this many of the systems
MIN_LEGEND_SYSTEMS = 4

#: a ring is 4 curves, nearly square across, and a hole for a pipe is between these sizes in the building (in): what it measures on paper
#: goes with the scale the sheet is drawn at (`symbol_limits`)
RING_MIN_IN, RING_MAX_IN = 1.25, 20.0
#: a rectangle symbol is between these sides (in)
RECT_MIN_IN, RECT_MAX_IN = 4.0, 60.0
#: with no scale known a ring from this size up is read (pt); a smaller one is left out by name
RING_UNKNOWN_PT = 2.5
#: a box in the colour of a pipe system is that pipe's hole up to this side (in); a larger one is left out by name
PIPE_BOX_MAX_IN = 24.0
#: under this a mark is a dot of the pen, over it no symbol (pt)
INK_MIN_PT, INK_MAX_PT = 0.6, 120.0
#: two drawn outlines with centres this close are ONE symbol drawn twice (the sheet doubles every outline)
DUP_PT = 0.6
#: a legend swatch: a filled rectangle at least this wide, left of its name within these distances
SWATCH_MIN_W_PT, SWATCH_REACH_PT, SWATCH_DY_PT = 12.0, 140.0, 12.0
#: a colour matches a swatch within this on every channel
COLOUR_TOL = 24

#: LAST-RESORT CACHE, never the primary path. A size printed in a glyph the text layer cannot name is read from the font's own
#: tables (lib.plan_glyph_text, in the page reader; never from a glyph's shape). Only when that has failed and the text still reads
#: "(cid:N)", this table (the glyph ids of ONE font on one set: "1", "0", "8", the inch mark and the x) is tried, and its answer is
#: used ONLY when the drawn box confirms it (`legacy_size`): glyph ids mean different characters in every font.
_CID = {"631": "1", "630": "0", "638": "8", "661": '"', "245": "x"}
_CID_RE = re.compile(r"\(cid:(\d+)\)")

NOT_UNIT = ("the unit is not printed on a round sleeve: read as inches, and shown to be inches only when the "
            "ring is drawn at that size at the plan's scale")


def _decode(text: str) -> Tuple[str, bool]:
    """(text with the known glyph ids replaced, complete?)."""
    ok = True

    def rep(m):
        nonlocal ok
        ch = _CID.get(m.group(1))
        if ch is None:
            ok = False
            return "?"
        return ch
    return _CID_RE.sub(rep, text), ok


_OPENING_SIZE = re.compile(r'^(\d{1,3})"?\s*[xX]\s*(\d{1,3})"?$')
_ROUND_SIZE = re.compile(r"^\d{1,2}$")


def parse_opening_size(text: str) -> Optional[Tuple[int, int]]:
    """12"x14" -> (12, 14); None when it is not a complete size (a glyph still reading "(cid:N)" is not read here)."""
    t = str(text or "").strip()
    if "(cid:" in t:
        return None
    m = _OPENING_SIZE.match(t.replace(" ", ""))
    return (int(m.group(1)), int(m.group(2))) if m else None


def legacy_size(text: str) -> Optional[Tuple[int, int]]:
    """The size the cached glyph table reads from a text that still reads "(cid:N)"; None when the table does not know every glyph.
    Never used without the drawn box confirming it."""
    t, ok = _decode(str(text or "").strip())
    if not ok:
        return None
    m = _OPENING_SIZE.match(t.replace(" ", ""))
    return (int(m.group(1)), int(m.group(2))) if m else None


def parse_round_size(text: str) -> Optional[int]:
    t = str(text or "").strip()
    return int(t) if _ROUND_SIZE.match(t) and 1 <= int(t) <= 36 else None


# ══════════════════════════════════════════════════════════════════════════
# 1. Is this page a sleeve sheet?  By title and by content, never by file name
# ══════════════════════════════════════════════════════════════════════════

def _rgb(c) -> Optional[Tuple[int, int, int]]:
    try:
        return int(round(c[0])), int(round(c[1])), int(round(c[2]))
    except (TypeError, ValueError, IndexError):
        return None


def _close(a, b, tol: int = COLOUR_TOL) -> bool:
    return a is not None and b is not None and all(abs(x - y) <= tol for x, y in zip(a, b))


def read_legend(words: Sequence[tuple], drawings: Sequence[dict]) -> Dict[str, Any]:
    """{"entries": {name: (r, g, b)}, "missing": [names with no swatch]}: each legend name the page prints,
    with the colour of the filled swatch beside it (left, same line)."""
    entries: Dict[str, Tuple[int, int, int]] = {}
    missing: List[str] = []
    used: List[tuple] = []
    ws = [(str(t), float(x), float(y)) for t, x, y in words]
    swatches = [d for d in drawings if d.get("filled")
                and (d["rect"][2] - d["rect"][0]) >= SWATCH_MIN_W_PT
                and (d["rect"][3] - d["rect"][1]) >= 6.0
                and (d["rect"][2] - d["rect"][0]) <= 90.0 and (d["rect"][3] - d["rect"][1]) <= 40.0]
    for name, parts in LEGEND_NAMES:
        found = None
        for t, x, y in ws:
            if t.upper() != parts[0]:
                continue
            if len(parts) == 2 and not any(
                    t2.upper() == parts[1] and abs(y2 - y) <= 4.0 and 0 < x2 - x < 90.0 for t2, x2, y2 in ws):
                continue
            found = (x, y)
            break
        if found is None:
            continue
        x, y = found
        near = [d for d in swatches
                if abs((d["rect"][1] + d["rect"][3]) / 2 - y) <= SWATCH_DY_PT
                and d["rect"][2] <= x + 2.0 and d["rect"][0] >= x - SWATCH_REACH_PT]
        near.sort(key=lambda d: x - d["rect"][2])
        col = _rgb(near[0].get("colour")) if near else None
        if col is None:
            missing.append(name)
        else:
            entries[name] = col
            used.append(near[0]["rect"])
    return {"entries": entries, "missing": missing, "swatches": used}


def is_sleeve_sheet(title: Optional[str], words: Sequence[tuple], drawings: Sequence[dict] = ()) -> Tuple[bool, str]:
    """(True, "") when the page is a sleeve sheet: its title names sleeves AND its own legend names at least
    MIN_LEGEND_SYSTEMS systems, each with a swatch. Otherwise (False, why not). Content and title only."""
    if not SLEEVE_TITLE.search(str(title or "")):
        return False, "the title does not name sleeves"
    leg = read_legend(words, drawings)
    if len(leg["entries"]) < MIN_LEGEND_SYSTEMS:
        return False, (f"the sheet is titled for sleeves but its legend gives colours to only "
                       f"{len(leg['entries'])} systems (need {MIN_LEGEND_SYSTEMS})")
    return True, ""


def title_of_page(words_boxes: Sequence[tuple]) -> Optional[str]:
    """The printed title line that names sleeves, from the page's text lines ("3RD FLOOR SLEEVES"), or None.
    `words_boxes` are PlanPage.directed_word_boxes."""
    from lib.plan_scale import text_lines
    best = None
    for L in text_lines(list(words_boxes)):
        if SLEEVE_TITLE.search(L["text"]) and len(L["text"]) <= 60:
            if best is None or L["bbox"][1] > best["bbox"][1]:
                best = L
    return best["text"] if best else None


def printed_floor_title(words_boxes: Sequence[tuple]) -> Optional[str]:
    """The sheet's own title naming its floor. A title block often sets it on two lines ("5TH FLOOR" over "SLEEVES"): a
    sleeve line that names no floor is read with the line directly above it. None when no floor is printed there."""
    from lib.plan_scale import text_lines
    lines = text_lines(list(words_boxes))
    found = set()
    for L in lines:
        if not SLEEVE_TITLE.search(L["text"]) or len(L["text"]) > 60:
            continue
        if floors_of_title(L["text"]):
            found.add(L["text"])
            continue
        x0, y0, x1, y1 = L["bbox"]
        for A in lines:
            ax0, _ay0, ax1, ay1 = A["bbox"]
            if 0 <= y0 - ay1 <= (y1 - y0) and ax0 < x1 and ax1 > x0 and floors_of_title(f"{A['text']} {L['text']}"):
                found.add(f"{A['text']} {L['text']}")
    named = {tuple(floors_of_title(t)) for t in found}
    return sorted(found)[0] if len(named) == 1 else None


def floors_of_title(title: Optional[str]) -> List[str]:
    """The floors a title names: "3RD FLOOR SLEEVES" -> ["3"], "ROOF FLOOR SLEEVES" -> ["roof"],
    "5TH-7TH FLOOR" -> ["5", "6", "7"]."""
    from lib import plan_sheet_kind as K
    return K.floor_keys(title)


# ══════════════════════════════════════════════════════════════════════════
# 2. Reading one sheet
# ══════════════════════════════════════════════════════════════════════════

def _bbox_wh(d: dict) -> Tuple[float, float]:
    r = d["rect"]
    return r[2] - r[0], r[3] - r[1]


def _centre(d: dict) -> Tuple[float, float]:
    r = d["rect"]
    return (r[0] + r[2]) / 2, (r[1] + r[3]) / 2


class Limits(NamedTuple):
    ring: Tuple[float, float]
    rect: Tuple[float, float]
    known: bool


def symbol_limits(scales: Sequence[Optional[float]]) -> Limits:
    """The sizes on paper (pt) a hole symbol may have, from the scales (pt per real inch) the sheet may be drawn at: its printed note, and
    what its own rings measure against the sizes printed in them. Two that differ (a note left from another print) leave room for both."""
    v = [s for s in scales if s]
    lo, hi = (min(v), max(v)) if v else (PLAN_PPI[0], PLAN_PPI[1])
    return Limits((max(RING_MIN_IN * lo, INK_MIN_PT) if v else RING_UNKNOWN_PT, RING_MAX_IN * hi), (RECT_MIN_IN * lo, RECT_MAX_IN * hi), bool(v))


#: 1/8" and 1/4" to the foot, in paper points per real inch: the scales a floor plan is drawn at
PLAN_PPI = (0.75, 1.5)


def _round_shape(d: dict) -> bool:
    """A closed round outline of any size and any number of curves."""
    it = d.get("items") or []
    w, h = _bbox_wh(d)
    return (len(it) >= 2 and sum(i[0] == "c" for i in it) >= max(2, 0.7 * len(it)) and INK_MIN_PT <= max(w, h) <= INK_MAX_PT and abs(w - h) <= 0.25 * max(w, h))


def _is_ring(d: dict, limits: Limits) -> bool:
    it = d.get("items") or []
    if d.get("filled") or len(it) != 4 or any(i[0] != "c" for i in it):
        return False
    w, h = _bbox_wh(d)
    return limits.ring[0] <= w <= limits.ring[1] and abs(w - h) <= 0.15 * max(w, h)


def _rect_corners(d: dict, limits: Limits) -> Optional[List[Tuple[float, float]]]:
    """The four corners of a symbol drawn as one closed chain of 4 lines meeting at right angles with
    opposite sides equal (a rectangle, turned however the plan turns it), else None."""
    it = d.get("items") or []
    if d.get("filled") or len(it) != 4 or any(i[0] != "l" for i in it):
        return None
    for k in range(4):                                   # a closed chain: each line starts where the last ended
        a_, b_ = it[k][2], it[(k + 1) % 4][1]
        if math.hypot(a_[0] - b_[0], a_[1] - b_[1]) > 0.2:
            return None
    vec = [(i[2][0] - i[1][0], i[2][1] - i[1][1]) for i in it]
    sides = [math.hypot(*v) for v in vec]
    if min(sides) < limits.rect[0] or max(sides) > limits.rect[1]:
        return None
    if abs(sides[0] - sides[2]) > 0.06 * max(sides[0], sides[2]) or abs(sides[1] - sides[3]) > 0.06 * max(sides[1], sides[3]):
        return None
    for k in range(4):
        u, v = vec[k], vec[(k + 1) % 4]
        if abs(u[0] * v[0] + u[1] * v[1]) / (sides[k] * sides[(k + 1) % 4]) > 0.06:
            return None
    return [(i[1][0], i[1][1]) for i in it]


def _closed_shape(d: dict) -> bool:
    """A closed outline of straight lines, filled or not (a filled one of three sides is an arrow's head)."""
    it = d.get("items") or []
    if len(it) < (4 if d.get("filled") else 3) or any(i[0] != "l" for i in it):
        return False
    return all(math.hypot(it[k][2][0] - it[(k + 1) % len(it)][1][0], it[k][2][1] - it[(k + 1) % len(it)][1][1]) <= 0.3 for k in range(len(it)))


def _neutral(col) -> bool:
    """Black, grey or white: the pen of the whole drawing, so a plain box in it says nothing."""
    return max(col) - min(col) <= 30


def _dedupe(items: List[dict]) -> List[dict]:
    """One symbol per place: the sheet draws every outline twice a hair apart."""
    out: List[dict] = []
    for it in sorted(items, key=lambda s: (round(s["x"], 1), round(s["y"], 1))):
        if any(abs(o["x"] - it["x"]) <= DUP_PT and abs(o["y"] - it["y"]) <= DUP_PT
               and o["kind"] == it["kind"] for o in out[-6:]):
            continue
        out.append(it)
    return out


def _system_for(kind: str, col, legend: Dict[str, Tuple[int, int, int]]) -> Tuple[Optional[str], Optional[str]]:
    """(system, note): the legend name whose swatch colour is this symbol's, among the names of its shape. A box ("box") may be for any of them."""
    names = {"round": ROUND_SYSTEMS, "opening": OPENING_SYSTEMS}.get(kind) or tuple(n for n, _p in LEGEND_NAMES)
    hits = [n for n in names if n in legend and _close(col, legend[n])]
    if len(hits) == 1:
        return hits[0], None
    if not hits:
        return None, "the colour is not in this sheet's legend for this kind of symbol"
    return None, "the legend gives this colour to " + " and ".join(hits)


def read_sheet(page) -> Dict[str, Any]:
    """Every round sleeve and opening on one sheet, in the SHEET's display points (nothing registered yet):
    {"legend", "sleeves": [...], "skipped": {...}, "refused"}.

    A round sleeve is an unfilled ring of 4 curves in a legend colour. Its printed size is the number at its
    centre; a ring with none readable (two sizes printed on one another) is still a sleeve at its place, with
    `printed_size_in` None, and is counted. An opening is an unfilled rectangle (turned as the plan is) of 4
    lines at right angles in a legend colour with printed text inside it; one with none is not read and is
    counted in `skipped`.

    A BOX IN THE COLOUR OF A PIPE SYSTEM is that pipe's hole drawn square (a block-out): "round" as the pipe holes are, with its corners.

    LEFT OUT, NEVER SILENT: any closed outline in a colour of the legend that is not read as a hole (its size is no pipe hole's at the
    sheet's scale, it is not drawn as a ring or a plain box, it prints words, no size is printed in a box for a duct, or the scale is not known
    and it is small) is in "left_out" with its place and the reason."""
    note = page_scale(page)[0] if hasattr(page, "directed_word_boxes") else None
    limits = symbol_limits([note])
    read = _read_at(page, limits)
    drawn = symbol_scale(read).get("pt_per_in")
    if drawn and (not note or abs(drawn - note) > 0.06 * note):      # the rings themselves say another scale than the note
        limits = symbol_limits([note, drawn])
        read = _read_at(page, limits)
    return dict(read, limits=limits)


def _read_at(page, limits: Limits) -> Dict[str, Any]:
    drawings = page.drawings
    words = list(page.words)
    legend = read_legend(words, drawings)
    ent = legend["entries"]
    skipped = {"rings_without_readable_size": 0, "rectangles_without_printed_size": 0,
               "outlines_drawn_twice_merged": 0}
    if len(ent) < MIN_LEGEND_SYSTEMS:
        return {"legend": legend, "sleeves": [], "skipped": skipped, "left_out": [], "refused":
                "the sheet's legend does not give colours to enough systems to read a sleeve's system"}
    ring_colours = [c for n, c in ent.items() if n in ROUND_SYSTEMS]
    open_colours = [c for n, c in ent.items() if n in OPENING_SYSTEMS]
    swatches = {tuple(r) for r in legend["swatches"]}
    wl = [(str(t), float(x), float(y)) for t, x, y in words]
    raw_rings: List[dict] = []
    raw_rects: List[dict] = []
    raw_boxes: List[dict] = []
    odd: List[dict] = []
    ppi_lo, ppi_hi = limits.rect[0] / RECT_MIN_IN, limits.rect[1] / RECT_MAX_IN
    box_limits = limits._replace(rect=(limits.ring[0], PIPE_BOX_MAX_IN * ppi_hi))

    def aside(d, col, why):
        cx, cy = _centre(d)
        odd.append({"kind": "box", "x": cx, "y": cy, "r": max(_bbox_wh(d)) / 2, "system": _system_for("box", col, ent)[0], "filled": bool(d.get("filled")), "why": why})
    for d in drawings:
        col = _rgb(d.get("colour"))
        if col is None:
            continue
        if _is_ring(d, limits) and any(_close(col, c) for c in ring_colours):
            cx, cy = _centre(d)
            raw_rings.append({"kind": "round", "x": cx, "y": cy, "r": _bbox_wh(d)[0] / 2,
                              "layer": d.get("layer") or "", "colour": col})
        elif _round_shape(d) and any(_close(col, c) for c in ring_colours):
            cx, cy = _centre(d)
            w = max(_bbox_wh(d))
            odd.append({"kind": "round", "x": cx, "y": cy, "r": w / 2, "system": _system_for("round", col, ent)[0], "filled": bool(d.get("filled")),
                        "why": ("small, and the scale of the sheet is not known" if not limits.known and w < limits.ring[0]
                                else "too small to be a pipe hole" if w < limits.ring[0] else "too large to be a pipe hole" if w > limits.ring[1]
                                else "not drawn as a plain ring")})
        elif any(_close(col, c) for c in ent.values()):
            pipe, duct = any(_close(col, c) for c in ring_colours), any(_close(col, c) for c in open_colours)
            cs = _rect_corners(d, limits if duct else box_limits) if pipe or duct else None
            if cs and pipe and not duct:
                xs, ys = [c[0] for c in cs], [c[1] for c in cs]
                raw_boxes.append({"kind": "round", "x": sum(xs) / 4, "y": sum(ys) / 4, "w": math.hypot(cs[1][0] - cs[0][0], cs[1][1] - cs[0][1]),
                                  "h": math.hypot(cs[2][0] - cs[1][0], cs[2][1] - cs[1][1]), "corners": cs, "layer": d.get("layer") or "", "colour": col})
            elif cs:
                cx = sum(c[0] for c in cs) / 4
                cy = sum(c[1] for c in cs) / 4
                w = math.hypot(cs[1][0] - cs[0][0], cs[1][1] - cs[0][1])
                h = math.hypot(cs[2][0] - cs[1][0], cs[2][1] - cs[1][1])
                raw_rects.append({"kind": "opening", "x": cx, "y": cy, "w": w, "h": h, "corners": cs,
                                  "layer": d.get("layer") or "", "colour": col})
            elif _closed_shape(d) and not _neutral(col) and tuple(d["rect"]) not in swatches:
                lo, hi = sorted(_bbox_wh(d))
                if lo >= RECT_MIN_IN * ppi_lo and hi <= INK_MAX_PT:       # smaller is a letter or an arrow, larger no symbol
                    aside(d, col, "a filled box or shape, not an outline" if d.get("filled") else "too large to be a pipe hole" if pipe and hi > PIPE_BOX_MAX_IN * ppi_hi
                          else "an outline that is no plain box or ring")
    # the sheet draws every outline twice a hair apart: keep the larger of a pair
    raw_rings.sort(key=lambda s: -s["r"])
    rings = _dedupe(raw_rings)
    boxes = []
    for b in _dedupe(sorted(raw_boxes, key=lambda b: -b["w"] * b["h"])):
        x0, x1, y0, y1 = (f(c[i] for c in b["corners"]) for i in (0, 1) for f in (min, max))
        if any(x0 <= s["x"] <= x1 and y0 <= s["y"] <= y1 for s in rings) or any(abs(b["x"] - o["x"]) < o["w"] / 2 and abs(b["y"] - o["y"]) < o["h"] / 2 for o in boxes):
            continue                                       # the frame of a ring, or a box in a box: one symbol
        inside = [t for t, x, y in wl if x0 - 1 <= x <= x1 + 1 and y0 - 1 <= y <= y1 + 1]
        size = next((v for t in inside for v in [parse_opening_size(t) or parse_round_size(t)] if v), None)
        o = {"kind": "box", "x": b["x"], "y": b["y"], "r": max(b["w"], b["h"]) / 2, "system": _system_for("round", b["colour"], ent)[0], "filled": False}
        if _neutral(b["colour"]) and size is None:
            if not any(q.get("neutral") and q["system"] == o["system"] for q in odd):
                odd.append(dict(o, neutral=True, why="boxes in the same black or grey as the rest of the drawing: which of them are holes could not be told"))
        elif inside and size is None:
            odd.append(dict(o, why="a box with words in it, not a size"))
        else:
            boxes.append(dict(b, printed_size_in=list(size) if isinstance(size, tuple) else size, r=(b["w"] + b["h"]) / 4,
                              printed_text=next(iter(inside), None)))
    # an outline inside, round or upon a ring that was read is part of that ring's symbol
    left_out = [o for o in _dedupe(odd) if not any(math.hypot(o["x"] - s["x"], o["y"] - s["y"]) <= max(s["r"], o["r"]) for s in rings + boxes)]
    rects = _dedupe(raw_rects)
    skipped["outlines_drawn_twice_merged"] = (len(raw_rings) - len(rings)) + (len(raw_rects) - len(rects))
    sleeves: List[dict] = []
    for s in rings:
        near = sorted((math.hypot(x - s["x"], y - s["y"]), t) for t, x, y in wl
                      if math.hypot(x - s["x"], y - s["y"]) <= max(s["r"] * 0.9, 1.0))
        size, text = None, None
        for _dist, t in near:
            size = parse_round_size(t)
            if size is not None:
                text = t
                break
        system, note = _system_for("round", s["colour"], ent)
        if size is None:
            skipped["rings_without_readable_size"] += 1
            text = near[0][1] if near else None
        sleeves.append({**s, "system": system, "system_note": note, "printed_text": text,
                        "printed_size_in": size})
    for b in boxes:
        system, note = _system_for("round", b["colour"], ent)
        if b["printed_size_in"] is None:
            skipped["rings_without_readable_size"] += 1
        sleeves.append(dict(b, system=system, system_note=note))
    for s in rects:
        xs = [c[0] for c in s["corners"]]
        ys = [c[1] for c in s["corners"]]
        x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
        inside = [t for t, x, y in wl if x0 - 1 <= x <= x1 + 1 and y0 - 1 <= y <= y1 + 1]
        got, raw = None, None
        for t in inside:
            ps = parse_opening_size(t)
            if ps:
                got, raw = ps, t
                break
            if "x" in _decode(t)[0].lower() or "(cid:" in t:
                raw = raw or t
        # one colour for a pipe and for a duct: an oblong box with its two sides printed is a duct's, whose a square one is is not told
        shared = any(_close(s["colour"], c) for c in ring_colours) and not (got and got[0] != got[1])
        system, note = _system_for("box" if shared else "opening", s["colour"], ent)
        if got is None and raw is None:
            skipped["rectangles_without_printed_size"] += 1
            if not _neutral(s["colour"]) and not any(x0 <= q["x"] <= x1 and y0 <= q["y"] <= y1 for q in rings):
                left_out.append({"kind": "box", "x": s["x"], "y": s["y"], "r": max(s["w"], s["h"]) / 2, "system": system, "filled": False, "why": "a box with no size printed in it"})
            continue
        sleeves.append(dict(s, system=system, system_note=note, printed_text=raw,
                            printed_size_in=list(got) if got else None))
    sleeves.sort(key=lambda s: (round(s["y"]), round(s["x"])))
    return {"legend": legend, "sleeves": sleeves, "skipped": skipped, "left_out": left_out, "refused": None}


def symbol_scale(read: Dict[str, Any]) -> Dict[str, Any]:
    """The scale the sheet's own symbols are drawn at: the median of ring diameter (pt) / printed size over
    the rings that print one, kept only when at least MIN_RINGS_FOR_SCALE agree within 6% of it. A ring
    that is drawn at the number it prints is evidence the number is a diameter in inches at this scale.
    {"pt_per_in", "rings", "agree"} or {"pt_per_in": None, "why"}."""
    vals = [2 * s["r"] / s["printed_size_in"] for s in read["sleeves"]
            if s["kind"] == "round" and s.get("printed_size_in") and not s.get("corners")]
    if len(vals) < MIN_RINGS_FOR_SCALE:
        return {"pt_per_in": None, "rings": len(vals), "why": f"only {len(vals)} rings print a size"}
    vals.sort()
    med = vals[len(vals) // 2]
    agree = sum(1 for v in vals if abs(v - med) <= 0.06 * med)
    if agree < 0.8 * len(vals):
        return {"pt_per_in": None, "rings": len(vals), "agree": agree,
                "why": f"only {agree} of {len(vals)} rings are drawn at one scale"}
    return {"pt_per_in": round(med, 4), "rings": len(vals), "agree": agree}


MIN_RINGS_FOR_SCALE = 10


# ══════════════════════════════════════════════════════════════════════════
# 3. The sheet's scale, and a page scaled to another's
# ══════════════════════════════════════════════════════════════════════════

def page_scale(page) -> Tuple[Optional[float], str]:
    """(paper points per real inch, how) from the scale note(s) printed on the page; (None, why not) when the
    page prints none, says not to scale, or prints different scales (a sheet of details)."""
    from lib import plan_scale as SC
    notes = SC.find_scale_notes(list(page.directed_word_boxes))
    vals = sorted({round(n.pt_per_in, 4) for n in notes if n.pt_per_in})
    if len(vals) == 1:
        return vals[0], f"printed scale note {notes[0].text}"
    if not vals:
        return None, "the page prints no scale note"
    return None, "the page prints more than one scale: " + ", ".join(n.text for n in notes)


class ScaledPage:
    """A page whose every point is multiplied by `s` (about the origin): a sheet drawn at 1/4" brought to a
    plan's 3/16" before the offset is found. Only what plan_sheet.load_sheet reads."""

    def __init__(self, page, s: float):
        self._pg, self.s = page, float(s)
        self.width, self.height = page.width * s, page.height * s
        self.rotation = page.rotation
        self._d = None

    @property
    def drawings(self):
        if self._d is None:
            s = self.s
            out = []
            for d in self._pg.drawings:
                items = [(it[0],) + tuple((p[0] * s, p[1] * s) for p in it[1:]) for it in d["items"]]
                r = d["rect"]
                out.append(dict(d, items=items, rect=(r[0] * s, r[1] * s, r[2] * s, r[3] * s)))
            self._d = out
        return self._d

    @property
    def words(self):
        return [(t, x * self.s, y * self.s) for t, x, y in self._pg.words]


def scale_point(x: float, y: float, s: float) -> Tuple[float, float]:
    return x * s, y * s


# ══════════════════════════════════════════════════════════════════════════
# 4. Pairing to the architectural plan, registering, and the rows
# ══════════════════════════════════════════════════════════════════════════

def a_plans_by_floor(pages: Sequence[dict]) -> Dict[str, List[dict]]:
    """{floor: [architectural plan pages whose title names it]}: a typical plan (5TH, 6TH, 7TH FLOOR) is under
    each floor it names. A sheet is an architectural plan by what the set says it is (the discipline of its number, whatever the numbering
    scheme, and a title that is a plan of a level), never by one set's numbering (A-1xx)."""
    from lib import plan_sheet_kind as K
    return K.floor_plans_by_floor(pages, "A")[0]


def _K_floor_plans(pages: Sequence[dict]):
    from lib import plan_sheet_kind as K
    return K.floor_plans_by_floor(pages, "A")


def a_plan_picks(pages: Sequence[dict]) -> List[Dict[str, Any]]:
    """Where a floor had a plain plan and a plan made for another purpose (fire separation, life safety ...), the choice made."""
    from lib import plan_sheet_kind as K
    return K.floor_plans_by_floor(pages, "A")[1]


def _page_ref(p: dict) -> dict:
    return {k: p.get(k) for k in ("page_id", "file_id", "file_name", "page_number", "sheet_number",
                                  "sheet_title", "file_hash")}


def candidate_pages(pages: Sequence[dict]) -> List[dict]:
    """Pages worth opening to see whether they are sleeve sheets: the index title names sleeves, or the
    index has no title for the page at all."""
    out = []
    for p in pages:
        t = p.get("sheet_title")
        if SLEEVE_TITLE.search(str(t or "")) or (not str(t or "").strip() and not str(p.get("sheet_number") or "").strip()):
            out.append(p)
    return out


def takes_sheet(p: dict) -> bool:
    """A sheet read_sleeve_sheets or sheet_facts takes something from: one titled for sleeves, the architect's plan its holes are placed on,
    any plumbing sheet (its general notes). A page with neither number nor title is only looked at (`look`)."""
    from lib import plan_sheet_kind as K
    return (bool(SLEEVE_TITLE.search(str(p.get("sheet_title") or ""))) or K.is_discipline(p, "P")
            or (K.is_discipline(p, "A") and K.floor_plan_info(p) is not None))


def _reg_view(rg: Optional[dict]) -> Optional[dict]:
    if not rg:
        return None
    return {k: rg.get(k) for k in ("dx", "dy", "anchors", "best_peak_anchors", "second_peak_anchors", "margin",
                                   "rms_in", "max_in", "usable", "refused", "corners_arch", "corners_other",
                                   "anchor_fraction")} | {k: rg[k] for k in ("independently_confirmed", "confirmation", "remarks", "parts") if rg.get(k) is not None}


SIZE_TOL = 0.08


def _ring_confirmed(drawn_diam_pt: float, printed: Optional[int], ppi: float) -> Tuple[bool, str]:
    """A ring is drawn at its printed size when its diameter in this plan's inches is within SIZE_TOL of the number."""
    if not printed or not ppi:
        return False, "no printed size to compare the ring with"
    drawn = drawn_diam_pt / ppi
    ok = abs(drawn - printed) <= SIZE_TOL * printed
    return ok, f"ring {drawn:.1f} in across at the plan's scale, printed {printed}"


def unread_reason(text: Optional[str]) -> Optional[str]:
    """Why a printed size could not be read, when the sheet printed one: its glyphs have no text mapping in the PDF (the reader shows a
    glyph id, "(cid:N)") and this reader's table does not know them. None when the text is plain or there is none. The size is then
    NOT read: the drawn box stands alone, and the item says so."""
    t = str(text or "")
    if "(cid:" in t and not _decode(t)[1]:
        return ("the printed size is set in a font whose glyphs the PDF does not map to text and this reader has no table for: "
                "the size is not read, so the drawn box is the only evidence (no OCR was run)")
    return None


def _rect_confirmed(w_pt: float, h_pt: float, printed, ppi: float, text: Optional[str] = None) -> Tuple[bool, str]:
    if not printed and unread_reason(text):
        return False, unread_reason(text)
    if not printed or not ppi:
        return False, "no printed size to compare the box with"
    d = sorted((w_pt / ppi, h_pt / ppi))
    p = sorted(printed)
    ok = all(abs(x - y) <= SIZE_TOL * y for x, y in zip(d, p))
    return ok, f'box {d[0]:.1f} x {d[1]:.1f} in at the plan\'s scale, printed {p[0]}x{p[1]}'


def sleeve_rows(sheet_ref: dict, a_ref: dict, track: Optional[str], floor: str, read: Dict[str, Any],
                reg: Optional[dict], s_scale: float, a_scale_pt_per_in: Optional[float],
                revision_dates: Sequence[str] = ()) -> List[dict]:
    """One `sleeve` row per sleeve, placed in the A page's frame when the registration is usable, else with
    `footprint_arch` None and the reason; the sheet's own point is kept on every row. `size_confirmed` is True
    only when the symbol is drawn at its printed size at the plan's scale (SIZE_TOL)."""
    rows = []
    usable = bool(reg and reg.get("usable"))
    ppi = a_scale_pt_per_in or 0.0
    for i, s in enumerate(read["sleeves"]):
        sx, sy = s["x"] * s_scale, s["y"] * s_scale
        ax = ay = None
        if usable:
            ax, ay = sx - reg["dx"], sy - reg["dy"]
        base = {"record_type": RECORD_SLEEVE, "emit_version": EMIT_VERSION, "track": track, "floor": floor,
                "sheet": sheet_ref, "a_sheet": a_ref, "index": i, "system": s.get("system"),
                "system_note": s.get("system_note"), "printed_text": s.get("printed_text"),
                "printed_size_in": s.get("printed_size_in"), "size_unit_note": NOT_UNIT,
                "layer": s.get("layer"), "colour": list(s["colour"]), "registration": _reg_view(reg),
                "at_sheet": [round(s["x"], 2), round(s["y"], 2)], "revision_dates": list(revision_dates)}
        if s["kind"] == "round" and s.get("corners"):       # a pipe's hole drawn as a box: its outline is the box, turned as it is drawn
            w, h, printed = s["w"] * s_scale, s["h"] * s_scale, s.get("printed_size_in")
            ok, how = _rect_confirmed(w, h, printed if isinstance(printed, list) or not printed else [printed, printed], ppi, s.get("printed_text"))
            base.update(kind="round", shape="box", size_check=how, footprint_arch=None if not usable else {
                "type": "rect", "x": round(ax, 2), "y": round(ay, 2), "w": round(w, 2), "h": round(h, 2), "r": round(s["r"] * s_scale, 2),
                "polygon": [[round((x * s_scale) - reg["dx"], 2), round((y * s_scale) - reg["dy"], 2)] for x, y in s["corners"]], "frame": "arch_page_pt",
                "size_confirmed": ok})
        elif s["kind"] == "round":
            r = s["r"] * s_scale
            ok, how = _ring_confirmed(2 * r, s.get("printed_size_in"), ppi)
            base.update(kind="round", size_check=how, footprint_arch=None if not usable else {
                "type": "circle", "x": round(ax, 2), "y": round(ay, 2), "r": round(r, 2),
                "frame": "arch_page_pt", "size_confirmed": ok})
        else:
            w, h = s["w"] * s_scale, s["h"] * s_scale
            printed = s.get("printed_size_in")
            if not printed and "(cid:" in str(s.get("printed_text") or ""):
                lg = legacy_size(s.get("printed_text"))
                if lg and _rect_confirmed(w, h, lg, ppi)[0]:         # the cache counts only when the drawn box agrees with it
                    printed = list(lg)
                    base["printed_size_in"] = printed
                    base["printed_size_basis"] = "cached glyph table, confirmed by the drawn box"
            ok, how = _rect_confirmed(w, h, printed, ppi, s.get("printed_text"))
            cs = [((x * s_scale) - reg["dx"], (y * s_scale) - reg["dy"]) for x, y in s["corners"]] if usable else None
            base.update(kind="opening", size_check=how, footprint_arch=None if not usable else {
                "type": "rect", "x": round(ax, 2), "y": round(ay, 2), "w": round(w, 2), "h": round(h, 2),
                "polygon": [[round(x, 2), round(y, 2)] for x, y in cs], "frame": "arch_page_pt",
                "size_confirmed": ok})
        if not usable:
            base["placement_refused"] = "registration not usable: " + str((reg or {}).get("refused") or "none made")
        rows.append(base)
    return rows


def sheet_row(sheet_ref: dict, a_ref: Optional[dict], track: Optional[str], floor: Optional[str], status: str,
              reason: Optional[str], read: Optional[dict] = None, reg: Optional[dict] = None,
              a_scale: Optional[float] = None, s_scale: Optional[float] = None,
              typical_floors: Sequence[str] = ()) -> dict:
    counts: Dict[str, int] = defaultdict(int)
    for s in (read or {}).get("sleeves", []):
        counts[s.get("system") or "system not told by the legend"] += 1
    return {"record_type": RECORD_SHEET, "emit_version": EMIT_VERSION, "track": track, "floor": floor,
            "status": status, "reason": reason, "sheet": sheet_ref, "a_sheet": a_ref,
            "typical_floors": list(typical_floors), "registration": _reg_view(reg),
            "sleeve_count": len((read or {}).get("sleeves", [])), "by_system": dict(counts),
            "skipped": (read or {}).get("skipped"), "legend": sorted(((read or {}).get("legend") or {}).get("entries", {})),
            "sheet_pt_per_in": s_scale, "a_pt_per_in": a_scale}


def plan_scales(tracks: Sequence[Tuple[str, List[dict]]], page_ids: Iterable[str], open_page: Callable[[dict], Any],
                known: Optional[Dict[str, float]] = None) -> Dict[str, float]:
    """{page id: paper points per real inch} read from each named plan's printed scale note, for the plans not
    already in `known`. A page that prints none, or two, or will not open, is left out (the clash then says
    the plan's scale could not be read). Never raises."""
    out = dict(known or {})
    want = {str(i) for i in page_ids} - set(out)
    for _t, pages in tracks:
        for p in pages:
            pid = str(p.get("page_id"))
            if pid not in want:
                continue
            try:
                pg = open_page(p)
                try:
                    v, _how = page_scale(pg)
                finally:
                    pg.close()
                if v:
                    out[pid] = v
            except Exception:
                continue
    return out


ROOM_WORDS = {"BATHROOM", "KITCHEN", "LIVING", "BEDROOM", "CORRIDOR", "LOBBY", "CLOSET", "STAIR", "VESTIBULE", "ELEVATOR", "HALL",
              "LAUNDRY", "TRASH", "BIKE", "ELEC", "ELECTRIC", "MECH", "MECHANICAL", "UTILITY", "ENTRY", "FOYER", "DINING", "OFFICE",
              "STORAGE", "SUPER", "GYM", "LOUNGE", "RECREATION", "PANTRY", "TERRACE", "BALCONY", "COURT", "COURTYARD", "METER", "BOILER",
              "VEST", "FOYER", "WC", "KITCHENETTE", "STAIRS", "ELEVATORS", "BICYCLE", "REFUSE", "TOILET", "LIBRARY", "STUDIO", "RESIDENTIAL", "COMMUNITY", "PLAYROOM", "FITNESS", "SHAFT", "DUCT",
              "PARKING", "GARAGE", "PACKAGE", "HALLWAY", "PASSAGE", "PASSAGEWAY", "EGRESS", "BATH", "WATER", "SPRINKLER",
              "POWDER", "PUMP", "COMPACTOR", "TELECOM", "JANITOR", "JANITOR'S", "AMENITY", "ELECTRICAL", "RETAIL"}
_A_ROOM, _A_CLOSET = {"ROOM", "RM"}, {"ROOM", "RM", "CLOSET", "CL", "CLO"}
#: a word that names a room only with one of these after it: alone it is a pipe, a head or the rule itself
ROOM_WITH = {"WATER": {"ROOM", "RM", "METER", "SERVICE", "ENTRY", "HEATER", "PUMP"}, "SPRINKLER": {"ROOM", "RM", "VALVE", "SERVICE", "CONTROL", "PUMP"},
             "EGRESS": {"PASSAGE", "PASSAGEWAY", "CORRIDOR", "HALL", "HALLWAY", "PATH", "AISLE", "COURT", "STAIR", "STAIRS"},
             "POWDER": _A_ROOM, "PUMP": _A_ROOM, "COMPACTOR": _A_ROOM, "TELECOM": _A_CLOSET, "JANITOR": _A_CLOSET, "JANITOR'S": _A_CLOSET, "ELECTRICAL": _A_CLOSET,
             "AMENITY": {"ROOM", "RM", "SPACE", "AREA", "LOUNGE", "TERRACE"}, "RETAIL": {"SPACE", "STORE", "AREA", "UNIT"}}
#: room words that are often printed short, with a point ("MECH. RM"): with a room's word after them only
SHORT_WORDS = {"MECH.": "MECH", "ELEC.": "ELEC", "VEST.": "VEST"}
#: the words a room's name goes on with. Any other ("PEEP HOLE", "RATING") belongs to a note about the room and is not taken into its name
NAME_WORDS = ROOM_WORDS | {"ROOM", "ROOMS", "RM", "RMS", "AREA", "SPACE", "SPACES", "CHUTE", "MACHINE", "FACILITY", "SUITE", "UNIT", "LEVEL", "MAIN", "PUBLIC", "ENTRANCE", "EXIT",
                           "HEATER", "PUMP", "SERVICE", "VALVE", "CENTER", "COMPACTOR", "COMPACTION", "RECYCLING", "RECYCLE", "YARD", "ROOF", "DECK", "EQUIPMENT", "EQUIP", "METERS", "PANEL", "CLO", "CLOS",
                           "KIT", "PATH", "AISLE", "CONTROL", "WASTE", "CAR", "SPRINKLER", "TELECOM", "TEL", "DATA", "IT", "GAS", "FIRE", "COMMAND", "MASTER", "PRIMARY", "POWDER", "AMENITY", "GARDEN",
                           "COMMERCIAL", "RETAIL", "TENANT", "CELLAR", "UPPER", "LOWER", "OPEN", "BELOW", "ABOVE", "PRIVATE", "SHARED", "COMMON", "RAMP", "LOT", "DEN", "NOOK", "WALK-IN", "W/D", "W.I.C.", "A/C", "HVAC"}


#: words of a sentence: a line of a sheet that holds one of them and three more words is a note, and names no room
_SENTENCE = {"SHALL", "BE", "WILL", "MUST", "PROVIDE", "PROVIDED", "INSTALL", "INSTALLED", "PER", "REFER", "WITH", "NOT", "WHERE", "OF", "THE", "FOR", "ALL", "IN", "TO", "FROM", "IS", "ARE", "EACH", "ANY", "WHEN", "THAT", "AS", "REQUIRED"}
#: a line of this many words is a note whatever they are
_LINE_OF_NOTE = 7


def _note_words(boxes: Sequence[tuple]) -> set:
    """{(text, x, y)} of the room words that stand in a running note ("... ELECTRIC RACEWAYS SHALL BE PROVIDED IN THE GARAGE ..."): the line they stand in
    is a sentence, or it is the end or the start of a paragraph (a line of the same height begins at the same edge right over or under it, and is one)."""
    out: set = set()
    flat = []
    for w in boxes:                                                # every line laid as if it were read left to right
        t, x0, y0, x1, y1, d = w
        flat.append((str(t), *((x0, y0, x1, y1) if d == "ltr" else (-x1, -y1, -x0, -y0) if d == "rtl" else (y0, -x1, y1, -x0) if d == "ttb" else (-y1, x0, -y0, x1)), d, (x0 + x1) / 2, (y0 + y1) / 2))
    rows: Dict[tuple, List[tuple]] = {}
    for w in flat:
        rows.setdefault((w[5], round((w[2] + w[4]) / 8.0)), []).append(w)

    def line(w):
        h = w[4] - w[2]
        mid, k = (w[2] + w[4]) / 2, round((w[2] + w[4]) / 8.0)
        near = sorted((v for j in (k - 1, k, k + 1) for v in rows.get((w[5], j), ()) if abs((v[2] + v[4]) / 2 - mid) <= 0.4 * h), key=lambda v: v[1])
        i = next(i for i, v in enumerate(near) if v is w)
        a = b = i
        while a and near[a][1] - near[a - 1][3] <= 1.2 * h:
            a -= 1
        while b + 1 < len(near) and near[b + 1][1] - near[b][3] <= 1.2 * h:
            b += 1
        return near[a:b + 1]

    def note(ln):
        ws = [v[0].upper().strip(".,:;()") for v in ln]
        return len(ws) >= _LINE_OF_NOTE or len(ws) >= 4 and any(v in _SENTENCE for v in ws)
    for w in flat:
        if w[0].upper() not in ROOM_WORDS or w[4] <= w[2]:
            continue
        ln = line(w)
        is_note = note(ln)
        if not is_note:
            h, x, mid = w[4] - w[2], ln[0][1], (w[2] + w[4]) / 2
            k = round((w[2] + w[4]) / 8.0)
            reach = int(2.4 * h / 4.0) + 2
            for v in (v for j in range(k - reach, k + reach + 1) for v in rows.get((w[5], j), ())):
                if abs(v[1] - x) <= 0.8 * h and 0.8 * h <= abs((v[2] + v[4]) / 2 - mid) <= 2.2 * h and 0.8 <= (v[4] - v[2]) / h <= 1.25 and note(line(v)):
                    is_note = True
                    break
        if is_note:
            out.add((w[0], round(float(w[6]), 1), round(float(w[7]), 1)))
    return out


def sheet_labels(tracks: Sequence[Tuple[str, List[dict]]], open_page: Callable[[dict], Any], page_ids: Iterable[str]) -> Dict[str, List[dict]]:
    """{page id: [{"text", "x", "y"}]}: the room names printed on the named plans (a printed room word with the words that
    follow it on its line, e.g. "BATHROOM 38SF"), in the plan's own point frame. Used to say where a spot is, never to
    decide anything. Never raises; a page that will not open is left out."""
    want = {str(i) for i in page_ids}
    out: Dict[str, List[dict]] = {}
    for _t, pages in tracks:
        for p in pages:
            pid = str(p.get("page_id"))
            if pid not in want or pid in out:
                continue
            try:
                pg = open_page(p)
                try:
                    words = list(pg.words)
                    noted = _note_words(getattr(pg, "directed_word_boxes", None) or [])
                finally:
                    pg.close()
            except Exception:
                continue
            labs = []
            for i, (t, x, y) in enumerate(words):
                if str(t).upper() in ("APT", "APT.", "UNIT"):
                    nxt = sorted(((x2, str(t2)) for t2, x2, y2 in words if abs(y2 - y) <= 3 and 0 < x2 - x <= 90), key=lambda a: a[0])[:2]
                    if nxt and any(re.fullmatch(r"\d{1,2}[A-Z]{1,2}", n_[1].upper()) for n_ in nxt):
                        labs.append({"text": " ".join([str(t).upper().rstrip(".")] + [n_[1].upper() for n_ in nxt]), "x": round(float(x), 1), "y": round(float(y), 1)})
                    continue
                head = SHORT_WORDS.get(str(t).upper(), str(t).upper())
                if head not in ROOM_WORDS or (str(t), round(float(x), 1), round(float(y), 1)) in noted:
                    continue
                beside = [(str(t2).upper(), y2 - y) for t2, x2, y2 in words if abs(x2 - x) <= 70 and 5 < abs(y2 - y) <= 16]
                if any(dy < 0 and re.match(r"OCC(UP|\.?$)|LOAD$", w) for w, dy in beside) and any(dy > 0 and re.fullmatch(r"PER|S\.?F\.?|GROSS|NET|S\.?F\.?/\w+", w) for w, dy in beside):
                    continue                                        # "OCCUPANT LOAD / STORAGE / 300 PER SF" is a count of people, no name of a room
                parts = [head]
                cx, on_ = x, True
                for t2, x2, y2 in words:
                    if on_ and abs(y2 - y) <= 3 and 0 < x2 - cx <= 70 and re.fullmatch(r"[A-Z][A-Z/&.-]{2,}|RM|\d+\s?SF", str(t2).upper()) and len([w for w in parts if w != "RM"]) < 3:
                        on_ = str(t2).upper().strip(".,") in NAME_WORDS or str(t2)[0].isdigit()
                        if on_:
                            parts.append(str(t2).upper()); cx = x2
                with_ = ROOM_WITH.get(parts[0]) or (_A_CLOSET if head != str(t).upper() else None)
                if with_ and not (len(parts) > 1 and parts[1].strip(".,") in with_ or any(w.strip(".,") in with_ and dy > 0 for w, dy in beside)):
                    continue
                if with_ and len(parts) == 1:                    # the word that makes it a room stands on the next line
                    parts.append(next(w.strip(".,") for w, dy in beside if w.strip(".,") in with_ and dy > 0))
                # "WATER RM" is the water room; "LIVING RM / KITCHEN" and "REFUSE RM" are named by their own words
                parts = [w if w.strip(".,") != "RM" else "ROOM" for w in parts if w.strip(".,") != "RM" or with_]
                labs.append({"text": " ".join(parts), "x": round(float(x), 1), "y": round(float(y), 1)})
            out[pid] = labs
    return out


NOTE_PHRASE = "approximate location of"


def sheet_facts(tracks: Sequence[Tuple[str, List[dict]]], open_page: Callable[[dict], Any], page_ids: Iterable[str],
                *, note_phrase: str = NOTE_PHRASE) -> Dict[str, Any]:
    """{"dates": {page id: [dates printed on the sheet]}, "notes": [{"text", "sheet", "page_id", "track"}]} for the
    clash report: the printed dates of the named sheets (never a claim about which date governs) and the plumbing
    set's general note that says where pipes are only approximately drawn (the whole paragraph, read from the
    first plumbing sheet that prints `note_phrase`). Never raises; a sheet that will not open is left out."""
    want = {str(i) for i in page_ids}
    dates: Dict[str, List[str]] = {}
    notes: List[dict] = []
    for track, pages in tracks:
        for p in pages:
            pid = str(p.get("page_id"))
            from lib import plan_sheet_kind as K
            is_p = K.is_discipline(p, "P")          # a plumbing sheet by its number's prefix, whatever the numbering scheme or title
            need_note = is_p and not any(n_.get("track") == track for n_ in notes)       # the note is read for EACH track
            if pid not in want and not need_note:
                continue
            try:
                pg = open_page(p)
            except Exception:
                continue
            try:
                if pid in want:
                    dates[pid] = sheet_dates(pg.words)
                if need_note and any(note_phrase.split()[0] in str(w[0]).lower() for w in pg.words):
                    n = read_note(pg.directed_word_boxes, note_phrase)
                    if n:
                        notes.append({"text": n["text"], "sheet": p.get("sheet_number"), "page_id": pid, "track": track})
            except Exception:
                pass
            finally:
                try:
                    pg.close()
                except Exception:
                    pass
    return {"dates": dates, "notes": notes}


REDRAW_COL = re.compile(r"CON[-_ ]*COL|^S[-_ ]*COL[-_ ]*CON", re.I)
REDRAW_WALL = re.compile(r"WALCO|SHEAR[-_ ]*WAL", re.I)
REDRAW_SOURCE = "sleeve_sheet_redraw"


def _closed_chain(d: dict) -> Optional[List[Tuple[float, float]]]:
    """The corner points of a drawing that is one closed chain of straight lines (any number), else None."""
    it = d.get("items") or []
    if d.get("filled") or len(it) < 4 or any(i[0] != "l" for i in it):
        return None
    for k in range(len(it)):
        a_, b_ = it[k][2], it[(k + 1) % len(it)][1]
        if math.hypot(a_[0] - b_[0], a_[1] - b_[1]) > 0.3:
            return None
    return [(i[1][0], i[1][1]) for i in it]


def read_redraw(page, limits: Optional[Limits] = None) -> Dict[str, Any]:
    """The columns and concrete walls the sleeve sheet REDRAWS as its background, by layer name (a column layer
    names CON and COL, a wall layer WALCO or SHEAR WALL), in the sheet's display points:
    {"columns": [polygon], "walls": [polygon]}. A shape that is not a closed chain of straight lines is not read.
    `limits`: the sizes the sheet's own holes were read with (`symbol_limits`); without them, those of its printed scale note.
    This is the sleeve sheet's copy of the structure, NOT the structural sheets."""
    if limits is None:
        limits = symbol_limits([page_scale(page)[0] if hasattr(page, "directed_word_boxes") else None])
    cols: List[dict] = []
    walls: List[dict] = []
    for d in page.drawings:
        layer = str(d.get("layer") or "")
        if REDRAW_COL.search(layer):
            c = _rect_corners(d, limits)
            tgt = cols
        elif REDRAW_WALL.search(layer):
            c = _closed_chain(d)
            tgt = walls
        else:
            continue
        if not c:
            continue
        x = sum(p[0] for p in c) / len(c)
        y = sum(p[1] for p in c) / len(c)
        tgt.append({"x": x, "y": y, "kind": "poly", "poly": c})
    return {"columns": [d["poly"] for d in _dedupe(cols)], "walls": [d["poly"] for d in _dedupe(walls)]}


def redraw_rows(sheet_ref: dict, a_ref: dict, track: Optional[str], floor: str, red: Dict[str, Any],
                reg: Optional[dict], k: float) -> List[dict]:
    """plan_structural-shaped `structure` rows for the redrawn columns and walls, in the A frame, labelled with
    attrs.source = REDRAW_SOURCE so the clash gate never mistakes them for the structural sheets."""
    if not (reg and reg.get("usable")):
        return []
    rows = []
    for elem, polys in (("column", red["columns"]), ("shear_wall", red["walls"])):
        for poly in polys:
            pa = [[round(x * k - reg["dx"], 2), round(y * k - reg["dy"], 2)] for x, y in poly]
            rows.append({"record_type": "structure", "track": track, "element": elem, "tag": None, "polygon_a": pa,
                         "attrs": {"material": "concrete", "drawn_as": "at_level", "source": REDRAW_SOURCE},
                         "s_sheet": sheet_ref, "a_sheet": a_ref, "registration": _reg_view(reg), "level": floor,
                         "structure_note": "structure as redrawn on the sleeve sheet, not read from the structural sheets"})
    return rows


def _try_registrations(arch, pg, ks: Sequence[Tuple[float, str]], reg_fn):
    """The first scale factor (sheet points -> plan points) whose registration is usable, else the last tried."""
    from lib import plan_sheet as PS
    last = None
    for k, how in ks:
        other = PS.load_sheet(ScaledPage(pg, k) if abs(k - 1.0) > 1e-6 else pg)
        reg = dict(reg_fn(arch, other))
        reg["k_basis"] = how
        last = (k, reg)
        if reg.get("usable"):
            return k, reg
    return last


def read_sleeve_sheets(tracks: Sequence[Tuple[str, List[dict]]], open_page: Callable[[dict], Any], *,
                       register: Optional[Callable] = None, look: Optional[Callable[[dict], Any]] = None) -> Dict[str, Any]:
    """{"sleeves": [rows], "sheets": [rows], "redraw": [structure rows], "scales": {a page id: pt_per_in}} for
    every sleeve sheet in the tracks. Never raises for one sheet: it writes a `sleeve_sheet` row with status
    "refused" and the reason. `register(arch_sheet, other_sheet)` defaults to plan_sheet.register_offset through the
    checked door (plan_align.proven_shift): a sleeve clears or raises a clash, so a sheet whose position no second reading
    proves is not placed, and its row says so.
    `look` opens a page only to see whether it is a sleeve sheet (one with neither number nor title: a permit, a letter); it counts as
    used, through `open_page`, when it is one.

    THE SCALE: the sheet prints a scale note that may not be the scale it is drawn at (Baily's sleeve sheet says
    1/4 inch and is drawn at 3/16, the plans' scale). The factor from sheet points to plan points is tried as
    plan scale / the scale the sheet's own rings are drawn at (a ring is drawn at its printed size), then 1, then plan
    scale / printed note; the first that registers usably is used and named on the row."""
    from lib import plan_align as AL
    from lib import plan_sheet as PS
    from lib import plan_sheet_kind as _K1

    def reg_fn(a_sheet, o_sheet):
        return register(a_sheet, o_sheet) if register else AL.proven_shift(a_sheet, o_sheet, census=PS.register_offset)
    sleeves: List[dict] = []
    sheets: List[dict] = []
    redraw: List[dict] = []
    scales: Dict[str, float] = {}
    for track, pages in tracks:
        by_floor, picks = _K_floor_plans(pages)
        drawings_of = _K1.drawings_reader(open_page)
        named: List[dict] = []
        for p in candidate_pages(pages):
            ref = _page_ref(p)
            only_looked = look is not None and not SLEEVE_TITLE.search(str(p.get("sheet_title") or ""))
            try:
                pg = look(p) if only_looked else open_page(p)
            except Exception as e:                       # a page that will not open is a sheet not read
                logger.warning("sleeve sheet %s not opened: %r", p.get("sheet_number"), e)
                sheets.append(sheet_row(ref, None, track, None, "refused", "the page could not be opened"))
                continue
            try:
                title = p.get("sheet_title")
                if not SLEEVE_TITLE.search(str(title or "")):
                    title = title_of_page(pg.directed_word_boxes)
                ok, why = is_sleeve_sheet(title, pg.words, pg.drawings)
                if not ok:
                    if title and SLEEVE_TITLE.search(str(title)):
                        sheets.append(sheet_row(ref, None, track, None, "refused", why))
                    continue
                if only_looked:
                    open_page(p).close()
                from lib import plan_sheet_kind as _K0
                if _K0.coverage_of(title) == "partial":
                    sheets.append(sheet_row(ref, None, track, None, "refused",
                                            f"{p.get('sheet_number')} ({title!r}) is a sleeve drawing of only PART of its floor: its holes are "
                                            "not compared (no hole drawn on it says nothing about the part it does not show)"))
                    continue
                floors = floors_of_title(title)
                why_not = ""
                if not floors:
                    # the index's title names no floor: the sheet's own printed title does, if it agrees with the floor
                    # the index holds for the page
                    printed = printed_floor_title(pg.directed_word_boxes)
                    held = floors_of_title(f"{p.get('floor')} FLOOR") if p.get("floor") else []
                    if printed and held == floors_of_title(printed):
                        title, floors = printed, held
                    elif printed:
                        why_not = (f" (the sheet prints {printed!r}, the file list holds floor "
                                   f"{p.get('floor') or 'none'}: they do not agree)")
                if not floors or (len(floors) != 1 and not all(f.isdigit() for f in floors)):
                    sheets.append(sheet_row(ref, None, track, None, "refused",
                                            f"the title {title!r} does not name exactly one floor" + why_not))
                    continue
                named.append({**ref, "sheet_title": title})
                read = None
                for a, on in _plans_for(ref, track, floors, by_floor, sheets, drawings_of):
                    a_ref = _page_ref(a)
                    view = _K1.view_of(_level_token(on[0]), a, drawings_of)
                    read = read or read_sheet(pg)
                    if read.get("refused"):
                        sheets += [sheet_row(ref, a_ref, track, floor, "refused", read["refused"], read) for floor in on]
                        continue
                    s_note, how_s = page_scale(pg)
                    sym = symbol_scale(read)
                    apg = open_page(a)
                    try:
                        a_scale_pt, how_a = page_scale(apg)
                        if not a_scale_pt:
                            sheets += [sheet_row(ref, a_ref, track, floor, "refused",
                                                 "the scale of the plan could not be read (" + how_a
                                                 + "): the sleeves are not placed", read, None, None, s_note) for floor in on]
                            continue
                        ks: List[Tuple[float, str]] = []
                        if sym.get("pt_per_in"):
                            ks.append((a_scale_pt / sym["pt_per_in"], "the scale the sheet's own rings are drawn at"))
                        ks.append((1.0, "the sheet drawn at the plan's scale"))
                        if s_note:
                            ks.append((a_scale_pt / s_note, "the sheet's printed scale note"))
                        if view:
                            from lib.plan_sheet_roles import MaskedPage
                            apg = MaskedPage(apg, view[0], view[1])
                        arch = PS.load_sheet(apg)
                        AL.describe(arch, apg, a)
                        k, reg = _try_registrations(arch, pg, ks, reg_fn)
                    finally:
                        apg.close()
                    scales[str(a.get("page_id"))] = a_scale_pt
                    no_red = None
                    try:                                     # the sheet's background is an extra: the holes read above stand without it
                        red = read_redraw(pg, read.get("limits"))
                    except Exception as e:
                        logger.warning("sleeve sheet %s: background not read: %r", p.get("sheet_number"), e)
                        red, no_red = {"columns": [], "walls": []}, "the columns and walls drawn in its background could not be read, so they were not used"
                    for floor in on:
                        sleeves += sleeve_rows(ref, a_ref, track, floor, read, reg, k, a_scale_pt, _revision_dates(pg.words))
                        redraw += redraw_rows(ref, a_ref, track, floor, red, reg, k)
                        srow = sheet_row(ref, a_ref, track, floor, "read" if reg.get("usable") else "refused",
                                         None if reg.get("usable") else "the sleeve sheet does not register to the plan: "
                                         + str(reg.get("refused")), read, reg, a_scale_pt, s_note,
                                         floors_of_title(a.get("sheet_title")))
                        pick = next((x for x in picks if x["floor"] == floor), None)
                        srow["plan_pick"] = pick["why"] if pick else None            # the choice between two plans of one floor, never silent
                        srow["scale_note_matches_drawing"] = bool(s_note and sym.get("pt_per_in")
                                                                  and abs(s_note - sym["pt_per_in"]) < 0.06 * s_note)
                        srow["revision_dates"] = _revision_dates(pg.words)
                        srow["left_out"] = [{"system": o["system"], "shape": o["kind"], "why": o["why"], "at_sheet": [round(o["x"], 1), round(o["y"], 1)],
                                             "at_arch": [round(o["x"] * k - reg["dx"], 1), round(o["y"] * k - reg["dy"], 1)] if reg.get("usable") else None,
                                             "across_in": round(2 * o["r"] * k / a_scale_pt, 1)} for o in read.get("left_out") or []]
                        srow["background_not_used"] = no_red
                        srow["redraw_columns"] = len(red["columns"])
                        srow["redraw_walls"] = len(red["walls"])
                        sheets.append(srow)
            except Exception as e:
                logger.exception("sleeve sheet %s not read: %r", p.get("sheet_number"), e)
                sheets.append(sheet_row(ref, None, track, None, "refused", "the app could not read this sheet"))
            finally:
                try:
                    pg.close()
                except Exception:
                    pass
        # a sheet drawn for several floors gives up a floor that has a sleeve sheet of its own, and a floor two such sheets name is
        # taken from neither: no hole is counted twice
        lost = _K1.one_sheet_a_floor(named, by_subject=False)
        for ref in named:
            for lv, why in (lost.get(id(ref)) or {}).items():
                mine = lambda r: r.get("track") == track and r.get("sheet", r.get("s_sheet"))["page_id"] == ref["page_id"] \
                    and str(r.get("floor", r.get("level"))) == lv[6:]
                sleeves = [r for r in sleeves if not mine(r)]
                redraw = [r for r in redraw if not mine(r)]
                sheets = [sheet_row(r["sheet"], r.get("a_sheet"), track, r["floor"], "refused", why) if mine(r) else r for r in sheets]
    return {"sleeves": sleeves, "sheets": sheets, "redraw": redraw, "scales": scales}


def _level_token(floor: str) -> str:
    return f"FLOOR_{floor}" if floor.isdigit() else floor.upper()


def _plans_for(ref: dict, track: Any, floors: Sequence[str], by_floor: Dict[str, List[dict]], sheets: List[dict],
               drawings_of: Optional[Callable] = None) -> List[Tuple[dict, List[str]]]:
    """[(architect's plan, the floors of this sleeve sheet it stands for)]; a floor without exactly one plan becomes a
    refused row in `sheets`. A sheet drawn for floors 4 to 6 meets their typical plan once, or a plan a floor. A plan titled for two or more
    named levels serves one of them under the one rule plumbing and structure ask too (plan_sheet_kind.compound_refusal)."""
    from lib import plan_sheet_kind as _KK
    got: List[Tuple[dict, List[str]]] = []
    for floor in floors:
        cands = by_floor.get(floor, [])
        bad = {id(c): _KK.not_whole_why(c.get("sheet_number"), c.get("sheet_title"))
               or _KK.other_purpose_why(c.get("sheet_number"), c.get("sheet_title")) for c in cands}
        if any(bad.values()):
            whole = [c for c in cands if not bad[id(c)]]
            if len(whole) != 1:
                sheets.append(sheet_row(ref, None, track, floor, "refused",
                                        "; ".join(w for w in bad.values() if w)
                                        + f"; the sleeves for floor {floor} are not placed"))
                continue
            cands = whole
        cands = [c for c in cands if _KK.floor_keys(c.get("sheet_title")) == [floor]] or cands
        if len(cands) != 1:
            sheets.append(sheet_row(ref, None, track, floor, "refused",
                                    f"{len(cands)} architectural plans are titled for floor {floor}: "
                                    + (", ".join(str(c.get('sheet_number')) for c in cands) or "none")
                                    + "; the sleeves are not placed"))
            continue
        mine = next((g for g in got if g[0] is cands[0]), None)
        if mine:
            mine[1].append(floor)
            continue
        level = _level_token(floor)
        _keep, _still, refusal = _KK.on_its_drawing([(cands[0], [level])], [], drawings_of)
        if refusal:
            sheets.append(sheet_row(ref, _page_ref(cands[0]), track, floor, "refused", refusal[0][1] + f"; the sleeves for floor {floor} are not placed"))
            continue
        got.append((cands[0], [floor]))
    return got


_DATE = re.compile(r"^\d{1,2}/\d{1,2}/\d{4}$")
#: a date printed without its slashes ("9192025"): month, day, year, and nothing else
_DATE_BARE = re.compile(r"^(1[0-2]|[1-9])(0[1-9]|[12]\d|3[01])(20\d\d)$")


def sheet_dates(words) -> List[str]:
    """The dates printed on a sheet, as month/day/year, each as the sheet prints it. A date the font prints
    without its slashes is restored ONLY when digits alone read as a real date ("9192025" -> 9/19/2025). The
    sheet is not asked which of its dates is the issue date: all are returned, sorted."""
    out = set()
    for w in words:
        t = str(w[0] if isinstance(w, (tuple, list)) else w.get("text")).strip()
        if _DATE.match(t):
            out.add(t)
        else:
            m = _DATE_BARE.match(t)
            if m:
                out.add(f"{m.group(1)}/{m.group(2)}/{m.group(3)}")
    return sorted(out, key=lambda d: (d.split("/")[2], int(d.split("/")[0]), int(d.split("/")[1])))


def _revision_dates(words) -> List[str]:
    """Dates printed on the sheet, one printed without its slashes too (the revision block's date is among them)."""
    return sheet_dates(words)


def read_note(boxes, phrase: str) -> Optional[Dict[str, Any]]:
    """The whole paragraph (a general note) of the text line that holds `phrase`, from the page's directed word
    boxes: the lines in the same column, joined while the gap between neighbouring lines is under 1.6 line
    heights. {"text", "lines", "bbox"} or None when no line holds the phrase. The paragraph's start (its
    letter) may be a line of its own and is kept when it sits at the head of the paragraph."""
    from lib.plan_scale import text_lines
    L = list(text_lines(list(boxes)))
    hit = next((x for x in L if phrase.lower() in x["text"].lower()), None)
    if hit is None:
        return None
    x0 = hit["bbox"][0]
    col = sorted((x for x in L if abs(x["bbox"][0] - x0) <= 40.0 or x is hit),
                 key=lambda x: (x["bbox"][1] + x["bbox"][3]) / 2)
    i = next(k for k, x in enumerate(col) if x is hit)
    h = max(hit["bbox"][3] - hit["bbox"][1], 1.0)

    def gap(a, b):
        return b["bbox"][1] - a["bbox"][3]
    lo = hi = i
    while lo > 0 and gap(col[lo - 1], col[lo]) <= 1.6 * h and not re.match(r"^[A-Z]\.\s*$|^\d+\.\s", col[lo]["text"].strip()):
        lo -= 1
    while hi < len(col) - 1 and gap(col[hi], col[hi + 1]) <= 1.6 * h and not re.match(r"^[A-Z]\.\s|^\d+\.\s", col[hi + 1]["text"].strip()):
        hi += 1
    part = col[lo:hi + 1]
    return {"text": " ".join(x["text"].strip() for x in part), "lines": [x["text"].strip() for x in part],
            "bbox": [min(x["bbox"][0] for x in part), min(x["bbox"][1] for x in part),
                     max(x["bbox"][2] for x in part), max(x["bbox"][3] for x in part)]}


__all__ = ["sheet_labels", "sheet_facts", "sheet_dates", "read_note", "plan_scales", "read_redraw", "redraw_rows", "REDRAW_SOURCE", "EMIT_VERSION", "RECORD_SLEEVE", "RECORD_SHEET", "LEGEND_NAMES", "ROUND_SYSTEMS", "OPENING_SYSTEMS",
           "read_legend", "is_sleeve_sheet", "title_of_page", "floors_of_title", "read_sheet", "page_scale",
           "ScaledPage", "a_plans_by_floor", "candidate_pages", "sleeve_rows", "sheet_row",
           "read_sleeve_sheets", "parse_opening_size", "parse_round_size", "NOT_UNIT"]
