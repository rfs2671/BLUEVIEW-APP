"""CLASH v1: plumbing against the lateral system, as a list of flags for an engineer.

Roy's spec (lane C1, 2026-10-29):

    "C1: flag both kinds, (a) pipe segments passing through a shear wall or
    braced frame (separately for those in the hold-down zone), (b) stacks/
    risers inside or within 2 in of a frame. [...] Every flag gets an overlay
    crop; label "flag for engineer review"."

    "Output a list with overlay images, labelled "flag for engineer review",
    never pass/fail."

── WHAT THIS IS, AND WHAT IT NEVER SAYS ──────────────────────────────────

The output is a LIST OF FLAGS and a LIST OF THINGS NOT CHECKED. There is no
verdict anywhere: no pass, no fail, no "clear", no "no clash". A frame with
nothing near it is simply absent from the flags - which says only that this
reading of these drawings put nothing there, not that the wall is clear. A
refused placement (a polygon or a footprint that is None) is a NOT CHECKED
entry carrying its reason, never silence: absence of a flag must never be
readable as a frame that was looked at and found clear.

Every flag says FLAG_LABEL. Whether a drawn pipe in a braced-frame line is a
real conflict (a drain in the wet-wall cavity beside the straps, or a pipe
through a chord stud) is the engineer's call, never this module's.

── INPUTS (both already in the ARCHITECTURAL page's display points) ─────────

  structure  lib.plan_structural rows (lane T3, #915): `element` shear_wall |
             braced_frame (the frames), hold_down (one per end of a shear
             wall), `polygon_a` in the A page's display pt or None with
             `placement="refused"` and `refused`; `attrs.drawn_as` at_level |
             below; `registration.margin`; `structure_note` on the owner's set
  plumbing   lib.plan_stacks rows (lane T4, #913): record_type "stack"
             (`footprint_arch` {type circle, x, y, r} or None) and
             "pipe_segments" (one per P sheet and track: `segments`
             [[x1, y1, x2, y2, system]] and `curves` [[[x, y]...], system], or
             None with `placement_refused`)

JOIN: (track, a_sheet.page_id) on both sides. Each side was paired to its A
plan by printed title level, where no sheet number contradicts it
and registered by plan_sheet.register_offset (ruling 63); this module does
NOT re-pair or re-register - it reads both rows' A-frame geometry as given
and shows both pairs' registration margins on every flag.

── THE RULES (T3's rulings, 2026-10-28; Roy's spec) ──────────────────────────

  * the frames are shear_wall and braced_frame rows. A row drawn BELOW
    (`attrs.drawn_as == "below"`: the roof plan's dashed walls of the storey
    under it) is not this level's structure: it is skipped, and so are its
    hold-down zones - listed under "skipped", never flagged
  * S-10N's walls are the storey standing on level N - the same A plan the
    P sheet of that level pairs with, so the join already says which floor
  * (a) a pipe PIECE (one straight segment, or one curved piece as drawn)
    is flagged when any part of it lies inside or on the frame polygon
  * the HOLD-DOWN ZONE is the end-member post (T3: no buffer in the row) +
    TOL_WALL_SIDE_IN (2 in) applied here. A flagged piece within 2 in of
    an end post is ALSO listed in its own hold-down flag, with its distance
    (0 = the piece touches the post as drawn). Hold-downs are not drawn on
    the plans; each zone is the end post, S-302's details cited in `spec`
  * (b) a stack/riser footprint (a circle) inside, crossing, or within
    TOL_WALL_SIDE_IN of a frame polygon is flagged, with its distance
  * every flag on the owner's set (post_co) carries the structure rows'
    `structure_note` ("structure per filed set S-10x.00; the owner's set has
    no structural sheets")
  * RULING 116 (as-built): V-4 runs straight up; P-204's 23.8 in offset is a
    DRAFTING ERROR. When one sheet draws a stack away from where the other
    floors agree it is (more than TOL_IN from a position at least two other
    floors share, and held by fewer floors than the agreeing position), the
    stack is not a clash: it is a DRAWING INCONSISTENCY -
    "V-4 drawn 23.8 in off its stack position on P-204; other floors agree".
    The stack leaves the stack flag, and the pipe pieces that exist only
    because it was drawn off its line leave the pipe flags: those touching its
    footprint (within TOL_CLEARANCE_IN of the rim) and those that are an
    agreeing floor's piece moved by the stack's offset and not where that
    floor draws it (MATCH_PT). Both are listed on the inconsistency item,
    never dropped. The agreed
    position's relation to the frame is stated on the item. A stack whose
    floors do not agree with each other is not reclassified
  * RULING 117 (its set): there is no cellar. P-200 ("FIRST UNDERGROUND FLOOR") is the
    below-slab plumbing plan, not a storey: it is listed under "skipped" as
    a below-slab plan, never flagged and never read as a storey's clash

  * ROY'S RULING (2026-10-30, drawing tolerance): "a flag whose overlap is smaller
    than the sheet's registration residual must read "within drawing tolerance,
    verify on site", not a clash." Every flag carries its OVERLAP in inches
    and the REGISTRATION RESIDUAL of the pairs that place it, and an entry
    (a pipe piece, a stack) whose overlap is smaller than that residual is
    moved out of the flag into a separate kind, KIND_TOLERANCE, labelled
    TOLERANCE_LABEL, listing both numbers. It is never a clash flag and never
    dropped.

      OVERLAP   how far the thing reaches into the polygon its flag is about,
                in inches: the PENETRATION DEPTH, the shortest sideways move
                that takes it wholly clear of that polygon (0 when it only
                lies near it). A stack's footprint (a circle) against the
                frame: its radius plus the distance from its centre to the
                nearest face when the centre is inside, its radius less
                that distance when the centre is outside and the rim crosses
                the face. A pipe piece (a straight run, or a curved piece as
                drawn) against the frame: the least move that takes the
                piece off the frame, across the wall or out of its end. A
                hold-down entry is measured against the END POST, not the
                frame (the 2 in beside the post is the zone's own buffer, 0
                overlap). NOT the rim's clearance inside the face: a
                stack standing 1.3 in inside a face reaches 1.3 + its
                diameter in.
      RESIDUAL  how far a drawing's own registration can have moved the
                thing, in inches: the sum of the worst anchor residual
                (`max_in`) of the two registrations that place it, P->A (the
                plumbing sheet on its plan) and S->A (the frame on that
                plan). The two errors can add; a sum of the maxima is the
                bound. A row without `max_in` has no residual and the rule
                does not apply to it: it stays a flag.

Pure: no database, no network, no rendering. The overlay crops are drawn by
scripts/clash_report.py from these flags.
"""
from __future__ import annotations

import hashlib
import itertools
import logging
import math
import re
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from lib import plan_empty
from lib import plan_floor_order as FO
from lib import plan_registration as reg
from lib import plan_riser_tags as RT
from lib import plan_words as _W
from lib.plan_align import position_basis, position_words
from lib.plan_dates import local_day
from lib.plan_parts import wall_words
from lib.plan_sheet import PT_PER_INCH

#: the stored rows' shape; bump when a row's meaning changes
#: 2: every list says what it compared; a list without that record is not read as "nothing found"
#: 3: only pairs whose position a second reading proves are compared, and the list says which reading
EMIT_VERSION = 3
#: where a pass would write them (designed, NOT written - see rows_for_store)
COLLECTION = "plan_clash"

#: every flag says this, verbatim (Roy, 2026-10-29)
FLAG_LABEL = "flag for engineer review"

KIND_PIPE = "pipe_through_frame"
KIND_HOLD_DOWN = "pipe_in_hold_down_zone"
KIND_STACK = "stack_at_frame"
KINDS = (KIND_PIPE, KIND_HOLD_DOWN, KIND_STACK)
#: Roy 2026-10-30: NOT a clash - an entry whose overlap is smaller than the registration residual
KIND_TOLERANCE = "within_drawing_tolerance"
TOLERANCE_LABEL = "within drawing tolerance, verify on site"
#: how the residual is made, stated on every item
RESIDUAL_RULE = "max_in(P->A) + max_in(S->A)"
#: ruling 116: NOT a clash - a stack drawn off where the other floors agree
KIND_INCONSISTENCY = "drawing_inconsistency"

#: the structural elements a pipe is checked against (Roy: "a shear wall or
#: braced frame"); a bearing wall is not one
FRAME_ELEMENTS = ("shear_wall", "braced_frame")

#: the side-of-wall tolerance (plan_registration: "WHICH SIDE OF THE WALL /
#: DOES THIS PENETRATE IT"), applied to the hold-down zone and to stacks
TOL_IN = reg.TOL_WALL_SIDE_IN

#: ruling 116: two readings of one stack agree within this; a drawn pipe piece
#: "touches" a stack's footprint within this of its rim
AGREE_IN = reg.TOL_WALL_SIDE_IN
TOUCH_IN = reg.TOL_CLEARANCE_IN

#: ruling 116: a drawn piece is "the same piece" on another floor within this (display pt;
#: one stack's pieces differ by <= 0.1 pt between floors, the measured fixture matches at 0.35)
MATCH_PT = 0.35

#: lib.plan_stacks.BELOW_SLAB, the level its below-slab rows carry
BELOW_SLAB_LEVEL = "BELOW_SLAB"
BELOW_SLAB_NOTE = ("below-slab plumbing plan: its pipes run in the ground under the lowest slab, which is not a storey, "
                   "and are not checked against a storey's lateral system")

#: a point on a boundary is ON it within this (display pt; rounding of the
#: rows is 0.01pt)
_EPS = 1e-6


# ══════════════════════════════════════════════════════════════════════════
# 1. Geometry (display pt; polygons are lists of [x, y], any simple polygon)
# ══════════════════════════════════════════════════════════════════════════

def _edges(poly: Sequence[Sequence[float]]):
    n = len(poly)
    for i in range(n):
        yield poly[i], poly[(i + 1) % n]


def point_seg_dist(p, a, b) -> float:
    ax, ay = a[0], a[1]
    dx, dy = b[0] - ax, b[1] - ay
    L2 = dx * dx + dy * dy
    if L2 <= 0:
        return math.dist((p[0], p[1]), (ax, ay))
    t = max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / L2))
    return math.dist((p[0], p[1]), (ax + t * dx, ay + t * dy))


def point_in_poly(p, poly) -> bool:
    """Inside or ON the boundary (closed)."""
    if any(point_seg_dist(p, a, b) <= _EPS for a, b in _edges(poly)):
        return True
    x, y = p[0], p[1]
    inside = False
    for a, b in _edges(poly):
        if (a[1] > y) != (b[1] > y):
            xc = a[0] + (y - a[1]) * (b[0] - a[0]) / (b[1] - a[1])
            if x < xc:
                inside = not inside
    return inside


def _orient(a, b, c) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def segs_intersect(p1, p2, q1, q2) -> bool:
    d1, d2 = _orient(q1, q2, p1), _orient(q1, q2, p2)
    d3, d4 = _orient(p1, p2, q1), _orient(p1, p2, q2)
    if ((d1 > 0) != (d2 > 0)) and ((d3 > 0) != (d4 > 0)) and d1 and d2 and d3 and d4:
        return True
    return (point_seg_dist(p1, q1, q2) <= _EPS or point_seg_dist(p2, q1, q2) <= _EPS
            or point_seg_dist(q1, p1, p2) <= _EPS or point_seg_dist(q2, p1, p2) <= _EPS)


def seg_poly_dist(a, b, poly) -> float:
    """0 when any part of segment ab lies inside or on the polygon; else the
    shortest distance between them."""
    if point_in_poly(a, poly) or point_in_poly(b, poly):
        return 0.0
    best = math.inf
    for q1, q2 in _edges(poly):
        if segs_intersect(a, b, q1, q2):
            return 0.0
        best = min(best, point_seg_dist(a, q1, q2), point_seg_dist(b, q1, q2),
                   point_seg_dist(q1, a, b), point_seg_dist(q2, a, b))
    return best


def poly_poly_dist(corners, poly) -> float:
    """Polygon to polygon, in display pt: 0 when they overlap in ANY way (an edge crossing, either one wholly inside the other, a shared edge
    or point), else the shortest gap. A test of one shape's edges against the other's body alone misses the shape that wholly encloses it."""
    if any(point_in_poly(p, poly) for p in corners) or any(point_in_poly(p, corners) for p in poly):
        return 0.0
    return min(seg_poly_dist(a, b, poly) for a, b in _edges(corners))


def path_poly_dist(points: Sequence[Sequence[float]], poly) -> float:
    """A polyline (a curved piece as drawn, its points in order) to a
    polygon: 0 when any part of it lies inside or on it."""
    pts = [p for p in points if p is not None]
    if not pts:
        return math.inf
    if len(pts) == 1:
        return 0.0 if point_in_poly(pts[0], poly) else min(
            point_seg_dist(pts[0], a, b) for a, b in _edges(poly))
    # the nearest pieces first: a piece whose own box is further from the polygon's box than what was already measured cannot be nearer
    xs, ys = [q[0] for q in poly], [q[1] for q in poly]
    x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
    least = []
    for a, b in zip(pts, pts[1:]):
        dx = max(x0 - max(a[0], b[0]), min(a[0], b[0]) - x1, 0.0)
        dy = max(y0 - max(a[1], b[1]), min(a[1], b[1]) - y1, 0.0)
        least.append((math.hypot(dx, dy) - _EPS, a, b))
    best = math.inf
    for low, a, b in sorted(least, key=lambda t: t[0]):
        if low >= best:
            break
        best = min(best, seg_poly_dist(a, b, poly))
        if best == 0.0:
            break
    return best


def path_near_poly(points: Sequence[Sequence[float]], poly, reach: float = 0.0) -> bool:
    """False when the box round the path is further than `reach` from the box round the polygon: then `path_poly_dist` is more than `reach` too."""
    pts = [p for p in points if p is not None]
    if not pts:
        return False
    more = reach + 2 * _EPS
    return (min(p[0] for p in pts) <= max(q[0] for q in poly) + more and max(p[0] for p in pts) >= min(q[0] for q in poly) - more
            and min(p[1] for p in pts) <= max(q[1] for q in poly) + more and max(p[1] for p in pts) >= min(q[1] for q in poly) - more)


def boundary_dist(p, poly) -> float:
    return min(point_seg_dist(p, a, b) for a, b in _edges(poly))


def circle_relation(cx: float, cy: float, r: float, poly) -> Tuple[str, float]:
    """(relation, gap_pt) of a circle to a polygon: "inside" (wholly within),
    "crosses edge" (overlaps the boundary), or "outside" with the gap between
    the circle's rim and the polygon (0 for the first two)."""
    d = boundary_dist((cx, cy), poly)
    if point_in_poly((cx, cy), poly):
        return ("inside", 0.0) if d >= r else ("crosses edge", 0.0)
    if d <= r:
        return "crosses edge", 0.0
    return "outside", d - r


def _hull(points) -> List[Tuple[float, float]]:
    """Convex hull (monotone chain); a point or a segment comes back as itself."""
    pts_ = sorted({(float(p[0]), float(p[1])) for p in points if p is not None})
    if len(pts_) <= 2:
        return pts_

    def half(seq):
        out: List[Tuple[float, float]] = []
        for q in seq:
            while len(out) >= 2 and _orient(out[-2], out[-1], q) <= 0:
                out.pop()
            out.append(q)
        return out
    lo, up = half(pts_), half(reversed(pts_))
    return lo[:-1] + up[:-1]


def penetration_depth(points: Sequence[Sequence[float]], poly) -> float:
    """OVERLAP of a drawn piece with a polygon, in display pt: the shortest
    move that takes the piece wholly clear of it (the minimum translation
    distance, separating-axis form), 0 when they do not overlap or only touch.

    Both shapes are taken as their convex hulls: a curved piece's hull and a
    non-convex polygon's hull only ever contain more, so the depth is never
    understated (a frame is a rectangle in every row measured)."""
    a = _hull(poly)
    b = _hull(points)
    if len(a) < 3 or not b:
        return 0.0
    axes = []
    for shape in (a, b):
        n = len(shape)
        for i in range(n if n > 2 else 1):
            p, q = shape[i], shape[(i + 1) % n]
            dx, dy = q[0] - p[0], q[1] - p[1]
            L = math.hypot(dx, dy)
            if L > 0:
                axes.append((-dy / L, dx / L))
    best = math.inf
    for ax, ay in axes:
        pa = [ax * p[0] + ay * p[1] for p in a]
        pb = [ax * p[0] + ay * p[1] for p in b]
        a0, a1, b0, b1 = min(pa), max(pa), min(pb), max(pb)
        if b1 < a0 - _EPS or b0 > a1 + _EPS:
            return 0.0                       # apart on this axis
        best = min(best, a1 - b0, b1 - a0)
    return 0.0 if best is math.inf else max(0.0, best)


def circle_penetration(cx: float, cy: float, r: float, poly) -> float:
    """OVERLAP of a stack's footprint with a polygon, in display pt: its
    radius plus the distance of its centre inside the nearest face (a stack
    wholly inside reaches that far past the face), its radius less the
    distance when the centre is outside and the rim crosses the face, else 0."""
    d = boundary_dist((cx, cy), poly)
    if point_in_poly((cx, cy), poly):
        return r + d
    return max(0.0, r - d)


def bbox(poly) -> Tuple[float, float, float, float]:
    xs, ys = [p[0] for p in poly], [p[1] for p in poly]
    return min(xs), min(ys), max(xs), max(ys)


def inches(pt: float) -> float:
    return pt / PT_PER_INCH


def pts(inch: float) -> float:
    return inch * PT_PER_INCH


# ══════════════════════════════════════════════════════════════════════════
# 2. The inputs, joined on (track, a_sheet.page_id)
# ══════════════════════════════════════════════════════════════════════════

def _a_page_id(row: dict) -> Optional[str]:
    a = row.get("a_sheet") or {}
    pid = a.get("page_id") or row.get("arch_page_id")
    return str(pid) if pid else None


def _sheet(ref: Optional[dict]) -> Optional[dict]:
    if not ref:
        return None
    return {k: ref.get(k) for k in ("page_id", "file_name", "page_number", "sheet_number",
                                    "sheet_title")}


def _margin_view(rg: Optional[dict]) -> Optional[dict]:
    if not rg:
        return None
    return {k: rg.get(k) for k in ("dx", "dy", "anchors", "best_peak_anchors",
                                   "second_peak_anchors", "margin", "rms_in", "max_in", "usable")} | {k: rg[k] for k in ("scale", "ratio", "rotation") if rg.get(k)}


def _is_below(row: dict) -> bool:
    return ((row.get("attrs") or {}).get("drawn_as") == "below")


def frames_by_page(structure: Iterable[dict]) -> Dict[str, Any]:
    """{"frames": {(track, a_page_id): [frame]}, "not_checked": [...],
    "skipped": [...]} - each frame with its hold-down zones attached.

    A frame drawn below is SKIPPED with its zones (T3's ruling: the roof
    plan's dashed walls are the storey under it). A frame whose polygon is
    None is NOT CHECKED, with the structure row's reason."""
    rows = list(structure)
    frames: Dict[Tuple[str, str], List[dict]] = defaultdict(list)
    not_checked, skipped = [], []
    zones: Dict[Tuple, List[dict]] = defaultdict(list)
    for r in rows:
        if r.get("element") == "hold_down":
            key = (r.get("track"), _a_page_id(r), str((r.get("s_sheet") or {}).get("page_id")),
                   r.get("tag"), r.get("level"))
            zones[key].append(r)
    for r in rows:
        if r.get("element") not in FRAME_ELEMENTS:
            continue
        track, apid = r.get("track"), _a_page_id(r)
        spid = str((r.get("s_sheet") or {}).get("page_id"))
        if _is_below(r):
            skipped.append({"what": r.get("label"), "track": track, "level": r.get("level"),
                            "why": "drawn below: the walls of the storey under this plan "
                                   "(attrs.drawn_as=below), not this level's structure"})
            continue
        if not r.get("polygon_a"):
            not_checked.append(_not_checked(
                "frame", r.get("label"), track, r.get("level"), _sheet(r.get("a_sheet")),
                "the frame is not placed on the architectural plan: "
                + str(r.get("refused") or "no polygon in the A frame"),
                structure_note=r.get("structure_note")))
            continue
        hz = []
        for z in zones.get((track, apid, spid, r.get("tag"), r.get("level")), []) if r.get("tag") else []:
            if not z.get("polygon_a"):
                not_checked.append(_not_checked(
                    "hold_down", z.get("label"), track, z.get("level"), _sheet(z.get("a_sheet")),
                    "the hold-down zone is not placed: " + str(z.get("refused") or "no polygon"),
                    structure_note=z.get("structure_note")))
                continue
            za = z.get("attrs") or {}
            hz.append({"end": za.get("end"), "polygon_a": z["polygon_a"],
                       "zone_from": za.get("zone_from"), "size": za.get("size"),
                       "spec": za.get("spec")})
        frames[(track, apid)].append({
            "label": r.get("label"), "element": r.get("element"), "tag": r.get("tag"),
            "level": r.get("level"), "track": track, "polygon_a": r["polygon_a"],
            "s_sheet": _sheet(r.get("s_sheet")), "a_sheet": _sheet(r.get("a_sheet")),
            "registration": _margin_view(r.get("registration")),
            "structure_note": r.get("structure_note"),
            "schedule": (r.get("attrs") or {}).get("schedule"),
            "hold_down_zones": hz,
            "hold_down_note": None if hz else (
                "no hold-down zone: an untagged braced frame has no schedule end members"
                if not r.get("tag") else "no hold-down zone placed for this wall")})
    return {"frames": dict(frames), "not_checked": not_checked, "skipped": skipped}


def on_floor(row: dict, level: Any) -> bool:
    """Is this stack or pipe row one of `level`'s? A row of a pair with a typical plan carries its `floors` (pair_gate, plan_stacks): the
    pipes of floor 5 lie on the plan of floors 4 to 6 and meet floor 5's frames only. A row of a one-floor plan carries none."""
    floors = row.get("floors")
    return not floors or level is None or _norm_level(level) in {_norm_level(f) for f in floors}


def _level_of_row(row: dict) -> Optional[str]:
    f = row.get("floors") or ()
    return f[0] if len(f) == 1 else None


def _not_checked(what: str, label: Any, track: Any, level: Any, a_sheet: Optional[dict],
                 reason: str, **extra) -> dict:
    out = {"record_type": "clash_not_checked", "emit_version": EMIT_VERSION, "status": "not checked",
           "what": what, "label": label, "track": track, "level": level, "a_sheet": a_sheet,
           "reason": reason}
    out.update({k: v for k, v in extra.items() if v is not None})
    return out


def page_key(ref: Optional[dict]) -> Optional[Tuple[str, int]]:
    """A sheet's identity for the residual join: (file id, page number). NOT the
    sheet name: the name is read from the title block and changes between passes
    (the gas-change first floor was A-100.01 in one and A-100.00 in the next), and
    two files can carry the same name (3.28.25 and the gas change both have an
    A-100.00). None when the ref lacks either part: such a ref matches nothing."""
    ref = ref or {}
    fid, pn = ref.get("file_id"), ref.get("page_number")
    if fid in (None, "") or pn in (None, ""):
        return None
    try:
        return (str(fid), int(pn))
    except (TypeError, ValueError):
        return None


def with_s_residuals(structure: Iterable[dict], pairs: Iterable[dict]) -> List[dict]:
    """Structure rows with their S->A registration's `rms_in` / `max_in` filled in
    from the track summary's pairs (`run_track(...)["summary"]["pairs"]`), which
    keep the whole registration while each ROW's `registration` carries only
    dx, dy, anchors, margin and the wall check. Matched on (S page, A page) where a
    page is (file id, page number) - never the sheet NAME, which is re-read between
    passes and is not unique across files. A pair that carries no page refs (a cache
    from before they were kept) matches nothing, so its rows get no residual and the
    tolerance rule is not applied to them (never softened) rather than joined on a
    name that may be another sheet. A row that already carries them, or has no
    pair, is returned as it was. Nothing else about a row changes."""
    by = {}
    for p in pairs:
        k = (page_key(p.get("s_sheet")), page_key(p.get("a_sheet")))
        if None not in k:
            by[k] = p.get("registration") or {}
    out = []
    for r in structure:
        rg = r.get("registration") or {}
        pair = by.get((page_key(r.get("s_sheet")), page_key(r.get("a_sheet"))))
        if pair and r.get("registration") is not None and rg.get("max_in") is None                 and pair.get("max_in") is not None:
            r = dict(r, registration=dict(rg, rms_in=pair.get("rms_in"), max_in=pair.get("max_in")))
        out.append(r)
    return out


