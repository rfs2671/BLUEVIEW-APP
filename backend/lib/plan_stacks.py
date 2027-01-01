"""PLUMBING STACKS: where each riser and stack is, in architectural coordinates.

Roy's spec (lane T4, 2026-10-28): "locate stacks (circles at leader ends,
split-circle tags) on P plans, register to A by title-level pairing, cross-
check against the riser diagram counts." The output feeds clash v1 (lane C1:
a stack footprint inside a shear-wall or braced-frame polygon).

── WHAT A STACK IS ON A PLUMBING PLAN ────────────────────────────────────

A SPLIT-CIRCLE TAG - a circle cut by its horizontal diameter, the system
letter above (S sanitary, V vent, ST storm, W water) and the stack number
below - with a LEADER drawn from its rim to an arrowhead. The stack is the
PIPE CIRCLE at the leader's end: a closed circle drawn on a pipe layer
(P-Pipe-*), the pipe seen end-on. One tag may carry several leaders (W-4 on
P-103.00 points at two risers), so a tag is one ID and one or more stacks.

Only the plumbing sheet's OWN drawing is read: a layer bound from an xref
(AutoCAD's "|" in the layer name, or XREF / X- prefixed) is the architectural
underlay or a pasted notes block - the legend's sample tag lives there and
is never a stack.

── THE TAG TEXT IS SHX STROKES, NOT TEXT ─────────────────────────────────

The letters are vector strokes. Each half is drawn from its own strokes onto
a clean canvas and read by the OCR engine (lib.plan_ocr, not changed here).
One read of a lone SHX digit is unreliable - measured 2026-10-28 on P-204.00
a "3" read as 5 and a "2" as 7. So reads are VOTED BY GLYPH: the same glyph
of one font at one size is the same strokes, so every half with identical
strokes (its `signature`) is one glyph, and its label is the reading that
wins at least twice the votes of any other AND at least half of the
renderings tried. Otherwise the half is UNREAD, and so is the tag - never
the likeliest guess.

── WHICH ARCHITECTURAL PLAN, AND WHERE ON IT ─────────────────────────────

FLOOR IDENTITY COMES ONLY FROM THE SHEET NUMBER AND THE TITLE LEVEL, NEVER
FROM REGISTRATION FIT (operator rule 2026-10-26; the pairing matrix found no
fit measure that separates floors). `pair_by_title_level`: both titles must
parse to the same single level, and the series' number offset (P-2xx = A+1,
P-1xx = A+0) must be the one a strict majority of the series' level-matched
sheets hold; a sheet that breaks it, or whose title does not parse, REFUSES.
An architect who draws floors 4 to 6 on one sheet saves two numbers there and a
discipline with one sheet a floor runs away from him by two: a series that holds
ONE offset in ALL its sheets once those are counted keeps this rule and pairs.

A BELOW-SLAB PLAN lies under the storey whose slab its title names, or under the
lowest storey the set draws. It IS NOT A STOREY (Roy, as-built answer 117, 2026-10-30): "There
is no cellar. P-200 ("FIRST UNDERGROUND FLOOR") is the under-slab plumbing plan
below the first-floor slab, not a storey." A plumbing plan whose title says
UNDERGROUND / BELOW SLAB / UNDER SLAB (`below_slab_title`) has level BELOW_SLAB:
no storey, no apartments, no area or floor counts. There it pairs to the FIRST-FLOOR
architectural plan's footprint, for the registration offset only (the series'
number offset does not apply: P-200 is the sheet below the series' first
floor). Its rows carry `level: "BELOW_SLAB"` and no `space`, so nothing reads a
stack drawn under the slab as standing in a first-floor apartment. This
reading lives HERE, not in plan_search._title_level, the count gate's own
title reader: teaching that one a new level would move the gate.

Registration is used ONLY for the offset of a pair already decided, through
ONE function every discipline pair shares (operator ruling 63, 2026-10-28):
plan_sheet.register_offset - a single best peak agreeing with the exact 1pt
search, at least MIN_ANCHORS anchors, and NO tuned ratio threshold; the
pair's margin (best / second peak) is shown on every row, never compared.
(superseded in part by Roy's pass-13 scope ruling (2026-11-04): register_offset R4 now refuses under the
confidence floors, failing closed, and the anchor fraction is shown too.)

Pure: no database, no network. Pages come in as lib.plan_page.PlanPage (or
anything with `.drawings`), page dicts as the index rows.
"""
from __future__ import annotations

import functools
import hashlib
import threading
import io
import logging
import math
import queue
import re
from collections import Counter, defaultdict
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from lib import plan_parts as PARTS
from lib import plan_riser_tags as RT
from lib import plan_sheet_kind as _KIND
from lib.plan_lineup import scale_of
from lib.plan_text import sheet_letters

logger = logging.getLogger(__name__)

#: the collection C1 reads (design: one document per stack, per track; see
#: `stack_rows`). Nothing in this module writes it.
COLLECTION = "plan_stacks"
ROW_VERSION = 2

# ── what the sheet's own drawing is ────────────────────────────────────────

#: An xref-bound layer: "X-FLOOR PLANS 6.16.2026|A-Stairs", "XREF",
#: "X-(24X36)-(P-200) Sanitary & Storm Notes|P-TEXT".
_XREF_LAYER = re.compile(r"\||^XREF\b|^X-", re.I)
#: The pipe a stack is: a circle on one of these is the pipe seen end-on.
#: Two ways of naming it: the pipe first and what it carries after ("P-PIPE-SSWR"), and the national CAD standard's, what it
#: carries first and the pipe after ("P-SANR-PIPE", "P-SANR-VENT", "P-DOMW-CPIP", "P-STRM-RISR").
PIPE_LAYER = re.compile(r"^P-(?:PIPE-|(?!ANNO|PIPE)[A-Z]{3,4}-(?:PIPE|VENT|[CHR]PIP|RISR)(?![A-Z]))", re.I)

#: What the pipe layer says the pipe carries. First match wins.
_LAYER_SYSTEM = (
    (re.compile(r"SSWR-VENT", re.I), "vent"),
    (re.compile(r"^P-[A-Z]{3,4}-VENT(?![A-Z])|^P-VENT-", re.I), "vent"),
    (re.compile(r"SSWR|^P-SAN[RA]?-", re.I), "sanitary"),
    (re.compile(r"STRM", re.I), "storm"),
    (re.compile(r"DOMH-RCRC|-RPIP(?![A-Z])", re.I), "hot water return"),
    (re.compile(r"DOMH|-HPIP(?![A-Z])", re.I), "hot water"),
    (re.compile(r"DOMC|-CW-|-CPIP(?![A-Z])", re.I), "cold water"),
    (re.compile(r"NGAS|GAS", re.I), "gas"),
)
#: What the tag's letter says the stack is (P-001.00's legend; on the PL
#: set W is the domestic HOT water riser group - P-300.00 pairs every W-n
#: with a CW-n - and each W tag's leaders reach hot water and its return).
TAG_SYSTEM = {"S": "sanitary", "V": "vent", "ST": "storm", "W": "hot water",
              "CW": "cold water", "G": "gas"}
#: Which pipe systems a tag letter may point at.
TAG_POINTS_AT = {"S": {"sanitary"}, "V": {"vent"}, "ST": {"storm"},
                 "W": {"hot water", "hot water return"}, "CW": {"cold water"},
                 "G": {"gas"}}

# ── geometry (points; 1/4" = 1'-0" -> 1.5pt per real inch) ─────────────────

#: a circle is closed beziers whose end points all sit this close (as a
#: fraction of the radius) to one radius about the bounding box's centre
CIRCLE_ROUND_FRAC = 0.08
#: A tag holds two lines of lettering, so it is larger than any pipe drawn
#: end-on; a pipe circle is at most a 12in pipe (18pt) across.
TAG_MIN_DIAMETER_PT = 12.0
TAG_MAX_DIAMETER_PT = 48.0
PIPE_MAX_DIAMETER_PT = 18.0
#: two points of one drawn line meet when this close (CAD writes them equal;
#: this is float noise, not a tolerance on the drawing)
JOIN_PT = 0.6
#: A leader may leave the rim with a gap: the pen lifts at the rim (3.0pt
#: on P-103.00's W-4). Half the tag's radius - past that the line is
#: not the tag's.
LEADER_GAP_FRAC = 0.5
#: An arrowhead is a closed triangle of at most this side (6in at 1/4"):
#: larger is a drawn shape, not a leader's head. Measured heads on the PL
#: set are ~6pt long.
ARROW_MAX_PT = 9.0
#: a pipe circle is one stack with every circle sharing its centre (a vent
#: drawn over the drain it rises from) - within float noise
SAME_CENTRE_PT = 0.3

# ── OCR voting ─────────────────────────────────────────────────────────────

#: (px per pt, stroke px): the renderings each half is read at
RENDERINGS = ((6, 2), (10, 3), (16, 4), (24, 5))
#: a glyph's strokes are compared on this lattice (pt) - or, scaled to its
#: own box, on a grid this many cells a side
SIGNATURE_LATTICE_PT = 0.25
SIGNATURE_GRID = 16

_TOP = re.compile(r"^[A-Z]{1,2}$")
_BOTTOM = re.compile(r"^\d{1,2}(?:-\d{1,2})?$")
_SIZE = re.compile(r"(\d{1,2}(?:\s*-?\s*\d/\d)?|\d/\d)\s*[\"”“'’]{1,2}")


def is_own_layer(name: Optional[str]) -> bool:
    return not _XREF_LAYER.search(str(name or ""))


def layer_system(name: Optional[str]) -> Optional[str]:
    # a run read from the INK of a layerless sheet (lib.plan_stacks_runs) names its system
    # in its own tag: "run:<system>#<k>", empty system = none proven
    if isinstance(name, str) and name.startswith("run:"):
        return name[4:].split("#", 1)[0] or None
    for rx, sysname in _LAYER_SYSTEM:
        if rx.search(str(name or "")):
            return sysname
    return None


# ── primitives ─────────────────────────────────────────────────────────────

def _bezier_points(it, n: int = 8) -> List[Tuple[float, float]]:
    p0, c1, c2, p3 = it[1:5]
    out = []
    for k in range(n + 1):
        t = k / n
        out.append(tuple((1 - t) ** 3 * p0[i] + 3 * (1 - t) ** 2 * t * c1[i]
                         + 3 * (1 - t) * t * t * c2[i] + t ** 3 * p3[i] for i in (0, 1)))
    return out


def polyline(it) -> List[Tuple[float, float]]:
    """A drawing item as points: a line's two ends, a curve flattened."""
    if it[0] == "l":
        return [tuple(it[1]), tuple(it[2])]
    return _bezier_points(it)


def fit_circle(pts: Sequence[Tuple[float, float]]) -> Optional[Tuple[float, float, float]]:
    """Least-squares circle (Kasa) through the points, or None when they
    are not round: every point within CIRCLE_ROUND_FRAC of the radius."""
    n = len(pts)
    if n < 3:
        return None
    sx = sum(p[0] for p in pts) / n
    sy = sum(p[1] for p in pts) / n
    u = [(p[0] - sx, p[1] - sy) for p in pts]
    suu = sum(a * a for a, _ in u)
    svv = sum(b * b for _, b in u)
    suv = sum(a * b for a, b in u)
    rhs1 = (sum(a ** 3 for a, _ in u) + sum(a * b * b for a, b in u)) / 2
    rhs2 = (sum(b ** 3 for _, b in u) + sum(b * a * a for a, b in u)) / 2
    det = suu * svv - suv * suv
    if abs(det) < 1e-12:
        return None
    uc = (rhs1 * svv - rhs2 * suv) / det
    vc = (suu * rhs2 - suv * rhs1) / det
    cx, cy = uc + sx, vc + sy
    r = math.sqrt(uc * uc + vc * vc + (suu + svv) / n)
    if r <= 0 or any(abs(math.dist(p, (cx, cy)) - r) > CIRCLE_ROUND_FRAC * r for p in pts):
        return None
    return cx, cy, r


def _swept(pts, cx, cy) -> List[Tuple[float, float]]:
    """The angle intervals (radians, start < end) the points walk through."""
    out = []
    for a, b in zip(pts, pts[1:]):
        t0 = math.atan2(a[1] - cy, a[0] - cx)
        dt = (math.atan2(b[1] - cy, b[0] - cx) - t0 + math.pi) % (2 * math.pi) - math.pi
        out.append((t0, t0 + dt) if dt >= 0 else (t0 + dt, t0))
    return out


def circle_of(d: dict) -> Optional[Tuple[float, float, float]]:
    """(cx, cy, r) when the path is ONE CLOSED CIRCLE of four or more curves
    - how every split-circle tag is drawn. Else None."""
    items = d.get("items") or ()
    if len(items) < 4 or any(it[0] != "c" for it in items):
        return None
    if math.dist(items[0][1], items[-1][4]) > JOIN_PT:
        return None
    pts = [items[0][1]] + [it[4] for it in items]
    return fit_circle(pts)


def ink_key(d: dict) -> str:
    """The pass a stroke of a LAYERLESS sheet is drawn in: its colour, as
    "~rrggbb" ("~" cannot start a layer name, and PIPE_LAYER never matches it).
    A sheet with no layer names still draws its architectural underlay in
    another ink than its own annotation (Baily's PL set: the underlay is grey
    153, every tag, leader, arrowhead and pipe symbol is black)."""
    col = d.get("colour")
    return "~" + ("".join(f"{int(v):02x}" for v in col) if col else "none")


#: a pipe symbol no smaller than this across (a stray dot is not a pipe)
MIN_SYMBOL_DIAMETER_PT = 1.0
#: a polygon is drawn round when it has at least this many sides
RING_MIN_SIDES = 8


def ring_of(d: dict) -> Optional[Tuple[float, float, float]]:
    """(cx, cy, r) when the path is ONE CLOSED ROUND SHAPE: a circle of four or
    more curves (circle_of) or a closed run of at least RING_MIN_SIDES straight
    pieces whose corners all sit on one circle (a regular 20-gon: how some of
    Baily's plumbing symbols are drawn). Else None."""
    c = circle_of(d)
    if c is not None:
        return c
    items = d.get("items") or ()
    if len(items) < RING_MIN_SIDES or any(it[0] != "l" for it in items):
        return None
    if any(math.dist(a[2], b[1]) > JOIN_PT for a, b in zip(items, items[1:])):
        return None
    if math.dist(items[-1][2], items[0][1]) > JOIN_PT:
        return None
    return fit_circle([items[0][1]] + [it[2] for it in items])


#: an arc is at least this much of a turn - less is a bend in a pipe run
ARC_MIN_SWEEP = math.pi / 4
#: a pipe seen end-on is drawn round at least this much of a turn, in one
#: arc or several (three-quarter "open" circles: a riser turning down,
#: P-103.00), or as two arcs facing each other across the centre (_opposite);
#: a 90-degree elbow is neither
PIPE_MIN_COVER = math.pi


def arcs_of(d: dict) -> List[Dict[str, Any]]:
    """Every round run in a path: consecutive pieces (curves flattened,
    straight pieces as they are) whose points fit one circle no larger
    than a pipe, sweeping at least ARC_MIN_SWEEP. A riser drawn in one path
    with the pipe leaving it (P-100.00: a 33-sided circle and its tail) is
    a round run and a straight one."""
    items = d.get("items") or ()
    runs, cur = [], []
    for it in items:
        if cur and math.dist(cur[-1][-1], it[1]) > 0.05:
            runs.append(cur)
            cur = []
        cur.append(it)
    if cur:
        runs.append(cur)
    out = []
    for run in runs:
        # grow a round window forward from each start, as long as it stays
        # round and pipe-sized; keep it when it turned far enough
        i = 0
        while i < len(run):
            best, pts, j = None, [], i
            while j < len(run):
                pl = polyline(run[j])
                cand = pts + (pl if not pts else pl[1:])
                if len(cand) >= 4:
                    fit = fit_circle(cand)
                    if not fit or 2 * fit[2] > PIPE_MAX_DIAMETER_PT:
                        break
                    iv = _swept(cand, fit[0], fit[1])
                    if sum(b - a for a, b in iv) >= ARC_MIN_SWEEP:
                        best = (j + 1, fit, iv)
                pts = cand
                j += 1
            if best is None:
                i += 1
                continue
            j, (cx, cy, r), iv = best
            out.append({"x": cx, "y": cy, "r": r, "intervals": iv})
            i = j
    return out


def _cover(intervals) -> float:
    """How much of a turn the intervals cover (radians, overlaps once)."""
    bins = [False] * 360
    for a, b in intervals:
        k0 = int(math.floor(math.degrees(a)))
        k1 = int(math.ceil(math.degrees(b)))
        for k in range(k0, max(k1, k0 + 1)):
            bins[k % 360] = True
    return math.radians(sum(bins))


def _opposite(members: Sequence[dict]) -> bool:
    """Two arcs of one centre facing each other across it (their middles
    half a turn apart, within 30 degrees): a circle trimmed by the pipe
    that runs through it - P-104.00 draws its risers as a top and a bottom
    88-degree arc, 176 degrees in all."""
    mids = []
    for m in members:
        # the middle as a direction, not as a number: an arc that faces left runs over the half turn, where the angle starts again
        mids.append(math.atan2(sum((b - a) * math.sin((a + b) / 2) for a, b in m["intervals"]),
                               sum((b - a) * math.cos((a + b) / 2) for a, b in m["intervals"])))
    for i in range(len(mids)):
        for j in range(i + 1, len(mids)):
            d = abs((mids[i] - mids[j] + math.pi) % (2 * math.pi) - math.pi)
            if d >= math.pi - math.radians(30):
                return True
    return False


def pipe_rounds(arcs: Sequence[dict]) -> List[Dict[str, Any]]:
    """Arcs of one centre and radius joined into one pipe circle; kept when
    they cover PIPE_MIN_COVER. `closed` when they go all the way round."""
    groups: List[Dict[str, Any]] = []
    for a in arcs:
        for g in groups:
            if math.dist((g["x"], g["y"]), (a["x"], a["y"])) <= max(SAME_CENTRE_PT, 0.1 * a["r"]) \
                    and abs(g["r"] - a["r"]) <= 0.15 * max(g["r"], a["r"]) \
                    and g["layer"] == a["layer"]:
                g["intervals"] += a["intervals"]
                g["members"].append(a)
                break
        else:
            groups.append(dict(a, intervals=list(a["intervals"]), members=[a]))
    out = []
    for g in groups:
        cov = _cover(g["intervals"])
        if cov < PIPE_MIN_COVER and not _opposite(g["members"]):
            continue
        n = len(g["members"])
        out.append({"x": sum(m["x"] for m in g["members"]) / n,
                    "y": sum(m["y"] for m in g["members"]) / n,
                    "r": sum(m["r"] for m in g["members"]) / n,
                    "layer": g["layer"], "closed": cov >= math.radians(350),
                    "cover_deg": round(math.degrees(cov))})
    return out


#: LAYERLESS SHEETS: a SOLID (filled) slender triangle is an arrowhead up to this
#: long. Baily's plumbing plans draw 23 filled heads 20.5pt long and 6.8pt wide
#: (the 588 set's stroked heads are ~6pt); a head is told by its slenderness,
#: and by the leader that ends on its side, never by a size alone.
FILLED_ARROW_MAX_PT = 30.0
#: a solid triangle is slender when its shortest side is at most this fraction of its longest
FILLED_ARROW_SLENDER = 0.5


def triangle_of(d: dict, layerless: bool = False) -> Optional[List[Tuple[float, float]]]:
    """The three corners when the path is one closed triangle of straight
    pieces no longer than ARROW_MAX_PT: an arrowhead. Else None. On a
    `layerless` sheet a filled slender triangle may be up to FILLED_ARROW_MAX_PT."""
    items = d.get("items") or ()
    if len(items) != 3 or any(it[0] != "l" for it in items):
        return None
    a, b, c = items[0][1], items[1][1], items[2][1]
    if not (_near(items[0][2], b) and _near(items[1][2], c) and _near(items[2][2], a)):
        return None
    sides = (math.dist(a, b), math.dist(b, c), math.dist(c, a))
    limit = ARROW_MAX_PT
    if layerless and d.get("filled") and min(sides) <= FILLED_ARROW_SLENDER * max(sides):
        limit = FILLED_ARROW_MAX_PT
    if max(sides) > limit or min(sides) <= 0:
        return None
    area = abs((b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1])) / 2
    if area <= 0.05:
        return None
    return [tuple(a), tuple(b), tuple(c)]


