"""The scale of each drawing on a sheet, read per viewport and checked.

Operator's rule (Roy, 2026-10-26): "Scale per drawing: detect each viewport
(boundary, title bar, scale note inside it); scale from the note inside the
viewport, never the nearest note; verify against >=3 printed dimensions
measured on that viewport; refuse a viewport that doesn't verify."

Every answer that turns a length on paper into a length in the building (an
apartment's area, a run of wall) needs this. The plan reader so far assumes
1/4" = 1'-0" everywhere (plan_registration.PLAN_SCALE_DENOM); this module is
what replaces the assumption. Its readers: lib.plan_areas (each A floor
plan's own verified scale), and the glyph pass's record of each mechanical
plan's scale, borrowed from its architectural partner (`borrow`).

── WHAT WENT WRONG BEFORE, AND THE RULE EACH ONE GAVE ─────────────────────

Matchline's sheet_scale on 588 Boyland (read-only, 2026-10-24):

  * A-100.01 took "PTAC UNIT 3'-8" X 1'-6" = 5.5'" as a scale of 1:11. That
    line is arithmetic in a code note. A scale note is a PAPER length in
    inches equal to a REAL length in feet-inches (1/4" = 1'-0", 1" = 20'-0");
    nothing else is parsed as one (`parse_scale_note`).
  * S-106.00 prints 1/4" = 1'-0" under the roof framing plan and
    1/8" = 1'-0" under the bulkhead roof; a per-sheet scale has no answer.
    So the unit is the VIEWPORT, not the sheet.
  * Taking the nearest note to a point carries a note across the boundary of
    the drawing it belongs to. So a viewport is found first, and only the
    note in ITS OWN title bar can scale it.

── A VIEWPORT ─────────────────────────────────────────────────────────────

None of these sheets draws a frame around a view, so the boundary is read
from the ink. Everything drawn left of the title block is rasterised at
CELL_PT and pieces closer than MERGE_GAP_PT are joined: a drawing is one
connected body of ink, its dimension strings tied to it by their extension
lines (which stop 1/16" short of the object, well inside the gap), and two
drawings on a sheet are separated by white space wider than the gap.

A TITLE BAR is a scale note in the text layer with the view's title on the
line above it (`find_scale_notes`). It labels the drawing it sits UNDER:

  * if the title bar's own body of ink extends more than an inch above it,
    the bar was drawn close enough to join its drawing, and that body is the
    view;
  * otherwise the view is the first drawing-sized body (an inch or more each
    way) directly above the bar, overlapping it horizontally.

A drawing claimed by two title bars whose notes differ is refused for both:
which note governs is exactly the question that cannot be guessed. A drawing
no title bar claims is reported as a viewport with no scale.

── VERIFIED, OR REFUSED ───────────────────────────────────────────────────

The note is a claim the drawing has to back. Every dimension string inside
the viewport's body is MEASURED (`measure_dimension`): its dimension line,
then the terminators at each end - ticks, arrow tips, extension lines - and
the distance between the outermost two, in points. That length over the
printed value is the scale that dimension implies.

A viewport is VERIFIED when at least MIN_AGREEING of its dimensions agree
with its note within AGREE_TOL, at least MIN_DISTINCT different printed
values are among those (copies count, ruling 2026-10-27), and no other
scale is implied by more of them than the note's is. Otherwise it is
refused, with the reason.

AGREE_TOL is set from what the error is made of, not from a pass rate (see
the constant). A sheet whose scale text is drawn as vectors (SHX text: the
eight P sheets) has no note in the text layer and is refused for that,
whatever its drawing measures.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field, replace
from fractions import Fraction
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

from lib import plan_dimensions as pdim

# ── constants ──────────────────────────────────────────────────────────────

#: A dimension agrees with a note when the scale it implies is within this
#: fraction of the note's. FROM THE ERROR BUDGET, NOT FROM A PASS RATE:
#:   - a printed dimension is rounded, normally to the nearest 1/2" (half a
#:     unit of error is 1/4"); on a 1'-0" dimension that is 2.1%, on 2'-0"
#:     1.0%, and on anything longer smaller still;
#:   - the drawn geometry is exact: on 588 Boyland 1,174 of the 1,466
#:     dimensions measured inside a titled viewport sit within 0.1% of their
#:     own note and 1,245 within 0.5% (L1_scale_measure.md);
#:   - the CLOSEST pair of standard scales (3/16 vs 1/4, 3/32 vs 1/8, 3/8 vs
#:     1/2) differ by 25% to 33%; the tolerance must be far inside half of
#:     that so one dimension can never agree with two standard scales.
#: 3% covers the rounding of a 1'-0" dimension with margin and is under a
#: tenth of the gap to the next scale. Measured sensitivity, not tuning:
#: every Boyland verdict is the same for any value from 0.5% to 5%; the
#: first change is at 8%, and at 10% three SET_UPDATED elevations whose
#: drawing is 9.7% larger than their 3/16" note would wrongly verify.
#: With MIN_DISTINCT (2026-10-27, Q10_scale_distinct_measure.md) every
#: verdict is the same from 2.1% to 7%; under 2.05% GN-004.00's FIRST FLOOR
#: EGRESS PLAN loses its only second value (30'-5", drawn 2.05% short), and
#: those three elevations, which print one value (10'-0"), no longer verify
#: at 10%.
#:
#: TIGHTENED TO 0.5% (2026-12-23, walls on any set). The +1.2% every dimension of layered sets A and B
#: implied was not the drawing: a tick drawn as a filled slash crosses the dimension line twice, 0.72 pt either
#: side of its centre, and the outermost crossing was taken (`_terminator_at`). With the end read where the
#: extension line crosses, the drawn geometry is exact to the printed rounding again, and a window as wide as
#: 3% would accept a plot 2-3% off its note: up to 3 ft on 100 ft of wall. A short dimension rounded to 1/2" no
#: longer counts; a drawing still needs MIN_AGREEING of its OWN dimensions inside 0.5%.
AGREE_TOL = 0.005

#: WHAT IT MEASURES: how close a dimension's implied scale is to ANOTHER dimension's, when `verify` looks for a
#: rival cluster - a second scale more of the drawing's dimensions point at than point near its note. It is a
#: cluster width, not an agreement: a rival is a scale 25% or more away (the closest standard pair), and a 3%
#: cluster finds it however the rival's dimensions are rounded. Unchanged from the 3% window it was split from.
RIVAL_TOL = 0.03

#: WHAT IT MEASURES: the most a borrowed scale can differ from the lender's, as bounded by the registration
#: (`borrow`, condition 5): twice the worst anchor's match radius over the anchors' spread. It is a bound on the
#: shift's evidence, not a measured dimension, and the lender's scale itself was verified at AGREE_TOL.
BORROW_BOUND_TOL = 0.03

#: A TERMINATOR is read where it MARKS the end (`_terminator_at`): crossings within this of the outermost one
#: are one terminator (a filled tick's two edges are 1.44 pt apart; the next dimension's tick in a chain is
#: never this close).
END_CLUSTER_PT = 2.0
#: ... a stroke within this many degrees of square to the dimension line is an EXTENSION LINE: the end is where
#: it crosses;
EXTENSION_SQUARE_DEG = 1.0
#: ... a stroke between these angles to the line is a TICK's edge (a slash is drawn at 45 degrees; an arrow's
#: sides lie within 20 degrees of the line and are never a tick): a tick's edges are read at their middle.
TICK_ANGLE_DEG = (30.0, 60.0)
#: A dimension line that carries a DRAWN TICK at both ends says itself where it ends, however far it runs on past
#: them and whatever wall line it meets there (a set with every line on one layer, a line that overruns its ticks:
#: read at the outermost crossing, every such dimension came out 6 to 13 pt long). A drawn tick is a short straight
#: stroke at TICK_ANGLE_DEG - or two halves of one - with its MIDDLE on the line, no longer than this many heights
#: of the text ...
TICK_MAX_H = 2.0
#: ... its middle within this of the line, and the two ends' ticks alike: one length, one slant
TICK_ON_LINE_PT = 0.5
TICK_ALIKE_PT = 0.6
TICK_ALIKE_DEG = 3.0

#: Dimensions that must agree before a viewport's note is accepted.
MIN_AGREEING = 3

#: ...and how many DIFFERENT printed values must be among them (ruling,
#: Roy 2026-10-27: "copies count, but the >=3 must include >=2 distinct
#: dimension values"). Eight 3'-0" door widths on an egress plan, or six
#: 10'-0" floor-to-floor heights on an elevation, are one length drawn eight
#: or six times - often one block copied - so they check the note at one
#: length only. Copies still count toward MIN_AGREEING; a value is the
#: printed length (36" and 3'-0" are one value), and only agreeing ones count.
MIN_DISTINCT = 2

# ── a scale proven by the dimensions alone (2026-12-23) ─────────────────────
#: A drawing that no note of its own labels (layered set A's plans print theirs only in the title block's SCALE
#: field, or not at all) is scaled by its dimensions ONLY when all of these hold, else it is refused:
#:   - at least DIMS_ONLY_MIN of its measured dimensions agree within AGREE_TOL with ONE standard scale,
#:   - printing at least DIMS_ONLY_DISTINCT different values,
#:   - running BOTH ways on the sheet: at least DIMS_ONLY_PER_AXIS horizontal and as many vertical (a plot
#:     stretched one way cannot pass on the other way's dimensions),
#:   - the MIDDLE of every dimension within DIMS_ONLY_BAND of that scale (the median) is within MIDDLE_TOL of it
#:     (a plot 1% off has a tail inside 0.5%, never its middle),
#:   - and NO OTHER standard scale has a cluster of its own (MIN_AGREEING dimensions within AGREE_TOL of it,
#:     MIN_DISTINCT values).
DIMS_ONLY_MIN = 20
DIMS_ONLY_DISTINCT = 5
DIMS_ONLY_PER_AXIS = 5
DIMS_ONLY_BAND = 0.03
#: ... and the middle must sit within THIS of the scale, for a note as for the dimensions alone: a tenth of a
#: percent inside AGREE_TOL, the room the middle of a few rounded dimensions needs so that the scale the drawing
#: IS drawn at is inside AGREE_TOL of the one accepted (measured on 3,000 generated sheets: a 0.5% middle let
#: two plots 0.51% and 0.53% off their note through; at 0.4%, none of 4,500).
MIDDLE_TOL = 0.004

#: Raster cell for finding the bodies of ink, in points.
CELL_PT = 3.0

#: Ink closer than this is one body. A quarter inch: extension lines stop
#: 1/16" to 1/8" short of what they dimension, and drawings on one sheet
#: are separated by more than this.
MERGE_GAP_PT = 18.0

#: A body of ink at least this wide AND tall can be a drawing (one inch).
DRAWING_MIN_PT = 72.0

#: A title bar is joined to its drawing when its body extends at least this
#: far beyond the bar (one inch).
JOINED_PT = 72.0

#: The sheet border is a long straight line this close to the page edge.
BORDER_MARGIN_PT = 108.0

#: Paper inches per real foot of the standard architectural scales, and the
#: real feet per paper inch of the engineering ones. Used ONLY to read
#: "5 3/16" = 1'-0"" - a detail bubble numbered 5 beside a 3/16" note - as
#: 3/16", and "1 1/2" = 1'-0"" as 1 1/2". Any other parse stands as printed.
_STANDARD_PAPER_IN_PER_FT = {Fraction(1, 32), Fraction(1, 16), Fraction(3, 32),
                             Fraction(1, 8), Fraction(3, 16), Fraction(1, 4),
                             Fraction(3, 8), Fraction(1, 2), Fraction(3, 4),
                             Fraction(1), Fraction(3, 2), Fraction(3)}

#: Every standard scale a drawing can be plotted at, as points per real inch: the architectural ones above
#: and the engineering 1" = 10'..100'. A scale proven by dimensions alone must be one of these.
STANDARD_PT_PER_IN = sorted({float(72 * p / 12) for p in _STANDARD_PAPER_IN_PER_FT}
                            | {72.0 / (12 * ft) for ft in (10, 20, 30, 40, 50, 60, 100)})

_Q = "\"”″"
_F = "'’′"

#: A scale note: a PAPER length in inches = a REAL length in feet[-inches].
#: Never a bare ratio, never "= 5.5'": that is how a code note's arithmetic
#: ("PTAC UNIT 3'-8" X 1'-6" = 5.5'") became a scale of 1:11.
_SCALE_RE = re.compile(
    rf"(?<![\d/.])(?:(?P<w>\d{{1,2}})\s+)?(?P<n>\d{{1,2}})(?:/(?P<d>\d{{1,3}}))?\s*[{_Q}]"
    rf"\s*=\s*(?P<ft>\d{{1,4}})\s*[{_F}]\s*(?:-?\s*(?P<inch>\d{{1,2}})\s*[{_Q}]?)?",
    re.I)

#: A note that says there is no scale.
_NTS_RE = re.compile(
    r"\bSCALE\s*:?\s*(?:N\.?\s*T\.?\s*S\.?|NONE|AS\s+(?:NOTED|INDICATED|SHOWN))"
    r"|\bN\.T\.S\.?|\bNTS\b|\bNOT\s+TO\s+SCALE\b", re.I)

#: A word that is a whole dimension and nothing else: 8'-0", 10'-4 1/2",
#: 36", 5'. Not an elevation (+60'-0", 33.37'), not a note.
_DIM_WORD_RE = re.compile(
    rf"^(?:\d{{1,3}}\s*[{_F}]\s*-?\s*\d{{1,2}}(?:\s+\d{{1,2}}/\d{{1,2}})?\s*[{_Q}]?"
    rf"|\d{{1,3}}(?:\s+\d{{1,2}}/\d{{1,2}})?\s*[{_Q}]"
    rf"|\d{{1,3}}\s*[{_F}])$")


# ── the scale note ─────────────────────────────────────────────────────────

def parse_scale_note(text: str) -> Optional[dict]:
    """{"pt_per_in": paper points per real inch, "ratio": real/paper,
    "text": the note} for the first scale note in `text`; {"nts": True, ...}
    when it says there is no scale; None when it is not a scale note."""
    text = text or ""
    for m in _SCALE_RE.finditer(text):
        n = Fraction(int(m.group("n")), int(m.group("d"))) if m.group("d") else Fraction(int(m.group("n")))
        paper = n + (int(m.group("w")) if m.group("w") else 0)
        real_in = int(m.group("ft")) * 12 + int(m.group("inch") or 0)
        if real_in <= 0 or paper <= 0:
            continue
        if m.group("w") and real_in == 12 and paper not in _STANDARD_PAPER_IN_PER_FT \
                and n in _STANDARD_PAPER_IN_PER_FT:
            paper = n                       # "5 3/16" = 1'-0"": bubble 5, scale 3/16"
        ratio = Fraction(real_in) / paper
        return {"pt_per_in": float(72 / ratio), "ratio": float(ratio),
                "text": m.group(0).strip(), "span": m.span(), "nts": False}
    m = _NTS_RE.search(text)
    if m:
        return {"pt_per_in": None, "ratio": None, "text": m.group(0).strip(),
                "span": m.span(), "nts": True}
    return None


@dataclass
class ScaleNote:
    text: str
    bbox: Tuple[float, float, float, float]
    pt_per_in: Optional[float]          # None: the note says not to scale
    ratio: Optional[float]
    nts: bool
    title: str = ""
    title_bbox: Optional[Tuple[float, float, float, float]] = None
    word_ids: Tuple[int, ...] = ()


def _union(boxes):
    boxes = list(boxes)
    return (min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes))


def text_lines(boxes: Sequence[tuple]) -> List[dict]:
    """Left-to-right words joined into lines by position: the same baseline
    (centres within 40% of the height) and a gap under 1.5 heights."""
    idx = [i for i, b in enumerate(boxes) if b[5] == "ltr"]
    idx.sort(key=lambda i: boxes[i][1])          # left to right
    lines: List[List[int]] = []
    buckets: Dict[int, List[List[int]]] = {}     # baseline band -> lines
    for i in idx:
        t, x0, y0, x1, y1, _d = boxes[i]
        h, cy = y1 - y0, (y0 + y1) / 2
        best, key = None, int(cy // 4)
        for k in (key - 1, key, key + 1):
            for L in buckets.get(k, ()):
                _, a0, b0, a1, b1, _ = boxes[L[-1]]
                hh = max(h, b1 - b0)
                if abs((b0 + b1) / 2 - cy) <= 0.4 * hh and -0.5 * hh <= x0 - a1 <= 1.5 * hh:
                    best = L
                    break
            if best is not None:
                break
        if best is None:
            best = [i]
            lines.append(best)
            buckets.setdefault(key, []).append(best)
        else:
            best.append(i)
    out = []
    for L in lines:
        L.sort(key=lambda i: boxes[i][1])
        text, spans, pos = "", [], 0
        for i in L:
            if text:
                text += " "
            spans.append((len(text), len(text) + len(boxes[i][0]), i))
            text += boxes[i][0]
        out.append({"text": text, "ids": L, "spans": spans,
                    "bbox": _union(boxes[i][1:5] for i in L)})
    return out


def find_scale_notes(boxes: Sequence[tuple], right_edge: float = math.inf) -> List[ScaleNote]:
    """Every scale note in the text layer left of `right_edge` (the title
    block), with the view title printed on the line above it."""
    lines = [L for L in text_lines(boxes) if L["bbox"][2] <= right_edge]
    notes = []
    for L in lines:
        p = parse_scale_note(L["text"])
        if not p:
            continue
        a, b = p["span"]
        ids = tuple(i for s, e, i in L["spans"] if s < b and e > a)
        bb = _union(boxes[i][1:5] for i in ids)
        h = bb[3] - bb[1]
        # the title: the nearest line above, overlapping the note across
        above = [M for M in lines if M is not L and M["bbox"][3] <= bb[1] + 0.25 * h
                 and M["bbox"][3] >= bb[1] - 3.0 * max(h, M["bbox"][3] - M["bbox"][1])
                 and M["bbox"][0] < bb[2] + 2 * h and M["bbox"][2] > bb[0] - 2 * h
                 and not parse_scale_note(M["text"])]
        title = max(above, key=lambda M: M["bbox"][3]) if above else None
        notes.append(ScaleNote(text=p["text"], bbox=bb, pt_per_in=p["pt_per_in"],
                               ratio=p["ratio"], nts=p["nts"],
                               title=title["text"] if title else "",
                               title_bbox=title["bbox"] if title else None,
                               word_ids=ids))
    return notes


# ── measuring one dimension ────────────────────────────────────────────────

def _segments(page) -> Tuple[np.ndarray, np.ndarray]:
    """(n x 4 array of x0, y0, x1, y1; n layer ids) for every straight piece."""
    segs, layers, names = [], [], {}
    for d in page.drawings:
        lid = names.setdefault(d["layer"], len(names))
        for it in d["items"]:
            if it[0] == "l":
                segs.append((it[1][0], it[1][1], it[2][0], it[2][1]))
                layers.append(lid)
    return (np.asarray(segs, dtype=float).reshape(-1, 4),
            np.asarray(layers, dtype=int))


@dataclass
class Dimension:
    text: str
    inches: float
    bbox: Tuple[float, float, float, float]
    measured_pt: Optional[float] = None
    why_not: str = ""
    #: the text runs across the sheet (its line is horizontal); None when not known
    horizontal: Optional[bool] = None

    @property
    def implied_pt_per_in(self) -> Optional[float]:
        return self.measured_pt / self.inches if self.measured_pt else None


#: THE PIECES a dimension printed with spaces falls into: 5' - 6", 7' - 8 1/2" are words of their own, and the
#: feet alone or the inches alone are no dimension anybody printed (read as two, 5'-6" measured 10% over its 5' and
#: eleven times over its 6", and the plan's scale was left to the few dimensions that happen to end in 0").
_FEET_PIECE = re.compile(rf"\d{{1,3}}\s*[{_F}](?:\s*[-\u2013\u2014])?(?:\s*\d{{1,2}})?$")
_JOINED_PIECE = re.compile(rf"(?:[-\u2013\u2014]\s*)?(?:\d{{1,2}}\s*[{_Q}]?|\d{{1,2}}/\d{{1,2}}\s*[{_Q}]|[-\u2013\u2014])$")
_JOINED_DIM = re.compile(rf"\d{{1,3}}\s*[{_F}]\s*(?:[-\u2013\u2014]\s*)?(?P<in>\d{{1,2}})(?:\s+(?P<n>\d{{1,2}})/(?P<d>\d{{1,2}}))?\s*[{_Q}]$")
_DASH = re.compile(r"[-\u2013\u2014+\u00b1]$")
#: ... and how the pieces stand: on one baseline, a space apart (in heights of the text; a space is about a quarter)
JOIN_GAP_H = 0.6
JOIN_LINE_H = 0.2
#: ... and how near the other half of a dimension is when the two are not joined: neither is a dimension then
HALF_GAP_H = 2.0
HALF_LINE_H = 0.9


def _along(box: tuple) -> Tuple[float, float, float, float]:
    """(start, end, middle across, height) of a word in its own reading direction."""
    _t, x0, y0, x1, y1, d = box[:6]
    if d in ("ltr", "rtl"):
        a, b = (x0, x1) if d == "ltr" else (-x1, -x0)
        return a, b, (y0 + y1) / 2, y1 - y0
    a, b = (y0, y1) if d == "ttb" else (-y1, -y0)
    return a, b, (x0 + x1) / 2, x1 - x0


def join_dimensions(boxes: Sequence[tuple]) -> List[tuple]:
    """`boxes` with every feet-and-inches dimension that is printed in pieces (5' - 6", 7' - 8 1/2") made ONE word at the
    place of its first piece, its box all of theirs. The list keeps its length: the other pieces stay as empty words, so an
    index means the same word before and after. A piece that is plainly a part of something (feet with a dash and no inches
    after it, inches behind a dash) and does not complete a dimension is emptied too: half a dimension is never one."""
    out = list(boxes)
    lines: Dict[tuple, List[int]] = {}
    place = {}
    for i, b in enumerate(boxes):
        t = str(b[0]).strip()
        if not t or len(t) > 8 or not (_FEET_PIECE.match(t) or _JOINED_PIECE.match(t) or _DASH.match(t)):
            continue
        s, e, c, h = place[i] = _along(b)
        if h > 0:
            lines.setdefault((b[5], int(c // 4)), []).append(i)
    if not lines:
        return out
    starts = {k: sorted(v, key=lambda i: place[i][0]) for k, v in lines.items()}

    def after(i: int) -> Optional[int]:
        """The piece that is printed right after piece i, or None."""
        s, e, c, h = place[i]
        best = None
        for band in (int(c // 4) - 1, int(c // 4), int(c // 4) + 1):
            for j in starts.get((boxes[i][5], band), ()):
                sj, ej, cj, hj = place[j]
                if j == i or sj <= s or sj < e - 0.3 * h:
                    continue
                if sj - e > JOIN_GAP_H * h:
                    break
                if abs(cj - c) <= JOIN_LINE_H * h and abs(hj - h) <= 0.25 * h and (best is None or sj < place[best][0]):
                    best = j
        return best

    nxt = {i: after(i) for i in place}
    before = {j: i for i, j in nxt.items() if j is not None}
    text = {i: str(boxes[i][0]).strip() for i in place}
    gone, used = set(), set()                       # words emptied; words that are now part of a whole dimension
    for i in place:
        if not _FEET_PIECE.match(text[i]):
            continue
        run, j = [i], nxt[i]
        while j is not None and len(run) < 5 and _JOINED_PIECE.match(text[j]):
            run.append(j)
            if re.search(rf"[{_Q}]$", text[j]):
                break
            j = nxt[j]
        said = " ".join(text[k] for k in run)
        m = _JOINED_DIM.match(said) if len(run) > 1 else None
        signed = i in before and _DASH.match(text[before[i]])          # -7' - 4 1/2" is a level, not a length
        whole = m and int(m.group("in")) < 12 and (not m.group("d") or 0 < int(m.group("n")) < int(m.group("d")))
        if whole and not signed:
            out[i] = (said, *_union(boxes[k][1:5] for k in run), *boxes[i][5:])
            gone.update(run[1:])
            used.update(run)
        elif len(run) > 1 or re.search(r"[-\u2013\u2014]$", text[i]):
            gone.update(run)
    # feet with a dash or inches printed near after them, inches with feet or a dash near before them: halves of one
    # dimension that do not stand well enough to be joined (34' - 6" on a crooked line). 34' read by itself is 1% to 40%
    # short, and enough of them near a scale that is not the drawing's would prove it.
    def part_near(i: int, side: int, wanted) -> bool:
        s, e, c, h = place[i]
        for band in range(int((c - HALF_LINE_H * h) // 4), int((c + HALF_LINE_H * h) // 4) + 1):
            for j in starts.get((boxes[i][5], band), ()):
                sj, ej, cj, hj = place[j]
                gap = sj - e if side > 0 else s - ej
                if j != i and j not in used and -0.3 * h <= gap <= HALF_GAP_H * h and abs(cj - c) <= HALF_LINE_H * h and wanted(text[j]):
                    return True
        return False
    for i in [i for i in place if i not in gone and i not in used]:
        t = text[i]
        if re.fullmatch(rf"\d{{1,3}}\s*[{_F}]", t):
            if part_near(i, 1, lambda u: _DASH.match(u) or (_JOINED_PIECE.match(u) and re.search(rf"[{_Q}]$", u))):
                gone.add(i)
        elif re.fullmatch(rf"(?:\d{{1,2}}/)?\d{{1,2}}\s*[{_Q}]", t):
            if part_near(i, -1, lambda u: re.search(rf"[-\u2013\u2014{_F}]$", u)):
                gone.add(i)
    for k in gone:
        out[k] = ("", *boxes[k][1:])
    return out


def dimension_words(boxes: Sequence[tuple], skip: frozenset = frozenset()) -> List[Tuple[int, str, float]]:
    """(word index, text read the right way round, inches) for each word
    that is a whole dimension. `boxes`: as `join_dimensions` returns them, so
    that a dimension printed in pieces is one word."""
    out = []
    for i, (t, *_rest) in enumerate(boxes):
        if i in skip:
            continue
        cand = t.strip()
        if not _DIM_WORD_RE.match(cand):
            un = pdim.unreverse(t)
            if un == t:
                continue
            cand = un.split("  ")[-1].strip()
            if not _DIM_WORD_RE.match(cand):
                continue
        f = pdim.find(cand)
        if len(f) != 1 or len(f[0].dims) != 1 or f[0].dims[0].unit != "in":
            continue
        inches = float(f[0].dims[0].value)
        if inches > 0:
            out.append((i, cand, inches))
    return out


def _axis_pieces(S: np.ndarray, horizontal: bool):
    """Indices of the pieces that run along the axis (within 0.1 degree)."""
    dx, dy = S[:, 2] - S[:, 0], S[:, 3] - S[:, 1]
    along, across = (np.abs(dx), np.abs(dy)) if horizontal else (np.abs(dy), np.abs(dx))
    return np.nonzero((along > 1.0) & (across <= np.maximum(0.05, 0.002 * along)))[0]


def _axis_arrays(S: np.ndarray, pieces: dict, horiz: bool):
    """(lo, hi, c, order, c sorted) of the pieces that run along the axis: each one's extent along
    it and its line across it, and the pieces ordered by that line. Read once per sheet and kept in
    `pieces` (measure_dimension asked for them afresh, over every piece of the sheet, for each of a
    sheet's ~500 dimensions)."""
    key = ("axis", horiz)
    got = pieces.get(key)
    if got is None:
        seg = S[pieces[horiz]]
        if horiz:
            lo, hi, c = np.minimum(seg[:, 0], seg[:, 2]), np.maximum(seg[:, 0], seg[:, 2]), (seg[:, 1] + seg[:, 3]) / 2
        else:
            lo, hi, c = np.minimum(seg[:, 1], seg[:, 3]), np.maximum(seg[:, 1], seg[:, 3]), (seg[:, 0] + seg[:, 2]) / 2
        order = np.argsort(c, kind="stable")
        got = pieces[key] = (lo, hi, c, order, c[order])
    return got


def _layer_strokes(S: np.ndarray, lay: np.ndarray, layer, horiz: bool, pieces: dict):
    """One layer's strokes, split for the terminator test, once per (layer, direction)."""
    key = ("strokes", horiz, layer)
    got = pieces.get(key)
    if got is None:
        on = S[lay == layer]
        if horiz:
            a_ax, b_ax, a_al, b_al = on[:, 1], on[:, 3], on[:, 0], on[:, 2]
        else:
            a_ax, b_ax, a_al, b_al = on[:, 0], on[:, 2], on[:, 1], on[:, 3]
        span = b_ax - a_ax
        got = pieces[key] = (on, a_ax, b_ax, a_al, b_al, span,
                             np.minimum(a_ax, b_ax), np.maximum(a_ax, b_ax), np.abs(span) > 0.05)
    return got


def measure_dimension(box: tuple, S: np.ndarray, lay: np.ndarray,
                      pieces: Dict[bool, np.ndarray]) -> Tuple[Optional[float], str]:
    """The drawn length of the dimension whose text is `box`, in points, or (None, why): dimension_span's ends apart."""
    span, why = dimension_span(box, S, lay, pieces)
    return (float(span[1] - span[0]), "") if span else (None, why)


def dimension_span(box: tuple, S: np.ndarray, lay: np.ndarray, pieces: Dict[bool, np.ndarray]
                   ) -> Tuple[Optional[Tuple[float, float, float, bool]], str]:
    """((left, right, line, horizontal), "") - the two ends of the dimension whose text is `box`, along its line, and
    the line's position across - or (None, why).

    THE LINE. A dimension's text sits on its line: above it (most CAD), or
    in a gap the line breaks around (Revit). The line is a piece parallel to
    the text that runs past both ends of it, nearest the text's foot; or two
    collinear pieces that stop either side of the text.

    THE ENDS. Where the line's terminators cross it: ticks, arrow tips and
    extension lines on the line's own layer. The OUTERMOST on each side,
    within the line, or beyond its end when the stroke touches that end - an
    arrow's tip lies past the line, which stops at the arrow's base.
    """
    _t, x0, y0, x1, y1, d = box
    horiz = d in ("ltr", "rtl")
    if horiz:
        tlo, thi, plo, phi = x0, x1, y0, y1
        foot = y1 if d == "ltr" else y0
    else:
        tlo, thi, plo, phi = y0, y1, x0, x1
        foot = x1 if d == "btt" else x0
    h = phi - plo
    if h <= 0:
        return None, "no text height"
    mid = (plo + phi) / 2
    P = pieces[horiz]
    if not len(P):
        return None, "no line"
    lo, hi, c, order, c_sorted = _axis_arrays(S, pieces, horiz)
    # the pieces whose centre line lies within 0.6 h of the text: found on the centres sorted, then
    # kept in the pieces' own order (the same indices, in the same order, the full scan gave)
    i0 = int(np.searchsorted(c_sorted, plo - 0.6 * h, side="left"))
    i1 = int(np.searchsorted(c_sorted, phi + 0.6 * h, side="right"))
    win = np.sort(order[i0:i1])
    near = win[(hi[win] >= tlo - 2 * h) & (lo[win] <= thi + 2 * h)]
    m = 0.25 * h
    cands = []                                   # (rank, lo, hi, c, layer)
    for k in near:
        if lo[k] <= tlo - m and hi[k] >= thi + m:
            off = abs(c[k] - foot)
            if off <= 0.6 * h:
                cands.append(((0, off), lo[k], hi[k], c[k], lay[P[k]]))
    for k in near:                               # broken around the text
        if not (tlo - h <= hi[k] <= tlo + m):
            continue
        for j in near:
            if j != k and lay[P[j]] == lay[P[k]] and abs(c[j] - c[k]) <= 0.3 \
                    and thi - m <= lo[j] <= thi + h and plo - 0.25 * h <= c[k] <= phi + 0.25 * h:
                cands.append(((1, abs(c[k] - mid)), lo[k], hi[j], (c[k] + c[j]) / 2, lay[P[k]]))
    if not cands:
        return None, "no dimension line"
    _r, L0, L1, cc, layer = min(cands, key=lambda z: z[0])
    # terminators: same-layer strokes that cross the line's axis
    on, a_ax, b_ax, a_al, b_al, span, ax_lo, ax_hi, long_ = _layer_strokes(S, lay, layer, horiz, pieces)
    cross = (ax_lo <= cc + 1.0) & (ax_hi >= cc - 1.0) & long_
    k = np.nonzero(cross)[0]
    if not len(k):
        return None, "no terminators"
    t = np.clip((cc - a_ax[k]) / span[k], 0.0, 1.0)
    pos = a_al[k] + t * (b_al[k] - a_al[k])
    inside = (pos >= L0 - 1.0) & (pos <= L1 + 1.0)
    beyond = ~inside & (pos >= L0 - h) & (pos <= L1 + h)
    if beyond.any():
        end = np.where(pos < L0, L0, L1)
        ex = (end, np.full_like(end, cc)) if horiz else (np.full_like(end, cc), end)
        da = np.hypot(on[k, 0] - ex[0], on[k, 1] - ex[1])
        db = np.hypot(on[k, 2] - ex[0], on[k, 3] - ex[1])
        beyond &= np.minimum(da, db) <= 1.5
    keep = inside | beyond
    marks = pos[keep]
    kk = k[keep]
    # each crossing stroke's angle to the dimension line (degrees, 0..90)
    along = np.abs(b_al[kk] - a_al[kk])
    acr = np.abs(span[kk])
    ang = np.degrees(np.arctan2(acr, along))
    centre = (tlo + thi) / 2
    lm, rm = marks < centre, marks > centre
    if not lm.any() or not rm.any():
        return None, "terminator missing on one side"
    lo_mark, hi_mark = _drawn_ticks(a_ax[k], b_ax[k], a_al[k], b_al[k], cc, L0, L1, centre, h) \
        or (float(marks[lm].min()), float(marks[rm].max()))
    left = _terminator_at(marks[lm], ang[lm], outer=lo_mark)
    right = _terminator_at(marks[rm], ang[rm], outer=hi_mark)
    return (float(left), float(right), float(cc), horiz), ""


def _drawn_ticks(a_ax: np.ndarray, b_ax: np.ndarray, a_al: np.ndarray, b_al: np.ndarray, cc: float, L0: float,
                 L1: float, centre: float, h: float) -> Optional[Tuple[float, float]]:
    """(left, right): the outermost drawn tick either side of the text, when both sides have one and the two are alike;
    None otherwise (the crossings are read as they always were). The arrays are the strokes that cross the line: their
    ends across it and along it."""
    da, dl = b_ax - a_ax, b_al - a_al
    ang = np.degrees(np.arctan2(np.abs(da), np.abs(dl)))
    long_ = np.hypot(da, dl)
    ok = (ang >= TICK_ANGLE_DEG[0]) & (ang <= TICK_ANGLE_DEG[1]) & (long_ <= TICK_MAX_H * h) & (long_ >= 0.2 * h)
    ticks = []                                    # (where it stands, its length, its angle, its slant)
    halves: Dict[tuple, List[Tuple[float, float, float, int]]] = {}
    for i in np.nonzero(ok)[0]:
        slant = 1 if da[i] * dl[i] > 0 else -1
        if abs((a_ax[i] + b_ax[i]) / 2 - cc) <= TICK_ON_LINE_PT:
            ticks.append((float((a_al[i] + b_al[i]) / 2), float(long_[i]), float(ang[i]), slant))
            continue
        for ax, al, other in ((a_ax[i], a_al[i], b_ax[i]), (b_ax[i], b_al[i], a_ax[i])):
            if abs(ax - cc) <= TICK_ON_LINE_PT:   # one half: it starts on the line and runs to one side of it
                halves.setdefault((slant, round(float(al))), []).append((float(al), float(long_[i]), float(ang[i]), 1 if other > cc else -1))
    for (slant, k), hs in halves.items():
        for p, n, g, side in hs:
            for q, m, f, across in halves.get((slant, k), []) + halves.get((slant, k + 1), []):
                if side == 1 and across == -1 or side == -1 and across == 1:
                    if abs(p - q) <= 0.3 and abs(n - m) <= TICK_ALIKE_PT and abs(g - f) <= TICK_ALIKE_DEG and n + m <= TICK_MAX_H * h:
                        ticks.append(((p + q) / 2, n + m, (g + f) / 2, slant))
    ticks = [t for t in ticks if L0 - 1.0 <= t[0] <= L1 + 1.0]
    left = sorted((t for t in ticks if t[0] < centre), key=lambda t: t[0])
    right = sorted((t for t in ticks if t[0] > centre), key=lambda t: -t[0])
    if not left or not right:
        return None
    a, b = left[0], right[0]
    if a[3] != b[3] or abs(a[1] - b[1]) > TICK_ALIKE_PT or abs(a[2] - b[2]) > TICK_ALIKE_DEG:
        return None
    return a[0], b[0]


def _terminator_at(marks: np.ndarray, ang: np.ndarray, outer: float) -> float:
    """Where one end of a dimension IS, from the crossings of its terminator strokes with the line.

    The crossings within END_CLUSTER_PT of the outermost are one terminator. A tick drawn as a FILLED SLASH
    crosses the line once per edge, either side of where it marks (on layered sets A and B 0.72 pt either
    side: the whole +1.2% those sets implied): its edges - strokes at TICK_ANGLE_DEG to the line - are read at
    their middle. An EXTENSION LINE (a stroke square to the line) marks the end where it crosses: the one
    nearest the tick's middle, or the outermost crossing when there is no tick. A single stroke, an arrow's tip
    past the line's end, a dot: the outermost crossing, as before."""
    near = np.abs(marks - outer) <= END_CLUSTER_PT
    tick = near & (ang >= TICK_ANGLE_DEG[0]) & (ang <= TICK_ANGLE_DEG[1])
    aim = float((marks[tick].min() + marks[tick].max()) / 2) if tick.sum() >= 2 else outer
    sq = near & (ang >= 90.0 - EXTENSION_SQUARE_DEG)
    if sq.any():
        m = marks[sq]
        return float(m[np.argmin(np.abs(m - aim))])
    return aim


# ── the bodies of ink ──────────────────────────────────────────────────────

def _bodies(page, S: np.ndarray, boxes: Sequence[tuple], right_edge: float,
            clear: Sequence[Tuple[float, float, float, float]] = ()):
    """(label grid, n): every body of ink left of the title block, pieces
    within MERGE_GAP_PT joined. The sheet border is not ink, and neither is
    a title bar (`clear`): a bar sits between the drawing it labels and
    whatever is below, and as ink it would join the two."""
    from scipy import ndimage
    W, H = page.width, page.height
    nx, ny = int(math.ceil(W / CELL_PT)) + 1, int(math.ceil(H / CELL_PT)) + 1
    ink = np.zeros((ny, nx), dtype=bool)
    if len(S):
        dx, dy = S[:, 2] - S[:, 0], S[:, 3] - S[:, 1]
        length = np.hypot(dx, dy)
        M = BORDER_MARGIN_PT
        xs_, ys_ = S[:, [0, 2]], S[:, [1, 3]]
        hugs_edge = ((ys_ <= M).all(1) | (ys_ >= H - M).all(1)
                     | (xs_ <= M).all(1) | (xs_ >= W - M).all(1))
        border = hugs_edge & (length >= 0.4 * min(W, H))
        S2, L2 = S[~border], length[~border]
        n = np.maximum(1, np.ceil(L2 / (CELL_PT * 0.75))).astype(int)
        cnt = n + 1
        rep = np.repeat(np.arange(len(S2)), cnt)
        starts = np.repeat(np.cumsum(cnt) - cnt, cnt)
        frac = (np.arange(int(cnt.sum())) - starts) / np.repeat(n, cnt)
        xs = S2[rep, 0] + frac * (S2[rep, 2] - S2[rep, 0])
        ys = S2[rep, 1] + frac * (S2[rep, 3] - S2[rep, 1])
        ok = (xs >= 0) & (xs < right_edge - 1.0) & (ys >= 0) & (ys < H)
        ink[(ys[ok] / CELL_PT).astype(int), (xs[ok] / CELL_PT).astype(int)] = True
    for _t, x0, y0, x1, y1, _d in boxes:
        if x1 >= right_edge - 1.0:
            continue
        ink[int(max(y0, 0) / CELL_PT):int(min(y1, H) / CELL_PT) + 1,
            int(max(x0, 0) / CELL_PT):int(min(x1, W) / CELL_PT) + 1] = True
    for x0, y0, x1, y1 in clear:
        ink[int(max(y0, 0) / CELL_PT):int(min(y1, H) / CELL_PT) + 1,
            int(max(x0, 0) / CELL_PT):int(min(x1, W) / CELL_PT) + 1] = False
    r = int(math.ceil(MERGE_GAP_PT / 2 / CELL_PT))
    grown = ndimage.binary_dilation(ink, structure=np.ones((2 * r + 1, 2 * r + 1), bool))
    lab, n = ndimage.label(grown, structure=np.ones((3, 3), bool))
    lab = np.where(ink, lab, 0)                  # a body is its ink, not its halo
    return lab, n


def _bbox_of(lab, n):
    from scipy import ndimage
    out = {}
    for i, sl in enumerate(ndimage.find_objects(lab), start=1):
        if sl is None:
            continue
        ys, xs = sl
        out[i] = (xs.start * CELL_PT, ys.start * CELL_PT, xs.stop * CELL_PT, ys.stop * CELL_PT)
    return out


# ── viewports ──────────────────────────────────────────────────────────────

@dataclass
class Viewport:
    bbox: Tuple[float, float, float, float]          # the drawing and its title bar
    drawing_bbox: Tuple[float, float, float, float]
    title: str = ""
    note: Optional[ScaleNote] = None
    dimensions: List[Dimension] = field(default_factory=list)
    agreeing: int = 0
    verified: bool = False
    pt_per_in: Optional[float] = None                # set ONLY when verified or borrowed
    refusal: str = ""
    body: int = 0                                    # label of its ink in Sheet.labels
    #: set ONLY by `borrow`: where the scale came from. `verified` stays False
    #: - the drawing's own dimensions did not back a note - and a borrowed
    #: scale is never lent on (`borrow` lends only a viewport's own).
    borrowed: Optional[dict] = None
    #: where a verified scale was READ: "title bar" (the view's own note), "title block" (the sheet's SCALE
    #: field, on a sheet with one dimensioned plan, backed by that plan's dimensions) or "dimensions" (no note
    #: at all: proven by the dimensions alone, `dims_only_scale`). Empty when not verified.
    scale_from: str = ""
    #: the standard scale a "dimensions" viewport was proven at, written as a note ('1/4" = 1'-0"')
    derived_text: str = ""

    @property
    def scale_text(self) -> str:
        return self.note.text if self.note else self.derived_text

    def real_inches(self, pt: float) -> float:
        """A paper length in points as real inches. Refuses a viewport with
        no verified and no borrowed scale by raising: there is no scale to
        use."""
        if not self.pt_per_in or not (self.verified or self.borrowed):
            raise ValueError(f"no verified scale for this viewport: {self.refusal}")
        return pt / self.pt_per_in


def verify(note: Optional[ScaleNote], dims: Sequence[Dimension]) -> Tuple[bool, int, str]:
    """(verified, agreeing, refusal) for a note against measured dimensions."""
    if note is None:
        return False, 0, "no scale note in the text layer inside this viewport"
    if note.nts or not note.pt_per_in:
        return False, 0, f"the note says there is no scale ({note.text})"
    measured = [d for d in dims if d.implied_pt_per_in]
    imp = [d.implied_pt_per_in for d in measured]
    agree = [d for d in measured if abs(d.implied_pt_per_in / note.pt_per_in - 1) <= AGREE_TOL]
    if len(agree) < MIN_AGREEING:
        return False, len(agree), (f"only {len(agree)} of {len(imp)} measured printed dimensions agree with "
                                   f"{note.text} within {AGREE_TOL:.1%} (need {MIN_AGREEING})")
    # Copies count, but not as different evidence: this viewport's OWN
    # agreeing dimensions must print at least MIN_DISTINCT different values.
    values = {round(d.inches * 16) for d in agree}      # to 1/16": 36" == 3'-0"
    if len(values) < MIN_DISTINCT:
        return False, len(agree), (f"{len(agree)} dimensions agree with {note.text} but all read "
                                   f"{agree[0].text}; {MIN_DISTINCT} different values needed")
    rival = 0
    for v in imp:
        if abs(v / note.pt_per_in - 1) <= 2 * RIVAL_TOL:
            continue
        rival = max(rival, sum(1 for u in imp if abs(u / v - 1) <= RIVAL_TOL))
    near_note = sum(1 for u in imp if abs(u / note.pt_per_in - 1) <= RIVAL_TOL)
    if rival > near_note:
        return False, len(agree), (f"{rival} measured dimensions imply another scale, more than "
                                   f"the {near_note} that sit near {note.text}")
    # The MIDDLE of the dimensions near the note must itself be within AGREE_TOL of it: a plot 0.6% off its
    # note still puts three rounded dimensions inside 0.5% (found by the generated-set property), never its
    # middle.
    mid = _middle([u for u in imp if abs(u / note.pt_per_in - 1) <= DIMS_ONLY_BAND])
    if abs(mid / note.pt_per_in - 1) > MIDDLE_TOL:
        return False, len(agree), (f"the middle of the {near_note} dimensions near {note.text} is "
                                   f"{mid / note.pt_per_in - 1:+.2%} off it")
    return True, len(agree), ""


def _middle(xs: Sequence[float]) -> float:
    xs = sorted(xs)
    n = len(xs)
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2


@dataclass
class Sheet:
    viewports: List[Viewport]
    labels: np.ndarray
    width: float
    height: float

    def at(self, x: float, y: float) -> Optional[Viewport]:
        """The viewport whose drawing holds (x, y): the ink there, or failing
        that the drawing whose box holds it. None outside every drawing - a
        point is never scaled by a neighbouring view."""
        i, j = int(y / CELL_PT), int(x / CELL_PT)
        if 0 <= i < self.labels.shape[0] and 0 <= j < self.labels.shape[1]:
            body = int(self.labels[i, j])
            for v in self.viewports:
                if body and v.body == body:
                    return v
        hits = [v for v in self.viewports
                if v.drawing_bbox[0] <= x <= v.drawing_bbox[2] and v.drawing_bbox[1] <= y <= v.drawing_bbox[3]]
        return hits[0] if len(hits) == 1 else None


def proven_ppi(sheet) -> Optional[float]:
    """Points per inch of the sheet's PLAN, when it is proven for the whole sheet: one value among the verified drawings, and no
    drawing half as large as the largest of them left unproven (the plan itself, beside a detail that is proven)."""
    area = lambda v: (v.drawing_bbox[2] - v.drawing_bbox[0]) * (v.drawing_bbox[3] - v.drawing_bbox[1])  # noqa: E731
    known = [v for v in sheet.viewports if v.verified and v.pt_per_in]
    if not known or len({round(v.pt_per_in, 4) for v in known}) != 1:
        return None
    if any(area(v) >= 0.5 * max(map(area, known)) for v in sheet.viewports if v not in known):
        return None
    return float(known[0].pt_per_in)


def one_plan_scale(sheet) -> Optional[Tuple[float, str]]:
    """(points per inch, where it was read) of a sheet that draws ONE plan, proven for the whole sheet (proven_ppi). None as well
    when a second drawing is half as large as the largest: two floors on one sheet are not one floor, whatever their scale."""
    ppi = proven_ppi(sheet)
    if ppi is None:
        return None
    area = lambda v: (v.drawing_bbox[2] - v.drawing_bbox[0]) * (v.drawing_bbox[3] - v.drawing_bbox[1])  # noqa: E731
    views = sorted(sheet.viewports, key=area, reverse=True)
    if len(views) > 1 and area(views[1]) >= 0.5 * area(views[0]):
        return None
    return (ppi, str(views[0].scale_from or "")) if views[0].verified else None


def claimed_viewport(drawing_bbox, notes: Sequence[ScaleNote], dims: Sequence[Dimension],
                     body: int = 0) -> Viewport:
    """The viewport for one drawing and the title bars that claim it. Bars
    that print different scales refuse it: which note governs the drawing is
    the question that cannot be guessed. Bars that print the same scale (two
    views drawn close enough to join) give one viewport at that scale."""
    bars = [_union([x.bbox] + ([x.title_bbox] if x.title_bbox else [])) for x in notes]
    vbox = _union([drawing_bbox] + bars)
    title = " / ".join(x.title for x in notes)
    distinct = {round(x.pt_per_in, 6) if x.pt_per_in else None for x in notes}
    if len(distinct) > 1:
        return Viewport(bbox=vbox, drawing_bbox=drawing_bbox, title=title, note=notes[0],
                        dimensions=list(dims), body=body,
                        refusal="claimed by title bars with different scales: "
                        + "; ".join(x.text for x in notes))
    ok, agree, why = verify(notes[0], dims)
    return Viewport(bbox=vbox, drawing_bbox=drawing_bbox, title=title, note=notes[0],
                    dimensions=list(dims), agreeing=agree, verified=ok,
                    pt_per_in=notes[0].pt_per_in if ok else None, refusal=why, body=body,
                    scale_from="title bar" if ok else "")


def scale_text_of(pt_per_in: float) -> str:
    """A standard scale written as a note: 1.5 -> '1/4" = 1'-0"', 0.6 -> '1" = 10'-0"'."""
    paper = Fraction(pt_per_in * 12 / 72).limit_denominator(64)
    if paper >= 1 / 8 or paper in _STANDARD_PAPER_IN_PER_FT:
        return f'{paper}" = 1\'-0"'
    return f'1" = {round(72 / pt_per_in / 12)}\'-0"'


def dims_only_scale(dims: Sequence[Dimension]) -> Tuple[Optional[float], int, str]:
    """(pt_per_in, agreeing, refusal): the ONE standard scale a drawing's own dimensions prove, with no note
    to check them against - or None and why not. Every condition of DIMS_ONLY_* must hold, and no second
    standard scale may hold a cluster of its own."""
    measured = [d for d in dims if d.implied_pt_per_in]
    if not measured:
        return None, 0, "no printed dimension could be measured to prove a scale without a note"
    best, tried = None, []
    for s in STANDARD_PT_PER_IN:
        agree = [d for d in measured if abs(d.implied_pt_per_in / s - 1) <= AGREE_TOL]
        if not agree:
            continue
        tried.append((len(agree), s, agree))
    if not tried:
        return None, 0, (f"none of its {len(measured)} measured printed dimensions is within {AGREE_TOL:.1%} of a "
                         f"standard scale")
    tried.sort(key=lambda z: -z[0])
    n, s, agree = tried[0]
    txt = scale_text_of(s)

    def no(why):
        return None, n, f"its dimensions alone do not prove {txt}: {why}"
    if n < DIMS_ONLY_MIN:
        return no(f"{n} agree within {AGREE_TOL:.1%}, {DIMS_ONLY_MIN} needed")
    values = {round(d.inches * 16) for d in agree}      # to 1/16": 36" == 3'-0"
    if len(values) < DIMS_ONLY_DISTINCT:
        return no(f"{len(values)} different values among them, {DIMS_ONLY_DISTINCT} needed")
    h = sum(1 for d in agree if d.horizontal is True)
    v = sum(1 for d in agree if d.horizontal is False)
    if min(h, v) < DIMS_ONLY_PER_AXIS:
        return no(f"{h} run across the sheet and {v} up it, {DIMS_ONLY_PER_AXIS} each way needed")
    band = [d.implied_pt_per_in for d in measured if abs(d.implied_pt_per_in / s - 1) <= DIMS_ONLY_BAND]
    mid = _middle(band)
    if abs(mid / s - 1) > MIDDLE_TOL:
        return no(f"the middle of the {len(band)} dimensions near it is {mid / s - 1:+.2%} off it")
    for n2, s2, agree2 in tried[1:]:
        if n2 >= MIN_AGREEING and len({round(d.inches * 16) for d in agree2}) >= MIN_DISTINCT:
            return no(f"{n2} dimensions agree with {scale_text_of(s2)} as well")
    return s, n, ""


def bar_zone(nt: ScaleNote) -> Tuple[float, float, float, float]:
    """The title bar around a note: the note, its title, the underline
    between them and the numbered bubble at their left."""
    boxes = [nt.bbox] + ([nt.title_bbox] if nt.title_bbox else [])
    x0, y0, x1, y1 = _union(boxes)
    h = max(b[3] - b[1] for b in boxes)
    return (x0 - 3.0 * h, y0 - 0.75 * h, x1 + 0.5 * h, y1 + 0.75 * h)


def read_sheet(page) -> Sheet:
    """Every viewport on a PlanPage, each with its note, its measured
    dimensions, and a verified scale or the reason there is none."""
    from lib.plan_sheet_edge import of_page, within
    where = of_page(page, [tuple(r) for r in _segments(page)[0]])
    every, page = page.directed_word_boxes, within(page)
    S, lay = _segments(page)
    boxes, right = page.directed_word_boxes, where.box[2]
    notes = find_scale_notes(boxes, right_edge=right)
    note_words = frozenset(i for n in notes for i in n.word_ids)
    zones = {id(nt): bar_zone(nt) for nt in notes}
    lab, n = _bodies(page, S, boxes, right, clear=list(zones.values()))
    bb = _bbox_of(lab, n)

    def body_at(x, y):
        i, j = int(y / CELL_PT), int(x / CELL_PT)
        if 0 <= i < lab.shape[0] and 0 <= j < lab.shape[1]:
            return int(lab[i, j])
        return 0

    def body_of_box(b):
        votes = Counter()
        for yy in np.arange(b[1], b[3] + 0.1, CELL_PT):
            for xx in np.arange(b[0], b[2] + 0.1, CELL_PT):
                k = body_at(xx, yy)
                if k:
                    votes[k] += 1
        return votes.most_common(1)[0][0] if votes else 0

    def drawing_sized(k):
        x0, y0, x1, y1 = bb[k]
        return x1 - x0 >= DRAWING_MIN_PT and y1 - y0 >= DRAWING_MIN_PT

    # Which drawing each title bar labels: the first drawing-sized body met
    # going straight UP from the bar, across the bar's width. Never sideways
    # and never down, and never by distance to a note.
    claims: Dict[int, List[ScaleNote]] = {}
    unclaimed_notes: List[ScaleNote] = []
    for nt in notes:
        z = zones[id(nt)]
        j0, j1 = max(int(z[0] / CELL_PT), 0), min(int(z[2] / CELL_PT) + 1, lab.shape[1])
        target = 0
        for i in range(min(int(z[1] / CELL_PT), lab.shape[0]) - 1, -1, -1):
            row = Counter(int(k) for k in lab[i, j0:j1] if k and drawing_sized(int(k)))
            if row:
                target = row.most_common(1)[0][0]
                break
        if target:
            claims.setdefault(target, []).append(nt)
        else:
            unclaimed_notes.append(nt)

    # (a dimension printed in pieces is one word from here on; the pieces keep their places in the list)
    words = join_dimensions(boxes)
    dims_all = dimension_words(words, skip=note_words)
    pieces = {True: _axis_pieces(S, True), False: _axis_pieces(S, False)} if len(S) else {True: np.zeros(0, int), False: np.zeros(0, int)}
    by_body: Dict[int, List[Dimension]] = {}
    measured_cache = {}
    for i, text, inches in dims_all:
        b = words[i]
        k = body_of_box(b[1:5])
        if not k:
            continue
        by_body.setdefault(k, [])
        if i not in measured_cache:
            measured_cache[i] = measure_dimension(b, S, lay, pieces) if len(S) else (None, "no linework")
        mpt, why = measured_cache[i]
        by_body[k].append(Dimension(text=text, inches=inches, bbox=b[1:5], measured_pt=mpt, why_not=why,
                                    horizontal=b[5] in ("ltr", "rtl")))

    vps: List[Viewport] = []
    for k, nts in claims.items():
        vps.append(claimed_viewport(bb[k], nts, by_body.get(k, []), body=k))
    claimed = set(claims)
    # The title block's SCALE field governs a drawing only on a SINGLE-PLAN sheet: no view prints a note of its
    # own, and ONE unclaimed drawing holds dimensions enough to check it. It must print one scale ("AS NOTED" is
    # none), and that drawing's own dimensions must back it (`verify`).
    block = [nt for nt in find_scale_notes([b for b in every if (b[1] >= right - 1.0 if where.side in (None, "right")
                                                                else not where.holds((b[1] + b[3]) / 2, (b[2] + b[4]) / 2))]) if not nt.nts]
    block_scales = {round(nt.pt_per_in, 6) for nt in block}
    loose = [k for k in sorted(bb) if k not in claimed and drawing_sized(k)]
    dimensioned = [k for k in loose
                   if sum(1 for d in by_body.get(k, []) if d.measured_pt) >= MIN_AGREEING]
    sheet_note = block[0] if (len(block_scales) == 1 and not notes and len(dimensioned) == 1) else None
    for k in loose:
        dims_k = by_body.get(k, [])
        if sheet_note is not None and k == dimensioned[0]:
            ok, agree, why = verify(sheet_note, dims_k)
            # no title: the line above a title block's SCALE field is a date or a stamp, never the drawing's name
            vps.append(Viewport(bbox=bb[k], drawing_bbox=bb[k], title="", note=sheet_note,
                                dimensions=dims_k, agreeing=agree, verified=ok,
                                pt_per_in=sheet_note.pt_per_in if ok else None,
                                refusal=("" if ok else f"the title block's {sheet_note.text}: {why}"), body=k,
                                scale_from="title block" if ok else ""))
            continue
        why = "no title bar with a scale note in the text layer labels this drawing"
        ppi, agree, why2 = dims_only_scale(dims_k)
        if ppi and block_scales and round(ppi, 6) not in block_scales:
            ppi, why2 = None, (f"its dimensions prove {scale_text_of(ppi)}; the title block prints "
                               + "; ".join(nt.text for nt in block))
        if ppi:
            vps.append(Viewport(bbox=bb[k], drawing_bbox=bb[k], dimensions=dims_k, agreeing=agree,
                                verified=True, pt_per_in=ppi, body=k, scale_from="dimensions",
                                derived_text=scale_text_of(ppi)))
        else:
            vps.append(Viewport(bbox=bb[k], drawing_bbox=bb[k], dimensions=dims_k, agreeing=agree,
                                refusal=f"{why}; {why2}", body=k))
    for nt in unclaimed_notes:
        vps.append(Viewport(bbox=_union([nt.bbox] + ([nt.title_bbox] if nt.title_bbox else [])),
                            drawing_bbox=nt.bbox, title=nt.title, note=nt,
                            refusal="no drawing found above this title bar"))
    vps.sort(key=lambda v: (v.bbox[1], v.bbox[0]))
    return Sheet(viewports=vps, labels=lab, width=page.width, height=page.height)


#: a drawing this much of the sheet's largest, each way, can be a floor's plan (one at half the scale is a half)
_A_PLAN_BESIDE = 0.3


def captions_without_scale(page, sheet: Sheet, a_caption) -> List[str]:
    """The captions of the drawings that print no scale of their own: for each drawing without a title, the nearest line under or over it
    that `a_caption` says is one, lettered like the sheet's other captions; and a second one beside the title of a drawing, where two
    drawings are read as one body."""
    notes = [v.note for v in sheet.viewports if v.note is not None and v.title and v.note.title_bbox]
    taken = [n.title_bbox for n in find_scale_notes(page.directed_word_boxes) if n.title_bbox]
    lines = [dict(L, h=L["bbox"][3] - L["bbox"][1]) for L in text_lines(page.directed_word_boxes) if L["bbox"] not in taken and a_caption(L["text"])]
    size = sorted(n.title_bbox[3] - n.title_bbox[1] for n in notes) or sorted(b[4] - b[2] for b in page.directed_word_boxes)
    lines = [L for L in lines if L["h"] >= 0.75 * size[len(size) // 2]] if size else []
    wide, high = (max((v.drawing_bbox[k + 2] - v.drawing_bbox[k] for v in sheet.viewports), default=0) for k in (0, 1))
    out, used = [], []
    for v in sheet.viewports:
        x0, y0, x1, y1 = v.drawing_bbox
        if v.title or x1 - x0 < _A_PLAN_BESIDE * wide or y1 - y0 < _A_PLAN_BESIDE * high:
            continue
        near = []
        for L in lines:
            a0, b0, a1, b1 = L["bbox"]
            under, over = b0 - y1, y0 - b1
            if x0 <= (a0 + a1) / 2 <= x1 and not any(L is u for u in used) and (-4 * L["h"] <= under <= max(6 * L["h"], 72.0) or -4 * L["h"] <= over <= max(6 * L["h"], 72.0)):
                near.append((min(abs(under), abs(over)), L["bbox"], L))
        if near:
            used.append(min(near, key=lambda n: n[:2])[2])
            out.append(used[-1]["text"])
    for n in notes:
        a0, b0, a1, b1 = n.title_bbox
        for L in lines:
            c0, d0, c1, d1 = L["bbox"]
            if abs((b0 + b1) - (d0 + d1)) / 2 <= b1 - b0 and (c0 > a1 or c1 < a0) and not any(L is u for u in used) and sheet.at((c0 + c1) / 2, d0 - 6 * L["h"]) is not None:
                used.append(L)
                out.append(L["text"])
    return out


# ── a borrowed scale (Roy, ruling 5, 2026-10-28) ─────────────────────────
#
# "M/P borrow the A sheet's verified scale only when registration to it is
# usable." The M and P plans of 588 Boyland carry the architectural plan as
# a screened underlay and print almost no dimension of their own (M-100 to
# M-106: 0 to 6 measured, none agreeing), so their own note never verifies.
# A registration is a TRANSLATION ONLY (plan_registration: the underlay is
# the same drawing placed twice), so hundreds of corners matching within an
# inch after a pure shift ARE the evidence that the two sheets share a paper
# scale - the scale the architectural viewport's own dimensions verified.
#
# What makes it a borrow and not an assumption, each a condition that fails:
#   1. only M or P borrows, and only from A (sheet numbers);
#   2. the registration is USABLE BY THE ONE OFFSET RULE (Roy, ruling 63:
#      "one function, T3's rule (single best peak agreeing with the exact
#      1pt search, >=8 anchors) for all pairs, with each pair's margin shown
#      on its row"): plan_sheet.register_offset - R1 the offset is within one
#      match radius of the exact census' best peak, R2 no second peak ties
#      it, R3 >= MIN_ANCHORS. A registration that register_offset did not
#      judge (no census peaks on it) lends nothing. The roof's old wrong
#      peak (108 of 239, 32pt from the best) and M-106 on A-105.01 (9pt from
#      its best peak) are refused by R1. Its margin rides in the provenance;
#   3. the lender viewport VERIFIED ON ITS OWN DIMENSIONS - never a borrowed
#      scale, never an unverified one (A-105.x's 3/32" BULKHEAD PLAN);
#   4. more than half of the matched anchors join ONE lender viewport to ONE
#      viewport of the borrower: that is the drawing that borrows;
#   5. the shift bounds the scale: two anchors D apart that both match within
#      r after a pure shift differ in scale by at most 2r/D. That bound, over
#      the anchors of the joined views, must be inside AGREE_TOL;
#   6. a note the borrower prints in its text layer must agree with the
#      lent scale (a contradiction refuses), and a note that says there is
#      no scale refuses. A borrower with no note in its text layer (the P
#      sheets' SHX title bars) borrows: that is the case the ruling is for.
# A borrower viewport that verified on its own keeps its own scale.

BORROWERS = ("M", "P")
LENDERS = ("A",)


def _discipline(sheet_number: str) -> str:
    m = re.match(r"^\s*([A-Z]+)[-.]", (sheet_number or "").upper())
    return m.group(1) if m else ""


def _vp_brief(v: Optional[Viewport]) -> Optional[dict]:
    if v is None:
        return None
    return {"title": v.title, "note": v.scale_text, "verified": v.verified,
            "agreeing": v.agreeing, "pt_per_in": v.pt_per_in}


def borrow(borrower_number: str, borrower: Sheet, lender_number: str, lender: Sheet,
           registration: dict, lender_pts, borrower_pts) -> Tuple[Optional[Viewport], dict]:
    """(the borrower's scaled viewport or None, the scale result).

    `registration` is plan_sheet.register_offset(lender's sheet, borrower's
    sheet) - the one offset rule (ruling 63);
    `lender_pts` / `borrower_pts` are its matched anchors, pairwise
    (plan_sheet.matched_anchors). The result always names the sheet, the
    status - "own" | "borrowed" | "refused" - and why not, and for a borrow
    the provenance: the lender's sheet and viewport and the registration's
    evidence. The rules are the block above, in order."""
    from lib.plan_registration import ANCHOR_MATCH_RADIUS_IN
    reg_keys = ("dx", "dy", "anchors", "best_peak_anchors", "best_peak",
                "second_peak_anchors", "second_peak", "margin", "offset_from_best_pt",
                "rms_in", "max_in", "sweep", "usable", "refused",
                "corners_arch", "corners_other", "anchor_fraction")
    out: Dict[str, object] = {
        "sheet": borrower_number, "status": "refused", "pt_per_in": None, "viewport": None,
        "from": {"sheet": lender_number, "viewport": None},
        "registration": {k: registration.get(k) for k in reg_keys}, "why": ""}

    def refuse(why):
        out["why"] = why
        return None, out

    # 1
    if _discipline(borrower_number) not in BORROWERS or _discipline(lender_number) not in LENDERS:
        return refuse(f"only {'/'.join(BORROWERS)} sheets borrow, and only from "
                      f"{'/'.join(LENDERS)}: {borrower_number} from {lender_number}")
    # 2
    if "offset_from_best_pt" not in registration or "second_peak_anchors" not in registration:
        return refuse(f"the registration to {lender_number} was not judged by the one offset "
                      f"rule (plan_sheet.register_offset): no exact-census peaks on it")
    if not registration.get("usable"):
        return refuse(f"the registration to {lender_number} is not usable: "
                      f"{registration.get('refused') or 'refused'}")
    A = np.asarray(lender_pts, dtype=float).reshape(-1, 2)
    B = np.asarray(borrower_pts, dtype=float).reshape(-1, 2)
    if not len(A) or len(A) != len(B):
        return refuse("no matched anchors to place the borrow")
    # 4: which drawing joins which
    keys = []
    vps = {}
    for (ax, ay), (bx, by) in zip(A, B):
        va, vb = lender.at(float(ax), float(ay)), borrower.at(float(bx), float(by))
        if va is None or vb is None:
            keys.append(None)
            continue
        vps[id(va)], vps[id(vb)] = va, vb
        keys.append((id(va), id(vb)))
    pairs = Counter(k for k in keys if k is not None)
    if not pairs:
        return refuse("no matched anchor lies in a drawing on both sheets")
    (ka, kb), n = pairs.most_common(1)[0]
    va, vb = vps[ka], vps[kb]
    out["viewport"] = _vp_brief(vb)
    out["from"] = {"sheet": lender_number, "viewport": _vp_brief(va)}
    out["anchors_in_view"], out["anchors_matched"] = n, len(A)
    if 2 * n <= len(A):
        return refuse(f"the matched anchors do not join one drawing to one: the most, {n} of "
                      f"{len(A)}, join {va.title or 'an untitled view'} to "
                      f"{vb.title or 'an untitled view'}")
    if vb.verified:
        out.update(status="own", pt_per_in=vb.pt_per_in)
        return vb, out
    # 3
    if not va.verified or va.borrowed or not va.pt_per_in:
        return refuse(f"{lender_number}'s {va.title or 'untitled view'} has no scale of its own "
                      f"to lend: {va.refusal or 'its scale is borrowed'}")
    # 5
    sel = np.array([k == (ka, kb) for k in keys])
    a_in, b_in = A[sel], B[sel]
    shift = np.array([registration.get("dx", 0.0), registration.get("dy", 0.0)], dtype=float)
    r_pt = max(float(np.hypot(*(b_in - (a_in + shift)).T).max()), 1e-9)
    span = float((a_in.max(0) - a_in.min(0)).max())
    bound = 2 * r_pt / span if span else math.inf
    out["scale_bound"] = round(bound, 5)
    if bound > BORROW_BOUND_TOL:
        return refuse(f"the shift bounds the scale only to {bound:.1%} (worst anchor "
                      f"{r_pt:.2f}pt over {span:.0f}pt); {BORROW_BOUND_TOL:.0%} needed")
    # 6
    if vb.note is not None:
        if vb.note.nts or not vb.note.pt_per_in:
            return refuse(f"{borrower_number}'s view says it has no scale ({vb.note.text})")
        if vb.note.pt_per_in and abs(vb.note.pt_per_in / va.pt_per_in - 1) > AGREE_TOL:
            return refuse(f"{borrower_number} prints {vb.note.text}; {lender_number}'s "
                          f"{va.title or 'view'} verifies {va.scale_text}: they contradict")
    prov = {"sheet": lender_number, "viewport": va.title, "note": va.scale_text,
            "agreeing": va.agreeing, "anchors_in_view": n, "anchors_matched": len(A),
            "margin": registration.get("margin"),
            "scale_bound": out["scale_bound"], "match_radius_in": ANCHOR_MATCH_RADIUS_IN,
            "registration": out["registration"]}
    lent = replace(vb, pt_per_in=va.pt_per_in, borrowed=prov)
    out.update(status="borrowed", pt_per_in=va.pt_per_in)
    return lent, out


__all__ = ["BORROWERS", "LENDERS", "borrow", "AGREE_TOL", "MIN_AGREEING", "MIN_DISTINCT", "ScaleNote", "Dimension", "Viewport", "Sheet",
           "parse_scale_note", "find_scale_notes", "text_lines", "dimension_words", "join_dimensions", "dims_only_scale",
           "scale_text_of", "STANDARD_PT_PER_IN", "RIVAL_TOL", "BORROW_BOUND_TOL", "MIDDLE_TOL",
           "measure_dimension", "verify", "claimed_viewport", "read_sheet", "proven_ppi", "one_plan_scale"]