def residual_for(p_to_a: Optional[dict], s_to_a: Optional[dict]) -> Optional[dict]:
    """The REGISTRATION RESIDUAL of an entry, in inches: RESIDUAL_RULE, the sum of
    the worst anchor residual of the two registrations that place it (the
    plumbing sheet on its plan, the frame on that plan), each kept beside it with
    its rms. None when either `max_in` is missing: the rule then does not apply."""
    pm = (p_to_a or {}).get("max_in")
    sm = (s_to_a or {}).get("max_in")
    if pm is None or sm is None:
        return None
    return {"rule": RESIDUAL_RULE, "residual_in": round(float(pm) + float(sm), 3),
            "p_to_a_max_in": round(float(pm), 3), "s_to_a_max_in": round(float(sm), 3),
            "p_to_a_rms_in": (p_to_a or {}).get("rms_in"), "s_to_a_rms_in": (s_to_a or {}).get("rms_in")}


def within_tolerance(overlap_in: float, residual: Optional[dict]) -> bool:
    """Roy's rule: the overlap is smaller than the registration residual."""
    return residual is not None and overlap_in < residual["residual_in"]


# ══════════════════════════════════════════════════════════════════════════
# 3. The check
# ══════════════════════════════════════════════════════════════════════════

def _pieces(prow: dict):
    """(kind, index, points, system) for every pipe a pipe_segments row draws: "straight" or "curved" for a pipe that runs, its dashes joined, and
    "upright" for one seen from its end (its circle), "collar" for the full width of a pipe where a fitting of it is drawn. The letters and ticks of
    the line are no pipe and are not in it (lib.plan_pipe_strokes)."""
    for p in _pipes(prow):
        yield p["what"], p["index"], [list(q) for q in p["points"]], p["name"]


def _pipes(prow: dict) -> List[dict]:
    """What lib.plan_pipe_strokes makes of the row, worked out once."""
    from lib import plan_pipe_strokes as S
    segs, curves = prow.get("segments") or [], prow.get("curves") or []
    key = (id(prow), id(segs), len(segs), len(curves), str(segs[0]) if segs else None, str(segs[-1]) if segs else None)
    if key not in _SPLIT:
        if len(_SPLIT) >= 64:
            _SPLIT.clear()
        _SPLIT[key] = (prow, S.split(segs, curves))        # the row is kept with it, so that its id stays its own
    return _SPLIT[key][1]


#: the pipes of the rows read last, each worked out once
_SPLIT: Dict[Tuple, Tuple[dict, List[dict]]] = {}


def _flag_id(*parts) -> str:
    return hashlib.sha256("|".join(str(p) for p in parts).encode("utf-8")).hexdigest()[:20]


def _plumbing_ref(prow: dict) -> dict:
    return {"sheet_number": prow.get("plumbing_sheet"), "page_id": prow.get("plumbing_page_id"),
            "registration": _margin_view(prow.get("registration"))}


def _numbered(item: dict, entries: Sequence[dict], residual: Optional[dict]) -> dict:
    """The two numbers Roy's rule reads, on the item itself: `overlap_in`, the
    deepest of its entries, and the `residual` (RESIDUAL_RULE, with both
    registrations' numbers) with `residual_in`. A stack item's entries come from
    sheets with their own P->A: each entry carries its own residual and the item
    shows the smallest, None when any has none."""
    item["overlap_in"] = max((e["overlap_in"] for e in entries), default=0.0)
    if residual is None and entries and "residual" in entries[0]:
        rs = [e["residual"] for e in entries]
        residual = None if any(r is None for r in rs) else min(rs, key=lambda r: r["residual_in"])
    item["residual"] = residual
    item["residual_in"] = None if residual is None else residual["residual_in"]
    for e in entries:           # both numbers on every entry, not only on the item
        r = e.get("residual", residual)
        e["residual_in"] = None if r is None else r["residual_in"]
    item["residual_rule"] = RESIDUAL_RULE if residual is not None else (
        "not applied: the frame's or the sheet's registration carries no max_in")
    return item


def _base(kind: str, frame: dict, prow: dict, tol_in: float) -> dict:
    tolerance = kind == KIND_TOLERANCE
    return {"record_type": "clash_within_tolerance" if tolerance else "clash_flag",
            "emit_version": EMIT_VERSION, "label": TOLERANCE_LABEL if tolerance else FLAG_LABEL,
            "kind": kind, "track": frame["track"], "level": frame["level"],
            "a_sheet": frame["a_sheet"], "frame": {k: frame[k] for k in (
                "label", "element", "tag", "polygon_a", "s_sheet", "registration", "schedule",
                "hold_down_zones", "hold_down_note")},
            "plumbing": _plumbing_ref(prow),
            "registration_margins": {
                "s_to_a": (frame.get("registration") or {}).get("margin"),
                "p_to_a": ((prow.get("registration") or {}).get("margin"))},
            "structure_note": frame.get("structure_note"), "tolerance_in": tol_in}


def _series(sheet: Any) -> str:
    m = re.search(r"-\s*(\d)", str(sheet or ""))
    return m.group(1) if m else ""


#: ruling 116 was made on one real riser that two neighbouring floors draw at the second place; as built it runs straight up. The rule below
#: would now ask about it again, so what was ruled stays ruled, on the drawing file it was ruled on and on no other: (digest of that file's
#: hash, tag, the sheets at the second place, how far off, in). Rows that do not say what file they are of are asked about like any.
RULED_DRAFTING = (("cfe43473509a9d90d3585be1", "V-4", ("P-204.00", "P-205.00"), 23.8),)


def file_digest(file_hash: Any) -> Optional[str]:
    return hashlib.sha256(str(file_hash).encode("utf-8")).hexdigest()[:24] if file_hash else None


def of_their_files(plumbing: Iterable[dict], pages: Iterable[dict]) -> List[dict]:
    """The plumbing rows, each with the digest of the file its sheet is of (its page says it)."""
    digest = {str(p.get("page_id")): file_digest(p.get("file_hash")) for p in pages}
    return [dict(r, file_digest=digest.get(str(r.get("plumbing_page_id")))) for r in plumbing]


def _climb(level: str) -> Tuple[float, str]:
    """A floor's place up the building, for sorting: a mezzanine stands over the first floor."""
    h = _K._height((level,))
    return (1.5 if h is None else float(h), str(level))


def _riser_readings(plumbing: Iterable[dict], tol: float) -> Dict[Tuple, List[dict]]:
    """{(track, series, tag): [{sheet, at (x, y, r), floors (tokens), name}]}, one a sheet, lowest first, for the tags whose place can be compared
    across floors. A sheet that draws the tag at two places on one plan shows the riser stepping: that tag is left out whole. A sheet that
    draws it twice otherwise is ambiguous and gives no reading. A typical sheet placed on several plans is one reading that counts for
    each floor it names."""
    rows: Dict[Tuple, Dict[str, List[dict]]] = defaultdict(lambda: defaultdict(list))
    for r in plumbing:
        if r.get("record_type") == "stack" and r.get("footprint_arch") and r.get("tag_id"):
            rows[(r.get("track"), _series(r.get("plumbing_sheet")), RT.number(r["tag_id"]))][str(r.get("plumbing_sheet"))].append(r)
    out: Dict[Tuple, List[dict]] = {}
    for key, by_sheet in rows.items():
        at = lambda r: (r["footprint_arch"]["x"], r["footprint_arch"]["y"])
        if any(_a_page_id(a) == _a_page_id(b) and math.dist(at(a), at(b)) > tol for rs in by_sheet.values() for a, b in itertools.combinations(rs, 2)):
            continue
        got = []
        for sh, rs in by_sheet.items():
            if len(rs) != 1 and not (len({_a_page_id(r) for r in rs}) == len(rs) and all(_K.row_levels(r) for r in rs)):
                continue
            fl = sorted({l for r in rs for l in _K.row_levels(r)} or set(_K.floors_of((rs[0].get("a_sheet") or {}).get("sheet_title"))), key=_climb)
            got.append({"sheet": sh, "at": rs[0]["footprint_arch"], "floors": fl, "file": rs[0].get("file_digest"), "tag": rs[0]["tag_id"]})
        out[key] = sorted(got, key=lambda g: (
            _climb(g["floors"][0]) if all(x["floors"] for x in got) else (0.0, ""), _K.plan_number(g["sheet"]) or ("", 0), g["sheet"]))
    return out


def riser_places(plumbing: Iterable[dict], *, agree_in: float = AGREE_IN, ruled: bool = True) -> Tuple[Dict[Tuple, dict], Dict[Tuple, dict]]:
    """(outvoted, asked), both {(track, plumbing sheet, tag): info}, for the risers whose floors hold them at more than one place.

    RULING 116: ONE floor against the others is a drafting error. It is `outvoted` (an inconsistency in place of a clash) when the others that
    agree with each other (within agree_in) are more than half of all the floors that draw the tag, stand on two sheets or more, and no floor
    next to it, up or down the riser, stands where it does.
    Everything else is `asked`: two neighbouring floors at the second place, or no clear majority, may be a riser that steps. NOTHING is taken off
    the list for it; info["says"] is the sentence that goes with the flags of every floor of that riser. Floors are counted, not sheets: a typical
    sheet speaks for each floor it names.
    ruled=False where the ruling takes no clash off the list (concrete): no floor is outvoted there, every difference is asked."""
    tol = pts(agree_in)
    outvoted: Dict[Tuple, dict] = {}
    asked: Dict[Tuple, dict] = {}
    for (track, _ser, no), got in _riser_readings(plumbing, tol).items():
        tag = got[0]["tag"]
        groups: List[List[dict]] = []
        for g in got:
            home = next((h for h in groups if math.dist((g["at"]["x"], g["at"]["y"]), (h[0]["at"]["x"], h[0]["at"]["y"])) <= tol), None)
            home.append(g) if home is not None else groups.append([g])
        if len(groups) < 2:
            continue
        n = lambda h: sum(max(1, len(g["floors"])) for g in h)
        groups.sort(key=n, reverse=True)
        best, total = groups[0], sum(n(h) for h in groups)
        cx, cy = (sum(g["at"][k] for g in best) / len(best) for k in "xy")
        clear = 2 * n(best) > total and len(best) >= 2
        held = []
        for h in groups[1:]:
            idx = [got.index(g) for g in h]
            beside = any(b - a == 1 for a, b in itertools.combinations(sorted(idx), 2)) or any(len(g["floors"]) > 1 for g in h)
            off = round(inches(math.dist((h[0]["at"]["x"], h[0]["at"]["y"]), (cx, cy))), 1)
            named = any({g["file"] for g in h} == {f} and RT.same(tag, t) and tuple(sorted(g["sheet"] for g in h)) == sh and abs(off - o) <= 0.5
                        for f, t, sh, o in RULED_DRAFTING)
            if ruled and clear and off > agree_in and (named or not beside):
                for g in h:
                    outvoted[(track, g["sheet"], no)] = {
                        "tag_id": tag, "plumbing_sheet": g["sheet"], "track": track,
                        "drawn": {k: g["at"][k] for k in "xyr"}, "agreed": {"x": round(cx, 2), "y": round(cy, 2), "r": g["at"]["r"]},
                        "offset_in": round(inches(math.dist((g["at"]["x"], g["at"]["y"]), (cx, cy))), 1),
                        "agree_sheets": sorted(b["sheet"] for b in best), "repeated_on": sorted(x["sheet"] for x in h if x is not g)}
            else:
                held.append((h, off))
        if not held:
            continue

        def where(h):
            fl = sorted({l for g in h for l in g["floors"]}, key=_climb)
            return "on " + (floors_words(fl) if fl and all(g["floors"] for g in h) else ", ".join(g["sheet"] for g in h))
        low = sorted([(best, 0.0)] + held, key=lambda t: got.index(t[0][0]))
        ref = low[0][0]
        parts = [f"drawn at one place {where(ref)}"]
        for h, _off in low[1:]:
            d = inches(math.dist((h[0]["at"]["x"], h[0]["at"]["y"]), (ref[0]["at"]["x"], ref[0]["at"]["y"])))
            parts.append(f"{d:.0f} in away {where(h)}")
        says = f"{tag} is " + (parts[0] + " and " + parts[1] if len(parts) == 2 else ", ".join(parts)) + ": ask which is right, or whether it steps."
        for h, _off in low:
            for g in h:
                asked[(track, g["sheet"], no)] = {"tag_id": tag, "plumbing_sheet": g["sheet"], "track": track, "says": says}
    return outvoted, asked


def stack_inconsistencies(plumbing: Iterable[dict], *, agree_in: float = AGREE_IN) -> Dict[Tuple, dict]:
    """The risers ruling 116 takes for a drafting error of one floor (riser_places)."""
    return riser_places(plumbing, agree_in=agree_in)[0]


def say_two_places(items: Iterable[dict], plumbing: Iterable[dict], *, ruled: bool = True) -> None:
    """Every flag and tolerance item with a riser in it that the floors hold at different places says so ("riser_says")."""
    asked = riser_places(plumbing, ruled=ruled)[1]
    for it in items if asked else ():
        ents = [(s.get("plumbing_sheet"), s.get("tag_id")) for s in it.get("stacks") or ()]
        ents += [(sh, e.get("tag")) for e in it.get("entries") or () if e.get("what") == "riser" and e.get("tag")
                 for sh in str((it.get("plumbing") or {}).get("sheet_number") or "").split(", ")]
        says = list(dict.fromkeys(asked[k]["says"] for k in ((it.get("track"), str(sh), t) for sh, t in ents) if k in asked))
        if says:
            it["riser_says"] = says


def inconsistency_message(info: dict) -> str:
    """Roy's wording (ruling 116), generalised."""
    return (f"{info['tag_id']} drawn {info['offset_in']:g} in off its stack position on "
            f"{info['plumbing_sheet']}; other floors agree")


def _touches_circle(points: Sequence[Sequence[float]], c: dict, touch_pt: float) -> bool:
    """A drawn piece lies on the stack's footprint: within touch_pt of its rim."""
    pts_ = [p for p in points if p is not None]
    if len(pts_) == 1:
        d = math.dist((pts_[0][0], pts_[0][1]), (c["x"], c["y"]))
    else:
        d = min(point_seg_dist((c["x"], c["y"]), a, b) for a, b in zip(pts_, pts_[1:]))
    return d - c["r"] <= touch_pt


def _same_piece(a: Sequence[Sequence[float]], b: Sequence[Sequence[float]], dx: float = 0.0,
                dy: float = 0.0, tol: float = MATCH_PT) -> bool:
    """Piece a, moved by (dx, dy), is piece b (in either direction of drawing)."""
    if len(a) != len(b):
        return False
    for bb in (b, b[::-1]):
        if all(abs(p[0] + dx - q[0]) <= tol and abs(p[1] + dy - q[1]) <= tol for p, q in zip(a, bb)):
            return True
    return False


def moves_with_stack(points: Sequence[Sequence[float]], system: Any, info: dict,
                     floors: Dict[Tuple, List[Tuple[Any, list]]]) -> bool:
    """RULING 116: this piece EXISTS ONLY BECAUSE the stack was drawn off its line - it is
    one of the agreeing floors' pieces moved by the stack's offset (the whole run of
    pipework drawn around the riser), and it is not where those floors draw it. A piece
    that sits where an agreeing floor draws it is the same pipe on every floor."""
    ox = info["drawn"]["x"] - info["agreed"]["x"]
    oy = info["drawn"]["y"] - info["agreed"]["y"]
    moved = False
    for sh in info["agree_sheets"]:
        for sysm, q in floors.get((info["track"], sh), ()):
            if sysm != system:
                continue
            if _same_piece(points, q):
                return False
            if _same_piece(points, q, -ox, -oy):
                moved = True
    return moved


def _below_slab_text(*texts: Any, row: Optional[dict] = None) -> bool:
    """A below-slab row is known by its KIND: the level the stack pass stamps on it, or - for rows of an older pass that carry none - the
    sheet's OWN printed title quoted in its refusal (`title '...UNDERGROUND...' names no level`). A word elsewhere in a refusal ("2
    architectural plans titled at level CELLAR") is a pairing refusal on an ordinary level and stays in not_checked."""
    if row and row.get("level") == BELOW_SLAB_LEVEL:
        return True
    from lib import plan_stacks as _PS
    for t in (row.get("placement_refused"), row.get("reason")) if row else ():
        m = re.search(r"title '([^']*)'", str(t or ""))
        if m and _PS.below_slab_title(m.group(1)):
            return True
    return False