class Sheet:
    """The plumbing sheet's own drawing, read once: segments with their
    layer, every closed circle (tag candidates), every pipe circle, every
    own-layer stroke as a polyline, every arrowhead - inside the drawing
    area only (left of the title block's rule, plan_cells.drawing_edge, which no grid line or match line is taken for:
    the title block's logo is a circle with a line through it)."""

    def __init__(self, page):
        from lib.plan_cells import drawing_edge
        self.segs: List[Tuple[Tuple[float, float], Tuple[float, float], str]] = []
        self.circles: List[Dict[str, Any]] = []
        self.pipes: List[Dict[str, Any]] = []
        #: (points, layer, path index): a tag's lettering is told from its
        #: own circle by the path it was drawn in, not by distance
        self.strokes: List[Tuple[List[Tuple[float, float]], str, int]] = []
        self.arrows: List[Dict[str, Any]] = []
        #: the own lettering to the right of the title block's rule, near it
        self.over_edge: List[List[Tuple[float, float]]] = []
        #: indices into segs that are an arrowhead's sides - never a leader
        self.arrow_segs: set = set()
        #: every straight piece of pipe the sheet draws (own P-Pipe-* layers):
        #: what clash v1 tests against a wall, beside the stacks themselves
        self.pipe_segs: List[Tuple[Tuple[float, float], Tuple[float, float], str]] = []
        #: and every curved piece (fittings, the stacks' own circles), flattened
        self.pipe_curves: List[Tuple[List[Tuple[float, float]], str]] = []
        #: LAYERLESS SHEETS ONLY: a sheet whose strokes carry no layer name at
        #: all is told apart by INK instead (ink_key: the stroke's colour), so
        #: the grey architectural underlay is not the leader's drawing
        self.layerless = not any(d.get("layer") for d in page.drawings)
        #: every small closed round shape in a non-underlay ink, as drawn
        #: (bezier circle or a closed regular polygon): the candidates for a
        #: pipe seen end-on on a sheet that has no pipe layer
        self.symbols: List[Dict[str, Any]] = []
        allsegs = [(it[1][0], it[1][1], it[2][0], it[2][1]) for d in page.drawings
                   for it in d["items"] if it[0] == "l"]
        self.edge = drawing_edge(allsegs, page.width, page.height)
        arcs = []
        for pid, d in enumerate(page.drawings):
            layer = d.get("layer") or ""
            if self.layerless:
                layer = ink_key(d)
            if not is_own_layer(layer) or d["rect"][0] >= self.edge:
                if is_own_layer(layer) and d["rect"][0] < self.edge + NOTE_FAR_PT and not PIPE_LAYER.search(layer):
                    # a note that starts in the drawing may run over the title block's rule: kept for that alone (note_strokes_on)
                    self.over_edge += [pl for pl in map(polyline, d["items"]) if pl and not (self.layerless and d.get("filled"))]
                continue
            if self.layerless:
                ring = ring_of(d)
                if ring is not None and MIN_SYMBOL_DIAMETER_PT <= 2 * ring[2] <= PIPE_MAX_DIAMETER_PT:
                    self.symbols.append({"x": ring[0], "y": ring[1], "r": ring[2], "layer": layer,
                                         "width": d.get("width"), "pid": pid})
            c = circle_of(d)
            if c is not None:
                self.circles.append({"x": c[0], "y": c[1], "r": c[2], "layer": layer, "pid": pid})
            if PIPE_LAYER.search(layer):
                arcs += [dict(a, layer=layer) for a in arcs_of(d)]
            tri = triangle_of(d, self.layerless)
            if tri is not None:
                self.arrows.append({"corners": tri, "layer": layer})
            for it in d["items"]:
                pl = polyline(it)
                if not (self.layerless and d.get("filled")):
                    # (a FILLED shape's outline is not a stroked line: on a layerless
                    # sheet a tag's ring is a 360-sided fill, and its lower half
                    # was read as the tag's number)
                    self.strokes.append((pl, layer, pid))
                if it[0] == "c" and PIPE_LAYER.search(layer):
                    self.pipe_curves.append((pl, layer))
                if it[0] == "l":
                    if self.layerless and d.get("filled") and tri is None:
                        # the edges of a FILLED shape (a tag's ring is 360 of
                        # them, a letter's outline) are not stroked lines: a
                        # leader walk that followed them went round the ring
                        continue
                    if tri is not None:
                        self.arrow_segs.add(len(self.segs))
                    self.segs.append((tuple(it[1]), tuple(it[2]), layer))
                    if PIPE_LAYER.search(layer):
                        self.pipe_segs.append((tuple(it[1]), tuple(it[2]), layer))
        self.pipes = [dict(c, system=layer_system(c["layer"])) for c in pipe_rounds(arcs)]
        #: layerless sheets: the pipe symbols are the round shapes drawn in the
        #: leader's own ink; their system is not on the sheet (the note beside the tag
        #: lists them), and they carry the pen width the row of them shares
        self.pipes += [dict(c, system=None, closed=True, symbol=True, cover_deg=360)
                       for c in self.symbols]

    # ── numpy prefilters ────────────────────────────────────────────────────
    # Every scan below asks, of EVERY segment or stroke of the sheet, a yes/no
    # that a coordinate comparison can rule out for nearly all of them (is it
    # within a tag's circle? level with its diameter?). These arrays answer
    # the coordinate half for the whole sheet at once and hand back the
    # indices that remain, ascending; the original exact test then runs on
    # those only. Each prefilter is a NECESSARY condition of the exact test,
    # widened by PREFILTER_SLOP_PT, so no index the exact test would keep is
    # ever dropped, and the exact test stays the only judge: same rows, same
    # order. Built once per sheet, keyed on the list length as the sheet's
    # other caches are.

    def seg_arrays(self):
        """(n, 4) float64: p.x, p.y, q.x, q.y of every segment."""
        import numpy as np
        got = getattr(self, "_seg_arr", None)
        if got is None or got[0] != len(self.segs):
            a = np.array([(p[0], p[1], q[0], q[1]) for p, q, _l in self.segs],
                         dtype=float).reshape(len(self.segs), 4)
            got = self._seg_arr = (len(self.segs), a)
        return got[1]

    def stroke_arrays(self):
        """dict of float64/bool arrays over self.strokes: x0 x1 y0 y1 (the
        bounding box), "open" (no points: the exact tests pass it vacuously)
        and "own" (the stroke's layer is not a pipe layer)."""
        import numpy as np
        got = getattr(self, "_stroke_arr", None)
        if got is None or got[0] != len(self.strokes):
            n = len(self.strokes)
            box = np.zeros((n, 4), dtype=float)
            empty = np.zeros(n, dtype=bool)
            own = np.zeros(n, dtype=bool)
            for k, (pl, layer, _pid) in enumerate(self.strokes):
                if pl:
                    xs = [q[0] for q in pl]
                    ys = [q[1] for q in pl]
                    box[k] = (min(xs), max(xs), min(ys), max(ys))
                else:
                    empty[k] = True
                own[k] = not PIPE_LAYER.search(layer)
            got = self._stroke_arr = (n, {"x0": box[:, 0], "x1": box[:, 1], "y0": box[:, 2],
                                          "y1": box[:, 3], "empty": empty, "own": own})
        return got[1]

    def strokes_within(self, cx: float, cy: float, reach: float):
        """Ascending indices of every stroke whose bounding box lies inside the
        square of half-side `reach` about (cx, cy): the strokes that can be
        wholly inside a circle of that radius."""
        import numpy as np
        a = self.stroke_arrays()
        R = reach + PREFILTER_SLOP_PT
        m = ((a["x0"] >= cx - R) & (a["x1"] <= cx + R) & (a["y0"] >= cy - R)
             & (a["y1"] <= cy + R)) | a["empty"]
        return np.nonzero(m)[0].tolist()


#: how far a numpy prefilter is widened past the exact test's own bound: far
#: more than float rounding, far less than any distance the drawing means
PREFILTER_SLOP_PT = 1e-6


# ── split-circle tags ──────────────────────────────────────────────────────

def _diameter_line(sheet: Sheet, c: dict) -> Optional[int]:
    """Index of the own-layer horizontal segment that IS the circle's
    diameter (both ends on the rim, through the centre), or None."""
    cx, cy, r = c["x"], c["y"], c["r"]
    import numpy as np
    seg = sheet.seg_arrays()
    level = (np.abs(seg[:, 1] - cy) <= JOIN_PT + PREFILTER_SLOP_PT) \
        & (np.abs(seg[:, 3] - cy) <= JOIN_PT + PREFILTER_SLOP_PT)
    for i in np.nonzero(level)[0].tolist():
        p, q, _l = sheet.segs[i]
        if abs(p[1] - cy) > JOIN_PT or abs(q[1] - cy) > JOIN_PT:
            continue
        a, b = sorted((p[0], q[0]))
        if abs(a - (cx - r)) <= JOIN_PT and abs(b - (cx + r)) <= JOIN_PT:
            return i
    return None


def _inside(pl, cx, cy, r) -> bool:
    """Every point of the stroke within the circle, its rim included: a
    "2" printed against the rim (the 1-2 of a combined vent) keeps its
    foot. Measured 2026-10-28: cut at the rim, that 2 lost its bottom bar
    and read "7" in every rendering."""
    return all(math.dist(p, (cx, cy)) <= r + JOIN_PT for p in pl)


#: two tag circles this close (centre and radius) are one circle drawn twice
SAME_CIRCLE_PT = 0.5


def split_circle_tags(sheet: Sheet) -> List[Dict[str, Any]]:
    """Every split-circle tag: an own-layer circle TAG_MIN..TAG_MAX across,
    cut by its horizontal diameter, with strokes in BOTH halves."""
    out = []
    for c in sheet.circles:
        if not TAG_MIN_DIAMETER_PT <= 2 * c["r"] <= TAG_MAX_DIAMETER_PT:
            continue
        dl = _diameter_line(sheet, c)
        if dl is None:
            continue
        cx, cy, r = c["x"], c["y"], c["r"]
        halves = {"top": [], "bottom": []}
        for k in sheet.strokes_within(cx, cy, r + JOIN_PT):
            pl, _layer, pid = sheet.strokes[k]
            if pid == c.get("pid") or not _inside(pl, cx, cy, r):
                continue
            if all(p[1] < cy - 0.3 for p in pl):
                halves["top"].append(pl)
            elif all(p[1] > cy + 0.3 for p in pl):
                halves["bottom"].append(pl)
        if halves["top"] and halves["bottom"]:
            # ONE CIRCLE DRAWN TWICE IS ONE TAG: Baily's plumbing plans draw each tag circle as two identical
            # paths on top of each other (P-305: 46 circles, 23 tags), which stored every stack twice
            if any(abs(o["x"] - cx) <= SAME_CIRCLE_PT and abs(o["y"] - cy) <= SAME_CIRCLE_PT
                   and abs(o["r"] - r) <= SAME_CIRCLE_PT for o in out):
                continue
            out.append({"x": cx, "y": cy, "r": r, "layer": c["layer"],
                        "diameter_seg": dl, "top": halves["top"],
                        "bottom": halves["bottom"]})
    return out


# ── leaders ────────────────────────────────────────────────────────────────

def _near(a, b, tol=JOIN_PT) -> bool:
    return abs(a[0] - b[0]) <= tol and abs(a[1] - b[1]) <= tol


def _point_seg(p, a, b) -> float:
    ax, ay = a
    bx, by = b
    L2 = (bx - ax) ** 2 + (by - ay) ** 2
    if L2 == 0:
        return math.dist(p, a)
    t = max(0.0, min(1.0, ((p[0] - ax) * (bx - ax) + (p[1] - ay) * (by - ay)) / L2))
    return math.dist(p, (ax + t * (bx - ax), ay + t * (by - ay)))


def arrowhead_at(sheet: Sheet, e: Tuple[float, float], layer: str
                 ) -> Optional[Dict[str, Any]]:
    """The arrowhead (on the leader's layer) a leader ends on: a triangle
    with the end ON one of its sides. Its tip is the corner farthest from
    the end; its length, end to tip."""
    best = None
    for a in sheet.arrows:
        if a["layer"] != layer:
            continue
        k = a["corners"]
        if min(_point_seg(e, k[i], k[(i + 1) % 3]) for i in range(3)) > JOIN_PT:
            continue
        tip = max(k, key=lambda q: math.dist(q, e))
        L = math.dist(tip, e)
        if L > JOIN_PT and (best is None or L > best["length"]):
            best = {"tip": tip, "length": L,
                    "dir": ((tip[0] - e[0]) / L, (tip[1] - e[1]) / L)}
    return best


#: The most path extensions trace_leaders makes for ONE tag. The walk follows
#: every simple path through the strokes that touch the leader's, so on a
#: dense drawing it is exponential; the layer filter is what keeps it small,
#: and on a drawing whose strokes carry no layer names (every layer "") that
#: filter separates nothing and the walk never ends (the production hang,
#: 2026-12: a layerless set's PLAN sheet held a worker at one core for hours).
#: A count, not a clock, so the same sheet always gives the same answer.
#: Measured on the 588 Boyland set: the busiest of its 117 tags uses 48
#: extensions (most use 29). The cap is over 20x that: a tag the search finishes on
#: today is never cut, and a runaway one is cut in milliseconds.
LEADER_MAX_EXPANSIONS = 1_000

_LEADER_TOO_BUSY = "the leader line runs into too many other lines to follow"

#: grid cell for the segment-endpoint index: twice the join tolerance, so every
#: endpoint within JOIN_PT of a point lies in the point's cell or a neighbour
_GRID_CELL = 2 * JOIN_PT


def _seg_grid(sheet) -> Dict[Tuple[int, int], List[int]]:
    """Cell -> ascending indices of the segments with an endpoint in it, built
    once per sheet. Lets trace_leaders ask for the segments near a point
    instead of scanning every segment of the sheet at every step."""
    grid = getattr(sheet, "_seg_grid_cache", None)
    if grid is not None and getattr(sheet, "_seg_grid_n", -1) == len(sheet.segs):
        return grid
    grid = defaultdict(list)
    for j, (p, q, _l) in enumerate(sheet.segs):
        cells = {(math.floor(p[0] / _GRID_CELL), math.floor(p[1] / _GRID_CELL)),
                 (math.floor(q[0] / _GRID_CELL), math.floor(q[1] / _GRID_CELL))}
        for c in cells:
            grid[c].append(j)
    try:
        sheet._seg_grid_cache, sheet._seg_grid_n = grid, len(sheet.segs)
    except AttributeError:
        pass
    return grid


def _segs_near(grid, e) -> List[int]:
    """Ascending indices of every segment with an endpoint in the 3x3 cells
    around e - a superset of those within JOIN_PT, in scan order."""
    cx, cy = math.floor(e[0] / _GRID_CELL), math.floor(e[1] / _GRID_CELL)
    found = set()
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            found.update(grid.get((cx + dx, cy + dy), ()))
    return sorted(found)



def _lettering_segs(sheet, t) -> set:
    """Indices of the segments lying wholly inside the tag's circle (its
    lettering and diameter). Cached per circle on the sheet: every tag's walk
    needs every tag's, and the scan is the sheet's whole segment list."""
    cache = getattr(sheet, "_lettering_cache", None)
    if cache is None or getattr(sheet, "_lettering_n", -1) != len(sheet.segs):
        cache = {}
        try:
            sheet._lettering_cache, sheet._lettering_n = cache, len(sheet.segs)
        except AttributeError:
            pass
    key = (t["x"], t["y"], t["r"])
    got = cache.get(key)
    if got is None:
        import numpy as np
        seg = sheet.seg_arrays()
        R = t["r"] + JOIN_PT + PREFILTER_SLOP_PT
        near = ((np.abs(seg[:, 0] - t["x"]) <= R) & (np.abs(seg[:, 1] - t["y"]) <= R)
                & (np.abs(seg[:, 2] - t["x"]) <= R) & (np.abs(seg[:, 3] - t["y"]) <= R))
        got = set()
        for i in np.nonzero(near)[0].tolist():
            p, q, _l = sheet.segs[i]
            if (math.dist(p, (t["x"], t["y"])) < t["r"] + JOIN_PT
                    and math.dist(q, (t["x"], t["y"])) < t["r"] + JOIN_PT):
                got.add(i)
        cache[key] = got
    return got


def _rim_starts(sheet, tag, tags, skip, taken) -> List[tuple]:
    """[(segment, end on the rim, other end, layer)]: the lines that leave the tag's circle at any place of its rim. One end is on the circle to the
    joining tolerance, the other outside it and outside every other tag. A line that starts where two tags touch is of the tag it points away from."""
    import numpy as np
    cx, cy, r = tag["x"], tag["y"], tag["r"]
    seg = sheet.seg_arrays()
    if not len(seg):
        return []
    out = []
    J = JOIN_PT + PREFILTER_SLOP_PT
    near = (np.abs(np.hypot(seg[:, 0] - cx, seg[:, 1] - cy) - r) <= J) | (np.abs(np.hypot(seg[:, 2] - cx, seg[:, 3] - cy) - r) <= J)
    away = lambda t, a, b: ((b[0] - a[0]) * (a[0] - t["x"]) + (b[1] - a[1]) * (a[1] - t["y"])) / (math.dist(a, b) * math.dist(a, (t["x"], t["y"])) or 1.0)
    others = [t for t in tags if t is not tag and math.dist((t["x"], t["y"]), (cx, cy)) > JOIN_PT]
    for i in np.nonzero(near)[0].tolist():
        if i in skip or i in taken:
            continue
        p, q, layer = sheet.segs[i]
        for a, b in ((p, q), (q, p)):
            if abs(math.dist(a, (cx, cy)) - r) > JOIN_PT or math.dist(b, (cx, cy)) <= r + JOIN_PT:
                continue
            if away(tag, a, b) < 0.25:                      # along the rim: a line that only touches the circle as it goes by
                continue
            if any(math.dist(b, (t["x"], t["y"])) <= t["r"] + JOIN_PT for t in others):
                continue
            if any(abs(math.dist(a, (t["x"], t["y"])) - t["r"]) <= JOIN_PT and away(t, a, b) >= away(tag, a, b) - 0.1 for t in others):
                continue
            out.append((i, a, b, layer))
    return out


def trace_leaders(sheet: Sheet, tag: dict, tags: Sequence[dict] = ()
                  ) -> List[Dict[str, Any]]:
    """[{"path": [points], "end", "tip", "dir", "arrow_len", "layer"}]: every
    LEADER of the tag - a run of own-layer segments on one layer that
    starts at the tag's diameter height (on the diameter inside the circle,
    or at most LEADER_GAP_FRAC of the radius past the rim) and ENDS ON AN
    ARROWHEAD. Branches are followed to each end. A run that ends on no
    arrowhead is not a leader (a note's letter beside the tag starts at the
    same height); `tag["unterminated"]` counts them, so a leader drawn
    without an arrowhead is visible, not silently dropped."""
    cx, cy, r = tag["x"], tag["y"], tag["r"]
    gap = LEADER_GAP_FRAC * r
    lettering = set()
    for t in list(tags) + [tag]:
        lettering |= _lettering_segs(sheet, t)
    skip = lettering | sheet.arrow_segs | {tag.get("diameter_seg")}
    starts = []
    import numpy as np
    seg = sheet.seg_arrays()
    J, W = JOIN_PT + PREFILTER_SLOP_PT, r + gap + PREFILTER_SLOP_PT
    # an end can start a leader only level with the diameter and near the rim
    ends = ((np.abs(seg[:, 1] - cy) <= J) & (np.abs(seg[:, 0] - cx) <= W)) \
        | ((np.abs(seg[:, 3] - cy) <= J) & (np.abs(seg[:, 2] - cx) <= W))
    for i in np.nonzero(ends)[0].tolist():
        p, q, layer = sheet.segs[i]
        if i in skip:
            continue
        for a, b in ((p, q), (q, p)):
            if abs(a[1] - cy) <= JOIN_PT and abs(a[0] - cx) <= r + gap \
                    and math.dist(b, (cx, cy)) > r + JOIN_PT \
                    and math.dist(b, (cx, cy)) > math.dist(a, (cx, cy)):
                starts.append((i, a, b, layer))
    out, dead, spent = [], 0, 0
    grid = _seg_grid(sheet)
    # a line may leave the circle at any place of its rim. The walk from there has its own allowance, and counts only when it ends on an
    # arrowhead that points at one drawn pipe: whatever else touches the circle (a wall, a cloud, a neighbour's line) is no leader of it
    rim = _rim_starts(sheet, tag, tags, skip, {i for i, *_ in starts})
    side = len(starts)
    for n0, (i0, a0, b0, layer) in enumerate(starts + rim):
        if n0 == side:
            spent_side, spent, found_side = spent, 0, len(out)
        stack = [([a0, b0], {i0})]
        while stack:
            spent += 1
            if spent > LEADER_MAX_EXPANSIONS:
                break
            path, used = stack.pop()
            e = path[-1]
            fwd = []
            for j in _segs_near(grid, e):
                p, q, l2 = sheet.segs[j]
                if j in used or j in skip or l2 != layer:
                    continue
                f = q if _near(p, e) else p if _near(q, e) else None
                if f is None or math.dist(f, e) <= JOIN_PT:
                    continue
                if math.dist(f, (cx, cy)) <= r + JOIN_PT:
                    continue
                if any(_near(f, p) for p in path):    # back along the same line drawn twice: the end is the end
                    continue
                fwd.append((j, f))
            if fwd:
                for j, f in fwd:
                    stack.append((path + [f], used | {j}))
                continue
            arrow = arrowhead_at(sheet, e, layer)
            if arrow is None:
                dead += n0 < side
                continue
            lead = {"path": path, "end": e, "tip": arrow["tip"], "dir": arrow["dir"],
                    "arrow_len": arrow["length"], "layer": layer}
            # (a sheet without layers has no pipe by its layer; there a line that leaves straight out, on a tag with no line level with its middle,
            # is the leader, and what it points at is asked of the drawn symbols)
            if n0 >= side and stack_at(lead, sheet.pipes)[0] is None and not (sheet.layerless and not found_side and _straight_out(tag, a0, b0)):
                continue
            out.append(lead)
        if spent > LEADER_MAX_EXPANSIONS:
            break
    if rim and n0 >= side:                                 # a walk from the rim cut short refuses nothing and gives nothing: what the side gave stands
        if spent > LEADER_MAX_EXPANSIONS:
            out = out[:found_side]
        spent = spent_side
    tag["leader_expansions"] = min(spent, LEADER_MAX_EXPANSIONS)
    if spent > LEADER_MAX_EXPANSIONS:
        # refuse the tag whole: a search cut short has seen only the part of
        # the drawing its order reached, and a leader picked from that part
        # would be a guess
        tag["unterminated"] = dead
        tag["leader_refused"] = _LEADER_TOO_BUSY + (
            " (the strokes on this sheet carry no layer names, so a leader "
            "cannot be told from the other linework)"
            if sheet.layerless else "")
        return []
    tag["unterminated"] = dead
    uniq: List[Dict[str, Any]] = []
    for lead in out:
        if not any(_near(lead["tip"], u["tip"]) for u in uniq):
            uniq.append(lead)
    return uniq