def check(structure: Iterable[dict], plumbing: Iterable[dict], *,
          tol_in: float = TOL_IN) -> Dict[str, Any]:
    """{"flags", "inconsistencies", "not_checked", "skipped", "summary"} - the
    whole of clash v1.

    flags          one per (track, level, frame, plumbing sheet, pipe system) for
                   pipe pieces through a frame (KIND_PIPE), the same group's
                   pieces within tol_in of an end post (KIND_HOLD_DOWN), and
                   one per (track, level, frame) for stacks inside / crossing /
                   within tol_in of it (KIND_STACK). Each says FLAG_LABEL.
    inconsistencies ruling 116: a stack one sheet draws off where the other
                   floors agree it is, with the pipe pieces drawn on its
                   footprint - instead of a clash flag. One per (frame, stack).
    not_checked    every refused placement, with its reason: a frame or a
                   hold-down zone without a polygon, a plumbing sheet's pipes
                   without an A placement, a stack without a footprint, and a
                   frame on an A plan no plumbing sheet was placed on.
    skipped        frames drawn below (not this level's structure) and the
                   below-slab plan (ruling 117: not a storey).
    within_tolerance  Roy 2026-10-30: the entries (pipe pieces, stacks) of a flag
                   whose OVERLAP is smaller than the REGISTRATION RESIDUAL
                   (module docstring), in items of their own - same grouping as
                   the flag they left, `of_kind` naming it, label
                   TOLERANCE_LABEL, both numbers on the item and on each entry.
                   Never a clash flag, never dropped.
    """
    tol = pts(tol_in)
    plumbing = list(plumbing)
    slab: Dict[Tuple, dict] = {}

    def below_slab(r, what):
        d = slab.setdefault((r.get("track"), r.get("plumbing_sheet")), {"pipes": 0, "stacks": 0})
        d[what] += 1

    # A ROW THAT SAYS IT IS BELOW THE SLAB IS SKIPPED, PLACED OR NOT (ruling
    # 117; lib.plan_stacks writes level "BELOW_SLAB" on a below-slab plan's
    # stack and pipe_segments rows, which ARE placed on the first-floor A
    # plan for their offset). Taken out first, so neither the frame test nor
    # ruling 116's cross-floor comparison ever sees them. Rows of an older
    # pass carry no level and go by their refusal text below.
    kept = []
    for r in plumbing:
        if r.get("level") == BELOW_SLAB_LEVEL and r.get("record_type") in ("pipe_segments", "stack"):
            below_slab(r, "pipes" if r.get("record_type") == "pipe_segments" else "stacks")
        else:
            kept.append(r)
    plumbing = kept
    fb = frames_by_page(structure)
    frames = fb["frames"]
    not_checked = list(fb["not_checked"])
    skipped = list(fb["skipped"])
    flags: List[dict] = []
    incons: List[dict] = []
    tol_items: List[dict] = []
    off_stacks = stack_inconsistencies(plumbing)
    prow_pages: Dict[Tuple[str, str], List[dict]] = defaultdict(list)
    stacks_pages: Dict[Tuple[str, str], List[dict]] = defaultdict(list)
    for r in plumbing:
        rt = r.get("record_type")
        if rt == "pipe_segments":
            if r.get("segments") is None and r.get("curves") is None:
                if _below_slab_text(row=r):
                    below_slab(r, "pipes")
                    continue
                not_checked.append(_not_checked(
                    "pipes", f"{r.get('plumbing_sheet')} pipes", r.get("track"), _level_of_row(r),
                    _sheet(r.get("a_sheet")), "the plumbing sheet's pipes are not placed on an "
                    "architectural plan: " + str(r.get("placement_refused") or "no placement"),
                    plumbing_sheet=r.get("plumbing_sheet")))
                continue
            prow_pages[(r.get("track"), _a_page_id(r))].append(r)
        elif rt == "stack":
            fp = r.get("footprint_arch")
            if not fp:
                if _below_slab_text(row=r):
                    below_slab(r, "stacks")
                    continue
                not_checked.append(_not_checked(
                    "stack", f"{r.get('plumbing_sheet')} {r.get('tag_id') or 'tag unread'}",
                    r.get("track"), _level_of_row(r), _sheet(r.get("a_sheet")),
                    "the stack has no footprint on an architectural plan: "
                    + str(r.get("placement_refused") or r.get("reason") or r.get("status")),
                    plumbing_sheet=r.get("plumbing_sheet"), stack_status=r.get("status")))
                continue
            stacks_pages[(r.get("track"), _a_page_id(r))].append(r)
        elif rt == "stack_sheet" and r.get("status") == "failed":
            if _below_slab_text(row=r):
                below_slab(r, "stacks")
                continue
            not_checked.append(_not_checked(
                "plumbing sheet", r.get("plumbing_sheet"), r.get("track"), None, None,
                "the stack pass failed on this sheet: " + str(r.get("reason")),
                plumbing_sheet=r.get("plumbing_sheet")))
        elif rt == "stack_sheet" and r.get("status") == "floor_not_placed":
            # a sheet of several floors that found no plan for one of them: its other floors are compared
            not_checked.append(_not_checked(
                "plumbing sheet", r.get("plumbing_sheet"), r.get("track"), _level_of_row(r), None,
                "this floor of the plumbing sheet is not placed on an architectural plan: " + str(r.get("reason")),
                plumbing_sheet=r.get("plumbing_sheet")))
    for (track, sheet), d in sorted(slab.items(), key=lambda kv: (str(kv[0][0]), str(kv[0][1]))):
        skipped.append({"what": f"{sheet} " + " and ".join(
            k for k in ("pipes", "stacks") if d[k]), "track": track, "level": "below slab",
            "plumbing_sheet": sheet, "pipe_rows": d["pipes"], "stack_rows": d["stacks"],
            "why": BELOW_SLAB_NOTE})
    # every frame on a plan no plumbing sheet reached: not checked, by name
    for key, fs in frames.items():
        rows_here = prow_pages.get(key, []) + stacks_pages.get(key, [])
        if rows_here:
            for f in fs:
                if not any(on_floor(r, f["level"]) for r in rows_here):
                    not_checked.append(_not_checked(
                        "frame", f["label"], f["track"], f["level"], f["a_sheet"],
                        f"no plumbing sheet is placed for {_K.level_words((f['level'],))} on this architectural plan",
                        structure_note=f.get("structure_note")))
        else:
            for f in fs:
                not_checked.append(_not_checked(
                    "frame", f["label"], f["track"], f["level"], f["a_sheet"],
                    "no plumbing sheet is placed on this architectural plan",
                    structure_note=f.get("structure_note")))
    no_frame = ("no shear wall or braced frame is placed on this architectural plan "
                "(no structural sheet paired, every frame refused, or every frame drawn below)")
    for key, prs in prow_pages.items():
        if key not in frames:
            for prow in prs:
                not_checked.append(_not_checked(
                    "pipes", f"{prow.get('plumbing_sheet')} pipes", key[0], None,
                    _sheet(prow.get("a_sheet")), no_frame, plumbing_sheet=prow.get("plumbing_sheet")))
    for key, sts in stacks_pages.items():
        if key not in frames:
            for s in sts:
                not_checked.append(_not_checked(
                    "stack", f"{s.get('plumbing_sheet')} {s.get('tag_id') or 'tag unread'}", key[0], None,
                    _sheet(s.get("a_sheet")), no_frame, plumbing_sheet=s.get("plumbing_sheet"), stack_status=s.get("status")))
    # on a plan of several floors: a floor whose pipes are placed and whose frames are not, once per sheet and floor
    for key in sorted((set(prow_pages) | set(stacks_pages)) & set(frames), key=str):
        framed = {_norm_level(f["level"]) for f in frames[key]}
        lone: Dict[Tuple, dict] = {}
        for r in prow_pages.get(key, []) + stacks_pages.get(key, []):
            for lv in r.get("floors") or ():
                if _norm_level(lv) not in framed:
                    d = lone.setdefault((str(r.get("plumbing_sheet")), lv), {"pipes": 0, "stacks": 0, "a": r.get("a_sheet")})
                    d["pipes" if r.get("record_type") == "pipe_segments" else "stacks"] += 1
        for (sheet, lv), d in sorted(lone.items()):
            what = " and ".join((f"{d['stacks']} stacks" if k == "stacks" else k) for k in ("pipes", "stacks") if d[k])
            not_checked.append(_not_checked(
                "pipes", f"{sheet} {what}", key[0], lv, _sheet(d["a"]),
                f"no shear wall or braced frame is placed for {_K.level_words((lv,))} on this architectural plan", plumbing_sheet=sheet))
    touch = pts(TOUCH_IN)
    floors: Dict[Tuple, List[Tuple[Any, list]]] = defaultdict(list)
    if off_stacks:
        for r in plumbing:
            if r.get("record_type") == "pipe_segments" and not (
                    r.get("segments") is None and r.get("curves") is None):
                for p in _pipes(r):
                    floors[(r.get("track"), str(r.get("plumbing_sheet")))] += [(p["name"], q) for q in (p["points"], *(p.get("dashes") or ()))]
    for key, fs in frames.items():
        for f in fs:
            poly = f["polygon_a"]
            # a plan of several floors holds one frame per floor: the floor is part of what a flag is
            at = (f["level"],) if any(r.get("floors") for r in prow_pages.get(key, []) + stacks_pages.get(key, [])) else ()
            # stacks near this frame; ruling 116 sets aside those their sheet draws off the agreed line
            near, off_here = [], []
            for s in stacks_pages.get(key, []):
                if not on_floor(s, f["level"]):
                    continue
                fp = s["footprint_arch"]
                rel, gap = circle_relation(fp["x"], fp["y"], fp["r"], poly)
                if rel == "outside" and gap > tol:
                    continue
                hd = [(circle_relation(fp["x"], fp["y"], fp["r"], z["polygon_a"])[1], z.get("end"))
                      for z in f["hold_down_zones"]]
                hdd, hend = min(hd, key=lambda t: t[0]) if hd else (None, None)
                entry = {"tag_id": s.get("tag_id"), "plumbing_sheet": s.get("plumbing_sheet"),
                         "plumbing_page_id": s.get("plumbing_page_id"),
                         "x": fp["x"], "y": fp["y"], "r": fp["r"],
                         "pipe_systems": s.get("pipe_systems"), "relation": rel,
                         "distance_in": round(inches(gap), 2),
                         # inside: how far the rim stands from the nearest face
                         "edge_clearance_in": (round(inches(boundary_dist((fp["x"], fp["y"]), poly)
                                                              - fp["r"]), 2)
                                               if rel == "inside" else None),
                         "hold_down_in": None if hdd is None else round(inches(hdd), 2),
                         "hold_down_end": hend if hdd is not None and hdd <= tol else None,
                         "overlap_in": round(inches(circle_penetration(fp["x"], fp["y"], fp["r"], poly)), 2),
                         "p_to_a": _margin_view(s.get("registration"))}
                entry["residual"] = residual_for(entry["p_to_a"], f.get("registration"))
                info = off_stacks.get((s.get("track"), str(s.get("plumbing_sheet")), RT.number(s.get("tag_id"))))
                if info:
                    off_here.append((entry, info))
                else:
                    near.append(entry)
            seen_off = set()
            for prow in prow_pages.get(key, []):
                if not on_floor(prow, f["level"]):
                    continue
                groups: Dict[Any, List[dict]] = defaultdict(list)
                reclass: List[Tuple[dict, dict]] = []
                for p_ in _pipes(prow):
                    kind, i, ptsl, system = p_["what"], p_["index"], p_["points"], p_["name"]
                    if path_poly_dist(ptsl, poly) > 0:
                        continue
                    # of a line of several dashes, only those at the frame are asked whether they moved with a stack: the rest of it may be drawn alike
                    # on every floor
                    here = [d for d in p_.get("dashes") or () if path_poly_dist(d, poly) <= 0] or [ptsl]
                    hd = [(path_poly_dist(ptsl, z["polygon_a"]), z.get("end"))
                          for z in f["hold_down_zones"]]
                    d, end = min(hd, key=lambda t: t[0]) if hd else (None, None)
                    in_zone = d is not None and d <= tol
                    post = next((z["polygon_a"] for z in f["hold_down_zones"] if z.get("end") == end),
                                None) if in_zone else None
                    piece = {
                        "piece": kind, "index": i,
                        "points": [[round(p[0], 2), round(p[1], 2)] for p in ptsl],
                        "hold_down_in": None if d is None else round(inches(d), 2),
                        "hold_down_end": end if in_zone else None,
                        "overlap_in": round(inches(penetration_depth(ptsl, poly)), 2),
                        # against the end post itself (0: only within the zone's 2 in)
                        "post_overlap_in": (round(inches(penetration_depth(ptsl, post)), 2)
                                            if post else None)}
                    owner = next((inf for e, inf in off_here
                                  if e["plumbing_sheet"] == prow.get("plumbing_sheet")
                                  and (all(_touches_circle(d, e, touch) or moves_with_stack(d, system, inf, floors) for d in here)
                                       or _touches_circle(ptsl, e, touch) or moves_with_stack(ptsl, system, inf, floors))), None)
                    if owner:
                        reclass.append((dict(piece, system=system or "unknown"), owner))
                        continue
                    groups[system or "unknown"].append(piece)
                resid = residual_for(_margin_view(prow.get("registration")), f.get("registration"))
                for system, pieces in sorted(groups.items()):
                    gid = (f["track"], key[1], f["label"], prow.get("plumbing_sheet"), system, *at)
                    # the frame: each piece against the frame polygon; the hold-down
                    # zone: each piece in it against the END POST (0: only within the 2 in)
                    by_kind = ((KIND_PIPE, list(pieces)),
                               (KIND_HOLD_DOWN, [dict(p, overlap_in=p["post_overlap_in"])
                                                 for p in pieces if p["hold_down_end"]]))
                    for kind_, ps in by_kind:
                        keep = [p for p in ps if not within_tolerance(p["overlap_in"], resid)]
                        tolr = [p for p in ps if within_tolerance(p["overlap_in"], resid)]
                        for part, out_list, kd in ((keep, flags, kind_), (tolr, tol_items, KIND_TOLERANCE)):
                            if not part:
                                continue
                            base = _base(kd, f, prow, tol_in)
                            base["system"] = system
                            base["of_kind"] = kind_ if kd == KIND_TOLERANCE else None
                            fid = (_flag_id(KIND_TOLERANCE, kind_, *gid) if kd == KIND_TOLERANCE
                                   else _flag_id(kind_, *gid))
                            out_list.append(_numbered(
                                dict(base, flag_id=fid, pieces=part, counts=_counts(part, tol_in)),
                                part, resid))
                for e, info in off_here:
                    if e["plumbing_sheet"] == prow.get("plumbing_sheet") and id(info) not in seen_off:
                        seen_off.add(id(info))
                        incons.append(_inconsistency(
                            f, prow, e, info, [p for p, owner in reclass if owner is info], tol_in, at))
            # an off-line stack whose sheet drew no pipes here: still an inconsistency item
            for e, info in off_here:
                if id(info) not in seen_off:
                    seen_off.add(id(info))
                    incons.append(_inconsistency(
                        f, {"plumbing_sheet": e["plumbing_sheet"],
                            "plumbing_page_id": e["plumbing_page_id"]}, e, info, [], tol_in, at))
            near.sort(key=lambda s: (str(s["plumbing_sheet"]), str(s["tag_id"]), s["y"], s["x"]))
            keep = [s for s in near if not within_tolerance(s["overlap_in"], s["residual"])]
            tolr = [s for s in near if within_tolerance(s["overlap_in"], s["residual"])]
            for part, out_list, kd in ((keep, flags, KIND_STACK), (tolr, tol_items, KIND_TOLERANCE)):
                if not part:
                    continue
                prs = {s["plumbing_sheet"] for s in part}
                tolerance = kd == KIND_TOLERANCE
                base = {"record_type": "clash_within_tolerance" if tolerance else "clash_flag",
                        "emit_version": EMIT_VERSION,
                        "label": TOLERANCE_LABEL if tolerance else FLAG_LABEL,
                        "kind": kd, "of_kind": KIND_STACK if tolerance else None,
                        "track": f["track"], "level": f["level"], "a_sheet": f["a_sheet"],
                        "frame": {k: f[k] for k in ("label", "element", "tag", "polygon_a", "s_sheet",
                                                    "registration", "schedule", "hold_down_zones",
                                                    "hold_down_note")},
                        "plumbing": {"sheet_number": ", ".join(sorted(prs))},
                        "registration_margins": {
                            "s_to_a": (f.get("registration") or {}).get("margin"),
                            "p_to_a": {s["plumbing_sheet"]: (s["p_to_a"] or {}).get("margin")
                                       for s in sorted(part, key=lambda s: str(s["plumbing_sheet"]))}},
                        "structure_note": f.get("structure_note"), "tolerance_in": tol_in}
                fid = _flag_id(KIND_STACK, f["track"], key[1], f["label"], *at)
                out_list.append(_numbered(
                    dict(base, flag_id=_flag_id(KIND_TOLERANCE, fid) if tolerance else fid,
                         stacks=part, counts={"stacks": len(part), "runs": 0, "risers": len(part)}), part, None))
    flags.sort(key=_flag_order)
    incons.sort(key=_flag_order)
    tol_items.sort(key=_flag_order)
    return {"flags": flags, "inconsistencies": incons, "within_tolerance": tol_items,
            "not_checked": not_checked, "skipped": skipped,
            "summary": summarize(flags, not_checked, skipped, incons, tol_items)}


def _inconsistency(f: dict, prow: dict, e: dict, info: dict, mine: Sequence[dict],
                   tol_in: float, at: Sequence[Any] = ()) -> dict:
    """Ruling 116's item: a drawing inconsistency, in place of a clash flag."""
    base = _base(KIND_INCONSISTENCY, f, prow, tol_in)
    base["record_type"] = "clash_inconsistency"
    rel, gap = circle_relation(info["agreed"]["x"], info["agreed"]["y"], info["agreed"]["r"],
                               f["polygon_a"])
    pieces = sorted(mine, key=lambda p: (p["system"], p["piece"], p["index"]))
    ag_overlap = round(inches(circle_penetration(info["agreed"]["x"], info["agreed"]["y"],
                                                 info["agreed"]["r"], f["polygon_a"])), 2)
    # the agreed position is what the other floors' sheets say; this sheet's own P->A is the best
    # stand-in for the residual of that reading, shown for information, never a verdict
    ag_resid = residual_for(_margin_view(e.get("p_to_a")), f.get("registration"))
    return dict(
        base, flag_id=_flag_id(KIND_INCONSISTENCY, f["track"], (f["a_sheet"] or {}).get("page_id"),
                               f["label"], e["plumbing_sheet"], e["tag_id"], *at),
        message=inconsistency_message(info),
        detail=(f"{info['tag_id']} sits {info['offset_in']:g} in from the position "
                f"{', '.join(info['agree_sheets'])} agree on"
                + (f"; also drawn at this position on {', '.join(info['repeated_on'])}"
                   if info["repeated_on"] else "")
                + ". Not reported as a clash (ruling 116): whether the pipe turns there or was drawn in the wrong place is not shown. "
                + (f"It is drawn there on {1 + len(info['repeated_on'])} floors: if the riser is meant to step, it runs through "
                   f"{f['label']} there. " if info["repeated_on"] else "")
                + f"At the agreed position the stack is "
                + (f"{round(inches(gap), 2)} in outside" if rel == "outside" else rel)
                + f" {f['label']}"),
        stack=e,
        agreed=dict(info["agreed"], relation=rel, distance_in=round(inches(gap), 2),
                    sheets=info["agree_sheets"], overlap_in=ag_overlap,
                    residual_in=None if ag_resid is None else ag_resid["residual_in"]),
        offset_in=info["offset_in"], same_position_on=info["repeated_on"],
        reclassified_pieces=pieces,
        counts={"reclassified_pieces": len(pieces),
                "straight": sum(1 for p in pieces if p["piece"] == "straight"),
                "curved": sum(1 for p in pieces if p["piece"] not in ("straight", "collar")),
                "collars": sum(1 for p in pieces if p["piece"] == "collar"),
                "in_hold_down_zone": sum(1 for p in pieces if p["hold_down_end"])})


#: pieces whose ends are within this (display pt) are one connected drawing; 0.5 pt is a third of
#: an inch, under any real gap between two pipes and over the rounding of a drawn joint
JOIN_PT = 0.5
#: a connected group of CURVED pieces no larger than this across is a riser's circle seen from above,
#: not a run of pipe (a stack circle is about 3 in across; 8 in leaves room for a fitting around it)
RISER_MAX_IN = 8.0


def components(pieces: Sequence[dict], join_pt: float = JOIN_PT) -> List[List[dict]]:
    """The pieces as connected drawings: two pieces are joined when any part of one lies within
    join_pt of the other (path to path). A riser circle drawn as eight arcs is ONE component."""
    n = len(pieces)
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    pts_ = [p["points"] for p in pieces]
    boxes = [(min(q[0] for q in ps), min(q[1] for q in ps), max(q[0] for q in ps), max(q[1] for q in ps))
             for ps in pts_]

    def touch(i, j):
        a, b = boxes[i], boxes[j]
        if a[0] > b[2] + join_pt or b[0] > a[2] + join_pt or a[1] > b[3] + join_pt or b[1] > a[3] + join_pt:
            return False
        for u, v in zip(pts_[i], pts_[i][1:] or pts_[i]):
            for x, y in zip(pts_[j], pts_[j][1:] or pts_[j]):
                if segs_intersect(u, v, x, y) or min(
                        point_seg_dist(u, x, y), point_seg_dist(v, x, y),
                        point_seg_dist(x, u, v), point_seg_dist(y, u, v)) <= join_pt:
                    return True
        return False
    for i in range(n):
        for j in range(i + 1, n):
            if find(i) != find(j) and touch(i, j):
                parent[find(i)] = find(j)
    groups: Dict[int, List[dict]] = defaultdict(list)
    for i in range(n):
        groups[find(i)].append(pieces[i])
    return list(groups.values())


def is_riser(comp: Sequence[dict], max_in: float = RISER_MAX_IN) -> bool:
    if len(comp) == 1 and comp[0]["piece"] == "upright":
        return True
    if any(p["piece"] != "curved" for p in comp):
        return False
    xs = [q[0] for p in comp for q in p["points"]]
    ys = [q[1] for p in comp for q in p["points"]]
    return inches(max(max(xs) - min(xs), max(ys) - min(ys))) <= max_in


def run_riser_counts(pieces: Sequence[dict]) -> Dict[str, int]:
    """{"runs", "risers"}: connected horizontal runs of pipe and riser circles among the pieces,
    beside the piece count (8 curved pieces round one riser are 1 riser, not 8 pipes)."""
    comps = [[p] for p in pieces if p["piece"] == "upright"] + components([p for p in pieces if p["piece"] != "upright"])
    risers = sum(1 for c in comps if is_riser(c))
    return {"runs": len(comps) - risers, "risers": risers}


def _counts(pieces: Sequence[dict], tol_in: float) -> dict:
    return {**run_riser_counts(pieces), "pieces": len(pieces),
            "straight": sum(1 for p in pieces if p["piece"] == "straight"),
            "curved": sum(1 for p in pieces if p["piece"] not in ("straight", "collar")),
            "collars": sum(1 for p in pieces if p["piece"] == "collar"),
            "in_hold_down_zone": sum(1 for p in pieces if p["hold_down_end"]),
            "touching_end_post": sum(1 for p in pieces if p["hold_down_in"] == 0)}


_LEVEL_ORDER = ("FLOOR_1", "FLOOR_2", "FLOOR_3", "FLOOR_4", "MEZZANINE", "ROOF", "BULKHEAD", "STAIR_BULKHEAD", "ELEVATOR_BULKHEAD")


_CONCRETE_KIND_ORDER = ("vertical_at_column", "vertical_in_concrete_wall", "vertical_through_beam",
                        "horizontal_pipe_in_concrete", "riser_sleeve_difference", "structure_difference")


def _level_rank(f: dict) -> int:
    lv = f.get("level")
    if f.get("concrete"):                      # FLOOR_5, FLOOR_6 ... in order, then the roof
        m = re.fullmatch(r"FLOOR_(\d+)", str(lv or ""))
        return int(m.group(1)) if m else (50 if lv == "ROOF" else 60 if lv == "BULKHEAD" else 99)
    return _LEVEL_ORDER.index(lv) if lv in _LEVEL_ORDER else 99


def _flag_order(f: dict):
    lv = f.get("level")
    k = f.get("of_kind") or f["kind"]
    kind_rank = ((KINDS + (KIND_INCONSISTENCY,)).index(k) if k in KINDS + (KIND_INCONSISTENCY,)
                 else 10 + _CONCRETE_KIND_ORDER.index(k))
    return (str(f.get("track")), _level_rank(f),
            str((f.get("frame") or {}).get("label")),
            kind_rank,
            str((f.get("plumbing") or {}).get("sheet_number")), str(f.get("system")))


def _count_by(keys) -> Dict[str, int]:
    out: Dict[str, int] = defaultdict(int)
    for k in keys:
        out[k] += 1
    return dict(out)


def summarize(flags: Sequence[dict], not_checked: Sequence[dict], skipped: Sequence[dict],
              inconsistencies: Sequence[dict] = (), within_tol: Sequence[dict] = ()) -> dict:
    """Counts per (track, level, kind), and how many flags are the SAME
    PLACE on another floor (one frame tag and system, repeated per level)
    against how many distinct places there are. Never a verdict."""
    per = defaultdict(int)
    places = defaultdict(set)
    for f in flags:
        per[f"{f['track']}|{f['level']}|{f['kind']}"] += 1
        place = (f["frame"].get("tag") or f["frame"].get("label"), f["kind"], f.get("system"))
        places[(f["track"], f["kind"])].add(place)
    by_kind = defaultdict(int)
    for f in flags:
        by_kind[f"{f['track']}|{f['kind']}"] += 1
    return {"flags": len(flags), "by_track_level_kind": dict(sorted(per.items())),
            "by_track_kind": dict(sorted(by_kind.items())),
            "distinct_places": {f"{t}|{k}": len(v) for (t, k), v in sorted(places.items())},
            "within_tolerance": len(within_tol),
            "within_tolerance_by_track_kind": dict(sorted(_count_by(
                (f"{t['track']}|{t['of_kind']}" for t in within_tol)).items())),
            "inconsistencies": len(inconsistencies),
            "reclassified_stacks": len(inconsistencies),
            "reclassified_pieces": sum(len(i.get("reclassified_pieces") or []) for i in inconsistencies),
            "not_checked": len(not_checked), "skipped": len(skipped), "label": FLAG_LABEL}


# ══════════════════════════════════════════════════════════════════════════
# 4. Review queue items and stored rows (DESIGNED, not written)
# ══════════════════════════════════════════════════════════════════════════

def margins_text(flag: dict) -> str:
    """Both pairs' registration margins (best / second peak; shown, never
    compared - ruling 63)."""
    m = flag.get("registration_margins") or {}
    p = m.get("p_to_a")
    p = ", ".join(f"{k} {v}" for k, v in p.items()) if isinstance(p, dict) else p
    return f"S->A {m.get('s_to_a')}, P->A {p}"


def describe(flag: dict) -> Dict[str, Any]:
    """from_clash's (a, b, where, detail, sheets) for one flag. `detail`
    starts with FLAG_LABEL: the queue item says what the flag is - a thing
    for an engineer to look at - and nothing more."""
    if flag.get("concrete"):
        from lib import plan_clash_concrete as X
        return X.describe_concrete(flag)
    fr = flag["frame"]
    a = fr["label"] + (" hold-down zone (end posts)" if flag["kind"] == KIND_HOLD_DOWN else "")
    where = f"{(flag.get('a_sheet') or {}).get('sheet_number')} {flag.get('level')} ({flag.get('track')})"
    if flag.get("typical_plan"):
        where = (f"{(flag.get('a_sheet') or {}).get('sheet_number')} {_K.level_words((str(flag.get('level')),))}, {flag['typical_plan']} "
                 f"({flag.get('track')})")
    c = flag.get("counts") or {}
    if flag["kind"] == KIND_STACK:
        ids = ", ".join(f"{s['tag_id'] or 'unread'} ({s['relation']}, {s['distance_in']} in)"
                        for s in flag["stacks"])
        b = f"{flag['plumbing']['sheet_number']} stacks"
        detail = f"{FLAG_LABEL}: {len(flag['stacks'])} stack(s) inside or within {flag['tolerance_in']:g} in: {ids}"
    else:
        b = f"{flag['plumbing']['sheet_number']} {flag.get('system')} pipe"
        detail = (f"{FLAG_LABEL}: {c.get('pieces')} drawn piece(s) "
                  f"({c.get('straight')} straight, {c.get('curved')} curved"
                  + (f", {c['collars']} fitting collar(s))" if c.get("collars") else ")")
                  + (" within " + f"{flag['tolerance_in']:g} in of the end posts"
                     if flag["kind"] == KIND_HOLD_DOWN else " inside the frame's footprint")
                  + (f"; {c.get('in_hold_down_zone')} of them in the hold-down zone"
                     if flag["kind"] == KIND_PIPE and c.get("in_hold_down_zone") else ""))
    if flag.get("structure_note"):
        detail += f"; {flag['structure_note']}"
    detail += "; margins " + margins_text(flag)
    sheets = [(fr.get("s_sheet") or {}).get("sheet_number"),
              (flag.get("a_sheet") or {}).get("sheet_number")]
    sheets += [s.strip() for s in str(flag["plumbing"].get("sheet_number") or "").split(",")]
    return {"a": a, "b": b, "where": where, "detail": detail, "sheets": [s for s in sheets if s]}


def review_items(flags: Iterable[dict], company_id: Any, project_id: Any, *,
                 now: datetime) -> List[Dict[str, Any]]:
    """One review_queue item per flag, through review_queue.from_clash (#911's
    shape). Built, NOT enqueued: Roy reviews the flag images first."""
    from lib import review_queue
    out = []
    for f in flags:
        doc = review_queue.from_clash(company_id, project_id, now=now, **describe(f))
        if doc:
            out.append(doc)
    return out


def rows_for_store(result: Dict[str, Any], *, project_id: str,
                   company_id: Optional[str]) -> List[dict]:
    """The stored shape (collection COLLECTION): one document per flag and
    one per not-checked entry, {project_id, company_id, ...}. DESIGNED, NOT
    WRITTEN - nothing calls it; a pass that stores these waits for the
    operator's review of the flag images (his pattern for T3's rows)."""
    return [dict(r, project_id=str(project_id), company_id=company_id)
            for r in (list(result.get("flags") or []) + list(result.get("inconsistencies") or [])
                  + list(result.get("within_tolerance") or [])
                  + list(result.get("not_checked") or [])
                  + list(result.get("coverage") or [])
                  + list(result.get("floors") or [])
                  + [dict(x, record_type="clash_sleeve_sheet") for x in result.get("sleeve_sheets") or []]
                  + [dict(x, record_type="clash_plan_difference") for x in [*(result.get("part_differences") or []), *(result.get("plan_differences") or [])]]
                  + list(result.get("more") or []))]


SIGMA_K = 3.0
SIGMA_RULE = "3 x sqrt(rms_in(P->A)^2 + rms_in(S->A)^2)"


def sigma_bound(residual: Optional[dict], k: float = SIGMA_K) -> Optional[float]:
    """The statistical bound on an entry's registration error: k sigma of the two registrations'
    rms residuals, independent, in quadrature (Roy, 2026-10-30: about 1.1 in on SW 1). None when
    either rms is not on the entry."""
    if not residual:
        return None
    pr, sr = residual.get("p_to_a_rms_in"), residual.get("s_to_a_rms_in")
    if pr is None or sr is None:
        return None
    return round(k * math.hypot(float(pr), float(sr)), 3)


def sensitivity(result: Dict[str, Any], k: float = SIGMA_K) -> Dict[str, Any]:
    """A SENSITIVITY LINE ONLY (Roy 2026-10-30, 2026-12-14): how many flags would remain if the
    tolerance were k sigma of the registration residual instead of the worst anchor. The ruling
    stays the worst case; nothing here moves an item. Entries (a drawn piece, a stack) are the
    unit that moves; an item is a flag while it keeps one. An entry whose rms is not on the row
    keeps the status it has."""
    def key(it):
        return (it.get("track"), it.get("level"), (it.get("frame") or {}).get("label"),
                it.get("of_kind") or it["kind"], (it.get("plumbing") or {}).get("sheet_number"),
                it.get("system"))
    groups: Dict[Tuple, Dict[str, int]] = {}
    ent = {"flag_entries": 0, "tolerance_entries": 0, "flag_to_tolerance": 0, "tolerance_to_flag": 0,
           "no_rms": 0}
    for lst, was_flag in (("flags", True), ("within_tolerance", False)):
        for it in result.get(lst) or []:
            g = groups.setdefault(key(it), {"now": 0, "at_k": 0})
            for e in (it.get("pieces") or it.get("stacks") or []):
                ent["flag_entries" if was_flag else "tolerance_entries"] += 1
                b = sigma_bound(e.get("residual", it.get("residual")), k)
                is_flag = was_flag if b is None else e["overlap_in"] >= b
                if b is None:
                    ent["no_rms"] += 1
                g["now"] += was_flag
                g["at_k"] += is_flag
                ent["flag_to_tolerance"] += was_flag and not is_flag
                ent["tolerance_to_flag"] += (not was_flag) and is_flag
    items_now = sum(1 for g in groups.values() if g["now"])
    items_k = sum(1 for g in groups.values() if g["at_k"])
    flips = sum(1 for g in groups.values() if g["at_k"] and not g["now"])
    entries_k = ent["flag_entries"] - ent["flag_to_tolerance"] + ent["tolerance_to_flag"]
    return {"rule": SIGMA_RULE, "k": k, "ruling": "worst case: max_in(P->A) + max_in(S->A); this line moves nothing",
            "flag_items_worst_case": items_now, "flag_items_at_k_sigma": items_k,
            "tolerance_items_that_would_flip_to_flags": flips,
            "flag_entries_worst_case": ent["flag_entries"], "flag_entries_at_k_sigma": entries_k,
            "tolerance_entries_that_would_flip_to_flags": ent["tolerance_to_flag"],
            "flag_entries_that_would_become_tolerance": ent["flag_to_tolerance"],
            "entries_without_rms": ent["no_rms"],
            "text": (f"At {k:g}-sigma of the registration residual ({SIGMA_RULE}) instead of the worst "
                     f"anchor, {items_k} of the places would stay flags ({items_now} now) and "
                     f"{flips} within-tolerance items would flip to flags; by drawn piece or stack, "
                     f"{entries_k} stay flags ({ent['flag_entries']} now), "
                     f"{ent['tolerance_to_flag']} of {ent['tolerance_entries']} within-tolerance entries "
                     f"flip. The ruling stays the worst case; nothing is dropped.")}