def _straight_out(tag: dict, a, b) -> bool:
    """Whether a line leaves the tag's rim straight out from its centre: some offices draw the leader from the top or the bottom of the circle. A wall
    or another tag's line that only passes the circle never does."""
    L = math.dist(a, b)
    if L <= 3 * JOIN_PT:
        return False
    ux, uy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
    return ux * (a[0] - tag["x"]) + uy * (a[1] - tag["y"]) > 0 and abs((a[0] - tag["x"]) * uy - (a[1] - tag["y"]) * ux) <= JOIN_PT


def pipe_circles(sheet: Sheet) -> List[Dict[str, Any]]:
    """Every pipe drawn end-on on a pipe layer (Sheet.pipes)."""
    return list(sheet.pipes)


#: The pen lands within one real inch of the pipe it points at: P-102.00's
#: arrow to a cold-water riser passes 1.1pt (0.7in) wide of its rim.
AIM_SLOP_PT = 1.5


def _ray_entry(tip, u, c) -> Optional[float]:
    """How far past the tip the ray tip + t*u reaches circle c - its rim
    widened by AIM_SLOP_PT (0 when the tip is already there) - or None
    when the ray passes wider than that."""
    R = c["r"] + AIM_SLOP_PT
    fx, fy = c["x"] - tip[0], c["y"] - tip[1]
    if math.hypot(fx, fy) <= R:
        return 0.0
    along = fx * u[0] + fy * u[1]
    off2 = fx * fx + fy * fy - along * along
    if along <= 0 or off2 > R ** 2:
        return None
    return along - math.sqrt(R ** 2 - off2)


def stack_at(lead: dict, pipes: Sequence[dict]
             ) -> Tuple[Optional[Dict[str, Any]], str]:
    """(stack, why): the pipe circle the ARROW POINTS AT - the first one its
    line enters within one arrowhead's own length past the tip (or the one
    the tip is in) - with every pipe circle sharing that centre. None, with
    why, when the arrow enters none, or two different centres equally
    early (the arrow does not say which)."""
    tip, u, reach = lead["tip"], lead["dir"], lead.get("arrow_len") or 0.0
    hits = []
    for c in pipes:
        t = _ray_entry(tip, u, c)
        if t is not None and t <= reach:
            # ranked by how close the arrow's line passes the centre, then
            # how soon: the widened rims of two neighbours both catch a ray
            fx, fy = c["x"] - tip[0], c["y"] - tip[1]
            along = fx * u[0] + fy * u[1]
            off = math.sqrt(max(fx * fx + fy * fy - along * along, 0.0)) if along > 0 \
                else math.hypot(fx, fy)
            hits.append((t, c, off))
    if not hits:
        near = min(pipes, key=lambda c: math.dist(tip, (c["x"], c["y"])), default=None)
        d = (f"; nearest pipe circle's rim "
             f"{abs(math.dist(tip, (near['x'], near['y'])) - near['r']):.1f}pt from the tip"
             if near else "; the sheet draws no pipe circle")
        return None, f"the arrow points at no pipe circle{d}"
    t0 = min(h[0] for h in hits)
    first = [h for h in hits if h[0] - t0 <= JOIN_PT]
    first.sort(key=lambda h: h[2])
    _t, c0, off0 = first[0]
    k = (c0["x"], c0["y"])

    def circle(c, off):
        group = [q for q in pipes if math.dist((q["x"], q["y"]), (c["x"], c["y"])) <= SAME_CENTRE_PT]
        return {"x": c["x"], "y": c["y"], "r": max(q["r"] for q in group),
                "layers": sorted({q["layer"] for q in group}),
                "systems": sorted({q["system"] for q in group if q["system"]}),
                "drawn": "closed" if any(q["closed"] for q in group) else "open",
                "entry_pt": round(t0, 2), "aim_off_pt": round(off, 2)}
    beside = [(c, off) for _t2, c, off in first[1:] if math.dist((c["x"], c["y"]), k) > SAME_CENTRE_PT]
    if beside:                                         # the tag's letter is not read yet: by_its_service settles it
        lead["reached"] = [circle(c, off) for c, off in [(c0, off0)] + beside]
    rivals = [c for c, off in beside if off - off0 <= JOIN_PT]
    if rivals:
        return None, f"the arrow reaches {len(rivals) + 1} pipe circles at once, not one centre"
    return circle(c0, off0), "the arrow points at it"


def by_its_service(tag: dict) -> None:
    """Of two pipes side by side that the arrow reaches at once, the tag's own is the one drawn on the layer of its service (CW: the cold water line). Where
    none of them is, or more than one, the arrow's own answer stands and tag_system_check says so."""
    want = TAG_POINTS_AT.get(tag.get("letter") or "")
    for ld in tag.get("leaders") or () if want else ():
        st = ld.get("stack")
        if st and set(st["systems"]) & want:
            continue
        mine = {(round(c["x"], 1), round(c["y"], 1)): c for c in ld.get("reached") or () if set(c["systems"]) & want}
        if len(mine) == 1:
            ld["stack"], ld["why"] = next(iter(mine.values())), "of the pipes the arrow reaches, the one on the layer of the tag's service"


# ── a ROW of pipe symbols, on a sheet with no pipe layer ───────────────────

#: two symbols are one row when their inks touch: centres no farther apart than
#: one outer diameter (2r + the pen) plus this
SYMBOL_TOUCH_SLOP_PT = 0.5
#: a row longer than this is not one riser group's row: refused
ROW_MAX_CIRCLES = 8


def symbol_rows(sheet: Sheet) -> List[List[Dict[str, Any]]]:
    """The sheet's pipe symbols grouped into ROWS: symbols of one ink, one size
    and one pen whose strokes touch (a tight row of small circles, one per pipe
    of a riser group), each row ordered along its longer axis. A circle drawn
    twice on one centre is one circle. Cached on the sheet."""
    got = getattr(sheet, "_symbol_rows", None)
    if got is not None:
        return got
    syms: List[Dict[str, Any]] = []
    for c in sorted(sheet.symbols, key=lambda c: (c["layer"], c["x"], c["y"])):
        if not any(o["layer"] == c["layer"] and math.dist((o["x"], o["y"]), (c["x"], c["y"])) <= SAME_CENTRE_PT
                   for o in syms):
            syms.append(c)
    n = len(syms)
    par = list(range(n))

    def find(a):
        while par[a] != a:
            par[a] = par[par[a]]
            a = par[a]
        return a
    for i in range(n):
        for j in range(i + 1, n):
            a, b = syms[i], syms[j]
            if a["layer"] != b["layer"] or abs(a["r"] - b["r"]) > 0.1 * max(a["r"], b["r"]) \
                    or abs((a["width"] or 0) - (b["width"] or 0)) > 0.05:
                continue
            reach = 2 * max(a["r"], b["r"]) + (a["width"] or 0) + SYMBOL_TOUCH_SLOP_PT
            if math.dist((a["x"], a["y"]), (b["x"], b["y"])) <= reach:
                par[find(i)] = find(j)
    groups: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
    for i in range(n):
        groups[find(i)].append(syms[i])
    out = []
    for g in groups.values():
        wide = (max(c["x"] for c in g) - min(c["x"] for c in g)
                >= max(c["y"] for c in g) - min(c["y"] for c in g))
        out.append(sorted(g, key=(lambda c: (c["x"], c["y"])) if wide else (lambda c: (c["y"], c["x"]))))
    out.sort(key=lambda g: (g[0]["x"], g[0]["y"]))
    try:
        sheet._symbol_rows = out
    except AttributeError:
        pass
    return out


#: an arrow that STOPS SHORT of its row is read as pointing at it only when the nearest
#: circle's centre is within this many of its own outer diameters (2r + pen) of the tip
#: (Baily P-301: 7.8 to 9.4pt for a 6.4pt circle) and no other row is within twice that
NEAR_TIP_DIAMETERS = 1.5
#: a circle standing APART from a row: on its axis within this lateral offset, and no more
#: than this many pitches (centre to centre) from the row's last circle
APART_AXIS_PT = 0.6
APART_MAX_PITCHES = 2.0


def _outer_d(c) -> float:
    return 2 * c["r"] + (c.get("width") or 0)


def _apart_of(g, rows) -> List[Dict[str, Any]]:
    """Circles of one ink, size and pen that stand just BEYOND the row's end on its own axis
    (one slot's gap: a drawing of 3 touching circles and a 4th one pitch further on). Only
    candidates: whether they belong is for the note's count to say."""
    if len(g) < 2:
        return []
    a, b = g[0], g[-1]
    L = math.dist((a["x"], a["y"]), (b["x"], b["y"]))
    if L <= 0:
        return []
    ux, uy = (b["x"] - a["x"]) / L, (b["y"] - a["y"]) / L
    pitch = L / (len(g) - 1)
    out = []
    for h in rows:
        if len(h) != 1:
            continue
        c = h[0]
        if c["layer"] != a["layer"] or abs(c["r"] - a["r"]) > 0.1 * a["r"] \
                or abs((c.get("width") or 0) - (a.get("width") or 0)) > 0.05:
            continue
        for end, sign in ((b, 1), (a, -1)):
            dx, dy = c["x"] - end["x"], c["y"] - end["y"]
            along = (dx * ux + dy * uy) * sign
            lat = abs(dx * uy - dy * ux)
            gap_ok = pitch + SYMBOL_TOUCH_SLOP_PT < along <= APART_MAX_PITCHES * pitch + SYMBOL_TOUCH_SLOP_PT
            if lat <= APART_AXIS_PT and gap_ok:
                out.append(c)
    return out


def _fallback_row(lead: dict, mine: Sequence[Sequence[dict]]
                  ) -> Tuple[Optional[Sequence[dict]], str, Dict[str, Any]]:
    """(row, via, numbers) for an arrow whose line enters no row. Two readings, each only
    when it names ONE row and no other row lies within twice its reach of the tip:
      "arrowhead over the row": the row lies under the head (behind the tip, within the
          head's length, on the arrow's line);
      "tip beside the row": the nearest circle lies ahead of the tip within
          NEAR_TIP_DIAMETERS of its own outer diameter.
    Whether the row is the tag's is then for the note's circle count (_layerless_reads)."""
    tip, u, reach = lead["tip"], lead["dir"], lead.get("arrow_len") or 0.0
    cand = []
    for g in mine:
        best = None
        for c in g:
            fx, fy = c["x"] - tip[0], c["y"] - tip[1]
            along = fx * u[0] + fy * u[1]
            off = abs(fx * u[1] - fy * u[0])
            dist = math.hypot(fx, fy)
            if -reach <= along <= 0 and off <= c["r"] + AIM_SLOP_PT:
                k = ("arrowhead over the row", off)
            elif along > 0 and dist <= NEAR_TIP_DIAMETERS * _outer_d(c):
                k = ("tip beside the row", dist)
            else:
                continue
            if best is None or k[1] < best[1]:
                best = k
        if best:
            cand.append((g, best))
    if not cand:
        return None, "", {}
    if len(cand) > 1:
        return None, "", {"rows": len(cand)}
    g, (via, score) = cand[0]
    wide = NEAR_TIP_DIAMETERS * 2 * _outer_d(g[0])
    for h in mine:
        if h is not g and any(math.dist(tip, (c["x"], c["y"])) <= wide for c in h):
            return None, "", {"rows": 2}
    return g, via, {"score_pt": round(score, 2)}


def stack_row_at(lead: dict, rows: Sequence[Sequence[dict]]
                 ) -> Tuple[Optional[Dict[str, Any]], str]:
    """(stack, why) for a LAYERLESS sheet: the ROW of pipe symbols the arrow
    points at - the row of the leader's own ink that its line enters first
    (within one arrowhead's length past the tip, the rim widened as in
    stack_at). A leader that ends square on the side of a row reaches two of
    its circles equally early: that is one row, not two stacks. An arrow that
    enters no row may still lie over one, or stop beside one (_fallback_row): the
    stack then carries `via` and the note's count decides. None, with why,
    when it enters no row, or two different rows equally early, or the row is
    longer than ROW_MAX_CIRCLES."""
    tip, u, reach = lead["tip"], lead["dir"], lead.get("arrow_len") or 0.0
    mine = [g for g in rows if g and g[0]["layer"] == lead["layer"]]
    hits = []
    for g in mine:
        best = None
        for c in g:
            t = _ray_entry(tip, u, c)
            if t is not None and t <= reach:
                fx, fy = c["x"] - tip[0], c["y"] - tip[1]
                along = fx * u[0] + fy * u[1]
                off = math.sqrt(max(fx * fx + fy * fy - along * along, 0.0)) if along > 0 \
                    else math.hypot(fx, fy)
                if best is None or (t, off) < best:
                    best = (t, off)
        if best is not None:
            hits.append((best[0], best[1], g))
    via, numbers = None, {}
    if not hits:
        fb, via, numbers = _fallback_row(lead, mine)
        if fb is None:
            near = min((c for g in mine for c in g),
                       key=lambda c: math.dist(tip, (c["x"], c["y"])), default=None)
            d = (f"; nearest pipe circle's rim "
                 f"{abs(math.dist(tip, (near['x'], near['y'])) - near['r']):.1f}pt from the tip"
                 if near else "; the sheet draws no pipe circle in the leader's ink")
            if numbers.get("rows"):
                d += "; more than one row lies as near"
            return None, f"the arrow points at no pipe circle{d}"
        hits = [(0.0, numbers["score_pt"], fb)]
    t0 = min(h[0] for h in hits)
    first = [h for h in hits if h[0] - t0 <= JOIN_PT]
    if len(first) > 1:
        return None, f"the arrow reaches {len(first)} rows of pipe circles at once, not one row"
    _t, off, g = first[0]
    if len(g) > ROW_MAX_CIRCLES:
        return None, f"the row the arrow points at holds {len(g)} circles (more than {ROW_MAX_CIRCLES})"
    cx = sum(c["x"] for c in g) / len(g)
    cy = sum(c["y"] for c in g) / len(g)
    out = {"x": cx, "y": cy, "r": max(c["r"] for c in g),
           "layers": sorted({c["layer"] for c in g}), "systems": [],
           "drawn": "closed", "entry_pt": round(t0, 2), "aim_off_pt": round(off, 2),
           "circles": [{"x": c["x"], "y": c["y"], "r": c["r"], "width": c.get("width")} for c in g],
           "apart": [{"x": c["x"], "y": c["y"], "r": c["r"], "width": c.get("width")}
                     for c in _apart_of(g, rows)]}
    if via:
        out["via"] = via
        return out, f"the arrow points at the row ({via}; the note's count decides)"
    return out, "the arrow points at the row"


# ── the note printed beside a tag, as real text ────────────────────────────

#: what a note line's leading word says the pipe is (the set's own legend on
#: each tag: "CW UP & DN", "V RISE & DN", "HWR UP & DN")
NOTE_SYSTEM = {"CW": "cold water", "HW": "hot water", "HWR": "hot water return",
               "S": "sanitary", "V": "vent", "ST": "storm", "G": "gas",
               "GAS": "gas", "SD": "storm"}
_NOTE_FLOW = {"UP", "DN", "DOWN", "RISE", "&", "AND", "TO", "RISER"}
#: the longest a note's line gap is, as a multiple of the median gap, before it is another note
NOTE_LINE_GAP = 1.6
#: a gap between two words, in the widths of their letters, that no line of a note has
NOTE_WORD_GAP = 2.5
#: a note line starts within this of the tag's rim, sideways
NOTE_NEAR_PT = 12.0


def _note_system(text: str) -> Optional[str]:
    """The service a line names in any of the words the riser notes are read with (lib.plan_sleeve_sizes); None when it names none, or one that is not known."""
    from lib import plan_sleeve_sizes as Z
    p = Z.parse_line(text) or Z.group_line(text)
    return p["service"] if p else None


def tag_text_from_words(tag: dict, words: Sequence[Tuple[str, float, float]]
                        ) -> Optional[Dict[str, Any]]:
    """{"id", "letter", "number"} when the tag's two halves are REAL TEXT: one
    run of letters above the diameter and one number below, words whose centres
    lie inside the circle. Else None (the tag's text is strokes: read_tags)."""
    cx, cy, r = tag["x"], tag["y"], tag["r"]
    inside = [w for w in words if math.dist((w[1], w[2]), (cx, cy)) <= r]
    top = [w[0] for w in sorted(inside, key=lambda w: w[1]) if w[2] < cy]
    bot = [w[0] for w in sorted(inside, key=lambda w: w[1]) if w[2] >= cy]
    letter, number = "".join(top).strip(), "".join(bot).strip()
    if not (_TOP.fullmatch(letter) and _BOTTOM.fullmatch(number)):
        return None
    return {"id": f"{letter}-{number}", "letter": letter, "number": number}


def _pitch(rows: Sequence[Sequence[Tuple[str, float]]]) -> Optional[float]:
    """The width of one character in the lines beside a tag: only the words' middles are known, and two words that follow each other are never closer than their letters."""
    wide = [abs(b[1] - a[1]) / ((len(a[0]) + len(b[0])) / 2 + 1) for ws in rows for a, b in zip(ws, ws[1:]) if abs(b[1] - a[1]) > 0.5]
    return min(wide) if wide else None


def _unbroken(ws: Sequence[Tuple[str, float]], w: Optional[float]) -> List[Tuple[str, float]]:
    """The words of a line from the tag outwards, up to the first gap a line of lettering does not have: what stands behind it is another note."""
    ws = list(ws)
    for k, (a, b) in enumerate(zip(ws, ws[1:])):
        if w is not None and abs(b[1] - a[1]) > NOTE_WORD_GAP * w * ((len(a[0]) + len(b[0])) / 2 + 1):
            return ws[:k + 1]
    return ws


def _nearer_tag(tag: dict, tags: Sequence[dict], side: int, x: float, y: float) -> bool:
    """Whether the line of text that starts at (x, y) stands beside another tag as it does beside this one, and closer to that one's height."""
    for t in tags:
        if t is tag:
            continue
        r = t.get("r_outer") or t["r"]
        if 0 < side * (x - t["x"]) and side * (x - t["x"]) - r <= NOTE_NEAR_PT + 14.0 and abs(y - t["y"]) < abs(y - tag["y"]) - 1.0 and abs(y - t["y"]) <= 1.5 * r:
            return True
    return False


def note_lines_from_words(tag: dict, words: Sequence[Tuple[str, float, float]], tags: Sequence[dict] = ()
                          ) -> List[Dict[str, Any]]:
    """[{"text", "system"|None, "size"|None}] top to bottom: the lines of REAL
    TEXT beside a tag. Each side of the tag is read alone; a line counts when
    its word nearest the tag has its centre within NOTE_NEAR_PT + 14 of the rim;
    lines no more than NOTE_LINE_GAP median gaps apart are one block; the note
    is the block that holds a line within the tag's own height. Notes on both
    sides, or none, give []. Words are (text, x, y) at the word's centre. `tags`:
    every tag of the sheet; a line that stands beside another tag, nearer to that
    one's height, is that tag's note and never this one's."""
    cx, cy, r = tag["x"], tag["y"], tag.get("r_outer") or tag["r"]
    found = []
    for side in (-1, 1):
        pool = [w for w in words if side * (w[1] - cx) > r and side * (w[1] - cx) <= r + NOTE_REACH_PT
                and abs(w[2] - cy) <= r + 60]
        rows: Dict[float, List[Tuple[str, float]]] = {}
        for t, x, y in sorted(pool, key=lambda w: (w[2], w[1])):
            k = next((k for k in rows if abs(k - y) <= 2.0), y)
            rows.setdefault(k, []).append((t, x))
        rows = {k: v for k, v in rows.items()
                if min(side * (x - cx) for _t, x in v) - r <= NOTE_NEAR_PT + 14.0
                and not _nearer_tag(tag, tags, side, side * min(side * x for _t, x in v), k)}
        for k, v in rows.items():
            v += [(t, x) for t, x, y in words if abs(k - y) <= 2.0 and r + NOTE_REACH_PT < side * (x - cx) <= r + NOTE_FAR_PT]
            v.sort(key=lambda t: side * t[1])
        wide = _pitch(list(rows.values()))
        # a line that goes on over or under the tag is not written beside it: its other words stand there, and it is the note of the tag it runs to
        for k in [k for k, v in rows.items() for o in [[(t, x) for t, x, y in words if abs(k - y) <= 2.0 and -r <= side * (x - cx) <= r and math.hypot(x - cx, y - cy) > r]]
                  if o and wide is not None and len(_unbroken([v[0], max(o, key=lambda t: side * t[1])], wide)) == 2]:
            del rows[k]
        rows = {k: _unbroken(v, wide) for k, v in rows.items()}
        ys = sorted(rows)
        if not ys:
            continue
        gaps = sorted(b - a for a, b in zip(ys, ys[1:]) if b - a > 2.0)
        gap = gaps[(len(gaps) - 1) // 2] if gaps else 12.0      # of two, the smaller: the larger is the step to the next note
        blocks, cur = [], [ys[0]]
        for a, b in zip(ys, ys[1:]):
            if b - a <= NOTE_LINE_GAP * gap:
                cur.append(b)
            else:
                blocks.append(cur)
                cur = [b]
        blocks.append(cur)
        for b in blocks:
            if any(abs(y - cy) <= r for y in b):
                found.append([sorted(rows[y], key=lambda t: t[1]) for y in b])
    if len(found) != 1:
        return []
    out = []
    for ws in found[0]:
        text = " ".join(t for t, _x in ws)
        toks = re.findall(r"[A-Za-z]+", text.upper())
        lead = toks[0] if toks else ""
        system = NOTE_SYSTEM.get(lead) if all(t in _NOTE_FLOW for t in toks[1:]) else None
        if system is None and lead not in _NOTE_FLOW:
            system = _note_system(text)
        out.append({"text": text, "system": system, "size": printed_size(text), "lead": lead})
    return out


# ── reading the tags ───────────────────────────────────────────────────────

def signature(polys: Sequence[Sequence[Tuple[float, float]]], scaled: bool = False) -> frozenset:
    """The glyph's strokes relative to their own box, on a lattice: two
    halves with the same signature are the same glyph of the same font.

    `scaled`: the box is stretched to a unit square first (SIGNATURE_GRID
    cells a side), so one glyph printed narrower is still that glyph - a
    three-character tag compresses its digits (the "2" of V-1-2 on P-301.00
    alone read "7" in every rendering; pooled with the set's other 2s it is
    a 2)."""
    pts = [p for pl in polys for p in pl]
    x0, y0 = min(p[0] for p in pts), min(p[1] for p in pts)
    w = max(p[0] for p in pts) - x0
    h = max(p[1] for p in pts) - y0
    if scaled:
        sx = max(w, 0.3 * h, 1e-6) / SIGNATURE_GRID
        sy = max(h, 0.3 * w, 1e-6) / SIGNATURE_GRID
    else:
        sx = sy = SIGNATURE_LATTICE_PT
    out = set()
    for pl in polys:
        k = tuple((round((x - x0) / sx), round((y - y0) / sy)) for x, y in pl)
        out.add(min(k, k[::-1]))
    return frozenset(out)


def _box(polys):
    pts = [p for pl in polys for p in pl]
    return (min(p[0] for p in pts), min(p[1] for p in pts),
            max(p[0] for p in pts), max(p[1] for p in pts))


#: two strokes are one character when their x-extents come this close (pt);
#: SHX lettering on the PL set spaces its characters 1.6pt apart
CHAR_JOIN_PT = 0.5


def characters(polys) -> List[List[Sequence[Tuple[float, float]]]]:
    """The half's strokes grouped into characters, left to right: strokes
    whose x-extents overlap or come within CHAR_JOIN_PT are one character."""
    items = sorted(polys, key=lambda pl: min(p[0] for p in pl))
    out: List[List] = []
    hi = None
    for pl in items:
        x0, x1 = min(p[0] for p in pl), max(p[0] for p in pl)
        if out and x0 <= hi + CHAR_JOIN_PT:
            out[-1].append(pl)
            hi = max(hi, x1)
        else:
            out.append([pl])
            hi = x1
    return out


def is_dash(char, height: float) -> bool:
    """One straight horizontal stroke, narrower than the lettering is tall,
    in its middle band: the dash in "1-2" (one vent through the roof for
    stacks 1 and 2). Read from the strokes - OCR drops it (measured: V-1-2
    on P-205.00 read "12" in every rendering)."""
    if len(char) != 1 or len(char[0]) != 2:
        return False
    (x0, y0), (x1, y1) = char[0]
    return abs(y1 - y0) <= 0.05 * height and 0 < abs(x1 - x0) < height


#: the line along the foot of a stroked 2: this near the bottom of the figure, and this much of its width
FOOT_AT, FOOT_WIDE = 0.06, 0.6


def is_two(char) -> bool:
    """Whether a figure stands on a line drawn along its foot that a slanted stroke comes down to at its left end: a 2, never a 7, which ends in a point. In
    thin stroked lettering the OCR reads the one as the other in most renderings."""
    x0, y0, x1, y1 = _box(char)
    w, h = x1 - x0, y1 - y0
    if w <= 0 or h <= 0:
        return False
    legs = [(p, q) for pl in char for a, b in zip(pl, pl[1:]) for p, q in ((a, b), (b, a))]
    feet = [p for p, q in legs if q[0] - p[0] >= FOOT_WIDE * w and max(y1 - p[1], y1 - q[1]) <= FOOT_AT * h and p[0] - x0 <= 0.2 * w]
    return any(math.dist(p, f) <= 0.05 * h and p[1] - q[1] >= 0.2 * h and q[0] - p[0] >= 0.2 * w for f in feet for p, q in legs)


def _layout(top, bottom_chars, h):
    """Where each glyph goes on the composed line: the top half, then each
    character of the bottom half, wide apart so each reads as its own box."""
    gap = 1.6 * h
    slots, ox = [], h
    bt = _box(top)
    slots.append(("top", top, bt, ox))
    ox += (bt[2] - bt[0]) + gap
    for i, ch in enumerate(bottom_chars):
        bb = _box(ch)
        slots.append((i, ch, bb, ox))
        ox += max(bb[2] - bb[0], 0.4 * h) + gap
    return slots, ox + h


def compose(top, bottom_chars, scale: float, width: int, h: float):
    """PNG of the tag on ONE line - the top half, then every non-dash
    character of the bottom half - and each slot's x range (px)."""
    from PIL import Image, ImageDraw
    slots, total = _layout(top, bottom_chars, h)
    img = Image.new("L", (int(total * scale) + 1, int(3 * h * scale) + 1), 255)
    dr = ImageDraw.Draw(img)
    ranges = []
    for key, polys, bb, ox in slots:
        for pl in polys:
            pts = [((x - bb[0] + ox) * scale, (y - bb[1] + h + (h - (bb[3] - bb[1])) / 2) * scale)
                   for x, y in pl]
            dr.line(pts, fill=0, width=width)
        w = max(bb[2] - bb[0], 0.4 * h)
        ranges.append((key, (ox - 0.8 * h) * scale, (ox + w + 0.8 * h) * scale))
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="PNG")
    return buf.getvalue(), ranges


def _assign(reads, ranges) -> Dict[Any, str]:
    """{slot: text}. A read of one character goes to the slot its centre
    is in. A read of several - OCR joining boxes ("V12", "12") - is split
    one character per slot only when its letters and digits match the
    slots exactly (letters to the top, one digit per character slot);
    anything else is dropped, never guessed into a slot."""
    out: Dict[Any, str] = {}
    digit_slots = [k for k, _lo, _hi in ranges if k != "top"]
    for x, _y, text, _score in reads:
        t = re.sub(r"[\s\-_~一—–]+", "", str(text)).upper()
        if not t:
            continue
        inside = [k for k, lo, hi in ranges if lo <= x <= hi]
        m = re.fullmatch(r"([A-Z]*)(\d*)", t)
        if m and len(m.group(2)) > 1 and len(m.group(2)) == len(digit_slots):
            if m.group(1):
                out["top"] = m.group(1)
            for k, c in zip(digit_slots, m.group(2)):
                out[k] = c
            continue
        if len(inside) == 1 and (inside[0] == "top" or len(t) == 1):
            out[inside[0]] = t
    return out


def vote(readings: Sequence[Optional[str]], attempts: int) -> Tuple[Optional[str], str]:
    """(label, why): the reading that is a MAJORITY of the readings that
    read anything, with at least twice the votes of any other and at least
    two; else (None, the tally). Renderings that read nothing are reported,
    not counted against it - pooled over every instance of a glyph, they
    are many (a lone SHX 3 is often not seen at all)."""
    c = Counter(r for r in readings if r)
    read = sum(c.values())
    tally = ", ".join(f"{k} x{v}" for k, v in c.most_common()) or "nothing read"
    if not c:
        return None, f"unread ({tally} of {attempts} renderings)"
    (best, n), *rest = c.most_common()
    second = rest[0][1] if rest else 0
    if n >= 2 and n >= 2 * second and 2 * n > read:
        return best, f"{tally} of {attempts} renderings"
    return None, f"contested ({tally} of {attempts} renderings)"


_CHAR = re.compile(r"^[0-9]$")

#: Two digits are one glyph when their strokes, each drawn into its own
#: box, overlap this much (intersection over union). Measured 2026-10-28 on
#: every digit of every PL tag: one digit's variants overlap 0.89-1.00, two
#: different digits at most 0.64 - this sits in the gap, and the gap is
#: reported, not tuned: a set whose digits fall inside it pools nothing new.
GLYPH_SAME_IOU = 0.8


def _raster(polys, w: int = 24, h: int = 36):
    from PIL import Image, ImageDraw
    import numpy as np
    x0, y0, x1, y1 = _box(polys)
    sx, sy = max(x1 - x0, 0.3 * (y1 - y0), 1e-6), max(y1 - y0, 1e-6)
    im = Image.new("L", (w, h), 0)
    dr = ImageDraw.Draw(im)
    for pl in polys:
        dr.line([((x - x0) / sx * (w - 5) + 2, (y - y0) / sy * (h - 5) + 2) for x, y in pl],
                fill=255, width=3)
    return np.asarray(im) > 0


def glyph_groups(examples: Dict[Any, Sequence]) -> Dict[Any, Any]:
    """{key: group}: digits whose rasters overlap GLYPH_SAME_IOU or more are
    one group (joined transitively), so every instance of a digit votes
    together however its strokes round."""
    keys = list(examples)
    ras = {k: _raster(examples[k]) for k in keys}
    parent = {k: k for k in keys}

    def find(k):
        while parent[k] != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k
    for i, a in enumerate(keys):
        for b in keys[i + 1:]:
            inter = (ras[a] & ras[b]).sum()
            union = (ras[a] | ras[b]).sum()
            if union and inter / union >= GLYPH_SAME_IOU:
                parent[find(a)] = find(b)
    return {k: find(k) for k in keys}


def memo_reader(reader: Callable[[bytes], list]) -> Callable[[bytes], list]:
    """`reader` that reads each distinct image once.

    The OCR is a function of the PNG's bytes, and the pass sends it the SAME
    bytes over and over: every tag with the same strokes composes to the same
    line in each of the RENDERINGS, and every note with the same strokes to
    the same image. Measured on Baily's plumbing set: 1416 tag renderings,
    472 notes, one OCR call each (0.4 s on this PC, 1-2 s on the server) for
    the answers a handful of distinct images give. The votes still count
    every tag - only the read is shared. A fresh list per call, so no caller
    can change another's answer. Idempotent: a memoized reader is returned
    as it is."""
    if getattr(reader, "is_memo", False):
        return reader
    seen: Dict[bytes, list] = {}

    def read(png: bytes) -> list:
        key = hashlib.sha256(png).digest()
        got = seen.get(key)
        if got is None:
            got = seen[key] = list(reader(png))
        return list(got)

    def prefill(pngs: Iterable[bytes], workers: int = 1,
                tick: Optional[Callable[[int, int], Any]] = None) -> None:
        """Read every distinct image not yet read, `workers` at a time.

        Each read is a function of its image's bytes alone, so the answers
        are the ones `read` would have given one by one, in any order; a
        failed read is not stored (read() then raises it as before)."""
        todo: Dict[bytes, bytes] = {}
        for png in pngs:
            k = hashlib.sha256(png).digest()
            if k not in seen and k not in todo:
                todo[k] = png
        if not todo:
            return
        counted = {"n": 0}
        lock = threading.Lock()

        def said(n: int) -> None:                    # images read of the total: the stage's progress
            if tick is not None:
                try:
                    tick(n, len(todo))
                except Exception:
                    pass
        said(0)

        def one(item):
            try:
                return item[0], list(reader(item[1]))
            except Exception:                        # left unread: read() raises it, as ever
                return item[0], None
            finally:
                with lock:
                    counted["n"] += 1
                    n = counted["n"]
                said(n)
        if workers > 1 and len(todo) > 1:
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=workers) as pool:
                done = list(pool.map(one, todo.items()))
        else:
            done = [one(i) for i in todo.items()]
        for k, got in done:
            if got is not None:
                seen[k] = got
    read.is_memo = True                              # type: ignore[attr-defined]
    read.prefill = prefill                           # type: ignore[attr-defined]
    read.distinct = lambda: len(seen)                # type: ignore[attr-defined]
    return read


def tag_renderings(t: dict) -> List[Tuple[Any, Tuple[bytes, list]]]:
    """[(rendering, (png, ranges))] for one tag, as read_tags composes them."""
    h = max(_box(t["top"])[3] - _box(t["top"])[1], _box(t["bottom"])[3] - _box(t["bottom"])[1], 1.0)
    digits = [c for c in characters(t["bottom"]) if not is_dash(c, h)]
    return [((scale, width), compose(t["top"], digits, scale, width, h))
            for scale, width in RENDERINGS]


def _strict(decided: Dict[Any, Tuple[Optional[str], str]], group: Dict[Any, Any],
            pooled: Dict[Any, List[Optional[str]]], ptries: Counter
            ) -> Dict[Any, Tuple[Optional[str], str]]:
    """read_tags(strict=True): drop a decided label that fewer than half of all
    the glyph group's renderings read, then drop every label that two different
    glyph groups both decided (the two are not both that character)."""
    out = dict(decided)
    for k, (lab, why) in decided.items():
        g = group.get(k, k)
        if lab and 2 * sum(1 for r in pooled[g] if r == lab) <= ptries[g]:
            out[k] = (None, f"not proven: {lab!r} is read in only "
                            f"{sum(1 for r in pooled[g] if r == lab)} of {ptries[g]} renderings ({why})")
    by_label: Dict[str, set] = defaultdict(set)
    # digits only: the letter half is keyed by its own strokes, and the same
    # letter drawn at two fractional positions is two keys and one letter
    for k, (lab, _why) in out.items():
        if lab and k[0] == "char":
            by_label[lab].add(group.get(k, k))
    for k, (lab, why) in list(out.items()):
        if lab and k[0] == "char" and len(by_label[lab]) > 1:
            out[k] = (None, f"two different glyph shapes both read {lab!r} "
                            f"({len(by_label[lab])} groups): neither is proven ({why})")
    return out


def read_tags(tags: Sequence[dict], reader: Optional[Callable[[bytes], list]] = None,
              composed: Optional[Dict[int, list]] = None, strict: bool = False) -> None:
    """Fill each tag's "id", "letter", "number", "read_why" in place.

    THE LETTER is voted per top half, THE NUMBER per CHARACTER: each digit
    is a glyph, and every instance of that glyph in the set votes on it
    (pass every tag of the set at once). A dash is read from its stroke
    (is_dash), never from OCR. A tag is read only when its letter and every
    one of its digits is decided.

    `strict` (the LAYERLESS sheets' reading): a label stands only when MORE THAN
    HALF of ALL the renderings tried read it (a glyph the engine sees in half its
    renderings and names the same way in all of those, as Baily's SHX 8 read "0"
    in 4 of 8, is not read), and when no OTHER glyph group of the set was decided
    as the same label (two different shapes cannot both be one digit: Baily's SHX
    2 read "7" in 15 of 24 beside the real 7 read "7" in 8 of 8, and both are
    refused). A tag that two readings disagree on stays unread, never the likelier.

    `reader(png) -> [(cx, cy, text, score)]` is lib.plan_ocr._boxes by
    default; a test hands in its own."""
    if reader is None:
        from lib import plan_ocr
        reader = plan_ocr._boxes
    reader = memo_reader(reader)
    votes: Dict[Tuple[str, frozenset], List[Optional[str]]] = defaultdict(list)
    tries: Counter = Counter()
    examples: Dict[Any, Sequence] = {}
    for t in tags:
        h = max(_box(t["top"])[3] - _box(t["top"])[1], _box(t["bottom"])[3] - _box(t["bottom"])[1], 1.0)
        chars = characters(t["bottom"])
        layout = [("-" if is_dash(c, h) else c) for c in chars]
        digits = [c for c in layout if c != "-"]
        t["_keys"] = {"top": ("top", signature(t["top"])),
                      "chars": [("-", None) if c == "-" else ("char", signature(c, scaled=True))
                                for c in layout]}
        for c, key in zip(layout, t["_keys"]["chars"]):
            if key[0] == "char":
                examples.setdefault(key, c)
        for scale, width in RENDERINGS:
            png, ranges = (composed[id(t)][RENDERINGS.index((scale, width))][1]
                           if composed else compose(t["top"], digits, scale, width, h))
            got = _assign(reader(png), ranges)
            top = got.get("top")
            votes[t["_keys"]["top"]].append(top if top and _TOP.fullmatch(top) else None)
            tries[t["_keys"]["top"]] += 1
            k = 0
            for key in t["_keys"]["chars"]:
                if key[0] == "-":
                    continue
                txt = got.get(k)
                votes[key].append(txt if txt and _CHAR.fullmatch(txt) else None)
                tries[key] += 1
                k += 1
    # every variant of one digit votes together (glyph_groups)
    group = glyph_groups(examples)
    pooled: Dict[Any, List[Optional[str]]] = defaultdict(list)
    ptries: Counter = Counter()
    for k, v in votes.items():
        g = group.get(k, k)
        pooled[g] += v
        ptries[g] += tries[k]
    decided = {k: vote(pooled[group.get(k, k)], ptries[group.get(k, k)]) for k in votes}
    if strict:
        decided = _strict(decided, group, pooled, ptries)
    for k, c in examples.items():
        if decided[k][0] == "7" and is_two(c):
            decided[k] = ("2", f"{decided[k][1]}; it stands on a line along its foot, which no 7 has")
    for t in tags:
        letter, why_l = decided[t["_keys"]["top"]]
        parts, whys, ok = [], [], True
        for key in t["_keys"]["chars"]:
            if key[0] == "-":
                parts.append("-")
                continue
            ch, why = decided[key]
            whys.append(why)
            ok = ok and ch is not None
            parts.append(ch or "?")
        number = "".join(parts) if ok and parts else None
        if number and not _BOTTOM.fullmatch(number):
            ok, number = False, None
        t["letter"], t["number"] = letter, number
        t["id"] = f"{letter}-{number}" if letter and number else None
        t["read_why"] = f"letter: {why_l}; number {''.join(parts)}: " + " / ".join(whys)
        del t["_keys"]


# ── the annotation printed beside a tag (size, UP / DN) ────────────────────

#: how far beside the tag its note is looked for (pt). A note that is still going on there is followed to its end (note_strokes_on), as far as NOTE_FAR_PT
NOTE_REACH_PT = 140.0
NOTE_FAR_PT = 600.0