# ══════════════════════════════════════════════════════════════════════════
# 5. WHICH SHEETS BELONG TOGETHER: the pair gate (lane CLASH, 2026-12-14)
# ══════════════════════════════════════════════════════════════════════════
#
# follow_ups/STWINDOW/DIAG_REPORT.md: the registration rule "confirmed" 28 of 30
# deliberately WRONG structure-to-architecture sheet pairs on 588 (Wilson 95%
# [0.79, 0.98]). What registers is the sheet frame and title block, which every
# floor of a set shares, so a registration that passes is NOT evidence that two
# sheets are the same floor. plan_structural.pair_by_level and
# plan_stacks.pair_by_title_level already pair by printed title level and refuse
# a contradicting number; this gate makes clash say so for itself, from the rows
# it is handed, instead of trusting that they were paired that way:
#
#   * the S sheet, the A sheet and (for a P row) the P sheet must each PRINT
#     one level in their title, and it must be the same level. The P sheet's
#     title is not on its rows, so the caller hands in the track's index
#     `pages` (page_id -> sheet_title); a P sheet the index does not know
#     cannot be shown to belong and is refused
#   * neither sheet's number may contradict its printed title (_contradicts):
#     sheets climb the building as their numbers climb, in both trades alike.
#     Gaps, typical plans, alternates and mezzanines contradict nothing
#   * the registration must carry the confidence floors the shared rule sets
#     (plan_registration_confidence: anchor fraction and margin), RE-READ here
#     from the row, failing closed on a stored row that lacks the corner counts
#     (a pass from before the floors: "run the pass again")
#   * an S pair must also pass its own independent check, the wall check
#     (plan_structural.wall_check: the walls stand on the architect's walls and
#     the runner-up peak does not do as well), or be placed by the floor next
#     to it; a P pair's position must be proven by a second reading of the two
#     drawings (plan_align.confirm). Each result says which (position_basis)
#
# GRID-LINE LABELS were considered as a second independent check and are NOT
# used: a stacked building prints the same grid on every floor, so matching
# labels would confirm the building and still not the floor (the same reason
# registration cannot). Floor identity is the printed title, nothing else.
#
# A pair that fails any part is REFUSED BY NAME (one not_checked entry per pair
# with the reason and the number of rows it held back): its rows never reach
# `check`, so a wrong pair makes neither a flag nor a "within tolerance" item.

# a plan sheet number: discipline letters, an optional separator (A-103, A103, A.103, A 103), series digit, two-digit number, optional .NN
from lib import plan_sheet_kind as _K  # noqa: E402  (the one sheet-role module)
_PLAN_SHEET = _K.PLAN_NUMBER
def _floors_problem(rg: Optional[dict]) -> Optional[str]:
    """Why a stored registration view does not meet the shared confidence floors; None when it does.
    Re-reads plan_registration_confidence.confidence on the row's own numbers (never a copy of its
    thresholds); an unmeasurable fraction or margin fails closed."""
    from lib import plan_registration_confidence as conf
    if not rg:
        return "no registration stored on the row"
    if rg.get("usable") is not True:
        said = rg.get("refused") or rg.get("why_not") or rg.get("verdict") or ""
        said = "; ".join(map(str, said)) if isinstance(said, (list, tuple)) else str(said)
        return ("the registration is not usable: " + (said if said not in ("", "usable", "not registered") else
                "the shared offset rule (plan_sheet.register_offset) refused it: no single confident "
                "best peak, or under the anchor-fraction / margin floors"))
    c = conf.confidence(rg, rg.get("corners_arch") or 0, rg.get("corners_other") or 0)
    if not c["confident"] and not (rg.get("confirmed_by") == "walls" and (c["fraction_ok"] or c["margin_ok"]) and _walls_far_ahead(rg)):
        return ("the registration does not meet the confidence floors: " + "; ".join(c["reasons"])
                + " (a row stored before the floors carries no corner counts: run the pass again)")
    # a pipe compared with concrete is "checked" only where a second, independent reading proves the sheet's position
    # (a structural sheet's is its wall check, judged by _wall_problem)
    from lib.plan_align import not_proven
    return not_proven(rg)


def _walls_far_ahead(rg: dict) -> bool:
    """The walls' own proof (plan_structural.walls_prove), read again from the numbers on the row."""
    from lib import plan_structural as S
    best, second, m = rg.get("walls_here"), rg.get("walls_there"), rg.get("margin")
    return None not in (best, second, m) and m >= S.NEAR_MARGIN and (rg.get("anchor_fraction") or 0.0) >= S.NEAR_FRACTION and best >= S.WALLS_PROVE_SHARE and best >= S.WALLS_PROVE_RATIO * second


def _wall_problem(rg: Optional[dict]) -> Optional[str]:
    """The S pair's independent check, from the numbers its row stores."""
    from lib.plan_align import LOT, NEIGHBOUR, PROOF_NOT_RECORDED, SISTER
    rg = rg or {}
    best, second = rg.get("wall_share_best"), rg.get("wall_share_second")
    if rg.get("wall_check") is False:
        return "the wall check failed: the S walls do not choose this offset"
    if rg.get("wall_check") is True and rg.get("witness") == LOT:
        return None                                 # the walls gave the offset, the lot line confirms it
    if best is None or second is None:
        return "the wall check is not on the row (its independent check cannot be shown)"
    if rg.get("wall_check") is not True:
        return PROOF_NOT_RECORDED
    if not second < best and rg.get("witness") not in (NEIGHBOUR, SISTER):
        return (f"the wall check does not choose the offset: {best:.1%} of the S wall length on A walls "
                f"at it, {second:.1%} at the runner-up peak")
    return None


def _index_by_page(pages: Iterable[dict]) -> Dict[str, dict]:
    """{page id: page}; a page two tracks hold belongs to both (its track is None)."""
    out: Dict[str, dict] = {}
    for p in pages or []:
        k = str(p.get("page_id") or "")
        if k:
            out[k] = dict(p, track=None) if k in out and out[k].get("track") != p.get("track") else p
    return out


def _contradicts(idx: Dict[str, dict]) -> Callable[..., List[Optional[str]]]:
    """of(track, code, [(page id, number, title, A page id, A number, A title, the levels they meet on)]) -> per pair, why a sheet number
    contradicts a printed title (plan_sheet_kind.number_contradicts of either series, existing_beside, crossed_pairs), or None. ONE answer for
    steel and concrete, and the pairing's own. The series are read once a track: the architect's of the track, a trade's of the track or,
    where it has none (a borrowed set), of them all."""
    got: Dict[Any, Dict[str, str]] = {}

    def series(track, code):
        if (track, code) not in got:
            mine = [p for p in idx.values() if p.get("track") in (None, track) and _K.is_discipline(p, code)]
            mine = mine or [p for p in idx.values() if _K.is_discipline(p, code)]
            if code == "A":
                mine = _K.whole_plans(mine, "A")
            building = [p for p in idx.values() if p.get("track") in (None, track)]
            bad = {**_K.number_contradicts(mine, building), **({} if code == "A" else _K.existing_beside(mine))}
            got[(track, code)] = {str(p.get("page_id")): bad[id(p)] for p in mine if id(p) in bad}
        return got[(track, code)]

    def of(track, code, rows):
        crossed = _K.crossed_pairs([(n, t, an, at, on) for _i, n, t, _a, an, at, on in rows])
        return [f"{n} or {an} is not a numbered plan sheet: its place in the series cannot be read" if not (_K.plan_number(n) and _K.plan_number(an))
                else series(track, code).get(str(i)) or series(track, "A").get(str(a)) or x
                for (i, n, _t, a, an, _at, _on), x in zip(rows, crossed)]
    return of


def _plans_of(idx: Dict[str, dict]) -> Callable[[Any, dict], List[dict]]:
    """The architect's plans that may stand for a floor in one track and series, beside the plan `a`."""
    got: Dict[Any, List[dict]] = {}

    def of(track, a):
        at = _K.plan_number((a or {}).get("sheet_number"))
        k = (track, at[0] if at else None)
        if k not in got:
            mine = [p for p in idx.values() if p.get("track") in (None, track)]
            plans = _K.whole_plans(mine, "A", k[1])
            got[k] = _K.without_copies(plans, _K.number_contradicts(plans, mine))
        return got[k]
    return of


def meeting_levels(levels: Sequence[str], a_levels: Sequence[str], a: dict, plans: Callable[[], Sequence[dict]]) -> Tuple[Tuple[str, ...], Optional[str]]:
    """(the levels a trade's sheet and the plan `a` may be compared on, why none or not all of them): the floors both titles name, less
    those the plan does not stand for (levels_kept, asked only of a typical plan). One answer for steel and concrete."""
    on = _K.shared_levels(levels, a_levels)
    if on and _K.is_typical_levels(a_levels):
        return _K.levels_kept(on, a, plans())
    return on, None


def pair_gate(structure: Iterable[dict], plumbing: Iterable[dict], pages: Iterable[dict]) -> Dict[str, Any]:
    """{"structure", "plumbing", "refused", "basis"}: the rows whose pair is shown by printed
    level and title, the not_checked entries for the pairs that are not, and for each kept (track,
    A page id) the evidence. See the section comment."""
    idx = _index_by_page(pages)
    contradicts, plans_of = _contradicts(idx), _plans_of(idx)

    def gate_level(title):
        """The levels of one printed title for a PAIR: one level, a compound plan's named levels, or a typical plan's floors."""
        return _K.floors_of(title) or None

    def _why(title):
        w = _K.floors_why(title)
        return f": {w}" if w else ""

    def lvtext(lv):
        return ", ".join(lv)

    def _gw(ref, title):
        n = (ref or {}).get("sheet_number")
        return _K.not_whole_why(n, title) or _K.other_purpose_why(n, title)
    structure, plumbing = list(structure), list(plumbing)
    refused: List[dict] = []

    def title_of(ref: Optional[dict]) -> Optional[str]:
        ref = ref or {}
        t = ref.get("sheet_title")
        if t is None:
            t = (idx.get(str(ref.get("page_id"))) or {}).get("sheet_title")
        return t

    # ── S pairs: one decision per (track, S page, A page) ──────────────────
    spairs: Dict[Tuple, dict] = {}
    for r in structure:
        if r.get("element") not in FRAME_ELEMENTS and r.get("element") not in ("hold_down", "beam", "header", "post", "bearing_wall"):
            continue
        s, a = r.get("s_sheet") or {}, r.get("a_sheet") or {}
        k = (r.get("track"), str(s.get("page_id")), str(a.get("page_id")))
        d = spairs.setdefault(k, {"rows": [], "s": s, "a": a, "reg": r.get("registration"),
                                  "row_level": r.get("level")})
        d["rows"].append(r)
    for k, d in spairs.items():
        s, a = d["s"], d["a"]
        sl, al = gate_level(title_of(s)), gate_level(title_of(a))
        why, on, less, several = None, (), None, False
        if sl is None:
            why = _K.not_plain_floor(s.get('sheet_number'), title_of(s))
        elif al is None:
            why = _K.not_plain_floor(a.get('sheet_number'), title_of(a))
        elif _gw(a, title_of(a)) or _gw(s, title_of(s)):
            why = _gw(a, title_of(a)) or _gw(s, title_of(s))
        else:
            on, less = meeting_levels(sl, al, a, lambda: plans_of(k[0], a))
            several = _K.is_typical_levels(sl) or _K.is_typical_levels(al)
            why = less if less and not on else None
        if why is None and sl and al and not on and not less:
            why = (f"{s.get('sheet_number')} prints {lvtext(sl)} ({title_of(s)!r}) and {a.get('sheet_number')} "
                   f"prints {lvtext(al)} ({title_of(a)!r}): not the same floor, whatever the registration says")
        elif why is None and not several and d["row_level"] not in (None, lvtext(sl), *sl):
            why = f"the row says {d['row_level']} but both titles print {lvtext(sl)}"
        d.update(level=lvtext(on or sl) if sl else None, why=why, sl=sl, al=al, on=on, less=less, several=several)
    for track in {k[0] for k in spairs}:
        ok = [(k, d) for k, d in spairs.items() if k[0] == track and d["why"] is None]
        for (k, d), w in zip(ok, contradicts(track, "S", [(k[1], d["s"].get("sheet_number"), title_of(d["s"]), k[2], d["a"].get("sheet_number"),
                                                           title_of(d["a"]), d["on"]) for k, d in ok])):
            d["why"] = w
    for k, d in spairs.items():
        if d["why"] is None:
            d["why"] = _floors_problem(d["reg"]) or _wall_problem(d["reg"])
        if d["why"]:
            refused.append(_not_checked(
                "structure pair", f"{d['s'].get('sheet_number')} on {d['a'].get('sheet_number')}", k[0],
                d.get("level"), _sheet(d["a"]), "the pair is not shown to be one floor: " + d["why"],
                rows_held_back=len(d["rows"]), basis="refused"))
    bad_s = {k for k, d in spairs.items() if d["why"]}
    off_level = _rows_off_the_plan(spairs, bad_s, refused, "structure", lambda d: f"{d['s'].get('sheet_number')} on {d['a'].get('sheet_number')}")
    keep_s = [r for r in structure
              if (r.get("track"), str((r.get("s_sheet") or {}).get("page_id")),
                  str((r.get("a_sheet") or {}).get("page_id"))) not in bad_s and id(r) not in off_level]

    # ── P pairs: one decision per (track, P page, A page) ──────────────────
    ppairs: Dict[Tuple, dict] = {}
    for r in plumbing:
        if r.get("record_type") not in ("pipe_segments", "stack") or r.get("level") == BELOW_SLAB_LEVEL:
            continue
        placed = (r.get("segments") is not None or r.get("curves") is not None
                  if r["record_type"] == "pipe_segments" else bool(r.get("footprint_arch")))
        if not placed:
            continue                       # already not checked by `check`, with its own reason
        a = r.get("a_sheet") or {}
        k = (r.get("track"), str(r.get("plumbing_page_id")), str(a.get("page_id") or r.get("arch_page_id")))
        d = ppairs.setdefault(k, {"rows": [], "a": a, "p_sheet": r.get("plumbing_sheet"), "reg": None})
        d["rows"].append(r)
        if d["reg"] is None:
            d["reg"] = r.get("registration")
    for k, d in ppairs.items():
        a = d["a"]
        pp = idx.get(k[1]) or {}
        ptitle = pp.get("sheet_title")
        pl, al = gate_level(ptitle), gate_level(title_of(a))
        why, on, less, several = None, (), None, False
        if not pp:
            why = f"{d['p_sheet']} is not in the track's index: its printed title cannot be read"
        elif pl is None:
            why = _K.not_plain_floor(d['p_sheet'], ptitle)
        elif al is None:
            why = _K.not_plain_floor(a.get('sheet_number'), title_of(a))
        elif _gw(a, title_of(a)) or _gw({"sheet_number": d["p_sheet"]}, ptitle):
            why = _gw(a, title_of(a)) or _gw({"sheet_number": d["p_sheet"]}, ptitle)
        else:
            on, less = meeting_levels(pl, al, a, lambda: plans_of(k[0], a))
            several = _K.is_typical_levels(pl) or _K.is_typical_levels(al)
            why = less if less and not on else None
        if why is None and pl and al and not on and not less:
            why = (f"{d['p_sheet']} prints {lvtext(pl)} ({ptitle!r}) and {a.get('sheet_number')} prints {lvtext(al)} "
                   f"({title_of(a)!r}): not the same floor, whatever the registration says")
        d.update(level=lvtext(on or pl) if pl else None, why=why, p_title=ptitle, pl=pl, al=al, on=on, less=less, several=several)
    for track in {k[0] for k in ppairs}:
        ok = [(k, d) for k, d in ppairs.items() if k[0] == track and d["why"] is None]
        for (k, d), w in zip(ok, contradicts(track, "P", [(k[1], d["p_sheet"], d["p_title"], k[2], d["a"].get("sheet_number"), title_of(d["a"]), d["on"])
                                                          for k, d in ok])):
            d["why"] = w
    for k, d in ppairs.items():
        if d["why"] is None:
            d["why"] = _floors_problem(d["reg"])
        if d["why"]:
            refused.append(_not_checked(
                "plumbing pair", f"{d['p_sheet']} on {d['a'].get('sheet_number')}", k[0], d.get("level"),
                _sheet(d["a"]), "the pair is not shown to be one floor: " + d["why"],
                rows_held_back=len(d["rows"]), plumbing_sheet=d["p_sheet"], basis="refused"))
    bad_p = {k for k, d in ppairs.items() if d["why"]}
    off_level_p = _rows_off_the_plan(ppairs, bad_p, refused, "plumbing", lambda d: f"{d['p_sheet']} on {d['a'].get('sheet_number')}",
                                     rows_key=lambda r: (r.get("track"), str(r.get("plumbing_page_id")),
                                                         str((r.get("a_sheet") or {}).get("page_id") or r.get("arch_page_id"))))
    keep_p = []
    for r in plumbing:
        a = r.get("a_sheet") or {}
        k = (r.get("track"), str(r.get("plumbing_page_id")), str(a.get("page_id") or r.get("arch_page_id")))
        if k not in bad_p and id(r) not in off_level_p:
            keep_p.append(with_floors(r, ppairs.get(k)))
    basis: Dict[Tuple, dict] = {}
    typical: Dict[Tuple, str] = {}
    for k, d in spairs.items():
        if not d["why"]:
            for key in basis_keys(k, d["on"], d["al"]):
                b = basis.setdefault(key, {"level": d["level"] if len(key) == 2 else key[2], "a": f"{d['a'].get('sheet_number')} "
                                     f"{title_of(d['a'])!r}", "p": []})
                b["s"] = f"{d['s'].get('sheet_number')} {title_of(d['s'])!r}"
                b["s_basis"] = position_basis(d["reg"])
                b.setdefault("said", []).append(lies_on(d["s"].get("sheet_number"), d["a"], d["reg"]))
                cw = _K.compared_with(d["s"].get("sheet_number"), d["sl"], d["a"].get("sheet_number"), d["al"])
                if cw:
                    b["compared_with"] = cw
            if _K.is_typical_levels(d["al"]):
                typical[(k[0], k[2])] = _K.typical_words(d["al"])
    for k, d in ppairs.items():
        if not d["why"]:
            for key in basis_keys(k, d["on"], d["al"]):
                b = basis.setdefault(key, {"level": d["level"] if len(key) == 2 else key[2], "a": f"{d['a'].get('sheet_number')} "
                                     f"{title_of(d['a'])!r}", "p": []})
                b["p"].append(f"{d['p_sheet']} {d['p_title']!r}")
                b["p_basis"] = position_basis(d["reg"])
                b.setdefault("said", []).append(lies_on(d["p_sheet"], d["a"], d["reg"]))
                cw = _K.compared_with(d["p_sheet"], d["pl"], d["a"].get("sheet_number"), d["al"])
                if cw:
                    b["compared_with"] = cw
    return {"structure": keep_s, "plumbing": keep_p, "refused": refused, "basis": basis, "typical": typical}


def basis_keys(pair: Tuple, on: Sequence[str], a_levels: Sequence[str]) -> List[Tuple]:
    """Where a pair's evidence is kept: under (track, plan), or under (track, plan, level) for each floor when the pair is for some of the
    plan's floors only: S-105 on the plan of floors 4 to 6 is floor 5's evidence, not floor 4's."""
    if _K.is_typical_levels(a_levels) and set(on) != set(a_levels):
        return [(pair[0], pair[2], lv) for lv in on]
    return [(pair[0], pair[2])]


def basis_of(basis: Dict[Tuple, dict], track: Any, page_id: Any, level: Any) -> Optional[dict]:
    """The evidence of one floor on one plan: what is kept for the plan and what is kept for the floor."""
    whole, own = basis.get((track, page_id)), basis.get((track, page_id, level))
    if not whole or not own:
        return own or whole
    return {**whole, **own, **{k: list(whole.get(k) or []) + list(own.get(k) or []) for k in ("p", "said") if whole.get(k) or own.get(k)}}


def lies_on(sheet: Any, a_sheet: dict, registration: Optional[dict]) -> List[str]:
    """[the sheet, what its place on the architect's plan rests on], for the reader: what the list says elsewhere (parts, columns, walls that
    could not be checked by themselves) is left out."""
    rg = registration or {}
    listed = {*((rg.get("structure_told") or {}).get("says") or ()), *(f"the structure has {g['name']} {wall_words(g)}" for g in rg.get("walls_apart") or ())}
    said = [r for r in rg.get("remarks") or () if r not in listed]
    number = lambda v: re.sub(r"\.00$", "", str(v or "a sheet"))                                                        # noqa: E731
    return [str(sheet or ""), f"{number(sheet)} on {number(a_sheet.get('sheet_number'))}: {position_words(rg)}" + "".join(f"; {r}" for r in said)]


def basis_words(basis: Any, sheets: Sequence[Any] = ()) -> str:
    """What an item rests on, as sentences: the floor, and for each of its own sheets how its place on the plan is known. (A row stored before
    this was kept has its two halves.)"""
    if not isinstance(basis, dict):
        return str(basis or "")
    mine = {str(s) for s in sheets}
    said = [w for s, w in basis.get("said") or () if not mine or s in mine] or [w for _s, w in basis.get("said") or ()]
    if not said:
        said = [f"{' and '.join(who)}: {basis[k]}" for who, k in (([basis.get("s") or "the structure"], "s_basis"), (basis.get("p") or ["the plumbing"], "p_basis"))
                if basis.get(k)]
        return ". ".join(w[:1].upper() + w[1:] for w in said) + ("." if said else "")
    return ". ".join(["The floor is the one the printed titles name", *([str(basis["compared_with"])] if basis.get("compared_with") else []),
                      *(w[:1].upper() + w[1:] for w in dict.fromkeys(said))]) + "."


def with_floors(row: dict, pair: Optional[dict]) -> dict:
    """The row with the floors it is compared on, when one of its two sheets draws several; else the row itself."""
    if not pair or not pair.get("several") or not pair.get("on"):
        return row
    own = {_norm_level(f) for f in row.get("floors") or pair["on"]}
    return dict(row, floors=[lv for lv in pair["on"] if _norm_level(lv) in own])


def _norm_level(x: Any) -> str:
    x = str(x).strip().upper()
    return "FLOOR_" + x if x.isdigit() else x


def _rows_off_the_plan(pairs: Dict[Tuple, dict], bad: set, refused: List[dict], what: str, label, rows_key=None) -> set:
    """THE LEVEL OF EVERY ROW, not the first: a row labelled for a level the paired A plan does not show ("BULKHEAD" on a plan titled
    ROOF) is not compared; each such (pair, level) is one not_checked entry with the reason and its row count. ids of the held rows."""
    off: set = set()
    for k, d in pairs.items():
        if k in bad or d.get("why"):
            continue
        shown = {_norm_level(x) for x in ((d.get("on") if d.get("several") else d.get("al")) or ())}
        if not shown:
            continue
        by_level: Dict[str, List[dict]] = defaultdict(list)
        for r in d["rows"]:
            lv = r.get("level")
            if d.get("several") and r.get("floors") and lv in (None, "") and not shown & {_norm_level(f) for f in r["floors"]}:
                lv = str(r["floors"][0])
            if lv in (None, "", BELOW_SLAB_LEVEL) or _norm_level(lv) in shown:
                continue
            by_level[_norm_level(lv)].append(r)
        for lv, rows_ in by_level.items():
            off.update(id(r) for r in rows_)
            a = d["a"]
            refused.append(_not_checked(
                f"{what} pair", label(d), k[0], lv, _sheet(a),
                f"the pair is not shown to be one floor: its rows are labelled {lv.lower()}, which "
                + (f"{label(d)} is not compared on" + (f" ({d['less']})" if d.get("less") else "") if d.get("several") and lv in map(_norm_level, d.get("al") or ())
                   else f"{a.get('sheet_number')} ({a.get('sheet_title')!r}) does not show") + ": not compared",
                rows_held_back=len(rows_), basis="refused", **({"plumbing_sheet": d.get("p_sheet")} if what == "plumbing" else {})))
    return off