def _strokes_in_a_tag(sheet: Sheet, tags: Sequence[dict]) -> List[bool]:
    """[bool] per stroke of the sheet: is it inside any of `tags` (the circle
    widened by JOIN_PT, as `_inside` is asked below)? The answer is the same
    for every tag's note, so it is read once per sheet and tag list."""
    key = tuple((t["x"], t["y"], t["r"]) for t in tags)
    got = getattr(sheet, "_in_a_tag", None)
    if got is not None and got[0] == key and got[1] == len(sheet.strokes):
        return got[2]
    flags = [False] * len(sheet.strokes)
    for t in tags:
        for k in sheet.strokes_within(t["x"], t["y"], t["r"] + 2 * JOIN_PT):
            if not flags[k] and _inside(sheet.strokes[k][0], t["x"], t["y"], t["r"] + JOIN_PT):
                flags[k] = True
    sheet._in_a_tag = (key, len(sheet.strokes), flags)
    return flags


def note_strokes(sheet: Sheet, tag: dict, leaders: Sequence[dict], tags: Sequence[dict]
                 ) -> Dict[str, List[List[Tuple[float, float]]]]:
    """{"left": polys, "right": polys}: own-layer, non-pipe strokes inside the
    tag's band (its diameter high), beside it, that are not a leader and not
    inside any tag - the note the tag prints ("1" DHW UP&DN")."""
    cx, cy, r = tag["x"], tag["y"], tag["r"]
    lead_pts = [p for ld in leaders for p in ld["path"]]
    out = {"left": [], "right": []}
    import numpy as np
    a = sheet.stroke_arrays()
    # the band, for the whole sheet at once (Sheet.stroke_arrays: a necessary
    # condition, the exact test below still decides); then the strokes inside
    # some tag, worked out once per sheet and not once per tag
    band = a["own"] & (((a["y0"] >= cy - r - PREFILTER_SLOP_PT)
                        & (a["y1"] <= cy + r + PREFILTER_SLOP_PT)) | a["empty"])
    inside_a_tag = _strokes_in_a_tag(sheet, tags)
    for k in np.nonzero(band)[0].tolist():
        pl, layer, _pid = sheet.strokes[k]
        if PIPE_LAYER.search(layer):
            continue
        # every test here is a plain `continue`, so their order cannot change
        # what is kept
        if not all(cy - r <= p[1] <= cy + r for p in pl):
            continue
        if inside_a_tag[k]:
            continue
        if len(pl) == 2 and any(_near(p, q) for p in pl for q in lead_pts):
            continue
        xs = [p[0] for p in pl]
        if all(cx + r < x <= cx + r + NOTE_REACH_PT for x in xs):
            out["right"].append(pl)
        elif all(cx - r - NOTE_REACH_PT <= x < cx - r for x in xs):
            out["left"].append(pl)
    return out


def note_strokes_on(sheet: Sheet, tag: dict, out: Dict[str, list], leaders: Sequence[dict], tags: Sequence[dict]) -> Dict[str, list]:
    """The strokes of `note_strokes` without the leaders of the OTHER tags (a leader's shelf that runs through a letter), and with the rest of a note that runs
    on past NOTE_REACH_PT: a note cut there lost its first or its last characters, and what was left read as another size. Only lettering that goes on
    without a gap a note does not have is taken."""
    import numpy as np
    from lib import plan_stroke_text as T
    cx, cy, r = tag["x"], tag["y"], tag["r"]
    ends = {(round(p[0], 1), round(p[1], 1)) for t in tags if t is not tag for ld in t.get("leaders") or () for p in ld.get("path") or ()}
    mine = {side: [pl for pl in pls if not (len(pl) == 2 and all((round(p[0], 1), round(p[1], 1)) in ends for p in pl))] for side, pls in out.items()}
    near_ends = [p for ld in leaders for p in ld["path"]]
    a = sheet.stroke_arrays()
    band = np.nonzero(a["own"] & ~a["empty"] & (a["y0"] >= cy - r - PREFILTER_SLOP_PT) & (a["y1"] <= cy + r + PREFILTER_SLOP_PT)
                      & (a["x1"] >= cx - NOTE_FAR_PT) & (a["x0"] <= cx + NOTE_FAR_PT))[0].tolist()
    in_tag = _strokes_in_a_tag(sheet, tags)
    for side, s in (("right", 1), ("left", -1)):
        if not mine[side]:
            continue
        tall = sorted(b[3] - b[1] for b in map(T.box, T.joined([pl for pl in mine[side] if pl])))      # of whole characters: a curve is drawn as many short pieces
        h = tall[int(0.75 * (len(tall) - 1))]
        edge = max(s * p[0] for pl in mine[side] for p in pl)
        if h <= 0 or edge < s * cx + r + NOTE_REACH_PT - T.BLOCK_GAP * h and (s < 0 or not sheet.over_edge or edge < sheet.edge - T.BLOCK_GAP * h):
            continue
        have = {id(pl) for pl in out[side]}
        far = [pl for pl in [sheet.strokes[k][0] for k in band if not in_tag[k]] + (sheet.over_edge if s > 0 else [])
               if id(pl) not in have and max(s * p[0] for p in pl) > s * cx + r and all(cy - r <= p[1] <= cy + r for p in pl)
               and max(p[0] for p in pl) - min(p[0] for p in pl) <= 3 * h
               and not (len(pl) == 2 and (all((round(p[0], 1), round(p[1], 1)) in ends for p in pl) or any(_near(p, q) for p in pl for q in near_ends)))]
        for lo, hi, pl in sorted(((min(s * p[0] for p in pl), max(s * p[0] for p in pl), k) for k, pl in enumerate(far)), key=lambda q: q[:2]):
            if lo > edge + T.BLOCK_GAP * h:
                break
            if hi > edge - 3 * h:                      # what stands well inside the reach was already looked at
                mine[side].append(far[pl])
                edge = max(edge, hi)
    return mine


def read_note(polys, reader=None, scale: float = 10, width: int = 3) -> str:
    if not polys:
        return ""
    if reader is None:
        from lib import plan_ocr
        reader = plan_ocr._boxes
    reader = memo_reader(reader)
    png, mid = note_image(polys, scale, width)
    # line by line: the note beside a split circle prints a line by each half
    return " ".join(str(t) for _x, _y, t, _s in sorted(reader(png),
                                                       key=lambda r: (r[1] > mid, r[0])))


def _note_by_strokes(polys: Dict[str, Sequence], x: float, r: float) -> Optional[Dict[str, List[str]]]:
    """{side: [line, ...]} of the tag's own note read from its strokes ("?" for a character that is not read); None when there is none. A tag's note stands
    at its rim: of several blocks on a side it is the nearest, and a note on the other side that stands clearly farther off is a neighbour's."""
    from lib import plan_stroke_text as T
    got = {}
    for side, pl in (polys or {}).items():
        try:
            bs = T.blocks(pl) if pl else []
            straight = [p for p in pl or () if len(p) == 2]
            if len(straight) < len(pl or ()) and (not bs or any("?" in t or '""' in t for _b, ls in bs for t in ls)):
                # a revision cloud is drawn in curves over the note, the lettering in straight strokes: read again without the curves
                again = T.blocks(straight) if straight else []
                if sum(t.count("?") + t.count('""') for _b, ls in again for t in ls) < sum(t.count("?") + t.count('""') for _b, ls in bs for t in ls) or again and not bs:
                    bs = again
        except Exception:                            # a note that cannot be read never sinks the stacks
            logger.exception("a note's strokes could not be read")
            bs = []
        if bs:
            bx, text = bs[0] if side == "right" else bs[-1]
            got[side] = (max(0.0, bx[0] - (x + r) if side == "right" else (x - r) - bx[2]), text)
    if len(got) == 1:                                # writing at the rim that cannot be read (a revision cloud over it) is its own, not the far side's
        side, other = next(iter(got)), next((k for k in (polys or {}) if k not in got and polys[k]), None)
        if other:
            tall = [pl for pl in polys[other] if max(p[1] for p in pl) - min(p[1] for p in pl) >= r / 4]      # a letter's stroke, not a dash
            gap = min((max(0.0, min(p[0] for p in pl) - (x + r) if other == "right" else (x - r) - max(p[0] for p in pl)) for pl in tall), default=None)
            if gap is not None and got[side][0] > 2 * gap + r / 2:
                got.pop(side)
    if len(got) == 2:
        near = min(got, key=lambda k: got[k][0])
        far = "left" if near == "right" else "right"
        if got[far][0] > 2 * got[near][0] + r / 2:
            got.pop(far)
    return {k: v[1] for k, v in got.items()} or None


def note_image(polys, scale: float = 10, width: int = 3) -> Tuple[bytes, float]:
    """(PNG, vertical middle in px) of a note's strokes, as read_note shows them to the reader."""
    from PIL import Image, ImageDraw
    pts = [p for pl in polys for p in pl]
    x0, y0 = min(p[0] for p in pts) - 4, min(p[1] for p in pts) - 4
    x1, y1 = max(p[0] for p in pts) + 4, max(p[1] for p in pts) + 4
    img = Image.new("L", (int((x1 - x0) * scale) + 1, int((y1 - y0) * scale) + 1), 255)
    dr = ImageDraw.Draw(img)
    for pl in polys:
        dr.line([((x - x0) * scale, (y - y0) * scale) for x, y in pl], fill=0, width=width)
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="PNG")
    return buf.getvalue(), img.height / 2.0


def printed_size(note: str) -> Optional[str]:
    """The pipe size a note prints ('4" UP' -> '4"'), or None."""
    m = _SIZE.search(str(note or "").replace("”", '"').replace("“", '"'))
    return (re.sub(r"\s+", " ", m.group(1)).strip() + '"') if m else None


#: the start of the reason of every tag on a sheet with layers where no pipe was read
NO_PIPE_LAYER = "no layer of the drawing could be proven to hold its pipes"

# ── one sheet ──────────────────────────────────────────────────────────────

def no_pipe_layer(page) -> str:
    """Why no pipe of a sheet with layers was read: which layers look like pipes and were not taken for this sheet's own (lib.plan_pipe_layers)."""
    seen = getattr(page, "unread_pipe_layers", None) or []
    return NO_PIPE_LAYER + (": " + ", ".join(seen[:4]) + (f" and {len(seen) - 4} more" if len(seen) > 4 else "") + " could belong to another drawing under it"
                            if seen else "")


def locate(page, *, tags_only: bool = False) -> Dict[str, Any]:
    """{"tags": [...], "pipes": n} for one plumbing sheet: each split-circle
    tag with its leaders and, for each leader, the stack at its end or why
    none. Tag text is NOT read here (read_tags, over the whole set)."""
    sheet = Sheet(page)
    tags = split_circle_tags(sheet)
    pipes = pipe_circles(sheet)
    # an arrow may well end on a pipe where not one pipe of the sheet was read: that is then the reason, and no fault of the arrow
    none_read = None if sheet.layerless or sheet.pipes or sheet.pipe_segs or sheet.pipe_curves else no_pipe_layer(page)
    for t in tags:
        t["leaders"] = []
        if sheet.layerless:
            t["layerless"] = True
        if tags_only:
            continue
        for ld in trace_leaders(sheet, t, tags):
            if sheet.layerless:
                st, why = stack_row_at(ld, symbol_rows(sheet))
            else:
                st, why = stack_at(ld, pipes)
                why = why if st else none_read or why
            t["leaders"].append({"path": ld["path"], "tip": ld["tip"], "layer": ld["layer"],
                                 "stack": st, "why": why, **({"reached": ld["reached"]} if ld.get("reached") else {})})
    for t in [] if tags_only else tags:
        own = [{"path": l["path"]} for l in t["leaders"]]
        t["note_polys"] = note_strokes_on(sheet, t, note_strokes(sheet, t, own, tags), own, tags)
        if not sheet.layerless:                         # the lines of the note over and under the tag's own height (plan_note_beyond)
            from lib import plan_note_beyond as beyond
            try:
                t["note_beyond"] = beyond.read(sheet, t, t["note_polys"], own, tags, _strokes_in_a_tag(sheet, tags), lambda side, x, y, t=t: _nearer_tag(t, tags, side, x, y))
            except Exception:                           # the note then says what stands beside the tag
                logger.exception("the lines over and under a riser's tag could not be read")
    if sheet.layerless and not tags_only and tags:
        _layerless_reads(page, sheet, tags)
    out = {"tags": tags, "pipes": len(pipes), "sheet": sheet, "pipe_segments": sheet.pipe_segs,
           "pipe_curves": sheet.pipe_curves}
    if sheet.layerless:
        out["round_symbols"] = sheet.symbols
    if sheet.layerless and not tags_only and sheet.symbols:
        # no layer says which line is a pipe: read the runs from the ink (plan_stacks_runs)
        from lib.plan_stacks_runs import pipe_runs
        try:
            words = list(page.words)
        except Exception:
            words = []
        got = pipe_runs(page.drawings, words, sheet.symbols, sheet.edge)
        out.update(pipe_segments=got["segs"], pipe_curves=got["curves"], pipe_runs=got)
    if not tags_only:
        # the vents, drains and pipes no round tag points at (plan_stacks_symbols): named once the whole set is read
        from lib import plan_stacks_symbols as symbols
        try:
            out["symbol_candidates"] = symbols.candidates(page, sheet, tags)
        except Exception as e:                      # never the stacks' problem: the row says it was not read
            logger.exception("pipe symbols of a sheet could not be read")
            out["symbols_failed"] = f"{type(e).__name__}: {e}"
        else:
            # "UP TO RD/ORD" with an arrow to a ring that has no tag (plan_end_notes)
            from lib import plan_end_notes as ends
            c = out["symbol_candidates"]
            try:
                c["end_notes"] = ends.read(page, sheet, [r for r in c["rings"] + c.get("part_rings", []) if not symbols._is_claimed(r, c["claimed"])], tags)
            except Exception:                           # a note that cannot be read leaves the end as it was: asked about
                logger.exception("the notes of a sheet's pipe ends could not be read")
    return out


def pipe_symbols_row(track: str, p_page: dict, a_page: Optional[dict], got: dict, reg: Optional[dict], usable: bool,
                     why_not: Sequence[str], refused: Optional[str] = None, level: Optional[str] = None,
                     typical: Optional[Sequence[str]] = None, floors: Optional[Sequence[str]] = None) -> List[Dict[str, Any]]:
    """The one "pipe_symbols" row of a plumbing plan on a track (plan_stacks_symbols.row): every vent, drain and pipe symbol no round tag
    points at, and what of them has no name. Beside the "stack" rows, never among them."""
    from lib import plan_stacks_symbols as symbols
    base = {k: v for k, v in pipe_segment_row(track, p_page, a_page, (), reg, usable, why_not, refused=refused, level=level, floors=floors, typical=typical).items()
            if k not in ("segments", "segments_p", "curves", "curves_p", "systems")}
    base.update(sheet_title=p_page.get("sheet_title"))
    if got.get("symbols_named") is None:
        return [dict(base, record_type=symbols.RECORD_TYPE, row_version=symbols.ROW_VERSION, status="failed", symbols=[], unread=[],
                     reason=got.get("symbols_failed") or "the sheet's pipe symbols were not read")]
    placed = refused is None and usable and reg is not None
    return [dict(symbols.row(base, got["symbols_named"], (lambda x, y: to_arch(x, y, reg)) if placed else None,
                              scale_of(reg)), status="read")]


def _layerless_reads(page, sheet: Sheet, tags: Sequence[dict]) -> None:
    """What a layerless sheet's REAL TEXT adds: the note lines beside each tag
    (`note_lines`) and the tag's own text when it is printed as text
    (`text_id`, tag_text_from_words); and two arrows that reach one row of
    circles (`shared_row`). The page's words are its own 30 s parse, read only here."""
    from lib.plan_drops import pipes_named
    try:
        words = list(page.words)
    except Exception:                                  # no text layer: strokes alone
        words = []
    for t in tags:
        t["note_lines"] = note_lines_from_words(t, words, tags) if words else []
        t["text_id"] = tag_text_from_words(t, words) if words else None
    claimed: Counter = Counter()
    for t in tags:
        for ld in t["leaders"]:
            for c in ((ld.get("stack") or {}).get("apart") or []):
                claimed[(round(c["x"], 1), round(c["y"], 1))] += 1
    for t in tags:
        n_notes = len(t["note_lines"])
        fits = {n_notes, pipes_named([q["text"] for q in t["note_lines"]])}      # "CW & HW DROP" is one line and two pipes
        for ld in t["leaders"]:
            st = ld.get("stack")
            if not st or not st.get("circles"):
                continue
            n = len(st["circles"])
            apart = [c for c in st.get("apart") or [] if claimed[(round(c["x"], 1), round(c["y"], 1))] == 1]
            if st.get("via") and n not in fits and not (apart and n + len(apart) in fits):
                # the arrow did not enter the row: only the note's own count can say the row is
                # this tag's
                ld["stack"], ld["why"] = None, (
                    f"the arrow stops short of a row of {n} pipe circles ({st['via']}) and the "
                    f"note beside the tag lists {n_notes}: the row is not proven to be the tag's")
                continue
            if apart and n + len(apart) in fits:
                # 3 touching + 1 apart = 4 notes: the circle that stands a slot away is this
                # tag's, and the count is the proof
                st["circles"] = st["circles"] + apart
                st["x"] = sum(c["x"] for c in st["circles"]) / len(st["circles"])
                st["y"] = sum(c["y"] for c in st["circles"]) / len(st["circles"])
                st["apart_added"] = len(apart)
            st.pop("apart", None) if not st.get("apart_added") else None
    seen: Dict[Tuple, List[dict]] = defaultdict(list)
    for t in tags:
        for ld in t["leaders"]:
            st = ld.get("stack")
            if st and st.get("circles"):
                seen[tuple((round(c["x"], 1), round(c["y"], 1)) for c in st["circles"])].append(ld)
    for lds in seen.values():
        if len(lds) > 1:
            for ld in lds:
                ld["stack"], ld["why"] = None, (
                    f"{len(lds)} arrows reach the same row of pipe circles: which tag owns it is not proven")


def tag_system_check(tag: dict) -> List[str]:
    """Where a tag's letter and the pipe its leader reaches disagree: the
    letter says V, the circle is on the sanitary layer. A finding, kept on
    the row - never resolved by picking one."""
    out = []
    want = TAG_POINTS_AT.get(tag.get("letter") or "")
    for ld in tag.get("leaders") or []:
        st = ld.get("stack")
        if not st or want is None:
            continue
        if not set(st["systems"]) & want:
            out.append(f"{tag.get('id')} points at a {'/'.join(st['systems']) or 'pipe'} "
                       f"circle ({', '.join(st['layers'])})")
    return out


# ── P/A pairing by title level ─────────────────────────────────────────────

#: an NCS sheet number: discipline letter(s), series digit, two-digit
#: sequence, revision suffix



#: the level of a below-slab plan (ruling 117): not a storey, not a FLOOR_n
BELOW_SLAB = "BELOW_SLAB"
#: the level token of the first-floor architectural plan (title_level)
FIRST_FLOOR = "FLOOR_1"
#: the storeys under it, whose slab is the one on the ground when the set draws them
_UNDER_FIRST = ("SUBCELLAR", "CELLAR", "BASEMENT")
#: what a plumbing plan's title says when it is drawn below the first-floor
#: slab. NOT there: cellar, basement, below grade, sub-cellar - those name a
#: storey, and a title naming one is not read as below-slab.
_BELOW_SLAB_WORDS = _KIND.BELOW_SLAB_WORDS


def below_slab_title(title: Optional[str]) -> Optional[str]:
    """The words of a title that make it a below-slab plan ("UNDERGROUND",
    "BELOW SLAB", "UNDER-SLAB", "UNDERSLAB", "SUB-SLAB"), lower-cased, or
    None. Read from the P plan's own title and nothing else."""
    m = _BELOW_SLAB_WORDS.search(str(title or ""))
    return re.sub(r"[\s-]+", " ", m.group(1).lower()) if m else None


def _slab_of(title: Optional[str]) -> Optional[str]:
    """The storey whose slab a below-slab title says its pipes run under ("CELLAR FLOOR SANITARY PLAN UNDERGROUND" -> CELLAR,
    "FIRST UNDERGROUND FLOOR" -> FLOOR_1), or None when it names the ground only."""
    return title_level(_BELOW_SLAB_WORDS.sub(" ", str(title or "")))[0]


def _K_off(lvl: str, arch_levels: Iterable[str]) -> Optional[str]:
    from lib import plan_sheet_kind as K
    return K.offset_why([lvl], [[a] for a in arch_levels])


def title_level(title: Optional[str]) -> Tuple[Optional[str], str]:
    """(level token, why) - ONE level the title names, or None with why. A thin reader of lib.plan_sheet_kind (the ONE title adapter over
    plan_title_floors): no grammar of its own."""
    from lib import plan_sheet_kind as K
    st, lv, why = K.floors_status(title)
    if st == "named" and len(lv) == 1:
        return lv[0], "parsed"
    if st == "named" and K.is_typical_levels(lv):
        nums = [l[6:] for l in lv]
        return None, (f"title {title!r} does not name one floor: it is one plan drawn for {'levels' if lv[0].startswith('LEVEL_') else 'floors'} {', '.join(nums)} (a typical floor)")
    if st == "named":
        return None, f"title {title!r} names {len(lv)} levels ({', '.join(sorted(lv))})"
    if st in ("other", "unparsed"):
        return None, K.not_plain_floor(None, title)
    return None, f"title {title!r} names no level"