def check_gated(structure: Iterable[dict], plumbing: Iterable[dict], pages: Iterable[dict], *,
                tol_in: float = TOL_IN, sleeves: Iterable[dict] = (), scales: Optional[Dict[str, float]] = None,
                sleeve_sheets: Iterable[dict] = (), redraw: Iterable[dict] = (),
                facts: Optional[Dict[str, Any]] = None, pair_refusals: Iterable[dict] = (),
                skips: Iterable[dict] = (), page_tracks: Optional[Dict[str, Any]] = None,
                openings: Optional[Dict[str, List[dict]]] = None) -> Dict[str, Any]:
    """THE ENTRY POINT THE ROUTE AND THE PASS USE. `pair_refusals` are the structure pairing's own refusals
    ([{"track", "sheet", "reason"}], run_track's summary "refused"): every one reaches not_checked with its reason, never dropped.

    A project with no concrete structure row and no sleeve row goes through `_check_gated_steel`, which is exactly
    what this function was before concrete: the stored rows of a steel project do not change.

    Otherwise the concrete rows (`attrs.material` == "concrete") and the sleeve rows go through
    lib.plan_clash_concrete, the rest through the steel path, and the two lists are merged. `scales` is {A page id:
    paper points per real inch} for every plan the concrete rules measure on (a 3/16" plan is not the 1/4"
    default); `sleeve_sheets` are plan_sleeves' sheet rows (what each sheet read, or why not); `redraw` the structure
    redrawn on the sleeve sheets, used only on a plan no structural sheet is placed on; `openings` the architect's doors, openings
    and windows by page (plan_parts.openings_drawn): a wall of his with one in it is not missing there."""
    from lib import plan_clash_parts as PT
    structure, plumbing, pages, skips = PT.with_openings(structure, openings or {}), list(plumbing), list(pages), list(skips or ())
    sleeves, sleeve_sheets, pair_refusals = list(sleeves or []), list(sleeve_sheets or []), list(pair_refusals or ())
    # a part of a sheet that stands elsewhere on the plan is not compared as if it stood right: it is one difference between the plans
    plumbing, sleeves, redraw, apart = PT.hold_apart(of_their_files(plumbing, pages), sleeves, redraw)
    res = _check_gated_core(structure, plumbing, pages, tol_in=tol_in, sleeves=sleeves, scales=scales, sleeve_sheets=sleeve_sheets,
                            redraw=redraw, facts=facts, skips=skips)
    under = underground_sheets(plumbing)
    if under:
        res["underground"] = under
    PT.say_beside(res["flags"] + res["within_tolerance"], plumbing + sleeves, structure)
    apart = apart + PT.walls_apart(structure)
    if apart:
        res["part_differences"] = apart
        res["summary"]["part_differences"] = len(apart)
    res["limits"] = list(res.get("limits") or []) + plans_set_aside(pages) + PT.not_held(plumbing + sleeves) + PT.structure_not_held(structure) + no_pipes_there(structure, plumbing + sleeves)
    extra = [_not_checked("structure pair", str(r.get("sheet") or "a structural sheet"), r.get("track"), None, None,
                          "the structural sheet is not paired with an architect plan: " + str(r.get("reason")), basis="refused")
             for r in pair_refusals or ()]
    if extra:
        res["not_checked"] = list(res["not_checked"]) + extra
        res["summary"]["not_checked"] = len(res["not_checked"])
        res["summary"]["pairs_refused"] = res["summary"].get("pairs_refused", 0) + len(extra)
    if not (structure or plumbing or sleeves or sleeve_sheets or skips):
        return res                                  # nothing at all to check: no floor to name
    from lib import plan_clash_floors as F
    res["floors"] = F.floor_statuses(structure=structure, plumbing=plumbing, sleeves=sleeves, sleeve_sheets=sleeve_sheets,
                                     pages=pages, coverage=res.get("coverage") or [], not_checked=res.get("not_checked") or [],
                                     reads=skips, pair_refusals=pair_refusals, page_tracks=page_tracks,
                                     inconsistencies=res.get("inconsistencies") or [])
    return res


def _both(a: Sequence[dict], b: Sequence[dict]) -> List[dict]:
    have = {id(r) for r in a}
    return list(a) + [r for r in b if id(r) not in have]


def no_pipes_there(structure: Iterable[dict], plumbing: Iterable[dict]) -> List[dict]:
    """One line a track, with the limits: the framing sheets that lie on a plan no plumbing sheet lies on."""
    piped = {(r.get("track"), _a_page_id(r)) for r in plumbing}
    by: Dict[Any, Dict[str, str]] = defaultdict(dict)
    for r in structure:
        if r.get("s_sheet") and r.get("a_sheet") and (r.get("track"), _a_page_id(r)) not in piped:
            by[r.get("track")][str(r["s_sheet"].get("sheet_number"))] = str(r["a_sheet"].get("sheet_number"))
    return [{"what": "floors with no plumbing sheet", "track": t, "sheets": sorted(got),
             "why": "No plumbing sheet lies on the floor of " + ", ".join(f"{s} ({a})" for s, a in sorted(got.items())) + ": nothing was compared there."}
            for t, got in sorted(by.items(), key=lambda kv: str(kv[0]))]


def plans_set_aside(pages: Iterable[dict]) -> List[dict]:
    """One line a track, with the limits: the architect's plans of a floor (an alternate, a power plan, the existing floor ...) that nothing
    is compared with because another plan stands for that floor, each by its number and title."""
    by: Dict[Any, List[dict]] = defaultdict(list)
    for p in pages:
        by[p.get("track")].append(p)
    out = []
    for track, ps in sorted(by.items(), key=lambda kv: str(kv[0])):
        got = _K.set_aside(ps)
        if got:
            out.append({"what": "plans set aside", "why": " ".join(g["why"] for g in got), "track": track, "sheets": [str(g["sheet"]) for g in got]})
    return out


def _check_gated_core(structure: Iterable[dict], plumbing: Iterable[dict], pages: Iterable[dict], *,
                      tol_in: float = TOL_IN, sleeves: Iterable[dict] = (), scales: Optional[Dict[str, float]] = None,
                      sleeve_sheets: Iterable[dict] = (), redraw: Iterable[dict] = (),
                      facts: Optional[Dict[str, Any]] = None, skips: Sequence[dict] = ()) -> Dict[str, Any]:
    from lib import plan_clash_concrete as X
    structure = list(structure)
    steel, conc = X.split_structure(structure)
    sleeves, redraw, sleeve_sheets = list(sleeves or []), list(redraw or []), list(sleeve_sheets or [])
    # a sleeve sheet (or its redraw of walls and columns) that shows only PART of its floor says nothing about the rest: its rows are
    # held back, each sheet named once in not_checked (an absent hole there must never read as "no sleeve" or "no wall here")
    held: Dict[Any, dict] = {}
    for name, rows_ in (("sleeve", sleeves), ("redraw", redraw)):
        keep_rows = []
        for r in rows_:
            ref = (r.get("sheet") if name == "sleeve" else r.get("s_sheet")) or {}
            if _K.coverage_of(ref.get("sheet_title")) == "partial":
                h = held.setdefault((r.get("track"), str(ref.get("page_id")), ref.get("sheet_title")), {"ref": ref, "r": r, "n": 0})
                h["n"] += 1
            else:
                keep_rows.append(r)
        if name == "sleeve":
            sleeves = keep_rows
        else:
            redraw = keep_rows
    held_nc = [_not_checked("sleeve sheet", h["ref"].get("sheet_title") or h["ref"].get("sheet_number") or "a sleeve sheet", k[0],
                            None, _sheet(h["r"].get("a_sheet")),
                            "the sleeve sheet shows only PART of its floor: not checked, no sleeve or redrawn wall from it is compared "
                            "(what it does not draw is not shown absent)", material="concrete", rows_held_back=h["n"])
               for k, h in held.items()]
    if held_nc:
        out = _check_gated_core(structure, plumbing, pages, tol_in=tol_in, sleeves=sleeves, scales=scales, sleeve_sheets=sleeve_sheets,
                          redraw=redraw, facts=facts, skips=skips)
        out["not_checked"] = list(out["not_checked"]) + held_nc
        out["summary"]["not_checked"] = len(out["not_checked"])
        return out
    if not conc and not sleeves and not redraw and not skips:
        return _check_gated_steel(structure, plumbing, pages, tol_in=tol_in)
    from lib.plan_clash_versions import one_drawing_a_floor
    sleeves, versions = one_drawing_a_floor(sleeves, scales)        # a floor's old and revised sleeve drawing: each hole once
    pages = list(pages)
    plumbing = list(plumbing)
    conc_keys = ({X._a_key(r) for r in conc} | {X._a_key(r) for r in sleeves} | {X._a_key(r) for r in redraw})
    plumb_conc = [r for r in plumbing if r.get("record_type") in ("pipe_segments", "stack")
                  and (r.get("track"), _a_page_id(r)) in conc_keys]
    # a pipe on a plan that ALSO has steel structure is checked against both: the plumbing inputs are not either/or, or adding a sleeve sheet
    # (or one concrete member) would silently drop the steel clashes that plan used to report
    steel_keys = {X._a_key(r) for r in steel}

    def for_steel(taken):
        """... and what lies in the ground under the lowest slab goes there whatever stands on its plan: that check names it as skipped."""
        mine = {id(r) for r in taken}
        return [r for r in plumbing if id(r) not in mine or (r.get("track"), _a_page_id(r)) in steel_keys or _below_slab_text(row=r)]
    plumb_steel = for_steel(plumb_conc)
    res = _check_gated_steel(steel, plumb_steel, pages, tol_in=tol_in)
    if skips:
        conc_keys |= {(p_.get("track"), str((p_.get("a_sheet") or {}).get("page_id"))) for p_ in skips}
        plumb_conc = [r for r in plumbing if r.get("record_type") in ("pipe_segments", "stack")
                      and (r.get("track"), _a_page_id(r)) in conc_keys]
        plumb_steel = for_steel(plumb_conc)
        res = _check_gated_steel(steel, plumb_steel, pages, tol_in=tol_in)
    marks_left = [dict(o, track=sr.get("track"), floor=str(sr.get("floor")), a_pid=str((sr.get("a_sheet") or {}).get("page_id")))
                  for sr in sleeve_sheets if sr.get("status") == "read" for o in sr.get("left_out") or [] if o.get("at_arch")]
    unread_kinds: Dict[Any, set] = {}
    for sr in sleeve_sheets:
        unread_kinds.setdefault(sr.get("track"), set()).update([None] if sr.get("status") != "read" else [o.get("system") for o in sr.get("left_out") or []])
    cx = X.check_concrete(conc, plumb_conc, sleeves, pages, scales=scales, redraw=redraw, facts=dict(facts or {}, holes_left_out=marks_left, hole_marks_unread=unread_kinds), skips=skips)
    # a plan of a steel or wood frame reaches the concrete rules only for a shape nobody could read: with no concrete and no hole on it there is no
    # concrete reading to report, and the frame's own reading is what the floor's line goes by
    members = ("columns", "shear_walls", "beams", "sleeves", "openings")
    cx["coverage"] = [c for c in cx["coverage"] if (c.get("track"), str((c.get("a_sheet") or {}).get("page_id"))) not in steel_keys
                      or any((c.get("counts") or {}).get(k) for k in members)]
    #: the rows whose sheets are shown to be one floor (never stored): what more_checks reads
    res["gated"] = {k: _both(res["gated"][k], cx["gate"][k]) for k in ("structure", "plumbing", "sleeves")}
    nc = list(res["not_checked"]) + list(cx["not_checked"])
    for sr in sleeve_sheets:
        if sr.get("status") != "read":
            nc.append(_not_checked(
                "sleeve sheet", (sr.get("sheet") or {}).get("sheet_title") or (sr.get("sheet") or {}).get("sheet_number")
                or "a sleeve sheet", sr.get("track"), X.level_name(sr["floor"]) if sr.get("floor") else None,
                _sheet(sr.get("a_sheet")), "the sleeve sheet is not read: " + str(sr.get("reason")), material="concrete"))
        if sr.get("status") == "read" and sr.get("background_not_used"):
            nc.append(_not_checked("sleeve background", (sr.get("sheet") or {}).get("sheet_title") or (sr.get("sheet") or {}).get("sheet_number") or "a sleeve sheet",
                                   sr.get("track"), X.level_name(sr["floor"]) if sr.get("floor") else None, _sheet(sr.get("a_sheet")), sr["background_not_used"], material="concrete"))
        if sr.get("status") == "read" and sr.get("left_out"):
            nc.append(_not_checked("sleeve symbols", X.left_out_label(sr, floors_words), sr.get("track"), X.level_name(sr["floor"]) if sr.get("floor") else None,
                                   _sheet(sr.get("a_sheet")), X.left_out_why(sr["left_out"]), material="concrete"))
    for v in versions:
        nc.append(_not_checked("sleeve versions", f"Which sleeve drawing of {floors_words([v['floor']])} is current", v["track"], None, _sheet(v["a_sheet"]), v["why"], material="concrete"))
    res["flags"] = sorted(res["flags"] + cx["flags"], key=_flag_order)
    res["within_tolerance"] = sorted(res["within_tolerance"] + cx["within_tolerance"], key=_flag_order)
    res["inconsistencies"] = sorted(res["inconsistencies"] + cx["differences"], key=_flag_order)
    res["not_checked"] = nc
    res["coverage"] = cx["coverage"]
    res["sleeve_sheets"] = sleeve_sheets
    res["summary"] = summarize(res["flags"], nc, res["skipped"], res["inconsistencies"], res["within_tolerance"])
    res["summary"]["reclassified_stacks"] = len(res["inconsistencies"]) - len(cx["differences"])
    res["summary"]["pairs_refused"] = sum(1 for n in nc if "pair" in str(n.get("what")) or n.get("what") == "sleeve sheet")
    res["summary"]["sensitivity"] = sensitivity(res)
    trs = sorted({str(f.get("track")) for f in res["flags"] + res["within_tolerance"]})
    if len(trs) > 1:                    # the screen shows one set at a time: its own sensitivity line, not the two sets' counts added
        res["summary"]["sensitivity_by_track"] = {
            t: sensitivity({"flags": [f for f in res["flags"] if str(f.get("track")) == t],
                            "within_tolerance": [f for f in res["within_tolerance"] if str(f.get("track")) == t]}) for t in trs}
    res["summary"]["concrete"] = {
        "flags": sum(1 for f in res["flags"] if f.get("concrete")),
        "within_tolerance": sum(1 for f in res["within_tolerance"] if f.get("concrete")),
        "differences": len(cx["differences"]),
        "floors_covered": len(cx["coverage"]),
        "sleeves_read": sum(1 for r in sleeves),
        "sleeve_sheets_read": sum(1 for r in sleeve_sheets if r.get("status") == "read"),
        "sleeve_sheets_refused": sum(1 for r in sleeve_sheets if r.get("status") != "read")}
    if cx.get("unread_sheets"):
        res["summary"]["unread_sheets"] = cx["unread_sheets"]
    # "Nothing was compared" (plan_empty) was worded from the steel frames and pipes alone. Where the concrete rules
    # compared something it is not true and would hide their items; where they compared nothing it stays, in words
    # that are true of a concrete set.
    compared_concrete = bool(cx["flags"] or cx["within_tolerance"] or cx["differences"]
                             or any(c.get("checked") for c in cx["coverage"]))
    if compared_concrete:
        res["nothing_compared"] = None
    elif res.get("nothing_compared") and (conc or skips):
        first = next((n for n in nc if n.get("material") == "concrete"), None)
        res["nothing_compared"] = ("Nothing was compared, so this is not a clean result. The concrete could not be checked"
                                   + (f": {first.get('reason')}." if first and first.get("reason") else "."))
    say_two_places([f for f in res["flags"] + res["within_tolerance"] if f.get("concrete")], plumb_conc, ruled=False)
    lim = list(res.get("limits") or limits_for(steel, pages)) if steel else []
    seen = {l["what"] for l in lim}
    res["limits"] = lim + [l for l in X.CONCRETE_LIMITS if l["what"] not in seen]
    return res


#: what the engineer draws standing on a floor that no pipe is compared with, and the words for it
NOT_COMPARED = {"wall": "wall", "bearing_wall": "bearing wall", "column": "column", "post": "post"}


#: a "wall" no longer than this and under this many times its thickness is a column by its shape, whatever layer it is drawn on
COLUMN_LONG_IN, COLUMN_RATIO = 36.0, 3.0


def _shape_of(element: str, poly: Sequence[Sequence[float]]) -> str:
    if element not in ("wall", "bearing_wall") or len(poly) < 3:
        return element
    a, b = max(zip(poly, list(poly[1:]) + [poly[0]]), key=lambda e: math.dist(*e))
    long_ = math.dist(a, b)
    u = ((b[0] - a[0]) / long_, (b[1] - a[1]) / long_) if long_ else (1.0, 0.0)
    across = [(p[0] - a[0]) * u[1] - (p[1] - a[1]) * u[0] for p in poly]
    along = [(p[0] - a[0]) * u[0] + (p[1] - a[1]) * u[1] for p in poly]
    long_, thick = sorted((max(along) - min(along), max(across) - min(across)), reverse=True)
    return "column" if inches(long_) <= COLUMN_LONG_IN and long_ < COLUMN_RATIO * thick else element


def members_not_compared(structure: Iterable[dict], plumbing: Iterable[dict]) -> List[dict]:
    """One not_checked entry per structural sheet on an architect's plan that pipes are placed on, for the walls and columns it draws
    beside the shear walls and braced frames: how many, and which stacks stand in one. A stack in a column is found by nobody if this
    list does not say that columns were not looked at."""
    stacks: Dict[Tuple, List[dict]] = defaultdict(list)
    piped = set()
    for r in plumbing:
        if r.get("level") != BELOW_SLAB_LEVEL and (r.get("footprint_arch") or r.get("segments") or r.get("curves")):
            piped.add((r.get("track"), _a_page_id(r)))
            if r.get("record_type") == "stack" and r.get("footprint_arch"):
                stacks[(r.get("track"), _a_page_id(r))].append(r)
    found: Dict[Tuple, dict] = {}
    for r in structure:
        key = (r.get("track"), _a_page_id(r))
        if r.get("element") not in NOT_COMPARED or not r.get("polygon_a") or _is_below(r) or key not in piped:
            continue
        d = found.setdefault((*key, str((r.get("s_sheet") or {}).get("page_id"))), {
            "row": r, "levels": [], "members": defaultdict(set), "inside": {}})
        if r.get("level") not in d["levels"]:
            d["levels"].append(r.get("level"))
        poly = [tuple(p) for p in r["polygon_a"]]
        el = _shape_of(r["element"], poly)
        d["members"][el].add(tuple(round(v, 1) for p in poly for v in p))
        for s in stacks.get(key, ()):
            c = s["footprint_arch"]
            if on_floor(s, r.get("level")) and circle_relation(c["x"], c["y"], c["r"], poly)[0] != "outside":
                d["inside"][(str(s.get("plumbing_sheet")), str(s.get("tag_id") or "an unread tag"), el)] = True
    out = []
    for (track, _a, _s), d in sorted(found.items(), key=lambda kv: tuple(map(str, kv[0]))):
        r = d["row"]
        many = lambda n, w: f"{n} {w}{'' if n == 1 else 's'}"
        what = " and ".join(many(len(v), NOT_COMPARED[k]) for k, v in sorted(d["members"].items()))
        inside = sorted(d["inside"])
        text = (f"{(r.get('s_sheet') or {}).get('sheet_number')} also draws {what} there, and no pipe is compared with them: "
                "only shear walls and braced frames are")
        if inside:
            text += ("; standing in one of them: " + ", ".join(f"{t} of {p} in a {NOT_COMPARED[e]}" for p, t, e in inside[:12])
                     + (f" and {len(inside) - 12} more" if len(inside) > 12 else ""))
        out.append(_not_checked("structure not compared", f"{what} of {(r.get('s_sheet') or {}).get('sheet_number')}", track,
                                d["levels"][0] if len(d["levels"]) == 1 else _K.level_words(d["levels"]), _sheet(r.get("a_sheet")), text,
                                stacks_inside=len(inside)))
    return out


def _check_gated_steel(structure: Iterable[dict], plumbing: Iterable[dict], pages: Iterable[dict], *,
                       tol_in: float = TOL_IN) -> Dict[str, Any]:
    """`pair_gate`, then `check` on what it kept: the steel path, unchanged. Every refused pair is a not_checked
    entry; every flag and tolerance item carries the evidence its pair rests on (`pair_basis`). `check` alone
    does not look at titles."""
    g = pair_gate(structure, plumbing, pages)
    res = check(g["structure"], g["plumbing"], tol_in=tol_in)
    res["not_checked"] = g["refused"] + res["not_checked"] + members_not_compared(g["structure"], g["plumbing"])
    for lst in ("flags", "within_tolerance", "inconsistencies"):
        for it in res[lst]:
            at = (it.get("track"), (it.get("a_sheet") or {}).get("page_id"))
            it["pair_basis"] = basis_of(g["basis"], *at, it.get("level"))
            if g["typical"].get(at):
                it["typical_plan"] = g["typical"][at]
    res["summary"] = summarize(res["flags"], res["not_checked"], res["skipped"], res["inconsistencies"],
                               res["within_tolerance"])
    res["summary"]["pairs_refused"] = len(g["refused"])
    res["summary"]["sensitivity"] = sensitivity(res)
    say_two_places(res["flags"] + res["within_tolerance"], g["plumbing"])
    res["summary"]["compared"] = {
        "frames": sum(1 for r in g["structure"] if r.get("element") in FRAME_ELEMENTS),
        "pipes": len(g["plumbing"])}
    res["nothing_compared"] = plan_empty.nothing_compared(res["summary"], pages)
    res["limits"] = limits_for(g["structure"], pages, roof_met=roof_compared(g["structure"], g["plumbing"], res))
    res["gated"] = {"structure": g["structure"], "plumbing": g["plumbing"], "sleeves": []}
    return res


# ══════════════════════════════════════════════════════════════════════════
# 6. THE LIST THE APP READS: stored rows -> the plan-clash route's JSON and workbook
# ══════════════════════════════════════════════════════════════════════════
#
# The pass (server._plan_glyph_pass) runs `check_gated` while the drawings are open, because the
# S->A residual (rms_in / max_in) is on the run's summary pairs and on no stored row, and stores
# `pass_rows`. The route READS those rows (`route_payload`); it opens no drawing and computes no
# geometry. Until a pass has stored them the answer is "not_ready" and says so.

#: the limits clash v1 keeps, always listed, whatever the project (Roy, 2026-12-14)
STANDING_LIMITS = [
    {"what": "the roof", "why": "roof stacks and pipes are placed on no plan where the "
     "roof plan could not be lined up, and a roof's walls are drawn below; nothing on the roof "
     "is checked, and no absence of a flag there means clear"},
    {"what": "sleeves through concrete", "why": "in a building of steel studs only its braced walls, "
     "posts, beams and bearing walls are compared; a pipe sleeve through a concrete wall or slab is not looked for"},
    {"what": "ducts through shear walls", "why": "mechanical duct runs are not read: only plumbing "
     "stacks and pipes are compared with the steel"},
    {"what": "anything with unproven height", "why": "this is a plan-view comparison: no pipe's or "
     "frame's height is proven from the drawings, so a pipe drawn through a wall in plan may pass above or "
     "below it. Every flag is for an engineer to look at, none is a finding"},
]

#: the same limit when the drawings do not show what the columns and walls are made of: no material is named
MATERIAL_UNKNOWN = ("the app could not tell from the drawings what the columns and walls are made of, so pipe sleeves through concrete "
                    "walls and floors were not looked for")


#: the first of them where a frame drawn at the roof was compared with pipes placed there
ROOF_CHECKED = {"what": "the roof", "why": "the roof is checked only where a frame and pipes are both placed on the roof plan, and what was found there is "
                "in this list; roof stacks and pipes on a plan that could not be lined up, and the roof's walls drawn below, are not checked, "
                "and no absence of a flag there means clear"}


def roof_compared(structure: Iterable[dict], plumbing: Iterable[dict], res: Dict[str, Any]) -> bool:
    """Whether a frame drawn at the roof met pipes placed there: the line on the roof never says that nothing there is checked beside a flag there."""
    roof = {(r.get("track"), _a_page_id(r)) for r in structure if r.get("element") in FRAME_ELEMENTS and _norm_level(r.get("level")) == "ROOF"}
    met = any((r.get("track"), _a_page_id(r)) in roof and on_floor(r, "ROOF") for r in plumbing if r.get("footprint_arch") or r.get("segments") or r.get("curves"))
    return met or any(_norm_level(i.get("level")) == "ROOF" for k in ("flags", "within_tolerance", "inconsistencies") for i in res.get(k) or ())


def limits_for(rows: Iterable[dict], pages: Iterable[dict] = (), *, roof_met: bool = False) -> List[dict]:
    """STANDING_LIMITS for these structure rows, the roof line naming THIS set's roof plumbing sheets when it has any. "A building of
    steel studs" is said only when the drawings show steel studs. `roof_met`: roof_compared."""
    from lib import plan_structural as T
    out = [dict(ROOF_CHECKED if roof_met and l["what"] == "the roof" else l) for l in STANDING_LIMITS]
    if T.material_of(rows) != T.STEEL_STUDS:
        out = [dict(l, why=MATERIAL_UNKNOWN) if l["what"] == "sleeves through concrete" else l for l in out]
    roof = sorted({str(p.get("sheet_number")).strip() for p in pages or []
                   if str(p.get("sheet_number") or "").strip().upper().startswith("P")
                   and "ROOF" in str(p.get("sheet_title") or "").upper()})
    for l in out if roof else ():
        if l["what"] == "the roof":
            l["why"] = l["why"].replace("roof stacks and pipes", f"roof stacks and pipes ({', '.join(roof)})", 1)
    return out


def not_run_limits(why: str) -> List[dict]:
    """What is said when there is no list: that nothing was compared, and never why a drawing that nobody tried was left out."""
    return [{"what": "Every drawing", "why": why, "line": f"Nothing was compared: {why}."}]


STATUS_FLAG, STATUS_WITHIN = "flag", "within_tolerance"
STATUS_DIFF = "plan_difference"
ROUTE_NOT_READY = ("no clash list is stored for this project: it is computed by the glyph pass, "
                   "which an administrator runs after the drawings are indexed")


def _status_of(it: dict) -> str:
    return STATUS_WITHIN if it.get("kind") == KIND_TOLERANCE else STATUS_FLAG


def item_view(it: dict) -> Dict[str, Any]:
    """The contract's item: {id, level, track, a, b, where, status, note}, plus the numbers behind it."""
    kind = it.get("of_kind") or it.get("kind")
    shown = dict(it, kind=kind)
    d = describe(shown)
    c = it.get("counts") or {}
    if _status_of(it) == STATUS_WITHIN and it.get("concrete"):
        why = sorted({e.get("tolerance_basis") for e in it.get("entries") or [] if e.get("tolerance_basis")})
        note = f"{TOLERANCE_LABEL}: " + "; ".join(why) + "; " + d["detail"].split(": ", 1)[-1]
    elif _status_of(it) == STATUS_WITHIN:
        note = (f"{TOLERANCE_LABEL}: overlap {it.get('overlap_in'):g} in is smaller than the registration "
                f"residual {it.get('residual_in'):g} in ({RESIDUAL_RULE}); {d['detail'].split(': ', 1)[-1]}")
    else:
        note = d["detail"]
    if c.get("runs") is not None and not it.get("concrete"):
        note += f"; {c.get('runs')} horizontal run(s) and {c.get('risers')} riser(s)"
    if it.get("riser_says"):
        note += ". " + " ".join(it["riser_says"])
    if it.get("part_says"):
        note += ". " + ". ".join(w[:1].upper() + w[1:] for w in it["part_says"]) + "."
    extra = {}
    if it.get("concrete"):
        extra = {"typical_floors": it.get("typical_floors") or [], "size_confirmed": all(
            e.get("size_confirmed") for e in it.get("entries") or [] if e.get("what") != "pipe run"),
            "structure_note": it.get("structure_note")}
        if it.get("plans_differ"):
            extra["plans_differ"] = it["plans_differ"]
        if it.get("near_column"):
            extra["near_column"] = it["near_column"]
        if it.get("wall_mark"):
            extra["wall_mark"] = it["wall_mark"]
    if it.get("concrete"):
        extra["same_place_key"] = repr((it.get("track"), d["b"], _status_of(it), kind, it.get("system"), tuple(sorted(
            (e.get("what"), str(e.get("system")), str(e.get("size")), round(float(e.get("x", 0)) / 12.0), round(float(e.get("y", 0)) / 12.0))
            for e in it.get("entries") or []))))
        extra["floor"] = it.get("floor")
        from lib import plan_clash_concrete as _X
        extra["spot"] = _X.build_spot(it)
        extra["crop"] = _X.build_crop(it)
        extra["approval"] = it.get("approval")
        extra["evidence"] = it.get("evidence")
        extra["story"] = _X.story(it)
        extra["_geo"] = _X._geo_of(it)
        extra["a_sheet_no"] = (it.get("a_sheet") or {}).get("sheet_number")
        extra["centre_pt"] = it.get("centre_pt")
        extra["labels"] = it.get("labels") or []
        extra["floors_text"] = floors_words([it.get("floor")]) if it.get("floor") else ""
    return {**extra, "id": it.get("flag_id"), "level": it.get("level"), "track": it.get("track"),
            "a": d["a"], "b": d["b"], "where": d["where"], "status": _status_of(it),
            "label": it.get("label"), "note": note, "kind": kind, "overlap_in": it.get("overlap_in"),
            "residual_in": it.get("residual_in"), "counts": c, "sheets": d["sheets"],
            "pair_basis": basis_words(it.get("pair_basis"), d["sheets"]), **{k: it[k] for k in ("riser_says", "part_says", "own_sheet_in", "own_sheet") if it.get(k)}}


def pass_rows(result: Dict[str, Any], *, project_id: str, company_id: Optional[str],
              now: datetime) -> List[dict]:
    """What the pass stores: `rows_for_store` plus one summary row (summary, sensitivity, limits, when).
    Replace the project's rows whole, like every other pass collection."""
    under = _underground_rows(result)
    if under:
        result = dict(result, not_checked=list(result.get("not_checked") or []) + under)
    rows = rows_for_store(result, project_id=project_id, company_id=company_id)
    rows.append({"record_type": "clash_summary", "emit_version": EMIT_VERSION, "project_id": str(project_id),
                 "company_id": company_id, "computed_at": now.isoformat(), "summary": result.get("summary"),
                 "nothing_compared": result.get("nothing_compared"),
                 "limits": result.get("limits") or limits_for(()), **({"floor_names": result["floor_names"]} if result.get("floor_names") else {})})
    return rows


UNDERGROUND = "underground plumbing"


def underground_sheets(plumbing: Sequence[dict]) -> List[Tuple[Any, str]]:
    """The plumbing plans drawn below the lowest slab, [(track, sheet number)]: they are compared with nothing (ruling 117: that is
    no storey), and the pipes on them still meet foundation walls, footings and grade beams."""
    return sorted({(r.get("track"), str(r["plumbing_sheet"])) for r in plumbing if r.get("plumbing_sheet")
                   and r.get("record_type") in ("pipe_segments", "stack", "stack_sheet") and _below_slab_text(row=r)}, key=str)


def _underground_rows(result: Dict[str, Any]) -> List[dict]:
    """One line of the list per underground plumbing plan, by the sheet's number; none for a plan the page by page list names itself, which
    says it with the reason."""
    no = lambda s: re.sub(r"\.00$", "", str(s or "").strip())
    named = {(r.get("track"), no(r.get("sheet"))) for r in result.get("more") or () if r.get("record_type") == "clash_page" and r.get("state") == "not_compared"}
    return [_not_checked(UNDERGROUND, sheet, track, "below slab", None,
                         f"the pipes on {_sheet_plain(sheet)}, the underground plumbing plan, are not compared with foundation walls, footings "
                         "or grade beams", plumbing_sheet=sheet) for track, sheet in result.get("underground") or () if (track, no(sheet)) not in named]


def _sheet_plain(sheet: Any) -> str:
    return re.sub(r"\.00$", "", str(sheet))


def failure_row(reason: str, *, project_id: str, company_id: Optional[str], now: datetime) -> dict:
    """The marker a pass leaves when its clash step failed or had nothing to compare with. The earlier
    list stays stored; the route says it is out of date while this is newer than it."""
    return {"record_type": "clash_failed", "emit_version": EMIT_VERSION, "project_id": str(project_id),
            "company_id": company_id, "failed_at": now.isoformat(), "reason": str(reason)[:400]}


def failure_words(reason: Any) -> str:
    """Why a pass has no list, for a reader: a sentence the app wrote stays, the name of a program error does not reach a person (the log keeps it)."""
    t = str(reason or "").strip()
    if not t or re.match(r"[A-Za-z_][\w.]*(?:Error|Exception|Exit|Interrupt|Pool|Timeout|Warning)?:", t) and not t.startswith("not run:") or "Traceback" in t:
        return "the comparison stopped before it was finished"
    return t


def _when(v: Any) -> Optional[datetime]:
    try:
        d = datetime.fromisoformat(str(v))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _with_plan_picks(parts: Dict[str, Any], shs: Sequence[dict]) -> Dict[str, Any]:
    """Each floor's `checked` lines gain the plan the sleeve sheet was compared with when a plain plan was chosen over a plan made for
    another purpose, in plain words ("Compared with A-102, the plain 2nd floor plan; the fire separation plan A-002 was set aside.")."""
    for sh in shs:
        if not sh.get("plan_pick"):
            continue
        for e in parts.get("coverage") or []:
            if str(e.get("track")) == str(sh.get("track")) and str(e.get("floor")) == str(sh.get("floor")):
                if sh["plan_pick"] not in e["checked"]:
                    e["checked"] = list(e["checked"]) + [sh["plan_pick"]]
    return parts


def _never(line: str) -> bool:
    from lib import plan_clash_floors as F
    return F.is_never_line(line)


def _coverage_parts(cov: Sequence[dict]) -> Dict[str, Any]:
    """The per-floor coverage for the screen, each floor with ITS track, and the lines every floor shares said once PER TRACK (the screen shows
    one set at a time, so a "checked" line of one set is never read as the other's). One track: `coverage_common` exactly as before."""
    tracks = sorted({str(r.get("track")) for r in cov})
    common = {t: [x for x in _common_not_checked([r for r in cov if str(r.get("track")) == t]) if not _never(x)] for t in tracks}
    out: Dict[str, Any] = {"coverage": [
        {"track": r.get("track"), "level": r.get("level"), "floor": r.get("floor"), "typical_floors": r.get("typical_floors") or [],
         "where": f"{(r.get('a_sheet') or {}).get('sheet_number')} ({r.get('track')})" + (f", {r['typical_plan']}" if r.get("typical_plan") else ""),
         **({"area": _K.plan_area((r.get("a_sheet") or {}).get("sheet_title"))} if _K.plan_area((r.get("a_sheet") or {}).get("sheet_title")) else {}),
         "checked": r.get("checked") or [], "not_checked": [x for x in (r.get("not_checked") or [])
                                                            if x not in common[str(r.get("track"))] and not _never(x)],
         "counts": r.get("counts") or {}}
        for r in sorted(cov, key=lambda r: (str(r.get('track')), _level_rank(dict(r, concrete=True)), str(r.get('a_sheet'))))]}
    if len(tracks) > 1:
        out["coverage_common"] = []
        out["coverage_common_by_track"] = common
    else:
        out["coverage_common"] = common[tracks[0]] if tracks else []
    return out


def _common_not_checked(cov: Sequence[dict]) -> List[str]:
    """The not-checked lines every floor shares (said once, not once per floor); only with two or more floors."""
    if len(cov) < 2:
        return []
    first = list(cov[0].get("not_checked") or [])
    return [x for x in first if all(x in (r.get("not_checked") or []) for r in cov[1:])]


def floors_words(floors: Sequence[str]) -> str:
    """['2','3','4','5','6','7'] -> 'floors 2 to 7'; ['2','4'] -> 'floors 2 and 4'; ['roof'] -> 'the roof'."""
    return FO.words(floors)


def group_same_place(items: List[dict]) -> List[dict]:
    """CONCRETE items only: the same things in the same place on several floors are ONE line for the reader,
    with `floors` naming them ("floors 2 to 7"). The per-floor rows stay in the stored data (each is still its own
    document); only this payload is merged. Steel items, and any concrete item alone in its place, pass through."""
    if any(i.get("_geo") for i in items):
        from lib import plan_clash_concrete as _X
        return _X.merge_places(items, floors_words)
    out: List[dict] = []
    groups: Dict[str, List[dict]] = {}
    for it in items:
        k = it.get("same_place_key")
        if not k:
            out.append(it)
        elif k in groups:
            groups[k].append(it)
        else:
            groups[k] = [it]
            out.append(it)
    for lst in groups.values():
        if len(lst) == 1:
            lst[0].pop("same_place_key", None)
            continue
        first = lst[0]
        fl = [str(x.get("floor")) for x in lst]
        first["floors"] = fl
        first["floors_text"] = floors_words(fl)
        wh = []
        for x in lst:
            w_ = re.sub(r",\s*typical (?:floor: drawn once|plan of floors).*$", "", re.sub(r"\s*(?:FLOOR_\d+|ROOF)", "", x["where"])).strip()
            if w_ not in wh:
                wh.append(w_)
        first["where"] = "; ".join(wh)
        first["level"] = re.sub(r"[^A-Z0-9]+", "_", first["floors_text"].upper()).strip("_")   # FLOORS_2_TO_7: its own heading
        first["note"] = first["note"] + f"; the same on {first['floors_text']}"
        first["ids"] = [x["id"] for x in lst]
        for x in lst:
            x.pop("same_place_key", None)
        out = [o for o in out if o is first or o not in lst[1:]]
    for it in out:
        it.pop("same_place_key", None)
        if it.get("story"):
            ft = it.get("floors_text") or "this floor"
            it["story"] = [x.replace("{floors}", ft) for x in it["story"]]
            it["story"] = [x[:1].upper() + x[1:] for x in it["story"]]
    return out


#: the list a person sees first holds at most this many lines; the rest is under "more"
SHOWN_FIRST = 12


def _beside(i: dict) -> bool:
    """Drawn beside the concrete with a gap, and nothing else at the place: after everything that is drawn in it, or drawn two ways."""
    from lib import plan_clash_list as L
    return L.sort_of(i) == "beside"


def _item_order(i: dict) -> Tuple:
    fl = i.get("floors") or [str(i.get("floor"))]
    return ({STATUS_WITHIN: 1, STATUS_DIFF: 2}.get(i.get("status"), 0) if not _beside(i) else 3, i.get("rank", 1),
            0 if i.get("sort") == "moved" else 1,                  # where a column stands comes before what size it is
            -round(float(i.get("off_in") or 0)) if i.get("status") == STATUS_DIFF else 0,          # and the larger difference before the smaller
            min((int(f) if str(f).isdigit() else 99) for f in fl),
            -len(fl), str(i.get("title") or ""))


def _order_items(items: List[dict]) -> List[dict]:
    """Engineer items first, then check on site, then where the plans differ; inside each by consequence (a way out, the structure, a
    fixture, the rest), then the lower floors first, and last the pipes drawn beside concrete with a gap. Two items of one place are one; of a long list the places of one sort are one line that
    holds them (lib.plan_clash_list). The lines past SHOWN_FIRST of a set, by consequence before all else, are marked `more`: they are in the
    list and the workbook, under "more" on the screen. A line for the engineer is never one of them."""
    if any(i.get("floors") for i in items):
        from lib import plan_clash_list as L
        items = L.fold(L.tell_apart(sorted(L.join_same_place(items), key=_item_order)), floors_words, SHOWN_FIRST)
        first: List[dict] = []
        for t in dict.fromkeys(i.get("track") for i in items):
            mine = [i for i in items if i.get("track") == t]
            need = [i for i in mine if _item_order(i)[0] == 0]
            first += need + sorted((i for i in mine if _item_order(i)[0] != 0), key=lambda i: (_beside(i), i.get("rank", 1)) + _item_order(i))[:max(SHOWN_FIRST - len(need), 0)]
        items = [i if any(i is f for f in first) else dict(i, more=True) for i in items]
    return sorted(items, key=_item_order)


def _places(items: List[dict]) -> List[dict]:
    """Every place, the ones a folded line holds in its stead: what is counted."""
    from lib import plan_clash_list as L
    return [dict(p, more=True) if i.get("more") else p for i in items for p in L.every_place([i])]


def _open_places(not_checked: Sequence[dict], track: Optional[str] = None) -> int:
    """How many places on the list have something going through a thing the app could not read or name (planTools.problemsCard
    counts them the same way)."""
    return sum(max(1, int(n.get("places") or 1)) for n in not_checked if n.get("crop") and n.get("id") and n.get("crosses")
               and (track is None or not n.get("track") or str(n.get("track")) == track))


def _apart(inconsistencies: Sequence[dict], track: Optional[str] = None) -> int:
    """How many things two drawings of the set show differently, kept in a list of their own; one under the drawing's own size limit is not counted."""
    return sum(1 for r in inconsistencies if not r.get("small") and (track is None or not r.get("track") or str(r.get("track")) == track))


def _headline(items: List[dict], spots: int = 0, apart: int = 0) -> Optional[str]:
    """The list in one line. `spots`: the places of _open_places, and `apart`: the drawings that do not match (_apart); neither are items, and
    neither is left out of the line."""
    see = (f"{spots} area{'s' if spots != 1 else ''} the app could not name to check on site" if items else
           f"{spots} place{'s' if spots != 1 else ''} to check on site")
    if not items and spots:
        return f"Nothing found yet, {see}"
    if not any(i.get("floors") for i in items):
        return None
    items = _places(items)
    e = sum(1 for i in items if i["status"] == STATUS_FLAG)
    t = sum(1 for i in items if i["status"] == STATUS_WITHIN)
    dif = sum(1 for i in items if i["status"] == STATUS_DIFF)
    pl = lambda n: f"{n} place{'s' if n != 1 else ''}"
    parts = []
    if e:
        parts.append(f"{pl(e)} need{'s' if e == 1 else ''} an engineer")
    if t:
        parts.append(f"{t} to check on site")
    if dif:
        parts.append(f"{dif} where the two plans differ")
    more = sum(1 for i in items if i.get("more"))
    if spots:
        parts.append(see)
    if apart:
        parts.append(f"{apart} other difference{'s' if apart != 1 else ''} between drawings, listed lower down")
    line = ", ".join(parts) or "nothing to check"
    return line + (f". {more} of these places {'are' if more != 1 else 'is'} under \u201cMore places\u201d" if more else "")


def _inconsistency_lines(inc: List[dict]) -> List[dict]:
    if any(r.get("concrete") for r in inc):
        from lib import plan_clash_concrete as _X
        return _X.merge_inconsistencies(sorted(inc, key=_flag_order), floors_words)
    moved: Dict[Tuple, List[dict]] = {}
    for r in sorted(inc, key=_flag_order):
        g = r.get("agreed") or {}
        if r.get("kind") == KIND_INCONSISTENCY and r.get("stack") and g.get("sheets"):
            moved.setdefault((r.get("track"), RT.number(r["stack"].get("tag_id")), tuple(g["sheets"])), []).append(r)
    done = {id(r) for v in moved.values() for r in v}
    out = [_moved_pipe_line(v) for v in moved.values()]
    return out + [{"id": r.get("flag_id"), "level": r.get("level"), "track": r.get("track"),
             "where": f"{(r.get('a_sheet') or {}).get('sheet_number')} {r.get('level')} ({r.get('track')})",
             "note": r.get("message") + ": " + r.get("detail", "")} for r in sorted(inc, key=_flag_order) if id(r) not in done]


def _moved_pipe_line(rows: List[dict]) -> Dict[str, Any]:
    """One pipe that some floors' plans draw away from where the other floors draw it, over all its sheets, in plain words. Which of the two is right
    the drawings do not say: the pipe may turn there."""
    from lib.plan_clash_concrete import _list_words, floor_of_level
    r = rows[0]
    no = lambda xs: _list_words(list(dict.fromkeys(re.sub(r"\.00$", "", str(x)) for x in xs)))
    tag, off = r["stack"].get("tag_id"), max(float(x.get("offset_in") or 0) for x in rows)
    kinds = [str(k) for k in r["stack"].get("pipe_systems") or []]
    far = f"about {round(off / 12)} ft" if off >= 18 else f"about {round(off)} in"
    here = sorted({str(x["stack"].get("plumbing_sheet")) for x in rows} | {str(s) for x in rows for s in x.get("same_position_on") or []})
    floors = floors_words(sorted({floor_of_level(x.get("level")) for x in rows}, key=lambda f: (not f.isdigit(), int(f) if f.isdigit() else 0, f)))
    name = f"{kinds[0].capitalize() if len(kinds) == 1 else 'Pipe'} {tag}" if len(kinds) != 1 else f"{kinds[0].capitalize()} pipe {tag}"
    wall = str((r.get("frame") or {}).get("tag") or "")
    inside = (r.get("agreed") or {}).get("relation") == "inside"
    plain = (f"{name} is drawn {far} away from where {no(r['agreed']['sheets'])} draw it, on {'both ' if len(here) == 2 else ''}{no(here)} ({floors}). "
             + (f"Where the other floors draw it, it stands in {'braced wall ' + wall if wall else 'a braced wall'}. " if inside else "")
             + "Ask the plumber whether the pipe turns there or which place is right.")
    return {"id": r.get("flag_id"), "level": r.get("level"), "track": r.get("track"), "where": f"{no(here)}, {floors}", "plain": plain,
            "note": plain + f" Distance: {off:g} in." + (" The pieces drawn at that place are not listed as a clash of their own.")}


def _picture_key(n: dict) -> Optional[str]:
    from lib.plan_clash_concrete import picture_key
    return picture_key({"what": n.get("what"), "crop": n["crop"]}) if (n.get("crop") or {}).get("box") else None


def _unread_view(n: dict) -> Dict[str, Any]:
    """One place of concrete the app could not read, as the list shows it: its floors, its place, what crosses it and the
    picture's box."""
    where = ", ".join(x for x in (n.get("floors_text"), n.get("place")) if x)
    crosses = ", ".join(n.get("crosses") or [])
    # a hatched or filled area keeps its own name: nothing says it is concrete
    name = str(n.get("what")) if n.get("fill_style") or n.get("ink_place") else "Concrete the app could not read"
    return {"what": name + (f": {where}" if where else ""),
            "why": str(n.get("reason") or "") + (f" Crosses it on the drawing: {crosses}." if crosses else ""),
            "track": n.get("track"), "level": n.get("level"), "id": n.get("id"), "crop": n.get("crop"),
            "crosses": bool(n.get("crosses")), **({"picture_key": _picture_key(n)} if _picture_key(n) else {}), **({"places": n["places"]} if n.get("places") else {}),
            **({"hatch_questions": n["hatch_questions"]} if n.get("hatch_questions") else {})}


def _coverage_lines(rows: Sequence[dict], gaps: Sequence[dict]) -> Tuple[List[dict], List[dict], List[dict]]:
    """(lines for the "not checked" list, every plan page with its state, the kinds of comparison made and not made): from what
    more_checks stored. All empty for a list stored before it. A page is left out of these lines only when a refusal ABOUT that sheet is on the
    list already (plan_clash_pages.sheets_named), of its own set."""
    from lib import plan_clash_pages as P
    out = [{"what": g["what"], "why": g["why"], "line": g["line"], "track": g.get("track"), "level": None} for g in gaps]
    more = [r for r in rows if r.get("record_type") == "clash_line" and r.get("state") == "not_compared"]
    for r in more:
        w = str(r.get("what") or "").strip().rstrip(".")
        out.append({"what": w, "why": r.get("why"), "line": f"{w[:1].upper() + w[1:]}: {str(r.get('why') or '').strip().rstrip('.')}.", "track": r.get("track"), "level": None})
    pages = [r for r in rows if r.get("record_type") == "clash_page"]
    out += P.lines(pages, P.sheets_named([r for r in rows if r.get("record_type") == "clash_not_checked"]))
    kinds = [{k: r.get(k) for k in ("track", "done", "not_done")} for r in rows if r.get("record_type") == "clash_comparisons"]
    for k in kinds:
        if k["not_done"]:
            out.append({"what": "Comparisons this check does not make", "why": "; ".join(k["not_done"]), "track": k["track"], "level": None,
                        "line": "This check did not compare: " + "; ".join(k["not_done"]) + "."})
    # a list of one set: its lines need no set's name; kept as they are for two (the screen filters by set)
    return out, [{k: r.get(k) for k in ("track", "sheet", "title", "role", "state", "why", "checks", "missing") if k in r} for r in pages if r.get("role") != "other"], kinds