def typical_floors_of(title: Optional[str]) -> Optional[List[str]]:
    """The numbered floors a title names when it names TWO OR MORE and nothing else ("5TH, 6TH, & 7TH FLOOR PLAN" -> ["5", "6", "7"]),
    else None; the floors of "LEVELS 5-7 PLAN" are ["level 5", "level 6", "level 7"]: which floors those are the title does not say. Read through
    lib.plan_sheet_kind."""
    from lib import plan_sheet_kind as K
    st, lv, _why = K.floors_status(title)
    return [("level " if l.startswith("LEVEL_") else "") + l[6:] for l in lv] if st == "named" and len(lv) >= 2 and K.is_typical_levels(lv) else None


def _series(num: str) -> Optional[Tuple[str, str, int]]:
    """(letters, series digit, sequence) of a plan sheet number, read by lib.plan_sheet_kind.plan_number for every discipline."""
    from lib import plan_sheet_kind as K
    pn = K.plan_number(num)
    return (sheet_letters(num), pn[0], pn[1]) if pn else None


def is_plan(page: dict) -> bool:
    """A plan sheet by the ONE sheet-role rule (plan_title_floors.sheet_role). An architectural plan must also be a whole-floor plan made
    for the floor (plan_sheet_kind.not_whole_why / other_purpose_why): pair_by_title_level asks that of every A sheet."""
    from lib import plan_sheet_kind as K
    from lib import plan_title_floors as TF
    from lib.plan_sheet_ledger import purpose_of
    return (K.is_plumbing_plan(page) and not purpose_of(page.get("sheet_title"))) if K.is_discipline(page, "P") else TF.sheet_role(str(page.get("sheet_title") or "")) == "plan"


def _K_is_arch(page: dict) -> bool:
    from lib import plan_sheet_kind as K
    return K.is_discipline(page, "A")


def _K_whole(page: dict) -> Optional[str]:
    """Why an architectural sheet is not a whole-floor plan to compare against (partial, not a plan, made for another purpose), else None."""
    from lib import plan_sheet_kind as K
    return (K.not_whole_why(page.get("sheet_number"), page.get("sheet_title"))
            or K.other_purpose_why(page.get("sheet_number"), page.get("sheet_title")))


def _own_name(title: Optional[str]) -> Optional[str]:
    """A floor's own name (GROUND FLOOR, LOBBY LEVEL, PENTHOUSE) that lib.plan_title_floors does not number, as a token of its own; None when the
    title names no floor, several, or one that is read already. It says nothing of which number the floor is: only a sheet titled the SAME name goes with it."""
    from lib import plan_sheet_kind as K
    from lib import plan_sleeve_titles as N
    if K.floors_of(title) or not N.in_known_words(title):
        return None
    got = N.floor_keys(title)
    return f"NAME_{got[0].upper()}" if len(got) == 1 else None


def _known_words(title: Optional[str]) -> Optional[str]:
    from lib import plan_sleeve_titles as N
    return N.in_known_words(title)


def _named_crossed(named: Sequence[Tuple[dict, dict]], pairs: Sequence[Tuple[dict, dict, int]]) -> Dict[int, str]:
    """{id(sheet): why} for the sheets paired by a floor's own name whose numbers cross those of another pair of their series: the two series climb the same
    building, so one of the titles stands on the wrong sheet. Two sheets that print the very same title are not told apart either."""
    out: Dict[int, str] = {}
    at = lambda q: _series(q.get("sheet_number"))                                          # noqa: E731
    every = [(p, a) for p, a, _off in pairs] + list(named)
    for p, a in named:
        for q, b in every:
            if q is p or at(q)[:2] != at(p)[:2] or at(b)[:2] != at(a)[:2]:
                continue
            up, over = at(p)[2] - at(q)[2], at(a)[2] - at(b)[2]
            if up and not over and str(p.get("sheet_title")).strip().upper() == str(q.get("sheet_title")).strip().upper():
                out[id(p)] = f"{p['sheet_number']}: {q['sheet_number']} has the very same title, and nothing says which of the two is that floor's; not paired"
                break
            if up * over < 0:
                out[id(p)] = (f"{p['sheet_number']}: titled like {a['sheet_number']}, but {q['sheet_number']} goes with {b['sheet_number']}: the two numbers "
                              "cross in the series, so one of the titles contradicts its number; not paired")
                break
    return out


def is_riser_diagram(page: dict) -> bool:
    return bool(re.search(r"\bRISER\s+DIAGRAM\b", str(page.get("sheet_title") or ""), re.I))


def _no_plan(level: str, rivals: Sequence[dict], whole: Sequence[dict], excluded: Sequence[Tuple[dict, str]]) -> str:
    """Why no ONE architectural plan stands for `level`. The count of plans that answered is not the count there are: with none, what the plans
    that can be used are titled for, and each sheet that was left out with its reason (nothing about one that names another floor)."""
    from lib import plan_sheet_kind as K
    word = K.level_words((level,))
    if rivals:
        return (f"{len(rivals)} architectural plans are titled for {word} ({', '.join(str(a['sheet_number']) for a in rivals)}), "
                "and nothing says which one to use")
    there = sorted({lv for a in whole for lv in K.floors_of(a.get("sheet_title"))})
    out = [why for a, why in excluded if level in K.floors_of(a.get("sheet_title")) or not K.floors_of(a.get("sheet_title"))]
    return (f"no architectural plan that could be used is titled for {word}"
            + (f" (the ones that could are titled for {K.level_words(there)})" if there else "")
            + (f"; {len(out)} architectural plan{'s' if len(out) != 1 else ''} could not be used: " + "; ".join(out) if out else ""))


def takes_sheet(page: dict) -> bool:
    """A sheet run_stacks may open: a plumbing plan or riser diagram, or an
    architectural plan it may pair one with."""
    if _is_p(page):
        return is_plan(page) or is_riser_diagram(page)
    return bool(_series(page.get("sheet_number"))) and _K_is_arch(page) and is_plan(page) and not _K_whole(page)


def pair_by_title_level(others: Iterable[dict], arch: Iterable[dict], *,
                        drawings_of: Optional[Callable[[dict], Any]] = None) -> Dict[str, Any]:
    """{"pairs": [(other, arch, offset)], "refused": [(other, why)],
    "series": {"P-2": {"offset", "held_by", "of"}},
    "below_slab": [(other, first-floor arch)], "ground_contested": [other],
    "floors": {(id(other), id(arch)): [levels]},
    "floors_refused": [(other, level, why)], "typical": [(other, arch, floors)],
    "views": {id(other): (its own drawing's box, the others')}}.

    `others` are the discipline's plan pages (P or S), `arch` the track's
    architectural plan pages, each with sheet_number and sheet_title.

    A sheet pairs with the ONE architectural plan that stands for its level
    (plan_sheet_kind.partners, the answer every step of the reading uses): the
    plan titled for that level alone, else the one that names it with others
    ("ROOF & BULKHEAD PLAN"; where the sheet holds several drawings, the one captioned for the
    level, plan_sheet_kind.compound_refusal), else the typical plan that names it among its
    floors ("4TH-6TH FLOOR PLAN"). "floors" says which of its levels a pair
    is for: the pipes of a 5th floor sheet on that typical plan are floor 5's,
    never floor 4's or 6's. A TYPICAL sheet pairs, floor by floor, with the
    plan of each floor its title names (operator rulings 2026-12-14 and
    2026-12-17: counts once per floor its title names, and only those).
    The printed title names the floor. A sheet number refuses a pair only when
    it CONTRADICTS a title (plan_sheet_kind.number_contradicts, crossed_pairs):
    never because the set skips numbers, saves sheets or adds one. "series" says
    the offset most pairs hold, for information. Refused, each with why: a number
    out of the plan series, a plan of part of a floor, a title naming no level or several that are no
    typical floors, no architectural plan at that level or two of them, a number
    that contradicts its title on either side. A typical
    sheet that loses only some of its floors keeps the others; the lost ones
    are in "floors_refused". A floor known by a name and no number (GROUND FLOOR) goes with the ONE architectural plan of the
    same name (_own_name), when their numbers do not cross another pair's; such a pair has no "floors".

    A BELOW-SLAB PLAN (`below_slab_title`) is none of those: it has no
    level to match and no offset to hold. It pairs, in "below_slab", with the
    ONE architectural plan of the storey whose slab its title names (_slab_of; "ground_contested" are those whose title another sheet
    prints, or stands out of its place), and where
    it names none with the lowest storey the set draws: the first floor (FLOOR_1), or
    the one storey under it. It is refused when there is not exactly one."""
    from lib import plan_sheet_kind as K
    arch_excluded: List[Tuple[dict, str]] = []
    whole: List[dict] = []
    #: a plan titled by a floor's own name (GROUND FLOOR), which only a sheet of the same name goes with
    arch_by_name: Dict[str, List[dict]] = defaultdict(list)
    named: List[Tuple[dict, dict]] = []
    for a in arch:
        if not _series(a.get("sheet_number")) or not _K_is_arch(a) or not is_plan(a):
            continue
        own = _own_name(a.get("sheet_title"))
        if own and not _K_whole(dict(a, sheet_title=_known_words(a.get("sheet_title")))):
            arch_by_name[own].append(a)
        bad = _K_whole(a) or (None if K.floors_of(a.get("sheet_title")) else f"{a.get('sheet_number')} ({title_level(a.get('sheet_title'))[1]})")
        if bad:
            arch_excluded.append((a, bad))
        else:
            whole.append(a)
    others = list(others)
    on_series: Dict[str, List[dict]] = defaultdict(list)
    for p in others:
        s = _series(p.get("sheet_number"))
        if s and not below_slab_title(p.get("sheet_title")):
            on_series[f"{s[0]}-{s[1]}"].append(p)
    views: Dict[int, tuple] = {}
    refused: List[Tuple[dict, str]] = []
    floors_refused: List[Tuple[dict, str, str]] = []
    below: List[Tuple[dict, dict]] = []
    contested: List[dict] = []
    cand: Dict[str, List[Tuple[dict, dict, List[str]]]] = defaultdict(list)
    wrong = {**K.number_contradicts(whole, others + whole), **K.number_contradicts(others, others + whole), **K.existing_beside(others)}
    whole = K.without_copies(whole, wrong)
    given_up = {k: v for ps in on_series.values() for k, v in K.one_sheet_a_floor(K.without_copies(ps, wrong)).items()}
    titled = lambda lv: [a for a in whole if lv in K.floors_of(a.get("sheet_title"))]
    for p in others:
        num = p.get("sheet_number")
        s = _series(num)
        if not s:
            refused.append((p, f"{num}: not an NCS sheet number"))
            continue
        word = below_slab_title(p.get("sheet_title"))
        if word and id(p) in wrong:                         # the title of the ground may be a copy like any other: nothing then says that this is it
            refused.append((p, f"{num}: {wrong[id(p)]}; not paired"))
            contested.append(p)
            continue
        if word:
            under = [lv for lv in _UNDER_FIRST if titled(lv)]
            slab = _slab_of(p.get("sheet_title")) or (under[0] if len(under) == 1 else None if under else FIRST_FLOOR)
            first = K.plans_naming(slab, whole) if slab else [a for lv in under for a in K.plans_naming(lv, whole)]
            if len(first) != 1:
                where = "the first floor" if slab == FIRST_FLOOR else f"level {slab}" if slab else "a storey under the first floor"
                refused.append((p, f"{num}: a below-slab plan ('{word}'), but "
                                   f"{len(first)} architectural plans are titled at {where}"
                                   + (f" ({', '.join(a['sheet_number'] for a in first)})"
                                      if first else "")))
            elif id(first[0]) in wrong:
                refused.append((p, f"{num}: a below-slab plan ('{word}') of the floor {first[0]['sheet_number']} draws, but {wrong[id(first[0])]}"))
            else:
                below.append((p, first[0]))
            continue
        part = K.part_why(p)
        if part:
            refused.append((p, f"{num}: {part}"))
            continue
        lvl, why = title_level(p.get("sheet_title"))
        typical = [] if lvl else list(K.floors_of(p.get("sheet_title"))) if typical_floors_of(p.get("sheet_title")) else []
        if not lvl and not typical:
            own = _own_name(p.get("sheet_title"))
            same = (arch_by_name.get(own) or []) if own else []
            if len(same) == 1:
                named.append((p, same[0]))
                continue
            if len(same) > 1:
                why = f"{len(same)} architectural plans have its floor's name ({', '.join(a['sheet_number'] for a in same)}), and nothing says which one to use"
            refused.append((p, f"{num}: {why}"))
            continue
        lost = given_up.get(id(p)) or {}
        got, left = K.partners([lv for lv in ([lvl] if lvl else typical) if lv not in lost], whole, others, K.SAME_PLACE)
        whys = list(lost.items())
        got, left, shared = K.on_its_drawing(got, left, drawings_of)
        whys += [(lv, w) for lv, w in shared]
        if lvl and got:
            view = K.view_of(lvl, got[0][0], drawings_of)
            if view:
                views[id(p)] = view
        for lv, rivals in left:
            off = None if rivals else _K_off(lv, [x for a in whole for x in K.floors_of(a.get("sheet_title"))])
            copied = K.copy_why(lv, rivals, wrong)
            whys.append((lv, copied if copied else f"the level {lv} is compared with plans named by the other numbering: {off}" if off
                         else K.two_plans_why(lv, rivals) if any(K.is_typical(a.get("sheet_title")) for a in rivals)
                         else _no_plan(lv, rivals, whole, arch_excluded)))
        if not got:
            refused.append((p, f"{num}: " + (wrong.get(id(p)) or "; ".join(dict.fromkeys(w for _lv, w in whys)))))
            continue
        floors_refused += [(p, lv, f"{num}, {K.level_words((lv,))}: {w}") for lv, w in whys]
        cand[f"{s[0]}-{s[1]}"] += [(p, a, lvs) for a, lvs in got]
    saved, own = K.saved_sheets(whole), K.saved_sheets(others, "P") or K.saved_sheets(others, "S")
    pairs: List[Tuple[dict, dict, int]] = []
    floors: Dict[Tuple[int, int], List[str]] = {}
    series: Dict[str, Dict[str, Any]] = {}
    every = [r for _key, rows in sorted(cand.items()) for r in rows]
    crossed = {(id(p), id(a)): w for (p, a, _l), w in zip(every, K.crossed_pairs(
        [(p["sheet_number"], p.get("sheet_title"), a["sheet_number"], a.get("sheet_title"), lvs, (p.get("piece") or {}).get("of")) for p, a, lvs in every]))}
    for key, rows in sorted(cand.items()):
        offs, counted = K.series_offsets([(p["sheet_number"], p.get("sheet_title"), a["sheet_number"], a.get("sheet_title"), lvs[0])
                                          for p, a, lvs in rows], saved, own)
        off, n, of = K.majority([id(p) for p, _a, _l in rows], offs)
        series[key] = {"offset": off, "held_by": n, "of": of, **({"offsets": dict(Counter(offs))} if off is None else {}),
                       **({"counted": "floors"} if counted and off is not None else {})}
        whys = [wrong.get(id(p)) or wrong.get(id(a)) or crossed[(id(p), id(a))] for p, a, _l in rows]
        kept = {id(p) for (p, _a, _l), w in zip(rows, whys) if not w}
        for (p, a, lvs), w in zip(rows, whys):
            if not w:
                pairs.append((p, a, _series(p["sheet_number"])[2] - _series(a["sheet_number"])[2]))
                floors[(id(p), id(a))] = lvs
                continue
            why = f"titled at the level of {a['sheet_number']}, but {w}; not paired"
            if id(p) in kept:
                floors_refused += [(p, lv, f"{p['sheet_number']}, {K.level_words((lv,))}: {why}") for lv in lvs]
            else:
                refused.append((p, f"{p['sheet_number']}: {why}"))
    off_step = _named_crossed(named, pairs)
    refused += [(p, off_step[id(p)]) for p, _a in named if id(p) in off_step]
    pairs += [(p, a, _series(p["sheet_number"])[2] - _series(a["sheet_number"])[2]) for p, a in named if id(p) not in off_step]
    paired = {id(p) for p, _a, _o in pairs}
    refused = [(p, w) for k, (p, w) in enumerate(refused) if not any(q is p and v == w for q, v in refused[:k])]
    return {"pairs": pairs, "refused": refused, "series": series, "below_slab": below, "ground_contested": contested, "floors": floors, "views": views,
            "floors_refused": [x for x in floors_refused if id(x[0]) in paired],
            "typical": [(p, a, [lv[6:] for lv in on]) for p, a, _o in pairs for on in [floors.get((id(p), id(a))) or ()]
                        if len(on) > 1 and K.is_typical_levels(on)]}


# ── registration used only for the offset ─────────────────────────────────

def register_pair(arch_sheet: dict, other_sheet: dict) -> Tuple[dict, bool, List[str]]:
    """(registration, usable, why not) for a pair ALREADY decided by title
    level: plan_sheet.register_offset, the one rule for S->A and P->A
    (ruling 63), and lib.plan_align for a pair it cannot place (another scale,
    a quarter turn) - the stack pass's only registration call. A plumbing plan is drawn over the architect's plan of its floor;
    one marked "below_slab" shows the ground under it, so nothing asks its walls to be that plan's."""
    from lib import plan_align as AL
    from lib.plan_sheet import register_offset
    reg = AL.register_sheets(arch_sheet, other_sheet, census=register_offset, traces=not other_sheet.get("below_slab"))
    return reg, bool(reg.get("usable")), ([reg["refused"]] if reg.get("refused") else [])


def _reg_view(reg: Optional[dict], usable: bool, why_not: Sequence[str]) -> Optional[dict]:
    """The registration as a row shows it - with the pair's MARGIN (best /
    second peak), shown and never compared (ruling 63; superseded in part by Roy's pass-13 scope ruling (2026-11-04):
    register_offset R4 refuses under the confidence floors, and the ANCHOR
    FRACTION is shown too)."""
    if not reg:
        return None

    def r3(v):
        return None if v is None else round(float(v), 3)
    return {"dx": r3(reg.get("dx")), "dy": r3(reg.get("dy")), "anchors": reg.get("anchors"),
            "best_peak_anchors": reg.get("best_peak_anchors"),
            "second_peak_anchors": reg.get("second_peak_anchors"), "margin": reg.get("margin"),
            "offset_from_best_pt": reg.get("offset_from_best_pt"),
            "corners_arch": reg.get("corners_arch"), "corners_other": reg.get("corners_other"),
            "anchor_fraction": reg.get("anchor_fraction"), **{k: reg[k] for k in ("scale", "turned") if reg.get(k)},
            "rms_in": r3(reg.get("rms_in")), "max_in": r3(reg.get("max_in")),
            "usable": usable, "why_not": list(why_not) or None,
            # False: the offset stands on the shift-only rule alone (lib.plan_align.confirm found the drawings too thin)
            **({"independently_confirmed": reg["independently_confirmed"]} if "independently_confirmed" in reg else {}),
            **({"confirmation": reg.get("confirmation")} if reg.get("independently_confirmed") is False else {}),
            **({k: reg[k] for k in ("remarks", "parts", "witness", "witness_text") if reg.get(k)}),
            **({k: reg.get(k) for k in _row_keys()} if reg.get("proven_by") else {})}


def _row_keys() -> Sequence[str]:
    from lib.plan_align import ROW_KEYS
    return ROW_KEYS


def to_arch(x: float, y: float, reg: dict) -> Tuple[float, float]:
    """A point on the other sheet in the architectural sheet's frame
    (arch = ratio * turn(other) - (dx, dy); plan_align.to_arch_point)."""
    from lib.plan_align import to_arch_point
    return to_arch_point(x, y, reg)


# ── which space a stack is in ──────────────────────────────────────────────

#: how far either side of a wall a stack in it is probed for the space it
#: serves (plan_takeoff.PROBE_MAX_IN, the host-wall probe's own reach)
WALL_PROBE_IN = 24.0


def where(units, x: float, y: float) -> Tuple[Optional[str], str]:
    """(space, how) for an architectural point, on plan_takeoff.Units.

    A stack is a pipe in a wall more often than not, and a wet wall between
    two bathrooms serves BOTH: so a point in a wall is probed along the
    wall's normal BOTH WAYS, and the answer names both sides ("wall: 4C |
    4D") - never the nearer one, never the side the unit tags lean to (the
    equipment probe's rule, which picks one). A point in free space is that
    space (Units._space: a unit, a named non-unit room, or refused)."""
    from lib.plan_takeoff import PPI
    g = units.st.get("grid")
    if g is None:
        return None, "no membership map"
    r0, c0 = units.cell(x, y)
    h, w = g.shape
    if not (0 <= r0 < h and 0 <= c0 < w):
        return None, "off the plan"
    if not g[r0, c0]:
        if units._outdoors(r0, c0):
            return None, "outdoors"
        u, why = units._space(r0, c0)
        return (u, "inside") if u else (None, why)
    lim = int(WALL_PROBE_IN * PPI / units.c) + 1

    def run(dr, dc):
        n = 0
        for sg in (1, -1):
            k = 1
            while k <= 4 * lim:
                rr, cc = r0 + sg * dr * k, c0 + sg * dc * k
                if not (0 <= rr < h and 0 <= cc < w) or not g[rr, cc]:
                    break
                k += 1
            n += k - 1
        return n
    dr, dc = (1, 0) if run(0, 1) >= run(1, 0) else (0, 1)
    sides = []
    for sg in (1, -1):
        got = None
        for k in range(1, lim + 1):
            rr, cc = r0 + sg * dr * k, c0 + sg * dc * k
            if not (0 <= rr < h and 0 <= cc < w):
                break
            if not g[rr, cc]:
                if units._outdoors(rr, cc):
                    got = "outdoors"
                else:
                    u, why = units._space(rr, cc)
                    got = u or "unresolved"
                break
        sides.append(got or f"nothing within {WALL_PROBE_IN:.0f}in")
    how = f"in a wall; probed both ways along its normal ({'N-S' if dr else 'E-W'})"
    if sides[0] == sides[1] and not sides[0].startswith(("nothing", "unresolved", "outdoors")):
        return sides[0], how + ": the same space both sides"
    return "wall: " + " | ".join(sides), how


# ── riser diagram cross-check ──────────────────────────────────────────────

def expand_id(tag_id: Optional[str]) -> List[str]:
    """'V-1-2' (one vent through the roof for stacks 1 and 2) -> ['V-1',
    'V-2']; 'S-3' -> ['S-3']; unread -> []."""
    return sorted(RT.printed(tag_id), key=_id_key)


def crosscheck(plans: Dict[str, List[Optional[str]]], risers: Dict[str, List[Optional[str]]]
               ) -> Dict[str, Any]:
    """Every stack ID the plans tag against every ID the riser diagrams tag.

    `plans`: sheet -> the tag ids it prints (None = unread); `risers`: riser
    sheet -> its tag ids. A combined riser tag (V-1-2) names each stack it
    joins; V-1-4 may be a range, so V-2 and V-3 are on a side that prints it
    and no mismatch of the other. Mismatches, every one listed:
      on_plans_not_riser   an ID a plan tags that no riser diagram does
      on_riser_not_plans   an ID a riser diagram tags that no plan does
      unread               a tag on either whose text was not decided
    plus per ID the sheets that tag it and how many tags each prints."""
    on_plans: Dict[str, Dict[str, int]] = defaultdict(lambda: defaultdict(int))
    on_riser: Dict[str, Dict[str, int]] = defaultdict(lambda: defaultdict(int))
    unread = []
    in_plans, in_riser = (RT.sure(i for v in side.values() for i in v) | {x for v in side.values() for i in v for x in RT.of(i).maybe}
                          for side in (plans, risers))
    for src, store in ((plans, on_plans), (risers, on_riser)):
        for sheet, ids in src.items():
            for i in ids:
                if not i:
                    unread.append(sheet)
                    continue
                for e in expand_id(i):
                    store[e][sheet] += 1
    ids = sorted(set(on_plans) | set(on_riser), key=_id_key)
    # [sheet, tags] pairs, not {sheet: n}: a sheet number has a dot in it,
    # and a stored document's keys should not
    return {"ids": {i: {"plans": sorted([k, v] for k, v in on_plans.get(i, {}).items()),
                        "risers": sorted([k, v] for k, v in on_riser.get(i, {}).items())}
                    for i in ids},
            "on_plans_not_riser": [i for i in ids if i in on_plans and i not in in_riser],
            "on_riser_not_plans": [i for i in ids if i in on_riser and i not in in_plans],
            "unread": sorted(Counter(unread).items())}


def _id_key(i: str):
    m = re.fullmatch(r"([A-Z]+)-(\d+)(.*)", i)
    return (m.group(1), int(m.group(2)), m.group(3)) if m else (i, 0, "")


# ── the rows C1 reads ──────────────────────────────────────────────────────

def floor_marks(floors: Optional[Sequence[str]], a_page: Optional[dict], typical: Optional[Sequence[str]]) -> Dict[str, Any]:
    """What the rows of a pair say of floors when a sheet that draws several is in it, {} for a pair of two plans of one floor:
      floors         the levels the pair is for, ["FLOOR_5"]: a 5th floor sheet on the typical plan of floors 4 to 6 is floor 5's
      typical_plan   that the architect's plan is typical, in words ("typical plan of floors 4 to 6")
      typical ...    ONE DRAWING, MANY FLOORS: a typical plumbing sheet is read once, stored once per plan it stands on, and a reader
                     counts it for each floor named (plan_sheet_roles.typical_label)"""
    from lib import plan_sheet_kind as K
    out: Dict[str, Any] = {}
    words = K.typical_words(K.floors_of((a_page or {}).get("sheet_title")))
    if floors and (words or typical):
        out["floors"] = list(floors)
    if words:
        out["typical_plan"] = words
    if typical:
        from lib.plan_sheet_roles import typical_label
        out.update(typical=True, typical_floors=list(typical), typical_label=typical_label(typical))
    return out


def stack_rows(track: str, p_page: dict, a_page: Optional[dict], tags: Sequence[dict],
               reg: Optional[dict], usable: bool, why_not: Sequence[str],
               placed: Optional[Callable[[float, float], Tuple[Optional[str], str]]] = None,
               refused: Optional[str] = None, level: Optional[str] = None,
               typical: Optional[Sequence[str]] = None, floors: Optional[Sequence[str]] = None) -> List[Dict[str, Any]]:
    """One row per stack (a leader end at a pipe circle), plus one per tag
    or leader that found none - never a silent miss.

    A row's footprint is in ARCHITECTURAL page points only when the pair
    was decided by title level AND the registration is usable; otherwise
    `at_arch` is None and `placement_refused` says why. C1 tests
    `footprint_arch` (centre + radius, a circle) against a polygon in the
    same architectural sheet's frame.

    `level` is set ONLY for a below-slab plan (BELOW_SLAB, ruling 117): the
    row then carries `level` and never a `space` - a stack under the slab is
    in no first-floor apartment. A storey's rows have no `level` key.

    `floors`: the levels this pair is for, written where one of the two sheets draws several (floor_marks)."""
    rows = []
    base = {"record_type": "stack", "row_version": ROW_VERSION, "track": track,
            "plumbing_sheet": p_page.get("sheet_number"), "plumbing_page_id": p_page.get("page_id"),
            "plumbing_file": p_page.get("file_name"), "plumbing_page": p_page.get("page_number"),
            "arch_sheet": (a_page or {}).get("sheet_number"),
            "arch_page_id": (a_page or {}).get("page_id"),
            "arch_file": (a_page or {}).get("file_name"),
            "arch_page": (a_page or {}).get("page_number"),
            # the same page reference lib.plan_structural (lane T3) writes:
            # clash v1 joins the two on (track, a_sheet.page_id), and both
            # trades' geometry is in that A page's display points
            "a_sheet": None if not a_page else {k: a_page.get(k) for k in (
                "page_id", "file_id", "file_name", "page_number", "sheet_number",
                "sheet_title", "file_hash")},
            "registration": _reg_view(reg, usable, why_not)}
    if level:
        base["level"] = level
    base.update(floor_marks(floors, a_page, typical))
    for t in tags:
        by_its_service(t)
        tbase = dict(base, tag_id=t.get("id"), tag_letter=t.get("letter"),
                     tag_number=t.get("number"), tag_read=t.get("read_why"),
                     tag_at=(round(t["x"], 2), round(t["y"], 2)),
                     tag_system=TAG_SYSTEM.get(t.get("letter") or ""),
                     # the words of the tag's own note, drawn as strokes: UP and DN are read from it, NO SIZE is (plan_stacks_notes)
                     note_ocr=t.get("note"),
                     findings=tag_system_check(t) or None)
        if t.get("note_strokes"):
            tbase["note_strokes"] = t["note_strokes"]
        if not t.get("leaders"):
            rows.append(dict(tbase, stack_at=None, footprint_arch=None, at_arch=None,
                             status="no_leader",
                             reason=t.get("leader_refused") or "no leader of the one style that is read (a line leaving the tag's split circle) starts at this tag, so "
                                    "which circle on the plan is its stack is not known"))
            continue
        for ld in t["leaders"]:
            st = ld.get("stack")
            if not st:
                rows.append(dict(tbase, stack_at=None, footprint_arch=None, at_arch=None,
                                 leader_tip=(round(ld["tip"][0], 2), round(ld["tip"][1], 2)),
                                 status="no_stack", reason=ld.get("why")))
                continue
            if st.get("circles"):
                rows += _circle_rows(tbase, t, ld, st, reg, usable, why_not, placed, refused, level)
                continue
            row = dict(tbase, stack_at=(round(st["x"], 2), round(st["y"], 2)),
                       stack_radius_pt=round(st["r"], 2), pipe_layers=st["layers"],
                       pipe_systems=st["systems"], pipe_drawn=st.get("drawn"),
                       leader_tip=(round(ld["tip"][0], 2), round(ld["tip"][1], 2)),
                       aim_off_pt=st.get("aim_off_pt"), status="located")
            if refused:
                row.update(at_arch=None, footprint_arch=None, placement_refused=refused)
            elif not usable:
                row.update(at_arch=None, footprint_arch=None,
                           placement_refused="registration not usable: " + "; ".join(why_not))
            else:
                ax, ay = to_arch(st["x"], st["y"], reg)
                row.update(at_arch=(round(ax, 2), round(ay, 2)),
                           footprint_arch={"type": "circle", "x": round(ax, 2), "y": round(ay, 2),
                                           "r": round(st["r"] * scale_of(reg), 2),
                                           "frame": "arch_page_pt"},
                           placement_refused=None)
                apart = PARTS.elsewhere_why(reg, ax, ay, str(p_page.get("sheet_number") or "the sheet"))
                if apart:
                    row["drawn_elsewhere"] = apart
                if placed is not None and not level:
                    where, how = (None, apart) if apart else placed(ax, ay)
                    row.update(space=where, space_how=how)
            rows.append(row)
    return rows


#: the circle of a layerless row is a drawn SYMBOL when it is as large as the
#: others although the row carries different systems
def _circle_rows(tbase: dict, t: dict, ld: dict, st: dict, reg, usable, why_not, placed,
                 refused, level) -> List[Dict[str, Any]]:
    """One row per pipe circle of the ROW a layerless leader points at.

    SYSTEMS: the note beside the tag lists the row's systems top to bottom (real
    text). When the circles and the notes agree in number the GROUP's systems are
    stored (`group_systems`) and each circle's own `system` stays None: nothing on
    the drawing says which circle of the row is which, and the order of the notes
    is the drafter's habit, not a proof. A row of one circle with one note is the
    one case that names its system. SIZE: `radius_kind` says whether `stack_radius_pt`
    is a drawn symbol (every circle one size though the systems differ) or a pipe
    size the sheet prints (`printed_size`)."""
    circles = st["circles"]
    notes = t.get("note_lines") or []
    listed = [n["system"] for n in notes]
    n_c, n_n = len(circles), len(notes)
    if not notes:
        group, count_note = None, "the sheet prints no note beside the tag"
    elif any(x is None for x in listed):
        bad = [n["text"] for n in notes if n["system"] is None]
        group, count_note = None, f"the note names a system this reader does not know: {bad}"
    elif n_c == n_n:
        group, count_note = listed, f"{n_c} circles, {n_n} notes: the same number"
    else:
        group, count_note = listed, f"{n_c} circles but {n_n} notes: the numbers differ"
    sizes = sorted({n["size"] for n in notes if n.get("size")})
    if n_c == 1 and n_n == 1 and listed[0]:
        system, system_why = listed[0], "one circle, one note"
    elif group and n_c == n_n:
        system, system_why = None, ("the note lists the group's systems and the circles match them "
                                    "in number, but nothing on the drawing says which circle is which")
    else:
        system, system_why = None, count_note
    radii = {round(c["r"], 1) for c in circles}
    distinct = len(set(listed)) if group else 0
    if sizes:
        kind = "printed_size"
        kind_why = f"the note prints a size: {', '.join(sizes)}"
    elif len(radii) == 1 and (distinct > 1 or not group):
        kind = "drawn_symbol"
        kind_why = (f"every one of the {n_c} circles is the same size (r {circles[0]['r']:.2f} pt)"
                    + (f" although the row carries {distinct} different systems" if distinct > 1 else "")
                    + "; the sheet prints no pipe size")
    else:
        kind, kind_why = "unproven", "the sheet prints no pipe size and the circles do not prove they are a symbol"
    out = []
    for i, c in enumerate(circles):
        row = dict(tbase, stack_at=(round(c["x"], 2), round(c["y"], 2)),
                   stack_radius_pt=round(c["r"], 2), pipe_layers=st["layers"], pipe_systems=[],
                   pipe_drawn="closed", leader_tip=(round(ld["tip"][0], 2), round(ld["tip"][1], 2)),
                   aim_off_pt=st.get("aim_off_pt"), status="located",
                   row_index=i, row_size=n_c, row_complete=(n_c == n_n) if notes else None,
                   group_systems=group, system=system,
                   system_why=system_why, note_lines=[n["text"] for n in notes] or None,
                   radius_kind=kind, radius_kind_why=kind_why, printed_size=(sizes[0] if len(sizes) == 1 else None))
        if st.get("group_proof"):
            row.update(riser_group=True, group_systems=[q["service"] for q in circles], system=c["service"], system_why=st["group_proof"], row_complete=True)
        if refused:
            row.update(at_arch=None, footprint_arch=None, placement_refused=refused)
        elif not usable:
            row.update(at_arch=None, footprint_arch=None,
                       placement_refused="registration not usable: " + "; ".join(why_not))
        else:
            ax, ay = to_arch(c["x"], c["y"], reg)
            row.update(at_arch=(round(ax, 2), round(ay, 2)),
                       footprint_arch={"type": "circle", "x": round(ax, 2), "y": round(ay, 2),
                                       "r": round(c["r"] * scale_of(reg), 2),
                                       "frame": "arch_page_pt"},
                       placement_refused=None)
            apart = PARTS.elsewhere_why(reg, ax, ay, str(tbase.get("plumbing_sheet") or "the sheet"))
            if apart:
                row["drawn_elsewhere"] = apart
            if placed is not None and not level:
                where_, how = (None, apart) if apart else placed(ax, ay)
                row.update(space=where_, space_how=how)
        out.append(row)
    return out


def pipe_segment_row(track: str, p_page: dict, a_page: Optional[dict], segs: Sequence,
                     reg: Optional[dict], usable: bool, why_not: Sequence[str],
                     refused: Optional[str] = None, curves: Sequence = (),
                     level: Optional[str] = None, runs: Optional[dict] = None,
                     floors: Optional[Sequence[str]] = None, typical: Optional[Sequence[str]] = None) -> Dict[str, Any]:
    """ONE row per plumbing sheet, architect's plan and track: every straight pipe piece the
    sheet draws, with its system, in architectural page points when the pair
    is decided and the registration usable - C1's input for a pipe passing
    through a shear wall or braced frame. Always in the P sheet's own frame
    too, so a refused placement still says what is drawn.

    `segments`: [[x1, y1, x2, y2, system]] (A frame) or None;
    `segments_p`: the same in P points. `curves` / `curves_p`: every curved
    piece (a fitting, a stack's own circle) as [[[x, y], ...], system] - on
    P-204.00, 34 straight and 36 curved sanitary/vent pieces fall in SW 1,
    the 70 T3 counts."""

    own = {"dx": 0.0, "dy": 0.0}              # the P sheet's own frame

    def fmtc(rg):
        return [[[[round(v, 2) for v in to_arch(x, y, rg)] for x, y in pl], layer_system(layer)]
                for pl, layer in curves]

    def fmt(rg):
        return [[*(round(v, 2) for v in to_arch(a[0], a[1], rg)), *(round(v, 2) for v in to_arch(b[0], b[1], rg)),
                 layer_system(layer)] for a, b, layer in segs]
    placed = refused is None and usable and reg is not None
    lvl = {**({"level": level} if level else {}), **floor_marks(floors, a_page, typical)}
    extra = {} if runs is None else {"runs": runs.get("runs"), "runs_why": runs.get("why"),
                                     "run_labels": runs.get("labels"),
                                     "run_labels_unattached": runs.get("labels_unattached"),
                                     "runs_read_from": "ink (the sheet has no layer names)"}
    return {**lvl, **extra, "record_type": "pipe_segments", "row_version": ROW_VERSION, "track": track,
            "plumbing_sheet": p_page.get("sheet_number"), "plumbing_page_id": p_page.get("page_id"),
            "arch_sheet": (a_page or {}).get("sheet_number"),
            "arch_page_id": (a_page or {}).get("page_id"),
            "a_sheet": None if not a_page else {k: a_page.get(k) for k in (
                "page_id", "file_id", "file_name", "page_number", "sheet_number",
                "sheet_title", "file_hash")},
            "frame": "arch_page_pt",
            "systems": dict(Counter(layer_system(l) or "unknown" for _a, _b, l in segs)),
            "segments": fmt(reg) if placed else None,
            "segments_p": fmt(own),
            "curves": fmtc(reg) if placed else None,
            "curves_p": fmtc(own),
            "registration": _reg_view(reg, usable, why_not),
            "placement_refused": None if placed else (
                refused or "registration not usable: " + "; ".join(why_not))}


def continuity(rows: Sequence[dict], tol_in: float = 6.0) -> List[Dict[str, Any]]:
    """Per (track, stack ID): the floors it is located on and whether every
    floor puts it at the same architectural location within tol_in (a
    stack is a vertical pipe; the A sheets of one set share a frame only if
    the architect's sheets do - so this compares, it does not assume)."""
    from lib.plan_sheet import inches
    by: Dict[Tuple[str, str], List[dict]] = defaultdict(list)
    for r in rows:
        if r.get("status") == "located" and r.get("at_arch") and r.get("tag_id"):
            by[(r["track"], RT.number(r["tag_id"]))].append(r)
    out = []
    for (track, _no), rs in sorted(by.items(), key=lambda kv: (kv[0][0], _id_key(kv[0][1]))):
        pts = [r["at_arch"] for r in rs]
        cx = sum(p[0] for p in pts) / len(pts)
        cy = sum(p[1] for p in pts) / len(pts)
        spread = max(inches(math.dist(p, (cx, cy))) for p in pts)
        out.append({"track": track, "id": rs[0]["tag_id"],
                    "floors": sorted({r["plumbing_sheet"] for r in rs}),
                    "stacks": len(rs), "max_from_mean_in": round(spread, 1),
                    "same_place": spread <= tol_in})
    return out


__all__ = [
    "COLLECTION", "ROW_VERSION", "Sheet", "fit_circle", "arcs_of", "pipe_rounds", "circle_of", "split_circle_tags", "trace_leaders",
    "arrowhead_at", "pipe_circles", "stack_at", "signature", "compose", "vote",
    "read_tags", "locate", "tag_system_check", "title_level",
    "pair_by_title_level", "below_slab_title", "BELOW_SLAB", "register_pair", "pipe_segment_row",
    "to_arch", "expand_id", "crosscheck", "stack_rows", "continuity",
    "is_plan", "is_riser_diagram", "where", "printed_size", "read_note", "note_strokes",
]


# ── the pass ───────────────────────────────────────────────────────────────

def _is_p(page: dict) -> bool:
    from lib import plan_sheet_kind as K
    return K.is_discipline(page, "P")


def sheet_row(track: str, p_page: dict, status: str, reason: str) -> Dict[str, Any]:
    """A row about a whole plumbing sheet: no tags on it, or it failed."""
    return {"record_type": "stack_sheet", "row_version": ROW_VERSION, "track": track,
            "plumbing_sheet": p_page.get("sheet_number"), "plumbing_page_id": p_page.get("page_id"),
            "status": status, "reason": reason}


#: how many images the stack pass reads at once, each on its own one-thread engine
OCR_WORKERS = 4
_ocr_engines: "queue.LifoQueue" = queue.LifoQueue()
_ocr_failed: List[str] = []