def _drop_said_twice(out: Dict[str, Any]) -> Dict[str, Any]:
    """Not again as rows of the list: what the top line says once, and "the roof" when every set has the roof's own floor line."""
    said = {"Reinforcing steel", "Ducts", "Heights"} if out.get("never_checked") else set()
    floors = out.get("floors") or []
    if floors and {f.get("track") for f in floors} == {f.get("track") for f in floors if str(f.get("floor")) == "roof"}:
        said.add("The roof")
    out["not_checked"] = [n for n in out.get("not_checked") or [] if n.get("what") not in said]
    out["summary"]["not_checked"] = len(out["not_checked"])
    return out


def route_payload(rows: Iterable[dict]) -> Dict[str, Any]:
    """GET /api/projects/{id}/plan-clash from the stored rows (see the route contract). Each line also carries what its mark was when the same set
    called its floors another way (lib.plan_floor_names.other_marks): an answer given then still stands."""
    rows = list(rows)
    out = _whole_payload(rows)
    names = next((r.get("floor_names") for r in rows if r.get("record_type") == "clash_summary"), None)
    if names and out.get("status") == "ready":
        from lib import plan_clash_answers as A
        from lib import plan_floor_names as FN
        try:
            FN.other_marks(rows, A.answerable(out), names, lambda again: A.answerable(_whole_payload(again)), A.shown)
        except Exception:                                # the list itself is whole; an answer from before the floor's new name is asked again
            logging.getLogger(__name__).exception("the marks under the floors' other names could not be made")
    return out


def _whole_payload(rows: Iterable[dict]) -> Dict[str, Any]:
    out = _route_payload(rows)
    h = _headline(out.get("items") or [], _open_places(out.get("not_checked") or []), _apart(out.get("inconsistencies") or [])) if out.get("status") == "ready" else None
    if h:
        out["summary"]["headline"] = h
    if h or out.get("status") == "ready" and not out.get("items") and out.get("floors"):       # an empty list of a concrete set speaks as plainly as a full one
        from lib import plan_clash_concrete as _X
        out["not_checked"] = _X.plain_not_checked(out.get("not_checked") or [])
        out = _drop_said_twice(out)
    from lib import plan_clash_plain
    return plan_clash_plain.payload(out)


def _route_payload(rows: Iterable[dict]) -> Dict[str, Any]:
    rows = list(rows)
    summ = next((r for r in rows if r.get("record_type") == "clash_summary"), None)
    fail = next((r for r in rows if r.get("record_type") == "clash_failed"), None)
    if fail is not None:
        ft, ct = _when(fail.get("failed_at")), _when((summ or {}).get("computed_at"))
        if summ is None or (ft and (ct is None or ft > ct)):
            day = local_day(fail.get("failed_at")) or str(fail.get("failed_at") or "")[:10]
            tail = "; the earlier list is out of date" if summ is not None else ""
            return {"status": "not_ready", "reason": f"the last pass on {day} could not compare plumbing "
                    f"with structure: {failure_words(fail.get('reason'))}{tail}", "failed_at": fail.get("failed_at"),
                    "computed_at": (summ or {}).get("computed_at"),
                    "summary": {"flags": 0, "within_tolerance": 0}, "items": [],
                    "not_checked": not_run_limits("the check did not finish"), "inconsistencies": []}
    if summ is None:
        return {"status": "not_ready", "reason": ROUTE_NOT_READY, "summary": {"flags": 0, "within_tolerance": 0},
                "items": [], "not_checked": not_run_limits("the check has not run yet"), "inconsistencies": []}
    if summ.get("emit_version") != EMIT_VERSION:
        return {"status": "not_ready", "reason": "the stored clash list is from an older version of the "
                "check: the glyph pass must be run again", "summary": {"flags": 0, "within_tolerance": 0},
                "items": [], "not_checked": not_run_limits("the check has changed since this list was made and has to run again"), "inconsistencies": []}
    flags = [r for r in rows if r.get("record_type") == "clash_flag"]
    tol = [r for r in rows if r.get("record_type") == "clash_within_tolerance"]
    inc = [r for r in rows if r.get("record_type") == "clash_inconsistency"]
    nc = [r for r in rows if r.get("record_type") == "clash_not_checked"]
    cov = [r for r in rows if r.get("record_type") == "clash_coverage"]
    shs = [r for r in rows if r.get("record_type") == "clash_sleeve_sheet"]
    floor_rows = [r for r in rows if r.get("record_type") == "clash_floor"]
    floors_ = [{k: r.get(k) for k in ("track", "floor", "level", "status", "count", "reasons", "text")} for r in floor_rows]
    # a flag that an item says in its place (a braced wall over all its floors) is not a line of its own; it stays stored and in the review queue
    said_ = {str(v) for r in rows if r.get("record_type") == "clash_more_item" for v in r.get("replaces") or []}
    from lib import plan_clash_learn as _learn
    items = [item_view(r) for r in sorted(flags + tol, key=_flag_order) if str(r.get("flag_id")) not in said_]
    facts = _learn.of_concrete(items)
    items = group_same_place(items)
    if inc:
        from lib import plan_clash_concrete as _Xh
        items += _Xh.no_hole_places(inc, floors_words)
    drop_ = ("record_type", "project_id", "company_id", "_id")
    items += [{k: v for k, v in r.items() if k not in drop_} for r in rows if r.get("record_type") == "clash_more_item"]
    pd = [{k: v for k, v in r.items() if k not in ("record_type", "project_id", "company_id", "_id")}
          for r in rows if r.get("record_type") == "clash_plan_difference"]
    noted = _learn.note_facts(items + pd, facts)
    notes_ = [i for i in pd if i["status"] == "plan_note"]      # under the drawing's own size limit: a summary line, not an item
    gaps_ = [i for i in pd if i["status"] == "plan_not_checked"]
    pd = [i for i in pd if i["status"] not in ("plan_note", "plan_not_checked", "plan_compared", "plan_ledger")]
    from lib import plan_clash_disputed, plan_clash_titles
    items = _order_items(plan_clash_titles.on_site_only(plan_clash_disputed.fold(items + pd, rows), rows, STATUS_FLAG, STATUS_WITHIN))
    from lib.plan_clash_concrete import picture_key
    items = _learn.note_joined(items, noted)
    for it in [p for i in items for p in (i, *(i.get("places") or ()))]:
        said = picture_key(it) if (it.get("crop") or {}).get("box") else None
        if said:                                                   # said right under the picture, so not once more behind the tap
            it["picture_key"] = said
            it["detail"] = [d for d in it.get("detail") or [] if d.get("label") != "In the picture"]
    sm = summ.get("summary") or {}
    from lib import plan_clash_pages as _P
    pipe_nc, rest_nc = _P.pipe_lines(nc)
    out_nc = [_unread_view(n) if n.get("what") == "concrete not read" or n.get("fill_style") or n.get("ink_place") else
              {"what": f"{n.get('what')} {n.get('label') or ''}".strip(), "why": n.get("reason"),
               "track": n.get("track"), "level": n.get("level"), **({"line": line} if line else {}),
               **({"style_note": n["style_note"]} if n.get("style_note") else {})}
              for n in rest_nc for line in [_P.refusal_line(n)]] + pipe_nc + list(summ.get("limits") or limits_for(()))
    more_nc, sheets_, kinds_ = _coverage_lines(rows, gaps_)
    out_nc += more_nc
    payload = {"status": "ready", "reason": None, "label": FLAG_LABEL, "computed_at": summ.get("computed_at"),
            "summary": {"flags": sum(1 for i in _places(items) if i["status"] == STATUS_FLAG) if any(i.get("floors") for i in items) else len(flags),
                        "within_tolerance": sum(1 for i in _places(items) if i["status"] == STATUS_WITHIN) if any(i.get("floors") for i in items) else len(tol),
                        "drawing_inconsistencies": len(_inconsistency_lines(inc)) + len(notes_), "not_checked": len(out_nc),
                        "sensitivity": _close_places(sm.get("sensitivity")),
                        **({"compared": sm["compared"]} if sm.get("compared") else {})},
            "items": items,
            "inconsistencies": _inconsistency_lines(inc) + [
                {"id": n_["id"], "level": None, "track": n_.get("track"), "where": n_["place"], "small": True,
                 "plain": " ".join(n_["story"][:1]), "note": f"{n_['title']}: " + " ".join(n_["story"][:1]) + (" This is counted here and not listed above: another symbol is drawn over the architect's column, so no size was compared."
                                                                      if n_.get("joined") else
                                                                      " The sizes are less than 4 inches apart and no door, window or parking space is reached, so it is counted here and not listed above.")}
                for n_ in notes_],
            "not_checked": out_nc,
            **({**_with_plan_picks(_coverage_parts(cov), shs),
                "sleeve_sheets": [{"floor": r.get("floor"), "status": r.get("status"), "reason": r.get("reason"),
                                   "sleeves": r.get("sleeve_count"), "by_system": r.get("by_system"),
                                   "sheet": (r.get("sheet") or {}).get("sheet_title"),
                                   "revision_dates": r.get("revision_dates") or [],
                                   "plan_pick": r.get("plan_pick"),
                                   "scale_note_matches_drawing": r.get("scale_note_matches_drawing")}
                                  for r in shs]} if (cov or shs) else {})}
    if floors_:
        from lib import plan_clash_floors as _F
        payload["floors"] = floors_
        kw = {"concrete": bool(cov), "sleeves": any((r.get("counts") or {}).get("openings", (r.get("counts") or {}).get("sleeves")) for r in cov)}
        payload["never_checked"] = _F.never_checked(**kw)
        if all("gaps" in r for r in floor_rows):
            said = {t: _F.summarise([r for r in floor_rows if r.get("track") == t], _F.never_words(**kw))
                    for t in dict.fromkeys(r.get("track") for r in floor_rows)}
            payload["floor_summary"] = [{"track": t, "line": v["line"]} for t, v in said.items()]
            payload["floor_groups"] = [dict(g, track=t) for t, v in said.items() for g in v["groups"]]
    if sm.get("unread_sheets"):
        from lib import plan_clash_concrete as _X
        payload["summary"]["unread_lines"] = [{"track": r.get("track"), "text": _X.unread_line(r)} for r in sm["unread_sheets"]]
    # the questions themselves have a page of their own; the list says which there are, so that it is counted right. A list stored before its lines said
    # which question stands for them is counted line by line, as it was: the questions on top of them would count the same places twice
    if sm.get("hatch_questions") and any(n.get("hatch_questions") for n in payload.get("not_checked") or []):
        payload["hatch_asked"] = [{"id": q["id"], "track": q.get("track")} for q in sm["hatch_questions"]]
    if sheets_:
        payload["sheets_compared"] = sheets_
    if kinds_:
        payload["comparisons"] = kinds_
    if pd:
        payload["summary"]["plan_differences"] = sum(1 for i in _places(items) if i["status"] == STATUS_DIFF)
    tr_ = sorted({str(i.get("track")) for i in items if i.get("track") is not None}
                 | {str(n["track"]) for n in out_nc if n.get("track") is not None and _open_places([n])})
    if len(tr_) > 1 and (any(i.get("floors") for i in items) or _open_places(out_nc)):       # concrete lists only: a steel list's payload is unchanged
        payload["summary"]["headline_by_track"] = {t: _headline([i for i in items if str(i.get("track")) == t], _open_places(out_nc, t), _apart(payload["inconsistencies"], t)) for t in tr_}
        sbt = sm.get("sensitivity_by_track") or {}
        payload["summary"]["sensitivity_by_track"] = {t: _close_places(v) or 0 for t, v in sbt.items()}
    # NOTHING WAS COMPARED (lib.plan_empty) is said instead of an empty list, never instead of a place another check found
    empty = summ.get("nothing_compared") or plan_empty.nothing_compared(sm)
    if empty and not items and not _open_places(out_nc) and not was_compared(payload):
        payload.update(status="not_ready", reason=empty)
    return payload


def _close_places(s: Optional[dict]) -> Optional[int]:
    """How many places are a flag or a site check only by a distance smaller than the error of lining the drawings up: a number, never the
    program's own sentence. None when there is none."""
    s = s or {}
    now, at, up = (int(s.get(k) or 0) for k in ("flag_items_worst_case", "flag_items_at_k_sigma", "tolerance_items_that_would_flip_to_flags"))
    return (now - (at - up)) + up or None


def close_line(n: Optional[int]) -> str:
    """The same words as the screen's (planTools.js marginLine)."""
    return "" if not n else (f"{n} of these places {'are' if n != 1 else 'is'} closer than the error of lining the drawings up. "
                             f"Measure {'them' if n != 1 else 'it'} on site.")


#: the words of the two statuses and of the whole list, the same on the screen (planTools.js) and in the workbook. No place is ever judged fine.
ACTION_ENGINEER = "Ask the engineer"
ACTION_SITE = "Check on site"
PROBLEMS_MEANING = "Places where the drawings do not fit together, to check before the work is built."


def _site_action(it: dict) -> str:
    """What to do at a place to check on site: the item's own instruction when it has one."""
    said = [s for t in it.get("story") or [] for s in re.split(r"(?<=\.)\s+", str(t))]
    own = (s.rstrip(".") for s in reversed(said) if re.match(r"(?:Check|Measure|Look|Ask|Find out|Confirm)\b", s))
    return next(own, ACTION_SITE)


def was_compared(payload: Dict[str, Any], track: Any = None) -> bool:
    """Whether the list itself records one finished comparison (of that set). A list without the record is not known to have compared."""
    return any(c.get("done") for c in payload.get("comparisons") or [] if track is None or c.get("track") in (None, track))


def _both_sides(payload: Dict[str, Any]) -> bool:
    """The check had pipes and steel to compare, by its own count: a list from before the record of comparisons (planTools.js bothSides)."""
    got = (payload.get("summary") or {}).get("compared") or {}
    return not payload.get("comparisons") and bool(got.get("frames") and got.get("pipes"))


def nothing_line(payload: Dict[str, Any]) -> str:
    """What an empty list says: "nothing found" only of what was compared."""
    if payload.get("status") != "ready":
        return ""
    if not was_compared(payload) and not _both_sides(payload):
        nothing = _W.nothing_compared(payload.get("summary"))
        if nothing:
            return f"{nothing}."
        if payload.get("comparisons"):                      # the record is there, and holds no finished comparison
            return "The drawings were not compared, so nothing is known about them. See the sheet \u201cDetails - Not checked\u201d for the reasons."
        return "Nothing is known: this list does not show that any drawings were compared. Read the drawings again."
    return f"{_W.LABELS['noProblems']}."


def compared_line(payload: Dict[str, Any]) -> str:
    """The comparisons the list itself records as done, in one line (planTools.js emptyClashLine); "" when it records none."""
    done = list(dict.fromkeys(str(x).strip().rstrip(".") for c in payload.get("comparisons") or [] for x in c.get("done") or []))
    return f"Compared: {'; '.join(done)}." if done else _W.LABELS["comparedLine"] if _both_sides(payload) else ""


def plain_label(label: Any) -> str:
    """The engineers' label with its plain kind in front, where the kind is known:
    'SW 3 braced frame' -> 'Braced frame SW 3'; 'P-201.00 sanitary pipe' -> 'Sanitary pipe (drawing P-201.00)'."""
    t = str(label or "").strip()
    m = re.fullmatch(r"(?P<sheet>[A-Z]-\d+(?:\.\d+)?(?:, [A-Z]-\d+(?:\.\d+)?)*) (?P<what>.+?) pipe", t)
    if m:
        return f"{m.group('what').capitalize()} pipe (drawing {m.group('sheet')})"
    m = re.fullmatch(r"(?P<sheet>[A-Z]-\d+(?:\.\d+)?) stacks", t)
    if m:
        return f"Pipe stacks (drawing {m.group('sheet')})"
    for kind, rx in (("Braced frame", r"(?P<id>.*?)\s*braced frame(?P<rest>.*)"),
                     ("Shear wall", r"(?P<id>.*?)\s*shear wall(?P<rest>.*)")):
        m = re.fullmatch(rx, t, re.I)
        if m:
            rest = m.group("rest").strip()
            rest = rest.replace("hold-down zone (end posts)", "(end posts: hold-down zone)")
            return " ".join(x for x in (kind, m.group("id").strip(), rest) if x)
    return t


def plain_items(payload: Dict[str, Any]) -> List[tuple]:
    """(set key, Floor, What meets what, Where, What to do) per item: plain words
    only; the numbers stay on the detail sheets."""
    from lib.plan_takeoff_plain import which_set
    out = []
    for it in _places(payload.get("items") or []):
        where = re.sub(r"\s*\((?:filed|post_co|[^)]*set[^)]*)\)\s*$", "", str(it.get("where") or ""))
        out.append((which_set(it.get("track")), str(it.get("floors_text") or it.get("level") or "") if it.get("title") else str(it.get("level") or it.get("floors_text") or ""),
                    str(it["title"]) if it.get("title") else f"{plain_label(it.get('a'))} meets {plain_label(it.get('b'))}", where,
                    _site_action(it) if it.get("status") == STATUS_WITHIN else
                    ("Ask the engineer and the architect" if it.get("status") == STATUS_DIFF else ACTION_ENGINEER)))
    return out