def _ocr_engine_read(png: bytes):
    """The engine's raw result for one image, None when it cannot read; ocr_boxes
    derives its boxes from it (through the persistent read cache).
    lib.plan_ocr._boxes on an engine of this module's own: ONE onnxruntime
    thread per session (intra and inter op), a session per concurrent read.

    The shared engine runs one thread per core. Measured on Baily's 634
    distinct tag and note images: 217 s of onnxruntime, 1870 s of CPU - the
    threads spin and wait for each other on every layer, and on a loaded host
    (2026-12-17: load 120, uvicorn on 32 cores) that wait is what the stage
    took, 2080 s for 440 s of work. One thread a session does the same reads
    in a quarter of the CPU, and the images are read OCR_WORKERS at a time.
    The thread count changes no answer (the same 245 rows at 1, 4 and all
    threads). Returns [] when the engine is not installed, as _boxes does."""
    if _ocr_failed or not png:
        return None
    try:
        eng = _ocr_engines.get_nowait()
    except queue.Empty:
        try:
            from rapidocr_onnxruntime import RapidOCR
            eng = RapidOCR(intra_op_num_threads=1, inter_op_num_threads=1)
        except Exception as e:                       # pragma: no cover - environment
            _ocr_failed.append(f"{type(e).__name__}: {e}")
            logger.warning("stack OCR unavailable: %s", _ocr_failed[0])
            return None
    try:
        import numpy as np
        from PIL import Image
        res, _elapsed = eng(np.asarray(Image.open(io.BytesIO(png)).convert("RGB")))
    except Exception as e:
        logger.warning("OCR read failed: %r", e)
        return None
    finally:
        _ocr_engines.put(eng)
    return res if res else []        # no text found is a read; None (above) is "could not read"


def ocr_boxes(png: bytes) -> List[Tuple[float, float, str, float]]:
    """_ocr_engine_read through the persistent read cache (lib.plan_ocr_cache): the same
    bytes on the same engine are read once. [(cx, cy, text, score)], lib.plan_ocr._boxes,
    derived from the raw read the same way whether it was just made or stored."""
    from lib import plan_ocr_cache
    res = plan_ocr_cache.read_through(png, _ocr_engine_read, params="t1")
    out = []
    for item in (res or []):                         # lib.plan_ocr._boxes, as it is
        try:
            box, text = item[0], item[1]
            score = float(item[2]) if len(item) > 2 and item[2] is not None else -1.0
            xs = [float(p[0]) for p in box]
            ys = [float(p[1]) for p in box]
            if text and text.strip():
                out.append((sum(xs) / len(xs), sum(ys) / len(ys), text.strip(), score))
        except Exception:
            continue
    return out


def _page_opened_once(open_page: Callable) -> Callable:
    """open_page, except a plumbing sheet is opened ONCE: locate() reads its
    drawings and placement reads them again through a new PlanPage per pair.
    Its pipe layers are called by their usual names (lib.plan_pipe_layers)."""
    from lib import plan_pipe_layers
    opened: Dict[str, Any] = {}

    def open_(page):
        if not _is_p(page):
            return open_page(page)
        key = str(page.get("page_id"))
        if key not in opened:
            opened[key] = plan_pipe_layers.named(open_page(page))
        return opened[key]

    def by_the_habits_of_the_set(pages):
        """The sheets whose pipe layers the sheet alone does not prove, read again with what the others prove about the office's names."""
        got = []
        for p in pages:
            try:
                got.append((str(p.get("page_id")), open_(p)))
            except Exception:                       # said where the sheet is read
                continue
        habits = plan_pipe_layers.habits_of([pg for _k, pg in got])
        opened.update({k: plan_pipe_layers.named(pg, habits) for k, pg in got if habits})
    open_.by_the_habits_of_the_set = by_the_habits_of_the_set
    return open_


def plumbing_per_track(tracks: Sequence[Tuple[str, List[dict]]]) -> Dict[str, List[dict]]:
    """{track: the plumbing sheets its stacks are read from}: its own plumbing plans, else the filed set's, with their floors named as
    the track itself names them (lib.plan_floors_by_the_set.lent)."""
    from lib.plan_floors_by_the_set import lent
    by = {t: [p for p in ps if _is_p(p) and (is_plan(p) or is_riser_diagram(p))] for t, ps in tracks}
    filed = {str(p.get("page_id")) for t, ps in tracks if t == "filed" for p in ps}
    return {t: ps if t == "filed" or any(map(is_plan, ps)) else lent(by.get("filed", []), [p for p in dict(tracks)[t] if str(p.get("page_id")) not in filed])
            for t, ps in by.items()}


def run_stacks(tracks: Sequence[Tuple[str, List[dict]]], open_page: Callable,
               reader: Optional[Callable[[bytes], list]] = None,
               door_inches: Optional[float] = None, place: bool = True,
               tick: Optional[Callable[[int, int], Any]] = None) -> Dict[str, Any]:
    """Every stack of the set, per drawing track, in architectural points.

    `tracks`: [(track, page dicts)] as the glyph pass builds them (sheet_number,
    sheet_title, page_id, file_id, page_number). A plumbing sheet belongs to
    no track - the filed track holds it, as it holds the mechanical sheets -
    and is read ONCE; each track pairs it with its own architectural plans
    by title level and places its stacks there.

    Returns {"rows", "crosscheck", "continuity", "pairing", "summary"}. Every
    stack is a row; a tag or leader that reaches no stack is a row; a sheet
    with no tags is a row; a sheet that cannot be paired keeps its stacks as
    rows with placement refused - nothing is dropped silently."""
    from lib import plan_align as AL
    from lib.plan_sheet import load_sheet
    from lib.plan_title_floors import without_set_count
    tracks = [(t, without_set_count(ps)) for t, ps in tracks]
    open_page = _page_opened_once(open_page)
    own = plumbing_per_track(tracks)
    p_pages = list({str(p.get("page_id")): p for ps in own.values() for p in ps}.values())
    located: Dict[str, Dict[str, Any]] = {}
    rows: List[Dict[str, Any]] = []
    open_page.by_the_habits_of_the_set(p_pages)
    for p in p_pages:
        key = str(p.get("page_id"))
        try:
            got = locate(open_page(p), tags_only=is_riser_diagram(p))
        except Exception as e:                      # one sheet never sinks the pass
            rows.append(sheet_row("filed", p, "failed", f"{type(e).__name__}: {e}"))
            continue
        got.pop("sheet", None)
        located[key] = got
    every = [t for g in located.values() for t in g["tags"]]
    # A tag printed as REAL TEXT is read from the text, before any stroke reading
    # (OCR of strokes is a vote; the characters of the file are the file's own)
    for t in every:
        ti = t.get("text_id")
        if ti:
            t["letter"], t["number"], t["id"] = ti["letter"], ti["number"], ti["id"]
            t["read_why"] = "printed as text in the file (not read from strokes)"
    by_strokes = [t for t in every if not t.get("text_id")]
    workers = 1
    if reader is None:
        reader, workers = ocr_boxes, OCR_WORKERS
    reader = memo_reader(reader)           # one read per distinct image, tags and notes together
    if every:
        composed = None
        if workers > 1:                    # every distinct image, read OCR_WORKERS at a time
            composed = {id(t): tag_renderings(t) for t in by_strokes}
            reader.prefill([png for c in composed.values() for _r, (png, _g) in c], workers, tick)
        layered = [t for t in by_strokes if not t.get("layerless")]
        layerless = [t for t in by_strokes if t.get("layerless")]
        if layered:
            read_tags(layered, reader, composed)
        if layerless:
            read_tags(layerless, reader, composed, strict=True)
    for t in every:
        # the note's strokes read by their shape, line by line (lib.plan_stroke_text); sizes are read from this, and only from this
        t["note_strokes"] = _note_by_strokes(t.get("note_polys") or {}, t["x"], t["r"])
        if t.get("note_beyond"):
            from lib import plan_note_beyond as beyond
            t["note_strokes"] = beyond.joined(t["note_strokes"], t.pop("note_beyond"))
    plans = [p for p in p_pages if is_plan(p) and str(p.get("page_id")) in located]
    risers = [p for p in p_pages if is_riser_diagram(p) and str(p.get("page_id")) in located]
    try:                                            # one tag for a group of pipes drawn apart (plan_riser_groups)
        from lib import plan_riser_groups
        plan_riser_groups.name_groups([located[str(p["page_id"])] for p in plans])
    except Exception:                               # the rows then say what they said before
        logger.exception("the riser groups of the set could not be named")
    # THE NOTE BESIDE A TAG says which way its pipe goes, UP or DN (plan_clash_rooms.ocr_way): one read for each different word (plan_stacks_notes)
    from lib import plan_stacks_notes as notes_
    try:
        notes_.read_notes([t for p in plans for t in located[str(p["page_id"])]["tags"]], reader, workers)
    except Exception:                               # the way a pipe goes is then not told; the pipes stand as they are
        logger.exception("the notes beside the pipe tags could not be read")
    for t in every:
        t.pop("note_polys", None)
    from lib import plan_stacks_symbols as symbols
    cands = {str(p["page_id"]): located[str(p["page_id"])]["symbol_candidates"] for p in plans
             if located[str(p["page_id"])].get("symbol_candidates")}
    try:
        for key, named in symbols.name_symbols(cands).items():
            located[key]["symbols_named"] = named
    except Exception as e:                          # said on each sheet's row, never sinks the stacks
        logger.exception("pipe symbols of the set could not be named")
        for key in cands:
            located[key]["symbols_failed"] = f"{type(e).__name__}: {e}"
    from lib import plan_sheet_pieces as PC
    looked: Dict[str, Optional[dict]] = {}

    def several(page, trade):
        """What is said of a sheet that draws, or may draw, the plans of several floors; None for one that draws one plan."""
        if page.get("piece"):                        # one of the plans of its sheet, by itself (lib.plan_sheet_split)
            return None
        k = str(page.get("page_id"))
        if k not in looked:
            looked[k] = PC.look(lambda: open_page(page), page.get("sheet_title"), trade, "their pipes" if trade else "them")
        return looked[k]
    pairing: Dict[str, Any] = {}
    for track, pages in tracks:
        arch = [p for p in pages if _K_is_arch(p)]
        from lib import plan_sheet_kind as _SK
        read = {str(p.get("page_id")) for p in plans}
        pr = pair_by_title_level([p for p in own[track] if is_plan(p) and str(p.get("page_id")) in read], arch, drawings_of=_SK.drawings_reader(open_page))
        pairing[track] = {"series": pr["series"],
                          "pairs": [(p["sheet_number"], a["sheet_number"], o) for p, a, o in pr["pairs"]],
                          "below_slab": [(p["sheet_number"], a["sheet_number"])
                                         for p, a in pr["below_slab"]],
                          "refused": [(p["sheet_number"], w) for p, w in pr["refused"]]
                                     + [(p["sheet_number"], w) for p, _lv, w in pr["floors_refused"]]}
        for p, why in pr["refused"]:
            got_p = located[str(p["page_id"])]
            tags = got_p["tags"]
            # (one whose title may be a copy is no sheet of the ground: its risers are not checked, and said so)
            lv = BELOW_SLAB if below_slab_title(p.get("sheet_title")) and not any(p is q for q in pr["ground_contested"]) else None
            rows += (stack_rows(track, p, None, tags, None, False, [], refused=why, level=lv) if tags
                     else [sheet_row(track, p, "no_tags", "the sheet prints no split-circle tag")])
            rows.append(pipe_segment_row(track, p, None, got_p.get("pipe_segments") or [], None,
                                         False, [], refused=why,
                                         curves=got_p.get("pipe_curves") or [], level=lv,
                                         runs=got_p.get("pipe_runs")))
            rows += pipe_symbols_row(track, p, None, got_p, None, False, [], refused=why, level=lv)
        typ = {(id(p), id(a)): fl for p, a, fl in pr["typical"]}
        rows += [dict(sheet_row(track, p, "floor_not_placed", why), floors=[lv]) for p, lv, why in pr["floors_refused"]]
        tagless = set()
        # a sheet whose place only its sisters can settle waits until every pair on its plan is read (plan_align.by_sisters)
        todo = [(p, a, off, None) for p, a, off in list(pr["pairs"]) + [(p, a, None) for p, a in pr["below_slab"]]]
        on_plan: Dict[str, List[dict]] = {}
        for p, a, off, reg in todo:
            waited = reg is not None
            got_p = located[str(p["page_id"])]
            tags, segs = got_p["tags"], got_p.get("pipe_segments") or []
            curves = got_p.get("pipe_curves") or []
            lv = BELOW_SLAB if off is None else None
            of = {"floors": pr["floors"].get((id(p), id(a))), "typical": typ.get((id(p), id(a)))}
            if not tags and not waited and id(p) not in tagless:
                tagless.add(id(p))
                rows.append(sheet_row(track, p, "no_tags", "the sheet prints no split-circle tag"))

            def laid_on_none(every):
                """Whether the two sheets are laid on no floor, and their rows with the reason: one of them draws the plans of several floors, and what
                its second plan draws would stand on the first one's floor. Not `every`: only a sheet whose own title names several floors is looked at."""
                own_ = next((s for s, trade in ((p, True), (a, False)) if (trade or id(p) not in pr["views"])      # (of a sheet told apart by its captions one drawing is laid)
                             and (every or len(PC.named(s.get("sheet_title"))) > 1) and several(s, trade)), None)
                if own_ is None:
                    return False
                got_ = several(own_, own_ is p)
                why = PC.of_sheet(own_.get("sheet_number"), got_["why"])
                said = {"drawn_apart": {"sheet": own_.get("sheet_number"), "why": got_["why"], "floors": got_["floors"]}}
                rows.extend(dict(r, **said) for r in stack_rows(track, p, a, tags, None, False, [], refused=why, level=lv, **of)
                            + [pipe_segment_row(track, p, a, segs, None, False, [], refused=why, curves=curves, level=lv, runs=got_p.get("pipe_runs"), **of)]
                            + pipe_symbols_row(track, p, a, got_p, None, False, [], refused=why, level=lv, **of))
                return True
            if laid_on_none(False):
                continue
            try:
                arch_pg = open_page(a)
                if id(p) in pr["views"]:           # several drawings on the sheet: the one captioned for this level
                    from lib.plan_sheet_roles import MaskedPage
                    arch_pg = MaskedPage(arch_pg, *pr["views"][id(p)])
                # register_offset reads the two sheets' corners and nothing
                # else: the text of a page is its own 30 s parse, so it is
                # read only for the sheet that is placed on (below)
                A = load_sheet(_DrawingOnly(arch_pg))
                other_pg = open_page(p)
                O = load_sheet(_DrawingOnly(other_pg))
                if lv and isinstance(O, dict):
                    O["below_slab"] = True
                for sh, pg, row in ((A, arch_pg, a), (O, other_pg, p)):
                    if isinstance(sh, dict):
                        sh.update(name=str(row.get("sheet_number") or "a sheet"), pt_per_in=_scale_of(pg))
                if waited:
                    reg = AL.by_sisters(reg, on_plan.get(str(a.get("page_id")), ()))
                    ok, why = bool(reg.get("usable")), [reg["refused"]] if reg.get("refused") else []
                else:
                    reg, ok, why = register_pair(A, O)
                    if not ok and reg.get("open"):
                        todo.append((p, a, off, reg))
                        continue
                if not ok:
                    from lib.plan_lineup import at_one_scale
                    from lib.plan_sheet import register_offset
                    reg = at_one_scale(reg, arch_pg, other_pg, AL.at_another_scale(A, O, lambda q: load_sheet(_DrawingOnly(q)), census=register_offset))
                    ok, why = bool(reg.get("usable")), [reg["refused"]] if reg.get("refused") else []
                if ok and laid_on_none(True):
                    continue
                if ok and not waited and not lv and AL.not_proven(reg) is None:
                    on_plan.setdefault(str(a.get("page_id")), []).append(dict(reg, ratio=scale_of(reg), name=str(p.get("sheet_number"))))
                # WHY A LEGEND FIX SURFACES REGISTRATIONS (Baily, PR #1101): `reg` above
                # reads only the two sheets' CORNERS - it never touched the wall legend and
                # was always computable. `_membership` below does (build_space ->
                # thickest_legend_wall_in); when the legend had no readable wall type it
                # raised ValueError, and the except below threw the already-computed `reg`
                # away ("placement failed: ValueError ..."), so every row said registration
                # None. Reading `12" 2HR ...` lets `_membership` return, so the unchanged
                # register_offset result is stored with its own usable verdict. The offsets
                # were checked on the drawing (overlay of the P sheet shifted by (dx, dy)
                # on its A sheet, 8 features per sheet, 0.1 to 0.76 in against the 1 in
                # match radius): see the PR.
                placed = None
                # a below-slab plan is in no apartment: no membership map
                if ok and place and tags and not lv:
                    A["words"] = list(arch_pg.words)
                    try:
                        placed = _membership(arch_pg, A, door_inches)
                    except Exception as e_m:
                        # NAMING THE SPACE IS NOT PLACING THE STACK: a plan whose legend gives
                        # no wall type (Baily's roof plan) cannot build its room map, but the
                        # registration is usable and the circles are where they are. Place them,
                        # say why no space is named.
                        why_m = f"no space named: {type(e_m).__name__}: {e_m}"
                        placed = lambda x, y, _w=why_m: (None, _w)
                rows += stack_rows(track, p, a, tags, reg, ok, why, placed, level=lv, **of)
                rows.append(pipe_segment_row(track, p, a, segs, reg, ok, why, curves=curves,
                                             level=lv, runs=got_p.get("pipe_runs"), **of))
                symbols_at = (reg, ok, why, None)
            except Exception as e:
                why_f = f"placement failed: {type(e).__name__}: {e}"
                rows += stack_rows(track, p, a, tags, None, False, [], refused=why_f, level=lv, **of)
                rows.append(pipe_segment_row(track, p, a, segs, None, False, [], refused=why_f,
                                             curves=curves, level=lv, runs=got_p.get("pipe_runs"), **of))
                symbols_at = (None, False, [], why_f)
            rows += pipe_symbols_row(track, p, a, got_p, *symbols_at, level=lv, **of)
    cc = crosscheck({p["sheet_number"]: [t.get("id") for t in located[str(p["page_id"])]["tags"]]
                     for p in plans},
                    {p["sheet_number"]: [t.get("id") for t in located[str(p["page_id"])]["tags"]]
                     for p in risers})
    summary = {"plumbing_sheets": len(p_pages), "plans": len(plans), "risers": len(risers),
               "tags": len(every), "unread_tags": sum(1 for t in every if not t.get("id")),
               "rows": len(rows),
               "located": sum(1 for r in rows if r.get("status") == "located"),
               "placed": sum(1 for r in rows if r.get("footprint_arch"))}
    return {"rows": rows, "crosscheck": cc, "pairing": pairing, "summary": summary,
            "riser_tags": [{"sheet": p["sheet_number"],
                            "ids": [t.get("id") for t in located[str(p["page_id"])]["tags"]]}
                           for p in risers]}


def _scale_of(page):
    """The page's proven plan scale, read only when the registration asks."""
    from lib.plan_align import plan_ppi
    return functools.lru_cache(1)(lambda: plan_ppi(page))


class _DrawingOnly:
    """A page as load_sheet sees it with no text: everything of the page's
    own, and "words" empty. The text of a page is its own parse (pdfplumber
    over the whole content stream, 31 s of a Baily sheet's 37 s load), and
    register_offset - the only reader of these sheets before placement -
    reads their corners and nothing else."""
    words = ()

    def __init__(self, page):
        self._page = page

    def __getattr__(self, name):
        return getattr(self._page, name)


def _membership(arch_pg, sheet: dict, door_inches: Optional[float]):
    """where() over the architectural plan's membership map (the glyph
    pass's own: plan_derive.unit_tags + plan_space.build_space), or None
    when the plan names no units to seed it."""
    from lib import plan_derive as derive
    from lib.plan_space import build_space
    from lib.plan_takeoff import Units
    units = derive.unit_tags(sheet["words"], sheet["corners"])
    tags = units.get("tags")
    if tags is None:
        return lambda x, y: (None, f"the plan's units are unread: {units.get('why') or 'no tags'}")
    space = build_space(arch_pg, tags, door_inches, sheet)
    u = Units(space["units"], space["lo"], space["cell_pt"], space["refused"], space, space["tags"])
    return lambda x, y: where(u, x, y)


def unavailable(error: BaseException, when) -> Dict[str, Any]:
    """The one row a failed stack pass writes: never an empty collection
    that reads as "no stacks" (the set-health rule, 2026-10-26)."""
    return {"record_type": "stack_pass", "row_version": ROW_VERSION, "status": "unavailable",
            "reason": f"stack pass unavailable: {type(error).__name__}, as of {when.isoformat()}"}


def crosscheck_row(result: Dict[str, Any]) -> Dict[str, Any]:
    """The pass's set-wide row: the riser cross-check, the pairing (with
    every refusal) and the counts - stored beside the stack rows."""
    return {"record_type": "stack_crosscheck", "row_version": ROW_VERSION,
            "crosscheck": result.get("crosscheck"), "pairing": result.get("pairing"),
            "riser_tags": result.get("riser_tags"), "summary": result.get("summary")}