def _long_line(ws, text: str, bold: bool = False) -> None:
    """A sentence across the first sheet's four columns, wrapped: nothing is cut off."""
    from openpyxl.styles import Alignment, Font
    ws.append([text])
    r = ws.max_row
    ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=4)
    ws.cell(row=r, column=1).alignment = Alignment(wrap_text=True, vertical="top")
    ws.cell(row=r, column=1).font = Font(bold=bold, size=12 if bold else 11)
    ws.row_dimensions[r].height = 17 * (1 + len(str(text)) // 130)


def _empty_list(ws, payload: Dict[str, Any]) -> None:
    """No item to list: what was compared, or that nothing was, then what was not checked."""
    _long_line(ws, nothing_line(payload), bold=True)
    if compared_line(payload):
        _long_line(ws, compared_line(payload))
    elif not _W.nothing_compared(payload.get("summary")):
        _long_line(ws, _W.LABELS["comparedUnknown"])
    ws.append([])
    _long_line(ws, _W.LABELS["notCheckedHead"], bold=True)
    whats = [str(n.get("what") or "") for n in payload.get("not_checked") or []]
    # (where concrete WAS compared, "sleeves through concrete are not checked" would contradict the line above: its own words are on the tab)
    short = {w: s for w, s in _W.PLAIN_LIMITS.items() if w != "sleeves through concrete" or "concrete" not in compared_line(payload)}
    for what in whats:
        if what in short:
            _long_line(ws, short[what])
    other = sum(1 for what in whats if what not in short)
    if other:
        _long_line(ws, f"{other} other {'place' if other == 1 else 'places'}: see the Details - Not checked tab.")


def _answer_cells(ws, col: int, a: Optional[dict], theirs: List[tuple]) -> None:
    """What a person said of the row just written. His note and his name are his own words: `theirs` holds them until the rest of the file has been
    put in plain words."""
    from lib import plan_clash_answers as _A
    words, note, by, day = _A.columns(a)
    ws.cell(row=ws.max_row, column=col, value=words)
    ws.cell(row=ws.max_row, column=col + 3, value=day)
    theirs += [(ws, ws.max_row, c, v) for c, v in ((col + 1, note), (col + 2, by)) if v]


def _own_words(theirs: Sequence[tuple]) -> None:
    for ws, row, col, v in theirs:
        cell = ws.cell(row=row, column=col, value=str(v))
        cell.data_type = "s"                                   # "=1+1" is what he wrote, not a sum


def _plain_sheet(ws, payload: Dict[str, Any], project_name: str, generated: str, theirs: List[tuple]) -> None:
    from openpyxl.styles import Font, PatternFill
    from lib.plan_takeoff_plain import SET_NAME, SET_ORDER, which_set
    ws.title = "Problems to check"
    from lib import plan_clash_answers as _A
    items = plain_items(payload)
    from lib import plan_clash_learn as _learn
    said = _learn.report_answers(payload)
    ids = [str(i.get("id")) for i in _places(payload.get("items") or [])]
    sets = [k for k in SET_ORDER if any(i[0] == k for i in items)]
    ws.append(["Problems to check"])
    ws["A1"].font = Font(bold=True, size=16)
    if _W.BETA_LINE:
        ws.append([_W.BETA_LINE])
        ws.cell(row=ws.max_row, column=1).font = Font(bold=True, size=12, color="5C3900")
    first = ws.max_row + 1
    ws.append(["Project", project_name or "-"])
    ws.append(["Drawings", " and ".join(SET_NAME[k] for k in sets) or "-"])
    ws.append(["Date", generated or "-"])
    ws.append(["Note", PROBLEMS_MEANING + " An engineer decides; this list only points."])
    sm_ = payload.get("summary") or {}
    for t, line in (sm_.get("headline_by_track") or ({None: sm_["headline"]} if sm_.get("headline") else {})).items():
        ws.append(["In short", line + (f" ({SET_NAME[which_set(t)]})" if t else "")])
    if sm_.get("answered_line"):
        ws.append(["Answers", f"{sm_['answered_line']}. An answer takes no line off this list."])
    if payload.get("usual"):
        ws.append(["Not asked", _learn.report_line(payload["usual"])])
    for r in range(first, ws.max_row + 1):
        ws.cell(row=r, column=1).font = Font(bold=True)
    for u in (payload.get("summary") or {}).get("unread_lines") or []:
        ws.append(["Not all read", f"{u['text']} ({SET_NAME[which_set(u.get('track'))]}). This list is not complete."])
        for col in (1, 2):
            ws.cell(row=ws.max_row, column=col).font = Font(bold=True, color="8A1C1C")
    for f in payload.get("floors") or []:
        ws.append(["Floor", f"{f['text']} ({SET_NAME[which_set(f.get('track'))]})"])
        ws.cell(row=ws.max_row, column=1).font = Font(bold=True)
        if f.get("status") != "full":
            ws.cell(row=ws.max_row, column=2).font = Font(bold=True, color="8A1C1C")
    spots = [n for n in payload.get("not_checked") or [] if n.get("crop") and n.get("crosses")]
    for t in dict.fromkeys(which_set(n.get("track")) for n in spots):
        n_ = _open_places([n for n in spots if which_set(n.get("track")) == t])
        ws.append(["Check on site", f"{n_} place{'s' if n_ != 1 else ''} where a pipe or sleeve goes through something the app could not name "
                   f"({SET_NAME[t]}). {'They are' if n_ != 1 else 'It is'} at the end of this page."])
        for col in (1, 2):
            ws.cell(row=ws.max_row, column=col).font = Font(bold=True, color="8A1C1C")
    for n in payload.get("not_checked") or []:
        if str(n.get("what") or "").startswith(("Underground plumbing", UNDERGROUND)):
            ws.append(["Not compared", n.get("line") or f"{n['what']}: {n.get('why')}"])
            ws.cell(row=ws.max_row, column=1).font = Font(bold=True)
        elif n.get("style_note"):
            ws.append(["Not listed", f"{n['what']}. {n['why']} ({SET_NAME[which_set(n.get('track'))]})"])
            ws.cell(row=ws.max_row, column=1).font = Font(bold=True)
    if payload.get("never_checked"):
        ws.append(["Every floor", payload["never_checked"]])
        ws.cell(row=ws.max_row, column=1).font = Font(bold=True)
    ws.append([])
    if payload.get("status") != "ready":
        why = str(payload.get("reason") or "Nothing has been checked yet.")
        _long_line(ws, why[:1].upper() + why[1:])
    elif not items:
        _empty_list(ws, payload)
    for k in sets:
        ws.append([SET_NAME[k]])
        ws.cell(row=ws.max_row, column=1).font = Font(bold=True, size=13)
        for col in range(1, 9):
            ws.cell(row=ws.max_row, column=col).fill = PatternFill("solid", fgColor="E8EEF5")
        ws.append(["Floor", "What meets what", "Where", "What to do", *_A.COLUMNS])
        for col in range(1, 9):
            ws.cell(row=ws.max_row, column=col).font = Font(bold=True)
        for (_k, fl, what, where, act), id_ in [(i, d) for i, d in zip(items, ids) if i[0] == k]:
            ws.append([fl, what, where, act])
            _answer_cells(ws, 5, said.get(id_), theirs)
            if act == ACTION_ENGINEER:
                ws.cell(row=ws.max_row, column=4).font = Font(bold=True, color="8A1C1C")
        ws.append([])
    places = [n for n in payload.get("not_checked") or [] if n.get("crop")]
    if places:
        ws.append(["Check on site: areas the app could not read"])
        ws.cell(row=ws.max_row, column=1).font = Font(bold=True, size=13)
        for n in places:
            ws.append([SET_NAME[which_set(n.get("track"))], n["what"].split(": ", 1)[-1], n["why"], ACTION_SITE])
            if n.get("id"):
                _answer_cells(ws, 5, _A.said_of_hatching(n, payload) or said.get(str(n["id"])), theirs)
    if payload.get("answers_unread"):
        ws.append(["The answers could not be read just now. Download this file again later."])
        ws.cell(row=ws.max_row, column=1).font = Font(bold=True, color="8A1C1C")
    if payload.get("answers_kept"):
        ws.append([])
        ws.append(["Answered before, at places that are not in the list any more"])
        ws.cell(row=ws.max_row, column=1).font = Font(bold=True, size=13)
        for a in payload["answers_kept"]:
            ws.append([a.get("floors_text"), a.get("title"), a.get("where"), None])
            _answer_cells(ws, 5, dict(a, engineer=""), theirs)
    for col, w in zip("ABCDEFGH", (26, 46, 46, 32, 34, 40, 30, 16)):
        ws.column_dimensions[col].width = w


def _level_words(level: Any) -> Any:
    """"Floor 1", "Floors 1 and 2", "Roof": the workbook's floor column never shows the program's own name of a level."""
    if not level:
        return level
    names = re.findall(r"\d+", str(level)) if re.fullmatch(r"FLOORS?_\d+(?:_(?:AND|TO)_\d+|_\d+)*", str(level)) else None
    if names and "_TO_" in str(level) and len(names) == 2:
        names = [str(n) for n in range(int(names[0]), int(names[1]) + 1)]
    words = floors_words(names) if names else str(level).replace("_", " ").lower() if re.fullmatch(r"[A-Z0-9_]+", str(level)) else str(level)
    return words[:1].upper() + words[1:]


def xlsx_bytes(payload: Dict[str, Any], *, project_name: str = "", generated: str = "", code_sha: str = "") -> bytes:
    """The same list as a workbook: Items (flags and within tolerance), Drawing inconsistencies, Not checked."""
    import io
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook()
    from lib import plan_clash_answers as _A
    from lib import plan_clash_learn as _learn
    said, theirs = _learn.report_answers(payload), []
    _plain_sheet(wb.active, payload, project_name, generated, theirs)
    ws = wb.create_sheet("Details - Items")
    from lib.plan_takeoff_plain import SET_NAME, which_set

    def drawings(track):
        return SET_NAME[which_set(track)] if track else track
    ws.append([f"Problems list for {project_name}".strip(), "", "", "", "", "", "", ""])
    ws.append([f"{FLAG_LABEL}; never a pass or fail. File made {generated}".strip()])
    ca = payload.get("computed_at")
    ws.append([(payload.get("reason") or "") if payload.get("status") != "ready" else
               f"List made on {local_day(ca) or str(ca)[:10]}. "
               + close_line((payload.get("summary") or {}).get("sensitivity"))])
    ws.append([])
    head = ["Status", "Drawings", "Level", "Where", "A", "B", "Overlap (in)", "Drawings line up within (in)", "Note", *_A.COLUMNS]
    ws.append(head)
    for c in ws[ws.max_row]:
        c.font = Font(bold=True)
    for it in _places(payload.get("items") or []):
        ws.append([ACTION_SITE if it["status"] == STATUS_WITHIN else ("Plans differ" if it["status"] == STATUS_DIFF else FLAG_LABEL), drawings(it["track"]), _level_words(it["level"]) or _level_words(it.get("floors_text")),
                   it["where"], it["a"], it["b"], it.get("overlap_in"), it.get("residual_in"), it["note"]])
        _answer_cells(ws, 10, said.get(str(it.get("id"))), theirs)
    w2 = wb.create_sheet("Details - Inconsistencies")
    w2.append(["Drawings", "Level", "Where", "Note", *_A.COLUMNS])
    for it in payload.get("inconsistencies") or []:
        w2.append([drawings(it["track"]), _level_words(it["level"]), it["where"], it["note"]])
        _answer_cells(w2, 5, said.get(str(it.get("id"))), theirs)
    from lib import plan_clash_pages as _P
    w3 = wb.create_sheet("Details - Not checked")
    w3.append(["What", "Why", "Drawings", "Level"])
    for n in payload.get("not_checked") or []:
        # a line that says the same in plain words stands for a reason written for the program
        w3.append([n["what"], n["line"] if n.get("line") and _P.is_program(n["why"]) else n["why"], drawings(n.get("track")), _level_words(n.get("level"))])
    sheets = [ws, w2, w3]
    if payload.get("sheets_compared"):
        w5 = wb.create_sheet("Details - Drawings")
        w5.append(["Drawing", "Title", "Compared?", "With what, or for what", "What was not compared", "Drawings"])
        for r in payload["sheets_compared"]:
            word = "Not compared" if r["state"] != "compared" else "Compared in part" if r.get("missing") else "Compared"
            w5.append([r.get("sheet"), r.get("title"), word, "; ".join(r.get("checks") or []) or None, r.get("why") or r.get("missing"), drawings(r.get("track"))])
        for k in payload.get("comparisons") or []:
            for word, key in (("Compared", "done"), ("Not compared", "not_done")):
                for x in k.get(key) or []:
                    w5.append([x, None, word, None, None, drawings(k.get("track"))])
        sheets.append(w5)
    if payload.get("coverage"):
        w4 = wb.create_sheet("Details - What was checked")
        w4.append(["Floor", "Where", "Checked", "Not checked"])
        for c in payload["coverage"]:
            w4.append([_level_words(c["level"]) + (" (typical: counted for " + FO.listed(c["typical_floors"]) + ")"
                                     if c.get("typical_floors") else ""), c["where"],
                       "; ".join(c.get("checked") or []), "; ".join(c.get("not_checked") or [])])
        sheets.append(w4)
    for w in sheets:
        for col, width in zip("ABCDEFGHI", (28, 30, 40, 40, 36, 36, 14, 14, 110)):
            w.column_dimensions[col].width = width
    for col, width in zip("JKLM", (34, 40, 30, 16)):
        ws.column_dimensions[col].width = width
    _W.clean_workbook(wb, code_sha, keep=[project_name])
    _own_words(theirs)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def structure_pass(tracks: Sequence[Tuple[str, List[dict]]], open_page: Callable[[dict], Any], *,
                   project_id: str, company_id: Optional[str], tick: Optional[Callable[[int, int], None]] = None) -> Dict[str, Any]:
    """plan_structural.pass_rows, run once, that ALSO hands back the rows with their S->A residuals.
    The stored structure rows and track rows are exactly pass_rows'; `clash_input` is the same
    rows through with_s_residuals (the run's summary pairs hold the rms_in / max_in that no stored
    row carries), for check_gated. One structure run serves both."""
    from lib import plan_structural as S
    out = S.run_tracks(tracks, open_page, **({"tick": tick} if tick else {}))
    rows: List[dict] = []
    clash_in: List[dict] = []
    for t, _pages in tracks:
        res = out.get(t) or {}
        rows += S.rows_for_store(res.get("rows") or [], project_id=project_id, company_id=company_id)
        rows.append(S.track_row(t, res, project_id=project_id, company_id=company_id))
        clash_in += with_s_residuals(res.get("rows") or [], (res.get("summary") or {}).get("pairs") or [])
    return {"rows": rows, "clash_input": clash_in, "results": out, "skips": skipped_shapes(out),
            "by_track": {t: len((out.get(t) or {}).get("rows") or []) for t, _ in tracks}}


def skipped_shapes(results: Dict[str, dict]) -> List[dict]:
    """One entry per plan pair with concrete the structural reader could not read (areas of texture in no member, in the
    structural sheet's points): what check_gated tests the plumbing and sleeves against."""
    from lib import plan_clash_concrete as X
    out: List[dict] = []
    for t, res in (results or {}).items():
        for p in ((res or {}).get("summary") or {}).get("pairs") or []:
            if not p.get("unread_areas") and p.get("reader") != "concrete" and p.get("ink_looked") is None:
                continue
            out.append({"track": t, "s_sheet": p.get("s_sheet") or {"sheet_number": p.get("s")}, "a_sheet": p.get("a_sheet"),
                        "levels": [str(v) for v in (p.get("levels") or [p.get("level")])], "registration": p.get("registration"),
                        "areas": p.get("unread_areas") or [], "elements": p.get("elements"), "unreadable": p.get("unreadable"),
                        "note_symbols": p.get("note_symbols") or 0, "untied_marks": p.get("untied_marks") or [], "beams_refused": p.get("beams_refused") or [],
                        "ink_looked": p.get("ink_looked"), "marks_checked": p.get("marks_checked"), "ppi": p.get("ppi"), "viewport": p.get("viewport"),
                        "members": p.get("members")})
    return out


def structural_note_pages(pages: Sequence[dict]) -> List[dict]:
    """The structural sheets that may print the engineer's notes: notes, details, typical details, sections, schedules, legends
    (any numbering scheme; one page per sheet number; an untitled structural sheet too)."""
    from lib import plan_sheet_kind as K
    return K.structural_notes_pages(pages)


def takes_sheet(page: dict) -> bool:
    """A sheet the clash list reads beside the ones it was handed rows of: the engineer's notes, details and wall sections, and what the
    sleeve reader takes (lib.plan_sleeves.takes_sheet)."""
    from lib import plan_sleeves as SL
    return bool(structural_note_pages([page])) or SL.takes_sheet(page)


def wall_section_pages(pages: Sequence[dict]) -> List[dict]:
    """The structural sheets that may draw shear-wall sections: the same pages (a section, a schedule or a detail sheet)."""
    return structural_note_pages(pages)


def opening_facts(tracks: Sequence[Tuple[str, List[dict]]], open_page: Callable[[dict], Any]) -> Dict[str, Any]:
    """The engineer's printed notes about openings, from the structural sheets' own text (lib.plan_structure_vs_arch.find_opening_notes),
    and what they allow: {"notes", "approval_note" (no opening in any structural member without written approval), "small_opening"
    (the size the engineer says is generally not shown on the structural plan)}. Never raises; nothing found = nothing said."""
    from lib import plan_structure_vs_arch as V
    from lib import plan_clash_concrete as X
    out: Dict[str, Any] = {"by_track": {}}
    for t, ps in tracks:
        one: Dict[str, Any] = {"notes": [], "approval_note": None, "small_opening": None}
        try:
            pages = structural_note_pages(ps)              # one sheet number once WITHIN a track; the two tracks are read apart
            one["notes"] = V.find_opening_notes(pages, open_page, list(ps))
            one["approval_note"] = X.member_approval_note(one["notes"])
            one["small_opening"] = X.small_opening_limit(list(ps))
        except Exception:
            pass
        out["by_track"][t] = one
    return out


def plan_differences(results: Dict[str, Any], tracks: Sequence[Tuple[str, List[dict]]], open_page: Callable[[dict], Any],
                     facts: Optional[Dict[str, Any]] = None) -> List[dict]:
    """The structure-against-architect items (lib.plan_structure_vs_arch) for every track that has a structural run, as the reader's
    list items. [] for a set that is not cast-in-place concrete (the 588's steel studs) and for a track that fails (logged by the
    caller; nothing sinks)."""
    from lib import plan_structure_vs_arch as V
    from lib import plan_clash_concrete as X
    facts = facts or {}
    views: List[dict] = []
    for t, pages in tracks:
        res = (results or {}).get(t) or {}
        if not res.get("rows"):
            continue
        if not V.applicable(res.get("rows") or []):
            from lib import plan_structural as T
            views += X.plan_difference_gaps({"not_checked": [{"why": (
                "the structure of this set is framed in steel studs, not poured concrete, so there are no concrete columns or walls to compare with the architect's"
                if T.material_of(res.get("rows") or []) == T.STEEL_STUDS else
                "the app could not tell what the columns and walls are made of, so they were not compared with the architect's")}]}, t)
            views += X.plan_ledger(V.close_ledger({}, res["rows"], {}), t)
            continue
        by_no = {str(p.get("sheet_number") or ""): p for p in pages}
        secs = wall_section_pages(pages)
        npg = structural_note_pages(pages)
        mine = X.opening_for(facts, t)
        try:                                                       # one set that fails is said, and never takes the other set with it
            out = V.check(res, open_page, sections_pages=secs, notes_pages=npg, notes=mine.get("notes"), index_rows=pages)
            views += (X.plan_ledger(out, t) + X.plan_difference_views(out, t, mine.get("small_opening")) + X.plan_difference_gaps(out, t)
                      + X.plan_compared(out, res.get("rows") or [], t))
        except Exception as e:
            logging.getLogger(__name__).exception("structure against the architect failed on track %s: %r", t, e)
            views += X.plan_difference_gaps({"not_checked": [{"why": "the step that compares them failed, so nothing is said about columns, walls and doors"}]}, t)
            views += X.plan_ledger(V.close_ledger({}, res["rows"], {}, why="the step that compares them failed"), t)
    return views


def more_checks(result: Dict[str, Any], *, structure: Iterable[dict] = (), plumbing: Iterable[dict] = (), sleeves: Iterable[dict] = (),
                redraw: Iterable[dict] = (), sleeve_sheets: Iterable[dict] = (), pages: Iterable[dict] = (),
                page_tracks: Optional[Dict[str, Any]] = None, scales: Optional[Dict[str, float]] = None, facts: Optional[Dict[str, Any]] = None,
                skips: Iterable[dict] = (), walls: Iterable[dict] = (), areas: Iterable[dict] = (), doors: Iterable[dict] = (),
                structure_results: Optional[Dict[str, Any]] = None, by_track: Sequence[Tuple[str, List[dict]]] = (),
                open_page: Optional[Callable[[dict], Any]] = None) -> List[dict]:
    """The rows for result["more"]: what every other check adds (lib.plan_clash_more), then what was compared and what was not, page by
    page (lib.plan_clash_pages) and kind by kind. Run after check_gated and plan_differences; opens a page only when a check does."""
    from lib import plan_clash_more as M
    from lib import plan_clash_pages as P
    pages, plumbing, sleeve_sheets = list(pages), list(plumbing), list(sleeve_sheets)
    page_tracks = dict(page_tracks or {})
    ctx = M.Ctx(structure=list(structure), plumbing=plumbing, sleeves=list(sleeves), redraw=list(redraw), sleeve_sheets=sleeve_sheets, pages=pages,
                page_tracks=page_tracks, scales=dict(scales or {}), facts=dict(facts or {}), skips=list(skips), walls=list(walls), areas=list(areas),
                doors=list(doors), gated=dict(result.get("gated") or {}), result=result, structure_results=dict(structure_results or {}),
                by_track=by_track, open_page=open_page)
    rows = M.gather(ctx)
    # the same thing at one spot of the building on several floors is one line, whichever check found it
    from lib import plan_clash_one_line as L1
    frame = L1.Frame(ctx.structure, ctx.scales)
    L1.lay_floors([i for i in list(result.get("flags") or []) + list(result.get("within_tolerance") or []) if i.get("concrete")], frame)
    _plans_differ_there(result, rows, ctx)
    ours = [r for r in rows if r.get("record_type") == "clash_more_item"]
    rows = [r for r in rows if r.get("record_type") != "clash_more_item"] + L1.join_over_floors(ours, frame, floors_words)
    pd_ = result.get("plan_differences") or []
    if pd_:
        shown = [r for r in pd_ if r.get("status") in (STATUS_FLAG, STATUS_WITHIN, STATUS_DIFF)]
        from lib import plan_clash_lifts
        result["plan_differences"] = plan_clash_lifts.said_once(rows, L1.join_over_floors(shown, frame, floors_words), ctx.scales) + [r for r in pd_ if r not in shown]
    from lib import plan_clash_floors as F
    from lib import plan_clash_marks
    plan_clash_marks.locate(result, rows, plan_clash_marks.Columns(ctx.structure, ctx.scales))
    for r in rows:
        if r.get("crop"):
            r["crop"] = M.own_scale(r["crop"], ctx.page_scale)
    rows += unplaced_marks(ctx.structure_results)
    F.symbols_done(result.get("floors") or [], rows)
    F.steel_done(result.get("floors") or [], rows)
    pd = result.get("plan_differences") or []
    used = P.used_pages(result)
    used |= {(r.get("track"), str(p)) for r in rows if r.get("record_type") == "clash_line" and r.get("state") == "compared" for p in r.get("page_ids") or []}
    used |= {(r.get("track"), str(p)) for r in pd if r.get("status") == "plan_compared" for p in r.get("page_ids") or []}
    rows += P.page_rows(pages=pages, page_tracks=page_tracks, used=used, plumbing=plumbing, sleeve_sheets=sleeve_sheets,
                        lines=rows, groups=P.floor_groups(result), against=[r for r in pd if r.get("status") == "plan_compared"],
                        structure=ctx.structure + ctx.redraw, sleeves=ctx.sleeves, not_checked=result.get("not_checked") or [], gaps=[r for r in pd if r.get("status") == "plan_not_checked"])
    tracks = list(dict.fromkeys([page_tracks.get(str(p.get("page_id")), p.get("track")) for p in pages]))
    for t in tracks:
        rows.append({"record_type": "clash_comparisons", "track": t, "done": _kinds_done(result, rows, t), "not_done": M.missing_kinds(rows, t)})
    return rows


def _plans_differ_there(result: Dict[str, Any], rows: Sequence[dict], ctx: Any) -> None:
    """A pipe or a hole in a column or a wall that the two plans do not draw alike: the place says so, because which plan is right about the concrete is
    the engineer's first question there."""
    from lib import plan_clash_concrete as X
    where = {r.get("track"): X.plans_differ(r.get("entries") or []) for r in result.get("plan_differences") or [] if r.get("status") == "plan_ledger"}
    if not any(where.values()):
        return
    for i in list(result.get("flags") or []) + list(result.get("within_tolerance") or []):
        pid, poly = (i.get("a_sheet") or {}).get("page_id"), (i.get("frame") or {}).get("polygon_a")
        e = X.differs_here(where.get(i.get("track")) or {}, pid, i.get("floor"), [poly], i.get("scale_pt_per_in") or ctx.scales.get(str(pid))) if poly else None
        if e:
            i["plans_differ"] = X.differ_words(e)
    for r in rows:
        c = r.get("crop") or {}
        polys = [p for p in [c.get("member"), *(c.get("members") or [])] if p]
        if r.get("record_type") != "clash_more_item" or not polys:
            continue
        said: Dict[str, List[str]] = {}
        for f in r.get("floors") or []:
            e = X.differs_here(where.get(r.get("track")) or {}, c.get("page_id"), f, polys, ctx.scales.get(str(c.get("page_id"))))
            if e:
                said.setdefault(X.differ_words(e), []).append(str(f))
        for w, fl in said.items():
            r["detail"] = list(r.get("detail") or []) + [{"label": "The two plans", "value": X.on_floors(w, fl, r["floors"], floors_words)}]
        if said:
            r["story"] = list(r.get("story") or [""])
            w, fl = max(said.items(), key=lambda kv: len(kv[1]))
            w = X.on_floors(w, fl, r["floors"], floors_words)
            r["story"][-1] = f"{r['story'][-1]} {w}".strip()
            r["note"] = f"{r.get('note') or ''} {w}".strip()


def unplaced_marks(results: Dict[str, Any]) -> List[dict]:
    """A shear wall's mark whose wall could not be told on its sheet: the wall is not compared, and the list says so."""
    from lib import plan_clash_more as M
    out = []
    for t, res in (results or {}).items():
        by: Dict[str, List[str]] = {}
        for p in ((res or {}).get("summary") or {}).get("pairs") or []:
            for u in p.get("unassigned_tags") or []:
                tags = by.setdefault(re.sub(r"\.00$", "", str(p.get("s") or "the structural plan")), [])
                if u.get("tag") and str(u["tag"]) not in tags:
                    tags.append(str(u["tag"]))
        for no, tags in by.items():
            tags = sorted(tags)
            one = len(tags) == 1
            out.append(M.not_compared("marks_not_placed", track=t, what=f"The wall mark{'' if one else 's'} {', '.join(tags)} on {no}",
                                      why=f"it could not be told which wall {'it belongs' if one else 'each belongs'} to, so {'that wall was' if one else 'those walls were'} not compared on this sheet"))
    return out


def more_failed(tracks: Iterable[Any]) -> List[dict]:
    """What is stored when more_checks itself failed: the reader is told, instead of a list that looks complete."""
    from lib import plan_clash_more as M
    return [M.not_compared("coverage", track=t, what="Which drawings were compared", why="this could not be worked out this time, so a drawing "
                           "that is not named here is not shown to have been compared") for t in tracks]


def _kinds_done(result: Dict[str, Any], more: Sequence[dict], track: Any) -> List[str]:
    """The kinds of comparison that were really made on this set, in words: only what the counts show."""
    n: Dict[str, int] = defaultdict(int)
    sideways: List[str] = []
    solid: Dict[str, List[str]] = defaultdict(list)            # what stood on the floors where each thing was compared
    for c in result.get("coverage") or []:
        if c.get("track") != track:
            continue
        k = c.get("counts") or {}
        if k.get("columns", 0) + k.get("shear_walls", 0) + k.get("beams", 0):
            for x in ("risers", "sleeves", "openings"):
                n[x] += k.get(x, 0) or 0
                solid[x] += [w for w, e in (("columns", "columns"), ("walls", "shear_walls"), ("beams", "beams")) if k.get(x) and k.get(e) and w not in solid[x]]
            sideways += [w for w in k.get("sideways_against") or [] if w not in sideways]
    out = []

    def words(have):
        ws = [w for w in ("columns", "walls", "beams") if w in have]
        return "concrete " + (ws[0] if len(ws) == 1 else ", ".join(ws[:-1]) + " and " + ws[-1])
    if n["risers"]:
        out.append("pipes that go up through the floors against " + words(solid["risers"]))
    if n["sleeves"]:
        out.append(("pipe holes and duct openings" if n["openings"] else "pipe holes") + " on the sleeve drawings against "
                   + ("the same concrete" if n["risers"] and set(solid["sleeves"]) == set(solid["risers"]) else words(solid["sleeves"])))
    if sideways:
        out.append("pipes hung sideways against " + words(sideways))
    if any(r.get("difference") == "summary" and r.get("track") == track for r in result.get("inconsistencies") or []):
        out.append("pipes against the holes drawn for them")
    if any(r.get("status") == "plan_compared" and r.get("track") == track for r in result.get("plan_differences") or []):
        told = next((r for r in result.get("plan_differences") or [] if r.get("status") == "plan_ledger" and r.get("track") == track), None)
        out.append("columns and concrete walls on the structural plans against the architect's plans" + (f" ({told['line']})" if told else ""))
    g = result.get("gated") or {}
    steel = {_a_page_id(r) for r in g.get("structure") or [] if r.get("track") == track and (r.get("attrs") or {}).get("material") != "concrete"
             and r.get("polygon_a")}
    if any(r.get("track") == track and _a_page_id(r) in steel and (r.get("footprint_arch") or r.get("segments") or r.get("curves")) for r in g.get("plumbing") or []):
        out.append("pipes against the steel braced frames and shear walls")
    return out + [str(r["text"]) for r in more if r.get("record_type") == "clash_line" and r.get("state") == "compared" and r.get("track") == track]


async def enqueue_flags(flags: Iterable[dict], company_id: Any, project_id: Any, add) -> Dict[str, int]:
    """Each flag to the review queue once: `add` is server._review_queue_add (a unique key per flag, so
    a re-run finds the same item and queues nothing new). Within-tolerance items and drawing
    inconsistencies are never queued: they are not clashes."""
    flags = list(flags)
    n_ok = 0
    for d in review_items(flags, company_id, project_id, now=datetime.now().astimezone()):
        if await add(d):
            n_ok += 1
    return {"flags": len(flags), "queued_or_known": n_ok}


__all__ = [
    "EMIT_VERSION", "COLLECTION", "FLAG_LABEL", "KIND_PIPE", "KIND_HOLD_DOWN", "KIND_STACK",
    "KIND_INCONSISTENCY", "KIND_TOLERANCE", "TOLERANCE_LABEL", "RESIDUAL_RULE", "residual_for",
    "within_tolerance", "with_s_residuals", "penetration_depth", "circle_penetration", "AGREE_IN", "TOUCH_IN", "MATCH_PT", "moves_with_stack", "stack_inconsistencies", "inconsistency_message",
    "KINDS", "FRAME_ELEMENTS", "TOL_IN", "check", "check_gated", "pair_gate", "sensitivity", "sigma_bound", "components", "run_riser_counts", "pass_rows", "failure_row", "route_payload", "xlsx_bytes", "enqueue_flags", "structure_pass", "item_view", "STANDING_LIMITS", "frames_by_page", "summarize", "describe", "margins_text",
    "review_items", "rows_for_store", "point_in_poly", "seg_poly_dist", "poly_poly_dist", "path_poly_dist",
    "circle_relation", "segs_intersect", "bbox", "inches", "pts",
]
